"""One real run through Acts 1 and 2 in the live game: the run policy walks the game's own map, rewards, shops, events,
rest sites and treasure, and the combat model plays its fights. Nothing is staged with debug commands.

LiveRun fills the fields of sim.act.Run that RunPolicyEnv reads, so the policy sees the same observation
and mask as in training. Differences from the sim, all because the sim doesn't model them:
- Neow and the Act 2 Ancient: the "ancient" decision when all three relics are ones the sim knows, else the first safe option.
- A relic's deck prompt (Precise Scissors, Pomander, ...): the "deck" decision, one card at a time. Other grids: the first option.
- Unmodeled events (Act 2's own): the sim treats them as empty rooms. Here: leave if the event lets us, else the first safe option.
- A modeled event's prompt or card grid: the "deck" or "grid" decision, one card at a time (the mod tags it with the event).
- A potion reward goes in the first open slot; if the policy names a full slot, that slot's potion is dropped first.
- Smith names a base id; the first un-upgraded copy in the game's deck gets it.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

from sb3_contrib import MaskablePPO

from client import AutoSpireClient
from env import CARD_IDS, STS2CombatEnv, _encode, _ready
from run_env import EVENT_4, RELIC_INDEX, SHOP_THROW
from run_env import (ANCIENT, ANCIENTS, CARD_INDEX, DRINK, EVENT, EVENT_3, PATH, PICK, PICK_4, PICK_REROLL, PICK_SACRIFICE, POTION_SKIP, REMOVE, REST, REST_CLONE, REST_KINDLE, REST_OPTIONS, ENCHANT_DONE, SHOP, SHOP_COLORLESS_ACTION,
                     SHOP_LEAVE, SHOP_POTION, SHOP_RELIC, SHOP_REMOVE, SMITH, RunPolicyEnv, drink_slot, potion_take_slot)
from sim.act import Run
from sim.act import FUTURE_RARITY, OBTAIN_DECK, OBTAIN_ENCHANT, QUEST_CARD, SELF_HELP, SHOP_COLORLESS, SHOP_POTIONS, SHOP_RELICS, SHOP_SLOTS, Shop, potion_rarity
from sim.cards import base_id, enchanted
from sim.events import MODELED_EVENTS, Option
from sim.map import Node
from sim.potions import USABLE
from sim.relics import INERT_RELICS, RELICS

SAFE_WORDS = ("LEAVE", "SKIP", "IGNORE", "REFUSE", "DECLINE", "WALK", "PASS")
LAST_ACT = 1  # the Hive: the sim, and so the policies, stop after its boss
BUSY_LIMIT = 90.0  # seconds with no screen to act on before giving up


class LiveRun:
    """What RunPolicyEnv reads from a sim Run, read from the game instead."""

    def __init__(self):
        self.hp = self.max_hp = self.gold = self.removals = 0
        self.act, self.at_start = 0, False
        self.deck, self.potions = [], []
        self.relics, self.relic_state = set(), {}
        self.node = self.map = self.boss = self.shop = None
        self.potion_drop = self.event = self.bridge_card = None
        self.event_opts, self.rest_opts = [], []
        self.ancient = None  # the Ancient whose options wait, and the relics they offer
        self.ancient_opts = []
        self.deck_prompt = None  # (kind, picks left) of a relic's open deck prompt, and the base ids it offers
        self.deck_ids = []
        self.enchant_offer, self.enchant_min, self._enchant_picks = None, 0, 0  # an enchant prompt's (name, amount), min, picks made
        self.grid, self.grid_picks, self.grid_min = None, 0, 0  # an event's card grid (Brain Leech, Room Full of Cheese)
        self.tablet_page = self.tablet_cost = 0  # Tablet of Truth's page and next cost
        self.flower_digs = self.event_page = 0  # Colossal Flower's digs; Doll Room's and The Lantern Key's page

    def sync(self, state: dict) -> None:
        p = state["player"]
        self.hp, self.max_hp, self.gold = p["hp"], p["maxHp"], p["gold"]
        self.deck = [_cid(c) for c in p["deck"] if c["id"] in CARD_INDEX]
        self.relics = {r["id"] for r in p["relics"]}
        self.potions = list(state["potionSlots"])
        if "map" in state:  # asked for before the map screen too: Neow can give rewards
            self.sync_map(state["map"])

    def sync_map(self, details: dict) -> None:
        nodes = {(n["col"], n["row"]): Node(n["col"], n["row"], n["type"]) for n in details["points"]}
        for n in details["points"]:
            for c in n["children"]:
                nodes[n["col"], n["row"]].add_child(nodes[c["col"], c["row"]])
        boss = max(nodes.values(), key=lambda n: n.row)
        self.map = SimpleNamespace(grid={k: n for k, n in nodes.items() if n is not boss}, boss=boss)
        self.node = nodes[details["current"]["col"], details["current"]["row"]]
        self.at_start = details.get("atStart", False)
        self.boss = details["boss"]

    def choices(self) -> list[Node]:
        return sorted(self.node.children, key=lambda n: n.col)

    def price(self, raw: int) -> int:
        return raw  # MerchantEntry.Cost already has the discounts in it

    def deck_choices(self) -> list[str]:
        return self.deck_ids

    def rest_options(self) -> list[str]:
        return self.rest_opts  # the rest site's enabled options, as the mod reports them


def _cid(card: dict) -> str:
    """The sim's id for a card in /state: "X+" when upgraded, carrying its enchantment if it has one."""
    cid = card["id"] + "+" * bool(card.get("upgraded"))
    return enchanted(cid, card["enchantment"], card.get("enchantmentAmount") or 0) if card.get("enchantment") else cid


