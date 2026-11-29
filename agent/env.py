"""Gymnasium environment for STS2 combat, scoped to a single fixed encounter.

Action space: Discrete(N_ACTIONS)
  a < END_TURN -> play hand card a // MAX_ENEMIES at enemy slot a % MAX_ENEMIES
                  (slot = index into the living-enemy list, sent as its combatId;
                  only AnyEnemy cards use the slot — others are masked to slot 0)
  END_TURN     -> end turn
  a > END_TURN -> use potion slot (a - POTION_ACTION) // MAX_ENEMIES at enemy slot % MAX_ENEMIES
                  (live too: /combat sends potionSlots; a prompt potion's prompt names it as source)
  CHOOSE_HAND + i      -> answer a hand card prompt with hand card i
  CHOOSE_DISCARD + k   -> answer a discard prompt with CARD_IDS[k]
  CHOOSE_GENERATED + i -> take generated option i (Discovery); CHOOSE_SKIP -> take none
  CHOOSE_DRAW + k      -> answer a draw-pile prompt with CARD_IDS[k]
  CHOOSE_DONE          -> end a multi-pick hand prompt (Purity; its picks are CHOOSE_HAND)

Observation space: Box(OBS_DIM,) float32 — see _encode() for the layout.

Episode = one combat against an encounter sampled uniformly from `encounters`
(NIBBITS_WEAK only by default; see ENCOUNTER_GROUPS for the Act 1 sets).
Reset forces a clean fight via the game's own dev-console `fight` command,
which clears any pending screens (see docs/modding-approach.md), so this
works whether the previous episode ended in a win, a loss, or mid-turn.
"""
from __future__ import annotations

import time

import numpy as np
import gymnasium as gym
import requests
from gymnasium import spaces

from client import AutoSpireClient
from grow import insert_map
from sim.cards import CARDS, CHOICE_CARDS, COLORLESS_RARES, COLORLESS_UNCOMMONS, COMMONS, NOT_BUYABLE, RARES, UNCOMMONS, UPGRADABLE, base_id, is_upgraded, starter_deck, upgrade
from sim.engine import ENEMY_PW, HIVE_ENCOUNTERS, MONSTERS, SimLoopError
from sim.potions import MAX_POTION_SLOTS, POTION_CAP, POTION_IDS, POTION_SLOTS, USABLE
from sim.relics import COMBAT_RELICS, RELIC_IDS, RELIC_POOL

MAX_HAND = 10
MAX_ENEMIES = 6  # OvicopterNormal.Slots
ENCOUNTER = "NIBBITS_WEAK"
WEAK_ENCOUNTERS = ("NIBBITS_WEAK", "SLIMES_WEAK", "SHRINKER_BEETLE_WEAK", "FUZZY_WURM_CRAWLER_WEAK")
NORMAL_ENCOUNTERS = ("NIBBITS_NORMAL", "SLIMES_NORMAL", "OVERGROWTH_CRAWLERS",
                     "MAWLER_NORMAL", "FLYCONID_NORMAL", "RUBY_RAIDERS_NORMAL",
                     "INKLETS_NORMAL", "CUBEX_CONSTRUCT_NORMAL", "VINE_SHAMBLER_NORMAL", "FOGMOG_NORMAL",
                     "SNAPPING_JAXFRUIT_NORMAL", "SLITHERING_STRANGLER_NORMAL")
ELITE_ENCOUNTERS = ("BYGONE_EFFIGY_ELITE", "BYRDONIS_ELITE", "PHROG_PARASITE_ELITE")
BOSS_ENCOUNTERS = ("VANTOM_BOSS", "CEREMONIAL_BEAST_BOSS", "THE_KIN_BOSS")
ENCOUNTER_GROUPS = {"hive": HIVE_ENCOUNTERS, "weak": WEAK_ENCOUNTERS, "normal": NORMAL_ENCOUNTERS, "hallway": WEAK_ENCOUNTERS + NORMAL_ENCOUNTERS,
                    "elite": ELITE_ENCOUNTERS, "boss": BOSS_ENCOUNTERS,
                    "act1": WEAK_ENCOUNTERS + NORMAL_ENCOUNTERS + ELITE_ENCOUNTERS + BOSS_ENCOUNTERS}


def parse_encounters(arg: str) -> list[str]:
    """CLI --encounters: comma-separated encounter ids and/or group names (weak/normal/hallway/elite/boss/act1)."""
    return [enc for part in arg.split(",") for enc in ENCOUNTER_GROUPS.get(part, (part,))]
MAX_STEPS = 250  # card plays count as steps; bosses (Ceremonial Beast: 252 HP) take many turns
END_TURN = MAX_HAND * MAX_ENEMIES

