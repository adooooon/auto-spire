"""Stage the paths a real run rarely reaches, in the live game, and compare them with the sim's rules.

Unlike a real run this uses debug commands (fight, event, room, gold). It prints one PASS or FAIL per check.
    python live_check.py --run-model models/ppo_sts2_sim_run_policy_v6pc.zip --model models/ppo_sts2_sim_act1_pc_v13c.zip
"""
from __future__ import annotations

import argparse
import random
import time
import traceback
from collections import Counter, defaultdict
from types import SimpleNamespace

import numpy as np

from env import (CARD_IDS, CHOOSE_DISCARD, CHOOSE_DONE, CHOOSE_DRAW, CHOOSE_GENERATED, CHOOSE_HAND, CHOOSE_SKIP, END_TURN, MAX_ENEMIES,
                 MAX_HAND, POTION_ACTION, STS2CombatEnv, _ready, potion_action)
from live import LiveGame, _cid, _event_opts
from sim.events import Option
from run_env import SHOP_THROW
from run_env import (ANCIENT, CARD_INDEX, REST_CLONE, OBS_DIM as RUN_OBS_DIM, PICK, PICK_REROLL, REMOVE, REST, REST_KINDLE, REST_OPTIONS,
                     SHOP_COLORLESS_ACTION, SMITH, POTION_SKIP, drink_action, potion_take_action)
from sim.act import COLORLESS_PRICE, OBTAIN_DECK, OBTAIN_ENCHANT, QUEST_CARD, SHOP_COLORLESS, SHOP_SLOTS, Run
from sim.cards import starter_deck, CARDS, COLORLESS_RARES, COLORLESS_UNCOMMONS, UPGRADABLE, base_id, enchantment
from sim.engine import SimClient
from sim.potions import USABLE
from sim.relics import ANCIENTS, DARV_SETS, INERT_RELICS, NEOW_CURSE, NEOW_PAIRS, NEOW_PARTNER, NEOW_POSITIVE, RELICS
from sim.validate import ids, load


def pile(p: dict, name: str) -> list[str]:
    return [c["id"] for c in p.get(name) or []]


def power(p: dict, name: str) -> int:
    return next((x["amount"] for x in p.get("powers") or [] if x["name"] == name), 0)


class Fixed:
    """A run model with a known answer, so a check takes live.py's own path: `pick(mask)` names the action, which the
    mask must allow."""

    def __init__(self, pick):
        self.pick = pick

    def predict(self, obs, action_masks, deterministic=True):
        a = self.pick(action_masks)
        assert obs.shape == (RUN_OBS_DIM,) and action_masks[a], f"action {a} is masked"
        return a, None


class FirstLegal(Fixed):
    """Stands in for a run model trained on an older observation layout (plan 2c grew it; Task 7 retrains): the first legal action."""

    def __init__(self):
        super().__init__(lambda m: int(np.flatnonzero(m)[0]))


def first_pick(mask) -> int:
    """The first modeled card offered; for any other decision (a potion reward) the last legal action, its skip."""
    picks = [k for k in range(PICK, PICK + 3) if mask[k]]
    return picks[0] if picks else int(np.flatnonzero(mask)[-1])