def _removal_index(options: list[str], upgraded: list[bool], card: str | None) -> int:
    """The prompt option to take for removing base id `card`: a plain copy, else an upgraded one, as Run.remove does.
    0 when it isn't offered."""
    copies = [i for i, o in enumerate(options) if o == card]
    return next((i for i in copies if not upgraded[i]), copies[0] if copies else 0)


def _pad(entries: list[dict], n: int) -> tuple[list, list]:
    entries = (entries + [{"id": None, "cost": 0}] * n)[:n]
    return [e.get("id") and _cid(e) for e in entries], [e["cost"] for e in entries]


def _shop(d: dict) -> Shop:
    cards, prices = _pad(d["cards"], len(SHOP_SLOTS) + len(SHOP_COLORLESS))  # the mod lists the colorless slots last
    relics, relic_prices = _pad(d["relics"], SHOP_RELICS)
    potions, potion_prices = _pad(d["potions"], SHOP_POTIONS)
    removal = d.get("removal") or {"used": True, "cost": 0}  # the mod leaves out null fields
    return Shop(cards, prices, removal["cost"], removal["used"], relics, relic_prices, potions, potion_prices)


def _event_opts(event: str, d: dict, run) -> list[Option]:
    """The same Options as Run.start_event, read from the event's own rolled variables (d["vars"]), its locked and kills flags,
    The Future of Potions' rolled card types (d["cardTypes"]) and the run (gold, potions)."""
    v, o = d["vars"], Option
    num = lambda k: int(v[k])  # noqa: E731
    if event == "BYRDONIS_NEST":
        opts = [o(max_hp=7), o(card=QUEST_CARD)]
    elif event == "JUNGLE_MAZE_ADVENTURE":
        opts = [o(hp_loss=18, gold=v["SoloGold"]), o(gold=v["JoinForcesGold"])]
    elif event == "SLIPPERY_BRIDGE":
        opts = [o(), o(hp_loss=num("HpLoss"))]
    elif event == "SUNKEN_STATUE":
        opts = [o(relic="SWORD_OF_STONE"), o(hp_loss=7, gold=v["Gold"])]
    elif event == "THE_LEGENDS_WERE_TRUE":
        opts = [o(card=QUEST_CARD), o(hp_loss=8, potions=1)]
    elif event == "AROMA_OF_CHAOS":
        opts = [o(prompt="transform", prompt_n=1), o(prompt="upgrade", prompt_n=1)]
    elif event == "DENSE_VEGETATION":
        opts = [o(hp_loss=num("HpLoss"), gold=num("Gold")), o(heal=num("Heal"), fight=True)]
    elif event == "LUMINOUS_CHOIR":
        opts = [o(prompt="remove", prompt_n=2, card="SPORE_MIND"), o(gold=-num("Gold"), relic="BAG")]
    elif event == "MORPHIC_GROVE":
        opts = [o(gold=-run.gold, prompt="transform", prompt_n=2), o(max_hp=num("MaxHp"))]
    elif event == "SAPPHIRE_SEED":
        opts = [o(heal=num("Heal"), prompt="upgrade", prompt_n=1), o(prompt="enchant", prompt_n=1, enchant="SOWN", enchant_amount=1)]
    elif event == "TABLET_OF_TRUTH":  # page n's Decipher key ends DECIPHER (pages.DECIPHER_n); the first page's is DECIPHER_1
        key = d["options"][0]["key"]
        run.tablet_page = int(key.split(".pages.DECIPHER_")[1].split(".")[0]) if ".pages.DECIPHER_" in key else 0
        run.tablet_cost = num("DecipherMaxHpLoss")
        decipher = o(max_hp=-run.tablet_cost, prompt="upgrade_all" if run.tablet_page == 4 else "random_upgrade", prompt_n=1,
                     kills=bool(d["options"][0]["kills"]))
        opts = [decipher, o(heal=num("SmashHPGain")) if run.tablet_page == 0 else o()]
    elif event == "UNREST_SITE":
        opts = [o(heal=num("Heal"), card="POOR_SLEEP"), o(max_hp=-num("MaxHpLoss"), relic="BAG")]
    elif event == "WELLSPRING":
        opts = [o(potions=1), o(prompt="remove", prompt_n=1, card="GUILTY")]
    elif event == "WHISPERING_HOLLOW":
        opts = [o(gold=-num("Gold"), potions=2), o(hp_loss=num("HpLoss"), prompt="transform", prompt_n=1)]
    elif event == "WOOD_CARVINGS":
        opts = [o(prompt="transform", prompt_n=1, card="PECK"), o(prompt="enchant", prompt_n=1, enchant="SLITHER", enchant_amount=1),
                o(prompt="transform", prompt_n=1, card="TORIC_TOUGHNESS")]
    elif event == "BRAIN_LEECH":
        opts = [o(reward_cards=num("FromCardChoiceCount"), reward_picks=1),
                o(hp_loss=num("RipHpLoss"), reward_cards=3, reward_picks=1, colorless=True)]
    elif event == "ROOM_FULL_OF_CHEESE":
        opts = [o(reward_cards=8, reward_picks=2, reward_rarity="COMMON"), o(hp_loss=num("Damage"), relic="CHOSEN_CHEESE")]
    elif event == "SELF_HELP_BOOK":
        opts = [o()] if len(d["options"]) == 1 else [o(prompt="enchant", prompt_n=1, enchant=name, enchant_amount=2) for name, _ in SELF_HELP]
    elif event == "TEA_MASTER":
        opts = [o(gold=-num("BoneTeaCost"), relic="BONE_TEA"), o(gold=-num("EmberTeaCost"), relic="EMBER_TEA"), o(relic="TEA_OF_DISCOURTESY")]
    elif event == "THE_FUTURE_OF_POTIONS":  # options follow the held potions in slot order
        slots = [i for i, p in enumerate(run.potions) if p]
        opts = [o(trade_slot=slots[i], reward_cards=3, reward_picks=1, reward_rarity=FUTURE_RARITY[potion_rarity(t["potion"])],
                  reward_type=t["type"], upgraded=True) for i, t in enumerate((d.get("cardTypes") or [])[:3])]
    elif event == "THIS_OR_THAT":
        opts = [o(hp_loss=num("HpLoss"), gold=num("Gold")), o(relic="BAG", card="CLUMSY")]
    else:
        opts = _act2_event_opts(event, d, run)
    return [x._replace(available=not d["options"][i]["locked"]) for i, x in enumerate(opts)]


