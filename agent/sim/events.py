"""Act 1 "?" events: the pool the game draws from and the five the sim models.

The pool is Overgrowth.AllEvents + ModelDb.AllSharedEvents, minus shared events whose IsAllowed is false
in Act 1 (they would only be skipped). Unmodeled events stay in the pool with their real IsAllowed, so
they use up a "?" room as an empty room and the odds of meeting a modeled one stay right. Effects: Run in act.py.
"""
from typing import NamedTuple

from .cards import CARDS, ETERNAL, base_id, can_enchant, keywords

# The 5 first-modeled events keep their slots; the Act 1 events plan appends the other 16. The 6 shared ones (Brain Leech
# to This or That) play in Act 2 too.
MODELED_EVENTS = ("BYRDONIS_NEST", "JUNGLE_MAZE_ADVENTURE", "SLIPPERY_BRIDGE", "SUNKEN_STATUE", "THE_LEGENDS_WERE_TRUE",
                  "AROMA_OF_CHAOS", "DENSE_VEGETATION", "LUMINOUS_CHOIR", "MORPHIC_GROVE", "SAPPHIRE_SEED", "TABLET_OF_TRUTH",
                  "UNREST_SITE", "WELLSPRING", "WHISPERING_HOLLOW", "WOOD_CARVINGS",
                  "BRAIN_LEECH", "ROOM_FULL_OF_CHEESE", "SELF_HELP_BOOK", "TEA_MASTER", "THE_FUTURE_OF_POTIONS", "THIS_OR_THAT",
                  # The Act 2 events plan: Act 2 only (HIVE_EVENT_ALLOWED)
                  "AMALGAMATOR", "INFESTED_AUTOMATON", "LOST_WISP", "RANWID_THE_ELDER", "RELIC_TRADER", "BUGSLAYER",
                  "SPIRIT_GRAFTER", "ZEN_WEAVER", "COLOSSAL_FLOWER", "FIELD_OF_MAN_SIZED_HOLES", "POTION_COURIER",
                  "STONE_OF_ALL_TIME", "SYMBIOTE", "DOLL_ROOM", "THE_LANTERN_KEY", "WELCOME_TO_WONGOS")
ACT1_EVENTS = MODELED_EVENTS[:21]
EVENT_OPTIONS = 4  # Welcome to Wongos offers four


class Option(NamedTuple):
    """What one event option does, as the run policy sees it (and Run.choose_event applies it)."""
    available: bool = True
    hp_loss: int = 0          # HP lost (unblockable)
    gold: float = 0           # gold gained (negative: paid; "lose all gold" is -run.gold); decimal where the game rolls one
    max_hp: int = 0           # max HP change (negative: lost)
    heal: int = 0
    relic: str | None = None  # a relic id, or "BAG" for RelicFactory.PullNextRelicFromFront
    card: str | None = None   # a card or curse added, or what a transform turns a card into
    prompt: str | None = None  # "upgrade" | "transform" | "remove" | "enchant" | "random_upgrade" | "upgrade_all"
    prompt_n: int = 0
    enchant: str | None = None
    enchant_amount: int = 0
    reward_cards: int = 0     # cards shown by a card reward or grid
    reward_picks: int = 0
    reward_rarity: str | None = None
    reward_type: str | None = None
    colorless: bool = False
    upgraded: bool = False
    potions: int = 0          # potion rewards gained
    trade_slot: int | None = None  # the potion slot traded away
    fight: bool = False
    kills: bool = False
    relic_lost: str | None = None  # a relic given away (Ranwid, Relic Trader)
    relic_n: int = 1               # how many of `relic` (Ranwid's Relic: 2 bag relics)
    downgrade: int = 0             # random upgraded cards downgraded (Wongos' Leave)
    potion: str | None = None      # the potion `potions` offers, when known (Foul Potion)


def movable(card: str) -> bool:
    """CardModel.IsTransformable / IsRemovable: not Eternal."""
    return base_id(card) not in ETERNAL and "Eternal" not in keywords(card)


def _always(run) -> bool:
    return True