class Check:
    def __init__(self, game: LiveGame, only: str = ""):
        self.game, self.client = game, game.client
        if game.run_model.observation_space.shape != (RUN_OBS_DIM,):
            game.run_model = FirstLegal()
        self.results: list[tuple[str, bool, str]] = []
        self.staged: list[str] = []  # relics a check added with `relic`; taken off again after it
        self.only = only  # run just the checks whose name holds this, or any of "a|b"

    def do(self, cmd: str, settle: float = 0.3) -> dict:
        r = self.client.exec(cmd, settle=settle)
        assert "error" not in r and r.get("ok", True), f"{cmd}: {r}"
        return r

    def wait(self, test, what: str, timeout: float = 20.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            s = self.client.state()
            if test(s):
                return s
            time.sleep(0.2)
        raise AssertionError(f"timed out waiting for {what}; screen {s.get('screen')}")

    def run(self, name: str, fn) -> bool:
        """Run one check if it's selected; whether it ran and passed."""
        if not any(o in name for o in self.only.split("|")):
            return False
        try:
            fn()
            self.results.append((name, True, ""))
            print(f"PASS {name}", flush=True)
            return True
        except Exception as exc:  # noqa: BLE001 - one failed check must not hide the rest
            self.results.append((name, False, repr(exc)))
            print(f"FAIL {name}: {exc!r}", flush=True)
            traceback.print_exc()
            self.close_prompt()
            return False
        finally:
            for r in self.staged:
                self.client.exec(f"relic remove {r}", settle=0.3)
            self.staged = []

    def close_prompt(self) -> None:
        """Answer a prompt a failed check left open: an unanswered one wedges every fight after it."""
        for _ in range(12):
            choice = self.client.state().get("choice")
            if not choice:
                return
            self.client.exec({"hand_multi": "choose_done", "generated": "choose_skip"}.get(choice["kind"], "choose_option 0"), settle=0.5)

    # --- prompt cards, through the same env.step the combat model uses ----------------------------------

    def fight_with(self, card: str, discard: tuple[str, ...] = (), draw: tuple[str, ...] = ()) -> tuple:
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        for c in discard:
            self.do(f"card {c} Discard")
        for c in draw:
            self.do(f"card {c} Draw")
        self.do(f"card {card} Hand")
        self.do("energy 5")
        combat = self.client.wait_for(_ready, timeout=15.0)
        env = self.game.fight
        env._combat, env._steps = combat, 0
        hand = pile(combat["player"], "hand")
        assert card in hand, (card, hand)
        return env, combat, hand.index(card) * MAX_ENEMIES

    def finish_fight(self) -> None:
        self.do("win")
        self.wait(lambda s: s["screen"] != "combat", "the fight to end")

    def play_to_prompt(self, env, action: int, kind: str) -> dict:
        env.step(action)
        combat = env._combat
        assert (combat.get("choice") or {}).get("kind") == kind, combat.get("choice")
        return combat

    def burning_pact(self) -> None:
        env, _, a = self.fight_with("BURNING_PACT")
        combat = self.play_to_prompt(env, a, "hand")
        assert combat["choice"]["source"] == "BURNING_PACT", combat["choice"]
        assert env.action_masks()[CHOOSE_HAND]
        p = combat["player"]
        picked, size = pile(p, "hand")[0], len(pile(p, "hand"))
        env.step(CHOOSE_HAND)
        p = env._combat["player"]
        assert picked in pile(p, "exhaustPile"), pile(p, "exhaustPile")
        assert len(pile(p, "hand")) == size + 1, "exhausted 1, drew 2"
        self.finish_fight()

    def brand(self) -> None:
        env, combat, a = self.fight_with("BRAND")
        hp = combat["player"]["hp"]
        p = self.play_to_prompt(env, a, "hand")["player"]
        assert p["hp"] == hp - 1, "HP is lost before the prompt"
        picked = pile(p, "hand")[0]
        env.step(CHOOSE_HAND)
        p = env._combat["player"]
        assert picked in pile(p, "exhaustPile") and power(p, "StrengthPower") == 1, p.get("powers")
        self.finish_fight()

    def headbutt(self) -> None:
        env, combat, a = self.fight_with("HEADBUTT", ("STRIKE_IRONCLAD", "DEFEND_IRONCLAD"))
        hp = sum(e["hp"] for e in combat["enemies"])
        combat = self.play_to_prompt(env, a, "discard")
        assert sum(e["hp"] for e in combat["enemies"]) == hp - 9, "damage comes before the prompt"
        assert combat["choice"]["source"] == "HEADBUTT", combat["choice"]
        mask = env.action_masks()
        assert mask[CHOOSE_DISCARD + CARD_IDS.index("DEFEND_IRONCLAD")] and mask[CHOOSE_DISCARD + CARD_IDS.index("STRIKE_IRONCLAD")]
        env.step(CHOOSE_DISCARD + CARD_IDS.index("DEFEND_IRONCLAD"))
        before = Counter(pile(env._combat["player"], "hand"))
        self.do("draw 1", settle=0.5)
        after = Counter(pile(self.client.wait_for(_ready, timeout=15.0)["player"], "hand"))
        assert after - before == Counter(["DEFEND_IRONCLAD"]), "the chosen card is on top of the draw pile"
        self.finish_fight()

    # --- the five modeled events: each option's numbers must match Run.start_event ------------------------

    def leave_rewards(self) -> None:
        """A staged fight's rewards screen stays on the overlay stack, under the map too, and the debug `event` opens
        beneath it (the screen reads "rewards"). Entering a room with `room` clears it, so pass through a shop."""
        if self.client.state()["screen"] == "rewards":
            self.do("proceed")
            self.wait(lambda s: s["screen"] == "map", "the map")
            self.do("close_map")
            self.do("room Shop", settle=0.5)
            self.wait(lambda s: s["screen"] == "shop", "the shop")
            self.do("proceed")
            self.wait(lambda s: s["screen"] == "map", "the map")

    def open_event(self, event: str) -> dict:
        self.leave_rewards()
        self.do("close_map")
        self.do(f"event {event}", settle=0.5)
        s = self.wait(lambda s: s["screen"] == "event" and s.get("details") and s["details"]["id"] == event
                      and s["details"].get("options") and not s["details"]["finished"], f"event {event}")
        return s

    def leave_event(self) -> None:
        """Answer whatever the event left behind, as a run would, until the map opens."""
        g = self.game
        g.seen = set()
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            s = self.client.state()
            g.run.sync(s)
            if s["screen"] == "map":
                return
            if s["screen"] == "event" and s.get("details"):
                g.do_event(s["details"])
            elif s["screen"] == "rewards":
                g.do_rewards(s["rewards"])
            elif s["screen"] == "choice":
                g.do_choice(s["choice"])
            elif s["screen"] == "combat":  # an event's fight (Dense Vegetation): won by console, its rewards follow
                self.finish_fight()
            elif s["screen"] == "cardReward" and s.get("details"):  # Glass Eye's offers: take the first modeled card
                model, g.run_model = g.run_model, Fixed(first_pick)
                try:
                    g.do_card_screen(s["details"])
                finally:
                    g.run_model = model
            else:
                time.sleep(0.2)
        raise AssertionError(f"never got back to the map from {s['screen']}")

    def event_option(self, event: str, option: int, expect=None, setup=None, tag: str = "") -> None:
        """Choose `option` live and answer what it leaves (prompt, grid, rewards, fight) through live.py, as a run would. The
        HP, max HP, gold, relic and deck changes must be what _event_opts' Option says (a bag relic can move HP and gold, a
        fight moves HP and pays its rewards: those are left out)."""
        def check():
            self.do("heal 999")
            if event == "SLIPPERY_BRIDGE":
                self.do("card INFLAME Deck")
            if setup:
                setup()
            s = self.open_event(event)
            d, before = s["details"], s["player"]
            g = self.game
            g.run.sync(s)
            opt = _event_opts(event, d, g.run)[option]
            assert opt.available, (event, option, d["options"])
            g.event_choice = (event, opt)
            self.do(f"option {option}", settle=0.5)
            page = (d["finished"], [o["key"] for o in d["options"]])
            self.wait(lambda s: s["screen"] != "event" or not s.get("details")
                      or (s["details"]["finished"], [o["key"] for o in s["details"]["options"]]) != page
                      or (s["player"]["hp"], s["player"]["gold"]) != (before["hp"], before["gold"]), "the option to land")
            if event == "SLIPPERY_BRIDGE" and option == 1:  # hold on again costs 1 more, then let the card go
                s = self.wait(lambda s: s["player"]["hp"] != before["hp"], "the option to take effect")
                assert before["hp"] - s["player"]["hp"] == opt.hp_loss and s["details"]["vars"]["HpLoss"] == opt.hp_loss + 1, s["details"]
                self.do("option 0", settle=0.5)
            self.leave_event()
            time.sleep(1.0)
            if opt.fight:  # the fight's rewards screen stays on the overlay stack under the map: surface it, then clear it
                self.do("close_map", settle=0.5)
            self.leave_rewards()
            s = self.client.state()
            p = s["player"]
            deck0, deck1 = [_cid(c) for c in before["deck"]], [_cid(c) for c in p["deck"]]
            if not opt.fight and opt.relic != "BAG" and event != "SLIPPERY_BRIDGE":
                max_hp = before["maxHp"] + opt.max_hp
                assert p["maxHp"] == max_hp, ("maxHp", before["maxHp"], p["maxHp"], opt)
                assert p["hp"] == min(max_hp, before["hp"] - opt.hp_loss + opt.heal + max(opt.max_hp, 0)), ("hp", before["hp"], p["hp"], opt)
            if opt.relic != "BAG" and not opt.fight:  # a fight's Monster-room rewards pay gold too
                assert p["gold"] - before["gold"] == int(opt.gold), ("gold", before["gold"], p["gold"], opt)
            held = [r["id"] for r in p["relics"]]
            if opt.relic == "BAG":  # a bag relic (2 for Ranwid's relic), less a traded one
                assert len(held) == len(before["relics"]) + opt.relic_n - bool(opt.relic_lost), (before["relics"], held)
            elif opt.relic:
                assert opt.relic in held, (opt.relic, held)
            if opt.relic_lost:
                assert opt.relic_lost not in held, (opt.relic_lost, held)
            if opt.potion:
                assert opt.potion in s["potionSlots"], s["potionSlots"]
            if opt.downgrade:
                ups = sum(c["upgraded"] for c in before["deck"])
                assert sum(c["upgraded"] for c in p["deck"]) == ups - (ups > 0), (before["deck"], p["deck"])
            n_card = 2 if (event, option) == ("ZEN_WEAVER", 0) else 1  # Breathing Techniques adds 2 Enlightenment
            if opt.card and opt.card != QUEST_CARD:  # an added card or curse, or a transform's fixed result
                assert Counter(map(base_id, deck1))[opt.card] == Counter(map(base_id, deck0))[opt.card] + n_card, (opt.card, deck1)
            size = len(deck0) + n_card * (opt.card is not None and opt.prompt != "transform" and opt.card != QUEST_CARD)
            if opt.reward_type and not opt.reward_cards:  # Infested Automaton: one card of that kind, straight to the deck
                assert len(deck1) == size + 1, (deck0, deck1)
            if opt.prompt == "remove":
                assert len(deck1) == size - opt.prompt_n, (len(deck0), len(deck1), opt)
            elif opt.prompt == "transform":
                assert len(deck1) == size and deck1 != deck0, (deck0, deck1)
            elif opt.prompt == "upgrade":
                assert sum(c["upgraded"] for c in p["deck"]) == sum(c["upgraded"] for c in before["deck"]) + 1, p["deck"]
            elif opt.prompt == "enchant":
                assert sum(bool(c.get("enchantment")) for c in p["deck"]) == sum(bool(c.get("enchantment")) for c in before["deck"]) + 1
            elif opt.reward_cards and not opt.colorless and opt.trade_slot is None:  # a grid
                assert len(deck1) == size + opt.reward_picks, (len(deck0), len(deck1), opt)
            if opt.trade_slot is not None:
                assert s["potionSlots"][opt.trade_slot] is None, s["potionSlots"]
            if expect:
                expect(before, p, d, s)
        self.run(f"event {event} option {option}{tag}", check)

    def give(self, *cmds: str):
        """A setup for event_option: console commands run before the event opens."""
        def setup():
            if any(c.startswith("potion ") for c in cmds):
                self.clear_potions()
            for c in cmds:
                self.do(c, settle=0.5)
        return setup

    def tablet(self) -> None:
        """Tablet of Truth through 2 Deciphers (3, then 6 max HP, one random upgrade each), then Give Up at the third page."""
        self.strip()
        self.do("heal 999")
        s = self.open_event("TABLET_OF_TRUTH")
        g = self.game
        for k, cost in enumerate((3, 6, 12)):
            g.run.sync(s)
            d, p = s["details"], s["player"]
            opts = _event_opts("TABLET_OF_TRUTH", d, g.run)
            assert (g.run.tablet_page, -opts[0].max_hp) == ((0, 1, 2)[k], cost) and len(opts) == 2, (g.run.tablet_page, opts)
            if k == 2:
                assert opts[1] == Option(), opts
                self.do("option 1", settle=0.5)  # Give Up
                break
            ups = sum(c["upgraded"] for c in p["deck"])
            self.do("option 0", settle=0.5)
            s = self.wait(lambda s: s["player"]["maxHp"] == p["maxHp"] - cost and s.get("details") and s["details"]["options"]
                          and s["details"]["options"][0]["key"] != d["options"][0]["key"], f"Decipher {k + 1}")
            assert sum(c["upgraded"] for c in s["player"]["deck"]) == ups + 1, s["player"]["deck"]
        self.leave_event()

    def event_relics(self) -> None:
        """Bone Tea upgrades the first hand, Ember Tea gives 2 Strength, Tea of Discourtesy shuffles 2 Dazed in (first fight only);
        Chosen Cheese gives 1 max HP after each fight."""
        self.strip()
        relics = ("BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY", "CHOSEN_CHEESE")
        for r in relics:
            self.do(f"relic {r}", settle=0.5)
        self.staged += list(relics)
        m0 = self.client.state()["player"]["maxHp"]
        for k in range(2):
            self.do("fight NIBBITS_WEAK", settle=0.5)
            p = self.client.wait_for(_ready, timeout=30.0)["player"]
            hand = [c for c in p["hand"] if c["id"] in UPGRADABLE]
            assert all(c["upgraded"] for c in hand) == (k == 0) or not hand, (k, p["hand"])
            assert power(p, "StrengthPower") == 2, p["powers"]
            assert (pile(p, "hand") + pile(p, "drawPile")).count("DAZED") == (2 if k == 0 else 0), (k, pile(p, "drawPile"))
            self.finish_fight()
            self.leave_rewards()
            assert self.client.state()["player"]["maxHp"] == m0 + k + 1, (m0, k)

    def event_cards(self) -> None:
        """Peck, Toric Toughness (its Block again next turn) and Spore Mind, played live and in the sim from the same state."""
        for card in ("PECK", "TORIC_TOUGHNESS", "SPORE_MIND"):
            env, combat, a = self.fight_with(card)
            env, senv = self.mirror(combat, [a, END_TURN])
            lp, sp = env._combat["player"], senv._combat["player"]
            assert (lp["hp"], lp["block"]) == (sp["hp"], sp["block"]), (card, lp["block"], sp["block"])
            assert [e["hp"] for e in env._combat["enemies"]] == [e["hp"] for e in senv._combat["enemies"]], card
            self.same_piles(env, senv)
            self.finish_fight()

    def act2_events(self) -> None:
        """The 6 shared events also play in Act 2: the same checks after `act 2` (its Ancient answered first)."""
        def to_act2():
            self.do("act 2", settle=3.0)
            self.leave_event()
            assert self.client.state()["actIndex"] == 1
        if not self.run("to Act 2", to_act2):
            return
        for event, option, setup in (("BRAIN_LEECH", 0, None), ("BRAIN_LEECH", 1, None), ("ROOM_FULL_OF_CHEESE", 0, None),
                                     ("ROOM_FULL_OF_CHEESE", 1, None), ("SELF_HELP_BOOK", 1, None),
                                     ("TEA_MASTER", 0, self.give("gold 200")), ("THE_FUTURE_OF_POTIONS", 0, self.give("potion FIRE_POTION", "potion BLOCK_POTION")),
                                     ("THIS_OR_THAT", 0, None), ("THIS_OR_THAT", 1, None)):
            self.event_option(event, option, None, setup, tag=" (Act 2)")
        # The Act 2 events plan: every option of the 16 Act 2 events, then the pages, the knight and the new pieces.
        rich, potion = self.give("gold 300"), self.give("potion FIRE_POTION")
        trade = self.relics("ANCHOR", "VAJRA", "PEN_NIB", "NUNCHAKU", "HAPPY_FLOWER")
        for event, option, setup, expect in (
                ("AMALGAMATOR", 0, None, None), ("AMALGAMATOR", 1, None, None),
                ("INFESTED_AUTOMATON", 0, None, None), ("INFESTED_AUTOMATON", 1, None, None),
                ("LOST_WISP", 0, None, None), ("LOST_WISP", 1, None, None),
                ("RANWID_THE_ELDER", 0, self.both(rich, potion, trade), None), ("RANWID_THE_ELDER", 1, self.both(rich, potion, trade), None),
                ("RANWID_THE_ELDER", 2, self.both(rich, potion, trade), None),
                ("RELIC_TRADER", 0, trade, None), ("RELIC_TRADER", 1, trade, None), ("RELIC_TRADER", 2, trade, None),
                ("BUGSLAYER", 0, None, None), ("BUGSLAYER", 1, None, None),
                ("SPIRIT_GRAFTER", 0, None, None), ("SPIRIT_GRAFTER", 1, None, None),
                ("ZEN_WEAVER", 0, rich, None), ("ZEN_WEAVER", 1, rich, None), ("ZEN_WEAVER", 2, rich, None),
                ("COLOSSAL_FLOWER", 0, None, None), ("FIELD_OF_MAN_SIZED_HOLES", 0, None, None), ("FIELD_OF_MAN_SIZED_HOLES", 1, None, None),
                ("POTION_COURIER", 0, self.give("potion FIRE_POTION"), None), ("POTION_COURIER", 1, self.give("potion FIRE_POTION"), None),
                ("STONE_OF_ALL_TIME", 0, potion, None), ("STONE_OF_ALL_TIME", 1, potion, None),
                ("SYMBIOTE", 0, None, None), ("SYMBIOTE", 1, None, None),
                ("DOLL_ROOM", 0, None, self.doll), ("DOLL_ROOM", 1, None, self.doll), ("DOLL_ROOM", 2, None, self.doll),
                ("THE_LANTERN_KEY", 0, None, None),
                ("WELCOME_TO_WONGOS", 0, rich, None), ("WELCOME_TO_WONGOS", 1, rich, None), ("WELCOME_TO_WONGOS", 2, rich, None),
                ("WELCOME_TO_WONGOS", 3, self.both(rich, lambda: self.client.set_deck(starter_deck() + ["SHRUG_IT_OFF+"])), None)):
            self.event_option(event, option, expect, self.both(self.strip, setup) if setup else self.strip)  # no bag relic left over
        self.run("Act 2 event: Colossal Flower to Pollinous Core", self.flower)
        self.run("Act 2 event: The Lantern Key's knight and its key", self.lantern)
        self.run("Act 2 pieces: Pollinous Core, Daughter of the Wind, Lost Wisp, Mr. Struggles", self.act2_relics)
        self.run("Act 2 pieces: Perfect Fit, Vigorous, Corrupted", self.act2_enchants)
        self.run("Act 2 pieces: Enlightenment, Exterminate, Metamorphosis, Squash", self.act2_cards)
        self.run("Act 2 pieces: Foul Potion in a fight", self.foul_fight)
        self.run("Act 2 pieces: Foul Potion thrown in a shop", self.foul_shop)
        self.run("Act 2 pieces: Bing Bong copies a card reward", self.bing_bong)
        self.run("Act 2 pieces: Wongo's Mystery Ticket after 5 fights", self.ticket)

    def relics(self, *names: str):
        """A setup that adds relics with `relic`; they come off again after the check."""
        def setup():
            for r in names:
                self.staged.append(r)
                self.do(f"relic {r}", settle=0.3)
        return setup

    @staticmethod
    def both(*setups):
        def setup():
            for f in setups:
                f()
        return setup

    @staticmethod
    def doll(before, p, d, s):
        from sim.act import DOLLS
        new = Counter(r["id"] for r in p["relics"]) - Counter(r["id"] for r in before["relics"])
        assert list(new) and set(new) <= set(DOLLS), new

    def flower(self) -> None:
        """Reach Deeper twice (5, then 6 damage; the options follow the digs), then Pollinous Core (7 damage, the relic)."""
        self.do("heal 999")
        s = self.open_event("COLOSSAL_FLOWER")
        g = self.game
        for dig in range(3):
            g.run.sync(s)
            p, d = s["player"], s["details"]
            opts = _event_opts("COLOSSAL_FLOWER", d, g.run)
            assert g.run.flower_digs == dig and opts == Run._flower_opts(g.run), (dig, opts)
            self.do("option 1", settle=0.5)
            s = self.wait(lambda s: s["player"]["hp"] == p["hp"] - opts[1].hp_loss, f"dig {dig + 1}")
        assert "POLLINOUS_CORE" in {r["id"] for r in s["player"]["relics"]}, s["player"]["relics"]
        self.staged.append("POLLINOUS_CORE")
        self.leave_event()

    def lantern(self) -> None:
        """Keep the Key: one Fight option; the knight (101 HP, Strength and Plating 6) fights in the event; after the win
        (by console) the rewards hold the Lantern Key as a special card reward, which live.py offers the run model."""
        self.do("heal 999")
        s = self.open_event("THE_LANTERN_KEY")
        self.do("option 1", settle=0.5)
        s = self.wait(lambda s: s.get("details") and len(s["details"]["options"]) == 1, "the Keep the Key page")
        g = self.game
        g.run.sync(s)
        assert _event_opts("THE_LANTERN_KEY", s["details"], g.run) == [Option(fight=True, card=QUEST_CARD)], s["details"]
        self.do("option 0", settle=1.0)
        c = self.client.wait_for(_ready, timeout=30.0)
        (k,) = [e for e in c["enemies"] if e.get("isAlive")]
        assert (k["modelId"], k["maxHp"], power(k, "StrengthPower"), power(k, "PlatingPower")) == ("MYSTERIOUS_KNIGHT", 101, 6, 6), k
        self.finish_fight()
        s = self.wait(lambda s: s["screen"] == "rewards", "the rewards")
        assert "SpecialCardReward" in [r["type"] for r in s["rewards"]], s["rewards"]
        model, g.run_model = g.run_model, Fixed(first_pick)  # take the cards (the key too), skip the potions
        try:
            self.leave_event()
        finally:
            g.run_model = model
        assert "LANTERN_KEY" in pile(self.client.state()["player"], "deck"), pile(self.client.state()["player"], "deck")

    def act2_relics(self) -> None:
        """Each relic in a fight, against the sim from the same live state: play a Strike, end the turn, then another turn."""
        for relic in ("POLLINOUS_CORE", "DAUGHTER_OF_THE_WIND", "LOST_WISP", "MR_STRUGGLES"):
            env, c = self.relic_fight(relic)
            hand = pile(c["player"], "hand")
            if relic == "LOST_WISP":
                self.do("card INFLAME Hand")
                c = self.client.wait_for(_ready, timeout=15.0)
                hand = pile(c["player"], "hand")
            first = hand.index("INFLAME" if relic == "LOST_WISP" else "STRIKE_IRONCLAD") * MAX_ENEMIES
            env, senv = self.mirror(c, [first, END_TURN, END_TURN])
            self.same_enemies(env, senv)
            self.finish_fight()

    @staticmethod
    def same_enemies(env, senv) -> None:
        lp, sp = env._combat["player"], senv._combat["player"]
        assert (lp["hp"], lp["block"]) == (sp["hp"], sp["block"]), ((lp["hp"], lp["block"]), (sp["hp"], sp["block"]))
        assert [(e["hp"], e["block"]) for e in env._combat["enemies"]] == [(e["hp"], e["block"]) for e in senv._combat["enemies"]]
        assert len(pile(lp, "hand")) == len(pile(sp, "hand")), (pile(lp, "hand"), pile(sp, "hand"))

    def act2_enchants(self) -> None:
        """A Vigorous 8 and a Corrupted Strike played live and in the sim; Perfect Fit through Field's prompt is the event check."""
        for name, amount in (("VIGOROUS", 8), ("CORRUPTED", 1)):
            env, c = self.relic_fight()
            i = pile(c["player"], "hand").index("STRIKE_IRONCLAD")
            self.do(f"enchant {name} {amount} {i}", settle=0.5)
            c = self.client.wait_for(_ready, timeout=15.0)
            assert c["player"]["hand"][i].get("enchantment") == name, c["player"]["hand"][i]
            env, senv = self.mirror(c, [i * MAX_ENEMIES])
            self.same_enemies(env, senv)
            self.finish_fight()

    def act2_cards(self) -> None:
        """Each card played live and in the sim from the same state. Metamorphosis shuffles random Attacks in: only their count."""
        for card in ("ENLIGHTENMENT", "EXTERMINATE", "METAMORPHOSIS", "SQUASH"):
            self.client.set_deck(starter_deck())
            env, combat, a = self.fight_with(card)
            env, senv = self.mirror(combat, [a])
            self.same_enemies(env, senv)
            if card == "METAMORPHOSIS":
                lp, sp = env._combat["player"], senv._combat["player"]
                assert len(pile(lp, "drawPile")) == len(pile(sp, "drawPile")), (pile(lp, "drawPile"), pile(sp, "drawPile"))
            else:
                self.same_piles(env, senv)
            self.finish_fight()

    def foul_fight(self) -> None:
        """12 to everyone, the player too."""
        combat = self.potion_fight(("FOUL_POTION",))
        env, senv = self.mirror(combat, [POTION_ACTION])
        self.same_enemies(env, senv)
        self.finish_fight()

    def foul_shop(self) -> None:
        """At a merchant the run policy may throw it (SHOP_THROW): live.py's do_shop sends it as `potion <slot>`; +100 gold."""
        self.clear_potions()
        self.do("potion FOUL_POTION", settle=0.5)
        s = self.open_shop()
        g, gold = self.game, s["player"]["gold"]
        g.run.sync(s)
        model, g.run_model = g.run_model, Fixed(lambda m: SHOP_THROW)
        try:
            g.do_shop(s["details"])
        finally:
            g.run_model = model
        s = self.wait(lambda s: "FOUL_POTION" not in s["potionSlots"], "the throw")
        assert s["player"]["gold"] == gold + 100 and s["screen"] == "shop", (gold, s["player"]["gold"], s["screen"])
        self.do("proceed")
        self.wait(lambda s: s["screen"] == "map", "the map")

    def bing_bong(self) -> None:
        """Bing Bong: a card taken from a reward comes with a copy."""
        self.strip()
        self.staged.append("BING_BONG")
        self.do("relic BING_BONG", settle=0.5)
        n = Counter(pile(self.client.state()["player"], "deck"))
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        self.finish_fight()
        s = self.wait(lambda s: s["screen"] == "rewards", "the rewards")
        g = self.game
        model, g.run_model = g.run_model, Fixed(first_pick)
        try:
            self.leave_event()
        finally:
            g.run_model = model
        new = Counter(pile(self.client.state()["player"], "deck")) - n
        assert len(new) == 1 and list(new.values()) == [2], new

    def ticket(self) -> None:
        """Wongo's Mystery Ticket: nothing after 4 fights, 3 relics on the 5th fight's rewards."""
        self.strip()
        self.staged.append("WONGOS_MYSTERY_TICKET")
        self.do("relic WONGOS_MYSTERY_TICKET", settle=0.5)
        for k in range(5):
            n = len(self.client.state()["player"]["relics"])
            self.do("fight NIBBITS_WEAK", settle=0.5)
            self.client.wait_for(_ready, timeout=30.0)
            self.finish_fight()
            s = self.wait(lambda s: s["screen"] == "rewards", "the rewards")
            relics = [r for r in s["rewards"] if r["type"] == "RelicReward"]
            assert len(relics) == (3 if k == 4 else 0), (k, s["rewards"])
            self.staged += [r["relic"] for r in relics]
            self.leave_rewards()

    @staticmethod
    def gained(card: str):
        def test(before, p, d, s):
            assert (Counter(pile(p, "deck")) - Counter(pile(before, "deck"))) == Counter([card]), pile(p, "deck")
        return test

    @staticmethod
    def lost_at_risk(before, p, d, s):
        assert (Counter(map(_cid, before["deck"])) - Counter(map(_cid, p["deck"]))) == Counter([d["atRisk"]]), d.get("atRisk")

    @staticmethod
    def sword(before, p, d, s):
        assert "SWORD_OF_STONE" in {r["id"] for r in p["relics"]}, p["relics"]

    # --- colorless cards: their prompts, Hand of Greed's gold, the shop's colorless slots -------------------

    def colorless_prompt(self, card: str, answers, draw: tuple[str, ...] = ()) -> None:
        """Play `card` live and in the sim from the same state, through the same env.step actions: `answers` maps each
        open prompt to the next action. Both must ask the same prompt, allow the action, and end with the same hand
        (ids and costs), piles and energy."""
        env, combat, a = self.fight_with(card, draw=draw)
        self.same_piles(*self.mirror(combat, [a, *answers]))
        self.finish_fight()

    def mirror(self, combat: dict, actions) -> tuple:
        """Load `combat` (the live state) into the sim and take the same env.step actions on both. An action is an int,
        or a function of the open live prompt that names its answer. Before each action both must show the same prompt
        (kind, source, picks left) and the same mask, which must allow it. (live env, sim env) after."""
        env = self.game.fight
        env._combat, env._steps = combat, 0
        sim = SimClient()
        sim._combat = load(combat, defaultdict(list))
        senv = STS2CombatEnv(client=sim)
        senv._combat = sim.combat()
        for act in actions:
            live, mine = env._combat.get("choice"), senv._combat.get("choice")
            assert bool(live) == bool(mine), (live, mine)
            if live:
                key = lambda c: (c["kind"], c["source"], c.get("left") if c["kind"] == "hand_multi" else None)  # noqa: E731
                assert key(live) == key(mine), (live, mine)
                if live["kind"] == "generated":  # new random cards: the sim offers what the game offered
                    offered = ids({"id": i, "upgraded": u, "cost": 0} for i, u in zip(live["options"], live["upgraded"]))
                    sim._combat._options = mine["options"] = offered
                elif live["kind"] == "draw":  # an unmodeled card (Spoils Map) is a Wound in the sim
                    assert sorted(ids({"id": i, "upgraded": u, "cost": 1} for i, u in zip(live["options"], live["upgraded"]))) \
                        == sorted(mine["options"]), (live, mine)
            act = act if isinstance(act, int) else act(live)
            lm, sm = env.action_masks(), senv.action_masks()
            assert lm[act] and sm[act], (act, live)
            # ...which the sim's draw mask offers and the live one can't.
            if live and live["kind"] == "draw" and any(i not in CARDS for i in live["options"]):
                sm[CHOOSE_DRAW + CARD_IDS.index("WOUND")] = lm[CHOOSE_DRAW + CARD_IDS.index("WOUND")]
            assert (lm == sm).all(), ("masks differ", np.flatnonzero(lm != sm), live, mine)
            info = env.step(act)[-1]
            assert not info.get("aborted"), info
            senv.step(act)
        return env, senv

    @staticmethod
    def same_piles(env, senv) -> None:
        """No prompt left open, and the same hand (ids and costs), piles and energy."""
        assert not env._combat.get("choice") and not senv._combat.get("choice"), (env._combat.get("choice"), senv._combat.get("choice"))
        p, s = env._combat["player"], senv._combat["player"]
        # Discovery's pick is free. Unmodeled cards (Spoils Map) are Wounds in the sim: their cost isn't compared.
        hand = lambda q: [(i, c["cost"] if i != "WOUND" else None) for i, c in zip(ids(q["hand"]), q["hand"])]  # noqa: E731
        assert hand(p) == hand(s), (hand(p), hand(s))
        assert ids(p["drawPile"]) == ids(s["drawPile"])[::-1], (ids(p["drawPile"]), ids(s["drawPile"]))  # live: top first
        for k in ("discardPile", "exhaustPile"):
            assert ids(p[k]) == ids(s[k]), (k, ids(p[k]), ids(s[k]))
        assert p["energy"] == s["energy"], (p["energy"], s["energy"])

    # --- potions in a fight: each from the same live state in the sim, through the potion action -----------------

    def potion_fight(self, potions: tuple[str, ...], hand: tuple[str, ...] = (), draw: tuple[str, ...] = (),
                     discard: tuple[str, ...] = ()) -> dict:
        """A fresh fight holding exactly `potions` (slots 0 on), with these cards added, at 5 energy."""
        self.clear_potions()
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        for c in discard:
            self.do(f"card {c} Discard")
        for c in draw:
            self.do(f"card {c} Draw")
        for c in hand:
            self.do(f"card {c} Hand")
        for pid in potions:
            self.do(f"potion {pid}", settle=0.5)
        self.do("energy 5")
        return self.client.wait_for(lambda c: _ready(c) and c["potionSlots"][:len(potions)] == list(potions), timeout=15.0)

    def potion_prompt(self, potion: str, answers, **cards) -> None:
        """Drink `potion` (slot 0) live and in the sim and answer its prompt the same way; then as colorless_prompt."""
        combat = self.potion_fight((potion,), **cards)
        self.same_piles(*self.mirror(combat, [POTION_ACTION, *answers]))
        self.finish_fight()

    def clarity(self) -> None:
        """Clarity draws 1 now and 1 more on each of the next 3 turns (ClarityPower 3, -1 after each turn's draw)."""
        env, senv = self.mirror(self.potion_fight(("CLARITY",)), [POTION_ACTION])
        sizes = [len(env._combat["player"]["hand"])]
        for _ in range(4):
            assert len(env._combat["player"]["hand"]) == len(senv._combat["player"]["hand"]), (sizes, senv._combat["player"]["hand"])
            env.step(END_TURN)
            senv.step(END_TURN)
            sizes.append(len(env._combat["player"]["hand"]))
        assert sizes == [6, 6, 6, 6, 5] and len(senv._combat["player"]["hand"]) == 5, sizes
        self.finish_fight()

    def gigantification(self) -> None:
        """Gigantification triples both hits of Twin Strike, then is gone."""
        combat = self.potion_fight(("GIGANTIFICATION_POTION",), hand=("TWIN_STRIKE",))
        hit = 3 * (5 + power(combat["player"], "StrengthPower"))  # Girya's Lift, if taken earlier, adds Strength
        hp = combat["enemies"][0]["hp"]
        twin = pile(combat["player"], "hand").index("TWIN_STRIKE") * MAX_ENEMIES
        env, senv = self.mirror(combat, [POTION_ACTION, twin])
        live, mine = env._combat["enemies"][0]["hp"], senv._combat["enemies"][0]["hp"]
        assert hp - live == hp - mine == 2 * hit, (hp, live, mine, hit)
        assert not power(env._combat["player"], "GigantificationPower") and not power(senv._combat["player"], "GigantificationPower")
        self.finish_fight()

    def fairy(self) -> None:
        """After Fruit Juice a lethal hit leaves Fairy in a Bottle's heal, Heal(max(MaxHp * 0.3, 1)) truncated: 25, not 26,
        at a fresh run's 85 max HP (the events before can raise it). Its slot empties and the fight goes on."""
        env, senv = self.mirror(self.potion_fight(("FRUIT_JUICE", "FAIRY_IN_A_BOTTLE")), [POTION_ACTION])
        assert not env.action_masks()[POTION_ACTION + MAX_ENEMIES], "Fairy in a Bottle is never drunk"
        p = env._combat["player"]
        heal = p["maxHp"] * 3 // 10
        hit = env._combat["enemies"][0]["intent"]["intents"][0]
        assert hit["type"] == "Attack" and not p["block"], (hit, p["block"])
        self.do(f"damage {p['hp'] - 1} 0")  # creature 0 is the player
        combat = self.client.wait_for(lambda c: _ready(c) and c["player"]["hp"] == 1, timeout=15.0)
        env, senv = self.mirror(combat, [END_TURN])
        live, mine = env._combat, senv._combat
        assert live.get("inCombat") and mine.get("inCombat"), "the fight goes on"
        assert live["player"]["hp"] == mine["player"]["hp"] == heal, (live["player"]["hp"], mine["player"]["hp"], p["maxHp"])
        assert live["potionSlots"] == mine["potionSlots"] == [None, None, None], (live["potionSlots"], mine["potionSlots"])
        self.finish_fight()

    def snecko_oil(self) -> None:
        """Snecko Oil draws 7 and gives each card in hand a random cost from 0 to 3."""
        env, senv = self.mirror(self.potion_fight(("SNECKO_OIL",), draw=("STRIKE_IRONCLAD",) * 3), [POTION_ACTION])
        hand = env._combat["player"]["hand"]
        assert len(hand) == len(senv._combat["player"]["hand"]) == 10, (pile(env._combat["player"], "hand"), senv._combat["player"]["hand"])
        costs = [c["cost"] for c in hand if c["id"] in CARDS and CARDS[c["id"]].cost >= 0]  # not Unplayable (Spoils Map)
        assert all(0 <= x <= 3 for x in costs), (costs, pile(env._combat["player"], "hand"))
        self.finish_fight()

    def entropic_brew_fight(self) -> None:
        """Entropic Brew in slot 0 beside a held potion: the two open slots fill, the held one stays."""
        env, _ = self.mirror(self.potion_fight(("ENTROPIC_BREW", "BLOCK_POTION")), [POTION_ACTION])
        slots = env._combat["potionSlots"]
        assert slots[1] == "BLOCK_POTION" and all(x in USABLE for x in slots), slots
        self.finish_fight()

    # --- potions between fights, through LiveGame.do_map --------------------------------------------------------

    def drink_on_map(self, potion: str) -> tuple[dict, dict]:
        """Hold just `potion`, open the map, and drink it through LiveGame.do_map with the run policy's drink action
        (its mask must allow it). (state before, state after); run.potions must follow the game's slots."""
        self.clear_potions()
        self.do(f"potion {potion}", settle=0.5)
        if self.client.state()["screen"] != "map":
            self.do("fight NIBBITS_WEAK", settle=0.5)
            self.client.wait_for(_ready, timeout=30.0)
            self.finish_fight()
            self.wait(lambda s: s["screen"] == "rewards", "the rewards")
            self.do("proceed")
        before = self.wait(lambda s: s["screen"] == "map" and s["potionSlots"][0] == potion, "the map")
        g = self.game
        g.run.sync(before)
        model, g.run_model = g.run_model, Fixed(lambda m: drink_action(0))
        try:
            g.do_map()
        finally:
            g.run_model = model
        after = self.wait(lambda s: s["potionSlots"][0] != potion or s["potionSlots"][1], "the drink")
        time.sleep(1.0)
        after = self.client.state()
        g.run.sync(after)
        assert g.run.potions == after["potionSlots"], (g.run.potions, after["potionSlots"])
        return before, after

    def fruit_juice_map(self) -> None:
        before, after = self.drink_on_map("FRUIT_JUICE")
        b, a = before["player"], after["player"]
        assert (a["maxHp"] - b["maxHp"], a["hp"] - b["hp"]) == (5, 5), (b["hp"], b["maxHp"], a["hp"], a["maxHp"])
        assert after["potionSlots"] == [None, None, None], after["potionSlots"]

    def entropic_brew_map(self) -> None:
        _, after = self.drink_on_map("ENTROPIC_BREW")
        assert all(x in USABLE for x in after["potionSlots"]), after["potionSlots"]
        self.clear_potions()

    def entropy_after_armaments(self) -> None:
        """Entropy's turn-start prompt is a hand prompt from ENTROPY, even when the last card played was Armaments (whose
        prompt is "upgrade")."""
        env, combat, a = self.fight_with("ARMAMENTS")
        self.do("power ENTROPY_POWER 1 0")
        env._combat = self.client.wait_for(lambda c: _ready(c) and power(c["player"], "EntropyPower") == 1, timeout=15.0)
        env.step(a)
        if env._combat.get("choice"):  # Armaments' own prompt: any upgradable card
            assert env._combat["choice"]["kind"] == "upgrade", env._combat["choice"]
            env.step(int(np.flatnonzero(env.action_masks())[0]))
        env.step(END_TURN)
        choice = env._combat.get("choice")
        assert choice and (choice["kind"], choice["source"]) == ("hand", "ENTROPY"), choice
        assert env.action_masks()[CHOOSE_HAND], "the env can answer it"
        env.step(CHOOSE_HAND)
        assert not env._combat.get("choice"), env._combat.get("choice")
        self.finish_fight()

    def hand_of_greed(self) -> None:
        """A fatal hit gains Gold 20, as the sim's gold_gained, even though it ends the fight."""
        env, combat, a = self.fight_with("HAND_OF_GREED")
        target = next(e for e in combat["enemies"] if e["isAlive"])
        self.do(f"damage {target['hp'] - 5} {1 + combat['enemies'].index(target)}")  # creature 0 is the player
        combat = env._combat = self.client.wait_for(
            lambda c: _ready(c) and any(e["combatId"] == target["combatId"] and e["hp"] == 5 for e in c["enemies"]), timeout=15.0)
        sim = SimClient()
        sim._combat = load(combat, defaultdict(list))
        senv = STS2CombatEnv(client=sim)
        senv._combat = sim.combat()
        gold = self.client.state()["player"]["gold"]
        senv.step(a)
        env.step(a)
        s = self.wait(lambda s: s["player"]["gold"] != gold, "Hand of Greed's gold")
        assert sim._combat.gold_gained == s["player"]["gold"] - gold == 20, (sim._combat.gold_gained, gold, s["player"]["gold"])
        if self.client.combat().get("inCombat"):
            self.finish_fight()

    def shop_colorless(self) -> None:
        """The two colorless slots come after the five typed ones, priced as the sim's; one is bought through
        LiveGame.do_shop."""
        s = self.open_shop()
        cards = s["details"]["cards"]
        assert len(cards) == len(SHOP_SLOTS) + len(SHOP_COLORLESS), cards
        for e, rarity in zip(cards[len(SHOP_SLOTS):], SHOP_COLORLESS):
            assert e["id"] in (COLORLESS_UNCOMMONS if rarity == "Uncommon" else COLORLESS_RARES), (rarity, e)
            price = COLORLESS_PRICE[rarity]
            assert round(price * 0.95) <= e["cost"] <= round(price * 1.05), (rarity, e)
        g = self.game
        g.run.sync(s)
        before, gold = Counter(map(_cid, s["player"]["deck"])), s["player"]["gold"]
        slots = [SHOP_COLORLESS_ACTION + k for k in range(len(SHOP_COLORLESS))]
        asked = []
        model, g.run_model = g.run_model, Fixed(lambda m: asked.append(next(a for a in slots if m[a])) or asked[-1])
        try:
            g.do_shop(s["details"])
        finally:
            g.run_model = model
        bought = cards[len(SHOP_SLOTS) + asked[0] - SHOP_COLORLESS_ACTION]
        s = self.wait(lambda s: s["player"]["gold"] != gold, "the purchase")
        assert s["player"]["gold"] == gold - bought["cost"], (gold, bought)
        assert Counter(map(_cid, s["player"]["deck"])) - before == Counter([_cid(bought)]), (bought, pile(s["player"], "deck"))
        assert g.run.shop.cards[len(SHOP_SLOTS):] == [_cid(e) for e in cards[len(SHOP_SLOTS):]], g.run.shop.cards
        self.do("proceed")
        self.wait(lambda s: s["screen"] == "map", "the map")

    # --- shop and potions ---------------------------------------------------------------------------------

    def open_shop(self) -> dict:
        self.leave_rewards()
        gold = self.client.state()["player"]["gold"]
        self.do("gold 999")
        self.do("close_map")
        self.do("room Shop", settle=0.5)
        # The gold must have landed: a purchase check that reads it first sees the +999 as the purchase.
        return self.wait(lambda s: s["screen"] == "shop" and s.get("details") and s["player"]["gold"] == gold + 999, "the shop")

    def shop_relic(self) -> None:
        s = self.open_shop()
        i, entry = next((i, e) for i, e in enumerate(s["details"]["relics"]) if e.get("id"))
        gold = s["player"]["gold"]
        self.do(f"buy relic {i}")
        s = self.wait(lambda s: s["player"]["gold"] != gold, "the purchase")
        assert s["player"]["gold"] == gold - entry["cost"], (gold, entry)
        assert entry["id"] in {r["id"] for r in s["player"]["relics"]}, entry

    def shop_removal(self) -> None:
        s = self.open_shop()
        cost, gold, deck = s["details"]["removal"]["cost"], s["player"]["gold"], Counter(pile(s["player"], "deck"))
        self.game.pending_remove = "STRIKE_IRONCLAD"
        self.do("buy removal", settle=0.5)
        s = self.wait(lambda s: s["screen"] == "choice", "the removal prompt")
        self.game.do_choice(s["choice"])
        s = self.wait(lambda s: s["player"]["gold"] != gold, "the removal")
        assert s["player"]["gold"] == gold - cost, (gold, cost)
        assert deck - Counter(pile(s["player"], "deck")) == Counter(["STRIKE_IRONCLAD"]), pile(s["player"], "deck")
        s = self.wait(lambda s: s["screen"] == "shop" and s.get("details"), "the shop again")
        assert s["details"]["removal"]["used"], s["details"]["removal"]
        self.do("proceed")
        self.wait(lambda s: s["screen"] == "map", "the map")

    def removal_plain_first(self) -> None:
        """STRIKE+ ahead of STRIKE in the deck: removing STRIKE takes the plain copy, as Run.remove does."""
        deck = [c for c in map(_cid, self.client.state()["player"]["deck"]) if c.removesuffix("+") != "STRIKE_IRONCLAD"]
        self.client.set_deck(deck + ["STRIKE_IRONCLAD+", "STRIKE_IRONCLAD"])  # upgrade_deck takes the first copy added
        s = self.open_shop()
        strikes = [c["upgraded"] for c in s["player"]["deck"] if c["id"] == "STRIKE_IRONCLAD"]
        assert strikes == [True, False], strikes
        g = self.game
        g.run.sync(s)
        sim = Run(random.Random(0))
        sim.deck, sim.gold, sim.shop = list(g.run.deck), 999, SimpleNamespace(removal_price=0, removal_used=False)
        sim.remove("STRIKE_IRONCLAD")
        g.pending_remove = "STRIKE_IRONCLAD"
        self.do("buy removal", settle=0.5)
        c = self.wait(lambda s: s["screen"] == "choice", "the removal prompt")["choice"]
        assert len(c["upgraded"]) == len(c["options"]) and True in c["upgraded"], c
        g.do_choice(c)
        s = self.wait(lambda s: s["screen"] == "shop" and s.get("details") and s["details"]["removal"]["used"], "the removal")
        g.run.sync(s)
        assert Counter(g.run.deck) == Counter(sim.deck), (sorted(g.run.deck), sorted(sim.deck))
        self.do("proceed")
        self.wait(lambda s: s["screen"] == "map", "the map")

    def potions(self) -> None:
        self.clear_potions()
        for p in ("BLOOD_POTION", "SPEED_POTION", "ENERGY_POTION"):
            self.do(f"potion {p}", settle=0.5)
        slots = self.client.state()["potionSlots"]
        assert slots == ["BLOOD_POTION", "SPEED_POTION", "ENERGY_POTION"], slots
        self.do("drop_potion 1", settle=0.5)
        s = self.wait(lambda s: s["potionSlots"][1] is None, "the drop")
        assert s["potionSlots"] == ["BLOOD_POTION", None, "ENERGY_POTION"], s["potionSlots"]
        # Blood Potion between fights: 20% of max HP, truncated (Run.drink), and the slots keep their places.
        self.open_event("JUNGLE_MAZE_ADVENTURE")
        self.do("option 0", settle=0.5)
        self.wait(lambda s: s["player"]["hp"] < s["player"]["maxHp"], "the HP loss")
        time.sleep(1.0)
        self.leave_event()
        before = self.client.state()["player"]
        self.do("potion 0", settle=0.5)
        s = self.wait(lambda s: s["potionSlots"][0] is None, "the potion to be drunk")
        time.sleep(1.0)
        s = self.client.state()
        assert s["player"]["hp"] == min(before["maxHp"], before["hp"] + before["maxHp"] * 20 // 100), (before["hp"], s["player"]["hp"])
        assert s["potionSlots"] == [None, None, "ENERGY_POTION"], s["potionSlots"]

    def clear_potions(self) -> None:
        for i, p in enumerate(self.client.state()["potionSlots"]):
            if p:
                self.do(f"drop_potion {i}", settle=0.5)

    # --- upgrades: Armaments in a real fight, the rest site's options, upgraded rewards -------------------

    def armaments(self, upgraded: bool) -> None:
        env, combat, a = self.fight_with("ARMAMENTS")
        i = a // MAX_ENEMIES
        if upgraded:
            self.do(f"upgrade {i}")  # the dev console's: a hand card by index
            combat = env._combat = self.client.wait_for(lambda c: _ready(c) and c["player"]["hand"][i]["upgraded"], timeout=15.0)
        sim = load(combat, defaultdict(list))
        assert sim.play_card(i).get("ok")
        env.step(a)
        choice = env._combat.get("choice")
        if sim.pending_choice:
            assert choice and (choice["kind"], choice["source"]) == (sim.pending_choice["kind"], sim.pending_choice["source"]), choice
            mask = env.action_masks()
            slots = [k for k in range(MAX_HAND) if mask[CHOOSE_HAND + k]]
            assert slots == [k for k, c in enumerate(sim.hand) if c in UPGRADABLE], (slots, sim.hand)
            sim.choose_card(slots[-1])
            env.step(CHOOSE_HAND + slots[-1])
        else:
            assert not choice, choice
        p = env._combat["player"]
        assert ids(p["hand"]) == sim.hand, (ids(p["hand"]), sim.hand)  # unmodeled cards (Byrdonis Egg) are Wounds in both
        assert p["block"] == sim.combat_dict()["player"]["block"], (p["block"], sim.combat_dict()["player"]["block"])
        self.finish_fight()

    def rest_site(self, pick, relics: tuple[str, ...] = ()) -> tuple[dict, dict, Run]:
        """Open a rest site and take `pick(sim run)`'s action through LiveGame.do_rest, on the live game and on a sim
        Run with the same deck and relics. (before, after, sim)."""
        for r in relics:
            self.do(f"relic {r}", settle=0.5)
        self.do("close_map")
        self.do("room RestSite", settle=0.5)
        s = self.wait(lambda s: s["screen"] == "rest" and (s.get("details") or {}).get("options"), "the rest site")
        g = self.game
        g.run.sync(s)
        g.seen = set()
        sim = Run(random.Random(0))
        sim.deck, sim.relics, sim.relic_state = list(g.run.deck), set(g.run.relics), {}
        modeled = [o for o in s["details"]["options"] if o in ("HEAL", "SMITH", "LIFT", "DIG", "KINDLE", "CLONE")]  # not Byrdonis Egg's HATCH
        assert modeled == sim.rest_options(), (s["details"]["options"], sim.rest_options())
        a = pick(sim)
        model, g.run_model = g.run_model, Fixed(lambda m: a)
        try:
            g.do_rest(s["details"])
        finally:
            g.run_model = model
        if a in (REST_KINDLE, REST_CLONE):
            sim.rest("KINDLE" if a == REST_KINDLE else "CLONE")
        else:
            sim.rest("SMITH", CARD_IDS[a - SMITH]) if a >= SMITH else sim.rest(REST_OPTIONS[a - REST])
        self.wait(lambda t: t["screen"] == "rest" and (t.get("details") or {}).get("proceed"), "the option to finish")
        time.sleep(1.0)
        after = self.client.state()
        self.do("proceed")
        self.wait(lambda s: s["screen"] == "map", "the map")
        return s, after, sim

    def smith(self) -> None:
        picked = []

        def bash(sim):  # Slippery Bridge can have taken BASH: then the first upgradable card
            picked.append("BASH" if "BASH" in sim.deck else next(c for c in sim.deck if c in UPGRADABLE))
            return SMITH + CARD_INDEX[picked[0]]
        before, after, sim = self.rest_site(bash)
        g = self.game
        g.run.sync(after)
        assert Counter(g.run.deck) == Counter(sim.deck), (sorted(g.run.deck), sorted(sim.deck))
        assert Counter(g.run.deck) - Counter(map(_cid, before["player"]["deck"])) == Counter([picked[0] + "+"]), sorted(g.run.deck)
        assert after["player"]["hp"] == before["player"]["hp"]

    def lift(self) -> None:
        _, _, sim = self.rest_site(lambda sim: REST + REST_OPTIONS.index("LIFT"), relics=("GIRYA",))
        self.do("fight NIBBITS_WEAK", settle=0.5)
        c = self.client.wait_for(_ready, timeout=30.0)
        lifts = sim.relic_state["girya"]
        assert lifts == 1 and c["relicCounters"].get("girya") == lifts, c.get("relicCounters")
        assert power(c["player"], "StrengthPower") == lifts, c["player"].get("powers")  # Girya.AfterRoomEntered
        self.finish_fight()

    def dig(self) -> None:
        before, after, sim = self.rest_site(lambda sim: REST + REST_OPTIONS.index("DIG"), relics=("SHOVEL",))
        n = len(before["player"]["relics"])
        assert len(after["player"]["relics"]) == n + 1 == len(sim.relics), (n, after["player"]["relics"], sim.relics)
        # Base ids: the dug relic can be one that upgrades cards on pickup (Whetstone, War Paint).
        assert Counter(pile(after["player"], "deck")) == Counter(pile(before["player"], "deck")), after["player"]["relics"][-1:]

    def upgraded_reward(self) -> None:
        """With all three Eggs every offer is upgraded (TryModifyCardRewardOptionsLate). Last: they also upgrade
        cards added to the deck."""
        for r in ("MOLTEN_EGG", "TOXIC_EGG", "FROZEN_EGG"):
            self.do(f"relic {r}", settle=0.5)
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        self.finish_fight()
        g = self.game
        g.seen, g.policy.offered = set(), []
        before = Counter(map(_cid, self.client.state()["player"]["deck"]))
        model, g.run_model = g.run_model, Fixed(first_pick)
        try:
            deadline = time.monotonic() + 45.0
            while (s := self.client.state())["screen"] != "map":
                assert time.monotonic() < deadline, f"stuck on {s['screen']}"
                g.run.sync(s)
                if s["screen"] == "rewards":
                    g.do_rewards(s["rewards"])
                elif s["screen"] == "cardReward" and s.get("details"):
                    g.do_card_screen(s["details"])
                else:
                    time.sleep(0.2)
        finally:
            g.run_model = model
        offered = g.policy.offered
        assert offered and all(c.endswith("+") for c in offered), offered
        gained = Counter(map(_cid, self.client.state()["player"]["deck"])) - before
        assert gained == Counter([offered[g.pending_pick]]), (gained, offered)


    # --- plan 2c: Neow and the Ancients, relic deck prompts, relic hooks in a fight, Driftwood, Sozu, ten potion slots ----------

    def strip(self) -> None:
        """Start a plan 2c check from a plain run: only Burning Blood, the starter deck, nothing left on the screen."""
        for r in self.client.state()["player"]["relics"]:
            if r["id"] != "BURNING_BLOOD":
                self.client.exec(f"relic remove {r['id']}", settle=0.2)
        self.client.set_deck(starter_deck())
        s = self.client.state()
        if s["screen"] != "map" or s.get("rewards"):
            self.do("close_map")
            self.do("room Shop", settle=0.5)
            self.wait(lambda s: s["screen"] == "shop", "the shop")
            self.do("proceed")
            self.wait(lambda s: s["screen"] == "map", "the map")

    def ancient_pick(self, details: dict, k: int) -> tuple[list[str], str]:
        """Take Ancient option k through live.py's own path (the "ancient" decision, a Fixed model). (the offered relics, the
        one taken)."""
        g = self.game
        g.run.sync(self.client.state())
        relics = [o["relic"] for o in details["options"]]
        assert len(relics) == 3 and all(r in RELICS | INERT_RELICS for r in relics), relics
        model, g.run_model = g.run_model, Fixed(lambda m: ANCIENT + k)
        try:
            assert g.do_ancient(details)
        finally:
            g.run_model = model
        return relics, relics[k]

    def neow(self) -> None:
        """The run's first screen: Neow's 3 options are the sim's kind (2 positives, the curse last, no partner of the curse),
        and taking one through the "ancient" decision gives that relic."""
        s = self.wait(lambda s: s["screen"] == "event" and s.get("details") and s["details"]["id"] == "NEOW" and not s["details"]["finished"],
                      "Neow")
        before = {r["id"] for r in s["player"]["relics"]}
        positives = set(NEOW_POSITIVE) | {r for p in NEOW_PAIRS for r in p}
        opts = [o["relic"] for o in s["details"]["options"]]
        assert opts[2] in NEOW_CURSE and opts[0] in positives and opts[1] in positives, opts
        assert not set(NEOW_PARTNER.get(opts[2], ())) & set(opts), opts
        _, took = self.ancient_pick(s["details"], 1)
        self.leave_event()
        assert took in {r["id"] for r in self.client.state()["player"]["relics"]} - before, took

    def ancient_event(self, ancient: str, pools_ok) -> None:
        self.strip()
        s = self.open_event(ancient)
        g = self.game
        g.run.sync(s)
        relics, took = self.ancient_pick(s["details"], 0)
        self.staged.append(took)
        pools_ok(relics)
        self.leave_event()
        assert took in {r["id"] for r in self.client.state()["player"]["relics"]}, took

    def pael(self) -> None:
        a = ANCIENTS["PAEL"]

        def ok(r):
            assert r[0] in a[0] and r[1] in a[1] + ("PAELS_CLAW", "PAELS_TOOTH", "PAELS_GROWTH") and r[2] in a[2] + ("PAELS_LEGION",), r
        self.ancient_event("PAEL", ok)

    def orobas(self) -> None:
        a = ANCIENTS["OROBAS"]
        def ok(r):
            assert r[0] in a[0] + ("PRISMATIC_GEM", "SEA_GLASS") and r[1] in a[1] and r[2] in ("TOUCH_OF_OROBAS", "ARCHAIC_TOOTH"), r
        self.ancient_event("OROBAS", ok)

    def darv(self) -> None:
        act = self.client.state()["actIndex"]
        allowed = {x for rs, *rest in DARV_SETS if rest[0] is None or (act >= rest[0] if len(rest) > 1 else act == rest[0]) for x in rs} | {"DUSTY_TOME"}
        def ok(r):
            assert set(r) <= allowed, (r, act)
        self.ancient_event("DARV", ok)

    def deck_relic(self, relic: str) -> None:
        """A relic's deck prompt, answered through live.py's "deck" decision: the same kind and count, the same cards on offer, and
        the same deck afterwards as the sim's."""
        g = self.game
        kind, n = OBTAIN_DECK[relic]
        self.strip()
        s = self.client.state()
        g.run.sync(s)
        sim = Run(random.Random(0))
        sim.deck, sim.relics = list(g.run.deck), set()
        sim.deck_prompt = None
        assert sim._open_deck((kind, n)), (kind, sim.deck)
        self.staged.append(relic)
        self.do(f"relic {relic}", settle=1.0)
        s = self.wait(lambda s: s["screen"] == "choice", f"{relic}'s prompt")
        c = s["choice"]
        assert (c["kind"], c["source"]) == ("deck", relic), c
        assert set(c["options"]) == set(sim.deck_choices()), (sorted(set(c["options"])), sim.deck_choices())
        model, g.run_model = g.run_model, Fixed(lambda m: int(np.flatnonzero(m[REMOVE:REMOVE + len(CARD_IDS)])[0]) + REMOVE)
        asked = 0
        try:
            while True:
                s = self.client.state()
                if s["screen"] != "choice":
                    break
                g.run.sync(s)
                c = s["choice"]
                if sim.deck_prompt is not None:
                    assert sorted(set(c["options"])) == sorted(sim.deck_choices()), (c["options"], sim.deck_choices())
                    assert c.get("left", 1) == sim.deck_prompt[1], (c, sim.deck_prompt)
                    first = min((x for x in sim.deck_choices() if x in c["options"] and x in CARD_INDEX), key=CARD_INDEX.get)  # the mask's first
                    sim.deck_pick(first)
                g.do_choice(c)
                asked += 1
                assert asked <= n + 1, "the prompt never closed"
        finally:
            g.run_model = model
        assert sim.deck_prompt is None and asked == n, (asked, n, sim.deck_prompt)
        time.sleep(0.5)
        g.run.sync(self.client.state())
        if kind == "transform":  # the new card is random
            assert len(g.run.deck) == len(sim.deck), (g.run.deck, sim.deck)
        else:
            assert Counter(g.run.deck) == Counter(sim.deck), (sorted(g.run.deck), sorted(sim.deck))

    def _enchanted_deck(self, deck) -> Counter:
        return Counter((str(c), enchantment(c)) for c in deck)

    def enchant_relic(self, relic: str) -> None:
        """An enchanting relic's deck prompt (FromDeckForEnchantment) through live.py's "deck" decision: the same cards on offer and
        the same enchanted deck afterwards as the sim's."""
        g = self.game
        name, amount, picks, least = OBTAIN_ENCHANT[relic]
        self.strip()
        g.run.sync(self.client.state())
        sim = Run(random.Random(0))
        sim.deck, sim.relics, sim.deck_prompt = list(g.run.deck), set(), None
        sim._enchant_queue = [(name, amount, least, None)]
        assert sim._open_deck(("enchant", picks)), sim.deck
        self.staged.append(relic)
        self.do(f"relic {relic}", settle=1.0)
        s = self.wait(lambda s: s["screen"] == "choice", f"{relic}'s prompt")
        c = s["choice"]
        assert (c["kind"], c["source"]) == ("deck", relic), c
        assert set(c["options"]) == set(sim.deck_choices()), (sorted(set(c["options"])), sim.deck_choices())
        model, g.run_model = g.run_model, Fixed(lambda m: int(np.flatnonzero(m[REMOVE:REMOVE + len(CARD_IDS)])[0]) + REMOVE)
        asked = 0
        try:
            while True:
                s = self.client.state()
                if s["screen"] != "choice":
                    break
                g.run.sync(s)
                c = s["choice"]
                if sim.deck_prompt is not None:
                    assert sorted(set(c["options"])) == sorted(sim.deck_choices()), (c["options"], sim.deck_choices())
                    sim.deck_pick(min((x for x in sim.deck_choices() if x in c["options"] and x in CARD_INDEX), key=CARD_INDEX.get))
                g.do_choice(c)
                asked += 1
                assert asked <= picks + 1, "the prompt never closed"
        finally:
            g.run_model = model
        assert sim.deck_prompt is None and asked == picks, (asked, picks, sim.deck_prompt)
        time.sleep(0.5)
        g.run.sync(self.client.state())
        assert self._enchanted_deck(g.run.deck) == self._enchanted_deck(sim.deck), (g.run.deck, sim.deck)

    def enchant_on_obtain(self, relic: str) -> None:
        """Pael's Claw (every Defend: Goopy) and Nutritious Soup (Basic Strikes: Tezcatara's Ember): the same deck as the sim's."""
        g = self.game
        self.strip()
        g.run.sync(self.client.state())
        sim = Run(random.Random(0))
        sim.deck, sim.relics = list(g.run.deck), set()
        sim.obtain(relic, "t")
        self.staged.append(relic)
        self.do(f"relic {relic}", settle=1.0)
        g.run.sync(self.client.state())
        assert self._enchanted_deck(g.run.deck) == self._enchanted_deck(sim.deck), (g.run.deck, sim.deck)
        assert any(enchantment(c) for c in g.run.deck)
        if relic == "PAELS_CLAW":  # a Goopy Defend in a fight: Block 5 + (1 - 1), exhausted, and the deck card's amount goes to 2
            self.do("fight NIBBITS_WEAK", settle=0.5)
            c = self.client.wait_for(_ready, timeout=30.0)
            i = next(i for i, x in enumerate(c["player"]["hand"]) if x.get("enchantment") == "GOOPY")
            block = c["player"]["block"]
            self.client.play(i)
            c = self.client.wait_for(lambda c: _ready(c) and len(c["player"]["exhaustPile"]) == 1, timeout=30.0)
            assert c["player"]["block"] - block == 5 and c["player"]["exhaustPile"][0].get("enchantment") == "GOOPY", c["player"]
            self.finish_fight()
            deck = self.client.state()["player"]["deck"]
            assert sorted(x.get("enchantmentAmount") for x in deck if x.get("enchantment") == "GOOPY") == [1, 1, 1, 2], deck

    def enchant_reward(self, relic: str) -> None:
        """Wing Charm (one offered card gets Swift 1) and Silken Tress (its first card reward: every card Glam 1)."""
        g = self.game
        self.strip()
        self.staged.append(relic)
        self.do(f"relic {relic}", settle=0.5)
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        self.finish_fight()
        g.seen = set()
        s = self.wait(lambda s: s["screen"] == "rewards", "the rewards")
        g.run.sync(s)
        i = next(i for i, r in enumerate(s["rewards"]) if r["type"] == "CardReward")
        self.do(f"reward {i}", settle=0.5)
        s = self.wait(lambda s: s["screen"] == "cardReward" and s.get("details"), "the card reward")
        names = [c.get("enchantment") for c in s["details"]["cards"]]
        if relic == "WING_CHARM":
            assert names.count("SWIFT") == 1 and names.count(None) == len(names) - 1, names
        else:
            assert names == ["GLAM"] * len(names), names
        model, g.run_model = g.run_model, Fixed(first_pick)
        try:
            g.run.sync(s)
            g.do_card_screen(s["details"])
        finally:
            g.run_model = model
        self.leave_event()

    def clone_rest(self) -> None:
        """Pael's Growth: Clone 4 on the picked card, then the CLONE rest option copies it (enchantment included), as in the sim."""
        self.enchant_relic("PAELS_GROWTH")
        before, after, sim = self.rest_site(lambda sim: REST_CLONE)
        assert self._enchanted_deck(_cid(c) for c in after["player"]["deck"]) == self._enchanted_deck(sim.deck), \
            ([_cid(c) for c in after["player"]["deck"]], sim.deck)
        assert sum(enchantment(c) == ("CLONE", 4) for c in sim.deck) == 2

    def mystic_lighter(self) -> None:
        """Mystic Lighter: +9 on an enchanted card's powered hits (a Sharp 1 Strike: 6 + 1 + 9 into a Nibbit with no block)."""
        env, c = self.relic_fight("MYSTIC_LIGHTER")
        i = next(i for i, x in enumerate(c["player"]["hand"]) if x["id"] == "STRIKE_IRONCLAD")
        self.do(f"enchant SHARP 1 {i}", settle=0.5)
        c = self.client.combat()
        assert c["player"]["hand"][i].get("enchantment") == "SHARP", c["player"]["hand"][i]
        target = next(e for e in c["enemies"] if e.get("isAlive") and not e.get("block"))
        hp = target["hp"]
        self.client.play(i, target["combatId"])
        c = self.client.wait_for(_ready, timeout=30.0)
        after = next(e for e in c["enemies"] if e["combatId"] == target["combatId"])
        assert hp - after["hp"] == 6 + 1 + 9, (hp, after["hp"])
        self.finish_fight()

    def relic_fight(self, *relics: str) -> tuple:
        self.strip()
        self.client.set_deck(["STRIKE_IRONCLAD"] * 6 + ["DEFEND_IRONCLAD"] * 6)
        for r in relics:
            self.staged.append(r)
            self.do(f"relic {r}", settle=0.5)
        self.do("fight NIBBITS_WEAK", settle=0.5)
        combat = self.client.wait_for(lambda c: _ready(c) or c.get("choice"), timeout=30.0)
        env = self.game.fight
        env._combat, env._steps = combat, 0
        return env, combat

    def snecko_eye(self) -> None:
        env, c = self.relic_fight("SNECKO_EYE")
        hand = c["player"]["hand"]
        assert len(hand) == 7 and all(0 <= x["cost"] <= 3 for x in hand), [(x["id"], x["cost"]) for x in hand]  # ConfusedPower: +2 cards
        self.finish_fight()

    def runic_pyramid(self) -> None:
        env, c = self.relic_fight("RUNIC_PYRAMID")
        kept = len(c["player"]["hand"])
        self.client.end_turn()
        c = self.client.wait_for(lambda c: _ready(c) and c["round"] == 2, timeout=30.0)
        time.sleep(1.5)
        c = self.client.combat()
        size = len(c["player"]["hand"])
        assert size == min(10, kept + 5), (kept, size, len(c["player"]["drawPile"]))  # nothing discarded at end of turn
        self.finish_fight()

    def toasty_mittens(self) -> None:
        env, c = self.relic_fight("TOASTY_MITTENS")
        ch = c.get("choice")
        assert ch and (ch["kind"], ch["source"]) == ("hand", "TOASTY_MITTENS"), ch
        hand = pile(c["player"], "hand")
        mask = env.action_masks()
        assert all(mask[CHOOSE_HAND + k] for k in range(len(hand))) and not mask[END_TURN], "every hand card is offered"
        env.step(CHOOSE_HAND + 1)
        p = env._combat["player"]
        assert pile(p, "exhaustPile") == [hand[1]] and len(pile(p, "hand")) == len(hand) - 1 and power(p, "StrengthPower") == 1, p
        self.finish_fight()

    def seal_of_gold(self) -> None:
        self.do("gold 5")  # at least 3 (the console only adds)
        before = self.client.state()["player"]["gold"]
        env, c = self.relic_fight("SEAL_OF_GOLD")
        assert c["player"]["energy"] == 4, c["player"]["energy"]
        g = self.client.state()["player"]["gold"]
        assert g == before - 3, ("3 gold per energy", before, g)
        self.finish_fight()

    def paels_tears(self) -> None:
        env, c = self.relic_fight("PAELS_TEARS")
        assert c["player"]["energy"] == 3
        self.client.end_turn()  # energy left: +2 next turn
        c = self.client.wait_for(lambda c: _ready(c) and c["round"] == 2, timeout=30.0)
        assert c["player"]["energy"] == 5, c["player"]["energy"]
        self.finish_fight()

    def driftwood(self) -> None:
        g = self.game
        self.strip()
        self.staged.append("DRIFTWOOD")
        self.do("relic DRIFTWOOD", settle=0.5)
        self.do("fight NIBBITS_WEAK", settle=0.5)
        self.client.wait_for(_ready, timeout=30.0)
        self.finish_fight()
        g.seen = set()
        s = self.wait(lambda s: s["screen"] == "rewards", "the rewards")
        g.run.sync(s)
        i = next(i for i, r in enumerate(s["rewards"]) if r["type"] == "CardReward")
        self.do(f"reward {i}", settle=0.5)
        s = self.wait(lambda s: s["screen"] == "cardReward" and s.get("details"), "the card reward")
        first = [c["id"] for c in s["details"]["cards"]]
        assert "REROLL" in s["details"]["alts"], s["details"]
        model, g.run_model = g.run_model, Fixed(lambda m: PICK_REROLL)
        try:
            g.do_card_screen(s["details"])
        finally:
            g.run_model = model
        s = self.wait(lambda s: s["screen"] == "cardReward" and s.get("details") and [c["id"] for c in s["details"]["cards"]] != first,
                      "the rerolled cards")
        assert "REROLL" not in s["details"]["alts"] and len(s["details"]["cards"]) == len(first), s["details"]  # once
        model, g.run_model = g.run_model, Fixed(first_pick)
        try:
            g.run.sync(s)
            g.do_card_screen(s["details"])
        finally:
            g.run_model = model
        self.leave_event()

    def kindle(self) -> None:
        self.strip()
        self.staged.append("PUMPKIN_CANDLE")
        _, _, sim = self.rest_site(lambda sim: REST_KINDLE, relics=("PUMPKIN_CANDLE",))
        self.do("fight NIBBITS_WEAK", settle=0.5)
        c = self.client.wait_for(_ready, timeout=30.0)
        assert c["player"]["energy"] == 4 and sim.relic_state["kindle"] == 5, (c["player"]["energy"], sim.relic_state)  # +1 while it lasts
        self.finish_fight()

    def ten_slots(self) -> None:
        self.strip()
        self.clear_potions()
        for r in ("POTION_BELT", "PHIAL_HOLSTER", "ALCHEMICAL_COFFER"):  # 3 + 2 + 1 + 4
            self.staged.append(r)
            self.do(f"relic {r}", settle=1.0)
        s = self.client.state()
        assert len(s["potionSlots"]) == 10, s["potionSlots"]
        self.clear_potions()
        for i in range(6):
            self.do("potion BLOCK_POTION", settle=0.5)
        s = self.client.state()
        assert s["potionSlots"][5] == "BLOCK_POTION", s["potionSlots"]
        env, c = self.relic_fight()
        assert c["potionSlots"][5] == "BLOCK_POTION" and env.action_masks()[potion_action(5, 0)], "slot 5 is drinkable"
        env.step(potion_action(5, 0))
        c = env._combat
        assert c["potionSlots"][5] is None and c["player"]["block"] == 12, (c["potionSlots"], c["player"]["block"])
        self.finish_fight()

    def sozu(self) -> None:
        self.strip()
        self.staged.append("SOZU")
        self.do("relic SOZU", settle=0.5)
        self.clear_potions()
        self.do("potion BLOCK_POTION", settle=0.5)
        s = self.client.state()
        assert not any(s["potionSlots"]), s["potionSlots"]  # Sozu.ShouldProcurePotion
        g = self.game
        g.run.sync(s)
        g.run.potion_drop = "BLOCK_POTION"
        g.policy.decision = "potion"
        mask = g.policy.action_masks()
        g.run.potion_drop = None
        assert mask[POTION_SKIP] and not any(mask[potion_take_action(i)] for i in range(len(s["potionSlots"]))), "every take is masked"

    # ------------------------------------------------------------------------------------------------------

    def all(self) -> int:
        self.client.full_restart()
        if self.run("Neow: 3 options, the ancient decision", self.neow):
            self.client.full_restart()  # a clean deck and relics for the checks below
        self.run("Burning Pact prompt", self.burning_pact)
        self.run("Brand prompt", self.brand)
        self.run("Headbutt prompt", self.headbutt)
        self.event_option("BYRDONIS_NEST", 0, None)
        self.event_option("BYRDONIS_NEST", 1, self.gained("BYRDONIS_EGG"))
        self.event_option("JUNGLE_MAZE_ADVENTURE", 0, None)
        self.event_option("JUNGLE_MAZE_ADVENTURE", 1, None)
        self.event_option("SLIPPERY_BRIDGE", 0, self.lost_at_risk)
        self.event_option("SLIPPERY_BRIDGE", 1, None)
        self.event_option("SUNKEN_STATUE", 0, self.sword)
        self.event_option("SUNKEN_STATUE", 1, None)
        self.event_option("THE_LEGENDS_WERE_TRUE", 0, self.gained("SPOILS_MAP"))
        self.event_option("THE_LEGENDS_WERE_TRUE", 1, None)
        # The Act 1 events plan: every option of the 16 newer events, Tablet of Truth's pages, the event relics and cards.
        rich, potions = self.give("gold 200"), self.give("potion FIRE_POTION", "potion BLOCK_POTION")
        for event, option, setup in (
                ("AROMA_OF_CHAOS", 0, None), ("AROMA_OF_CHAOS", 1, None), ("DENSE_VEGETATION", 0, None), ("DENSE_VEGETATION", 1, None),
                ("LUMINOUS_CHOIR", 0, None), ("LUMINOUS_CHOIR", 1, rich), ("MORPHIC_GROVE", 0, rich), ("MORPHIC_GROVE", 1, None),
                ("SAPPHIRE_SEED", 0, None), ("SAPPHIRE_SEED", 1, None), ("TABLET_OF_TRUTH", 1, None),
                ("UNREST_SITE", 0, None), ("UNREST_SITE", 1, None), ("WELLSPRING", 0, None), ("WELLSPRING", 1, None),
                ("WHISPERING_HOLLOW", 0, rich), ("WHISPERING_HOLLOW", 1, None),
                ("WOOD_CARVINGS", 0, None), ("WOOD_CARVINGS", 1, None), ("WOOD_CARVINGS", 2, None),
                ("BRAIN_LEECH", 0, None), ("BRAIN_LEECH", 1, None), ("ROOM_FULL_OF_CHEESE", 0, None), ("ROOM_FULL_OF_CHEESE", 1, None),
                ("SELF_HELP_BOOK", 0, None), ("SELF_HELP_BOOK", 1, None), ("SELF_HELP_BOOK", 2, self.give("card INFLAME Deck")),
                ("TEA_MASTER", 0, rich), ("TEA_MASTER", 1, rich), ("TEA_MASTER", 2, rich),
                ("THE_FUTURE_OF_POTIONS", 0, potions), ("THE_FUTURE_OF_POTIONS", 1, potions),
                ("THIS_OR_THAT", 0, None), ("THIS_OR_THAT", 1, None)):
            self.event_option(event, option, None, setup)
        self.run("Tablet of Truth: 2 Deciphers, then Give Up", self.tablet)
        self.run("event relics: the teas and Chosen Cheese in fights", self.event_relics)
        self.run("event cards: Peck, Toric Toughness, Spore Mind", self.event_cards)
        self.run("shop relic", self.shop_relic)
        self.run("shop removal", self.shop_removal)
        self.run("shop removal: plain copy first", self.removal_plain_first)
        self.run("potion drop and Blood Potion", self.potions)
        self.run("Armaments prompt", lambda: self.armaments(False))
        self.run("ARMAMENTS+", lambda: self.armaments(True))
        self.run("rest: Smith", self.smith)
        self.run("rest: Girya's Lift", self.lift)
        self.run("rest: Shovel's Dig", self.dig)
        self.run("Discovery: pick", lambda: self.colorless_prompt("DISCOVERY", [lambda c: CHOOSE_GENERATED + 1]))
        self.run("Discovery: skip", lambda: self.colorless_prompt("DISCOVERY", [lambda c: CHOOSE_SKIP]))
        self.run("Purity: 2 picks, then done", lambda: self.colorless_prompt(
            "PURITY", [lambda c: CHOOSE_HAND + 0, lambda c: CHOOSE_HAND + 1, lambda c: CHOOSE_DONE]))
        self.run("Secret Weapon", lambda: self.colorless_prompt(
            "SECRET_WEAPON", [lambda c: CHOOSE_DRAW + CARD_IDS.index(c["options"][-1])], draw=("STRIKE_IRONCLAD", "BASH")))
        self.run("Thinking Ahead", lambda: self.colorless_prompt("THINKING_AHEAD", [lambda c: CHOOSE_HAND + 1]))
        self.run("Entropy prompt after Armaments", self.entropy_after_armaments)
        self.run("Hand of Greed: gold from a fatal hit", self.hand_of_greed)
        self.run("shop: colorless slots", self.shop_colorless)
        self.run("upgraded card reward", self.upgraded_reward)
        self.run("Attack Potion: pick", lambda: self.potion_prompt("ATTACK_POTION", [lambda c: CHOOSE_GENERATED + 1]))
        self.run("Attack Potion: skip", lambda: self.potion_prompt("ATTACK_POTION", [lambda c: CHOOSE_SKIP]))
        self.run("Gambler's Brew: 2 picks, then done", lambda: self.potion_prompt(
            "GAMBLERS_BREW", [lambda c: CHOOSE_HAND + 0, lambda c: CHOOSE_HAND + 1, lambda c: CHOOSE_DONE]))
        self.run("Ashwater: 2 picks, then done", lambda: self.potion_prompt(
            "ASHWATER", [lambda c: CHOOSE_HAND + 0, lambda c: CHOOSE_HAND + 1, lambda c: CHOOSE_DONE]))
        self.run("Touch of Insanity", lambda: self.potion_prompt(  # Anger (0) and the Wound aren't offered
            "TOUCH_OF_INSANITY", [lambda c: CHOOSE_HAND + c["slots"][-1]], hand=("ANGER", "WOUND")))
        self.run("Droplet of Precognition", lambda: self.potion_prompt(
            "DROPLET_OF_PRECOGNITION", [lambda c: CHOOSE_DRAW + CARD_IDS.index([i for i in c["options"] if i in CARD_IDS][-1])],
            draw=("BASH",)))
        self.run("Liquid Memories", lambda: self.potion_prompt(
            "LIQUID_MEMORIES", [lambda c: CHOOSE_DISCARD + CARD_IDS.index("DEFEND_IRONCLAD")],
            discard=("STRIKE_IRONCLAD", "DEFEND_IRONCLAD")))
        self.run("Clarity: hand sizes", self.clarity)
        self.run("Gigantification on Twin Strike", self.gigantification)
        self.run("Fairy in a Bottle after a lethal hit", self.fairy)
        self.run("Snecko Oil: costs 0 to 3", self.snecko_oil)
        self.run("Entropic Brew in a fight: 2 open slots", self.entropic_brew_fight)
        self.run("Fruit Juice on the map", self.fruit_juice_map)
        self.run("Entropic Brew on the map", self.entropic_brew_map)
        self.run("Ancient: Pael's options", self.pael)
        self.run("Ancient: Orobas's options", self.orobas)
        self.run("Ancient: Darv's options", self.darv)
        for relic in OBTAIN_DECK:
            if relic in ("PRECISE_SCISSORS", "POMANDER", "NEW_LEAF", "DOLLYS_MIRROR", "PAELS_TOOTH"):
                self.run(f"deck prompt: {relic} ({OBTAIN_DECK[relic][0]})", lambda relic=relic: self.deck_relic(relic))
        for relic in OBTAIN_ENCHANT:
            if relic != "PAELS_GROWTH":  # the Clone check below takes it
                self.run(f"enchant prompt: {relic} ({OBTAIN_ENCHANT[relic][0]})", lambda relic=relic: self.enchant_relic(relic))
        self.run("Pael's Growth: Clone 4, then the CLONE rest option", self.clone_rest)
        for relic in ("PAELS_CLAW", "NUTRITIOUS_SOUP"):
            self.run(f"enchant on obtain: {relic}", lambda relic=relic: self.enchant_on_obtain(relic))
        for relic in ("WING_CHARM", "SILKEN_TRESS"):
            self.run(f"enchanted card reward: {relic}", lambda relic=relic: self.enchant_reward(relic))
        self.run("Mystic Lighter: +9 on an enchanted Strike", self.mystic_lighter)
        self.run("Snecko Eye: 7 cards, costs 0-3", self.snecko_eye)
        self.run("Runic Pyramid keeps the hand", self.runic_pyramid)
        self.run("Toasty Mittens: exhaust a hand card", self.toasty_mittens)
        self.run("Seal of Gold: 3 gold for 1 energy", self.seal_of_gold)
        self.run("Pael's Tears: energy left over", self.paels_tears)
        self.run("Pumpkin Candle: Kindle", self.kindle)
        self.run("Driftwood: reroll once", self.driftwood)
        self.run("potion slot 5", self.ten_slots)
        self.run("Sozu: no potions", self.sozu)
        self.act2_events()  # last: it moves the run to Act 2
        failed = [r for r in self.results if not r[1]]
        print(f"{len(self.results) - len(failed)}/{len(self.results)} passed")
        for name, _, why in failed:
            print(f"  FAILED {name}: {why[:200]}")
        return len(failed)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--run-model", required=True)
    ap.add_argument("--only", default="", help="run just the checks whose name holds this (or any of a|b|c)")
    args = ap.parse_args()
    raise SystemExit(min(Check(LiveGame(args.model, args.run_model), args.only).all(), 1))
