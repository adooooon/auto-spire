"""One-step sim-vs-live check: for every live step, load the live "before"
state into the sim, apply the same action, and diff against the live "after".

Each fight uses a random deck (env.random_deck) and plays random playable cards
at random targets, so every card gets exercised. Hand contents after a shuffle
are random, and some cards pick at random (Sword Boomerang's targets, Cinder /
True Grit's exhausted card, Havoc's target), so those comparisons are skipped
for that step; everything else is compared — player HP/block/energy/powers,
each enemy's HP/block/powers, status cards added, combat end, and the enemy's
next move (exact for fixed follow-ups, must-be-legal for random branches).

Usage (from agent/, game running or launchable):
    python -m sim.validate --fights 3
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import time
from collections import defaultdict

import requests

import env as env_module
from client import AutoSpireClient
from env import PLAYER_POWERS, RELIC_POWERS, STS2CombatEnv, _power, _ready, parse_encounters

from .cards import CARDS, CHOICE_CARDS, COLORLESS, COMMONS, ENCHANTMENTS, NOT_BUYABLE, RARES, UNCOMMONS, UPGRADABLE, DeckCard, can_enchant, upgrade
ENCHANT_AMOUNTS = {"SHARP": 3, "ADROIT": 3, "MOMENTUM": 5, "NIMBLE": 2, "SOWN": 1, "VIGOROUS": 8}  # the rest stage with amount 1
from .potions import USABLE
from .relics import COMBAT_RELICS
from .engine import (frantic_escape, BRANCHES, CardCopy, ENEMY_PW, HISTORY_FIELDS, INSTANCED, MONSTERS, WRIGGLER_SLOT_OPENERS, SimClient, SimCombat,
                     _Enemy, legal_moves)

# Random enemy picks (compared only with one hittable enemy): the cards, and powers that hit or
# autoplay at random.
RANDOM_TARGETS = {"SWORD_BOOMERANG", "HAVOC", "CASCADE", "VOLLEY"}
RANDOM_TARGET_POWERS = {"JuggernautPower", "HellraiserPower", "StampedePower"}
# Random cards exhausted / generated / moved (pile contents compared only otherwise).
RANDOM_EXHAUST = {"CINDER", "TRUE_GRIT", "HAVOC", "THRASH", "INFERNAL_BLADE", "STOKE", "CASCADE",
                  "ANOINTED", "JACKPOT", "JACK_OF_ALL_TRADES", "METAMORPHOSIS"}
# Cards that autoplay random cards: which ones, and at what, is random (nothing compared).
RANDOM_PLAYS = {"BEAT_DOWN", "CATASTROPHE"}
# Potions with random results: Snecko Oil's costs and Orobic Acid's cards (piles), Bottled Potential's shuffle, Entropic
# Brew's potions. Distilled Chaos autoplays the top 3 at random targets; their prompts (which the sim can't pause) name
# the autoplayed card, so they pass as an autoplay's one-sided prompt.
RANDOM_PILE_POTIONS = {"SNECKO_OIL", "OROBIC_ACID", "BOTTLED_POTENTIAL", "DISTILLED_CHAOS"}
# Calamity adds a random Attack, Entropy transforms at random, Stratagem's pick is random in the sim.
RANDOM_PILE_POWERS = {"AggressionPower", "StampedePower", "CalamityPower", "EntropyPower", "StratagemPower"}
DRINKABLE = sorted(p for p in USABLE if USABLE[p] != "auto")  # --potions: all but Fairy in a Bottle
# --relics: the modeled combat relics a fight can start with. Left out: the ones that ask something at the turn start before any
# card (Toolbox, Gambling Chip, Toasty Mittens; live_check covers them), and ones with an obtain prompt or potion (Biiig Hug,
# Potion Belt, Petrified Toad).
RELIC_STAGE = sorted(COMBAT_RELICS - {"TOOLBOX", "GAMBLING_CHIP", "TOASTY_MITTENS", "BIIIG_HUG", "POTION_BELT", "PETRIFIED_TOAD"})
SPECIAL = sorted(c for c in UPGRADABLE if CARDS[c].special and c not in CHOICE_CARDS)  # --upgraded decks


def ids(cards) -> list[str]:
    """Sim card ids ("X+" when upgraded); ones this check doesn't model (the prompt cards, which pause for a
    choice the live game makes and the replay can't mirror) become an inert Wound so pile sizes still line up."""
    return [(frantic_escape(x["cost"] - 1) if x["id"] == "FRANTIC_ESCAPE" else x["id"] + "+" * bool(x["upgraded"]))
            if x["id"] in CARDS and x["id"] not in CHOICE_CARDS else "WOUND" for x in cards]


