"""Relics: every id the sim knows (RelicPools by rarity) and the ones it models.

Ids are the game's ModelId entries (UPPER_SNAKE of the class name). Effects live in SimCombat
(hook points in fight / _start_player_turn / end_turn ...). Unmodeled relics stay in the pool,
use up their reward and stock shops, but do nothing and can't be bought.
"""
from __future__ import annotations

import random

from .cards import CARDS, ETERNAL, base_id

RELIC_POOL = {
    "COMMON": ("AMETHYST_AUBERGINE", "ANCHOR", "BAG_OF_MARBLES", "BAG_OF_PREPARATION", "BLOOD_VIAL", "BOOK_OF_FIVE_RINGS",
               "BRONZE_SCALES", "CENTENNIAL_PUZZLE", "FESTIVE_POPPER", "GORGET", "HAPPY_FLOWER", "JUZU_BRACELET", "LANTERN",
               "MEAL_TICKET", "ODDLY_SMOOTH_STONE", "PENDULUM", "POTION_BELT", "RED_MASK", "RED_SKULL", "REGAL_PILLOW",
               "STRAWBERRY", "STRIKE_DUMMY", "VAJRA", "VENERABLE_TEA_SET", "WAR_PAINT", "WHETSTONE"),
    "UNCOMMON": ("AKABEKO", "BOWLER_HAT", "CANDELABRA", "ETERNAL_FEATHER", "GREMLIN_HORN", "HORN_CLEAT", "JOSS_PAPER",
                 "KUSARIGAMA", "LASTING_CANDY", "LETTER_OPENER", "LUCKY_FYSH", "MERCURY_HOURGLASS", "MINIATURE_CANNON",
                 "NUNCHAKU", "ORICHALCUM", "ORNAMENTAL_FAN", "PANTOGRAPH", "PAPER_PHROG", "PARRYING_SHIELD", "PEAR", "PEN_NIB",
                 "PERMAFROST", "PETRIFIED_TOAD", "PLANISPHERE", "REPTILE_TRINKET", "RIPPLE_BASIN", "SELF_FORMING_CLAY",
                 "SPARKLING_ROUGE", "STONE_CRACKER", "TINY_MAILBOX", "TUNING_FORK", "VAMBRACE"),
    "RARE": ("ART_OF_WAR", "BEATING_REMNANT", "BELLOWS", "CAPTAINS_WHEEL", "CHANDELIER", "CHARONS_ASHES", "CLOAK_CLASP",
             "DEMON_TONGUE", "FROZEN_EGG", "GAMBLING_CHIP", "GAME_PIECE", "GIRYA", "ICE_CREAM", "INTIMIDATING_HELMET", "KUNAI",
             "LIZARD_TAIL", "MANGO", "MEAT_ON_THE_BONE", "MOLTEN_EGG", "MUMMIFIED_HAND", "OLD_COIN", "POCKETWATCH",
             "PRAYER_WHEEL", "RAINBOW_RING", "RAZOR_TOOTH", "RUINED_HELMET", "SHOVEL", "SHURIKEN", "STONE_CALENDAR",
             "STURDY_CLAMP", "THE_COURIER", "TOXIC_EGG", "TUNGSTEN_ROD", "UNCEASING_TOP", "UNSETTLING_LAMP", "VEXING_PUZZLEBOX",
             "WHITE_BEAST_STATUE", "WHITE_STAR"),
    "SHOP": ("BELT_BUCKLE", "BREAD", "BRIMSTONE", "BURNING_STICKS", "CAULDRON", "CHEMICAL_X", "DINGY_RUG", "DOLLYS_MIRROR",
             "DRAGON_FRUIT", "GHOST_SEED", "GNARLED_HAMMER", "KIFUDA", "LAVA_LAMP", "LEES_WAFFLE", "MEMBERSHIP_CARD",
             "MINIATURE_TENT", "MYSTIC_LIGHTER", "ORRERY", "PUNCH_DAGGER", "RINGING_TRIANGLE", "ROYAL_STAMP", "SCREAMING_FLAGON",
             "SLING_OF_COURAGE", "THE_ABACUS", "TOOLBOX", "WING_CHARM"),
}
# Neow (Neow.cs): GenerateInitialOptions' lists. NEOW_PAIRS are the three NextBool pairs in rng order (the first is skipped when
# the curse is Large Capsule); NEOW_PARTNER maps a curse to the positive that leaves the list with it. Massive Scroll is never
# offered in single player (IsAllowed: more than 1 player), so it is left out everywhere.
# The 2026-11-20 patch added Dowsing Rod and Neow's Sacrifice (found live: the shipped game, not decompiled/, was newer).
NEOW_CURSE = ("CURSED_PEARL", "DOWSING_ROD", "HEFTY_TABLET", "LARGE_CAPSULE", "LEAFY_POULTICE", "NEOWS_BONES", "NEOWS_SACRIFICE",
              "PRECARIOUS_SHEARS", "SILKEN_TRESS", "SILVER_CRUCIBLE")