# Monster identity matters (which one applies Shrink, whose Strength stacks) and HP alone
# only hints at it; the one-hots cover every monster and card the sim models.
MONSTER_IDS = sorted(MONSTERS)
CARD_IDS = sorted(c for c in CARDS if not is_upgraded(c))
CARD_FEATURES = 6 + len(CARD_IDS)  # cost, can_play, is_attack, is_skill, is_power, upgraded + identity
# hp, block, energy, maxEnergy, shrunk, vulnerable, frail, tangled, constrict, strength, weak,
# ringing, cards played this turn, round, + the amount of each power the player's cards apply.
# ponytail: "exhausted / lost HP this turn" (Evil Eye, Spite, ...) aren't in /combat, so not observed.
PLAYER_POWERS = sorted(({name for c in CARDS.values() for name, _ in c.powers} - {"StrengthPower", "DexterityPower"})  # Dexterity has its own feature
                       | {"TenderPower", "TaintedPower", "SurroundedPower", "DisintegrationPower"}  # put there by Hive monsters
                       | {"BlockNextTurnPower", "TheBombPower"}  # applied by special cards (Prolong, The Bomb)
                       | {"NoEnergyGainPower"}  # no card applies it since the 2026-11-20 patch (Expect a Fight); kept so the layout doesn't move
                | {"ClarityPower", "DuplicationPower", "RadiancePower", "RegenPower", "GigantificationPower", "BufferPower",
                   "RitualPower"})  # applied by potions
PLAYER_FEATURES = 14 + len(PLAYER_POWERS)
PILE_FEATURES = 3 * len(CARD_IDS)  # per-card counts in draw, discard and exhaust piles
# hp frac, hp, block, intent_damage, is_attack_intent, vulnerable, strength, artifact, slippery,
# plow, weak, mangle, is_alive + identity
ENEMY_FEATURES = 13 + len(MONSTER_IDS) + len(ENEMY_PW)
# Appended after everything above so grown models keep their old inputs (grow.py):
# potion slots (one-hot per slot), Dexterity, this-turn Dexterity.
POTION_FEATURES = POTION_SLOTS * len(POTION_IDS) + 2
RELIC_COUNTERS = (("pen_nib", 10), ("nunchaku", 10), ("tuning_fork", 10), ("happy_flower", 3), ("pendulum", 3),
                  ("joss_paper", 5), ("lizard_used", 1), ("tea_set", 1))
RELIC_POWERS = (("ThornsPower", 5), ("VigorPower", 10), ("SelfFormingClayPower", 5))
# Appended after POTION_FEATURES: slots 3-4 one-hot, relic multi-hot, counters, this turn's Attacks and Skills mod 3, powers.
RELIC_FEATURES = (MAX_POTION_SLOTS - POTION_SLOTS) * len(POTION_IDS) + len(RELIC_IDS) + len(RELIC_COUNTERS) + 2 + len(RELIC_POWERS)
# Appended after that: a card prompt is open (hand, discard), and which card asked.
CHOICE_FEATURES = 2 + len(CHOICE_CARDS)
# Appended last: an upgrade prompt is open (Armaments), and the prompt cards that came with upgrades.
UPGRADE_PROMPT_CARDS = ("TRUE_GRIT", "ARMAMENTS")  # True Grit+ asks a hand prompt
UPGRADE_FEATURES = 1 + len(UPGRADE_PROMPT_CARDS)
# Appended after that: a generated / draw / hand_multi prompt is open, each generated option's identity, and which
# colorless card asked. Stratagem isn't one: its pick is random (engine._stratagem).
COLORLESS_PROMPT_CARDS = ("DISCOVERY", "PURITY", "SECRET_TECHNIQUE", "SECRET_WEAPON", "SEEKER_STRIKE", "THINKING_AHEAD", "ENTROPY")
PROMPT_KINDS = ("generated", "draw", "hand_multi")
GENERATED_OPTIONS = 3
PROMPT_FEATURES = len(PROMPT_KINDS) + GENERATED_OPTIONS * len(CARD_IDS) + len(COLORLESS_PROMPT_CARDS)
# Appended last (plan 2b): which potion asked, a hand_multi's picks left / 10, and a draw prompt's offered cards by id.
POTION_PROMPTS = ("ATTACK_POTION", "SKILL_POTION", "POWER_POTION", "COLORLESS_POTION", "GAMBLERS_BREW", "ASHWATER",
                  "TOUCH_OF_INSANITY", "DROPLET_OF_PRECOGNITION", "LIQUID_MEMORIES",
                  "TOOLBOX", "GAMBLING_CHIP")  # plan 2c: the relics whose turn-1 prompts open before the first card
POTION_PROMPT_FEATURES = len(POTION_PROMPTS) + 1 + len(CARD_IDS)
# Appended last (plan 2c): the counters of the run-level relics a fight carries (Pumpkin Candle's Kindle), potion slots 5-9.
NEW_COUNTERS = (("kindle", 5),)
RELIC_2C_FEATURES = len(NEW_COUNTERS) + (POTION_CAP - MAX_POTION_SLOTS) * len(POTION_IDS)
OBS_DIM = (MAX_HAND * CARD_FEATURES + PLAYER_FEATURES + PILE_FEATURES + MAX_ENEMIES * ENEMY_FEATURES + POTION_FEATURES
           + RELIC_FEATURES + CHOICE_FEATURES + UPGRADE_FEATURES + PROMPT_FEATURES + POTION_PROMPT_FEATURES + RELIC_2C_FEATURES)