def _act2_event_opts(event: str, d: dict, run) -> list[Option]:
    """The Act 2 events plan's 16, as Run.start_event and choose_event build them. Named relics and potions come from the
    options' hover tips (d["options"][i]["models"]) and the event's relic fields (d["relicFields"]); an unmodeled relic
    gained reads as a bag relic, an unmodeled one lost as none."""
    v, o, key = d["vars"], Option, d["options"][0]["key"]
    num = lambda k: int(v[k])  # noqa: E731
    gain = lambda r: r if r in RELIC_INDEX else "BAG"  # noqa: E731
    lose = lambda r: r if r in RELIC_INDEX else None  # noqa: E731
    model = lambda i: (d["options"][i].get("models") or [None])[0]  # noqa: E731
    held = [i for i, p in enumerate(run.potions) if p]
    slot = lambda pid: next((i for i in held if run.potions[i] == pid), held[0] if held else None)  # noqa: E731
    if event == "AMALGAMATOR":
        return [o(prompt="remove", prompt_n=2, card="ULTIMATE_STRIKE"), o(prompt="remove", prompt_n=2, card="ULTIMATE_DEFEND")]
    if event == "INFESTED_AUTOMATON":
        return [o(reward_type="Power"), o()]
    if event == "LOST_WISP":
        return [o(card="DECAY", relic="LOST_WISP"), o(gold=num("Gold"))]
    if event == "RANWID_THE_ELDER":
        return [o(trade_slot=slot(model(0)), relic="BAG"), o(gold=-num("Gold"), relic="BAG"),
                o(relic_lost=lose(model(2)), relic="BAG", relic_n=2)]
    if event == "RELIC_TRADER":
        f = d.get("relicFields") or {}
        return [o(relic_lost=lose(a), relic=gain(b)) for a, b in zip(f.get("_ownedRelics") or [], f.get("_newRelics") or [])] or [o()]
    if event == "BUGSLAYER":
        return [o(card="EXTERMINATE"), o(card="SQUASH")]
    if event == "SPIRIT_GRAFTER":
        return [o(heal=num("LetItInHealAmount"), card="METAMORPHOSIS"), o(hp_loss=num("RejectionHpLoss"), prompt="upgrade", prompt_n=1)]
    if event == "ZEN_WEAVER":
        return [o(gold=-num("BreathingTechniquesCost"), card="ENLIGHTENMENT"), o(gold=-num("EmotionalAwarenessCost"), prompt="remove", prompt_n=1),
                o(gold=-num("ArachnidAcupunctureCost"), prompt="remove", prompt_n=2)]
    if event == "COLOSSAL_FLOWER":  # the first option's key names the dig: EXTRACT_CURRENT_PRIZE_<digs + 1>, or EXTRACT_INSTEAD at 2
        run.flower_digs = 2 if key.endswith("EXTRACT_INSTEAD") else int(key.rsplit("_", 1)[1]) - 1
        return Run._flower_opts(run)
    if event == "FIELD_OF_MAN_SIZED_HOLES":
        return [o(prompt="remove", prompt_n=num("Cards"), card="NORMALITY"), o(prompt="enchant", prompt_n=1, enchant="PERFECT_FIT", enchant_amount=1)]
    if event == "POTION_COURIER":
        return [o(potions=num("FoulPotions"), potion="FOUL_POTION"), o(potions=1)]
    if event == "STONE_OF_ALL_TIME":
        return [o(trade_slot=slot(model(0)), max_hp=num("DrinkMaxHpGain")),
                o(hp_loss=num("PushHpLoss"), prompt="enchant", prompt_n=1, enchant="VIGOROUS", enchant_amount=num("PushVigorousAmount"))]
    if event == "SYMBIOTE":
        return [o(prompt="enchant", prompt_n=1, enchant="CORRUPTED", enchant_amount=1), o(prompt="transform", prompt_n=1)]
    if event == "DOLL_ROOM":
        run.event_page = int(".pages.INITIAL." not in key)
        if run.event_page:  # 2 or 3 dolls, by name
            return [o(relic=gain(model(i))) for i in range(len(d["options"]))]
        return [o(relic="BAG"), o(hp_loss=num("TakeTimeHpLoss")), o(hp_loss=num("ExamineHpLoss"))]
    if event == "THE_LANTERN_KEY":
        run.event_page = int(".pages.KEEP_THE_KEY." in key)
        return [o(fight=True, card=QUEST_CARD)] if run.event_page else [o(gold=num("Gold")), o(fight=True, card=QUEST_CARD)]
    # WELCOME_TO_WONGOS
    feat = ((d.get("relicFields") or {}).get("_featuredItem") or [model(1)])[0]
    return [o(gold=-num("BargainBinCost"), relic="BAG"), o(gold=-num("FeaturedItemCost"), relic=gain(feat)),
            o(gold=-num("MysteryBoxCost"), relic="WONGOS_MYSTERY_TICKET"), o(downgrade=1)]