def load(c: dict, logs: dict[int, list[str]], prev: SimCombat | None = None, live_costs: bool = False,
         combat_costs: bool = False) -> SimCombat:
    """prev: the sim from the previous step, for history /combat doesn't show (HISTORY_FIELDS). live_costs: take every
    hand card's cost from /combat (Snecko Oil's random costs this turn)."""
    p = c["player"]
    sim = SimCombat(
        player_hp=p["hp"], player_max_hp=p["maxHp"], player_block=p["block"], energy=p["energy"],
        shrunk=_power(p, "ShrinkPower") != 0, vulnerable=_power(p, "VulnerablePower"), frail=_power(p, "FrailPower"),
        tangled=_power(p, "TangledPower"), constrict=_power(p, "ConstrictPower"),
        strength=_power(p, "StrengthPower"), dexterity=_power(p, "DexterityPower"),
        # TemporaryStrengthPower / TemporaryDexterityPower subclasses: taken back at the end of the turn.
        temp_strength=sum(_power(p, n) for n in ("SetupStrikePower", "FlexPotionPower", "ReptileTrinketPower")),
        temp_dexterity=_power(p, "SpeedPotionPower"),
        weak=_power(p, "WeakPower"), ringing=_power(p, "RingingPower") != 0, cards_played=c.get("cardsPlayedThisTurn", 0),
        round=c["round"], in_combat=True, is_play_phase=True,
        # /combat lists the draw pile top-first; the sim draws from the end.
        hand=ids(p["hand"]), draw_pile=ids(reversed(p["drawPile"])),
        discard_pile=ids(p["discardPile"]), exhaust_pile=ids(p["exhaustPile"]),
        rng=random.Random(0), potions=list(c.get("potionSlots") or [None] * 3), relics=set(c.get("simRelics") or ()), gold=p.get("gold", 0),
        # INSTANCED powers come from prev (sim.inst, in HISTORY_FIELDS): /combat lacks their counters.
        # RELIC_POWERS too: Prep Time's Vigor, Thorns.
        pw={x["name"]: x["amount"] for x in p["powers"]
            if (x["name"] in PLAYER_POWERS or x["name"] in dict(RELIC_POWERS)) and x["name"] not in INSTANCED},
    )
    if prev is None:  # a fight's first step: the live counters of the staged relics (they start at 0 each fight)
        sim.relic_state = {k: v for k, v in (c.get("relicCounters") or {}).items() if k in ("pen_nib", "happy_flower", "joss_paper", "pendulum",
                                                                                           "nunchaku", "tuning_fork")}
        if "pollinous_core" in (c.get("relicCounters") or {}):  # TurnsSeen, already 1 after the first hand's draw
            sim.relic_state["pollinous"] = c["relicCounters"]["pollinous_core"]
    else:
        sim.relic_state, sim.rt = copy.deepcopy(prev.relic_state), copy.deepcopy(prev.rt)
    for name in HISTORY_FIELDS if prev else ():
        setattr(sim, name, copy.deepcopy(getattr(prev, name)))
    # An INSTANCED power prev lacks or holds different amounts of (a random autoplay played the card): /combat's
    # amounts, with default counters. ponytail: those counters (Automation's, Panache's, The Bomb's damage) may be off.
    for name, state in INSTANCED.items():
        amounts = [x["amount"] for x in p["powers"] if x["name"] == name]
        if amounts != [i[0] for i in sim.inst.get(name, [])]:
            sim.inst[name] = [[a, *state] for a in amounts]
    # A random step (e.g. Hellraiser autoplays after a reshuffle) can leave the carried count high.
    sim.attack_plays = min(sim.attack_plays, sim.cards_played)
    # The game's own counts, when /combat has them (CardPlaysStarted this turn by type): a random step (Catastrophe's
    # autoplays) leaves the carried ones wrong for the rest of the turn, and Stomp's cost reads them.
    ctr = c.get("relicCounters") or {}
    if "attacks" in ctr:
        sim.attack_plays, sim.skill_plays = ctr["attacks"], ctr["skills"]
        sim.attacks_done, sim.skills_done = ctr["attacks"], ctr["skills"]  # the relic hooks' (Kusarigama, Ornamental Fan, ...)
    # Thieving Hopper steals deck cards. ponytail: /combat doesn't mark generated cards, so every card but a status
    # or token counts as the deck's.
    for pile in (sim.hand, sim.draw_pile, sim.discard_pile, sim.exhaust_pile):
        pile[:] = [DeckCard(c) if CARDS[c].rarity not in ("Status", "Token") else c for c in pile]
    # Bolas / Thrumming Hatchet played this turn come back next turn, and the sim knows them by identity: find them again
    # in the rebuilt piles by id, the discard pile first. ponytail: with two copies, either may be the one marked.
    for cid in prev.played_now if prev else ():
        card = next((x for x in sim.discard_pile + sim.exhaust_pile + sim.draw_pile + sim.hand
                     if x == cid and not any(x is y for y in sim.played_now)), None)
        if card is not None:
            sim.played_now.append(card)
    # Hidden Gem's Replay (on a random card) is keyed by the card object: /combat sends each card's count.
    for pile, live in ((sim.hand, p["hand"]), (sim.draw_pile, reversed(p["drawPile"])), (sim.discard_pile, p["discardPile"]),
                       (sim.exhaust_pile, p["exhaustPile"])):
        for card, x in zip(pile, live):
            if x.get("enchantment") and hasattr(card, "deck"):  # a DeckCard: the enchantment and its per-combat state
                card.ench, card.ench_amount = x["enchantment"], x.get("enchantmentAmount") or 0
                card.ench_state = {"disabled": x.get("enchantmentDisabled"), "glam": x.get("enchantmentDisabled"),
                                   "momentum": x.get("enchantmentExtra") or 0}
            if x.get("replay"):
                sim.replays[id(card)] = x["replay"]
                sim._pinned.append(card)
            # Free outside the hand lasts the combat (Touch of Insanity's SetToFreeThisCombat). ponytail: a pick free this turn that
            # went to a full hand's discard pile, or a Stomp at 0, reads so too; wrong only if reshuffled and redrawn the same step.
            if pile is not sim.hand and x["cost"] == 0 and isinstance(card, DeckCard) and CARDS[card].cost > 0 and not CARDS[card].x_cost:
                card.free_combat = True
            # After Enlightenment+ (combat_costs), a card the game shows cheaper than the sim keeps that cost for the combat (SetThisCombat).
            if combat_costs and isinstance(card, DeckCard) and not CARDS[card].x_cost and 0 <= x["cost"] < sim.cost(card):
                card.combat_cost = x["cost"]
    # A cost set this turn is visible live: a free card (Infernal Blade's, Liquid Memories') costs 0 where the sim would
    # charge, and after Snecko Oil (live_costs) every hand card has the game's cost. Both are that copy's cost_override.
    for i, (x, card) in enumerate(zip(p["hand"], sim.hand)):
        if (x["cost"] == 0 or live_costs) and not CARDS[card].x_cost and CARDS[card].cost >= 0 and x["cost"] != sim.cost(card):
            sim.hand[i] = card = card if type(card) is not str else CardCopy(card)
            card.cost_override = x["cost"]
            sim.rt["snecko"] = 1
    # /combat lists exactly the enemies still in combat (dead illusions included), in order,
    # so sim index + 1 lines up with list position.
    for e in c["enemies"]:
        sim.enemies.append(_Enemy(MONSTERS[e["modelId"]], e["hp"], e["maxHp"], e["intent"]["moveId"],
                                  block=e["block"], strength=_power(e, "StrengthPower"),
                                  vulnerable=_power(e, "VulnerablePower"), artifact=_power(e, "ArtifactPower"),
                                  slippery=_power(e, "SlipperyPower"), plow=_power(e, "PlowPower"),
                                  weak=_power(e, "WeakPower"), mangle=_power(e, "ManglePower"),
                                  pw={x["name"]: x["amount"] for x in e["powers"] if x["name"] in ENEMY_PW or x["name"] == "DarkShacklesPower"}
                                  | ({"DarkShacklesPower": _power(e, "DarkShacklesPower") + _power(e, "ShacklingPotionPower")}  # the sim keeps both under one name
                                     if _power(e, "ShacklingPotionPower") else {})
                                  | ({"reviving": 1} if e["hp"] <= 0 and MONSTERS[e["modelId"]].reattach else {}),
                                  log=list(logs[e["combatId"]])))
    # Stun follow-ups aren't in the move graph: the Beast's STUNNED leads into phase 2, and a
    # still-stunned Wriggler resumes with its slot's opener (Wriggler.cs INIT_MOVE).
    for x in sim.enemies:
        if x.move == "STUNNED" and x.defn.model_id == "CEREMONIAL_BEAST":
            x.next_override = "BEAST_CRY_MOVE"
    wrigglers = [x for x in sim.enemies if x.defn.model_id == "WRIGGLER"]
    for i, w in enumerate(wrigglers):
        if w.move == "SPAWNED_MOVE":
            w.next_override = WRIGGLER_SLOT_OPENERS[i]
    return sim