POTION_ACTION = END_TURN + 1  # potion actions come after END_TURN, so old action indices are unchanged
# Card prompts: pick hand slot i, or a discard-pile card by id. Appended after the potion block.
CHOOSE_HAND = POTION_ACTION + MAX_POTION_SLOTS * MAX_ENEMIES  # slots 3-4 extend the potion block
CHOOSE_DISCARD = CHOOSE_HAND + MAX_HAND
CHOOSE_GENERATED = CHOOSE_DISCARD + len(CARD_IDS)  # the colorless prompts, appended after the discard block
CHOOSE_SKIP = CHOOSE_GENERATED + GENERATED_OPTIONS
CHOOSE_DRAW = CHOOSE_SKIP + 1
CHOOSE_DONE = CHOOSE_DRAW + len(CARD_IDS)
POTION_ACTION_2 = CHOOSE_DONE + 1  # potion slots 5-9, appended last (plan 2c)
N_ACTIONS = POTION_ACTION_2 + (POTION_CAP - MAX_POTION_SLOTS) * MAX_ENEMIES


def potion_action(slot: int, target: int = 0) -> int:
    base = POTION_ACTION + slot * MAX_ENEMIES if slot < MAX_POTION_SLOTS else POTION_ACTION_2 + (slot - MAX_POTION_SLOTS) * MAX_ENEMIES
    return base + target


def potion_slot_target(action: int) -> tuple[int, int]:
    if action >= POTION_ACTION_2:
        slot, target = divmod(action - POTION_ACTION_2, MAX_ENEMIES)
        return slot + MAX_POTION_SLOTS, target
    return divmod(action - POTION_ACTION, MAX_ENEMIES)
# ponytail: a fight-level reward can't see that a potion saved now helps a later fight, so each use
# costs this much HP's worth (x hp_weight). Tune from run.py's potions_used / held_at_death numbers.
POTION_COST_HP = 5


def _encode_card(card: dict) -> list[float]:
    return [
        card["cost"] / 5.0,
        float(card["canPlay"]),
        float(card["type"] == "Attack"),
        float(card["type"] == "Skill"),
        float(card["type"] == "Power"),
        float(card["upgraded"]),
    ] + [float(base_id(card["id"]) == cid) for cid in CARD_IDS]


def _asks(card: dict) -> bool:
    """Playing it opens a card prompt: the three choice cards, Armaments (Armaments+ upgrades them all), True Grit+, the
    colorless prompt cards (Entropy's power asks at each turn start)."""
    b, up = base_id(card["id"]), bool(card["upgraded"])
    return b in CHOICE_CARDS + COLORLESS_PROMPT_CARDS or (b == "ARMAMENTS" and not up) or (b == "TRUE_GRIT" and up)


# What a g3 model (the grown 2b pair, 3f3d51b) lacks. grow.py's maps place its inputs and actions by name; everything new was appended.
NEW_CARDS = {"CLUMSY", "DEBT", "DECAY", "DOUBT", "GUILTY", "INJURY", "NORMALITY", "REGRET", "SHAME", "WRITHE", "GREED", "CURSE_OF_THE_BELL",
             "NEOWS_FURY", "BREAK", "RELAX", "BRIGHTEST_FLAME", "CORRUPTION", "LUMINESCE", "SOOT"}
NEW_POWERS = {"CorruptionPower"}  # PLAYER_POWERS entries a g3 model lacks
NEW_RELICS = {
    "ALCHEMICAL_COFFER", "ARCANE_SCROLL", "ARCHAIC_TOOTH", "ASTROLABE", "BIIIG_HUG", "BLACK_STAR", "BOOMING_CONCH",
    "CALLING_BELL", "CURSED_PEARL", "DINGY_RUG", "DOLLYS_MIRROR", "DRIFTWOOD", "DUSTY_TOME", "ECTOPLASM", "EMPTY_CAGE",
    "FISHING_ROD", "GAMBLING_CHIP", "GLASS_EYE", "GOLDEN_PEARL", "HEFTY_TABLET", "LARGE_CAPSULE", "LASTING_CANDY", "LAVA_ROCK",
    "LEAD_PAPERWEIGHT", "LEAFY_POULTICE", "LOST_COFFER", "NEOWS_BONES", "NEOWS_TALISMAN", "NEOWS_TORMENT", "NEW_LEAF",
    "NUTRITIOUS_OYSTER", "PAELS_BLOOD", "PAELS_FLESH", "PAELS_HORN", "PAELS_TEARS", "PAELS_TOOTH", "PAELS_WING", "PANDORAS_BOX",
    "PETRIFIED_TOAD", "PHIAL_HOLSTER", "PHILOSOPHERS_STONE", "POMANDER", "PRECARIOUS_SHEARS", "PRECISE_SCISSORS",
    "PRISMATIC_GEM", "PUMPKIN_CANDLE", "RADIANT_PEARL", "RAZOR_TOOTH", "RUNIC_PYRAMID", "SAND_CASTLE", "SCROLL_BOXES",
    "SEAL_OF_GOLD", "SILKEN_TRESS", "SILVER_CRUCIBLE", "SMALL_CAPSULE", "SNECKO_EYE", "SOZU", "STONE_HUMIDIFIER", "STORYBOOK",
    "TOASTY_MITTENS", "TOOLBOX", "TOUCH_OF_OROBAS", "VELVET_CHOKER", "VERY_HOT_COCOA", "YUMMY_COOKIE"}