def _fallback_option(options: list[dict]) -> int:
    """Index for an event the policy can't read."""
    safe = [i for i, o in enumerate(options) if not o["locked"] and not o["kills"]]
    usable = safe or [i for i, o in enumerate(options) if not o["locked"]]
    return next((i for i in usable if any(w in options[i]["key"] for w in SAFE_WORDS)),
                next((i for i in usable if options[i].get("relic") in RELICS), usable[0]))


class LiveGame:
    def __init__(self, model_path: str, run_model_path: str, client: AutoSpireClient | None = None):
        self.combat_model = MaskablePPO.load(model_path, device="cpu")
        self.run_model = MaskablePPO.load(run_model_path, device="cpu")
        self.client = client or AutoSpireClient()
        self.run = LiveRun()
        self.policy = RunPolicyEnv()  # only its observation and mask are used
        self.policy.run, self.policy.done = self.run, False
        self.fight = STS2CombatEnv(client=self.client, heal=False)
        self.seen: set = set()  # rewards and rooms already handled on this floor
        self.floor = None
        self.pending_pick = self.pending_remove = None
        self.last_room = None
        self.event_choice: tuple[str, Option] | None = None  # the modeled event option just chosen, for its prompt or grid

    # --- talking to the game ------------------------------------------------------------------------

    def act(self, cmd: str, wait: float = 15.0) -> bool:
        """Send a command and wait for the game state to change. False if it never did."""
        before = json.dumps(self.client.state(), sort_keys=True)
        result = self.client.exec(cmd)
        if "error" in result:
            raise RuntimeError(f"{cmd}: {result['error']}")
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            time.sleep(0.2)
            if json.dumps(self.client.state(), sort_keys=True) != before:
                return True
        print(f"  (no change after {cmd})")
        return False

    def ask(self, decision: str) -> int:
        self.policy.decision = decision
        obs, mask = self.policy._obs(), self.policy.action_masks()
        return int(self.run_model.predict(obs, action_masks=mask, deterministic=True)[0])

    # --- screens ------------------------------------------------------------------------------------

    def play_fight(self) -> None:
        env = self.fight
        env._steps = 0
        while True:
            combat = self.client.wait_for(lambda c: _ready(c) or not c.get("inCombat"), timeout=30.0)
            if not combat.get("inCombat"):
                return
            env._combat, env._steps = combat, 0
            obs = _encode(combat)
            while True:
                choice = env._combat.get("choice")
                unreadable = choice and (choice["kind"] == "deck" or (
                    choice["kind"] in ("discard", "draw") and not set(choice["options"]) & set(CARD_IDS)))
                if unreadable:  # a prompt the combat model has no action for
                    print(f"  prompt from {choice['source']}: took {choice['options'][0]}")
                    self.client.exec("choose_option 0")
                    break
                action = int(self.combat_model.predict(obs, action_masks=env.action_masks(), deterministic=True)[0])
                obs, _, terminated, truncated, info = env.step(action)
                if info.get("aborted"):
                    raise RuntimeError(f"fight aborted: {info.get('error')}")
                if terminated:
                    return
                if truncated:
                    break

    def do_rewards(self, rewards: list[dict]) -> None:
        for i, r in enumerate(rewards):
            key = (r["type"], r.get("potion"), r.get("relic"), tuple(c["id"] for c in r.get("cards") or []))
            if key in self.seen:
                continue
            self.seen.add(key)
            if r["type"] in ("GoldReward", "RelicReward"):
                if r.get("relic"):
                    print(f"  relic: {r['relic']}" + ("" if r["relic"] in RELICS else " (not modeled)"))
                self.act(f"reward {i}")
            elif r["type"] == "PotionReward":
                self.do_potion(i, r.get("potion"))
            elif r["type"] == "CardReward":
                self.act(f"reward {i}")  # its screen asks the run model
            elif r["type"] == "SpecialCardReward":  # The Lantern Key: the sim offers it as a 1-card pick
                self.policy.offered, self.policy.rerollable = [QUEST_CARD], False
                if self.ask("pick") == PICK:
                    print("  special card: taken")
                    self.act(f"reward {i}")
                else:
                    print("  special card: skipped")
            else:
                print(f"  skipped a {r['type']}")
            return
        if "proceeded" not in self.seen:  # once: loading the next act can take a while, and the button is ours to press
            self.seen.add("proceeded")
            self.act("proceed", wait=5.0)
        else:
            time.sleep(0.5)

    def do_potion(self, i: int, potion: str) -> None:
        if potion not in USABLE:
            print(f"  potion {potion}: not modeled, skipped")
            return
        self.run.potion_drop = potion
        a = self.ask("potion")
        self.run.potion_drop = None
        if a == POTION_SKIP:
            print(f"  potion {potion}: skipped")
            return
        slot = potion_take_slot(a)
        if self.run.potions[slot]:
            self.act(f"drop_potion {slot}")
        print(f"  potion {potion}: taken")
        self.act(f"reward {i}")

    def do_card_screen(self, d: dict) -> None:
        """The open card reward: pick, skip, Driftwood's reroll, Pael's Wing's sacrifice, Lasting Candy's 4th card."""
        offered, alts = [_cid(c) for c in d["cards"]], d["alts"]
        self.policy.offered, self.policy.rerollable = offered, "REROLL" in alts
        a = self.ask("pick")
        n = len(offered)

        def alt(name: str) -> int:
            return n + next((i for i, x in enumerate(alts) if x.lower() == name.lower()), 0)
        if a == PICK_REROLL:
            print(f"  cards {offered}: reroll")
            cmd = alt("REROLL")
        elif a == PICK_SACRIFICE:
            print(f"  cards {offered}: sacrifice")
            cmd = alt("SACRIFICE")
        elif a == PICK_4 or a - PICK < min(n, 3):
            self.pending_pick = 3 if a == PICK_4 else a - PICK
            print(f"  cards {offered}: {offered[self.pending_pick]}")
            cmd = self.pending_pick
        else:
            print(f"  cards {offered}: skip")
            cmd = alt("Skip") if "Skip" in alts else 0
        self.act(f"pick {cmd}")

    def do_ancient(self, d: dict) -> bool:
        """Neow or an Act 2 Ancient: three relic options. False if the sim doesn't know one of them."""
        relics = [o.get("relic") for o in d["options"]]
        if d["id"] not in ANCIENTS or len(relics) != 3 or any(r not in RELICS | INERT_RELICS for r in relics):
            return False
        self.run.ancient, self.run.ancient_opts = d["id"], relics
        a = self.ask("ancient") - ANCIENT
        self.run.ancient, self.run.ancient_opts = None, []
        print(f"  {d['id']}: {relics[a]} of {relics}")
        self.act(f"option {a}")
        return True

    def do_event(self, d: dict) -> None:
        options = d["options"]
        if d["finished"] or not options or any(o["proceed"] for o in options):
            self.act(f"option {next((i for i, o in enumerate(options) if o['proceed']), 0)}")
        elif self.do_ancient(d):
            pass
        elif d["id"] in MODELED_EVENTS and len(options) == 1:  # one way on: Dense Vegetation's Fight, Self Help Book's leave
            print(f"  event {d['id']}: {options[0]['key'].rsplit('.', 1)[-1]}")
            self.act("option 0")
        elif d["id"] in MODELED_EVENTS:
            opts = _event_opts(d["id"], d, self.run)
            self.run.event, self.run.event_opts = d["id"], opts
            self.run.bridge_card = None
            if d.get("atRisk") in self.run.deck:
                self.run.bridge_card = self.run.deck.index(d["atRisk"])
            elif d["id"] == "SLIPPERY_BRIDGE":  # the policy reads run.deck[bridge_card]; an unmodeled card can't show
                self.run.event = None
            if len(opts) != len(options):  # the mod didn't send what the options need (The Future of Potions' types)
                self.run.event = None
            a = self.ask("event") if self.run.event else None
            a = _fallback_option(options) if a is None else {EVENT_3: 2, EVENT_4: 3}.get(a, a - EVENT)
            self.event_choice = (d["id"], opts[a]) if self.run.event else None  # its prompt or grid comes next
            self.run.event = None
            print(f"  event {d['id']}: {options[a]['key'].rsplit('.', 1)[-1]}")
            self.act(f"option {a}")
        else:
            a = _fallback_option(options)
            print(f"  event {d['id']} (not modeled): {options[a]['key'].rsplit('.', 1)[-1]}")
            self.act(f"option {a}")

    def do_shop(self, d: dict) -> None:
        self.run.shop = _shop(d)
        a = self.ask("shop")
        cmd = None
        if a == SHOP_THROW:  # Foul Potion at the merchant: +100 gold, still in the shop
            slot = self.run.potions.index("FOUL_POTION")
            print("  shop: throw a Foul Potion")
            self.act(f"potion {slot}")
            return
        if a == SHOP_REMOVE:
            self.pending_remove = CARD_IDS[self.ask("remove") - REMOVE]
            print(f"  shop: remove {self.pending_remove}")
            self.run.removals += 1
            cmd = "buy removal"
        elif a >= SHOP_COLORLESS_ACTION:
            slot = len(SHOP_SLOTS) + a - SHOP_COLORLESS_ACTION
            print(f"  shop: colorless {self.run.shop.cards[slot]}")
            cmd = f"buy card {slot}"
        elif a >= SHOP_RELIC:
            print(f"  shop: relic {self.run.shop.relics[a - SHOP_RELIC]}")
            cmd = f"buy relic {a - SHOP_RELIC}"
        elif a >= SHOP_POTION:
            print(f"  shop: potion {self.run.shop.potions[a - SHOP_POTION]}")
            cmd = f"buy potion {a - SHOP_POTION}"
        elif a != SHOP_LEAVE:
            print(f"  shop: card {self.run.shop.cards[a - SHOP]}")
            cmd = f"buy card {a - SHOP}"
        if cmd is None or not self.act(cmd):  # leaving, or the game refused the purchase
            self.act("proceed")

    def do_rest(self, d: dict) -> None:
        self.seen.add("rested")
        self.run.rest_opts = d["options"]
        a = self.ask("rest")
        self.run.rest_opts = []
        print(f"  rest ({self.run.hp}/{self.run.max_hp} HP): " + ("Kindle" if a == REST_KINDLE else "Clone" if a == REST_CLONE
              else f"Smith {CARD_IDS[a - SMITH]}" if a >= SMITH else REST_OPTIONS[a - REST]))
        if a in (REST_KINDLE, REST_CLONE):
            self.act("rest " + ("KINDLE" if a == REST_KINDLE else "CLONE"))
            return
        if a < SMITH:
            self.act(f"rest {REST_OPTIONS[a - REST]}")
            return
        deck = self.client.state()["player"]["deck"]
        i = next(i for i, c in enumerate(deck) if c["id"] == CARD_IDS[a - SMITH] and not c["upgraded"])
        self.act(f"rest SMITH {i}")

    def do_event_choice(self, choice: dict) -> None:
        """The chosen event option's own prompt: a card grid through the "grid" decision, a deck prompt through "deck"."""
        _, opt = self.event_choice
        options, up = choice["options"], choice.get("upgraded") or [False] * len(choice["options"])
        left = choice.get("left") or 1
        if opt.reward_cards:  # Brain Leech's Share Knowledge, Room Full of Cheese's Gorge
            cards = [c + "+" if u else c for c, u in zip(options, up)]
            self.run.grid, self.run.grid_picks, self.run.grid_min = [c for c in cards if base_id(c) in CARD_INDEX], left, left
            a = self.ask("grid") if self.run.grid else None
            self.run.grid = None
            i = 0 if a is None else next(i for i, c in enumerate(options) if c == CARD_IDS[a - REMOVE])
            print(f"  {choice['source']} (grid): {options[i]}")
            self.act(f"choose_deck {i}")
            return
        base = list(dict.fromkeys(o for o in options if o in CARD_INDEX))
        if opt.prompt == "enchant":
            self.run.enchant_offer, self.run.enchant_min, self.run._enchant_picks = (opt.enchant, opt.enchant_amount), 1, opt.prompt_n - left
        self.run.deck_prompt, self.run.deck_ids = (opt.prompt, left), base
        a = self.ask("deck") if base else None
        self.run.deck_prompt, self.run.deck_ids, self.run.enchant_offer = None, [], None
        i = 0 if a is None else _removal_index(options, up, CARD_IDS[a - REMOVE])
        print(f"  {choice['source']} ({opt.prompt}): {options[i]}")
        self.act(f"choose_deck {i}")

    def do_choice(self, choice: dict) -> None:
        options = choice["options"]
        if choice["kind"] == "deck" and self.event_choice and choice.get("source") == self.event_choice[0]:
            self.do_event_choice(choice)
            return
        ench = OBTAIN_ENCHANT.get(choice.get("source")) if choice["kind"] == "deck" else None
        kind = "enchant" if ench else OBTAIN_DECK.get(choice.get("source"), (None,))[0] if choice["kind"] == "deck" else None
        base = [o for o in options if o in CARD_INDEX]
        if kind and base:  # a relic's prompt: the run model picks one card at a time
            left = choice.get("left") or 1
            if ench:  # FromDeckForEnchantment: the offered cards are the enchantable ones; choose_done ends a 0-min prompt early
                name, amount, picks, least = ench
                self.run.enchant_offer, self.run.enchant_min, self.run._enchant_picks = (name, amount), least, picks - left
            self.run.deck_prompt, self.run.deck_ids = (kind, left), list(dict.fromkeys(base))
            a = self.ask("deck")
            self.run.deck_prompt, self.run.deck_ids, self.run.enchant_offer = None, [], None
            if a == ENCHANT_DONE:
                print(f"  {choice['source']} (enchant): done")
                self.act("choose_done")
                return
            card = CARD_IDS[a - REMOVE]
            i = _removal_index(options, choice.get("upgraded") or [False] * len(options), card)
            print(f"  {choice['source']} ({kind}): {options[i]}")
            self.act(f"choose_deck {i}")
            return
        i = _removal_index(options, choice.get("upgraded") or [False] * len(options), self.pending_remove)
        if self.pending_remove is None:
            print(f"  prompt: took {options[0]} of {len(options)}")
        self.pending_remove = None
        self.act(f"choose_option {i}")

    def do_treasure(self, d: dict) -> None:
        if not d["opened"]:
            self.act("chest")
        elif d.get("relics") and "relic" not in self.seen:
            self.seen.add("relic")
            print(f"  chest: {d['relics'][0]}" + ("" if d["relics"][0] in RELICS else " (not modeled)"))
            self.act("chest_relic 0")
        elif d["proceed"] and "relic" in self.seen:
            self.act("proceed")
        else:
            time.sleep(0.25)

    def do_map(self) -> None:
        self.event_choice = None
        if self.run.at_start:  # no choice to make: a new act opens on its Ancient
            print(f"act {self.client.state()['actIndex'] + 1}: entering the Ancient ({self.run.hp}/{self.run.max_hp} HP)")
            self.act(f"map {self.run.node.col} {self.run.node.row}")
            time.sleep(1.0)  # the room takes a moment to open
            return
        a = self.ask("path")
        if a >= DRINK:
            slot = drink_slot(a)
            print(f"  drank {self.run.potions[slot]}")
            self.act(f"potion {slot}")
            return
        node = next(n for n in self.run.node.children if n.col == a - PATH)
        print(f"floor {node.row}: {node.type}  ({self.run.hp}/{self.run.max_hp} HP, {self.run.gold} gold)")
        self.act(f"map {node.col} {node.row}")

    # --- the run ------------------------------------------------------------------------------------

    def play(self, restart: bool = True) -> bool:
        if restart:
            self.client.full_restart()
        idle_since = time.monotonic()
        while True:
            s = self.client.state()
            screen, details = s.get("screen"), s.get("details")
            if not s.get("inRun"):
                raise RuntimeError("the run ended unexpectedly")
            self.run.sync(s)
            if s["floor"] != self.floor:
                self.floor, self.seen = s["floor"], set()
            if screen in ("combat", "gameOver") or self.run.hp <= 0:
                if screen == "combat":
                    room = s["roomType"]
                    self.play_fight()
                    p = self.client.state()["player"]
                    if p["hp"] <= 0:
                        print(f"died in a {room} fight on floor {self.floor}")
                        return False
                    print(f"  won, {p['hp']}/{p['maxHp']} HP")
                    if room == "Boss":
                        act = self.client.state()["actIndex"]
                        print(f"Act {act + 1} cleared: {p['hp']}/{p['maxHp']} HP, {len(p['deck'])} cards, relics {sorted(self.run.relics)}")
                        if act == LAST_ACT:
                            return True
                        self.run.act = act + 1
                else:
                    print(f"died on floor {self.floor}")
                    return False
            elif screen == "rewards":
                self.do_rewards(s["rewards"])
            elif screen == "cardReward" and details:
                self.do_card_screen(details)
            elif screen == "choice":
                self.do_choice(s["choice"])
            elif screen == "event" and details:
                self.do_event(details)
            elif screen == "rest" and details:
                if "rested" not in self.seen and details["options"]:
                    self.do_rest(details)
                elif details["proceed"]:
                    self.act("proceed")
                else:
                    time.sleep(0.25)
            elif screen == "shop" and details:
                self.do_shop(details)
            elif screen == "treasure" and details:
                self.do_treasure(details)
            elif screen == "map":
                self.do_map()
            else:
                if time.monotonic() - idle_since > BUSY_LIMIT:
                    raise RuntimeError(f"stuck on screen {screen}: {json.dumps(s)[:600]}")
                time.sleep(0.25)
                continue
            idle_since = time.monotonic()


def live_run(model_path: str, run_model_path: str) -> bool:
    return LiveGame(model_path, run_model_path).play()