def diff(before: dict, action: str, after: dict, sim: SimCombat, logs, skip: set[str] = frozenset()) -> list[str]:
    out = []
    if not after.get("inCombat"):  # with random hits (skip "enemies"), who dies is random too
        return [] if not sim.in_combat or "enemies" in skip else ["live combat ended, sim did not"]
    if not sim.in_combat:
        return [] if "enemies" in skip else ["sim combat ended, live did not"]
    s, p = sim.combat_dict(), after["player"]
    if "player" in skip:
        return out
    if "potions" not in skip and s["potionSlots"] != after["potionSlots"]:
        out.append(f"potionSlots: sim={s['potionSlots']} live={after['potionSlots']}")
    for k in ("hp", "maxHp", "block", "energy", "maxEnergy"):
        if s["player"][k] != p[k]:
            out.append(f"player.{k}: sim={s['player'][k]} live={p[k]}")
    for name in PLAYER_POWERS:
        if _power(s["player"], name) != _power(p, name):
            out.append(f"player {name}: sim={_power(s['player'], name)} live={_power(p, name)}")
    if "piles" not in skip:
        for k in ("hand", "exhaustPile"):
            if len(s["player"][k]) != len(p[k]):
                out.append(f"len({k}): sim={len(s['player'][k])} live={len(p[k])}")
    # A random kill also removes its applier's Shrink/Constrict, so those follow the enemies skip.
    if "enemies" not in skip and sim.shrunk != (_power(p, "ShrinkPower") != 0):
        out.append(f"player shrink: sim={sim.shrunk} live={_power(p, 'ShrinkPower')}")
    if sim.strength != _power(p, "StrengthPower"):
        out.append(f"player strength: sim={sim.strength} live={_power(p, 'StrengthPower')}")
    if sim.ringing != (_power(p, "RingingPower") != 0):
        out.append(f"player ringing: sim={sim.ringing} live={_power(p, 'RingingPower')}")
    for name in ("vulnerable", "frail", "tangled", "weak") + (() if "enemies" in skip else ("constrict",)):
        live = _power(p, f"{name.capitalize()}Power")
        if getattr(sim, name) != live:
            out.append(f"player {name}: sim={getattr(sim, name)} live={live}")
    for status in () if "piles" in skip else ("SLIMED", "DAZED", "INFECTION", "WOUND", "TOXIC", "FRANTIC_ESCAPE"):
        count = lambda pl: sum(i == status for k in ("hand", "drawPile", "discardPile") for i in ids(pl[k]))  # noqa: E731
        if count(s["player"]) != count(p):
            out.append(f"live {status} in deck: sim={count(s['player'])} live={count(p)}")
    costs = lambda pl: sorted((x["id"], x["upgraded"], x["cost"], x["canPlay"]) for x in pl["hand"])  # noqa: E731
    hand_ids = lambda pl: sorted((x["id"], x["upgraded"]) for x in pl["hand"])  # noqa: E731
    same_hand = hand_ids(s["player"]) == hand_ids(p)  # not after a random draw (which copy, upgraded or not)
    if same_hand and "piles" not in skip and "SNECKO_EYE" not in sim.relics and costs(s["player"]) != costs(p):
        out.append(f"hand costs: sim={costs(s['player'])} live={costs(p)}")
    for x in p["hand"]:  # card_to_dict's upgraded title, e.g. "Bash+"
        if x["upgraded"] and x["id"] in UPGRADABLE and x["title"] != CARDS[x["id"] + "+"].title:
            out.append(f"title: sim={CARDS[x['id'] + '+'].title} live={x['title']}")
    if "enemies" in skip:
        return out
    if [e["modelId"] for e in s["enemies"]] != [e["modelId"] for e in after["enemies"]]:
        return out + [f"enemies: sim={[e['modelId'] for e in s['enemies']]} live={[e['modelId'] for e in after['enemies']]}"]
    # Same monsters in the same order, so pair them by position (summons insert in front).
    before_ids = {e["combatId"] for e in before["enemies"]}
    for se, le in zip([e for e in sim.enemies if e.in_combat], after["enemies"]):
        cid = le["combatId"]
        if cid not in before_ids:  # spawned this step: HP is a fresh random roll
            continue
        prev_move = logs[cid][-1] if logs[cid] else None
        for name in ENEMY_PW:
            if se.pw.get(name, 0) != _power(le, name):
                out.append(f"{se.defn.model_id}#{cid} {name}: sim={se.pw.get(name, 0)} live={_power(le, name)}")
        if se.hp != le["hp"] and prev_move != "HATCH_MOVE":  # a hatchling's HP is rolled
            out.append(f"{se.defn.model_id}#{cid}.hp: sim={se.hp} live={le['hp']}")
        if not le["isAlive"]:
            continue
        for name, sv, lv in (("block", se.block, le["block"]), ("strength", se.strength, _power(le, "StrengthPower")),
                             ("vulnerable", se.vulnerable, _power(le, "VulnerablePower")),
                             ("weak", se.weak, _power(le, "WeakPower")),
                             ("mangle", se.mangle, _power(le, "ManglePower")),
                             ("artifact", se.artifact, _power(le, "ArtifactPower")),
                             ("slippery", se.slippery, _power(le, "SlipperyPower")),
                             ("plow", se.plow, _power(le, "PlowPower"))):
            if sv != lv:
                out.append(f"{se.defn.model_id}#{cid}.{name}: sim={sv} live={lv}")
        atk = lambda e: next((i["totalDamage"] for i in e["intent"]["intents"] if i["type"] == "Attack"), 0)  # noqa: E731
        if se.move == le["intent"]["moveId"] and atk(sim._enemy_dict(0, se)) != atk(le):  # random picks may differ
            out.append(f"{se.defn.model_id}#{cid} intent damage: sim={atk(sim._enemy_dict(0, se))} live={atk(le)}")
        if action == "end" and logs[cid] and logs[cid][-1] in se.defn.follow:  # (stun follow-ups are overrides)
            prev = logs[cid][-1]  # move just performed
            follow = se.defn.follow[prev]
            legal = BRANCHES.get(follow) if isinstance(follow, str) and follow in BRANCHES else legal_moves(follow, logs[cid])
            if prev == "SNORE_MOVE":  # asleep until Slumber runs out
                legal = ["SNORE_MOVE", "ROLL_OUT_MOVE"]
            if "ImbalancedPower" in se.pw:  # a fully blocked Headbutt
                legal = [*legal, "STUNNED"]
            # A stun before the enemy's turn (The Bomb breaking the Beast's Plow) means the logged move never ran: the
            # sim's own next move is then the reference.
            if le["intent"]["moveId"] not in legal and le["intent"]["moveId"] != se.move:
                out.append(f"{se.defn.model_id}#{cid} next move: live={le['intent']['moveId']} legal={legal}")
    return out