NEOW_POSITIVE = ("ARCANE_SCROLL", "BOOMING_CONCH", "FISHING_ROD", "GOLDEN_PEARL", "KALEIDOSCOPE", "LEAD_PAPERWEIGHT", "LOST_COFFER",
                 "NEOWS_TORMENT", "NEW_LEAF", "PHIAL_HOLSTER", "PRECISE_SCISSORS", "SCROLL_BOXES", "WINGED_BOOTS")
NEOW_PAIRS = (("LAVA_ROCK", "SMALL_CAPSULE"), ("NUTRITIOUS_OYSTER", "STONE_HUMIDIFIER"), ("NEOWS_TALISMAN", "POMANDER"))
NEOW_PARTNER = {"CURSED_PEARL": ("GOLDEN_PEARL",), "HEFTY_TABLET": ("ARCANE_SCROLL",), "LEAFY_POULTICE": ("NEW_LEAF",),
                "PRECARIOUS_SHEARS": ("PRECISE_SCISSORS",), "NEOWS_SACRIFICE": ("PHIAL_HOLSTER", "LOST_COFFER")}
# Act 2's Ancients: (pool 1, pool 2, pool 3) as the source lists them before the conditional entries (Task 4 adds Orobas's
# Prismatic Gem / Sea Glass and Touch of Orobas / Archaic Tooth, Pael's Claw / Tooth / Growth / Legion, Tezcatara's Nutritious Soup).
ANCIENTS = {
    "OROBAS": (("ELECTRIC_SHRYMP", "GLASS_EYE"), ("ALCHEMICAL_COFFER", "DRIFTWOOD", "RADIANT_PEARL", "SAND_CASTLE"), ()),
    "PAEL": (("PAELS_FLESH", "PAELS_HORN", "PAELS_TEARS"), ("PAELS_WING",), ("PAELS_EYE", "PAELS_BLOOD")),
    "TEZCATARA": (("VERY_HOT_COCOA", "YUMMY_COOKIE"), ("BIIIG_HUG", "STORYBOOK", "TOASTY_MITTENS"),
                  ("GOLDEN_COMPASS", "PUMPKIN_CANDLE", "TOY_BOX", "SEAL_OF_GOLD")),
}
# Darv's 11 sets in source order: (relics, the acts that allow it). One relic is drawn per set that passes. Since the 2026-11-20 patch
# Ectoplasm and Sozu are separate sets (Act 2 only) and Philosopher's Stone and Velvet Choker are too (Act 2 or later).
DARV_SETS = (
    (("ASTROLABE",), None), (("BLACK_STAR",), None), (("CALLING_BELL",), None), (("EMPTY_CAGE",), None), (("PANDORAS_BOX",), None),
    (("RUNIC_PYRAMID",), None), (("SNECKO_EYE",), None), (("ECTOPLASM",), 1), (("SOZU",), 1), (("PHILOSOPHERS_STONE",), 1, True),
    (("VELVET_CHOKER",), 1, True),
)
ANCIENT_RELICS = frozenset(NEOW_CURSE + NEOW_POSITIVE + tuple(r for pair in NEOW_PAIRS for r in pair)
                           + tuple(r for pools in ANCIENTS.values() for pool in pools for r in pool)
                           + ("PRISMATIC_GEM", "SEA_GLASS", "TOUCH_OF_OROBAS", "ARCHAIC_TOOTH", "PAELS_CLAW", "PAELS_TOOTH",
                              "PAELS_GROWTH", "PAELS_LEGION", "NUTRITIOUS_SOUP", "DUSTY_TOME")
                           + tuple(r for relics, *_ in DARV_SETS for r in relics))
