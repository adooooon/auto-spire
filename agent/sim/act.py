"""One Act 1 run between fights: map position, HP, gold, deck, encounters, "?" rooms, shops,
rewards. Fights aren't here; run_env.py plays them with the combat policy and copies HP in and
out. Numbers are from the decompiled source; see docs/game-architecture.md, "Act 1 runs".
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field

from .cards import (CARDS, COLORLESS, COMMONS, CURSE_POOL, ETERNAL, NOT_BUYABLE, RARES, UNCOMMONS, UPGRADABLE, DeckCard, base_id,
                    can_enchant, carry_enchantment, enchanted, enchantment, is_upgraded, keywords, starter_deck, upgrade)
from .engine import ENCOUNTERS, HIVE_BOSSES, HIVE_ELITES, HIVE_NORMALS, HIVE_WEAK, PLAYER_MAX_HP
from .events import EVENT_ALLOWED, HIVE_EVENT_ALLOWED, MODELED_EVENTS, Option, movable
from .map import ActMap, Node, generate_map
from .potions import ANY_TIME, POTION_CAP, POTION_POOL, POTION_SLOTS, USABLE, random_potion
from .relics import ANCIENT_RELICS, EVENT_RELICS, IRONCLAD_RELICS, UPON_PICKUP, ancient_options, NEOW_CURSE, NEOW_PAIRS, NEOW_POSITIVE, NOT_IN_SHOPS, RELIC_POOL, RELICS, relic_rarity

STARTING_GOLD = 99  # Ironclad.StartingGold
GOLD = {"Monster": (10, 20), "Elite": (35, 45), "Boss": (100, 100)}  # EncounterModel.Min/MaxGoldReward
BURNING_BLOOD_HEAL = 6
BLACK_BLOOD_HEAL = 12  # Touch of Orobas swaps Burning Blood for Black Blood
REST_HEAL = 0.3  # HealRestSiteOption: 30% of max HP
UPGRADE_ODDS_PER_ACT = 0.25  # CardFactory.UpgradedCardOddScaling at A0: act index x this, non-Rares only
MAX_LIFTS = 3  # Girya.maxLifts
EGGS = {"MOLTEN_EGG": "Attack", "TOXIC_EGG": "Skill", "FROZEN_EGG": "Power"}  # TryModifyCardBeingAddedToDeck
CARD_PRICE = {"COMMON": 50, "UNCOMMON": 75, "RARE": 150}  # MerchantCardEntry.GetCost
SHOP_SLOTS = ("Attack", "Attack", "Skill", "Skill", "Power")  # MerchantInventory._coloredCardTypes
SHOP_COLORLESS = ("Uncommon", "Rare")  # MerchantInventory._colorlessCardRarities: two more card slots, after the typed ones
COLORLESS_PRICE = {"Uncommon": round(75 * 1.15), "Rare": round(150 * 1.15)}  # MerchantCardEntry.GetCost: x1.15 for ColorlessCardPool (86, 172)
REMOVAL_PRICE, REMOVAL_STEP = 75, 25  # MerchantCardRemovalEntry: +25 per removal used
NEXT_RARITY = {"COMMON": "UNCOMMON", "UNCOMMON": "RARE", "RARE": "COMMON"}  # GetNextHighestRarityWithWrapping
POTION_PRICE = {"COMMON": 50, "UNCOMMON": 75, "RARE": 100}  # MerchantPotionEntry.GetCost
SHOP_POTIONS = 3  # MerchantInventory.PopulatePotionEntries
BLOOD_POTION_HEAL = 0.2
RELIC_PRICE = {"COMMON": 175, "UNCOMMON": 225, "RARE": 275, "SHOP": 200}  # RelicModel.MerchantCost
SHOP_RELICS = 3  # MerchantInventory.PopulateRelicEntries: two rolled, then one SHOP
FALL_THROUGH = ("SHOP", "COMMON", "UNCOMMON", "RARE")  # RelicGrabBag.GetAvailableDeque
BASIC_STRIKE_DEFEND = ("STRIKE_IRONCLAD", "DEFEND_IRONCLAD")  # IsBasicStrikeOrDefend
# Relic on-obtain tables (AfterObtained): cards added, gold gained, and the deck prompts it opens, each ("deck", (kind, n)) for
# Task 4 to answer. "transform+" is Astrolabe's: its results are upgraded (CardCmd.Upgrade after CreateRandomCardForTransform).
OBTAIN_CARDS = {"NEOWS_TORMENT": ("NEOWS_FURY",), "STORYBOOK": ("BRIGHTEST_FLAME",), "PAELS_HORN": ("RELAX", "RELAX"),
                "DUSTY_TOME": ("CORRUPTION+",), "CURSED_PEARL": ("GREED",), "CALLING_BELL": ("CURSE_OF_THE_BELL",),
                "HEFTY_TABLET": ("INJURY",), "NEOWS_SACRIFICE": ("GUILTY",)}  # Neow's Sacrifice: its Ambergris is left out (inert)
OBTAIN_GOLD = {"GOLDEN_PEARL": 150, "CURSED_PEARL": 333}
OBTAIN_DECK = {"PRECISE_SCISSORS": ("remove", 1), "EMPTY_CAGE": ("remove", 2), "PRECARIOUS_SHEARS": ("remove", 2),
               "BIIIG_HUG": ("remove", 4), "POMANDER": ("upgrade", 1), "YUMMY_COOKIE": ("upgrade", 4), "NEW_LEAF": ("transform", 1),
               "ASTROLABE": ("transform+", 3), "DOLLYS_MIRROR": ("clone", 1), "PAELS_TOOTH": ("store", 5)}
# Enchanting deck prompts (Models.Relics/<Name>.cs AfterObtained: FromDeckForEnchantment): (enchantment, amount, picks, min picks).
OBTAIN_ENCHANT = {"GNARLED_HAMMER": ("SHARP", 3, 3, 0), "KIFUDA": ("ADROIT", 3, 3, 0), "PUNCH_DAGGER": ("MOMENTUM", 5, 1, 1),
                  "ROYAL_STAMP": ("ROYALLY_APPROVED", 1, 1, 1), "PAELS_GROWTH": ("CLONE", 4, 1, 1),
                  "ELECTRIC_SHRYMP": ("IMBUED", 1, 1, 1)}
FUTURE_RARITY = {"COMMON": "COMMON", "TOKEN": "COMMON", "UNCOMMON": "UNCOMMON", "RARE": "RARE", "EVENT": "RARE"}  # GetCardRarity
SELF_HELP = (("SHARP", "Attack"), ("NIMBLE", "Skill"), ("SWIFT", "Power"))  # SelfHelpBook: each enchantment and its card type
TEA_COMBATS = {"BONE_TEA": 1, "EMBER_TEA": 5, "TEA_OF_DISCOURTESY": 1}  # Models.Relics/<Name>.cs _combatsLeft
SHEARS_DAMAGE = 16  # PrecariousShears: Unpowered, after its 2 removals
KINDLE = 5  # PumpkinCandle.kindleAmount
GLASS_EYE = ("COMMON", "COMMON", "UNCOMMON", "UNCOMMON", "RARE")

# The Ironclad pool by rarity. Armaments goes last in COMMON (it isn't in COMMONS) so seeded offers keep their order.
REWARD_POOLS = {"COMMON": COMMONS + ("ARMAMENTS",), "UNCOMMON": UNCOMMONS, "RARE": RARES}

WEAK = tuple(e for e in ENCOUNTERS if e.endswith("_WEAK"))
ELITES = tuple(e for e in ENCOUNTERS if e.endswith("_ELITE"))
BOSSES = tuple(e for e in ENCOUNTERS if e.endswith("_BOSS"))
ALL_BOSSES = BOSSES + HIVE_BOSSES
NORMALS = tuple(e for e in ENCOUNTERS if e not in WEAK + ELITES + BOSSES)
TAGS = {"NIBBITS_WEAK": {"Nibbit"}, "SLIMES_WEAK": {"Slimes"}, "SHRINKER_BEETLE_WEAK": {"Shrinker"},  # EncounterModel.Tags
        "FUZZY_WURM_CRAWLER_WEAK": {"Crawler"}, "SLIMES_NORMAL": {"Slimes"}, "OVERGROWTH_CRAWLERS": {"Crawler", "Shrinker"},
        "FLYCONID_NORMAL": {"Mushroom", "Slimes"}, "SNAPPING_JAXFRUIT_NORMAL": {"Mushroom", "Jaxfruit"},
        "SLITHERING_STRANGLER_NORMAL": {"Jaxfruit", "Slimes"},  # 2026-11-20 tags
        "BOWLBUGS_WEAK": {"Workers"}, "BOWLBUGS_NORMAL": {"Workers"}, "SLUMBERING_BEETLE_NORMAL": {"Workers"},
        "CHOMPERS_NORMAL": {"Chomper"}, "EXOSKELETONS_WEAK": {"Exoskeletons"}, "EXOSKELETONS_NORMAL": {"Exoskeletons"}}


# Byrdonis Egg and Spoils Map are Unplayable cards that pay off outside what Act 1 models. A Wound does the same
# in a fight. ponytail: shares Wound's observation slot; The Lantern Key reuses it
# too; nothing in the sim keys on the Status type in a way that makes own ids easier, so they wait until a quest
# card's payoff is modeled.
QUEST_CARD = "WOUND"


def card_type(card_id: str) -> str:
    return CARDS[card_id].type


class RarityOdds:
    """CardRarityOdds.cs at ascension 0. Regular fights: Rare 3% + an offset that starts at -5%,
    grows 1% per non-Rare roll (cap 40%) and resets on a Rare; Uncommon 37%. Elites: Rare 10%
    + offset, Uncommon 40%. One instance per run (the offset carries)."""

    def __init__(self):
        self.offset = -0.05

    def roll(self, rng: random.Random, elite: bool = False, boss: bool = False) -> str:
        """boss: CardRarityOddsType.BossEncounter, always Rare (r < 1), so the offset resets."""
        r, rare = rng.random(), 1.0 if boss else (0.10 if elite else 0.03) + self.offset
        if r < rare:
            self.offset = -0.05
            return "RARE"
        self.offset = min(self.offset + 0.01, 0.4)
        return "UNCOMMON" if r < rare + (0.40 if elite else 0.37) else "COMMON"

    def roll_base(self, rng: random.Random) -> str:
        """RollWithBaseOdds(RegularEncounter), used for CardCreationSource.Other (Orrery): no offset, none changed."""
        r = rng.random()
        return "RARE" if r < 0.03 else "UNCOMMON" if r < 0.37 else "COMMON"

    def roll_shop(self, rng: random.Random) -> str:
        """CardRarityOddsType.Shop, RollWithoutChangingFutureOdds: Rare 9% + offset, Uncommon 37%."""
        r, rare = rng.random(), 0.09 + self.offset
        return "RARE" if r < rare else "UNCOMMON" if r < rare + 0.37 else "COMMON"


def card_pool(rarity: str, colorless: str | None = None) -> list[str]:
    """What a reward draws from at one rarity: the Ironclad pool, plus the colorless cards of that rarity with Dingy Rug
    ("add") or alone ("only", Lead Paperweight). Splash is never created (it needs other characters' Attacks)."""
    extra = [c for c in COLORLESS if CARDS[c].rarity.upper() == rarity and c not in NOT_BUYABLE] if colorless else []
    return extra if colorless == "only" else list(REWARD_POOLS[rarity]) + extra


def roll_upgrade(rng: random.Random, card: str, rarity: str, act: int) -> str:
    """RollForUpgrade: act x 0.25 for non-Rares; no roll is drawn at act 0, so Act 1 seeds are unchanged."""
    if rarity != "RARE" and act and card in UPGRADABLE and rng.random() <= act * UPGRADE_ODDS_PER_ACT:
        return upgrade(card)
    return card


def offer(rng: random.Random, odds: RarityOdds, elite: bool = False, boss: bool = False,
          base: bool = False, act: int = 0, n: int = 3, rarity: str | None = None, colorless: str | None = None,
          roll_up: bool = True, ctype: str | None = None, keep=None) -> list[str]:
    """CardFactory.CreateForReward: n cards, no repeats, each upgraded with RollForUpgrade's chance. base: not an encounter
    reward, offset untouched. rarity: Uniform odds, every card of that rarity (Glass Eye, Hefty Tablet); roll_up False is
    NoUpgradeRoll. A rolled rarity with no card left moves up (GetNextAllowedRarity), as colorless has no Commons.
    ctype: only cards of that type (The Future of Potions). keep: only cards it accepts (Infested Automaton)."""
    out: list[str] = []
    for _ in range(n):
        r = rarity or (odds.roll_base(rng) if base else odds.roll(rng, elite, boss))
        seen = {base_id(c) for c in out}  # the game blacklists by base card
        ok = lambda c: c not in seen and ctype in (None, CARDS[c].type) and (keep is None or keep(c))  # noqa: E731
        pool = [c for c in card_pool(r, colorless) if ok(c)]
        while not pool:
            r = NEXT_RARITY[r]
            pool = [c for c in card_pool(r, colorless) if ok(c)]
        card = rng.choice(pool)
        out.append(roll_upgrade(rng, card, r, act) if roll_up else card)
    return out



def potion_rarity(pid: str) -> str:
    return next((r for r, ids in POTION_POOL.items() if pid in ids), "TOKEN")  # Shaped Rock


def roll_potions(rng: random.Random, n: int = 1) -> list[str]:
    """PotionFactory.CreateRandomPotion: per potion Rare <= 0.10, Uncommon <= 0.35, else Common,
    uniform within the rarity; no repeats within one call."""
    left = {r: list(ids) for r, ids in POTION_POOL.items()}
    out: list[str] = []
    for _ in range(n):
        x = rng.random()
        pool = left["RARE" if x <= 0.10 else "UNCOMMON" if x <= 0.35 else "COMMON"]
        out.append(pool.pop(rng.randrange(len(pool))))
    return out


class PotionOdds:
    """PotionRewardOdds: a drop when random < chance (+0.25 x 0.5 in elite rooms); the chance starts at
    0.4 and falls 0.1 after a drop, rises 0.1 after none, so drops converge on half of fights."""

    def __init__(self):
        self.value = 0.4

    def roll(self, rng, elite: bool = False, force: bool = False) -> bool:
        """force: White Beast Statue (ShouldForcePotionReward); the random is still drawn."""
        if rng.random() < self.value + (0.125 if elite else 0.0) or force:
            self.value -= 0.1
            return True
        self.value += 0.1
        return False

def _grab(rng: random.Random, bag: list[str], pool: tuple[str, ...], last: str | None) -> str:
    """GrabBag.GrabAndRemove via AddWithoutRepeatingTags: avoid the last encounter and its tags."""
    if not bag:
        bag.extend(pool)
    ok = [e for e in bag if e != last and not (TAGS.get(e, set()) & TAGS.get(last, set()))]
    e = rng.choice(ok or bag)
    bag.remove(e)
    return e


def encounter_queue(rng: random.Random, rooms: int = 15, weak: int = 3, weak_pool: tuple = WEAK, normal_pool: tuple = NORMALS,
                    elite_pool: tuple = ELITES, boss_pool: tuple = BOSSES) -> tuple[list[str], list[str], str]:
    """ActModel.GenerateRooms: monster rooms draw 3 weak then regular encounters, elites from
    their own bag; the boss is fixed at run start."""
    normals: list[str] = []
    bag: list[str] = []
    for _ in range(weak):
        normals.append(_grab(rng, bag, weak_pool, normals[-1] if normals else None))
    bag = []
    for _ in range(weak, rooms):
        normals.append(_grab(rng, bag, normal_pool, normals[-1]))
    elites: list[str] = []
    bag = []
    for _ in range(15):
        elites.append(_grab(rng, bag, elite_pool, elites[-1] if elites else None))
    return normals, elites, rng.choice(boss_pool)


class UnknownOdds:
    """UnknownMapPointOdds.Roll: a rolled type resets to its base odds and each unrolled allowed
    type grows by its base, so "?" rooms rarely stay events forever. Elite odds are -1: never.
    ponytail: the first-run tutorial override (events for the first two "?") is left out."""
    BASE = {"Monster": 0.10, "Treasure": 0.02, "Shop": 0.03}

    def __init__(self):
        self.odds = dict(self.BASE)

    def roll(self, rng: random.Random, blacklist: set[str]) -> str:
        r, acc, room = rng.random(), 0.0, "Event"
        for t, p in self.odds.items():
            if t in blacklist:
                continue
            acc += p
            if r <= acc:
                room = t
                break
        for t, base in self.BASE.items():
            if t == room:
                self.odds[t] = base
            elif t not in blacklist:
                self.odds[t] += base
        return room


# relic_state keys that aren't the relic's id in lower case (tradable relics only: the others are never removed)
RELIC_STATE_KEYS = {"LIZARD_TAIL": ("lizard_used",), "VENERABLE_TEA_SET": ("tea_set",)}


DOLLS = ("DAUGHTER_OF_THE_WIND", "MR_STRUGGLES", "BING_BONG")  # DollRoom._dolls, in order
FLOWER_GOLD, FLOWER_HP = (35, 75, 135), (5, 6, 7)  # ColossalFlower._prizeCosts, _prizeDamage
WONGO_TICKET_COMBATS = 5


def downgrade(card: str) -> str:
    """CardCmd.Downgrade: the base card; an enchantment stays."""
    return carry_enchantment(card, DeckCard(base_id(card))) if enchantment(card) else base_id(card)


def roll_relic_rarity(rng: random.Random) -> str:
    """RelicFactory.RollRarity."""
    x = rng.random()
    return "COMMON" if x < 0.5 else "UNCOMMON" if x < 0.83 else "RARE"


class RelicBags:
    """RelicGrabBag: a player bag and a shared (treasure) bag, each a shuffled list per rarity. A pulled
    relic leaves both. A rarity with nothing that passes `allowed` falls through SHOP -> COMMON ->
    UNCOMMON -> RARE. Unmodeled relics are in the bags too, so the odds stay honest."""

    def __init__(self, rng: random.Random):
        self.bags = {}
        for bag in ("player", "shared"):
            # RunManager.InitializeNewRun: the shared bag is SharedRelicPool only; the player bag adds the character pool
            self.bags[bag] = {r: [x for x in ids if bag == "player" or x not in IRONCLAD_RELICS] for r, ids in RELIC_POOL.items()}
            for ids in self.bags[bag].values():
                rng.shuffle(ids)

    def pull(self, bag: str, rarity: str, from_back: bool = False, allowed=None) -> str:
        allowed = allowed or (lambda r: True)
        for rar in FALL_THROUGH[FALL_THROUGH.index(rarity):]:
            ids = [r for r in self.bags[bag][rar] if allowed(r)]
            if ids:
                break
        else:
            raise AssertionError("relic bag drained")  # Act 1 can't use up 122
        relic = ids[-1 if from_back else 0]
        for b in self.bags.values():
            for l in b.values():
                if relic in l:
                    l.remove(relic)
        return relic


@dataclass
class Shop:
    cards: list[str | None]  # one per SHOP_SLOTS entry, then SHOP_COLORLESS; None once bought (tests may pass just the first 5)
    prices: list[int]
    removal_price: int
    removal_used: bool = False
    relics: list[str | None] = field(default_factory=lambda: [None] * SHOP_RELICS)  # None once bought
    relic_prices: list[int] = field(default_factory=lambda: [0] * SHOP_RELICS)
    potions: list[str | None] = field(default_factory=lambda: [None] * SHOP_POTIONS)  # None once bought
    potion_prices: list[int] = field(default_factory=lambda: [0] * SHOP_POTIONS)


def egg_upgrade(card: str, relics) -> str:
    """EggRelicHelper.UpgradeValidCards: the Egg of a card's type upgrades it in offers and shops, any rarity."""
    return upgrade(card) if any(r in relics and CARDS[card].type == t for r, t in EGGS.items()) else card


def stock_card(rng: random.Random, odds: RarityOdds, ctype: str, taken: list, relics=()) -> tuple[str, int]:
    """One card slot (MerchantCardEntry.Populate): a card of `ctype` not in `taken`, and its full price
    (by rarity, so an Egg's upgrade doesn't change it). Shops roll no upgrades; only Eggs upgrade."""
    taken = [base_id(c) for c in taken]
    rarity = odds.roll_shop(rng)
    for _ in range(3):  # CardFactory.GetNextAllowedRarity
        pool = [c for c in REWARD_POOLS[rarity] if card_type(c) == ctype and c not in taken]
        if pool:
            break
        rarity = NEXT_RARITY[rarity]
    card = rng.choice(pool)
    return egg_upgrade(card, relics), round(CARD_PRICE[rarity] * rng.uniform(0.95, 1.05))  # Mathf.RoundToInt: banker's, like round()


def stock_colorless(rng: random.Random, rarity: str, taken: list, relics=()) -> tuple[str, int]:
    """One colorless slot (CardFactory.CreateForMerchant by rarity): uniform over that rarity's cards not in `taken`.
    Never on sale; stocks the unbuyable ones too, so the odds stay right."""
    taken = [base_id(c) for c in taken]
    card = rng.choice([c for c in COLORLESS if CARDS[c].rarity == rarity and c not in taken])
    return egg_upgrade(card, relics), round(COLORLESS_PRICE[rarity] * rng.uniform(0.95, 1.05))


def stock_relic(rng: random.Random, bags: RelicBags, rarity: str) -> tuple[str, int]:
    relic = bags.pull("player", rarity, True, lambda x: x not in NOT_IN_SHOPS)
    return relic, round(RELIC_PRICE[relic_rarity(relic)] * rng.uniform(0.85, 1.15))


def potion_price(rng: random.Random, pid: str) -> int:
    return round(POTION_PRICE[potion_rarity(pid)] * rng.uniform(0.95, 1.05))


def make_shop(rng: random.Random, odds: RarityOdds, removals: int, bags: RelicBags, relics=()) -> Shop:
    """MerchantInventory.PopulateCharacterCardEntries: 5 typed slots, no repeats, one half price.
    Then 3 relics (two rolled, one SHOP, pulled from the back of the player bag) and 3 potions.
    The 2 colorless slots come after the typed ones, before the relics."""
    sale = rng.randrange(len(SHOP_SLOTS))
    cards: list[str | None] = []
    prices: list[int] = []
    for i, ctype in enumerate(SHOP_SLOTS):
        card, price = stock_card(rng, odds, ctype, cards, relics)
        cards.append(card)
        prices.append(price // 2 if i == sale else price)
    for rarity in SHOP_COLORLESS:
        card, price = stock_colorless(rng, rarity, cards, relics)
        cards.append(card)
        prices.append(price)
    rarities = [roll_relic_rarity(rng), roll_relic_rarity(rng), "SHOP"]
    relics, relic_prices = [], []
    for r in rarities:
        relic, price = stock_relic(rng, bags, r)
        relics.append(relic)
        relic_prices.append(price)
    potions = roll_potions(rng, SHOP_POTIONS)
    potion_prices = [potion_price(rng, p) for p in potions]
    return Shop(cards, prices, REMOVAL_PRICE + REMOVAL_STEP * removals, relics=relics, relic_prices=relic_prices,
                potions=potions, potion_prices=potion_prices)


class Run:
    """An Act 1 run between fights. HP lives here; run_env copies it into each SimCombat and back."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.event_seed = zlib.crc32(repr(rng.getstate()).encode())  # seeds the Ancients' own option rngs; draws nothing
        self.act = 0
        self.normal_pool, self.elite_pool, self.event_allowed = NORMALS, ELITES, EVENT_ALLOWED
        self.map: ActMap = generate_map(rng)
        self.normals, self.elites, self.boss = encounter_queue(rng)
        self.bags = RelicBags(rng)  # after the map and queue, so a seed keeps its map
        self.relics: set[str] = set()
        self.relic_state: dict[str, int] = {}  # carried into the fight env
        self.relic_log: list[tuple[str, str]] = []  # (id, "elite" | "treasure" | "shop")
        self.node: Node = self.map.start
        self.hp = self.max_hp = PLAYER_MAX_HP
        self.gold, self.deck, self.removals, self.spent = STARTING_GOLD, starter_deck(), 0, 0
        self.card_odds, self.unknown_odds = RarityOdds(), UnknownOdds()
        self.last_room: str | None = None
        self.elites_fought = 0
        self.shop: Shop | None = None
        self.potions: list[str | None] = [None] * POTION_SLOTS
        self.potion_odds = PotionOdds()
        self.potion_drop: str | None = None  # the potion next_reward last surfaced, until taken or skipped
        # ("cards", offer) | ("potion", pid) | ("deck", (kind, n)) | ("bundle", None), in order. deck_pick answers a deck prompt; a bundle resolves in next_reward.
        self.pending: list[tuple[str, object]] = []
        self.in_win = False  # inside win(): the card offers are encounter rewards (Lasting Candy)
        self.tooth: list[str] = []  # Pael's Tooth's stored cards
        self.shears_damage = 0  # Precarious Shears' Unpowered damage, due when its removal prompt closes
        self.upgrade_damage = 0  # Spirit Grafter's Rejection: 10 HP, due when its upgrade prompt closes
        self.events = sorted(EVENT_ALLOWED)
        rng.shuffle(self.events)  # ActModel.GenerateRooms
        self.events_visited = 0  # RoomSet.eventsVisited
        self.events_seen: list[str] = []  # every event entered, modeled or not
        self.event: str | None = None  # the modeled event waiting on a choice
        self.event_opts: list[Option] = []  # what each option does
        self.event_log: list[tuple] = []  # (event, option, hp, max_hp, gold) at each choice
        self.fight_hit = True  # the last fight let a blockable hit through (Lava Lamp); run_env.play sets it
        self.lava_ok = False  # Lava Lamp lights the card offers made inside win()
        self.bridge_card: int | None = None  # Slippery Bridge: deck index of the card at risk
        self.bridge_skipped: set[int] = set()
        self.deck_prompt: tuple[str, int] | None = None  # the open deck prompt: (kind, picks left)
        self.enchant_offer: tuple[str, int] | None = None  # an open "enchant" prompt's (enchantment, amount)
        self.enchant_min = 0  # ... and how many picks it needs before it can be closed (deck_done)
        self._enchant_queue: list[tuple[str, int, int, str | None]] = []  # queued enchant prompts' (enchantment, amount, min,
        # card type or None), in order
        self.enchant_type: str | None = None  # the open enchant prompt's card type (Self Help Book)
        self.transform_to: str | None = None  # an open transform prompt's fixed result (Wood Carvings): Basic cards only
        self.deck_tag: str | None = None  # an open remove prompt's tag (Amalgamator: "strike" / "defend"): Basic cards only
        self.flower_digs = 0  # Colossal Flower's NumberOfDigs (its page)
        self.event_page = 0  # Doll Room / The Lantern Key: 1 on their second page
        self.event_card_reward: str | None = None  # The Lantern Key: a card reward added to its fight's rewards (run env)
        self.grid: list[str] | None = None  # an open card grid (Brain Leech, Room Full of Cheese): cards left to pick from
        self.grid_picks = 0  # ... picks left
        self.grid_min = 0  # ... picks still needed before it can be closed (grid_done)
        self.tablet_page = 0  # Tablet of Truth: Deciphers done
        self.tablet_cost = 0  # ... and the next one's max HP cost
        self._enchant_picks = 0
        self._transformed: list[int] = []  # deck indices a transform prompt has already changed
        self.ancient: str | None = "NEOW"  # the Ancient whose 3 options (ancient_opts) wait for choose_ancient
        self.ancient_opts: list[str] = ancient_options("NEOW", self._ancient_rng("NEOW"), self)

    def _ancient_rng(self, ancient: str) -> random.Random:
        """EventModel.BeginEvent's own Rng(seed + hash(id)): option generation never draws from the run rng."""
        return random.Random(self.event_seed + zlib.crc32(ancient.encode()))

    def choose_ancient(self, i: int) -> None:
        self.obtain(self.ancient_opts[i], "ancient")
        self.ancient = None

    def deck_choices(self) -> list[str]:
        """Base ids the open prompt accepts (deck order, no repeats): not Eternal for remove / store / transform, upgradable for
        upgrade and store, any non-Eternal card for clone."""
        out = []
        for i, c in enumerate(self.deck):
            b = base_id(c)
            if b not in out and self._qualifies(i, c):
                out.append(b)
        return out

    def _qualifies(self, i: int, c: str) -> bool:
        """Whether deck copy i can be picked by the open prompt."""
        kind = self.deck_prompt[0]
        if kind == "enchant":
            return can_enchant(c, self.enchant_offer[0]) and self.enchant_type in (None, CARDS[base_id(c)].type)
        if base_id(c) in ETERNAL or "Eternal" in keywords(c) or (kind.startswith("transform") and i in self._transformed):
            return False
        if (self.transform_to or self.deck_tag) and CARDS[base_id(c)].rarity != "Basic":
            return False
        if self.deck_tag and not getattr(CARDS[base_id(c)], self.deck_tag):
            return False
        return not (kind in ("upgrade", "store") and c not in UPGRADABLE)

    def _open_deck(self, prompt: tuple[str, int]) -> bool:
        """Open a deck prompt; False (and closed again) if nothing qualifies."""
        if prompt[0] == "enchant":
            name, amount, self.enchant_min, self.enchant_type = self._enchant_queue.pop(0)
            self.enchant_offer, self._enchant_picks = (name, amount), 0
        self.deck_prompt, self._transformed = prompt, []
        if not self.deck_choices():
            self._close_deck()
        return self.deck_prompt is not None

    def _close_deck(self) -> None:
        if self.deck_prompt[0] == "remove" and self.shears_damage:  # Precarious Shears, after its removals
            self.lose_hp(self.shears_damage)
            self.shears_damage = 0
        if self.deck_prompt[0] == "upgrade" and self.upgrade_damage:  # Spirit Grafter's Rejection, after its upgrade
            self.lose_hp(self.upgrade_damage)
            self.upgrade_damage = 0
        self.deck_prompt = None
        self.enchant_offer = self.enchant_type = self.transform_to = self.deck_tag = None

    def deck_done(self) -> None:
        """Close an enchant prompt that allows fewer picks (Gnarled Hammer, Kifuda: 0-3)."""
        assert self.deck_prompt and self.deck_prompt[0] == "enchant" and self._enchant_picks >= self.enchant_min, self.deck_prompt
        self._close_deck()

    def deck_pick(self, card: str) -> None:
        """Apply one pick of the open prompt (a base id from deck_choices). Closes it after its last pick or when nothing else qualifies."""
        kind, n = self.deck_prompt
        assert card in self.deck_choices(), (card, kind)
        ids = [j for j, c in enumerate(self.deck) if base_id(c) == card and self._qualifies(j, c)]  # a transform result isn't picked again
        i = next((j for j in ids if self.deck[j] == card and not enchantment(self.deck[j])), ids[0])  # a plain copy first
        if kind == "remove":
            del self.deck[i]
        elif kind == "enchant":
            self.deck[i] = enchanted(self.deck[i], *self.enchant_offer)
            self._enchant_picks += 1
        elif kind == "upgrade":
            self.deck[i] = upgrade(self.deck[i])
        elif kind == "store":
            self.tooth.append(self.deck.pop(i))
        elif kind == "clone":  # a card of its own (CloneCard), enchantment included
            self.add_card(enchanted(self.deck[i], *enchantment(self.deck[i])) if enchantment(self.deck[i]) else self.deck[i])
        elif self.transform_to:  # CardCmd.TransformTo<T>
            self.deck[i] = egg_upgrade(self.transform_to, self.relics)
            self._bing_bong(self.deck[i])
        else:  # transform, transform+ (a Bing Bong clone was picked with it: it isn't picked again)
            n0 = len(self.deck)
            self.transform(i, upgraded=kind == "transform+")
            self._transformed += [i, *range(n0, len(self.deck))]
        self.deck_prompt = (kind, n - 1)
        if n == 1 or not self.deck_choices():
            self._close_deck()

    def gain_gold(self, amount: int) -> None:
        """PlayerCmd.GainGold: Bowler Hat on the decimal, then truncated; then Dragon Fruit."""
        amount = int(amount * 1.25 if "BOWLER_HAT" in self.relics else amount)
        if amount <= 0 or "ECTOPLASM" in self.relics:  # ModifyGoldGained -> 0
            return
        self.gold += amount
        if "DRAGON_FRUIT" in self.relics:
            self.gain_max_hp(1)

    def gain_max_hp(self, amount: int) -> None:
        self.max_hp += amount
        self.hp += amount

    def lose_max_hp(self, amount: int) -> None:
        """CreatureCmd.LoseMaxHp: max HP floors at 1 and current HP follows it down."""
        self.max_hp = max(1, self.max_hp - amount)
        self.hp = min(self.hp, self.max_hp)

    def heal(self, amount: int) -> None:
        self.hp = min(self.max_hp, self.hp + amount)

    def lose_hp(self, amount: int) -> None:
        """Event damage (CreatureCmd.Damage). Tungsten Rod works anywhere; Beating Remnant only in combat."""
        self.hp -= max(0, amount - ("TUNGSTEN_ROD" in self.relics))
        if self.hp <= 0:
            self.hp = 0
            if "LIZARD_TAIL" in self.relics and not self.relic_state.get("lizard_used"):  # ShouldDieLate
                self.relic_state["lizard_used"] = 1
                self.hp = max(1, self.max_hp * 50 // 100)

    def offer(self, reward: bool = True, **kw) -> list[str]:
        """offer() as the player sees it. reward: a CardReward (IsCardReward), which Dingy Rug adds colorless cards to and Silver
        Crucible upgrades (its first 3); inside win() Lasting Candy adds a Power every 2nd fight. Eggs (any rarity) and a lit
        Lava Lamp (after a fight with no hit) upgrade the cards."""
        if reward and "DINGY_RUG" in self.relics:
            kw.setdefault("colorless", "add")
        cards = offer(self.rng, self.card_odds, act=self.act, **kw)
        if self.in_win and self.relic_state.get("lasting_candy", 0) % 2 == 0 and "LASTING_CANDY" in self.relics:
            cards += self._candy_power(cards, kw.get("colorless"))
        if reward and "SILVER_CRUCIBLE" in self.relics and self.relic_state.get("crucible_offers", 0) < 3:
            self.relic_state["crucible_offers"] = self.relic_state.get("crucible_offers", 0) + 1
            cards = [upgrade(c) for c in cards]
        cards = [upgrade(c) if self.lava_ok else egg_upgrade(c, self.relics) for c in cards]
        # TryModifyCardRewardOptionsLate. ponytail: relic order assumed Silken Tress, then Wing Charm.
        if reward and self.relic_state.get("silken_tress"):  # every enchantable offered card, once
            self.relic_state["silken_tress"] = False
            cards = [enchanted(c, "GLAM", 1) if can_enchant(c, "GLAM") else c for c in cards]
        if reward and "WING_CHARM" in self.relics:  # one random enchantable card (Rng.Niche: the run rng here) gets Swift 1
            ok = [i for i, c in enumerate(cards) if can_enchant(c, "SWIFT")]
            if ok:
                i = self.rng.choice(ok)
                cards[i] = enchanted(cards[i], "SWIFT", 1)
        return cards

    def reroll(self, **kw) -> list[str]:
        """Driftwood: a card reward can be rerolled once, a fresh offer made the same way. The caller counts the once per reward.
        ponytail: the reroll is the same options again (RerollOptions == Options), so Dingy Rug and Crucible apply as before."""
        assert "DRIFTWOOD" in self.relics
        return self.offer(**kw)

    def _candy_power(self, cards: list[str], colorless: str | None) -> list[str]:
        """Lasting Candy: one more card, a Power from the offer's pool that isn't in it (any Power if all are). Source Other, so
        the base rarity odds, which leave the offset alone. ponytail: Elite and boss offers use the regular base odds too."""
        have = {base_id(c) for c in cards}
        powers = {r: [c for c in card_pool(r, colorless) if CARDS[c].type == "Power"] for r in REWARD_POOLS}
        fresh = {r: [c for c in ps if c not in have] for r, ps in powers.items()}
        pool = fresh if any(fresh.values()) else powers
        r = self.card_odds.roll_base(self.rng)
        while not pool[r]:
            r = NEXT_RARITY[r]
        return [roll_upgrade(self.rng, self.rng.choice(pool[r]), r, self.act)]

    def sacrifice(self) -> None:
        """Pael's Wing: sacrificing a card reward (instead of taking or skipping it); every 2nd one gives a bag relic."""
        n = self.relic_state["pael_wing"] = self.relic_state.get("pael_wing", 0) + 1
        if n % 2 == 0:
            self.relic_from_bag("wing")

    def relic_from_bag(self, source: str, rarity: str | None = None) -> str:
        """RelicFactory.PullNextRelicFromFront (a rolled rarity unless given) + Obtain, so its own on-obtain effect runs."""
        relic = self.bags.pull("player", rarity or roll_relic_rarity(self.rng))
        self.obtain(relic, source)
        return relic

    def add_card(self, card: str, copy: bool = True) -> None:
        """CardPileCmd.Add to the deck. Bing Bong adds a clone of it too (its clones aren't cloned again: copy=False)."""
        if any(r in self.relics and CARDS[card].type == t for r, t in EGGS.items()):
            card = upgrade(card)  # Molten / Toxic / Frozen Egg; also covers shop cards (Eggs upgrade shop stock at creation, so this is a no-op there)
        self.deck.append(card)
        if "LUCKY_FYSH" in self.relics:
            self.gain_gold(15)
        if "BOOK_OF_FIVE_RINGS" in self.relics:
            n = self.relic_state["book_of_five_rings"] = self.relic_state.get("book_of_five_rings", 0) + 1
            if n % 5 == 0:
                self.heal(20)
        if copy:
            self._bing_bong(card)

    def _bing_bong(self, card: str) -> None:
        """Bing Bong's AfterCardChangedPiles: a card that entered the deck (added or transformed into) gets a clone, enchantment
        included, at the bottom."""
        if "BING_BONG" in self.relics:
            self.add_card(enchanted(card, *enchantment(card)) if enchantment(card) else card, copy=False)

    def price(self, raw: int) -> int:
        """MerchantEntry.Cost: the discounts multiply, then truncate."""
        pct = (50 if "MEMBERSHIP_CARD" in self.relics else 100) * (80 if "THE_COURIER" in self.relics else 100) // 100
        return raw * pct // 100

    def next_reward(self) -> tuple[str, object] | None:
        """Pop pending until something needs a decision. An unmodeled potion is used up and skipped, as is any under Sozu."""
        while self.pending:
            kind, what = self.pending.pop(0)
            if kind == "bundle":
                self.bundle()
            elif kind == "deck":
                if self._open_deck(what):
                    return kind, what
            elif kind == "add":  # a card added after an event's prompt (Luminous Choir, Wellspring)
                self.add_card(what)
            elif kind == "grid":  # (cards, picks, min)
                self.grid, self.grid_picks, self.grid_min = list(what[0]), what[1], what[2]
                return kind, what
            elif kind != "potion":
                return kind, what
            elif what in USABLE and "SOZU" not in self.relics:
                self.potion_drop = what
                return kind, what
            self.potion_drop = None
        return None

    def choices(self) -> list[Node]:
        return sorted(self.node.children, key=lambda n: n.col)

    def enter(self, node: Node) -> str:
        """Move to a child of the current node and resolve its room type (shops stock; a rest site waits for rest())."""
        assert node in self.node.children, (node, self.node)
        room = node.type
        if room == "Unknown":  # RunManager.BuildRoomTypeBlacklist
            no_shop = self.last_room == "Shop" or (node.children and all(c.type == "Shop" for c in node.children))
            block = {"Shop"} if no_shop else set()
            if "JUZU_BRACELET" in self.relics:
                block.add("Monster")
            room = self.unknown_odds.roll(self.rng, block)
        self.node, self.last_room = node, room
        if room == "RestSite":
            if "ETERNAL_FEATHER" in self.relics:  # AfterRoomEntered, before the rest option is chosen
                self.heal(3 * (len(self.deck) // 5))
            if "VENERABLE_TEA_SET" in self.relics:
                self.relic_state["tea_set"] = 1
        elif room == "Shop":
            if "MEAL_TICKET" in self.relics:
                self.heal(15)
            self.shop = make_shop(self.rng, self.card_odds, self.removals, self.bags, self.relics)
        elif room == "Event":
            self.start_event(self.pull_event())
        elif room == "Treasure":
            if "SILVER_CRUCIBLE" in self.relics:
                n = self.relic_state["crucible_chests"] = self.relic_state.get("crucible_chests", 0) + 1
            if "SILVER_CRUCIBLE" not in self.relics or n > 1:  # ShouldGenerateTreasure: the first chest has neither gold nor relic
                # OneOffSynchronizer.cs:133: NextInt(42, 53), upper bound exclusive
                relic = self.bags.pull("shared", roll_relic_rarity(self.rng))
                self.gain_gold(self.rng.randint(42, 52))  # the gold is awarded before the relic is picked up
                self.obtain(relic, "treasure")
        if node.type == "Unknown" and "PLANISPHERE" in self.relics:
            self.heal(5)
        return room

    def pull_event(self) -> str:
        """RoomSet.EnsureNextEventIsValid: skip what's not allowed or already seen; if nothing's left, repeat."""
        n = len(self.events)
        for _ in range(n):
            event = self.events[self.events_visited % n]
            if event not in self.events_seen and self.event_allowed[event](self):
                break
            self.events_visited += 1
        event = self.events[self.events_visited % n]
        self.events_visited += 1  # RoomSet.MarkVisited
        self.events_seen.append(event)
        return event

    def start_event(self, event: str) -> None:
        """Roll the event's variables (CalculateVars) and describe its options. An unmodeled event leaves self.event None:
        an empty room."""
        if event not in MODELED_EVENTS:
            return
        self.event, o, rng, gold = event, Option, self.rng, self.gold
        if event == "BYRDONIS_NEST":
            opts = [o(max_hp=7), o(card=QUEST_CARD)]
        elif event == "JUNGLE_MAZE_ADVENTURE":  # decimal gold: gain_gold truncates it
            opts = [o(hp_loss=18, gold=150 + rng.uniform(-15, 15)), o(gold=50 + rng.uniform(-15, 15))]
        elif event == "SLIPPERY_BRIDGE":
            self.bridge_card, self.bridge_skipped = None, set()
            self._bridge_roll()
            opts = [o(), o(hp_loss=3)]
        elif event == "SUNKEN_STATUE":
            opts = [o(relic="SWORD_OF_STONE"), o(hp_loss=7, gold=111 + rng.randint(-10, 10))]
        elif event == "THE_LEGENDS_WERE_TRUE":
            opts = [o(card=QUEST_CARD), o(hp_loss=8, potions=1)]
        elif event == "AROMA_OF_CHAOS":
            opts = [o(prompt="transform", prompt_n=1), o(prompt="upgrade", prompt_n=1)]
        elif event == "LUMINOUS_CHOIR":
            cost = 149 - rng.randint(0, 49)
            opts = [o(prompt="remove", prompt_n=2, card="SPORE_MIND"), o(available=gold >= cost, gold=-cost, relic="BAG")]
        elif event == "MORPHIC_GROVE":
            opts = [o(gold=-gold, prompt="transform", prompt_n=2), o(max_hp=5)]
        elif event == "SAPPHIRE_SEED":
            opts = [o(heal=9, prompt="upgrade", prompt_n=1), o(prompt="enchant", prompt_n=1, enchant="SOWN", enchant_amount=1)]
        elif event == "UNREST_SITE":
            opts = [o(heal=self.max_hp - self.hp, card="POOR_SLEEP"), o(max_hp=-8, relic="BAG")]
        elif event == "WELLSPRING":
            opts = [o(potions=1), o(prompt="remove", prompt_n=1, card="GUILTY")]
        elif event == "WHISPERING_HOLLOW":
            opts = [o(gold=-(35 + rng.randint(-9, 9)), potions=2), o(hp_loss=9, prompt="transform", prompt_n=1)]
        elif event == "WOOD_CARVINGS":
            snake = any(can_enchant(c, "SLITHER") for c in self.deck)
            opts = [o(prompt="transform", prompt_n=1, card="PECK"),
                    o(available=snake, prompt="enchant", prompt_n=1, enchant="SLITHER", enchant_amount=1),
                    o(prompt="transform", prompt_n=1, card="TORIC_TOUGHNESS")]
        elif event == "SELF_HELP_BOOK":
            opts = [o(available=any(can_enchant(c, name) and CARDS[base_id(c)].type == t for c in self.deck),
                      prompt="enchant", prompt_n=1, enchant=name, enchant_amount=2) for name, t in SELF_HELP]
            if not any(x.available for x in opts):
                opts = [o()]  # NO_OPTIONS: leave
        elif event == "TEA_MASTER":
            opts = [o(available=gold >= 50, gold=-50, relic="BONE_TEA"), o(available=gold >= 150, gold=-150, relic="EMBER_TEA"),
                    o(relic="TEA_OF_DISCOURTESY")]
        elif event == "THIS_OR_THAT":
            opts = [o(hp_loss=6, gold=rng.randint(41, 68)), o(relic="BAG", card="CLUMSY")]
        elif event == "TABLET_OF_TRUTH":
            self.tablet_page, self.tablet_cost = 0, 3
            opts = [self._decipher(), o(heal=20)]
        elif event == "DENSE_VEGETATION":  # Rest's second page is one Fight option, so it's queued with the heal
            opts = [o(hp_loss=8, gold=rng.randint(61, 99)), o(heal=self.rest_heal_amount(), fight=True)]
        elif event == "BRAIN_LEECH":
            opts = [o(reward_cards=5, reward_picks=1), o(hp_loss=5, reward_cards=3, reward_picks=1, colorless=True)]
        elif event == "ROOM_FULL_OF_CHEESE":
            opts = [o(reward_cards=8, reward_picks=2, reward_rarity="COMMON"), o(hp_loss=14, relic="CHOSEN_CHEESE")]
        elif event == "AMALGAMATOR":
            opts = [o(prompt="remove", prompt_n=2, card="ULTIMATE_STRIKE"), o(prompt="remove", prompt_n=2, card="ULTIMATE_DEFEND")]
        elif event == "INFESTED_AUTOMATON":  # the card is drawn when chosen
            opts = [o(reward_type="Power"), o()]
        elif event == "LOST_WISP":
            opts = [o(card="DECAY", relic="LOST_WISP"), o(gold=60 + rng.randint(-15, 15))]
        elif event == "RANWID_THE_ELDER":  # Rng.NextItem: a held potion, then a tradable relic (none: that option is locked)
            held = [i for i, p in enumerate(self.potions) if p]
            slot = rng.choice(held) if held else None
            trade = [x for x in sorted(self.relics) if self.tradable(x)]  # ponytail: the game's list is in pickup order
            lost = rng.choice(trade) if trade else None
            opts = [o(available=slot is not None, trade_slot=slot, relic="BAG"), o(gold=-100, relic="BAG"),
                    o(available=lost is not None, relic_lost=lost, relic="BAG", relic_n=2)]
        elif event == "RELIC_TRADER":  # OwnedRelics: 3 tradable ones, StableShuffle'd; NewRelics: 3 pulled from the bag now
            own = [x for x in sorted(self.relics) if self.tradable(x)]
            rng.shuffle(own)
            new = [self.bags.pull("player", roll_relic_rarity(rng)) for _ in range(3)] if own else []
            opts = [o(relic_lost=a, relic=b) for a, b in zip(own[:3], new)] or [o()]
        elif event == "BUGSLAYER":
            opts = [o(card="EXTERMINATE"), o(card="SQUASH")]
        elif event == "SPIRIT_GRAFTER":
            opts = [o(heal=25, card="METAMORPHOSIS"), o(hp_loss=10, prompt="upgrade", prompt_n=1)]
        elif event == "ZEN_WEAVER":  # Breathing Techniques adds 2 Enlightenment (the option shows the card once)
            opts = [o(gold=-50, card="ENLIGHTENMENT"), o(available=gold >= 125, gold=-125, prompt="remove", prompt_n=1),
                    o(available=gold >= 250, gold=-250, prompt="remove", prompt_n=2)]
        elif event == "FIELD_OF_MAN_SIZED_HOLES":
            opts = [o(prompt="remove", prompt_n=2, card="NORMALITY"),
                    o(prompt="enchant", prompt_n=1, enchant="PERFECT_FIT", enchant_amount=1)]
        elif event == "COLOSSAL_FLOWER":
            self.flower_digs = 0
            opts = self._flower_opts()
        elif event == "POTION_COURIER":
            opts = [o(potions=3, potion="FOUL_POTION"), o(potions=1)]
        elif event == "STONE_OF_ALL_TIME":  # Rng.NextItem: a held potion (none: Lift is locked)
            held = [i for i, p in enumerate(self.potions) if p]
            slot = rng.choice(held) if held else None
            opts = [o(available=slot is not None, trade_slot=slot, max_hp=10),
                    o(available=any(can_enchant(c, "VIGOROUS") for c in self.deck), hp_loss=6, prompt="enchant", prompt_n=1,
                      enchant="VIGOROUS", enchant_amount=8)]
        elif event == "DOLL_ROOM":  # Random shows as a bag relic: one the player can't pick
            self.event_page = 0
            opts = [o(relic="BAG"), o(hp_loss=5), o(hp_loss=15)]
        elif event == "THE_LANTERN_KEY":
            self.event_page, self.event_card_reward = 0, None
            opts = [o(gold=100), o(fight=True, card=QUEST_CARD)]
        elif event == "WELCOME_TO_WONGOS":  # the Featured Item: a shop-allowed Rare, pulled now
            feat = self.bags.pull("player", "RARE", allowed=lambda x: x not in NOT_IN_SHOPS)
            opts = [o(available=gold >= 100, gold=-100, relic="BAG"),
                    o(available=gold >= 200, gold=-200, relic=feat),
                    o(available=gold >= 300, gold=-300, relic="WONGOS_MYSTERY_TICKET"), o(downgrade=1)]
            # ponytail: Wongo points (a badge relic per 2,000, kept in the profile) aren't modeled: the sim never gives the badge
        elif event == "SYMBIOTE":
            opts = [o(available=any(can_enchant(c, "CORRUPTED") for c in self.deck), prompt="enchant", prompt_n=1,
                      enchant="CORRUPTED", enchant_amount=1), o(prompt="transform", prompt_n=1)]
        else:  # THE_FUTURE_OF_POTIONS: PotionToCardType, drawn for every held potion as the options are built
            held = [(i, p) for i, p in enumerate(self.potions) if p]
            rar = {i: FUTURE_RARITY[potion_rarity(p)] for i, p in held}
            kinds = {i: rng.choice(["Attack", "Skill"] + ["Power"] * (rar[i] != "COMMON")) for i, p in held}
            opts = [o(trade_slot=i, reward_cards=3, reward_picks=1, reward_rarity=rar[i], reward_type=kinds[i], upgraded=True)
                    for i, _ in held[:3]]
        self.event_opts = opts

    def _flower_opts(self) -> list[Option]:
        d = self.flower_digs
        return [Option(gold=FLOWER_GOLD[d]), Option(hp_loss=FLOWER_HP[d], relic="POLLINOUS_CORE" if d == 2 else None)]

    def _decipher(self) -> Option:
        """Tablet of Truth's Decipher at the current page (ThatWillKillPlayerIf: max HP <= the cost)."""
        return Option(max_hp=-self.tablet_cost, prompt="upgrade_all" if self.tablet_page == 4 else "random_upgrade", prompt_n=1,
                      kills=self.max_hp <= self.tablet_cost)

    def _bridge_roll(self) -> None:
        """SlipperyBridge.GetNewRandomCard: skipped copies stay out unless nothing else is left."""
        cur = self.bridge_card
        if cur is None:
            pool = [i for i, c in enumerate(self.deck) if CARDS[c].rarity != "Basic"]
        else:
            self.bridge_skipped.add(cur)
            pool = [i for i, c in enumerate(self.deck) if c != self.deck[cur]]
        self.bridge_card = self.rng.choice([i for i in pool if i not in self.bridge_skipped] or range(len(self.deck)))

    def choose_event(self, option: int) -> None:
        """Apply an option. self.event stays set while the event goes on; check hp for a death."""
        event, opt = self.event, self.event_opts[option]
        assert opt.available, (event, option)
        self.event_log.append((event, option, self.hp, self.max_hp, self.gold))
        if event == "SLIPPERY_BRIDGE" and option == 1:  # hold on: pay, and a new card is at risk, for 1 HP more
            self.lose_hp(opt.hp_loss)
            self.event_opts = [Option(), Option(hp_loss=opt.hp_loss + 1)]
            self._bridge_roll()
            return
        if event == "COLOSSAL_FLOWER" and option == 1 and self.flower_digs < 2:  # Reach Deeper: the next page
            self.lose_hp(opt.hp_loss)
            if self.hp <= 0:
                self.event = None
                return
            self.flower_digs += 1
            self.event_opts = self._flower_opts()
            return
        if event == "DOLL_ROOM" and self.event_page == 0 and option > 0:  # 1 of 2 / 1 of 3 (StableShuffle), after the damage
            self.lose_hp(opt.hp_loss)
            if self.hp <= 0:
                self.event = None
                return
            dolls = list(DOLLS)
            self.rng.shuffle(dolls)
            self.event_page, self.event_opts = 1, [Option(relic=d) for d in dolls[:2 if option == 1 else 3]]
            return
        if event == "THE_LANTERN_KEY" and self.event_page == 0 and option == 1:  # Keep the Key: one Fight option
            self.event_page, self.event_opts = 1, [Option(fight=True, card=QUEST_CARD)]
            return
        self.event = None
        if event == "SLIPPERY_BRIDGE":
            del self.deck[self.bridge_card]
        elif event == "BYRDONIS_NEST":
            if option == 0:
                self.gain_max_hp(opt.max_hp)
            else:
                self.add_card(QUEST_CARD)
        elif event == "JUNGLE_MAZE_ADVENTURE":  # damage first
            self.lose_hp(opt.hp_loss)
            if self.hp > 0:
                self.gain_gold(opt.gold)
        elif event == "SUNKEN_STATUE":  # gold first
            if option == 0:
                self.obtain("SWORD_OF_STONE", "event")  # ponytail: needs 5 elites to do anything; Act 1 never has them
            else:
                self.gain_gold(opt.gold)
                self.lose_hp(opt.hp_loss)
        elif event == "THE_LEGENDS_WERE_TRUE":
            if option == 0:
                self.add_card(QUEST_CARD)
            else:
                self.lose_hp(opt.hp_loss)
                # a uniform pick over both pools, unlike rolled drops
                self.pending.append(("potion", self.rng.choice([p for pool in POTION_POOL.values() for p in pool])))
        elif event == "TABLET_OF_TRUTH" and option == 0:
            self._tablet_decipher()
        elif event == "DENSE_VEGETATION" and option == 1:
            self.rest_heal()  # PlayerCmd.MimicRestSiteHeal; the run env plays the fight as a Monster room, rewards included
            self.pending.append(("fight", "DENSE_VEGETATION_EVENT"))
        elif event == "THE_FUTURE_OF_POTIONS":  # PotionCmd.Discard, then a CardReward (uniform odds), upgraded once generated
            self.potions[opt.trade_slot] = None
            cards = self.offer(rarity=opt.reward_rarity, ctype=opt.reward_type, colorless=None, roll_up=False)
            self.pending.append(("cards", [upgrade(c) if c in UPGRADABLE else c for c in cards]))
        elif event == "COLOSSAL_FLOWER" and option == 1:  # Pollinous Core: the damage, then the relic
            self.lose_hp(opt.hp_loss)
            if self.hp > 0:
                self.obtain("POLLINOUS_CORE", "event")
        elif event == "DOLL_ROOM":
            self.obtain(opt.relic if self.event_page else self.rng.choice(DOLLS), "event")
        elif event == "THE_LANTERN_KEY" and self.event_page:  # EnterCombatWithoutExitingEvent: a Monster room; the run env
            self.event_card_reward = QUEST_CARD                # offers the Lantern Key (SpecialCardReward) after the win
            self.pending.append(("fight", "MYSTERIOUS_KNIGHT_EVENT"))
        elif event == "POTION_COURIER":  # Grab: 3 Foul Potion rewards; Ransack: an Uncommon (PlayerRng.Rewards)
            for p in ["FOUL_POTION"] * 3 if option == 0 else [self.rng.choice(POTION_POOL["UNCOMMON"])]:
                self.pending.append(("potion", p))
        elif event == "WELCOME_TO_WONGOS" and option in (0, 3):
            if option == 0:  # Bargain Bin: a shop-allowed Common from the bag
                self.gold = max(0, self.gold + int(opt.gold))
                self.obtain(self.bags.pull("player", "COMMON", allowed=lambda x: x not in NOT_IN_SHOPS), "event")
            else:  # Leave: Rng.NextItem over the upgraded deck cards
                ups = [i for i, c in enumerate(self.deck) if is_upgraded(c)]
                if ups:
                    i = self.rng.choice(ups)
                    self.deck[i] = downgrade(self.deck[i])
        elif event == "INFESTED_AUTOMATON":  # ForNonCombatWithDefaultOdds: base odds, NoUpgradeRoll; the Ironclad pool
            keep = (lambda c: CARDS[c].type == "Power") if option == 0 else (lambda c: CARDS[c].cost == 0 and not CARDS[c].x_cost)
            self.add_card(offer(self.rng, self.card_odds, base=True, act=self.act, n=1, roll_up=False, keep=keep)[0])
        elif event == "SPIRIT_GRAFTER" and option == 1:  # upgrade first, then the damage
            self.upgrade_damage = opt.hp_loss
            self.pending.append(("deck", ("upgrade", opt.prompt_n)))
        else:
            if event == "AMALGAMATOR":  # pending was empty, so this prompt is the next to open; closing it clears this
                self.deck_tag = ("strike", "defend")[option]
            self._apply_option(event, opt)
            if event == "ZEN_WEAVER" and option == 0:
                self.add_card("ENLIGHTENMENT")
            if self.hp <= 0:
                return
            # ForNonCombatWith*Odds set NoUpgradeRoll: no Act 2 upgrade roll on these cards.
            if event == "BRAIN_LEECH":  # ForNonCombatWithDefaultOdds: base odds; the grid isn't a CardReward, Rip's is
                self.pending.append(("grid", (self.offer(reward=False, base=True, n=5, roll_up=False), 1, 1)) if option == 0 else
                                    ("cards", self.offer(base=True, colorless="only", roll_up=False)))
            elif event == "ROOM_FULL_OF_CHEESE" and option == 0:  # Commons, uniform odds; CardSelectorPrefs(prompt, 2): min 2
                self.pending.append(("grid", (self.offer(reward=False, rarity="COMMON", n=8, roll_up=False), 2, 2)))

    def _tablet_decipher(self) -> None:
        """TabletOfTruth.Decipher: lose max HP and upgrade one random upgradable card (all of them on the 5th); a cost >= max
        HP kills. The event goes on with Decipher / Give Up until the 5th. ponytail: CreatureCmd.Kill is taken to skip
        Lizard Tail (never easier)."""
        cost = self.tablet_cost
        if cost >= self.max_hp:
            self.lose_max_hp(self.max_hp - 1)
            self.hp, self.event = 0, None
            return
        self.lose_max_hp(cost)
        ups = [i for i, c in enumerate(self.deck) if c in UPGRADABLE]
        for i in ups if self.tablet_page == 4 else [self.rng.choice(ups)] if ups else []:
            self.deck[i] = upgrade(self.deck[i])
        self.tablet_page += 1
        if self.tablet_page == 5:
            self.event = None
            return
        self.event = "TABLET_OF_TRUTH"
        self.tablet_cost = {1: 6, 2: 12, 3: 24, 4: self.max_hp - 1}[self.tablet_page]
        self.event_opts = [self._decipher(), Option()]

    def _apply_option(self, event: str, opt: Option) -> None:
        """The newer events, in the order their sources run: damage (This or That's Plain; Whispering Hollow's Hug hurts
        after its transform in the game, but nothing in between depends on HP), gold, max HP, heal, relic, the deck prompt,
        then the card it adds (after the prompt, so a remove can't take it), then potion rewards."""
        if opt.hp_loss:
            self.lose_hp(opt.hp_loss)
            if self.hp <= 0:
                return
        if opt.gold < 0:  # PlayerCmd.LoseGold: floors at 0
            self.gold = max(0, self.gold + int(opt.gold))
        elif opt.gold:
            self.gain_gold(opt.gold)
        if opt.max_hp > 0:
            self.gain_max_hp(opt.max_hp)
        elif opt.max_hp:
            self.lose_max_hp(-opt.max_hp)
        if opt.heal:
            self.heal(opt.heal)
        if opt.trade_slot is not None:  # PotionCmd.Discard (Ranwid)
            self.potions[opt.trade_slot] = None
        if opt.relic_lost:  # RelicCmd.Remove (Ranwid, Relic Trader)
            self.lose_relic(opt.relic_lost)
        if opt.relic == "BAG":
            for _ in range(opt.relic_n):
                self.relic_from_bag("event")
        elif opt.relic:
            self.obtain(opt.relic, "event")
        if opt.prompt == "enchant":
            self._enchant_queue.append((opt.enchant, opt.enchant_amount, 1, dict(SELF_HELP).get(opt.enchant) if event == "SELF_HELP_BOOK" else None))
        if opt.prompt:
            self.pending.append(("deck", (opt.prompt, opt.prompt_n)))
        if opt.prompt == "transform" and opt.card:
            self.transform_to = opt.card  # pending was empty, so this prompt is the next to open; closing it clears this
        elif opt.card and opt.prompt:
            self.pending.append(("add", opt.card))
        elif opt.card:
            self.add_card(opt.card)
        for _ in range(opt.potions):  # Wellspring: one pick from both pools (PlayerRng.Rewards); Whispering Hollow: rolled drops
            pool = [p for ps in POTION_POOL.values() for p in ps]
            self.pending.append(("potion", self.rng.choice(pool) if event == "WELLSPRING" else roll_potions(self.rng)[0]))

    def encounter(self, room: str) -> str:
        if room == "Boss":
            return self.boss
        queue, pool = (self.elites, self.elite_pool) if room == "Elite" else (self.normals, self.normal_pool)
        return queue.pop(0) if queue else self.rng.choice(pool)

    def win(self, room: str) -> list[str]:
        """_win with Lava Lamp lit for its card offers when the fight (run.fight_hit, set by the env) took no hit."""
        self.lava_ok = "LAVA_LAMP" in self.relics and not self.fight_hit
        self.in_win = True
        try:
            return self._win(room)
        finally:
            self.lava_ok = self.in_win = False

    def _win(self, room: str) -> list[str]:
        """After a won fight: Burning Blood, gold, a potion roll (sets potion_drop) and the card offer.
        After the boss the run ends, so neither the potion nor the card offer is rolled."""
        self.heal(BLACK_BLOOD_HEAL if "TOUCH_OF_OROBAS" in self.relics else BURNING_BLOOD_HEAL)
        self._after_combat(room)
        self.gain_gold(self.rng.randint(*GOLD[room]))
        if "AMETHYST_AUBERGINE" in self.relics:
            self.gain_gold(15)
        if room == "Boss" and self.act == 1:  # where the sim's run ends
            return []
        if self.relic_state.get("wongo_ticket") == 0 and "WONGOS_MYSTERY_TICKET" in self.relics:  # TryModifyRewards: 3 relic
            self.relic_state["wongo_ticket"] = -1  # rewards (taken, like the elite's), then GaveRelic
            for _ in range(3):
                self.relic_from_bag("ticket")
        if room == "Boss":  # RewardsSet: gold, a potion roll and an all-Rare card offer, and no relic (Lava Rock adds 2)
            potion = roll_potions(self.rng)[0] if self.potion_odds.roll(self.rng, False, False) else None
            if potion:
                self.pending.append(("potion", potion))
            if "LAVA_ROCK" in self.relics and self.act == 0 and not self.relic_state.get("lava_rock"):
                self.relic_state["lava_rock"] = 1
                for _ in range(2):
                    self.relic_from_bag("boss")
            return self.offer(boss=True)
        # Rewards are generated (and modified by held relics) before the elite's relic is picked up.
        force, wheel, star = (r in self.relics for r in ("WHITE_BEAST_STATUE", "PRAYER_WHEEL", "WHITE_STAR"))
        if room == "Elite":
            self.relic_from_bag("elite")
            if "BLACK_STAR" in self.relics:
                self.relic_from_bag("elite")
        potion = roll_potions(self.rng)[0] if self.potion_odds.roll(self.rng, room == "Elite", force) else None
        offered = self.offer(elite=room == "Elite")
        if room == "Monster" and wheel:
            self.pending.append(("cards", self.offer()))
        if room == "Elite" and star:
            self.pending.append(("cards", self.offer(boss=True)))
        if potion:
            self.pending.append(("potion", potion))
        return offered

    def _after_combat(self, room: str) -> None:
        """AfterCombatEnd of the won fight: Pumpkin Candle's Kindle, Fishing Rod (Monster rooms), Lasting Candy's count and
        Pael's Tooth giving one stored card back, upgraded."""
        st = self.relic_state
        if "CHOSEN_CHEESE" in self.relics:  # ChosenCheese.AfterCombatEnd
            self.gain_max_hp(1)
        if "PUMPKIN_CANDLE" in self.relics:
            st["kindle"] = max(st.get("kindle", 0) - 1, 0)
        if "FISHING_ROD" in self.relics and room == "Monster":
            st["fishing_rod"] = st.get("fishing_rod", 0) + 1
            if st["fishing_rod"] % 3 == 0:
                self._random_upgrades(1)
        if "LASTING_CANDY" in self.relics:
            st["lasting_candy"] = st.get("lasting_candy", 0) + 1
        if self.tooth:
            self.add_card(upgrade(self.tooth.pop(self.rng.randrange(len(self.tooth)))))
        if st.get("wongo_ticket", 0) > 0 and "WONGOS_MYSTERY_TICKET" in self.relics:  # CombatsFinished++
            st["wongo_ticket"] -= 1

    def next_act(self) -> None:
        """RunManager.EnterAct, then Act 2's Ancient: a new map, rooms and events, healed to full (A0). Its three
        relics wait in ancient_opts. Deck, relics, potions, gold, rarity and potion odds carry over."""
        self.act = 1
        self.map = generate_map(self.rng, hive=True)
        self.node = self.map.start
        self.normal_pool, self.elite_pool, self.event_allowed = HIVE_NORMALS, HIVE_ELITES, HIVE_EVENT_ALLOWED
        self.normals, self.elites, self.boss = encounter_queue(self.rng, 14, 2, HIVE_WEAK, HIVE_NORMALS, HIVE_ELITES, HIVE_BOSSES)
        self.events = sorted(HIVE_EVENT_ALLOWED)
        self.rng.shuffle(self.events)
        self.events_visited = 0
        self.unknown_odds, self.last_room, self.shop = UnknownOdds(), None, None
        self.hp = self.max_hp
        pool = ["OROBAS", "PAEL", "TEZCATARA"] + ["DARV"] * (self.rng.random() < 0.5)  # RunManager.GenerateRooms: last UpFront call
        self.ancient = self.rng.choice(pool)
        self.ancient_opts = ancient_options(self.ancient, self._ancient_rng(self.ancient), self)

    def buy(self, slot: int) -> None:
        s = self.shop
        card, price = s.cards[slot], self.price(s.prices[slot])
        assert card in CARDS and self.gold >= price and base_id(card) not in NOT_BUYABLE, (card, price, self.gold)
        self.gold -= price
        self.spent += price
        self.add_card(card)
        if "THE_COURIER" in self.relics:  # RestockAfterPurchase: same type / rarity, not on sale; the bought card still counts as taken
            taken = [c for c in s.cards if c]
            if slot < len(SHOP_SLOTS):
                s.cards[slot], s.prices[slot] = stock_card(self.rng, self.card_odds, SHOP_SLOTS[slot], taken, self.relics)
            else:
                s.cards[slot], s.prices[slot] = stock_colorless(self.rng, SHOP_COLORLESS[slot - len(SHOP_SLOTS)], taken, self.relics)
        else:
            s.cards[slot] = None

    def upgrade_card(self, base: str) -> None:
        """CardCmd.Upgrade on one un-upgraded copy of `base` in the deck."""
        i = self.deck.index(base)
        self.deck[i] = upgrade(self.deck[i])  # the copy itself: an enchantment stays

    def rest_options(self) -> list[str]:
        """RestSiteOptions in the game's order: Heal, Smith (enabled iff something is upgradable), Girya's Lift
        (until 3 lifts), Shovel's Dig, Pumpkin Candle's Kindle."""
        return (["HEAL"] + ["SMITH"] * any(c in UPGRADABLE for c in self.deck)
                + ["LIFT"] * ("GIRYA" in self.relics and self.relic_state.get("girya", 0) < MAX_LIFTS)
                + ["DIG"] * ("SHOVEL" in self.relics) + ["KINDLE"] * ("PUMPKIN_CANDLE" in self.relics)
                + ["CLONE"] * ("PAELS_GROWTH" in self.relics))  # PaelsGrowth.TryModifyRestSiteOptions

    def rest(self, option: str, card: str | None = None) -> None:
        """Choose a rest site option. card: the base id to Smith."""
        assert option in self.rest_options(), (option, self.rest_options())
        if option == "HEAL":
            self.rest_heal()
        elif option == "KINDLE":
            self.relic_state["kindle"] = self.relic_state.get("kindle", 0) + KINDLE
        elif option == "CLONE":  # CloneRestSiteOption: a copy (RunState.CloneCard, enchantment included) of every Clone card
            for c in [c for c in self.deck if (enchantment(c) or ("",))[0] == "CLONE"]:
                self.add_card(enchanted(c, *enchantment(c)))
        elif option == "SMITH":
            self.upgrade_card(card)
        elif option == "LIFT":
            self.relic_state["girya"] = self.relic_state.get("girya", 0) + 1
        else:  # DigRestSiteOption: PullNextRelicFromFront with a rolled rarity
            self.relic_from_bag("dig")

    def rest_heal_amount(self) -> int:
        """HealRestSiteOption.GetHealAmount."""
        return int(self.max_hp * REST_HEAL) + (15 if "REGAL_PILLOW" in self.relics else 0)

    def rest_heal(self) -> None:
        """HealRestSiteOption.ExecuteRestSiteHeal (also Dense Vegetation's mimicked one)."""
        self.heal(self.rest_heal_amount())
        if "STONE_HUMIDIFIER" in self.relics:  # AfterRestSiteHeal, mimicked or not
            self.gain_max_hp(5)
        if "TINY_MAILBOX" in self.relics:  # TryModifyRestSiteHealRewards: 2 potion rewards with the heal, mimicked or not
            self.pending += [("potion", roll_potions(self.rng)[0]) for _ in range(2)]

    def grid_pick(self, card: str) -> None:
        """Take one card of the open grid into the deck (CardPileCmd.Add); closes after the last pick."""
        assert self.grid and card in self.grid and self.grid_picks > 0, (card, self.grid)
        self.grid.remove(card)
        self.add_card(card)
        self.grid_picks, self.grid_min = self.grid_picks - 1, self.grid_min - 1
        if not self.grid_picks or not self.grid:
            self.grid = None

    def grid_done(self) -> None:
        assert self.grid is not None and self.grid_min <= 0, (self.grid, self.grid_min)
        self.grid = None

    def remove(self, card: str) -> None:
        s = self.shop
        price = self.price(s.removal_price)
        ok = [i for i, c in enumerate(self.deck) if base_id(c) == base_id(card) and base_id(c) not in ETERNAL
              and "Eternal" not in keywords(c)]  # Eternal (a curse, Tezcatara's Ember): not removable
        assert ok, card
        i = next((i for i in ok if self.deck[i] == card), next((i for i in ok if self.deck[i] == card + "+"), ok[0]))  # plain first
        assert not s.removal_used and self.gold >= price
        self.gold -= price
        self.spent += price
        del self.deck[i]
        self.removals += 1
        s.removal_used = True

    def transform(self, i: int, upgraded: bool = False) -> None:
        """CardCmd.Transform of deck[i] into CardFactory.CreateRandomCardForTransform's pick, in the same place: a Common, Uncommon
        or Rare of its pool (the Ironclad's, the colorless one for a colorless card, the curses for a curse) other than the
        card itself. The upgrade isn't kept; Astrolabe upgrades its results (upgraded=True). The new card gets ModifyCardBeingAddedToDeck (Eggs).
        ponytail: Wound (the sim's quest card) is treated as an Event-rarity card, so it moves to the colorless pool."""
        old = base_id(self.deck[i])
        assert old not in ETERNAL, old  # not transformable
        card = CARDS[old]
        if card.rarity == "Curse":
            pool = [c for c in CURSE_POOL if c != old]
        elif card.colorless or card.rarity in ("Ancient", "Event", "Token", "Status"):
            pool = [c for c in COLORLESS if c != old and c not in NOT_BUYABLE]
        else:
            pool = [c for r in REWARD_POOLS for c in card_pool(r) if c != old]
        new = self.rng.choice(pool)
        self.deck[i] = egg_upgrade(upgrade(new) if upgraded else new, self.relics)
        self._bing_bong(self.deck[i])

    def _random_upgrades(self, n: int, ctype: str | None = None) -> None:
        """n random upgradable deck cards (of one type) are upgraded."""
        ups = [i for i, c in enumerate(self.deck) if c in UPGRADABLE and (ctype is None or CARDS[c].type == ctype)]
        for i in self.rng.sample(ups, min(n, len(ups))):
            self.deck[i] = upgrade(self.deck[i])

    def procure(self, pid: str, slot: int | None = None) -> bool:
        """PotionCmd.TryToProcure: into `slot` or the first open one; False if full or under Sozu (ShouldProcurePotion)."""
        if "SOZU" in self.relics:
            return False
        if slot is None:
            if None not in self.potions:
                return False
            slot = self.potions.index(None)
        elif self.potions[slot] is not None:
            return False
        self.potions[slot] = pid
        return True

    def gain_potion_slots(self, n: int) -> None:
        """PlayerCmd.GainMaxPotionCount. POTION_CAP = Potion Belt, Phial Holster and Alchemical Coffer together."""
        assert len(self.potions) + n <= POTION_CAP, (len(self.potions), n)
        self.potions += [None] * n

    def bundle(self) -> list[str]:
        """Scroll Boxes: 2 bundles of 2 Commons and 1 Uncommon (6 different cards), and one of them is added to the deck.
        ponytail: a random bundle, not the player's choice (never better than choosing)."""
        have: set[str] = set()
        bundles = []
        for _ in range(2):
            b = []
            for r in ("COMMON", "COMMON", "UNCOMMON"):
                b.append(self.rng.choice([c for c in REWARD_POOLS[r] if c not in have]))
                have.add(b[-1])
            bundles.append(b)
        pick = self.rng.choice(bundles)
        for c in pick:
            self.add_card(c)
        return pick

    def take_potion(self, slot: int) -> None:
        """Put potion_drop in `slot`, discarding whatever was there."""
        assert self.potion_drop in USABLE and "SOZU" not in self.relics, self.potion_drop
        self.potions[slot], self.potion_drop = self.potion_drop, None

    def buy_potion(self, k: int) -> None:
        s = self.shop
        pid, price = s.potions[k], self.price(s.potion_prices[k])
        assert pid in USABLE and self.gold >= price and None in self.potions and "SOZU" not in self.relics, (pid, price, self.gold, self.potions)
        self.gold -= price
        self.spent += price
        self.potions[self.potions.index(None)] = pid
        s.potions[k] = None
        if "THE_COURIER" in self.relics:
            s.potions[k] = roll_potions(self.rng)[0]
            s.potion_prices[k] = potion_price(self.rng, s.potions[k])

    def throw_foul(self) -> None:
        """Foul Potion's out-of-combat use, at a merchant: PlayerCmd.GainGold(100)."""
        assert self.last_room == "Shop" and "FOUL_POTION" in self.potions, (self.last_room, self.potions)
        self.potions[self.potions.index("FOUL_POTION")] = None
        self.gain_gold(100)

    def tradable(self, relic: str) -> bool:
        """RelicModel.IsTradable: not used up, no on-pickup effect, not Starter / Event / Ancient. (Melted and pet relics:
        none are modeled; the starter relic isn't in self.relics.)"""
        # ponytail: `relic in RELICS` makes an unmodeled held relic (only Miniature Tent outside Ancients) untradable, so
        # Relic Trader / Ranwid count one fewer tradable relic than the game. Upgrade path: model the relic.
        return (relic in RELICS and relic not in ANCIENT_RELICS and relic not in EVENT_RELICS and relic not in UPON_PICKUP
                and not (relic == "LIZARD_TAIL" and self.relic_state.get("lizard_used")))

    def lose_relic(self, relic: str) -> None:
        """RelicCmd.Remove: the relic goes, with its saved counters."""
        self.relics.discard(relic)
        for k in RELIC_STATE_KEYS.get(relic, (relic.lower(),)):
            self.relic_state.pop(k, None)

    def obtain(self, relic: str, source: str) -> None:
        self.relics.add(relic)
        self.relic_log.append((relic, source))
        if relic in TEA_COMBATS:  # CombatsLeft, spent by engine.py's fight hooks
            self.relic_state[relic.lower()] = TEA_COMBATS[relic]
        if relic == "WONGOS_MYSTERY_TICKET":  # combats left; -1 once it has paid
            self.relic_state["wongo_ticket"] = WONGO_TICKET_COMBATS
        if relic == "STRAWBERRY":
            self.gain_max_hp(7)
        elif relic == "PEAR":
            self.gain_max_hp(10)
        elif relic == "MANGO":
            self.gain_max_hp(14)
        elif relic == "LEES_WAFFLE":
            self.gain_max_hp(7)
            self.heal(self.max_hp)
        elif relic == "OLD_COIN":
            self.gain_gold(300)
        elif relic == "POTION_BELT":
            self.potions += [None] * 2
        elif relic in ("WHETSTONE", "WAR_PAINT"):  # 2 random un-upgraded Attacks / Skills, upgraded now
            self._random_upgrades(2, "Attack" if relic == "WHETSTONE" else "Skill")
        elif relic == "ORRERY":
            self.pending += [("cards", self.offer(base=True)) for _ in range(5)]
        elif relic == "CAULDRON":
            self.pending += [("potion", roll_potions(self.rng)[0]) for _ in range(5)]
        else:
            self._obtain_ancient(relic)

    def _obtain_ancient(self, relic: str) -> None:
        """AfterObtained of the Neow, Ancient and run-level pool relics (the Task 4 prompts are left in pending)."""
        deck, rng = self.deck, self.rng
        for card in OBTAIN_CARDS.get(relic, ()):
            self.add_card(card)
        if relic in OBTAIN_GOLD:
            self.gain_gold(OBTAIN_GOLD[relic])
        if relic in OBTAIN_DECK:
            self.pending.append(("deck", OBTAIN_DECK[relic]))
        if relic in OBTAIN_ENCHANT:  # ponytail: Royal Stamp's UnstableShuffle of the options only orders the screen; its rng draw is skipped
            name, amount, picks, least = OBTAIN_ENCHANT[relic]
            self.pending.append(("deck", ("enchant", picks)))
            self._enchant_queue.append((name, amount, least, None))
        if relic in ("PAELS_CLAW", "NUTRITIOUS_SOUP"):  # every eligible deck card (Nutritious Soup: Basic Strikes)
            name = "GOOPY" if relic == "PAELS_CLAW" else "TEZCATARAS_EMBER"
            self.deck = [enchanted(c, name, 1) if can_enchant(c, name) and (relic == "PAELS_CLAW" or (
                CARDS[c].rarity == "Basic" and CARDS[c].strike)) else c for c in self.deck]
        if relic == "PRECARIOUS_SHEARS":
            self.shears_damage += SHEARS_DAMAGE
        elif relic == "NUTRITIOUS_OYSTER":
            self.gain_max_hp(11)
        elif relic == "LEAFY_POULTICE":  # the first basic Strike and the first basic Defend
            self.lose_max_hp(12)
            for basic in BASIC_STRIKE_DEFEND:
                i = next((i for i, c in enumerate(deck) if base_id(c) == basic), None)
                if i is not None:
                    self.transform(i)
        elif relic == "NEOWS_TALISMAN":  # the last basic Strike and the last basic Defend
            for basic in BASIC_STRIKE_DEFEND:
                i = next((i for i in reversed(range(len(deck))) if base_id(deck[i]) == basic), None)
                if i is not None:
                    deck[i] = upgrade(deck[i])
        elif relic == "PANDORAS_BOX":
            for i in [i for i, c in enumerate(deck) if base_id(c) in BASIC_STRIKE_DEFEND]:
                self.transform(i)
        elif relic == "ARCANE_SCROLL":
            self.add_card(rng.choice(RARES))  # Uniform odds, NoUpgradeRoll
        elif relic == "HEFTY_TABLET":
            self.pending.append(("cards", self.offer(reward=False, rarity="RARE", roll_up=False)))
        elif relic == "LEAD_PAPERWEIGHT":
            self.pending.append(("cards", self.offer(reward=False, base=True, n=2, colorless="only")))
        elif relic == "LOST_COFFER":
            self.pending += [("cards", self.offer(base=True)), ("potion", roll_potions(rng)[0])]
        elif relic == "GLASS_EYE":
            self.pending += [("cards", self.offer(rarity=r, roll_up=False)) for r in GLASS_EYE]
        elif relic == "SCROLL_BOXES":
            self.pending.append(("bundle", None))
        elif relic == "LARGE_CAPSULE":
            for _ in range(2):
                self.relic_from_bag("capsule")
            for card in BASIC_STRIKE_DEFEND:
                self.add_card(card)
        elif relic == "SMALL_CAPSULE":
            self.relic_from_bag("capsule")
        elif relic == "CALLING_BELL":
            for r in ("COMMON", "UNCOMMON", "RARE"):
                self.relic_from_bag("bell", r)
        elif relic == "PHIAL_HOLSTER":
            self.gain_potion_slots(1)
            for pid in roll_potions(rng, 2):
                self.procure(pid)
        elif relic == "ALCHEMICAL_COFFER":
            first = len(self.potions)
            self.gain_potion_slots(4)
            for k, pid in enumerate(roll_potions(rng, 4)):
                self.procure(pid, first + k)
        elif relic == "SAND_CASTLE":
            self._random_upgrades(6)
        elif relic == "SILKEN_TRESS":  # AfterObtained: lose all gold; its next card reward is Glam (TryModifyCardRewardOptionsLate)
            self.gold = 0
            self.relic_state["silken_tress"] = True
        elif relic == "PUMPKIN_CANDLE":
            self.relic_state["kindle"] = self.relic_state.get("kindle", 0) + KINDLE
        elif relic == "ARCHAIC_TOOTH":  # Bash -> Break, keeping the upgrade
            i = next((i for i, c in enumerate(deck) if base_id(c) == "BASH"), None)
            if i is not None:
                deck[i] = "BREAK+" if deck[i].endswith("+") else "BREAK"
        elif relic == "NEOWS_BONES":  # 2 other Neow relics, each with its own effect and prompts, then a random curse
            others = [r for r in NEOW_CURSE + NEOW_POSITIVE + tuple(r for p in NEOW_PAIRS for r in p) if r != relic and r not in self.relics]
            rng.shuffle(others)
            for other in others[:2]:
                self.obtain(other, "neow")
            self.add_card(rng.choice(CURSE_POOL))

    def buy_relic(self, k: int) -> None:
        s = self.shop
        relic, price = s.relics[k], self.price(s.relic_prices[k])  # before obtain: Membership Card doesn't discount itself
        assert relic in RELICS and self.gold >= price, (relic, price, self.gold)
        self.gold -= price
        self.spent += price
        s.relics[k] = None
        if "THE_COURIER" in self.relics:
            s.relics[k], s.relic_prices[k] = stock_relic(self.rng, self.bags, roll_relic_rarity(self.rng))
        self.obtain(relic, "shop")

    def drink(self, slot: int) -> None:
        """An AnyTime potion between fights. Blood Potion: 20% of max HP, truncated. Fruit Juice: GainMaxHp(5), which
        raises HP by the same. Entropic Brew: the slot empties, then TryToProcure fills every open slot (Potion Belt's
        too) with a random out-of-combat potion from the run rng."""
        pid = self.potions[slot]
        assert pid in ANY_TIME, self.potions
        self.potions[slot] = None
        if pid == "BLOOD_POTION":
            self.hp = min(self.max_hp, self.hp + int(self.max_hp * BLOOD_POTION_HEAL))
        elif pid == "FRUIT_JUICE":
            self.gain_max_hp(5)
        else:
            for slot in [i for i, p in enumerate(self.potions) if p is None]:
                self.procure(random_potion(self.rng, in_combat=False), slot)