def _answer(kind: str, hand: int, options: list[str], slots: list[int] | None = None) -> str:
    """A random answer to a prompt of this kind: the command, as env.step sends it. hand: the hand's size;
    options: the offered ids ("X+" upgraded) for "generated", "draw" and "discard"; slots: the hand slots a "hand"
    prompt offers (Touch of Insanity), else all."""
    if kind == "hand_multi":
        return "choose_done" if not hand or random.random() < 0.3 else f"choose {random.randrange(hand)}"
    if kind == "generated":
        i = random.randrange(len(options) + 1)
        return "choose_skip" if i == len(options) else f"choose_generated {i}"
    if kind in ("draw", "discard"):
        return f"choose_{kind} {random.choice(options).removesuffix('+')}"
    return f"choose {random.choice(slots) if slots else random.randrange(max(hand, 1))}"


def answer_prompts(sim: SimCombat, client, after: dict, played: str, powers: set[str]) -> tuple[dict, str, list[str], bool]:
    """Answer every open prompt in both, the same random way. (live after, the answers, mismatches, whether only one
    side asked: then the sim picked at random, so its piles can't be compared). The sim can't pause an autoplay or
    Stratagem's mid-draw pick, so a live prompt from those is expected; any other one-sided prompt is a mismatch."""
    said, problems, one_sided = "", [], False
    sc = SimClient()
    sc._combat = sim
    while sim.pending_choice or after.get("choice"):
        mine, live = sim.pending_choice or {}, after.get("choice") or {}
        live_ids = ids({"id": i, "upgraded": u, "cost": 1} for i, u in zip(live.get("options") or [], live.get("upgraded") or []))
        if mine and live and mine["kind"] == live["kind"]:
            if live["kind"] == "generated":  # new random cards: the sim offers what the game offered
                sim._options, mine["options"] = list(live_ids), list(live_ids)
            elif live["kind"] == "draw" and sorted(map(str, sim._options)) != sorted(live_ids):  # Seeker Strike's random 3
                pool, opts = list(sim.draw_pile), []
                for cid in live_ids:
                    j = next((j for j, d in enumerate(pool) if d == cid), None)
                    if j is None:
                        break
                    opts.append(pool.pop(j))
                else:
                    sim._options, mine["options"] = opts, [str(c) for c in opts]
            options = mine.get("options") or live_ids or list(dict.fromkeys(sim.discard_pile))
            if mine["kind"] == "upgrade":
                cmd = f"choose {random.choice([i for i, x in enumerate(sim.hand) if x in UPGRADABLE] or [0])}"
            else:
                cmd = _answer(mine["kind"], len(sim.hand), options, mine.get("slots"))
            sc.exec(cmd)
            client.exec(cmd)
            said += f" {cmd}"
        else:
            one_sided = True
            if mine or not ("StratagemPower" in powers or live.get("source") != played):
                problems.append(f"prompt: sim={mine or None} live={live or None}")
            if mine:
                cmd = _answer(mine["kind"], len(sim.hand), mine.get("options") or list(dict.fromkeys(sim.discard_pile)), mine.get("slots"))
                sc.exec(cmd)
                said += f" sim:{cmd}"
            if live:
                cmd = "choose_option 0" if live["kind"] == "deck" else _answer(live["kind"], len(after["player"]["hand"]), live_ids,
                                                                                live.get("slots"))
                client.exec(cmd)
                said += f" live:{cmd}"
        after = wait_ready(client)
    return after, said, list(dict.fromkeys(problems)), one_sided