# ponytail: relics that need a system the sim lacks. They are left out of RELICS (so never bought or modeled) but the game's
# offers (Neow, Ancients, shops, rewards) still list them, so picking one is never better than in the game.
# Missing: multi-option rests (Miniature Tent), other characters' card pools (Kaleidoscope, Sea Glass), free
# travel (Winged Boots), extra turns (Pael's Eye), pets (Pael's Legion), map changes (Golden Compass), wax relics (Toy Box), quest and
# the Dowsing quest card and the Ambergris potion. Dowsing Rod (DowsingRod.cs:21) adds an unplayable quest card
# that Dowsing.cs transforms into Abundance after 5 Unknown rooms: a dead card for a while, then a card; inert gives neither, and the
# game's net is a gain, so inert is no easier. Neow's Sacrifice (NeowsSacrifice.cs:27-30) gives Ambergris (heal 50%) and the Guilty
# curse; the sim adds the Guilty curse (OBTAIN_CARDS) and leaves the heal out, so it is harder.
INERT_RELICS = frozenset({
    "MINIATURE_TENT", "KALEIDOSCOPE", "WINGED_BOOTS", "SEA_GLASS", "PAELS_EYE", "PAELS_LEGION", "GOLDEN_COMPASS", "TOY_BOX",
    "DOWSING_ROD", "NEOWS_SACRIFICE",
})
# The relics whose effect is in sim/act.py (on obtain, rewards, rest sites, gold, potions), not in a fight. The rest of RELICS
# are mostly combat ones; the pre-2c run relics (shop, rest, gold) are in neither set.
RUN_RELICS = frozenset({
    "GOLDEN_PEARL", "CURSED_PEARL", "NUTRITIOUS_OYSTER", "STONE_HUMIDIFIER", "LEAFY_POULTICE", "NEOWS_TALISMAN", "NEOWS_TORMENT",
    "ARCANE_SCROLL", "LARGE_CAPSULE", "SMALL_CAPSULE", "LAVA_ROCK", "PHIAL_HOLSTER", "LOST_COFFER", "HEFTY_TABLET",
    "LEAD_PAPERWEIGHT", "SILVER_CRUCIBLE", "SILKEN_TRESS", "FISHING_ROD", "SAND_CASTLE", "GLASS_EYE", "ALCHEMICAL_COFFER",
    "DRIFTWOOD", "TOUCH_OF_OROBAS", "ARCHAIC_TOOTH", "PAELS_HORN", "PAELS_WING", "PAELS_TOOTH", "STORYBOOK", "PUMPKIN_CANDLE",
    "CALLING_BELL", "DUSTY_TOME", "ECTOPLASM", "SOZU", "BLACK_STAR", "PANDORAS_BOX", "DINGY_RUG", "LASTING_CANDY",
    "DOLLYS_MIRROR", "NEW_LEAF", "POMANDER", "PRECISE_SCISSORS", "PRECARIOUS_SHEARS", "EMPTY_CAGE", "BIIIG_HUG", "YUMMY_COOKIE",
    "ASTROLABE", "SCROLL_BOXES", "NEOWS_BONES",
    "GNARLED_HAMMER", "KIFUDA", "PUNCH_DAGGER", "ROYAL_STAMP", "WING_CHARM", "PAELS_CLAW", "PAELS_GROWTH", "ELECTRIC_SHRYMP",
    "NUTRITIOUS_SOUP",  # enchantments (plan 2026-11-28-enchantments); Mystic Lighter's effect is in combat
    # Act 1 events' relics (RelicRarity.Event, never in a bag). The teas' counters are set on obtain (act.py) and spent in
    # fights (engine.py); like Mystic Lighter they stay out of COMBAT_RELICS (a random combat relic would have no counter).
    "BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY", "CHOSEN_CHEESE",
    "BING_BONG", "WONGOS_MYSTERY_TICKET",  # Act 2 events: deck adds (act.py add_card), combat rewards (act.py _win)
})
EVENT_RELICS = frozenset({"BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY", "CHOSEN_CHEESE",
                          # Act 2 events: Colossal Flower, Lost Wisp, Doll Room's dolls
                          "POLLINOUS_CORE", "LOST_WISP", "DAUGHTER_OF_THE_WIND", "MR_STRUGGLES", "BING_BONG",
                          "WONGOS_MYSTERY_TICKET"})