NEW_POTIONS = {"SHAPED_ROCK"}
OLD_RELIC_IDS = [r for r in RELIC_IDS if r not in NEW_RELICS]
OLD_POTION_IDS = tuple(p for p in POTION_IDS if p not in NEW_POTIONS)
OLD_POTION_PROMPTS = POTION_PROMPTS[:-2]  # TOOLBOX and GAMBLING_CHIP were appended in plan 2c


def combat_maps() -> tuple[list[int], list[int]]:
    """(obs_map, act_map) for grow.py: where a g3 model (ppo_sts2_sim_boss_g3; 3f3d51b) keeps its inputs and actions.
    ponytail: only that layout; an older model first grows into it with grow.py at its own commit."""
    old_cards = [c for c in CARD_IDS if c not in NEW_CARDS]
    old_powers = [p for p in PLAYER_POWERS if p not in NEW_POWERS]
    pots = (list(OLD_POTION_IDS), POTION_IDS)
    obs = insert_map([6, "cards"] * MAX_HAND + [14, (old_powers, PLAYER_POWERS)] + ["cards"] * 3 + [ENEMY_FEATURES] * MAX_ENEMIES
                     + [pots] * POTION_SLOTS + [2] + [pots] * (MAX_POTION_SLOTS - POTION_SLOTS)
                     + [(OLD_RELIC_IDS, RELIC_IDS), len(RELIC_COUNTERS) + 2 + len(RELIC_POWERS) + CHOICE_FEATURES + UPGRADE_FEATURES + len(PROMPT_KINDS)]
                     + ["cards"] * GENERATED_OPTIONS + [len(COLORLESS_PROMPT_CARDS), (list(OLD_POTION_PROMPTS), POTION_PROMPTS), 1, "cards"],
                     old_cards, CARD_IDS)
    act = insert_map([CHOOSE_DISCARD, "cards", GENERATED_OPTIONS + 1, "cards", 1], old_cards, CARD_IDS)  # discard, generated + skip, draw, done
    return obs, act


def random_deck(rng: np.random.Generator, prompt_practice: bool = False, extras: bool = True) -> list[str]:
    """Starter deck minus 0-3 Strikes/Defends, plus 0-8 random Ironclad cards (with replacement) —
    roughly the decks an Act 1 run sees. Rarity 60/30/10%: Rares oversampled vs. the ~3% of offers
    so the policy learns to play them. extras=False skips the upgrade roll, Armaments in the Commons and
    the colorless additions (the pre-b46b756 decks and rng draws, for choice_test)."""
    deck = starter_deck()
    for _ in range(rng.integers(0, 4)):
        deck.remove(rng.choice([c for c in deck if c != "BASH"]))
    pools = [COMMONS + (("ARMAMENTS",) if extras else ()), UNCOMMONS, RARES]
    deck += [str(rng.choice(pools[rng.choice(3, p=[0.6, 0.3, 0.1])])) for _ in range(rng.integers(0, 9))]
    if prompt_practice and rng.random() < 0.5:  # the prompt cards are rare in offers, so seed them in
        deck.append(str(rng.choice(CHOICE_CARDS if rng.random() < 0.5 else ("ARMAMENTS",) + COLORLESS_PROMPT_CARDS)))
        if rng.random() < 0.5:  # Wounds give Burning Pact and Brand something worth exhausting
            deck += ["WOUND"] * int(rng.integers(1, 3))
    if not extras:
        return deck
    if rng.random() < 0.5:  # a shop's colorless card or two: Uncommon 75%, Rare 25% (a guess; shops stock one of each)
        for _ in range(rng.integers(1, 3)):
            pool = COLORLESS_UNCOMMONS if rng.random() < 0.75 else COLORLESS_RARES
            deck.append(str(rng.choice([c for c in pool if c not in NOT_BUYABLE])))
    # ponytail: 0.2 per card, between Act 1's 0 and Act 2's 0.25 reward roll plus Smith
    return [upgrade(c) if rng.random() < 0.2 else c for c in deck]