def wait_ready(client) -> dict:
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        c = client.combat()
        choice = c.get("choice") or {}
        if choice.get("kind") == "deck":  # Knowledge Demon's curse: the sim takes the first option too
            client.exec("choose_option 0")
            continue
        if not c.get("inCombat") or _ready(c):
            return c
        time.sleep(0.05)
    raise TimeoutError("turn never returned to the player")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fights", type=int, default=3, help="live fights per encounter")
    ap.add_argument("--encounters", default="weak")
    ap.add_argument("--deck", help="comma-separated card ids to use instead of random decks")
    ap.add_argument("--new-cards", action="store_true", help="decks of 4 starter cards + 10 Uncommons/Rares")
    ap.add_argument("--colorless", action="store_true",
                    help="decks of 4 starter cards + 3 others + 4-8 colorless cards, each upgraded with p=0.5")
    ap.add_argument("--potions", type=int, default=0, help="random potions held at the start of each fight (no Fairy in a "
                    "Bottle: it is never drunk), each drunk by the random policy")
    ap.add_argument("--relics", type=int, default=0, help="random modeled combat relics each fight starts with (added with `relic`, "
                    "taken off before the next fight)")
    ap.add_argument("--enchant", type=int, default=0, help="enchant this many hand cards at each fight's start with the console's "
                    "`enchant <ID> <amount> <hand-index>`, cycling through the sim's enchantments (each gets staged)")
    ap.add_argument("--relic-pool", help="comma-separated relic ids --relics draws from instead of every stageable one")
    ap.add_argument("--enchant-pool", help="comma-separated enchantments --enchant cycles through instead of all of them")
    ap.add_argument("--upgraded", action="store_true",
                    help="decks of 4 starter cards + 6 special cards + 4 others, each upgraded with p=0.5")
    args = ap.parse_args()
    if args.deck:
        env_module.random_deck = lambda rng, *_: args.deck.split(",")
    elif args.new_cards:
        pool = UNCOMMONS + RARES
        env_module.random_deck = lambda rng, *_: ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"] + \
            [str(c) for c in rng.choice(pool, size=10)]
    elif args.colorless:  # not Splash or Alchemize: no shop sells them
        pool = [c for c in COLORLESS if c not in NOT_BUYABLE]
        env_module.random_deck = lambda rng, *_: [upgrade(c) if rng.random() < 0.5 else c for c in
                                                  ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"]
                                                  + [str(c) for c in rng.choice(COMMONS + UNCOMMONS + RARES, size=3)]
                                                  + [str(c) for c in rng.choice(pool, size=rng.integers(4, 9))]]
    elif args.upgraded:
        env_module.random_deck = lambda rng, *_: [upgrade(c) if rng.random() < 0.5 else c for c in
                                                  ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"]
                                                  + [str(c) for c in rng.choice(SPECIAL, size=6)]
                                                  + [str(c) for c in rng.choice(COMMONS + UNCOMMONS + RARES, size=4)]]
    encounters = parse_encounters(args.encounters)

    env = STS2CombatEnv(client=AutoSpireClient(), random_decks=True)
    client = env.client
    staged: list[str] = []
    if args.relics:  # each fight's relics go on right before its `fight`, so their start-of-combat hooks run live
        real_exec = client.exec

        def exec_with_relics(cmd, *a, **kw):
            if cmd.startswith("fight "):
                for r in staged:
                    real_exec(f"relic remove {r}", settle=0.1)
                staged[:] = random.sample(args.relic_pool.split(",") if args.relic_pool else RELIC_STAGE, args.relics)
                for r in staged:
                    real_exec(f"relic {r}", settle=0.3)
            return real_exec(cmd, *a, **kw)
        client.exec = exec_with_relics
    steps = mismatched = 0
    played_ids: set[str] = set()
    drunk_ids: set[str] = set()  # staged; potions_used: drunk
    to_stage: list[str] = []
    potions_used: set[str] = set()
    ench_queue: list[str] = []
    ench_staged: set[str] = set()
    for enc in encounters:
        env.encounters = [enc]
        for fight in range(args.fights):
            env.reset()
            if args.potions:  # live slots carry over between fights: drop them, then stage this fight's
                for i, pid in enumerate(client.combat().get("potionSlots") or []):
                    if pid:
                        client.exec(f"drop_potion {i}", settle=0.3)
                while len(to_stage) < args.potions:  # every potion in turn, in a random order: each one gets staged
                    to_stage += random.sample(DRINKABLE, len(DRINKABLE))
                for pid in [to_stage.pop() for _ in range(args.potions)]:
                    client.exec(f"potion {pid}", settle=0.3)
                    drunk_ids.add(pid)
                client.wait_for(lambda c: _ready(c) and sum(map(bool, c.get("potionSlots") or [])) == args.potions, timeout=15.0)
            if args.enchant:  # mid-fight, so Imbued's turn-1 autoplay has passed; its bottom-of-pile start isn't checked here
                staged_n = 0
                for i, x in enumerate(client.combat()["player"]["hand"]):
                    cid = x["id"] + "+" * bool(x.get("upgraded"))
                    if staged_n >= args.enchant or x.get("enchantment") or cid not in CARDS:
                        continue
                    if not ench_queue:
                        # Not CLONE (no combat effect) or GOOPY: the game's Goopy.AfterCardPlayed bumps DeckVersion.Enchantment, which
                        # is null for a copy enchanted mid-fight (NullReferenceException, the play is lost); live_check's Pael's Claw
                        # check covers Goopy from the deck.
                        pool = args.enchant_pool.split(",") if args.enchant_pool else [n for n in ENCHANTMENTS if n not in ("CLONE", "GOOPY")]
                        ench_queue += random.sample(pool, len(pool))
                    name = next((n for n in ench_queue if can_enchant(cid, n)), None)
                    if name is None:
                        continue
                    ench_queue.remove(name)
                    client.exec(f"enchant {name} {ENCHANT_AMOUNTS.get(name, 1)} {i}", settle=0.3)
                    ench_staged.add(name)
                    staged_n += 1
            action = played = ""
            hand = []
            try:
                c = client.combat()
                logs = defaultdict(list)  # combatId -> performed moves (summons join mid-fight)
                snecko = None  # the round Snecko Oil was drunk: hand costs are random for the rest of it
                enlightened = False  # Enlightenment+ played this fight: its cost cuts last the combat
                sim = prev = None
                print(f"[{enc} #{fight}] {sorted(staged)} " + ", ".join(f"{e['modelId']}({e['hp']})" for e in c["enemies"]))
                while c.get("inCombat"):
                    hand = c["player"]["hand"]
                    playable = [i for i, x in enumerate(hand) if x["canPlay"] and x["id"] in CARDS and x["id"] not in CHOICE_CARDS]  # (no prompts)
                    idx = random.choice(playable) if playable and random.random() < 0.85 else None
                    living = [e for e in c["enemies"] if e["isAlive"]]
                    slots = [i for i, pid in enumerate(c.get("potionSlots") or []) if pid in USABLE and USABLE[pid] != "auto"]
                    pslot = random.choice(slots) if slots and random.random() < 0.15 else None  # drink one instead
                    if pslot is not None:
                        idx = None
                    played = c["potionSlots"][pslot] if pslot is not None else hand[idx]["id"] if idx is not None else ""
                    end = idx is None and pslot is None
                    if idx is not None:
                        played_ids |= {played} | ({played + "+"} if hand[idx]["upgraded"] else set())
                    powers = {x["name"] for x in c["player"]["powers"]}
                    skip = {"enemies"} if (played in RANDOM_TARGETS or powers & RANDOM_TARGET_POWERS) and \
                        len(living) > 1 else set()
                    skip |= {"piles"} if played in RANDOM_EXHAUST or powers & RANDOM_PILE_POWERS else set()
                    # Personal Hive puts each hit's Dazed at random places in the draw pile before the card's own draws
                    # (Pillage, Pommel Strike): which cards they draw is random.
                    if idx is not None and hand[idx]["type"] == "Attack" and (CARDS[played].draw or played == "PILLAGE") and \
                            any(_power(e, "PersonalHivePower") for e in living):
                        skip |= {"piles"}
                    # Hellraiser's turn-start Strike autoplays count as Attacks played (Nunchaku's counter, Kusarigama, ...): not replayable.
                    if end and "HellraiserPower" in powers and {"NUNCHAKU", "KUSARIGAMA", "SHURIKEN", "KUNAI", "ORNAMENTAL_FAN"} & set(c.get("simRelics") or ()):
                        skip |= {"player", "enemies"}
                    # Mayhem's turn-start autoplay may have used up Vambrace's doubling, which /combat doesn't show.
                    if "MayhemPower" in powers and "VAMBRACE" in (c.get("simRelics") or ()):
                        skip |= {"player"}
                    # Kusarigama's 6 damage goes to a random enemy after every third Attack.
                    if "KUSARIGAMA" in (c.get("simRelics") or ()) and len(living) > 1 and idx is not None and hand[idx]["type"] == "Attack":
                        skip |= {"enemies"}
                    if pslot is not None:
                        skip |= {"piles"} if played in RANDOM_PILE_POTIONS else set()
                        skip |= {"potions"} if played == "ENTROPIC_BREW" else set()
                        skip |= {"enemies"} if played == "DISTILLED_CHAOS" and len(living) > 1 else set()
                    if end and "MayhemPower" in powers and len(living) > 1:  # its turn-start autoplay hits at random
                        skip |= {"enemies"}
                    if end and "StampedePower" in powers:  # autoplays a random Attack from hand
                        skip |= {"enemies", "piles"}
                        if len({c for x, c in zip(hand, ids(hand)) if x["type"] == "Attack"}) > 1:  # which one: random
                            skip |= {"player"}
                    # Random target exercises targeting.
                    tgt = random.choice(living) if (idx is not None and hand[idx]["targetType"] == "AnyEnemy") or (
                        pslot is not None and USABLE[played] == "enemy") else None
                    action = "end" if end else f"play {idx}" if pslot is None else f"potion {pslot} {played}"
                    action += "" if tgt is None else f" @{tgt['modelId']}"
                    prev = sim
                    sim = load(c, logs, prev, live_costs=snecko == c["round"] or "SNECKO_EYE" in (c.get("simRelics") or ())
                               or any(x.get("enchantment") == "SLITHER" for x in c["player"]["hand"]),  # Slither: a random cost on draw
                               combat_costs=enlightened)
                    if pslot is None and played == "ENLIGHTENMENT":  # its cost cut lasts the turn (+: the combat): /combat shows only costs
                        snecko = c["round"]
                        enlightened |= bool(hand[idx]["upgraded"])
                    if pslot is not None:
                        potions_used.add(played)
                        snecko = c["round"] if played == "SNECKO_OIL" else snecko
                        sim.use_potion(pslot, None if tgt is None else c["enemies"].index(tgt) + 1)
                        client.exec(f"potion {pslot}" + ("" if tgt is None else f" {tgt['combatId']}"))
                    elif idx is None:
                        sim.end_turn()
                        client.end_turn()
                        for e in c["enemies"]:  # everything in combat acts, dead illusions included
                            logs[e["combatId"]].append(e["intent"]["moveId"])
                    else:
                        sim.play_card(idx, None if tgt is None else c["enemies"].index(tgt) + 1)
                        client.play(idx, None if tgt is None else tgt["combatId"])
                    after = wait_ready(client)
                    after, said, prompt, one_sided = answer_prompts(sim, client, after, played, powers)
                    action += said
                    if one_sided:
                        skip |= {"piles"}
                    if sim.shuffles and "HellraiserPower" in powers:  # drew random cards, and Strikes autoplay
                        skip |= {"enemies", "piles"}
                    if sim.shuffles and played in ("CASCADE", "HAVOC", "DISTILLED_CHAOS"):  # autoplayed cards from a fresh shuffle: random
                        skip |= {"enemies", "piles", "player"}
                    if sim.shuffles and "MayhemPower" in powers:  # autoplays the top card after the turn's draw: random
                        skip |= {"enemies", "piles", "player"}
                    if played in RANDOM_PLAYS:
                        skip |= {"enemies", "piles", "player"}
                    if sim.shuffles and played == "PILLAGE":  # draws until a non-Attack from a fresh shuffle: random
                        skip |= {"piles"}
                    problems = prompt + diff(c, action, after, sim, logs, skip)
                    steps += 1
                    if problems:
                        mismatched += 1
                        print(f"  round {c['round']} {action} ({hand[idx]['id'] if idx is not None else ''}): " + "; ".join(problems))
                        with open("validate_mismatches.jsonl", "a") as f:  # replay offline with load()
                            f.write(json.dumps({"before": c, "action": action, "idx": idx, "after": after,
                                                "target": None if tgt is None else c["enemies"].index(tgt) + 1,
                                                "history": {k: getattr(prev, k) for k in HISTORY_FIELDS} if prev else None,
                                                "logs": logs, "problems": problems}) + "\n")
                        pw = lambda x: {q["name"]: q["amount"] for q in x["player"]["powers"]}  # noqa: E731
                        print(f"    powers {pw(c)}; hand {[x['id'] for x in hand]} -> live "
                              f"{[x['id'] for x in (after.get('player') or {}).get('hand', [])]} / sim {sim.hand}")
                    c = after
            except (requests.RequestException, TimeoutError) as exc:  # a hung live game: restart it, next fight
                print(f"  live game stopped responding after {action} ({played}), hand {[x['title'] for x in hand]}: {exc!r}")
                env._needs_restart = True
    print(f"\n{steps} steps compared, {mismatched} with mismatches")
    print(f"cards played: {len(played_ids - {''})}; new cards never played: "
          f"{sorted(set(UNCOMMONS + RARES) - played_ids)}")
    if args.upgraded:
        print(f"upgraded special cards never played: {sorted({c + '+' for c in SPECIAL} - played_ids)}")
    if args.enchant:
        print(f"enchantments staged: {sorted(ench_staged)}; never staged: {sorted(set(ENCHANTMENTS) - {'CLONE', 'GOOPY'} - ench_staged)}")
    if args.potions:
        print(f"potions drunk: {len(potions_used)}; staged but never drunk: {sorted(drunk_ids - potions_used)}; "
              f"never staged: {sorted(set(DRINKABLE) - drunk_ids)}")
    if args.colorless:
        print(f"colorless cards never played: {sorted(set(COLORLESS) - NOT_BUYABLE - played_ids)}")


if __name__ == "__main__":
    main()