# The relics with an effect inside a fight (the combat env's random relics draw only from these).
COMBAT_RELICS = frozenset({
    "AKABEKO", "ANCHOR", "ART_OF_WAR", "BAG_OF_MARBLES", "BAG_OF_PREPARATION", "BEATING_REMNANT", "BELLOWS", "BELT_BUCKLE",
    "BLOOD_VIAL", "BREAD", "BRIMSTONE", "BRONZE_SCALES", "BURNING_STICKS", "CANDELABRA", "CAPTAINS_WHEEL", "CENTENNIAL_PUZZLE",
    "CHANDELIER", "CHARONS_ASHES", "CHEMICAL_X", "CLOAK_CLASP", "DEMON_TONGUE", "FESTIVE_POPPER", "GAME_PIECE", "GHOST_SEED",
    "GORGET", "GREMLIN_HORN", "HAPPY_FLOWER", "HORN_CLEAT", "ICE_CREAM", "INTIMIDATING_HELMET", "JOSS_PAPER", "KUNAI",
    "KUSARIGAMA", "LANTERN", "LETTER_OPENER", "LIZARD_TAIL", "MEAT_ON_THE_BONE", "MERCURY_HOURGLASS", "MINIATURE_CANNON",
    "MUMMIFIED_HAND", "NUNCHAKU", "ODDLY_SMOOTH_STONE", "ORICHALCUM", "ORNAMENTAL_FAN", "PANTOGRAPH", "PAPER_PHROG",
    "PARRYING_SHIELD", "PENDULUM", "PEN_NIB", "PERMAFROST", "POCKETWATCH", "POTION_BELT", "RAINBOW_RING", "RED_MASK",
    "RED_SKULL", "REPTILE_TRINKET", "RINGING_TRIANGLE", "RIPPLE_BASIN", "RUINED_HELMET", "SCREAMING_FLAGON",
    "SELF_FORMING_CLAY", "SHURIKEN", "SLING_OF_COURAGE", "SPARKLING_ROUGE", "STONE_CALENDAR", "STONE_CRACKER", "STRIKE_DUMMY",
    "STURDY_CLAMP", "THE_ABACUS", "TUNGSTEN_ROD", "TUNING_FORK", "UNCEASING_TOP", "UNSETTLING_LAMP", "VAJRA", "VAMBRACE",
    "VENERABLE_TEA_SET", "VEXING_PUZZLEBOX", "BOOMING_CONCH", "PAELS_FLESH", "PAELS_TEARS", "PAELS_BLOOD", "VERY_HOT_COCOA",
    "TOASTY_MITTENS", "SEAL_OF_GOLD", "RADIANT_PEARL", "RUNIC_PYRAMID", "SNECKO_EYE", "ECTOPLASM", "SOZU", "PRISMATIC_GEM",
    "BIIIG_HUG", "PETRIFIED_TOAD", "GAMBLING_CHIP", "TOOLBOX", "RAZOR_TOOTH", "PHILOSOPHERS_STONE", "VELVET_CHOKER",
    "POLLINOUS_CORE", "LOST_WISP", "DAUGHTER_OF_THE_WIND", "MR_STRUGGLES",  # Act 2 events
})
# RelicModel.IsTradable is false for these (HasUponPickupEffect), besides Starter / Event / Ancient ones and used-up ones.
UPON_PICKUP = frozenset({"CAULDRON", "DOLLYS_MIRROR", "GNARLED_HAMMER", "KIFUDA", "LEES_WAFFLE", "MANGO", "OLD_COIN", "ORRERY",
                         "PEAR", "POTION_BELT", "PUNCH_DAGGER", "ROYAL_STAMP", "STRAWBERRY", "WAR_PAINT", "WHETSTONE"})