def random_potions(rng: np.random.Generator, slots: int = POTION_SLOTS) -> list[str]:
    """0-slots random potions, for random-deck training (so every potion gets practice). Never Fairy in a Bottle: it
    can't be used by hand, so a random slot of it only blocks a slot; it comes through rewards and shops."""
    return [str(rng.choice(sorted(set(USABLE) - {"FAIRY_IN_A_BOTTLE"}))) for _ in range(rng.integers(0, slots + 1))]


def random_relics(rng: np.random.Generator) -> tuple[set[str], dict[str, int]]:
    """0-6 random relics with a combat effect, with random carried counters, so timing relics get practice at every count."""
    held = {str(r) for r in rng.choice(sorted(COMBAT_RELICS), rng.integers(0, 7), replace=False)}
    owner = {"lizard_used": "LIZARD_TAIL", "tea_set": "VENERABLE_TEA_SET"}
    return held, {k: int(rng.integers(0, max(n, 2))) for k, n in RELIC_COUNTERS
                  if owner.get(k, k.upper()) in held}

STACKABLE_POWERS = {"AutomationPower", "PanachePower", "RollingBoulderPower"}


def _power(entity: dict, name: str) -> int:
    amounts = [p["amount"] for p in entity.get("powers") or [] if p["name"] == name]
    if not amounts:
        return 0
    # instanced powers: one entry per copy. Bomb's amount is its turns left, so the soonest matters; the rest add up.
    return min(amounts) if name == "TheBombPower" else sum(amounts) if name in STACKABLE_POWERS else amounts[0]


def _living(combat: dict) -> list[dict]:
    """Living enemies in list order — the slots actions target. A dead illusion stays in
    /combat's list (isAlive=false) until it revives, but can't be hit."""
    return [e for e in combat.get("enemies") or [] if e.get("isAlive")]


def _encode(combat: dict) -> np.ndarray:
    player = combat.get("player") or {}
    hand = player.get("hand") or []
    enemies = _living(combat)

    hand_feats: list[float] = []
    for i in range(MAX_HAND):
        hand_feats += _encode_card(hand[i]) if i < len(hand) else [0.0] * CARD_FEATURES

    player_feats = [
        player.get("hp", 0) / 100.0,
        player.get("block", 0) / 30.0,
        player.get("energy", 0) / 10.0,
        player.get("maxEnergy", 0) / 10.0,
        float(_power(player, "ShrinkPower") != 0),
        _power(player, "VulnerablePower") / 5.0,
        _power(player, "FrailPower") / 5.0,
        _power(player, "TangledPower") / 2.0,
        _power(player, "ConstrictPower") / 10.0,
        _power(player, "StrengthPower") / 5.0,
        _power(player, "WeakPower") / 5.0,
        float(_power(player, "RingingPower") != 0),
        combat.get("cardsPlayedThisTurn", 0) / 10.0,
        combat.get("round", 0) / 20.0,
    ] + [min(_power(player, name), 25) / 5.0 for name in PLAYER_POWERS]
    pile_feats = [sum(base_id(c["id"]) == cid for c in player.get(pile) or []) / 5.0
                  for pile in ("drawPile", "discardPile", "exhaustPile") for cid in CARD_IDS]

    enemy_feats: list[float] = []
    for i in range(MAX_ENEMIES):
        if i < len(enemies):
            e = enemies[i]
            intent = e.get("intent") or {}
            intents = intent.get("intents") or []
            atk = next((it for it in intents if it["type"] == "Attack"), None)
            enemy_feats += [
                e["hp"] / max(e["maxHp"], 1),
                e["hp"] / 50.0,
                e.get("block", 0) / 30.0,
                (atk["totalDamage"] if atk else 0) / 30.0,
                float(atk is not None),
                _power(e, "VulnerablePower") / 5.0,
                _power(e, "StrengthPower") / 10.0,
                float(_power(e, "ArtifactPower")),
                float(_power(e, "SlipperyPower")),
                _power(e, "PlowPower") / 100.0,
                _power(e, "WeakPower") / 5.0,
                _power(e, "ManglePower") / 10.0,
                1.0,
            ] + [float(e.get("modelId") == mid) for mid in MONSTER_IDS] + [min(_power(e, name), 25) / 5.0 for name in ENEMY_PW]
        else:
            enemy_feats += [0.0] * ENEMY_FEATURES

    slots = combat.get("potionSlots") or []
    potion_feats = [float(i < len(slots) and slots[i] == pid) for i in range(POTION_SLOTS) for pid in POTION_IDS]
    potion_feats += [_power(player, "DexterityPower") / 5.0, _power(player, "SpeedPotionPower") / 5.0]

    held = set(combat.get("simRelics") or [])
    ctr = combat.get("relicCounters") or {}
    relic_feats = [float(i < len(slots) and slots[i] == pid) for i in range(POTION_SLOTS, MAX_POTION_SLOTS) for pid in POTION_IDS]
    relic_feats += [float(r in held) for r in RELIC_IDS]
    relic_feats += [ctr.get(k, 0) / n for k, n in RELIC_COUNTERS]
    relic_feats += [ctr.get("attacks", 0) % 3 / 3.0, ctr.get("skills", 0) % 3 / 3.0]
    relic_feats += [_power(player, name) / n for name, n in RELIC_POWERS]

    choice = combat.get("choice") or {}
    choice_feats = [float(choice.get("kind") == "hand"), float(choice.get("kind") == "discard")]
    choice_feats += [float(choice.get("source") == cid) for cid in CHOICE_CARDS]
    choice_feats += [float(choice.get("kind") == "upgrade")] + [float(choice.get("source") == cid) for cid in UPGRADE_PROMPT_CARDS]
    choice_feats += [float(choice.get("kind") == k) for k in PROMPT_KINDS]
    gen = (choice.get("options") or []) if choice.get("kind") == "generated" else []
    choice_feats += [float(i < len(gen) and base_id(gen[i]) == cid) for i in range(GENERATED_OPTIONS) for cid in CARD_IDS]
    choice_feats += [float(choice.get("source") == cid) for cid in COLORLESS_PROMPT_CARDS]
    choice_feats += [float(choice.get("source") == pid) for pid in POTION_PROMPTS]
    choice_feats.append(min(choice.get("left", 0) / 10.0, 1.0) if choice.get("kind") == "hand_multi" else 0.0)
    drawn = {base_id(c) for c in choice.get("options") or []} if choice.get("kind") == "draw" else set()
    choice_feats += [float(cid in drawn) for cid in CARD_IDS]

    choice_feats += [ctr.get(k, 0) / n for k, n in NEW_COUNTERS]
    choice_feats += [float(i < len(slots) and slots[i] == pid) for i in range(MAX_POTION_SLOTS, POTION_CAP) for pid in POTION_IDS]
    return np.array(hand_feats + player_feats + pile_feats + enemy_feats + potion_feats + relic_feats + choice_feats,
                    dtype=np.float32)