# id -> IsAllowed, on a Run about to enter the room (row r has r rooms in the history: RunManager creates the
# room before appending it). ponytail: "has a relic left in the bag" and IsTransformable are always true in Act 1.
EVENT_ALLOWED = {
    "AROMA_OF_CHAOS": _always,
    "BYRDONIS_NEST": _always,  # HasEventPet needs its own egg or an Ancient's relic; visited events don't repeat
    "DENSE_VEGETATION": _always,
    "JUNGLE_MAZE_ADVENTURE": _always,
    "LUMINOUS_CHOIR": lambda run: run.gold >= 149,
    "MORPHIC_GROVE": lambda run: run.gold >= 100 and sum(map(movable, run.deck)) >= 2,
    "SAPPHIRE_SEED": _always,
    "SUNKEN_STATUE": _always,
    "TABLET_OF_TRUTH": _always,
    "UNREST_SITE": lambda run: run.hp * 10 <= run.max_hp * 7,
    "WELLSPRING": _always,
    "WHISPERING_HOLLOW": lambda run: run.gold >= 44,
    "WOOD_CARVINGS": lambda run: any(CARDS[base_id(c)].rarity == "Basic" and movable(c) for c in run.deck),
    "BRAIN_LEECH": _always,
    "ROOM_FULL_OF_CHEESE": _always,
    "SELF_HELP_BOOK": _always,
    "SLIPPERY_BRIDGE": lambda run: run.node.row > 6 and bool(run.deck),
    "TEA_MASTER": lambda run: run.gold >= 150,
    "THE_FUTURE_OF_POTIONS": lambda run: sum(p is not None for p in run.potions) >= 2,
    "THE_LEGENDS_WERE_TRUE": lambda run: bool(run.deck) and run.hp >= 10,
    "THIS_OR_THAT": _always,
}

def _amalgam(card) -> bool:
    """Amalgamator.IsValid: a removable Basic card."""
    return CARDS[base_id(card)].rarity == "Basic" and movable(card)


# Act 2's pool: Hive.AllEvents + the shared events allowed there. Unmodeled ones (Colorful Philosophers, Crystal Sphere, Fake
# Merchant) are empty rooms, as in Act 1. ponytail: Fake Merchant's IsAllowed needs unmodeled state, so it counts as true.
HIVE_EVENT_ALLOWED = {
    "AMALGAMATOR": lambda run: all(sum(getattr(CARDS[base_id(c)], tag) and _amalgam(c) for c in run.deck) >= 2
                                   for tag in ("strike", "defend")),
    "BUGSLAYER": _always, "COLORFUL_PHILOSOPHERS": _always,
    "COLOSSAL_FLOWER": lambda run: run.hp >= 19,
    "FIELD_OF_MAN_SIZED_HOLES": lambda run: any(can_enchant(c, "PERFECT_FIT") for c in run.deck),
    "INFESTED_AUTOMATON": _always, "LOST_WISP": _always, "SPIRIT_GRAFTER": _always,
    "THE_LANTERN_KEY": _always, "ZEN_WEAVER": lambda run: run.gold >= 125,
    "BRAIN_LEECH": _always,
    "CRYSTAL_SPHERE": lambda run: run.gold >= 100,
    "DOLL_ROOM": _always, "FAKE_MERCHANT": _always, "POTION_COURIER": _always,
    "RANWID_THE_ELDER": lambda run: run.gold >= 100 and any(run.potions) and any(map(run.tradable, run.relics)),
    "RELIC_TRADER": lambda run: sum(map(run.tradable, run.relics)) >= 5,
    "ROOM_FULL_OF_CHEESE": _always, "SELF_HELP_BOOK": _always,
    "SLIPPERY_BRIDGE": lambda run: bool(run.deck),
    "STONE_OF_ALL_TIME": lambda run: any(run.potions),
    "SYMBIOTE": _always,
    "TEA_MASTER": lambda run: run.gold >= 150,
    "THE_FUTURE_OF_POTIONS": lambda run: sum(p is not None for p in run.potions) >= 2,
    "THIS_OR_THAT": _always,
    "WELCOME_TO_WONGOS": lambda run: run.gold >= 100,
}