UPGRADE_RELICS = frozenset({"WAR_PAINT", "WHETSTONE", "MINIATURE_CANNON", "STONE_CRACKER", "BELLOWS", "FROZEN_EGG", "MOLTEN_EGG", "TOXIC_EGG", "GIRYA", "SHOVEL", "LAVA_LAMP"})
# ^ the relics the card-upgrades plan modeled (upgrades, Lift, Dig)
RELICS = (frozenset(r for ids in RELIC_POOL.values() for r in ids) | ANCIENT_RELICS | EVENT_RELICS) - INERT_RELICS
RELIC_IDS = sorted(RELICS)
NOT_IN_SHOPS = frozenset({"AMETHYST_AUBERGINE", "BOWLER_HAT", "LUCKY_FYSH", "OLD_COIN", "THE_COURIER"})  # IsAllowedInShops => false


IRONCLAD_RELICS = frozenset({"BRIMSTONE", "CHARONS_ASHES", "DEMON_TONGUE", "PAPER_PHROG", "RED_SKULL", "RUINED_HELMET",
                             "SELF_FORMING_CLAY"})  # IroncladRelicPool minus Burning Blood; the shared bag (treasure) lacks them


def relic_rarity(relic: str) -> str:
    return "EVENT" if relic in EVENT_RELICS else next(r for r, ids in RELIC_POOL.items() if relic in ids)


def neow_options(rng: random.Random, run) -> list[str]:
    """Neow.GenerateInitialOptions: the curse (NextItem), then the positives minus its partner plus one of each NextBool pair
    (the first pair skipped under Large Capsule), UnstableShuffle, take 2, the curse last. All of these are allowed in single player."""
    curse = rng.choice(NEOW_CURSE)
    positives = [r for r in NEOW_POSITIVE if r not in NEOW_PARTNER.get(curse, ())]
    for k, pair in enumerate(NEOW_PAIRS):
        if k or curse != "LARGE_CAPSULE":
            positives.append(pair[rng.random() >= 0.5])
    rng.shuffle(positives)
    return positives[:2] + [curse]


def ancient_options(ancient: str, rng: random.Random, run) -> list[str]:
    """The 3 relics an Ancient offers, in the source's rng order (GenerateInitialOptions). run supplies the deck, relics and act."""
    deck = [base_id(c) for c in run.deck]
    if ancient == "NEOW":
        return neow_options(rng, run)
    if ancient == "OROBAS":
        rng.choice(range(4))  # the other character Sea Glass takes its cards from (not modeled)
        pool1 = ANCIENTS[ancient][0] + (("PRISMATIC_GEM",) if rng.random() < 1 / 3 else ("SEA_GLASS",))
        pool3 = ("TOUCH_OF_OROBAS",) + ("ARCHAIC_TOOTH",) * ("BASH" in deck)  # Burning Blood is a Starter relic
        return [rng.choice(pool1), rng.choice(ANCIENTS[ancient][1]), rng.choice(pool3)]
    if ancient == "PAEL":
        pool2 = ["PAELS_WING"] + ["PAELS_CLAW"] * (sum(CARDS[c].defend for c in deck) >= 3) + ["PAELS_TOOTH"] * (
            sum(c not in ETERNAL for c in deck) >= 5)
        pet = "PAELS_LEGION" in run.relics  # the only event pet
        return [rng.choice(ANCIENTS[ancient][0]), rng.choice(pool2 + pool2 + ["PAELS_GROWTH"]),
                rng.choice(ANCIENTS[ancient][2] + ("PAELS_LEGION",) * (not pet))]
    if ancient == "TEZCATARA":
        pool1 = ANCIENTS[ancient][0] + ("NUTRITIOUS_SOUP",) * ("STRIKE_IRONCLAD" in deck)
        return [rng.choice(pool1), rng.choice(ANCIENTS[ancient][1]), rng.choice(ANCIENTS[ancient][2])]
    assert ancient == "DARV", ancient
    relics = [rng.choice(s[0]) for s in DARV_SETS if s[1] is None or (run.act >= s[1] if len(s) > 2 else run.act == s[1])]
    rng.shuffle(relics)
    return relics[:2] + ["DUSTY_TOME"] if rng.random() < 0.5 else relics[:3]