def _ready(combat: dict) -> bool:
    """Player can act and no queued action is still resolving (sim has no queue)."""
    return bool(combat.get("inCombat") and combat.get("isPlayPhase") and combat.get("actionsIdle", True))


def _total_enemy_hp(combat: dict) -> int:
    return sum(e["hp"] for e in (combat.get("enemies") or []) if e.get("isAlive"))


def _player_hp(combat: dict) -> int:
    return (combat.get("player") or {}).get("hp", 0)


class STS2CombatEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(
        self,
        encounter: str | tuple[str, ...] | list[str] = ENCOUNTER,
        client: AutoSpireClient | None = None,
        episodes_per_restart: int = 40,
        random_decks: bool = False,
        prompt_practice: bool = False,  # random decks include the card-prompt cards (training only)
        heal: bool = True,  # False: HP carries over from the previous fight (multi-fight runs)
        hp_weight: float = 1.0,  # HP lost costs hp_weight x what dealing that much damage earns
    ):
        super().__init__()
        self.encounters = [encounter] if isinstance(encounter, str) else list(encounter)
        self.client = client or AutoSpireClient()
        self.random_decks = random_decks
        self.prompt_practice = prompt_practice
        self.heal = heal
        self.hp_weight = hp_weight
        self.deck: list[str] | None = None  # fixed deck (e.g. a run's), overriding random/starter
        self.relics: set[str] | None = None  # fixed starting relics (a run's), overriding random
        self.relic_state: dict | None = None
        self.potions: list[str | None] | None = None  # fixed starting potions (a run's), overriding random
        self.action_space = spaces.Discrete(N_ACTIONS)
        self.observation_space = spaces.Box(low=-1.0, high=10.0, shape=(OBS_DIM,), dtype=np.float32)
        self._steps = 0
        self._combat: dict = {}  # last observed state, for action_masks()
        # The live game's CPU/animation backlog only clears on a full process
        # restart (see docs/modding-approach.md) — periodically pay that cost
        # instead of letting every episode's `fight` reset degrade further.
        self.episodes_per_restart = episodes_per_restart
        self._episode_count = 0
        # Set by step() when a live-game HTTP call fails mid-episode, so the
        # *next* reset() forces a full_restart() regardless of the counter —
        # a connection hiccup is exactly the animation/CPU-backlog symptom
        # full_restart() is meant to clear, so treat it as a signal, not
        # just noise to retry past.
        self._needs_restart = False

    def reset(self, *, seed=None, options=None, max_attempts: int = 3):
        super().reset(seed=seed)
        for attempt in range(max_attempts):
            try:
                if self._needs_restart or self._episode_count % self.episodes_per_restart == 0:
                    self.client.full_restart()  # lands inRun=true on the Act 1 map, not yet in combat
                    self._needs_restart = False
                if self.heal:
                    self.client.exec("heal 999")
                # The deck persists across fights in a live run, so set it every episode.
                set_relics = getattr(self.client, "set_relics", None)  # sim only; before set_potions (Potion Belt)
                deck = self.deck or (random_deck(self.np_random, self.prompt_practice) if self.random_decks else starter_deck())
                if not set_relics and not self.deck:  # the live mod can't answer a card prompt
                    deck = [c for c in deck if base_id(c) not in CHOICE_CARDS]
                self.client.set_deck(deck)
                relics, state = (self.relics, self.relic_state) if self.relics is not None else (
                    random_relics(self.np_random) if self.random_decks else (set(), {}))
                if set_relics:
                    set_relics(relics, state if state is not None else {})
                    if self.relics is None:  # random-relic training: Seal of Gold needs some gold to spend (a run's fight sets its own)
                        self.client._combat.gold = int(self.np_random.integers(0, 100)) if "SEAL_OF_GOLD" in relics else 0
                set_potions = getattr(self.client, "set_potions", None)  # sim only
                if set_potions:
                    set_potions(self.potions if self.potions is not None else
                                random_potions(self.np_random, MAX_POTION_SLOTS if "POTION_BELT" in relics else POTION_SLOTS)
                                if self.random_decks else [])
                self.client.exec(f"fight {self.np_random.choice(self.encounters)}", settle=0.5)
                if self.heal:
                    self.client.exec("heal 999")
                combat = self.client.wait_for(_ready, timeout=15.0)
                self._episode_count += 1
                self._steps = 0
                self._combat = combat
                return _encode(combat), {}
            except (requests.RequestException, TimeoutError) as exc:
                print(f"[env] reset() attempt {attempt} failed: {exc!r} — forcing full_restart and retrying")
                self._needs_restart = True
        raise RuntimeError(f"STS2CombatEnv.reset() failed after {max_attempts} attempts")

    def step(self, action: int):
        self._steps += 1
        try:
            prev = self.client.combat()
            prev_enemy_hp = _total_enemy_hp(prev)
            prev_player_hp = _player_hp(prev)

            used_potion = False
            if action == CHOOSE_DONE:
                result = self.client.exec("choose_done")
            elif action >= POTION_ACTION_2:
                result, used_potion = self._potion(prev, int(action))
            elif action >= CHOOSE_DRAW:
                result = self.client.exec(f"choose_draw {CARD_IDS[int(action) - CHOOSE_DRAW]}")
            elif action == CHOOSE_SKIP:
                result = self.client.exec("choose_skip")
            elif action >= CHOOSE_GENERATED:
                result = self.client.exec(f"choose_generated {int(action) - CHOOSE_GENERATED}")
            elif action >= CHOOSE_DISCARD:
                result = self.client.exec(f"choose_discard {CARD_IDS[int(action) - CHOOSE_DISCARD]}")
            elif action >= CHOOSE_HAND:
                result = self.client.exec(f"choose {int(action) - CHOOSE_HAND}")
            elif action < END_TURN:
                card, slot = divmod(int(action), MAX_ENEMIES)
                hand = (prev.get("player") or {}).get("hand") or []
                enemies = _living(prev)
                if card < len(hand) and hand[card]["targetType"] == "AnyEnemy" and slot < len(enemies):
                    result = self.client.play(card, enemies[slot]["combatId"])
                elif slot == 0:
                    result = self.client.play(card)
                else:  # slot on a non-targeted card, or no enemy in that slot
                    result = {"error": "invalid_target"}
            elif action == END_TURN:
                result = self.client.end_turn()
            else:
                result, used_potion = self._potion(prev, int(action))
            invalid = "error" in result

            # Poll until it's the player's turn to act again, or combat has
            # ended. /combat stops returning player/enemy data once inCombat
            # flips to false, so track the last full snapshot to determine
            # win vs. loss.
            last_full = prev
            combat = prev
            # Enemy turns that add status cards (Slimed) play a preview animation and
            # have been seen to take >8s with the window in the background.
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline:
                combat = self.client.combat()
                if not combat.get("inCombat"):
                    break
                last_full = combat
                if _ready(combat):
                    break
                time.sleep(0.05)
            else:
                raise TimeoutError("turn never returned to the player (game turn loop wedged?)")
        except (requests.RequestException, TimeoutError, SimLoopError) as exc:
            # Live-game connection hiccup mid-episode (see docs/modding-approach.md
            # for the animation/CPU-backlog symptom this comes from) — end this
            # episode early instead of crashing the whole training run.
            # reset() will see _needs_restart and force a full_restart() next time.
            self._needs_restart = True
            return np.zeros(OBS_DIM, dtype=np.float32), -1.0, True, False, {"aborted": True, "error": repr(exc)}

        terminated = not combat.get("inCombat", False)
        truncated = (not terminated) and self._steps >= MAX_STEPS

        if terminated:
            # last_full predates the final blow, so it can't tell a death from a win —
            # /state still carries the player after combat ends.
            try:
                player_hp = (self.client.state().get("player") or {})["hp"]
            except (requests.RequestException, KeyError):
                self._needs_restart = True
                return np.zeros(OBS_DIM, dtype=np.float32), -1.0, True, False, {"aborted": True}
            won = player_hp > 0
            enemy_hp = 0 if won else _total_enemy_hp(last_full)
        else:
            enemy_hp = _total_enemy_hp(combat)
            player_hp = _player_hp(combat)
            won = None

        reward = (prev_enemy_hp - enemy_hp) / 10.0 - self.hp_weight * (prev_player_hp - player_hp) / 10.0
        if invalid:
            reward -= 0.1
        if used_potion:
            reward -= POTION_COST_HP * self.hp_weight / 10.0
        if terminated:
            reward += 5.0 if won else -5.0
        if truncated:
            reward -= 1.0

        self._combat = combat
        obs = _encode(combat) if not terminated else np.zeros(OBS_DIM, dtype=np.float32)
        info = {"invalid_action": invalid, "won": won, "player_hp": player_hp}
        return obs, reward, terminated, truncated, info

    def _potion(self, prev: dict, action: int) -> tuple[dict, bool]:
        pslot, slot = potion_slot_target(action)
        potions = prev.get("potionSlots") or []
        pid = potions[pslot] if pslot < len(potions) else None
        enemies = _living(prev)
        if USABLE.get(pid) == "enemy" and slot < len(enemies):
            result = self.client.exec(f"potion {pslot} {enemies[slot]['combatId']}")
        elif pid in USABLE and USABLE[pid] not in ("enemy", "auto") and slot == 0:
            result = self.client.exec(f"potion {pslot}")
        else:
            result = {"error": "invalid_potion"}
        return result, "error" not in result

    def action_masks(self) -> np.ndarray:
        """For sb3-contrib MaskablePPO: playable hand cards x living enemy slots
        (slot 0 only for cards that don't pick a target) + end turn (always legal).

        Without this a deterministic policy that picks an unplayable card gets
        the same observation back and repeats it until truncation."""
        hand = (self._combat.get("player") or {}).get("hand") or []
        n_enemies = min(len(_living(self._combat)), MAX_ENEMIES)
        mask = np.zeros(N_ACTIONS, dtype=bool)
        choice = self._combat.get("choice")
        if choice:  # a card prompt is open: only its answers are legal
            if choice["kind"] in ("hand", "hand_multi"):
                for i in choice.get("slots", range(min(len(hand), MAX_HAND))):  # slots: Touch of Insanity offers only some
                    mask[CHOOSE_HAND + i] = True
                mask[CHOOSE_DONE] = choice["kind"] == "hand_multi"
            elif choice["kind"] == "generated":
                mask[CHOOSE_GENERATED:CHOOSE_GENERATED + len(choice["options"][:GENERATED_OPTIONS])] = mask[CHOOSE_SKIP] = True
            elif choice["kind"] == "draw":
                for cid in choice["options"]:
                    if base_id(cid) in CARD_IDS:  # live: an unmodeled card can be offered
                        mask[CHOOSE_DRAW + CARD_IDS.index(base_id(cid))] = True
            elif choice["kind"] == "upgrade":  # the sim's Armaments: the upgradable hand cards
                for i, c in enumerate(hand[:MAX_HAND]):
                    mask[CHOOSE_HAND + i] = base_id(c["id"]) in UPGRADABLE and not c["upgraded"]
            else:
                for c in (self._combat.get("player") or {}).get("discardPile") or []:
                    if base_id(c["id"]) in CARD_IDS:  # the live game can hold cards the sim doesn't have
                        mask[CHOOSE_DISCARD + CARD_IDS.index(base_id(c["id"]))] = True
                mask[CHOOSE_DONE] = choice["kind"] == "discard_multi"  # Neow's Fury: up to 2, 0 allowed
            return mask
        for i, c in enumerate(hand[:MAX_HAND]):
            # The prompt cards need a client that answers prompts: the sim and the mod report simRelics, older clients
            # don't.
            if c["canPlay"] and c["id"] in CARDS and (not _asks(c) or "simRelics" in self._combat):
                slots = n_enemies if c["targetType"] == "AnyEnemy" else 1
                mask[i * MAX_ENEMIES:i * MAX_ENEMIES + max(slots, 1)] = True
        for i, pid in enumerate((self._combat.get("potionSlots") or [])[:POTION_CAP]):
            if pid in USABLE and USABLE[pid] != "auto":  # unmodeled potions and Fairy in a Bottle stay masked
                slots = n_enemies if USABLE[pid] == "enemy" else 1
                mask[potion_action(i):potion_action(i) + slots] = True
        mask[END_TURN] = True
        return mask
