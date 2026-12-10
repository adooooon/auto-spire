"""Self-checks for the Act 1 run model (map, rules). Run from agent/: python -m sim.test_act"""
import random
from collections import Counter

from .map import BOSS_ROW, LAST_ROW, TREASURE_ROW, generate_map, gaussian_int

NEIGHBOR = {"Elite", "RestSite", "Treasure", "Shop"}
SIBLING = {"RestSite", "Unknown", "Elite", "Shop"}  # Monster too in the game, but Monster is the default fill

counts = Counter()
for seed in range(300):
    m = generate_map(random.Random(seed))
    nodes = m.nodes()
    # Every room is reachable from the start and reaches the boss.
    seen, todo = set(), [m.start]
    while todo:
        n = todo.pop()
        if id(n) not in seen:
            seen.add(id(n))
            todo += n.children
    assert all(id(n) in seen for n in nodes) and id(m.boss) in seen
    assert all(n.children for n in nodes), "dead end"
    assert m.boss.row == BOSS_ROW and m.start.type == "Ancient" and m.boss.type == "Boss"
    # Fixed floors.
    assert all(n.type == "Monster" for n in m.row(1))
    assert all(n.type == "Treasure" for n in m.row(TREASURE_ROW))
    assert all(n.type == "RestSite" for n in m.row(LAST_ROW))
    assert all(n.children == [m.boss] for n in m.row(LAST_ROW))
    # Placement rules (StandardActMap.IsValidPointType) on assigned rooms.
    for n in nodes:
        assert n.type != "Unassigned"
        if n.fixed:
            continue
        assert not (n.row < 6 and n.type in ("RestSite", "Elite")), n
        assert not (n.row >= LAST_ROW - 2 and n.type == "RestSite"), n
        if n.type in NEIGHBOR:
            assert all(o.type != n.type for o in n.parents + n.children), n
        if n.type in SIBLING:
            assert all(s is n or s.type != n.type for p in n.parents for s in p.children), n
    # Edges only go to the next row, at most one column over.
    for n in nodes:
        assert all(c.row == n.row + 1 and (c is m.boss or abs(c.col - n.col) <= 1) for c in n.children)
    t = Counter(n.type for n in nodes if not n.fixed)
    assert t["Elite"] <= 5 and t["Shop"] <= 3 and t["Unknown"] <= 14 and t["RestSite"] <= 7
    counts.update(t)
assert counts["Elite"] / 300 >= 4.0 and counts["Shop"] / 300 >= 2.5 and counts["Unknown"] / 300 >= 9, counts

# Review focus 5: same seed, same map.
a, b = generate_map(random.Random(7)), generate_map(random.Random(7))
assert [(n.col, n.row, n.type, [(c.col, c.row) for c in n.children]) for n in a.nodes()] == \
       [(n.col, n.row, n.type, [(c.col, c.row) for c in n.children]) for n in b.nodes()]

g = Counter(gaussian_int(random.Random(i), 7, 1, 6, 7) for i in range(2000))
assert set(g) == {6, 7} and g[7] > g[6]  # Overgrowth rest count: N(7, 1) clamped to 6-7

from .act import (BOSSES, ELITES, NORMALS, SHOP_SLOTS, STARTING_GOLD, TAGS, WEAK, RarityOdds, Run, UnknownOdds,
                  card_type, encounter_queue, make_shop, RelicBags)
from .cards import CARDS

# Encounter queue: 3 weak then 12 regular, no back-to-back repeats or shared tags where avoidable.
for seed in range(200):
    normals, elites, boss = encounter_queue(random.Random(seed))
    assert len(normals) == 15 and all(e in WEAK for e in normals[:3]) and all(e in NORMALS for e in normals[3:])
    assert len(elites) == 15 and all(e in ELITES for e in elites) and boss in BOSSES
    for a, b in zip(normals, normals[1:]):
        assert a != b
    for i, (a, b) in enumerate(zip(normals[3:], normals[4:])):  # a near-empty bag may only hold tag-sharers
        assert i >= 9 or not (TAGS.get(a, set()) & TAGS.get(b, set())), (a, b)

# "?" rooms: the rolled type resets and unrolled ones grow, so over 20k back-to-back rolls events are ~47%.
u, rolls = UnknownOdds(), Counter()
r = random.Random(0)
for _ in range(20000):
    rolls[u.roll(r, set())] += 1
assert 0.40 < rolls["Event"] / 20000 < 0.55 and rolls["Monster"] > rolls["Shop"] > rolls["Treasure"] > 0, rolls
u = UnknownOdds()
assert u.roll(random.Random(1), {"Shop"}) in ("Monster", "Treasure", "Event") and u.odds["Shop"] == 0.03

# Shop: 5 slots of the right types, no duplicates, prices by rarity with jitter, one half-price.
for seed in range(200):
    s = make_shop(random.Random(seed), RarityOdds(), 2, RelicBags(random.Random(seed)))
    assert len(s.cards) == len(SHOP_SLOTS) + 2 and len(set(s.cards)) == len(s.cards)
    assert [card_type(c) for c in s.cards[:5]] == list(SHOP_SLOTS)
    assert s.removal_price == 75 + 25 * 2 and not s.removal_used
    assert all(23 <= p <= 181 for p in s.prices)

# Run: start, gold rewards, rest heal on max HP (review focus 4), buying and removing.
run = Run(random.Random(3))
assert run.gold == STARTING_GOLD and run.hp == run.max_hp == 80 and len(run.deck) == 10 and run.node is run.map.start
assert {n.row for n in run.choices()} == {1}
room = run.enter(run.choices()[0])
assert room == "Monster" and run.encounter(room) in WEAK
offered = run.win("Monster")
assert len(offered) == 3 and 99 + 10 <= run.gold <= 99 + 20
run.hp, run.max_hp = 40, 90  # say a Feed raised max HP during a fight
rest = next(n for n in run.map.nodes() if n.type == "RestSite")
run.node = rest.parents[0]
run.enter(rest)
assert run.hp == 40  # entering heals nothing now
run.rest("HEAL")
assert run.hp == 40 + 27  # 30% of the new max
run.shop = make_shop(random.Random(0), RarityOdds(), 0, RelicBags(random.Random(0)))
run.gold = 500
slot = next(i for i, c in enumerate(run.shop.cards) if c in CARDS)
card, price = run.shop.cards[slot], run.shop.prices[slot]
run.buy(slot)
assert run.deck[-1] == card and run.gold == 500 - price and run.shop.cards[slot] is None and run.spent == price
run.remove("STRIKE_IRONCLAD")
assert run.deck.count("STRIKE_IRONCLAD") == 4 and run.removals == 1 and run.shop.removal_used

from .act import PotionOdds, Shop, potion_rarity, roll_potions
from .potions import POTION_POOL


class Fixed:
    """An rng whose random() is a fixed value."""

    def __init__(self, v):
        self.v = v

    def random(self):
        return self.v


# Potion drops: 0.4 to start, -0.1 after a drop, +0.1 after none; elites +0.125.
o = PotionOdds()
assert o.roll(Fixed(0.39)) and abs(o.value - 0.3) < 1e-9
assert not o.roll(Fixed(0.35)) and abs(o.value - 0.4) < 1e-9
assert not PotionOdds().roll(Fixed(0.45)) and PotionOdds().roll(Fixed(0.45), elite=True)
# Rarity: Rare <= 0.10, Uncommon <= 0.35, else Common; multi-potion rolls don't repeat.
r = random.Random(0)
rar = Counter(potion_rarity(roll_potions(r)[0]) for _ in range(20000))
assert 0.62 < rar["COMMON"] / 20000 < 0.68 and 0.22 < rar["UNCOMMON"] / 20000 < 0.28 and 0.08 < rar["RARE"] / 20000 < 0.12, rar
assert all(len(set(roll_potions(random.Random(i), 3))) == 3 for i in range(200))
# Shop potions: 3, priced by rarity x U(0.95, 1.05).
band = {"COMMON": (48, 52), "UNCOMMON": (71, 79), "RARE": (95, 105)}
for seed in range(200):
    s = make_shop(random.Random(seed), RarityOdds(), 0, RelicBags(random.Random(seed)))
    assert len(s.potions) == 3 and len(set(s.potions)) == 3
    assert all(band[potion_rarity(p)][0] <= c <= band[potion_rarity(p)][1] for p, c in zip(s.potions, s.potion_prices))
# Run: no potion roll after the last boss; drink Blood; buy into a free slot.
run = Run(random.Random(5))
assert run.potions == [None, None, None] and run.potion_drop is None
v = run.potion_odds.value
run.act = 1
run.win("Boss")
run.act = 0
assert run.potion_odds.value == v and run.potion_drop is None
drops = 0
for _ in range(400):
    run.win("Monster")
    drops += any(k == "potion" for k, _ in run.pending)
    run.pending.clear()
assert 0.4 < drops / 400 < 0.6, drops  # converges on PotionRewardOdds.targetOdds = 0.5
run.potions, run.hp, run.max_hp = ["BLOOD_POTION", None, None], 40, 83
run.drink(0)
assert run.hp == 56 and run.potions == [None, None, None]
# Outside combat (ANY_TIME): Fruit Juice is GainMaxHp (+5 max, +5 HP); Entropic Brew fills open slots from the run rng.
from .potions import ANY_TIME, random_potion
run.potions, run.hp, run.max_hp = ["FRUIT_JUICE", None, None], 40, 80
run.drink(0)
assert (run.hp, run.max_hp, run.potions) == (45, 85, [None] * 3)
run.potions, run.hp, run.max_hp = ["FRUIT_JUICE", None, None], 80, 80
run.drink(0)
assert (run.hp, run.max_hp) == (85, 85)  # full HP still gains the 5
run.potions = [None, "ENTROPIC_BREW", "FIRE_POTION"]
r1, r2 = random.Random(9), random.Random(9)
run.rng = r1
run.drink(1)
assert run.potions == [random_potion(r2, in_combat=False), random_potion(r2, in_combat=False), "FIRE_POTION"]  # first open slot first
run.potions = ["ENTROPIC_BREW", None, None]; run.relics.add("SOZU")  # TryToProcure is refused: the drink just empties the slot
run.drink(0); assert run.potions == [None] * 3; run.relics.discard("SOZU")
run.potions = ["ENTROPIC_BREW"] + [None] * 4  # Potion Belt's slots count; stops when full, never over
run.drink(0)
assert len(run.potions) == 5 and None not in run.potions
run.potions = ["ENTROPIC_BREW", "BLOCK_POTION", "BLOCK_POTION"]
run.drink(0)
assert None not in run.potions and run.potions[1:] == ["BLOCK_POTION"] * 2  # the drunk slot is freed, then refilled
assert ANY_TIME == {"BLOOD_POTION", "FRUIT_JUICE", "ENTROPIC_BREW"}
for _s in range(200):  # the out-of-combat pool (Fairy, Regen, Fruit Juice included) never breaks a drink
    run.rng, run.potions = random.Random(_s), ["ENTROPIC_BREW", None, None]
    run.drink(0)
    assert all(run.potions)
run.shop = Shop([None] * 5, [0] * 5, 75, potions=["FIRE_POTION", "ATTACK_POTION", None], potion_prices=[50, 50, 0])
run.gold, run.spent, run.potions = 60, 0, ["WEAK_POTION", None, None]
run.buy_potion(0)
assert run.potions == ["WEAK_POTION", "FIRE_POTION", None] and run.gold == 10 and run.spent == 50
assert run.shop.potions[0] is None
run.potion_drop = "BLOCK_POTION"
run.take_potion(0)  # replaces (discards) Weak Potion
assert run.potions[0] == "BLOCK_POTION" and run.potion_drop is None

# Relics: rarity roll, bags, shop stock, buying, elite and treasure drops.
from .act import roll_relic_rarity
from .relics import IRONCLAD_RELICS, NOT_IN_SHOPS, INERT_RELICS, RELIC_POOL, RELICS, relic_rarity

rng = random.Random(0)
rolls = Counter(roll_relic_rarity(rng) for _ in range(20000))
assert abs(rolls["COMMON"] / 20000 - 0.50) < 0.02 and abs(rolls["UNCOMMON"] / 20000 - 0.33) < 0.02
assert abs(rolls["RARE"] / 20000 - 0.17) < 0.02
bags, seen = RelicBags(random.Random(1)), []
for i in range(122):
    shared = i >= 26 and i % 2 == 0 and any(bags.bags["shared"].values())  # the shared bag runs out first
    seen.append(bags.pull("shared" if shared else "player", "SHOP", from_back=i % 3 == 0))
assert len(set(seen)) == 122 and set(seen) == {r for ids in RELIC_POOL.values() for r in ids}
assert [relic_rarity(r) for r in seen[:26]] == ["SHOP"] * 26 and relic_rarity(seen[26]) == "COMMON"
# Treasure (shared bag) never gives Ironclad relics; the player bag can.
tr = [RelicBags(random.Random(k)).pull("shared", roll_relic_rarity(random.Random(k))) for k in range(300)]
assert not set(tr) & IRONCLAD_RELICS
assert any(RelicBags(random.Random(k)).pull("player", "RARE") in IRONCLAD_RELICS for k in range(100))
b = RelicBags(random.Random(3))
r = b.pull("player", "SHOP", allowed=lambda x: x == "BELT_BUCKLE")
assert r == "BELT_BUCKLE" and not any(r in l for l in b.bags["shared"].values())
# A rarity falls through when nothing in it passes the filter, not only when empty.
assert relic_rarity(RelicBags(random.Random(2)).pull("player", "SHOP", allowed=lambda r: relic_rarity(r) == "RARE")) == "RARE"
band = {"COMMON": (149, 201), "UNCOMMON": (191, 259), "RARE": (234, 316), "SHOP": (170, 230)}
stocked = set()
for seed in range(200):
    s = make_shop(random.Random(seed), RarityOdds(), 0, RelicBags(random.Random(seed + 1)))
    assert not set(s.relics) & NOT_IN_SHOPS and len(set(s.relics)) == 3 and relic_rarity(s.relics[2]) == "SHOP"
    assert all(band[relic_rarity(r)][0] <= p <= band[relic_rarity(r)][1] for r, p in zip(s.relics, s.relic_prices))
    stocked |= set(s.relics)
assert stocked & INERT_RELICS
run = Run(random.Random(9))
run.shop = Shop([None] * 5, [0] * 5, 75, relics=["ANCHOR", "MINIATURE_TENT", None], relic_prices=[175, 175, 0])
run.gold = 174
for k, g in ((0, 174), (1, 500)):  # too poor; unmodeled
    run.gold = g
    try:
        run.buy_relic(k)
        raise SystemExit("illegal buy allowed")
    except AssertionError:
        pass
run.gold = 200
run.buy_relic(0)
assert run.gold == 25 and run.spent == 175 and run.shop.relics[0] is None and run.relic_log == [("ANCHOR", "shop")]
run = Run(random.Random(10))
run.win("Monster"); run.win("Boss")
assert run.relic_log == []
run.win("Elite")
assert len(run.relic_log) == 1 and run.relic_log[0][1] == "elite" and run.relics == {run.relic_log[0][0]}
t = next(n for n in run.map.nodes() if n.type == "Treasure")
run.node, run.gold = t.parents[0], 0
run.enter(t)
assert run.relic_log[-1][1] == "treasure" and len(run.relic_log) == 2 and 42 <= run.gold <= 52
# The bags don't touch a seed's map or encounter queue.
for seed in range(20):
    r, m = random.Random(seed), Run(random.Random(seed))
    mp = generate_map(r)
    assert m.normals == encounter_queue(r)[0] and [n.type for n in m.map.nodes()] == [n.type for n in mp.nodes()]



# ---- Task 6: run-level relics, price, reward queue ----
from .act import offer, REWARD_POOLS
from .map import Node


def fresh(*relics, seed=1):
    r = Run(random.Random(seed))
    r.relics |= set(relics)
    return r


def room_of(run, kind):
    n = next(n for n in run.map.nodes() if n.type == kind)
    run.node = n.parents[0]
    return n


# obtain effects
for rel, mx in (("STRAWBERRY", 87), ("PEAR", 90), ("MANGO", 94)):
    r = fresh(); r.obtain(rel, "treasure")
    assert (r.hp, r.max_hp) == (mx, mx), rel
r = fresh(); r.hp = 40; r.obtain("LEES_WAFFLE", "shop")
assert (r.hp, r.max_hp) == (87, 87)
r = fresh(); r.gold = 99; r.obtain("OLD_COIN", "elite"); assert r.gold == 399
r = fresh("DRAGON_FRUIT"); r.obtain("OLD_COIN", "elite"); assert r.max_hp == 81 and r.hp == 81  # chain through gain_gold
r = fresh(); r.potions[1] = "FIRE_POTION"; r.obtain("POTION_BELT", "shop")
assert r.potions == [None, "FIRE_POTION", None, None, None]
r = fresh(); r.obtain("ORRERY", "shop")
assert [k for k, _ in r.pending] == ["cards"] * 5 and all(len(o) == 3 for _, o in r.pending)
r = fresh(); r.obtain("CAULDRON", "shop")
assert [k for k, _ in r.pending] == ["potion"] * 5

# win: Aubergine every fight room, Prayer Wheel Monster only, White Star Elite only
for room in ("Monster", "Elite", "Boss"):
    a, b = fresh(seed=4), fresh("AMETHYST_AUBERGINE", seed=4)
    a.gold = b.gold = 0
    a.win(room); b.win(room)
    assert b.gold == a.gold + 15, room
r = fresh("PRAYER_WHEEL"); r.win("Monster"); assert sum(k == "cards" for k, _ in r.pending) == 1
for room in ("Elite", "Boss"):
    r = fresh("PRAYER_WHEEL"); r.win(room); assert not any(k == "cards" for k, _ in r.pending), room
r = fresh("WHITE_STAR"); r.win("Monster"); assert not any(k == "cards" for k, _ in r.pending)
r = fresh("WHITE_STAR"); r.win("Boss"); assert r.pending == []
r = fresh("WHITE_STAR"); r.win("Elite")
extra = [o for k, o in r.pending if k == "cards"]
assert len(extra) == 1 and all(c in REWARD_POOLS["RARE"] for c in extra[0]) and r.card_odds.offset == -0.05
r = fresh("WHITE_STAR"); r.card_odds.offset = 0.2
offer(random.Random(0), r.card_odds, boss=True); assert r.card_odds.offset == -0.05
# White Beast Statue: potion every fight, odds still fall 0.1
r = fresh("WHITE_BEAST_STATUE")
for _ in range(20):
    r.win("Monster")
assert sum(k == "potion" for k, _ in r.pending) == 20 and abs(r.potion_odds.value - (0.4 - 2.0)) < 1e-9
o = PotionOdds(); assert o.roll(Fixed(0.99), force=True) and abs(o.value - 0.3) < 1e-9

# gold
r = fresh("BOWLER_HAT"); r.gold = 0; r.gain_gold(15); assert r.gold == 18
r = fresh("BOWLER_HAT"); r.gold = 0; r.gain_gold(10); assert r.gold == 12
r = fresh("DRAGON_FRUIT"); r.gain_gold(5); r.gain_gold(5); assert (r.hp, r.max_hp) == (82, 82)
r = fresh("BOWLER_HAT", "LUCKY_FYSH"); r.gold = 0; r.add_card("BASH"); assert r.gold == 18
r = fresh("LUCKY_FYSH"); r.gold = 0; r.add_card("BASH"); assert r.gold == 15 and r.deck[-1] == "BASH"
r.shop = Shop(["BASH"] + [None] * 4, [10] * 5, 75); r.gold = 100; r.buy(0); assert r.gold == 100 - 10 + 15
r = fresh("BOOK_OF_FIVE_RINGS"); r.hp = 30
for i in range(4):
    r.add_card("BASH")
assert r.hp == 30 and r.relic_state["book_of_five_rings"] == 4
r.add_card("BASH"); assert r.hp == 50
r = fresh("REGAL_PILLOW", seed=2); r.hp = 70; rest = room_of(r, "RestSite"); r.enter(rest); r.rest("HEAL"); assert r.hp == 80  # capped
r = fresh(); r.relic_state.clear(); r.add_card("BASH"); assert r.relic_state == {}  # not held: no state

# enter
def visit(run, kind):
    """Enter a fresh `kind` node (a childless one, so the no-shop rule stays out of the way)."""
    n = Node(0, 2, kind)
    run.node = Node(0, 1, "Monster")
    run.node.children.append(n)
    return run.enter(n)


r = fresh("JUZU_BRACELET")
seen = Counter()
for i in range(500):
    r.unknown_odds, r.last_room = UnknownOdds(), None
    seen[visit(r, "Unknown")] += 1
assert "Monster" not in seen and len(seen) > 1, seen
assert any(visit(fresh(seed=i), "Unknown") == "Monster" for i in range(500))  # without Juzu it can roll Monster
r = fresh("PLANISPHERE")
for i in range(40):  # whatever the room rolls, +5
    r.hp = 50; r.last_room = None
    room = visit(r, "Unknown")
    assert r.hp == 55 or (room == "Treasure" and r.hp > 55), (room, r.hp)  # a treasure relic may add max HP
r.hp = 50; visit(r, "Monster"); assert r.hp == 50
r = fresh("MEAL_TICKET"); r.hp = 50; r.enter(room_of(r, "Shop")); assert r.hp == 65
r = fresh("MEAL_TICKET"); r.hp = 50; r.enter(room_of(r, "RestSite")); r.rest("HEAL"); assert r.hp == 50 + 24
r = fresh("REGAL_PILLOW"); r.hp = 1; r.enter(room_of(r, "RestSite")); assert r.hp == 1; r.rest("HEAL"); assert r.hp == 1 + 24 + 15
r = fresh("ETERNAL_FEATHER"); r.hp = 1; r.enter(room_of(r, "RestSite")); assert r.hp == 1 + 6; r.rest("HEAL"); assert r.hp == 1 + 6 + 24  # deck of 10
r = fresh("ETERNAL_FEATHER"); r.hp = 1; r.enter(room_of(r, "Shop")); assert r.hp == 1
r = fresh("TINY_MAILBOX"); r.enter(room_of(r, "RestSite")); assert r.pending == []  # TryModifyRestSiteHealRewards: on the heal
r.rest("HEAL"); assert [k for k, _ in r.pending] == ["potion"] * 2
r = fresh("TINY_MAILBOX"); r.enter(room_of(r, "RestSite")); r.rest("SMITH", "BASH"); assert r.pending == []
r = fresh("TINY_MAILBOX"); r.enter(room_of(r, "Shop")); assert r.pending == []
r = fresh("VENERABLE_TEA_SET"); r.enter(room_of(r, "RestSite")); assert r.relic_state["tea_set"] == 1
r = fresh("VENERABLE_TEA_SET"); r.enter(room_of(r, "Shop")); assert "tea_set" not in r.relic_state
r = fresh("DRAGON_FRUIT"); r.gold = 0; r.enter(room_of(r, "Treasure"))
assert r.max_hp == 81 and 42 <= r.gold <= 52

# price
r = fresh()
assert r.price(200) == 200
r.relics = {"MEMBERSHIP_CARD"}; assert r.price(200) == 100 and r.price(175) == 87
r.relics = {"THE_COURIER"}; assert r.price(200) == 160 and r.price(175) == 140
r.relics = {"MEMBERSHIP_CARD", "THE_COURIER"}; assert r.price(200) == 80 and r.price(175) == 70 and r.price(99) == 39
r = fresh(); r.shop = Shop([None] * 5, [0] * 5, 75, relics=["MEMBERSHIP_CARD", "ANCHOR", None], relic_prices=[200, 175, 0])
r.gold = 300; r.buy_relic(0); assert r.gold == 100 and r.spent == 200  # full price for itself
assert r.price(r.shop.relic_prices[1]) == 87
# every charge goes through price
r = fresh("MEMBERSHIP_CARD"); r.deck.append("STRIKE_IRONCLAD")
r.shop = Shop(["BASH"] + [None] * 4, [100] * 5, 75, potions=["FIRE_POTION", None, None], potion_prices=[50, 0, 0])
r.gold = 1000
r.buy(0); r.buy_potion(0); r.remove("STRIKE_IRONCLAD")
assert r.gold == 1000 - 50 - 25 - 37 and r.spent == 112

# Courier restock
r = fresh("THE_COURIER", seed=6)
r.shop = make_shop(random.Random(6), r.card_odds, 0, r.bags); r.gold = 9999
old = list(r.shop.cards)
k = next(i for i, c in enumerate(old) if c in CARDS)
r.buy(k)
assert r.shop.cards[k] is not None and card_type(r.shop.cards[k]) == SHOP_SLOTS[k]
assert r.shop.cards[k] not in old[:k] + old[k + 1:] and r.shop.prices[k] >= 47 and len(set(r.shop.cards)) == 7
r.buy_potion(1)
assert r.shop.potions[1] is not None
r.buy_relic(0)
assert r.shop.relics[0] is not None and r.shop.relic_prices[0] > 0 and r.shop.relics[0] not in r.relics
r.remove("STRIKE_IRONCLAD"); assert r.shop.removal_used
r = fresh(seed=6)  # no Courier: slots stay empty
r.shop = make_shop(random.Random(6), r.card_odds, 0, r.bags); r.gold = 9999
k = next(i for i, c in enumerate(r.shop.cards) if c in CARDS)
r.buy(k); r.buy_potion(1); r.buy_relic(0)
assert r.shop.cards[k] is None and r.shop.potions[1] is None and r.shop.relics[0] is None

# reward queue
r = fresh()
assert r.next_reward() is None
r.pending = [("cards", ["A"]), ("potion", "NOT_A_REAL_POTION"), ("potion", "FIRE_POTION"), ("cards", ["B"])]
assert r.next_reward() == ("cards", ["A"]) and r.potion_drop is None
assert r.next_reward() == ("potion", "FIRE_POTION") and r.potion_drop == "FIRE_POTION"
r.potion_drop = None
assert r.next_reward() == ("cards", ["B"]) and r.next_reward() is None
r.pending = [("potion", "NOT_A_REAL_POTION")]
assert r.next_reward() is None and r.potion_drop is None and r.pending == []
r = fresh(); r.win("Boss"); assert r.pending == []
for seed in range(50):
    r = fresh(seed=seed); r.win("Monster"); assert len(r.pending) <= 1 and all(k == "potion" for k, _ in r.pending)

# ---- Task 6 fixes ----
# 1. Orrery: base odds (Rare < 0.03, Uncommon < 0.37), the rarity offset never moves.
for off in (-0.05, 0.2):
    r = fresh(); r.card_odds.offset = off; r.obtain("ORRERY", "shop")
    assert r.card_odds.offset == off and len(r.pending) == 5
rb = Counter(RarityOdds().roll_base(Fixed(x)) for x in (0.029, 0.03, 0.369, 0.37, 0.99))
assert rb == {"RARE": 1, "UNCOMMON": 2, "COMMON": 2}, rb
rg = random.Random(0); ro = RarityOdds()
c = Counter(ro.roll_base(rg) for _ in range(20000))
assert abs(c["RARE"] / 20000 - 0.03) < 0.01 and abs(c["UNCOMMON"] / 20000 - 0.34) < 0.02 and ro.offset == -0.05, c
# 2. Courier refill never re-offers the card just bought (it still counts as taken).
for seed in range(150):
    r = fresh("THE_COURIER", seed=seed)
    r.shop = make_shop(random.Random(seed), r.card_odds, 0, r.bags); r.gold = 9999
    for k in range(5):
        if r.shop.cards[k] in CARDS:
            bought = r.shop.cards[k]
            r.buy(k)
            assert r.shop.cards[k] != bought and len(set(r.shop.cards)) == 7, (seed, k)
# 3. Relics won from an elite don't touch that elite's rewards, only the next one.
r = fresh(seed=2)
r.bags.pull = lambda *a, **k: "WHITE_STAR"
r.win("Elite")
assert not any(k == "cards" for k, _ in r.pending)
r.bags.pull = lambda *a, **k: "ANCHOR"
r.pending.clear(); r.win("Elite")
assert sum(k == "cards" for k, _ in r.pending) == 1
r = fresh(seed=2); r.bags.pull = lambda *a, **k: "WHITE_BEAST_STATUE"
r.potion_odds.value = -5.0  # never drops by chance
r.win("Elite"); assert r.pending == [] and abs(r.potion_odds.value + 5.0 - 0.1) < 1e-9
r.win("Elite"); assert [k for k, _ in r.pending] == ["potion"]
# 4. A chest's gold is awarded before its relic.
r = fresh(seed=2); r.gold = 0; r.bags.pull = lambda *a, **k: "BOWLER_HAT"
r.enter(room_of(r, "Treasure")); assert 42 <= r.gold <= 52 and "BOWLER_HAT" in r.relics
r = fresh(seed=2); r.bags.pull = lambda *a, **k: "DRAGON_FRUIT"
r.enter(room_of(r, "Treasure")); assert r.max_hp == 80 and "DRAGON_FRUIT" in r.relics

print("act self-check ok")

# --- events: each against its source in decompiled/MegaCrit.Sts2.Core.Models.Events ---------------------
from .act import QUEST_CARD, Run, potion_rarity
from .cards import CARDS
from .engine import PLAYER_MAX_HP
from .events import EVENT_ALLOWED, MODELED_EVENTS, Option
from .relics import RELICS


def ev(name, **kw):
    r = Run(random.Random(7))
    for k, v in kw.items():
        setattr(r, k, v)
    r.start_event(name)
    assert r.event == name
    return r


assert len(EVENT_ALLOWED) == 21 and set(MODELED_EVENTS[:21]) <= set(EVENT_ALLOWED)  # the rest are Act 2 only
assert sorted(Run(random.Random(1)).events) == sorted(EVENT_ALLOWED)
assert Run(random.Random(1)).events != Run(random.Random(2)).events

# Byrdonis Nest: +7 max HP, or an Unplayable card.
r = ev("BYRDONIS_NEST", hp=50)
r.choose_event(0)
assert (r.hp, r.max_hp, r.event) == (50 + 7, PLAYER_MAX_HP + 7, None)
r = ev("BYRDONIS_NEST")
n = len(r.deck)
r.choose_event(1)
assert r.deck[-1] == QUEST_CARD and len(r.deck) == n + 1 and CARDS[QUEST_CARD].cost == -1

# Jungle Maze: solo is 18 HP for 135-165 gold, joining is free for 35-65; GainGold truncates after Bowler Hat.
for s in range(200):
    r = Run(random.Random(s))
    r.start_event("JUNGLE_MAZE_ADVENTURE")
    hp, solo, join = r.event_opts[0].hp_loss, r.event_opts[0].gold, r.event_opts[1].gold
    assert hp == 18 and 135 <= solo < 165 and 35 <= join < 65
r.hp, g = 50, r.gold
r.choose_event(0)
assert r.hp == 32 and r.gold == g + int(solo)
r = ev("JUNGLE_MAZE_ADVENTURE", hp=18, gold=10)  # damage comes first, so a death takes no gold
r.choose_event(0)
assert r.hp == 0 and r.gold == 10
r = ev("JUNGLE_MAZE_ADVENTURE", gold=0, hp=5)
join = r.event_opts[1].gold
r.choose_event(1)
assert r.hp == 5 and r.gold == int(join)
r = ev("JUNGLE_MAZE_ADVENTURE", gold=0)  # (int)(150.7 * 1.25), not int(150.7) * 5 // 4
r.relics.add("BOWLER_HAT")
r.event_opts = [Option(hp_loss=18, gold=150.7), Option(gold=50)]
r.choose_event(0)
assert r.gold == 188

# Sunken Statue: the sword does nothing; diving pays gold first, then 7 HP.
r = ev("SUNKEN_STATUE")
r.choose_event(0)
assert "SWORD_OF_STONE" in r.relics and r.relic_log[-1] == ("SWORD_OF_STONE", "event") and "SWORD_OF_STONE" not in RELICS
golds = set()
for s in range(300):
    r = Run(random.Random(s))
    r.start_event("SUNKEN_STATUE")
    golds.add(r.event_opts[1].gold)
assert golds == set(range(101, 122))
r = ev("SUNKEN_STATUE", hp=7, gold=0)
r.relics.add("DRAGON_FRUIT")  # gold first: Dragon Fruit's +1 max HP also heals 1, so 7 damage leaves 1
r.choose_event(1)
assert r.hp == 1 and r.gold > 0

# The Legends Were True: the Unplayable map, or 8 HP for a potion picked uniformly from both pools.
r = ev("THE_LEGENDS_WERE_TRUE", hp=40)
r.choose_event(1)
assert r.hp == 32 and r.pending[-1][0] == "potion" and r.event is None
r = ev("THE_LEGENDS_WERE_TRUE", hp=40)
r.choose_event(0)
assert r.hp == 40 and r.deck[-1] == QUEST_CARD and not r.pending
picks = Counter()
for s in range(4800):
    r = Run(random.Random(s))
    r.start_event("THE_LEGENDS_WERE_TRUE")
    r.hp = 40
    r.choose_event(1)
    picks[potion_rarity(r.pending[-1][1])] += 1
assert all(1400 < picks[k] < 1800 for k in ("COMMON", "UNCOMMON", "RARE")), picks  # 16 of each, not rarity-weighted

# Slippery Bridge: first roll skips Basic cards; holding costs 3, 4, 5 ... and never re-offers that card id or copy.
deck = ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH", "ANGER", "ANGER", "BLOODLETTING"]
for s in range(100):
    r = Run(random.Random(s))
    r.deck = list(deck)
    r.start_event("SLIPPERY_BRIDGE")
    assert r.deck[r.bridge_card] in ("ANGER", "BLOODLETTING")
    r.hp, first = 50, r.deck[r.bridge_card]
    r.choose_event(1)
    assert r.hp == 47 and r.event == "SLIPPERY_BRIDGE" and r.deck[r.bridge_card] != first and r.event_opts[1].hp_loss == 4
    r.choose_event(1)
    assert r.hp == 43 and r.event_opts[1].hp_loss == 5
    at_risk, n = r.deck[r.bridge_card], len(r.deck)
    r.choose_event(0)
    assert r.event is None and len(r.deck) == n - 1 and r.deck.count(at_risk) == deck.count(at_risk) - 1
r = Run(random.Random(3))  # all Basic: falls back to the whole deck
r.deck = ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]
r.start_event("SLIPPERY_BRIDGE")
assert r.bridge_card in (0, 1)
r = Run(random.Random(3))  # everything skipped: a skipped card comes back
r.deck = ["ANGER"]
r.start_event("SLIPPERY_BRIDGE")
r.hp = 80
for _ in range(3):
    r.choose_event(1)
assert r.bridge_card == 0 and r.event == "SLIPPERY_BRIDGE"
r = ev("SLIPPERY_BRIDGE", hp=3, deck=list(deck))  # a lethal hold ends the run
r.choose_event(1)
assert r.hp == 0

# Damage outside combat: Tungsten Rod applies, Beating Remnant doesn't, Lizard Tail saves once.
r = ev("SUNKEN_STATUE", hp=50)
r.relics |= {"TUNGSTEN_ROD", "BEATING_REMNANT"}
r.lose_hp(30)
assert r.hp == 21
r = Run(random.Random(1))
r.relics.add("LIZARD_TAIL")
r.hp = 5
r.lose_hp(8)
assert r.hp == PLAYER_MAX_HP // 2 and r.relic_state["lizard_used"] == 1
r.hp = 5
r.lose_hp(8)
assert r.hp == 0
r = Run(random.Random(1))
r.relics.add("TUNGSTEN_ROD")
r.hp = 10
r.lose_hp(1)
assert r.hp == 10

# Pull order: IsAllowed and seen events are skipped, the skipped stay behind, and nothing repeats until all are seen.
r = Run(random.Random(5))
r.events = ["TEA_MASTER", "UNREST_SITE", "SUNKEN_STATUE", "THIS_OR_THAT"]
r.gold, r.hp = 0, r.max_hp
assert r.pull_event() == "SUNKEN_STATUE" and r.pull_event() == "THIS_OR_THAT"
r.gold, r.hp = 200, 10  # now allowed: the index wraps back to them
assert r.pull_event() == "TEA_MASTER" and r.pull_event() == "UNREST_SITE"
assert r.pull_event() in r.events  # all seen: the game logs a warning and repeats
r = Run(random.Random(5))
r.events = ["SLIPPERY_BRIDGE", "THIS_OR_THAT"]
r.node = next(n for n in r.map.grid.values() if n.row == 6)
assert r.pull_event() == "THIS_OR_THAT"  # TotalFloor 6 is not > 6
r = Run(random.Random(5))
r.events = ["SLIPPERY_BRIDGE", "THIS_OR_THAT"]
r.node = next(n for n in r.map.grid.values() if n.row == 7)
assert r.pull_event() == "SLIPPERY_BRIDGE"
assert not EVENT_ALLOWED["THE_LEGENDS_WERE_TRUE"](type("R", (), {"deck": ["BASH"], "hp": 9}))
assert EVENT_ALLOWED["UNREST_SITE"](type("R", (), {"hp": 56, "max_hp": 80}))  # exactly 70%
assert not EVENT_ALLOWED["UNREST_SITE"](type("R", (), {"hp": 57, "max_hp": 80}))

# Unmodeled events are empty rooms that still use up the pool.
r = Run(random.Random(5))
r.start_event("CRYSTAL_SPHERE")  # unmodeled (the Act 2 events plan left it out)
assert r.event is None
print("event checks ok")

# --- Act 2 ------------------------------------------------------------------------------------
from sim.act import HIVE_BOSSES, HIVE_ELITES, HIVE_NORMALS, HIVE_WEAK
from sim.events import HIVE_EVENT_ALLOWED

run = Run(random.Random(7))
run.hp, run.gold = 30, 200
deck = list(run.deck)
offered = run.win("Boss")
assert run.gold >= 300 and len(offered) == 3 and all(CARDS[c].rarity == "Rare" for c in offered if c in CARDS), offered
run.next_act()
m = run.map
assert run.act == 1 and run.node is m.start and run.hp == run.max_hp and run.deck == deck
assert m.boss.row == 15 and all(n.row <= 14 for n in m.nodes()) and all(n.type == "RestSite" for n in m.row(14))
assert all(n.type == "Treasure" for n in m.row(8)) and all(n.type == "Monster" for n in m.row(1))  # GetRowCount - 7
assert run.boss in HIVE_BOSSES and set(run.normals[:2]) <= set(HIVE_WEAK) and set(run.normals[2:]) <= set(HIVE_NORMALS)
assert set(run.elites) <= set(HIVE_ELITES) and len(run.normals) == 14
assert set(run.events) == set(HIVE_EVENT_ALLOWED) and "THE_LEGENDS_WERE_TRUE" not in run.events
assert run.encounter("Boss") == run.boss and run.encounter("Elite") in HIVE_ELITES
assert run.win("Boss") == []  # after Act 2's boss the sim's run ends
# A seed's Act 1 map doesn't change for having an Act 2.
assert [(n.col, n.row, n.type) for n in Run(random.Random(3)).map.nodes()] == [(n.col, n.row, n.type) for n in generate_map(random.Random(3)).nodes()]
print("act 2 checks ok")

# Upgrades in the run. BASELINE: Act 1 map hash, first encounters, boss and first 3 offers per seed, captured from HEAD 24cf704
# (before upgrades existed); re-captured from 698b7ae for plan 2b task 5 (Review Focus 5: potions never move these streams), identical. The upgrade roll must not move any of it at act 0.
import hashlib
BASELINE = {
    0: ('9c08dffe', ['FUZZY_WURM_CRAWLER_WEAK', 'SHRINKER_BEETLE_WEAK', 'SLIMES_WEAK', 'FOGMOG_NORMAL'], ['BYGONE_EFFIGY_ELITE', 'PHROG_PARASITE_ELITE'], 'VANTOM_BOSS', [['CINDER', 'SETUP_STRIKE', 'MOLTEN_FIST'], ['PERFECTED_STRIKE', 'BLOODLETTING', 'ANGER'], ['BULLY', 'INFLAME', 'CINDER']]),
    1: ('48aa48c5', ['NIBBITS_WEAK', 'SLIMES_WEAK', 'FUZZY_WURM_CRAWLER_WEAK', 'SLIMES_NORMAL'], ['BYRDONIS_ELITE', 'BYGONE_EFFIGY_ELITE'], 'VANTOM_BOSS', [['ARMAMENTS', 'HEMOKINESIS', 'SWORD_BOOMERANG'], ['TRUE_GRIT', 'STOMP', 'THUNDERCLAP'], ['UPPERCUT', 'OFFERING', 'SPITE']]),
    2: ('bf4a063f', ['FUZZY_WURM_CRAWLER_WEAK', 'SHRINKER_BEETLE_WEAK', 'NIBBITS_WEAK', 'SLIMES_NORMAL'], ['PHROG_PARASITE_ELITE', 'BYGONE_EFFIGY_ELITE'], 'THE_KIN_BOSS', [['WHIRLWIND', 'TREMBLE', 'VICIOUS'], ['CINDER', 'ASHEN_STRIKE', 'DISMANTLE'], ['STOMP', 'BLUDGEON', 'SHRUG_IT_OFF']]),
    3: ('468c5aa2', ['SLIMES_WEAK', 'NIBBITS_WEAK', 'FUZZY_WURM_CRAWLER_WEAK', 'SLIMES_NORMAL'], ['PHROG_PARASITE_ELITE', 'BYGONE_EFFIGY_ELITE'], 'THE_KIN_BOSS', [['VICIOUS', 'UPPERCUT', 'TAUNT'], ['INFERNAL_BLADE', 'CINDER', 'BURNING_PACT'], ['BLOOD_WALL', 'PRIMAL_FORCE', 'BULLY']]),
    4: ('99225357', ['SHRINKER_BEETLE_WEAK', 'FUZZY_WURM_CRAWLER_WEAK', 'SLIMES_WEAK', 'RUBY_RAIDERS_NORMAL'], ['BYRDONIS_ELITE', 'PHROG_PARASITE_ELITE'], 'THE_KIN_BOSS', [['MOLTEN_FIST', 'TREMBLE', 'FEEL_NO_PAIN'], ['SHRUG_IT_OFF', 'TWIN_STRIKE', 'POMMEL_STRIKE'], ['RUPTURE', 'BLOOD_WALL', 'PILLAGE']]),
    5: ('84e47693', ['FUZZY_WURM_CRAWLER_WEAK', 'SHRINKER_BEETLE_WEAK', 'NIBBITS_WEAK', 'FLYCONID_NORMAL'], ['BYGONE_EFFIGY_ELITE', 'BYRDONIS_ELITE'], 'THE_KIN_BOSS', [['INFLAME', 'BODY_SLAM', 'HEADBUTT'], ['HEADBUTT', 'THUNDERCLAP', 'TRUE_GRIT'], ['SHRUG_IT_OFF', 'CINDER', 'POMMEL_STRIKE']]),
    6: ('60de06ad', ['SLIMES_WEAK', 'SHRINKER_BEETLE_WEAK', 'NIBBITS_WEAK', 'MAWLER_NORMAL'], ['PHROG_PARASITE_ELITE', 'BYRDONIS_ELITE'], 'CEREMONIAL_BEAST_BOSS', [['HOWL_FROM_BEYOND', 'CINDER', 'BATTLE_TRANCE'], ['ARMAMENTS', 'SECOND_WIND', 'THUNDERCLAP'], ['THUNDERCLAP', 'TAUNT', 'EXPECT_A_FIGHT']]),
    7: ('be408782', ['FUZZY_WURM_CRAWLER_WEAK', 'NIBBITS_WEAK', 'SLIMES_WEAK', 'INKLETS_NORMAL'], ['BYRDONIS_ELITE', 'BYGONE_EFFIGY_ELITE'], 'THE_KIN_BOSS', [['THUNDERCLAP', 'VICIOUS', 'STOMP'], ['BREAKTHROUGH', 'TWIN_STRIKE', 'BURNING_PACT'], ['ANGER', 'BULLY', 'THUNDERCLAP']]),
    8: ('cf6d85e4', ['SHRINKER_BEETLE_WEAK', 'NIBBITS_WEAK', 'FUZZY_WURM_CRAWLER_WEAK', 'MAWLER_NORMAL'], ['PHROG_PARASITE_ELITE', 'BYGONE_EFFIGY_ELITE'], 'CEREMONIAL_BEAST_BOSS', [['TREMBLE', 'TAUNT', 'HAVOC'], ['TWIN_STRIKE', 'TREMBLE', 'HAVOC'], ['PERFECTED_STRIKE', 'SWORD_BOOMERANG', 'TREMBLE']]),
    9: ('1d4c4eb6', ['NIBBITS_WEAK', 'SLIMES_WEAK', 'SHRINKER_BEETLE_WEAK', 'INKLETS_NORMAL'], ['PHROG_PARASITE_ELITE', 'BYGONE_EFFIGY_ELITE'], 'CEREMONIAL_BEAST_BOSS', [['THUNDERCLAP', 'TRUE_GRIT', 'POMMEL_STRIKE'], ['TREMBLE', 'TAUNT', 'WHIRLWIND'], ['THUNDERCLAP', 'BODY_SLAM', 'JUGGLING']]),
}

from .act import Run, Shop, offer
from .cards import CARDS, UPGRADABLE, base_id, is_upgraded

for seed, (h, normals, elites, boss, offers) in BASELINE.items():
    r = Run(random.Random(seed))
    assert hashlib.md5(repr([(n.row, n.col, n.type) for n in r.map.nodes()]).encode()).hexdigest()[:8] == h, seed
    assert (r.normals[:4], r.elites[:2], r.boss) == (normals, elites, boss), seed
    assert [offer(r.rng, r.card_odds) for _ in range(3)] == offers, seed  # act 0: no upgrade roll, same draws
assert not any(is_upgraded(c) for s in range(30) for c in offer(random.Random(s), RarityOdds(), act=0))

# Reward upgrades: act x 0.25 for non-Rares, never Rares.
rng, odds, tot, up, rare_up = random.Random(5), RarityOdds(), 0, 0, 0
for _ in range(4000):
    o = offer(rng, odds, act=1)
    assert len({base_id(c) for c in o}) == len(o), o  # the game blacklists by base card
    for c in o:
        if CARDS[base_id(c)].rarity == "Rare":
            rare_up += is_upgraded(c)
        else:
            tot, up = tot + 1, up + is_upgraded(c)
assert rare_up == 0 and 0.22 <= up / tot <= 0.28, (up, tot, rare_up)
r = Run(random.Random(0)); r.act = 1
assert any(is_upgraded(c) for _ in range(60) for c in r.win("Monster"))  # Run.win passes the act through

# Shops never upgrade; Armaments is stockable.
for s in range(200):
    shop = make_shop(random.Random(s), RarityOdds(), 0, RelicBags(random.Random(s)))
    assert not any(is_upgraded(c) for c in shop.cards)

# Smith and Heal.
r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD", "BASH"]
assert r.rest_options() == ["HEAL", "SMITH"]
r.rest("SMITH", "BASH"); assert r.deck == ["BASH+", "STRIKE_IRONCLAD", "BASH"]
r.rest("SMITH", "BASH"); assert r.deck == ["BASH+", "STRIKE_IRONCLAD", "BASH+"]
r.rest("SMITH", "STRIKE_IRONCLAD"); assert all(is_upgraded(c) for c in r.deck)
assert r.rest_options() == ["HEAL"]
r.deck = ["BASH+", "WOUND", "ASCENDERS_BANE"] if "ASCENDERS_BANE" in CARDS else ["BASH+", "WOUND"]
assert r.rest_options() == ["HEAL"]  # nothing upgradable
r = fresh(); r.hp = 1; r.rest("HEAL"); assert r.hp == 1 + 24  # 30% of 80, truncated
r = fresh("REGAL_PILLOW"); r.hp = 1; r.rest("HEAL"); assert r.hp == 1 + 24 + 15

# Whetstone / War Paint: 2 random un-upgraded Attacks / Skills now.
r = fresh(); r.deck = ["STRIKE_IRONCLAD"] * 5 + ["DEFEND_IRONCLAD"] * 4 + ["BASH"]; r.obtain("WHETSTONE", "treasure")
assert sum(is_upgraded(c) for c in r.deck) == 2 and all(CARDS[c].type == "Attack" for c in r.deck if is_upgraded(c))
r = fresh(); r.deck = ["STRIKE_IRONCLAD"] * 5 + ["DEFEND_IRONCLAD"] * 4 + ["BASH"]; r.obtain("WAR_PAINT", "treasure")
assert sum(is_upgraded(c) for c in r.deck) == 2 and all(CARDS[c].type == "Skill" for c in r.deck if is_upgraded(c))
r = fresh(); r.deck = ["BASH+", "DEFEND_IRONCLAD"]; r.obtain("WHETSTONE", "treasure"); assert r.deck == ["BASH+", "DEFEND_IRONCLAD"]
r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]; r.obtain("WHETSTONE", "treasure")
assert r.deck == ["BASH+", "STRIKE_IRONCLAD+", "DEFEND_IRONCLAD"]  # fewer than 2 left: all of them

# Eggs upgrade the matching type as it is added (rewards and purchases alike).
for egg, kind in (("MOLTEN_EGG", "Attack"), ("TOXIC_EGG", "Skill"), ("FROZEN_EGG", "Power")):
    r = fresh(egg); r.deck = []
    for c in ("BASH", "DEFEND_IRONCLAD", "INFLAME"):
        r.add_card(c)
    assert r.deck == [c + "+" if CARDS[c].type == kind else c for c in ("BASH", "DEFEND_IRONCLAD", "INFLAME")], (egg, r.deck)
r = fresh("MOLTEN_EGG"); r.add_card("BASH+"); assert r.deck[-1] == "BASH+"

# Girya: LIFT up to 3 times, then gone; the count is the fight's Strength. Shovel: DIG is a relic, any number of times.
r = fresh("GIRYA")
for i in range(3):
    assert "LIFT" in r.rest_options(); r.rest("LIFT"); assert r.relic_state["girya"] == i + 1
assert "LIFT" not in r.rest_options()
r = fresh("SHOVEL"); r.deck = ["BASH+"]
assert r.rest_options() == ["HEAL", "DIG"]
r.rest("DIG"); r.rest("DIG")
assert len(r.relic_log) == 2 and all(src == "dig" for _, src in r.relic_log) and len(r.relics) == 3
r = fresh("GIRYA", "SHOVEL"); assert r.rest_options() == ["HEAL", "SMITH", "LIFT", "DIG"]
print("upgrade checks ok")

# Eggs upgrade the offered and shop cards themselves (any rarity), at the same price; no Egg: nothing upgraded.
from .act import egg_upgrade
assert egg_upgrade("BASH", {"MOLTEN_EGG"}) == "BASH+" and egg_upgrade("BASH", {"TOXIC_EGG"}) == "BASH"
assert egg_upgrade("INFLAME", {"FROZEN_EGG"}) == "INFLAME+" and egg_upgrade("BASH+", {"MOLTEN_EGG"}) == "BASH+"
for egg, kind in (("MOLTEN_EGG", "Attack"), ("TOXIC_EGG", "Skill"), ("FROZEN_EGG", "Power")):
    r = fresh(egg); r.act = 0
    seen = [c for _ in range(300) for c in r.win("Monster")] + [c for _ in range(100) for c in r.win("Boss")]
    assert all(is_upgraded(c) == (CARDS[base_id(c)].type == kind) for c in seen), egg
    assert any(is_upgraded(c) and CARDS[base_id(c)].rarity == "Rare" for c in seen), egg  # Rares too
    for s in range(100):
        sh = make_shop(random.Random(s), RarityOdds(), 0, RelicBags(random.Random(s)), {egg})
        assert all(is_upgraded(c) == (CARDS[base_id(c)].type == kind) for c in sh.cards), egg
        plain = make_shop(random.Random(s), RarityOdds(), 0, RelicBags(random.Random(s)))
        assert [base_id(c) for c in sh.cards] == plain.cards and sh.prices == plain.prices  # same draws, same prices
r = fresh("MOLTEN_EGG"); r.gold = 999; r.shop = make_shop(random.Random(3), RarityOdds(), 0, RelicBags(random.Random(3)), {"MOLTEN_EGG"})
slot = next(i for i, c in enumerate(r.shop.cards) if is_upgraded(c)); up = r.shop.cards[slot]; r.buy(slot); assert r.deck[-1] == up  # not upgraded twice

# Lava Lamp: after a fight with no blockable hit, every offered card (Rares too) is upgraded; after a hit, none.
r = fresh("LAVA_LAMP"); r.fight_hit = False
offered = [c for _ in range(100) for c in r.win("Monster")]
assert offered and all(is_upgraded(c) for c in offered if c in UPGRADABLE or c + "+" in CARDS)
r = fresh("LAVA_LAMP"); r.fight_hit = True
assert not any(is_upgraded(c) for _ in range(50) for c in r.win("Monster"))
r = fresh(); r.fight_hit = False
assert not any(is_upgraded(c) for _ in range(50) for c in r.win("Monster"))  # no lamp
r = fresh("LAVA_LAMP"); r.fight_hit = False; r.win("Elite")
r.shop = make_shop(random.Random(1), RarityOdds(), 0, RelicBags(random.Random(1)), r.relics)
assert not any(is_upgraded(c) for c in r.shop.cards)  # shops: not a CombatRoom
print("egg and lava lamp checks ok")

# --- colorless shop slots ---------------------------------------------------------------------------------
from .act import SHOP_COLORLESS
from .cards import COLORLESS, NOT_BUYABLE
seen = set()
for seed in range(2000):
    s = make_shop(random.Random(seed), RarityOdds(), 0, RelicBags(random.Random(seed)))
    for card, price, rarity in zip(s.cards[5:], s.prices[5:], SHOP_COLORLESS):
        assert card in COLORLESS and CARDS[card].rarity == rarity, (card, rarity)
        assert round((86 if rarity == "Uncommon" else 172) * 0.95) <= price <= round((86 if rarity == "Uncommon" else 172) * 1.05) + 1
        seen.add(card)
    assert s.cards[5] != s.cards[6]
assert seen >= set(COLORLESS) - {"SPLASH"} and seen & NOT_BUYABLE  # unbuyable ones still stock

# Buying: into the deck; The Courier restocks the same rarity; the unbuyable can't be bought.
r = fresh(); r.gold = 500
r.shop = make_shop(random.Random(3), RarityOdds(), 0, RelicBags(random.Random(3)))
r.shop.cards[5], r.shop.prices[5] = "MAYHEM", 172
r.buy(5)
assert r.deck[-1] == "MAYHEM" and r.gold == 500 - 172 and r.shop.cards[5] is None
r = fresh("THE_COURIER"); r.gold = 500
r.shop = make_shop(random.Random(4), RarityOdds(), 0, RelicBags(random.Random(4)))
r.shop.cards[6] = "MAYHEM"; r.buy(6)
assert r.shop.cards[6] != "MAYHEM" and CARDS[r.shop.cards[6]].rarity == "Rare" and CARDS[r.shop.cards[6]].colorless
r.shop.cards[5] = "SPLASH"
try:
    r.buy(5); raise SystemExit("bought Splash")
except AssertionError:
    pass
r = fresh("MOLTEN_EGG"); r.shop = make_shop(random.Random(5), RarityOdds(), 0, RelicBags(random.Random(5)), r.relics)
assert all(is_upgraded(c) or c == "SPLASH" or CARDS[c].type != "Attack" for c in r.shop.cards[5:])
print("colorless shop checks ok")


# ---- plan 2c task 3: run effects of Neow, Ancient and pool relics ----
from .cards import ETERNAL, CURSE_POOL, RARES, UPGRADABLE, base_id, is_upgraded
from .engine import SimCombat
from .potions import POTION_CAP
from .relics import COMBAT_RELICS, NEOW_CURSE, NEOW_PAIRS, NEOW_POSITIVE, RUN_RELICS


def got(*relics, seed=1):
    r = fresh(seed=seed)
    for x in relics:
        r.obtain(x, "test")
    return r


def test_relic_coverage():
    # No relic in RELICS is a no-op: each has a combat effect or a run effect, and Task 2's placeholders are modeled now.
    assert RELICS - COMBAT_RELICS <= RUN_RELICS | {r for ids in RELIC_POOL.values() for r in ids}, sorted((RELICS - COMBAT_RELICS) - RUN_RELICS)
    assert not RUN_RELICS & INERT_RELICS and RUN_RELICS <= RELICS
    assert not {"DOLLYS_MIRROR", "DINGY_RUG", "LASTING_CANDY"} & INERT_RELICS
    r = fresh(); s = r.rng.getstate(); r2 = fresh()
    assert r.event_seed == r2.event_seed and r.rng.getstate() == s  # a function of the seed; drew nothing
    assert fresh(seed=2).event_seed != r.event_seed


def test_max_hp_and_gold():
    r = got("NUTRITIOUS_OYSTER"); assert r.max_hp == 91 and r.hp == 91
    r = got("GOLDEN_PEARL"); assert r.gold == 99 + 150
    r = got("CURSED_PEARL"); assert r.gold == 99 + 333 and r.deck[-1] == "GREED"
    r = fresh("ECTOPLASM"); r.obtain("CURSED_PEARL", "t"); assert r.gold == 99 and "GREED" in r.deck  # Ectoplasm: no gold from any source
    r = fresh("ECTOPLASM"); r.gain_gold(50); r.win("Monster"); r.obtain("OLD_COIN", "t"); assert r.gold == 99
    r = got("SILKEN_TRESS"); assert r.gold == 0
    r = got("STONE_HUMIDIFIER"); r.hp = 10; r.rest("HEAL"); assert r.max_hp == 85 and r.hp == 10 + 24 + 5
    r = fresh(); r.hp = 10; r.rest("HEAL"); assert r.max_hp == 80
    r = got("LEAFY_POULTICE"); assert r.max_hp == 68 and r.hp == 68 and len(r.deck) == 10
    assert r.deck.count("STRIKE_IRONCLAD") == 4 and r.deck.count("DEFEND_IRONCLAD") == 3 and r.deck.count("BASH") == 1
    r = fresh(); r.hp = 5; r.lose_max_hp(12); assert r.hp == 5 and r.max_hp == 68


def test_card_adds():
    for relic, cards in (("NEOWS_TORMENT", ["NEOWS_FURY"]), ("STORYBOOK", ["BRIGHTEST_FLAME"]), ("PAELS_HORN", ["RELAX", "RELAX"]),
                         ("DUSTY_TOME", ["CORRUPTION+"]), ("CALLING_BELL", ["CURSE_OF_THE_BELL"]), ("HEFTY_TABLET", ["INJURY"])):
        r = got(relic); assert r.deck[10:] == cards, relic
    r = got("ARCANE_SCROLL"); assert len(r.deck) == 11 and r.deck[-1] in RARES
    # The Eternal curses stay: Run.remove and Run.transform refuse them; Injury goes like any card.
    for curse in ETERNAL:
        r = fresh(); r.gold = 500; r.deck.append(curse)
        r.shop = make_shop(random.Random(3), RarityOdds(), 0, RelicBags(random.Random(3)))
        for fn in (lambda: r.remove(curse), lambda: r.transform(len(r.deck) - 1)):
            try:
                fn(); raise SystemExit("removed an Eternal curse")
            except AssertionError:
                pass
        assert curse in r.deck
    r = fresh(); r.gold = 500; r.deck.append("INJURY"); r.shop = make_shop(random.Random(3), RarityOdds(), 0, RelicBags(random.Random(3)))
    r.remove("INJURY"); assert "INJURY" not in r.deck
    r = got("ARCHAIC_TOOTH"); assert r.deck[9] == "BREAK" and "BASH" not in r.deck
    r = fresh(); r.deck[9] = "BASH+"; r.obtain("ARCHAIC_TOOTH", "t"); assert r.deck[9] == "BREAK+"
    r = fresh(); del r.deck[9]; r.obtain("ARCHAIC_TOOTH", "t"); assert len(r.deck) == 9  # no Bash: nothing (Task 4 doesn't offer it)
    r = got("NEOWS_TALISMAN")
    assert r.deck[:4] == ["STRIKE_IRONCLAD"] * 4 and r.deck[4] == "STRIKE_IRONCLAD+" and r.deck[8] == "DEFEND_IRONCLAD+" and r.deck[7] == "DEFEND_IRONCLAD"
    r = got("SAND_CASTLE"); assert sum(map(is_upgraded, r.deck)) == 6
    r = fresh(); r.deck[:4] = ["BASH+"] * 4; r.obtain("SAND_CASTLE", "t"); assert sum(map(is_upgraded, r.deck)) == 4 + 6


def test_transform():
    seen = set()
    for seed in range(300):
        r = fresh(seed=seed); r.deck[0], r.deck[9] = "STRIKE_IRONCLAD", "BASH+"
        for i in (0, 9):
            old = base_id(r.deck[i]); r.transform(i); new = r.deck[i]
            assert base_id(new) != old and CARDS[new].type != "Curse" and CARDS[new].rarity in ("Common", "Uncommon", "Rare"), new
            assert not is_upgraded(new) and not CARDS[new].colorless and len(r.deck) == 10
            seen.add(new)
        r.transform(1, upgraded=True); assert is_upgraded(r.deck[1]) or base_id(r.deck[1]) not in UPGRADABLE
    assert len(seen) > 50
    r = fresh(); r.deck[0] = "MAYHEM"  # a colorless card transforms within the colorless pool
    r.deck[0] = "DISCOVERY"; r.transform(0); assert CARDS[r.deck[0]].colorless and r.deck[0] != "DISCOVERY"
    r = fresh(); r.deck[0] = "INJURY"; r.transform(0); assert r.deck[0] in CURSE_POOL and r.deck[0] != "INJURY"
    r = fresh("MOLTEN_EGG"); r.deck[0] = "STRIKE_IRONCLAD"; r.transform(0)  # the egg upgrades the new card
    assert CARDS[r.deck[0]].type != "Attack" or is_upgraded(r.deck[0]) or r.deck[0] not in UPGRADABLE
    r = got("PANDORAS_BOX"); assert not [c for c in r.deck if base_id(c) in ("STRIKE_IRONCLAD", "DEFEND_IRONCLAD")] and r.deck[9] == "BASH"
    assert len(r.deck) == 10


def test_bag_relics():
    def stocked(*ids):  # every rarity's bag: these relics in this order
        r = fresh()
        for rar in r.bags.bags["player"]:
            r.bags.bags["player"][rar] = list(ids)
        return r
    r = stocked("STRAWBERRY", "PEAR", "MANGO"); r.obtain("LARGE_CAPSULE", "t")  # 2 relics, each with its own on-obtain effect
    assert r.relics >= {"STRAWBERRY", "PEAR", "LARGE_CAPSULE"} and "MANGO" not in r.relics and r.max_hp == 80 + 7 + 10
    assert r.deck[10:] == ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]
    r = stocked("MANGO"); r.obtain("SMALL_CAPSULE", "t"); assert "MANGO" in r.relics and r.max_hp == 94
    r = stocked("STRAWBERRY", "PEAR", "MANGO"); r.obtain("CALLING_BELL", "t")  # one per rarity, no rarity roll
    assert r.relics == {"CALLING_BELL", "STRAWBERRY", "PEAR", "MANGO"} and r.max_hp == 80 + 7 + 10 + 14
    for seed in range(20):  # Calling Bell: a Common, an Uncommon and a Rare
        r = got("CALLING_BELL", seed=seed)
        assert [relic_rarity(x) for x, _ in r.relic_log[1:]] == ["COMMON", "UNCOMMON", "RARE"]
    r = fresh("BLACK_STAR"); r.win("Elite"); assert [s for _, s in r.relic_log] == ["elite", "elite"]
    r = fresh(); r.win("Elite"); assert len(r.relic_log) == 1
    r = fresh("PAELS_WING"); r.sacrifice(); assert r.relic_log == []
    r.sacrifice(); assert len(r.relic_log) == 1
    r.sacrifice(); r.sacrifice(); assert len(r.relic_log) == 2
    # Neow's Bones: 2 other Neow relics (each with its effect), then a random curse.
    for seed in range(40):
        r = got("NEOWS_BONES", seed=seed)
        others = [x for x, s in r.relic_log if s == "neow"]
        assert len(others) == 2 and "NEOWS_BONES" not in others and set(others) <= set(NEOW_CURSE + NEOW_POSITIVE) | {x for p in NEOW_PAIRS for x in p}
        assert r.deck[-1] in CURSE_POOL  # the curse comes after both relics


def test_lava_rock():
    r = fresh("LAVA_ROCK"); r.win("Monster"); r.win("Elite"); assert [s for _, s in r.relic_log] == ["elite"]  # not the elite's
    r = fresh("LAVA_ROCK"); r.win("Boss"); assert [s for _, s in r.relic_log] == ["boss", "boss"]
    r.win("Boss"); assert len(r.relic_log) == 2  # once
    r = fresh("LAVA_ROCK"); r.act = 1; r.win("Boss"); assert r.relic_log == []  # Act 1 only


def test_silver_crucible():
    r = got("SILVER_CRUCIBLE")
    t = next(n for n in r.map.nodes() if n.type == "Treasure")
    r.node, r.gold = t.parents[0], 0
    r.enter(t); assert r.gold == 0 and r.relic_log == [("SILVER_CRUCIBLE", "test")]  # the first chest is empty
    r.node = t.parents[0]; r.enter(t); assert 42 <= r.gold <= 52 and len(r.relic_log) == 2
    r = got("SILVER_CRUCIBLE", seed=5)  # the first 3 offers come out upgraded, the 4th not
    for k in range(4):
        o = r.offer()
        assert all(is_upgraded(c) or c not in UPGRADABLE for c in o) == (k < 3), (k, o)
    assert all(not is_upgraded(c) for c in fresh().offer())
    r = got("SILVER_CRUCIBLE"); o = r.offer(reward=False, rarity="RARE", roll_up=False)
    assert r.relic_state.get("crucible_offers", 0) == 0  # not a card reward


def test_fishing_rod():
    r = fresh("FISHING_ROD")
    for k in range(2):
        r.win("Monster")
    r.win("Elite")
    assert not any(map(is_upgraded, r.deck))
    r.win("Monster"); assert sum(map(is_upgraded, r.deck)) == 1  # the 3rd Monster win; the Elite didn't count
    for k in range(3):
        r.win("Monster")
    assert sum(map(is_upgraded, r.deck)) == 2


def test_paels_tooth():
    r = got("PAELS_TOOTH"); assert ("deck", ("store", 5)) in r.pending
    r.tooth = stored = ["STRIKE_IRONCLAD", "BASH", "DEFEND_IRONCLAD", "ANGER", "POMMEL_STRIKE"]
    stored = list(stored)
    for k in range(5):  # one card back per win, upgraded
        r.win("Monster")
        assert len(r.tooth) == 4 - k and len(r.deck) == 10 + k + 1 and is_upgraded(r.deck[-1])
    assert sorted(base_id(c) for c in r.deck[10:]) == sorted(stored)
    r.win("Monster"); assert len(r.deck) == 15 and r.tooth == []  # empty: nothing more


def test_pumpkin_candle():
    r = got("PUMPKIN_CANDLE"); assert r.relic_state["kindle"] == 5 and r.rest_options()[-1] == "KINDLE"
    assert "KINDLE" not in fresh().rest_options()

    def energy(run):
        c = SimCombat(rng=random.Random(0)); c.relics, c.relic_state = run.relics, run.relic_state
        c.fight("NIBBITS_WEAK", ["DEFEND_IRONCLAD"] * 10)
        return c.energy, c.max_energy
    assert energy(r) == (4, 4)
    for k in range(5):
        r.win("Monster")
    assert r.relic_state["kindle"] == 0 and energy(r) == (3, 3)
    r.rest("KINDLE"); assert r.relic_state["kindle"] == 5 and energy(r) == (4, 4)
    r.win("Monster"); assert r.relic_state["kindle"] == 4


def test_card_offers():
    # Hefty Tablet: 3 different Rares, no upgrade roll, plus Injury; Lead Paperweight: 2 colorless; Lost Coffer: cards then a potion.
    r = got("HEFTY_TABLET"); (k, o), = r.pending
    assert k == "cards" and len(o) == 3 and len(set(o)) == 3 and all(CARDS[c].rarity == "Rare" and not CARDS[c].colorless for c in o)
    r = got("LEAD_PAPERWEIGHT"); (k, o), = r.pending
    assert len(o) == 2 and o[0] != o[1] and all(CARDS[c].colorless for c in o)
    r = got("LOST_COFFER"); assert [k for k, _ in r.pending] == ["cards", "potion"] and len(r.pending[0][1]) == 3
    r = got("GLASS_EYE"); assert [k for k, _ in r.pending] == ["cards"] * 5
    assert [{CARDS[c].rarity for c in o} for _, o in r.pending] == [{"Common"}, {"Common"}, {"Uncommon"}, {"Uncommon"}, {"Rare"}]
    assert all(len(o) == 3 and len(set(o)) == 3 for _, o in r.pending)
    # GlassEye uses ForNonCombatWithUniformOdds (NoUpgradeRoll): never an upgraded card, in any seed or act.
    for seed in range(30):
        r = fresh(seed=seed); r.act = 2; r.obtain("GLASS_EYE", "test")
        assert not any(is_upgraded(c) for _, o in r.pending for c in o), seed
    r = got("SCROLL_BOXES"); assert r.pending == [("bundle", None)]
    b = r.bundle(); assert len(b) == 3 and len(set(b)) == 3 and r.deck[10:] == b
    assert [CARDS[c].rarity for c in b] == ["Common", "Common", "Uncommon"]
    # Dingy Rug: colorless cards join the offers (never at Common); Driftwood rerolls.
    r = fresh("DINGY_RUG"); n = sum(CARDS[c].colorless for _ in range(300) for c in r.offer())
    assert 30 < n < 300 and not any(CARDS[c].colorless and CARDS[c].rarity == "Common" for c in r.offer())
    assert not any(CARDS[c].colorless for _ in range(100) for c in fresh().offer())
    r = fresh("DRIFTWOOD"); assert len(r.reroll(elite=True)) == 3
    # Lasting Candy: the 2nd, 4th ... fight's offer has a 4th card, a Power.
    r = fresh("LASTING_CANDY")
    sizes = []
    for k in range(6):
        o = r.win("Monster"); sizes.append(len(o))
        if len(o) == 4:
            assert CARDS[o[3]].type == "Power" and base_id(o[3]) not in [base_id(c) for c in o[:3]]
    assert sizes == [3, 4, 3, 4, 3, 4]
    r = fresh("LASTING_CANDY", "DINGY_RUG"); o = r.win("Monster"); o = r.win("Monster"); assert len(o) == 4


def test_deck_prompts():
    for relic, prompt in (("PRECISE_SCISSORS", ("remove", 1)), ("EMPTY_CAGE", ("remove", 2)), ("PRECARIOUS_SHEARS", ("remove", 2)),
                          ("BIIIG_HUG", ("remove", 4)), ("POMANDER", ("upgrade", 1)), ("YUMMY_COOKIE", ("upgrade", 4)),
                          ("NEW_LEAF", ("transform", 1)), ("ASTROLABE", ("transform+", 3)), ("DOLLYS_MIRROR", ("clone", 1)),
                          ("PAELS_TOOTH", ("store", 5))):
        r = got(relic); assert r.pending == [("deck", prompt)], relic
        assert r.next_reward() == ("deck", prompt) and r.pending == []
    assert got("PRECARIOUS_SHEARS").shears_damage == 16 and got("EMPTY_CAGE").shears_damage == 0


def test_potion_cap():
    r = got("POTION_BELT", "PHIAL_HOLSTER")  # Belt 2 + Phial 1: 6 slots, Phial's 2 potions in the first open ones
    assert len(r.potions) == 6 and r.potions[:2] != [None] * 2 and r.potions.count(None) == 4
    r.obtain("ALCHEMICAL_COFFER", "t")  # +4 slots, a potion in each of them
    assert len(r.potions) == POTION_CAP == 10 and None not in r.potions[6:] and r.potions.count(None) == 4
    for i in range(10):
        r.potions[i] = r.potions[i] or "BLOCK_POTION"
    assert None not in r.potions and not r.procure("FIRE_POTION")  # all 10 filled, a potion from a reward has no slot
    try:
        r.gain_potion_slots(1); raise SystemExit("over the cap")
    except AssertionError:
        pass


def test_sozu_after_phial():
    r = fresh(); r.obtain("PHIAL_HOLSTER", "t")
    held = [p for p in r.potions if p]; assert len(held) == 2
    r.obtain("SOZU", "t")
    assert [p for p in r.potions if p] == held  # what was already held stays
    assert not r.procure("BLOCK_POTION") and r.pending == []
    r.pending.append(("potion", "BLOCK_POTION")); assert r.next_reward() is None  # a potion reward is dropped
    r.obtain("TINY_MAILBOX", "t"); r.enter(room_of(r, "RestSite")); r.rest("HEAL"); assert r.next_reward() is None
    r.obtain("ALCHEMICAL_COFFER", "t"); assert [p for p in r.potions if p] == held and len(r.potions) == 8
    r.obtain("LOST_COFFER", "t"); assert [k for k, _ in r.pending] == ["cards", "potion"]; r.next_reward(); assert r.next_reward() is None
    r.potions[2] = "ENTROPIC_BREW"; r.drink(2); assert [p for p in r.potions if p] == held  # Entropic Brew fills nothing
    r.shop = make_shop(random.Random(1), RarityOdds(), 0, RelicBags(random.Random(1))); r.gold = 999
    try:
        r.buy_potion(0); raise SystemExit("bought a potion under Sozu")
    except AssertionError:
        pass
    r.potion_drop = "FIRE_POTION"
    try:
        r.take_potion(0); raise SystemExit("took a potion under Sozu")
    except AssertionError:
        pass
    # and Sozu before Phial: the slots come, the potions don't
    r = fresh("SOZU"); r.obtain("PHIAL_HOLSTER", "t"); assert len(r.potions) == 4 and r.potions == [None] * 4


def test_touch_of_orobas():
    r = fresh(); r.hp = 10; r.win("Monster"); assert r.hp == 16
    r = fresh("TOUCH_OF_OROBAS"); r.hp = 10; r.win("Monster"); assert r.hp == 22


import hashlib
import zlib

from .relics import ANCIENTS, NEOW_CURSE, NEOW_PARTNER, ancient_options, neow_options

# the Act 1 map + encounter queue of seeds 0-9 as recorded by running 3f3d51b
SEED_SIGS = ['c1195da1f0ee', '6991bbd1184d', '3566211be227', '702e8ea28013', '0b5b3619f47a', '4c2fd15837d3', '8dad1ad65d90',
             '5b5f062c77df', '42eeae744971', 'e54917c83839']  # 2026-11-20 encounter tags


def test_neow_options():
    for seed in range(100):
        r = Run(random.Random(seed)); state = r.rng.getstate()
        o = neow_options(random.Random(seed), r)
        assert len(set(o)) == 3 and o[2] in NEOW_CURSE and "MASSIVE_SCROLL" not in o and r.ancient_opts == neow_options(
            r._ancient_rng("NEOW"), r)
        assert not set(NEOW_PARTNER.get(o[2], ())) & set(o) and not any(c in o[:2] for c in NEOW_CURSE)
        assert r.rng.getstate() == state
        assert Run(random.Random(seed)).ancient_opts == r.ancient_opts  # same seed, same options
    # Lava Rock / Small Capsule are in the pool unless the curse is Large Capsule: over many rngs, never offered with it
    seen = Counter()
    for k in range(3000):
        o = neow_options(random.Random(k), fresh())
        seen[o[2]] += 1
        if o[2] == "LARGE_CAPSULE":
            assert "LAVA_ROCK" not in o and "SMALL_CAPSULE" not in o
        else:
            seen["lava/small"] += "LAVA_ROCK" in o or "SMALL_CAPSULE" in o
    assert len(seen) == 11 and seen["lava/small"] > 100  # 10 curses + the counter


def test_seeds_unchanged():
    for seed in range(10):
        r = Run(random.Random(seed))
        m = sorted((n.row, n.col, n.type, tuple(c.col for c in n.children)) for n in r.map.grid.values())
        assert hashlib.md5(repr((m, r.normals, r.elites, r.boss)).encode()).hexdigest()[:12] == SEED_SIGS[seed], seed


def test_act2_ancient_odds():
    n = Counter()
    for seed in range(10000):
        r = Run(random.Random(seed)); r.next_act(); n[r.ancient] += 1
        assert len(r.ancient_opts) == 3 and r.ancient_opts == ancient_options(r.ancient, r._ancient_rng(r.ancient), r)
    assert abs(n["DARV"] / 100 - 12.5) < 1.5, n
    for a in ("OROBAS", "PAEL", "TEZCATARA"):
        assert abs(n[a] / 100 - 29.17) < 2, n


def opts(ancient, run, k=300):
    """The union of the options over k rngs."""
    return set(o for s in range(k) for o in ancient_options(ancient, random.Random(s), run))


def test_ancient_deck_options():
    r = fresh(); r.act = 1
    assert "ARCHAIC_TOOTH" in opts("OROBAS", r) and "TOUCH_OF_OROBAS" in opts("OROBAS", r)
    r.deck.remove("BASH"); assert "ARCHAIC_TOOTH" not in opts("OROBAS", r)
    assert {"PRISMATIC_GEM", "SEA_GLASS"} <= opts("OROBAS", r)
    r = fresh(); assert "PAELS_TOOTH" in opts("PAEL", r) and "PAELS_LEGION" in opts("PAEL", r) and "PAELS_CLAW" in opts("PAEL", r)
    r.deck = ["STRIKE_IRONCLAD"] * 4
    assert "PAELS_TOOTH" not in opts("PAEL", r) and "PAELS_CLAW" not in opts("PAEL", r)
    r.deck = ["STRIKE_IRONCLAD"] * 3 + ["GREED", "CURSE_OF_THE_BELL"]  # Eternal cards aren't removable: 3 removable
    assert "PAELS_TOOTH" not in opts("PAEL", r)
    r.deck += ["STRIKE_IRONCLAD"] * 2; assert "PAELS_TOOTH" in opts("PAEL", r)
    r.relics.add("PAELS_LEGION"); assert "PAELS_LEGION" not in opts("PAEL", r)
    r = fresh(); assert "NUTRITIOUS_SOUP" in opts("TEZCATARA", r)
    r.deck = [c for c in r.deck if c != "STRIKE_IRONCLAD"]; assert "NUTRITIOUS_SOUP" not in opts("TEZCATARA", r)
    r = fresh(); r.act = 1
    o = opts("DARV", r)
    assert {"ECTOPLASM", "SOZU", "DUSTY_TOME", "ASTROLABE"} <= o and {"PHILOSOPHERS_STONE", "VELVET_CHOKER"} <= o  # 2026-11-20 patch: Act 2 too
    assert all(len(set(ancient_options("DARV", random.Random(s), r))) == 3 for s in range(200))


def test_neows_sacrifice():
    # the Guilty curse is modeled (gone after 5 combats), Ambergris is not
    r = Run(random.Random(0)); n = len(r.deck)
    r.obtain("NEOWS_SACRIFICE", "t"); assert r.deck.count("GUILTY") == 1 and len(r.deck) == n + 1


test_neows_sacrifice()


def test_choose_ancient():
    r = Run(random.Random(3)); o = r.ancient_opts
    r.choose_ancient(0); assert o[0] in r.relics and r.ancient is None
    r = Run(random.Random(3)); r.choose_ancient(2); assert o[2] in r.relics


def drain(r):
    """Answer every queued prompt the way a policy would (first choice, skip cards, take potions)."""
    while (nxt := r.next_reward()):
        if nxt[0] == "deck":
            while r.deck_prompt:
                r.deck_pick(r.deck_choices()[0])
        elif nxt[0] == "potion":
            r.take_potion(r.potions.index(None) if None in r.potions else 0)
    assert r.pending == [] and r.deck_prompt is None


def test_deck_prompt_shortfalls():
    # Precarious Shears with 1 removable card: takes it, ends, the damage still lands
    r = fresh(); r.deck = ["STRIKE_IRONCLAD", "GREED", "CURSE_OF_THE_BELL"]; r.obtain("PRECARIOUS_SHEARS", "t"); hp = r.hp
    assert r.next_reward() == ("deck", ("remove", 2)) and r.deck_choices() == ["STRIKE_IRONCLAD"]
    r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt is None and r.deck == ["GREED", "CURSE_OF_THE_BELL"]
    assert r.hp == hp - 16 and r.shears_damage == 0 and r.next_reward() is None
    # Empty Cage with 1 removable card
    r = fresh(); r.deck = ["BASH", "GREED"]; r.obtain("EMPTY_CAGE", "t"); r.next_reward(); r.deck_pick("BASH")
    assert r.deck_prompt is None and r.deck == ["GREED"]
    # nothing qualifies at all: the prompt never opens
    r = fresh(); r.deck = ["GREED"]; r.obtain("BIIIG_HUG", "t"); assert r.next_reward() is None and r.deck_prompt is None
    # Pael's Tooth with 2 upgradable cards: stores both, then closes (an already-upgraded copy doesn't qualify)
    r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD+", "GREED"]; r.obtain("PAELS_TOOTH", "t"); r.next_reward()
    assert r.deck_choices() == ["BASH", "STRIKE_IRONCLAD"]
    r.deck_pick("BASH"); assert r.deck_prompt == ("store", 4); r.deck_pick("STRIKE_IRONCLAD")
    assert r.deck_prompt is None and r.tooth == ["BASH", "STRIKE_IRONCLAD"] and r.deck == ["DEFEND_IRONCLAD+", "GREED"]
    # Yummy Cookie with 2 upgradable cards
    r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD+"]; r.obtain("YUMMY_COOKIE", "t"); r.next_reward()
    r.deck_pick("BASH"); r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt is None and r.deck == ["BASH+", "STRIKE_IRONCLAD+", "DEFEND_IRONCLAD+"]
    # Astrolabe with 2 cards: both transformed (upgraded), none twice
    r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD"]; r.obtain("ASTROLABE", "t"); r.next_reward()
    r.deck_pick("BASH"); assert r.deck_prompt == ("transform+", 2) and r.deck_choices() == ["STRIKE_IRONCLAD"]
    r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt is None and all(c.endswith("+") for c in r.deck) and "BASH" not in r.deck
    # Eternal curses are never offered by remove, store, transform or upgrade; clone takes the rest
    for relic in ("BIIIG_HUG", "ASTROLABE", "NEW_LEAF", "PAELS_TOOTH", "DOLLYS_MIRROR", "POMANDER"):
        r = fresh(); r.deck += ["GREED", "CURSE_OF_THE_BELL"]; r.obtain(relic, "t"); r.next_reward()
        assert not {"GREED", "CURSE_OF_THE_BELL"} & set(r.deck_choices()), relic
    r = fresh(); r.deck = ["BASH"]; r.obtain("DOLLYS_MIRROR", "t"); r.next_reward(); r.deck_pick("BASH")
    assert r.deck == ["BASH", "BASH"] and r.deck_prompt is None
    r = fresh(); r.deck = ["BASH+", "BASH"]; r.obtain("BIIIG_HUG", "t"); r.next_reward(); assert r.deck_choices() == ["BASH"]
    r.deck_pick("BASH"); r.deck_pick("BASH"); assert r.deck == [] and r.deck_prompt is None  # a plain copy goes first


def test_next_reward_bundle():
    r = got("SCROLL_BOXES"); n = len(r.deck); assert r.pending == [("bundle", None)]
    assert r.next_reward() is None and len(r.deck) == n + 3 and r.pending == []


def test_neows_bones():
    hit = 0
    for seed in range(60):
        r = Run(random.Random(seed)); r.obtain("NEOWS_BONES", "t"); n_curses = sum(base_id(c) in CURSE_POOL for c in r.deck)
        assert n_curses >= 1  # the final random curse
        picks = [x for x, _ in r.relic_log[1:] if x != "NEOWS_BONES"]
        assert len(r.relics - {"NEOWS_BONES"}) >= 2 and "NEOWS_BONES" not in picks
        hit += any(p == "deck" for p, _ in r.pending)
        drain(r)  # every prompt resolves
    assert hit > 5
    r = Run(random.Random(0)); r.relics |= set(NEOW_CURSE) - {"NEOWS_BONES"}
    r.relics |= {"POMANDER", "STONE_HUMIDIFIER", "NUTRITIOUS_OYSTER", "NEOWS_TALISMAN", "LAVA_ROCK", "SMALL_CAPSULE"}
    r.obtain("NEOWS_BONES", "t"); assert len(r.relic_log) == 3  # only relics it doesn't hold: 7 left, never a repeat
    assert len({x for x, _ in r.relic_log}) == 3


def test_transform_skips_changed_copies():
    # deck [A, B, X]: A transforms into X (forced), then picking X must hit index 2, not the new X at index 0
    r = fresh(); r.deck = ["BASH", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD"]; r.obtain("ASTROLABE", "t"); r.next_reward()
    r.rng.choice = lambda pool: "STRIKE_IRONCLAD"
    r.deck_pick("BASH"); assert r.deck == ["STRIKE_IRONCLAD+", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD"]
    r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt == ("transform+", 1) and r.deck[0] == "STRIKE_IRONCLAD+" and r.deck[2] == "STRIKE_IRONCLAD+"
    assert r.deck_choices() == ["DEFEND_IRONCLAD"]
    # plain transform: result equals the second card
    r = fresh(); r.deck = ["BASH", "STRIKE_IRONCLAD"]; r.pending.append(("deck", ("transform", 2))); r.next_reward()
    results = iter(["STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]); r.rng.choice = lambda pool: next(results)
    r.deck_pick("BASH"); r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt is None and r.deck == ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]
    # upgrade / store / clone never revisit a changed slot: upgraded and stored copies leave the plain pool, a clone is one pick
    r = fresh(); r.deck = ["BASH", "BASH"]; r.pending.append(("deck", ("upgrade", 2))); r.next_reward()
    r.deck_pick("BASH"); r.deck_pick("BASH"); assert r.deck == ["BASH+", "BASH+"]
    r = fresh(); r.deck = ["BASH", "BASH+"]; r.pending.append(("deck", ("store", 2))); r.next_reward()
    r.deck_pick("BASH"); assert r.deck == ["BASH+"] and r.deck_prompt is None and r.tooth == ["BASH"]


def test_enchant_relics():
    """Plan 2026-11-28-enchantments Task 3: Models.Relics/<Name>.cs AfterObtained / reward hooks, CloneRestSiteOption."""
    from sim.cards import enchantment
    from sim.engine import SimCombat
    from sim.relics import INERT_RELICS
    new = {"GNARLED_HAMMER", "KIFUDA", "PUNCH_DAGGER", "ROYAL_STAMP", "WING_CHARM", "MYSTIC_LIGHTER", "PAELS_CLAW",
           "PAELS_GROWTH", "ELECTRIC_SHRYMP", "NUTRITIOUS_SOUP"}
    assert not new & INERT_RELICS and len(INERT_RELICS) == 10
    r = got("GNARLED_HAMMER"); assert r.next_reward() == ("deck", ("enchant", 3))
    assert r.enchant_offer == ("SHARP", 3) and r.enchant_min == 0 and set(r.deck_choices()) == {"STRIKE_IRONCLAD", "BASH"}
    r.deck_pick("BASH"); r.deck_done()
    assert r.deck_prompt is None and [enchantment(c) for c in r.deck if c == "BASH"] == [("SHARP", 3)]
    r = got("KIFUDA"); r.next_reward(); assert r.enchant_offer == ("ADROIT", 3) and r.enchant_min == 0
    for _ in range(3):
        r.deck_pick("DEFEND_IRONCLAD")
    assert r.deck_prompt is None and sum(enchantment(c) == ("ADROIT", 3) for c in r.deck) == 3  # a plain copy each time
    r = got("PUNCH_DAGGER"); r.next_reward(); assert r.enchant_offer == ("MOMENTUM", 5) and r.enchant_min == 1
    r.deck_pick("STRIKE_IRONCLAD"); assert r.deck_prompt is None
    r.upgrade_card("STRIKE_IRONCLAD")  # Smith keeps the enchantment, whichever copy it takes
    assert sum(enchantment(c) == ("MOMENTUM", 5) for c in r.deck) == 1
    r = got("ROYAL_STAMP"); r.next_reward(); assert r.enchant_offer == ("ROYALLY_APPROVED", 1)
    assert set(r.deck_choices()) == {"STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"}
    r = got("ELECTRIC_SHRYMP"); r.next_reward(); assert r.enchant_offer == ("IMBUED", 1) and set(r.deck_choices()) == {"DEFEND_IRONCLAD"}
    r = got("PAELS_CLAW"); assert all(enchantment(c) == ("GOOPY", 1) for c in r.deck if c == "DEFEND_IRONCLAD")
    r = got("NUTRITIOUS_SOUP"); assert all(enchantment(c) == ("TEZCATARAS_EMBER", 1) for c in r.deck if c == "STRIKE_IRONCLAD")
    r.obtain("PRECISE_SCISSORS", "t"); r.next_reward(); assert "STRIKE_IRONCLAD" not in r.deck_choices()  # Eternal now
    r = got("PAELS_GROWTH"); r.next_reward(); assert r.enchant_offer == ("CLONE", 4); r.deck_pick("BASH")
    assert "CLONE" in r.rest_options()
    n = len(r.deck); r.rest("CLONE"); assert len(r.deck) == n + 1 and sum(enchantment(c) == ("CLONE", 4) for c in r.deck) == 2
    r = got(); r.deck = ["DEFEND_IRONCLAD"] * 4; r.obtain("PUNCH_DAGGER", "t")
    assert r.next_reward() is None and r.deck_prompt is None and "PUNCH_DAGGER" in r.relics  # nothing eligible: no prompt
    r = got("WING_CHARM"); assert sum(enchantment(c) == ("SWIFT", 1) for c in r.offer()) == 1
    r = got("SILKEN_TRESS"); assert all(enchantment(c) == ("GLAM", 1) for c in r.offer())
    assert all(enchantment(c) is None for c in r.offer())  # the first card reward only
    # Final review 2: Dolly's Mirror's copy of an enchanted card is a card of its own (Goopy's growth reaches one deck card).
    r = got("PAELS_CLAW", "DOLLYS_MIRROR"); r.next_reward(); r.deck_pick("DEFEND_IRONCLAD")
    goopy = [c for c in r.deck if enchantment(c)]
    assert len(goopy) == 5 and len({id(c) for c in goopy}) == 5 and enchantment(goopy[-1]) == ("GOOPY", 1)
    # Goopy's growth reaches the run's deck card (Goopy.AfterCardPlayed: DeckVersion.Enchantment.Amount++), fight after fight.
    r = got("PAELS_CLAW"); d0 = next(c for c in r.deck if c == "DEFEND_IRONCLAD")
    for want in (2, 3):
        c = SimCombat(rng=random.Random(0)); c.fight("MAWLER_NORMAL", r.deck)
        g = next(x for x in c.draw_pile + c.hand if getattr(x, "src", None) is d0)
        c.hand, c.energy = [g], 3; c.play_card(0)
        assert enchantment(d0) == ("GOOPY", want), enchantment(d0)


for _t in (test_relic_coverage, test_max_hp_and_gold, test_card_adds, test_transform, test_bag_relics, test_lava_rock,
           test_silver_crucible, test_fishing_rod, test_paels_tooth, test_pumpkin_candle, test_card_offers, test_deck_prompts,
           test_potion_cap, test_sozu_after_phial, test_touch_of_orobas, test_neow_options, test_seeds_unchanged,
           test_act2_ancient_odds, test_ancient_deck_options, test_choose_ancient, test_deck_prompt_shortfalls,
           test_next_reward_bundle, test_neows_bones, test_transform_skips_changed_copies, test_enchant_relics):
    _t()
print("plan 2c task 4 checks ok")
from sim.act import TAGS  # noqa: E402
# 2026-11-20 tags: SlitheringStranglerNormal {Jaxfruit, Slimes}; SnappingJaxfruitNormal {Mushroom, Jaxfruit}.
assert TAGS["SLITHERING_STRANGLER_NORMAL"] == {"Jaxfruit", "Slimes"}
assert TAGS["SNAPPING_JAXFRUIT_NORMAL"] == {"Mushroom", "Jaxfruit"}
print("patch re-sync tag checks ok")
# Act 1 events plan, Task 1: Chosen Cheese +1 max HP after each won fight; the teas' counters start on obtain.
r = got("CHOSEN_CHEESE"); m = r.max_hp; r.win("Monster"); r.win("Monster")
assert r.max_hp == m + 2, (m, r.max_hp)
r = got("BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY")
assert (r.relic_state["bone_tea"], r.relic_state["ember_tea"], r.relic_state["tea_of_discourtesy"]) == (1, 5, 1)
from sim.relics import RELICS as _R2, relic_rarity as _rr2  # noqa: E402
assert all(x in _R2 for x in ("BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY", "CHOSEN_CHEESE"))
print("event relic checks ok")



# --- Act 1 events plan, Task 2: Option descriptions and 11 events built from existing pieces ---
from sim.act import Run as _Run  # noqa: E402
from sim.cards import CARDS as _CD, enchanted as _ench  # noqa: E402
from sim.events import EVENT_ALLOWED as _EA, MODELED_EVENTS as _ME  # noqa: E402
from sim.potions import POTION_POOL as _PP  # noqa: E402

_TEZ = _ench("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1)  # Eternal


def _ev(name, seed=7, **kw):
    r = _Run(random.Random(seed))
    for k, v in kw.items():
        setattr(r, k, v)
    r.start_event(name)
    assert r.event == name
    return r


def _drain(r, want=None):
    """Answer every queued reward: each deck prompt takes `want` if it can, else its first choice; potions are skipped."""
    while (rew := r.next_reward()) is not None:
        if rew[0] == "deck":
            while r.deck_prompt:
                ch = r.deck_choices()
                r.deck_pick(want if want in ch else ch[0])
        elif rew[0] == "potion":
            r.potion_drop = None


# Aroma of Chaos: transform 1, or upgrade 1.
r = _ev("AROMA_OF_CHAOS")
r.choose_event(0)
assert r.event is None and r.next_reward() == ("deck", ("transform", 1))
r = _ev("AROMA_OF_CHAOS")
r.choose_event(1)
assert r.next_reward() == ("deck", ("upgrade", 1))
r = _ev("AROMA_OF_CHAOS", deck=[_TEZ] * 5)  # Review Focus 1: nothing transformable, so Let Go's prompt never opens
r.choose_event(0)
assert r.event is None and r.next_reward() is None and r.deck == [_TEZ] * 5

# Luminous Choir: the cost is 149 - [0, 49]; remove 2 then Spore Mind, or pay for a bag relic.
assert {-_ev("LUMINOUS_CHOIR", s, gold=200).event_opts[1].gold for s in range(400)} == set(range(100, 150))
r = _ev("LUMINOUS_CHOIR", gold=200)
n = len(r.deck)
r.choose_event(0)
assert r.next_reward() == ("deck", ("remove", 2)) and "SPORE_MIND" not in r.deck
r.deck_pick("STRIKE_IRONCLAD")
r.deck_pick("STRIKE_IRONCLAD")
assert r.deck_prompt is None and r.next_reward() is None and r.deck[-1] == "SPORE_MIND" and len(r.deck) == n - 1
r = _ev("LUMINOUS_CHOIR", gold=200)
cost, k = -r.event_opts[1].gold, len(r.relics)
r.choose_event(1)
assert r.gold == 200 - cost and len(r.relics) == k + 1 and r.relic_log[-1][1] == "event" and r.event_opts[1].relic == "BAG"
r = _ev("LUMINOUS_CHOIR", gold=99)
assert r.event_opts[0].available and not r.event_opts[1].available

# Morphic Grove: lose all gold and transform 2, or +5 max HP; IsAllowed counts transformable cards.
r = _ev("MORPHIC_GROVE", gold=120)
r.choose_event(0)
assert r.gold == 0 and r.next_reward() == ("deck", ("transform", 2))
r = _ev("MORPHIC_GROVE", gold=120)
m = r.max_hp
r.choose_event(1)
assert r.max_hp == m + 5 and r.gold == 120
r = _Run(random.Random(7))
r.gold, r.deck = 200, [_TEZ, _TEZ, "BASH"]
assert not _EA["MORPHIC_GROVE"](r)
r.deck.append("DEFEND_IRONCLAD")
assert _EA["MORPHIC_GROVE"](r)

# Sapphire Seed: heal 9 then upgrade 1, or Sown 1.
r = _ev("SAPPHIRE_SEED", hp=40)
r.choose_event(0)
assert r.hp == 49 and r.next_reward() == ("deck", ("upgrade", 1))
r = _ev("SAPPHIRE_SEED")
r.choose_event(1)
assert r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("SOWN", 1)

# Unrest Site: heal to full and Poor Sleep, or 8 max HP for a bag relic.
r = _ev("UNREST_SITE", hp=30)
r.choose_event(0)
assert r.hp == r.max_hp and r.deck[-1] == "POOR_SLEEP"
r = _ev("UNREST_SITE", hp=30)
k = len(r.relics)
r.choose_event(1)
assert r.event_opts[1].max_hp == -8 and len(r.relics) == k + 1

# Wellspring: one potion from the Ironclad + shared pools, or remove 1 then Guilty.
r = _ev("WELLSPRING")
r.choose_event(0)
assert len(r.pending) == 1 and r.pending[0][0] == "potion" and r.pending[0][1] in {p for ps in _PP.values() for p in ps}
r = _ev("WELLSPRING")
r.choose_event(1)
assert r.next_reward() == ("deck", ("remove", 1)) and "GUILTY" not in r.deck
r.deck_pick("STRIKE_IRONCLAD")
assert r.next_reward() is None and r.deck[-1] == "GUILTY"

# Whispering Hollow: pay 35 +- 9 for 2 potions, or transform 1 and 9 HP.
assert {-_ev("WHISPERING_HOLLOW", s, gold=100).event_opts[0].gold for s in range(400)} == set(range(26, 45))
r = _ev("WHISPERING_HOLLOW", gold=100)
cost = -r.event_opts[0].gold
r.choose_event(0)
assert r.gold == 100 - cost and [k for k, _ in r.pending] == ["potion", "potion"]
r = _ev("WHISPERING_HOLLOW", gold=100, hp=40)
r.choose_event(1)
assert r.next_reward() == ("deck", ("transform", 1))
r.deck_pick("STRIKE_IRONCLAD")
assert r.hp == 31 and r.deck_prompt is None

# Wood Carvings: a Basic card becomes Peck or Toric Toughness; Snake is Slither 1, locked if nothing can take it.
for opt, card in ((0, "PECK"), (2, "TORIC_TOUGHNESS")):
    r = _ev("WOOD_CARVINGS", deck=["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH", "ANGER", _TEZ])
    r.choose_event(opt)
    assert r.next_reward() == ("deck", ("transform", 1))
    assert sorted(r.deck_choices()) == ["BASH", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD"], r.deck_choices()
    r.deck_pick("BASH")
    assert r.deck == ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", card, "ANGER", _TEZ] and r.deck_prompt is None, r.deck
r = _ev("WOOD_CARVINGS")
r.choose_event(1)
assert r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("SLITHER", 1)
r = _ev("WOOD_CARVINGS", deck=["POOR_SLEEP", "CLUMSY"])
assert [o.available for o in r.event_opts] == [True, False, True]
r = _Run(random.Random(7))
r.deck = [_TEZ, _TEZ, "ANGER"]
assert not _EA["WOOD_CARVINGS"](r)
r.deck.append("DEFEND_IRONCLAD")
assert _EA["WOOD_CARVINGS"](r)

# Self Help Book: Sharp 2 on an Attack, Nimble 2 on a Skill, Swift 2 on a Power; with none eligible only "leave".
r = _ev("SELF_HELP_BOOK")
assert [(o.enchant, o.enchant_amount, o.available) for o in r.event_opts] == [("SHARP", 2, True), ("NIMBLE", 2, True), ("SWIFT", 2, False)]
r.choose_event(1)
assert r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("NIMBLE", 2)
assert r.deck_choices() and all(_CD[c].type == "Skill" for c in r.deck_choices()), r.deck_choices()
r = _ev("SELF_HELP_BOOK")
r.choose_event(0)
r.next_reward()
assert all(_CD[c].type == "Attack" for c in r.deck_choices())
r = _ev("SELF_HELP_BOOK", deck=["POOR_SLEEP"])
assert len(r.event_opts) == 1 and r.event_opts[0].available and r.event_opts[0].prompt is None
r.choose_event(0)
assert r.event is None and r.next_reward() is None and r.deck == ["POOR_SLEEP"]

# Tea Master: Bone Tea 50, Ember Tea 150, Tea of Discourtesy free; unaffordable ones are locked.
r = _ev("TEA_MASTER", gold=160)
assert [(o.available, o.gold, o.relic) for o in r.event_opts] == [
    (True, -50, "BONE_TEA"), (True, -150, "EMBER_TEA"), (True, 0, "TEA_OF_DISCOURTESY")]
r.choose_event(1)
assert r.gold == 10 and "EMBER_TEA" in r.relics and r.relic_state["ember_tea"] == 5
assert [o.available for o in _ev("TEA_MASTER", gold=100).event_opts] == [True, False, True]
assert [o.available for o in _ev("TEA_MASTER", gold=40).event_opts] == [False, False, True]

# This or That: 6 HP for [41, 68] gold, or a bag relic and Clumsy.
assert {_ev("THIS_OR_THAT", s).event_opts[0].gold for s in range(600)} == set(range(41, 69))
r = _ev("THIS_OR_THAT", hp=40, gold=0)
g = r.event_opts[0].gold
r.choose_event(0)
assert r.hp == 34 and r.gold == g
r = _ev("THIS_OR_THAT")
k = len(r.relics)
r.choose_event(1)
assert len(r.relics) == k + 1 and r.deck[-1] == "CLUMSY"

# Every new event: each available Option says what choose_event then does.
for name in ("AROMA_OF_CHAOS", "LUMINOUS_CHOIR", "MORPHIC_GROVE", "SAPPHIRE_SEED", "UNREST_SITE", "WELLSPRING",
             "WHISPERING_HOLLOW", "WOOD_CARVINGS", "SELF_HELP_BOOK", "TEA_MASTER", "THIS_OR_THAT"):
    for s in range(6):
        for i, o in enumerate(_ev(name, s, gold=200, hp=40).event_opts):
            if not o.available:
                continue
            r = _ev(name, s, gold=200, hp=40)
            m, relics, n = r.max_hp, set(r.relics), len(r.deck)
            r.choose_event(i)
            assert r.gold == 200 + int(o.gold), (name, i, r.gold, o)
            if o.relic == "BAG":
                assert len(r.relics) == len(relics) + 1, (name, i)
            else:
                assert r.relics == relics | ({o.relic} if o.relic else set()), (name, i)
                assert r.max_hp == m + o.max_hp and r.hp == min(r.max_hp, 40 - o.hp_loss + o.heal + max(o.max_hp, 0)), (name, i, r.hp, o)
            assert sum(k == "potion" for k, _ in r.pending) == o.potions, (name, i)
            first = r.next_reward() if o.prompt else None
            if o.prompt:
                assert first == ("deck", (o.prompt, o.prompt_n)), (name, i, first)
                assert r.enchant_offer == ((o.enchant, o.enchant_amount) if o.enchant else None), (name, i)
                while r.deck_prompt:
                    r.deck_pick(r.deck_choices()[0])
            _drain(r)
            if o.card:
                assert o.card in r.deck, (name, i, o.card)
print("act 1 events task 2 ok")


# --- Act 1 events plan, Task 3: Tablet of Truth, card grids, Future of Potions, Dense Vegetation, Act 2 ---
from sim.engine import encounter_roster as _roster  # noqa: E402
from sim.cards import UPGRADABLE as _UPG, base_id as _bid  # noqa: E402
from sim.engine import SimCombat as _SC  # noqa: E402
from sim.events import HIVE_EVENT_ALLOWED as _HEA, Option as _Opt  # noqa: E402

_up = lambda r: sum(c.endswith("+") for c in r.deck)  # noqa: E731

# Tablet of Truth: Decipher costs 3, 6, 12, 24, then max HP - 1; one random upgrade each, the 5th upgrades all.
r = _ev("TABLET_OF_TRUTH")
assert r.max_hp == 80 and [(o.max_hp, o.prompt, o.kills, o.heal) for o in r.event_opts] == [(-3, "random_upgrade", False, 0), (0, None, False, 20)]
costs = []
for k in range(5):
    m, before = r.max_hp, _up(r)
    costs.append(-r.event_opts[0].max_hp)
    r.choose_event(0)
    assert r.max_hp == m - costs[-1]
    if k < 4:
        assert _up(r) == before + 1 and r.event == "TABLET_OF_TRUTH" and r.tablet_page == k + 1, (k, r.event)
        assert len(r.event_opts) == 2 and r.event_opts[1] == _Opt() and r.tablet_cost == -r.event_opts[0].max_hp
assert costs == [3, 6, 12, 24, 34] and r.event is None and not any(c in _UPG for c in r.deck), r.deck
r = _ev("TABLET_OF_TRUTH")
r.choose_event(0)
r.choose_event(0)
r.choose_event(0)
r.choose_event(0)
assert r.event_opts[0].prompt == "upgrade_all"
r = _ev("TABLET_OF_TRUTH")
r.choose_event(0)
r.choose_event(1)  # Give Up
assert r.event is None and r.max_hp == 77
r = _ev("TABLET_OF_TRUTH", hp=50)
r.choose_event(1)  # Smash
assert r.event is None and r.hp == 70
r = _ev("TABLET_OF_TRUTH", max_hp=3, hp=3)  # Review Focus 2: max HP <= the cost kills
assert r.event_opts[0].kills
r.choose_event(0)
assert (r.hp, r.max_hp) == (0, 1)
r = _ev("TABLET_OF_TRUTH", max_hp=10, hp=10)
r.choose_event(0)
r.choose_event(0)
assert r.max_hp == 1 and r.event_opts[0].kills and r.tablet_cost == 12
r.choose_event(0)
assert (r.hp, r.max_hp) == (0, 1)

# Brain Leech: pick 1 of a 5-card grid (must take one), or 5 HP for a colorless 3-card reward.
r = _ev("BRAIN_LEECH")
r.choose_event(0)
kind, (cards, picks, least) = r.next_reward()
assert kind == "grid" and len(cards) == 5 and (picks, least) == (1, 1) and r.grid == cards and (r.grid_picks, r.grid_min) == (1, 1)
n, pick = len(r.deck), cards[2]
r.grid_pick(pick)
assert r.grid is None and r.deck[-1] == pick and len(r.deck) == n + 1 and r.next_reward() is None
r = _ev("BRAIN_LEECH", hp=40)
r.choose_event(1)
kind, cards = r.next_reward()
assert r.hp == 35 and kind == "cards" and len(cards) == 3 and all(_CD[c].colorless for c in cards), cards

# Room Full of Cheese: pick 2 of 8 Commons (both required), or 14 HP for Chosen Cheese.
r = _ev("ROOM_FULL_OF_CHEESE")
r.choose_event(0)
kind, (cards, picks, least) = r.next_reward()
assert kind == "grid" and len(set(cards)) == 8 and (picks, least) == (2, 2) and all(_CD[_bid(c)].rarity == "Common" for c in cards)
r.grid_pick(cards[0])
assert r.grid == cards[1:] and r.grid_picks == 1
try:
    r.grid_done()
    raise RuntimeError("closed a grid short of its minimum")
except AssertionError:
    pass
r.grid_pick(cards[1])
assert r.grid is None and r.deck[-2:] == cards[:2]
r = _ev("ROOM_FULL_OF_CHEESE", hp=40)
r.choose_event(1)
assert r.hp == 26 and "CHOSEN_CHEESE" in r.relics and r.relic_state.get("bone_tea") is None

# The Future of Potions: one option per held potion (up to 3) for 3 upgraded cards of its rarity and a rolled type.
com, unc, rare = _PP["COMMON"][0], _PP["UNCOMMON"][0], _PP["RARE"][0]
types = {"COMMON": set(), "RARE": set()}
for s in range(200):
    r = _ev("THE_FUTURE_OF_POTIONS", s, potions=[com, None, rare])
    o1, o2 = r.event_opts
    assert (o1.trade_slot, o1.reward_rarity, o2.trade_slot, o2.reward_rarity) == (0, "COMMON", 2, "RARE")
    assert o1.reward_cards == 3 and o1.reward_picks == 1 and o1.upgraded
    types["COMMON"].add(o1.reward_type)
    types["RARE"].add(o2.reward_type)
assert types == {"COMMON": {"Attack", "Skill"}, "RARE": {"Attack", "Skill", "Power"}}, types
r = _ev("THE_FUTURE_OF_POTIONS", potions=[com, None, rare])
t = r.event_opts[1].reward_type
r.choose_event(1)
kind, cards = r.next_reward()
assert r.potions == [com, None, None] and kind == "cards" and len(cards) == 3
assert all(c.endswith("+") and _CD[_bid(c)].rarity == "Rare" and _CD[_bid(c)].type == t for c in cards), (t, cards)
r = _ev("THE_FUTURE_OF_POTIONS", potions=[com, unc, rare, com, unc])
assert [o.trade_slot for o in r.event_opts] == [0, 1, 2]

# Dense Vegetation: 8 HP then [61, 99] gold, or a rest-site heal and a fight with 4 unstunned Wrigglers.
assert {_ev("DENSE_VEGETATION", s).event_opts[0].gold for s in range(600)} == set(range(61, 100))
r = _ev("DENSE_VEGETATION", hp=40, gold=0)
g = r.event_opts[0].gold
r.choose_event(0)
assert (r.hp, r.gold) == (32, g)
r = _ev("DENSE_VEGETATION", hp=40)
assert r.rest_heal_amount() == 24 and r.event_opts[1].heal == 24 and r.event_opts[1].fight
r.choose_event(1)
assert r.hp == 64 and r.event is None and r.pending[-1] == ("fight", "DENSE_VEGETATION_EVENT")
assert _roster("DENSE_VEGETATION_EVENT", random.Random(1)) == ["WRIGGLER:NASTY_BITE_MOVE", "WRIGGLER:WRIGGLE_MOVE"] * 2
c = _SC(rng=random.Random(2))
c.fight("DENSE_VEGETATION_EVENT", ["STRIKE_IRONCLAD"] * 10)
assert [e.move for e in c.enemies] == ["NASTY_BITE_MOVE", "WRIGGLE_MOVE"] * 2, [e.move for e in c.enemies]

# Review Focus 3: the 6 shared events play in Act 2; Tea Master is allowed there. Their cards never roll an upgrade in either act
# (ForNonCombatWith*Odds set NoUpgradeRoll): Brain Leech's grid and Rip's reward, Room Full of Cheese's grid.
SHARED = ("BRAIN_LEECH", "ROOM_FULL_OF_CHEESE", "SELF_HELP_BOOK", "TEA_MASTER", "THE_FUTURE_OF_POTIONS", "THIS_OR_THAT")
assert set(SHARED) <= set(_HEA) and set(SHARED) <= set(_ME[:21]) and _ME[:5] == (
    "BYRDONIS_NEST", "JUNGLE_MAZE_ADVENTURE", "SLIPPERY_BRIDGE", "SUNKEN_STATUE", "THE_LEGENDS_WERE_TRUE")
ups = {0: 0, 1: 0}
for s in range(40):
    for act in (0, 1):
        r = _Run(random.Random(s))
        if act:
            r.next_act()
        r.gold, r.potions = 200, [com, unc, rare]
        assert _HEA["TEA_MASTER"](r) or not act
        for name in SHARED:
            r.start_event(name)
            assert r.event == name
        for name, opt in (("BRAIN_LEECH", 0), ("BRAIN_LEECH", 1), ("ROOM_FULL_OF_CHEESE", 0)):
            r.hp = 40
            r.start_event(name)
            r.choose_event(opt)
            kind, what = r.next_reward()
            ups[act] += sum(c.endswith("+") for c in (what[0] if kind == "grid" else what))
            r.grid, r.pending = None, []
assert ups == {0: 0, 1: 0}, ups
r = _ev("WHISPERING_HOLLOW", gold=10)  # PlayerCmd.LoseGold floors at 0 (event practice can pay more than is held)
r.choose_event(0)
assert r.gold == 0
r = _ev("DENSE_VEGETATION", hp=40)  # its Rest is a rest-site heal: Tiny Mailbox's 2 potions come with it
r.relics.add("TINY_MAILBOX")
r.choose_event(1)
assert [k for k, _ in r.pending] == ["potion", "potion", "fight"], r.pending
print("act 1 events task 3 ok")


# --- Act 2 events plan, Task 2: Option fields and 10 single-page events ---
from sim.cards import COMMONS as _CO2, RARES as _RA2, UNCOMMONS as _UN2, enchantment as _enc2  # noqa: E402
from sim.events import ACT1_EVENTS as _A1E, EVENT_OPTIONS as _EO2  # noqa: E402

NEW2 = ("AMALGAMATOR", "INFESTED_AUTOMATON", "LOST_WISP", "RANWID_THE_ELDER", "RELIC_TRADER", "BUGSLAYER", "SPIRIT_GRAFTER",
        "ZEN_WEAVER", "FIELD_OF_MAN_SIZED_HOLES", "SYMBIOTE")
assert _A1E == _ME[:21] and _EO2 == 4 and set(NEW2) <= set(_ME[21:])
assert Option()._fields[-4:] == ("relic_lost", "relic_n", "downgrade", "potion") and Option().relic_n == 1


def _ev2(name, seed=7, **kw):
    r = _Run(random.Random(seed))
    r.next_act()
    r.gold = 300
    for k, v in kw.items():
        setattr(r, k, type(v)(v) if isinstance(v, (list, set, dict)) else v)  # a copy: options mutate them
    r.start_event(name)
    assert r.event == name
    return r


def _allowed2(name, **kw):
    r = _Run(random.Random(7))
    r.next_act()
    for k, v in kw.items():
        setattr(r, k, v)
    return _HEA[name](r)


TRADE = {"ANCHOR", "VAJRA", "PEN_NIB", "NUNCHAKU", "BOOK_OF_FIVE_RINGS", "BAG_OF_MARBLES"}
assert all(_Run(random.Random(1)).tradable(x) for x in TRADE)
assert not any(_Run(random.Random(1)).tradable(x) for x in ("WAR_PAINT", "EMBER_TEA", "LOST_WISP", "NEOWS_TORMENT", "POTION_BELT"))
r = _Run(random.Random(1)); r.relic_state["lizard_used"] = 1
assert not r.tradable("LIZARD_TAIL") and _Run(random.Random(1)).tradable("LIZARD_TAIL")  # IsUsedUp

# Amalgamator: remove 2 removable Basic Strikes (Defends) for Ultimate Strike (Defend).
for opt, tag, card in ((0, "STRIKE_IRONCLAD", "ULTIMATE_STRIKE"), (1, "DEFEND_IRONCLAD", "ULTIMATE_DEFEND")):
    r = _ev2("AMALGAMATOR")
    r.deck.append(_TEZ)
    n = sum(_bid(c) == tag for c in r.deck)
    r.choose_event(opt)
    assert r.next_reward() == ("deck", ("remove", 2)) and r.deck_choices() == [tag]
    r.deck_pick(tag); r.deck_pick(tag)
    assert r.deck_prompt is None and r.next_reward() is None and r.deck[-1] == card
    assert sum(_bid(c) == tag for c in r.deck) == n - 2 and _TEZ in r.deck
deck1 = ["STRIKE_IRONCLAD", _TEZ] + ["DEFEND_IRONCLAD"] * 4
assert not _allowed2("AMALGAMATOR", deck=deck1) and _allowed2("AMALGAMATOR", deck=deck1 + ["STRIKE_IRONCLAD+"])

# Infested Automaton: a random Ironclad Power, or a random 0-cost (not X) Ironclad card; no upgrade roll.
ironclad = set(_CO2) | set(_UN2) | set(_RA2)
for s in range(40):
    r = _ev2("INFESTED_AUTOMATON", s); r.choose_event(0)
    c = r.deck[-1]
    assert c in ironclad and _CD[c].type == "Power", c
    r = _ev2("INFESTED_AUTOMATON", s); r.choose_event(1)
    c = r.deck[-1]
    assert c in ironclad and _CD[c].cost == 0 and not _CD[c].x_cost, c

# Lost Wisp: Decay and the relic, or 60 +- 15 gold.
assert {_ev2("LOST_WISP", s).event_opts[1].gold for s in range(300)} == set(range(45, 76))
r = _ev2("LOST_WISP"); r.choose_event(0)
assert r.deck[-1] == "DECAY" and "LOST_WISP" in r.relics
r = _ev2("LOST_WISP", gold=0); g = r.event_opts[1].gold; r.choose_event(1)
assert r.gold == g

# Ranwid the Elder: a named potion for a bag relic, 100 gold for one, a named tradable relic for two.
pots = [None, "FIRE_POTION", "BLOCK_POTION"]
r = _ev2("RANWID_THE_ELDER", potions=pots, relics={"ANCHOR", "WAR_PAINT"}, gold=150)
o = r.event_opts
assert o[0].trade_slot in (1, 2) and o[0].relic == "BAG" and o[1].gold == -100 and o[1].relic == "BAG"
assert o[2].relic_lost == "ANCHOR" and o[2].relic == "BAG" and o[2].relic_n == 2
slot = o[0].trade_slot; r.choose_event(0)
assert r.potions[slot] is None and sum(map(bool, r.potions)) == 1 and len(r.relics) == 3
r = _ev2("RANWID_THE_ELDER", potions=pots, relics={"ANCHOR", "WAR_PAINT"}, gold=150); r.choose_event(1)
assert r.gold == 50 and len(r.relics) == 3
r = _ev2("RANWID_THE_ELDER", potions=pots, relics={"ANCHOR", "WAR_PAINT"}, gold=150); r.choose_event(2)
assert "ANCHOR" not in r.relics and "WAR_PAINT" in r.relics and len(r.relics) == 3
assert {_ev2("RANWID_THE_ELDER", s, potions=pots, relics=set(TRADE)).event_opts[2].relic_lost for s in range(60)} == TRADE
assert {_ev2("RANWID_THE_ELDER", s, potions=pots, relics=set(TRADE)).event_opts[0].trade_slot for s in range(60)} == {1, 2}
assert _allowed2("RANWID_THE_ELDER", gold=100, potions=pots, relics={"ANCHOR"})
assert not _allowed2("RANWID_THE_ELDER", gold=99, potions=pots, relics={"ANCHOR"})
assert not _allowed2("RANWID_THE_ELDER", gold=100, potions=[None] * 3, relics={"ANCHOR"})
assert not _allowed2("RANWID_THE_ELDER", gold=100, potions=pots, relics={"WAR_PAINT", "EMBER_TEA"})
r = _ev2("RANWID_THE_ELDER", potions=[None] * 3, relics={"WAR_PAINT"})  # event practice can start it anyway: both locked
assert [x.available for x in r.event_opts] == [False, True, False]
# Review Focus 2: a relic given away takes its saved state with it (Venerable Tea Set's charge, Book of Five Rings' count).
r = _ev2("RANWID_THE_ELDER", potions=pots, relics={"VENERABLE_TEA_SET", "WAR_PAINT"}, relic_state={"tea_set": 1})
m = r.max_hp; r.choose_event(2)
assert "VENERABLE_TEA_SET" not in r.relics and "tea_set" not in r.relic_state and r.max_hp >= m
r = _Run(random.Random(1)); r.obtain("BOOK_OF_FIVE_RINGS", "test"); r.relic_state["book_of_five_rings"] = 3
r.lose_relic("BOOK_OF_FIVE_RINGS")
assert "BOOK_OF_FIVE_RINGS" not in r.relics and r.relic_state == {}

# Relic Trader: 3 trades of 3 distinct named tradable relics for 3 named bag relics, pulled when the event starts.
own = set(TRADE) | {"WAR_PAINT"}
r = _ev2("RELIC_TRADER", relics=set(own))
o = r.event_opts
lost, new = [x.relic_lost for x in o], [x.relic for x in o]
assert len(o) == 3 and len(set(lost)) == 3 and set(lost) <= TRADE and len(set(new)) == 3 and not set(new) & own and "BAG" not in new
assert all(x not in r.bags.bags["player"][rr] for x in new for rr in r.bags.bags["player"])  # out of the bag already
r.choose_event(1)
assert r.relics == own - {lost[1]} | {new[1]} and r.event is None
assert _allowed2("RELIC_TRADER", relics=set(list(TRADE)[:5]) | {"WAR_PAINT"})
assert not _allowed2("RELIC_TRADER", relics=set(list(TRADE)[:4]) | {"WAR_PAINT", "EMBER_TEA", "POTION_BELT"})

# Bugslayer: Exterminate or Squash.
for i, c in enumerate(("EXTERMINATE", "SQUASH")):
    r = _ev2("BUGSLAYER"); r.choose_event(i)
    assert r.deck[-1] == c

# Spirit Grafter: heal 25 and Metamorphosis, or upgrade 1 and then 10 HP.
r = _ev2("SPIRIT_GRAFTER", hp=40); r.choose_event(0)
assert r.hp == 65 and r.deck[-1] == "METAMORPHOSIS"
r = _ev2("SPIRIT_GRAFTER", hp=40); r.choose_event(1)
assert r.hp == 40 and r.next_reward() == ("deck", ("upgrade", 1)) and r.hp == 40
r.deck_pick("BASH")
assert r.hp == 30 and "BASH+" in r.deck and r.deck_prompt is None
r = _ev2("SPIRIT_GRAFTER", hp=8, deck=["BASH+"]); r.choose_event(1)  # nothing to upgrade: the 10 HP still lands
assert r.next_reward() is None and r.hp == 0

# Zen Weaver: 50 for 2 Enlightenment, remove 1 for 125, remove 2 for 250 (locked under 250).
r = _ev2("ZEN_WEAVER", gold=300); n = len(r.deck); r.choose_event(0)
assert r.gold == 250 and r.deck[-2:] == ["ENLIGHTENMENT"] * 2 and len(r.deck) == n + 2
r = _ev2("ZEN_WEAVER", gold=300); r.choose_event(1)
assert r.next_reward() == ("deck", ("remove", 1)) and r.gold == 175
r = _ev2("ZEN_WEAVER", gold=300); r.choose_event(2)
assert r.next_reward() == ("deck", ("remove", 2)) and r.gold == 50
assert [x.available for x in _ev2("ZEN_WEAVER", gold=249).event_opts] == [True, True, False]
assert _allowed2("ZEN_WEAVER", gold=125) and not _allowed2("ZEN_WEAVER", gold=124)

# Field of Man-Sized Holes: remove 2 and Normality, or Perfect Fit on 1.
r = _ev2("FIELD_OF_MAN_SIZED_HOLES"); n = len(r.deck); r.choose_event(0)
assert r.next_reward() == ("deck", ("remove", 2)) and "NORMALITY" not in r.deck
r.deck_pick("STRIKE_IRONCLAD"); r.deck_pick("STRIKE_IRONCLAD")
assert r.next_reward() is None and r.deck[-1] == "NORMALITY" and len(r.deck) == n - 1
r = _ev2("FIELD_OF_MAN_SIZED_HOLES"); r.choose_event(1)
assert r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("PERFECT_FIT", 1)
r.deck_pick("BASH")
assert any(_bid(c) == "BASH" and (_enc2(c) or ("",))[0] == "PERFECT_FIT" for c in r.deck)
assert not _allowed2("FIELD_OF_MAN_SIZED_HOLES", deck=["DECAY", _TEZ]) and _allowed2("FIELD_OF_MAN_SIZED_HOLES", deck=["DECAY", "BASH"])

# Symbiote: Corrupted on an Attack (locked with none that can take it), or transform 1.
r = _ev2("SYMBIOTE"); r.choose_event(0)
assert r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("CORRUPTED", 1)
assert set(r.deck_choices()) == {"STRIKE_IRONCLAD", "BASH"}
assert [x.available for x in _ev2("SYMBIOTE", deck=["DEFEND_IRONCLAD", "DECAY"]).event_opts] == [False, True]
r = _ev2("SYMBIOTE"); r.choose_event(1)
assert r.next_reward() == ("deck", ("transform", 1))

# Every new event: what each option says is what choosing it does (gold, HP, max HP, relics in and out, the card added).
for name in NEW2:
    for s in range(6):
        probe = _ev2(name, s, potions=pots, relics=set(own), hp=50)
        for i, o in enumerate(probe.event_opts):
            if not o.available:
                continue
            r = _ev2(name, s, potions=pots, relics=set(own), hp=50)
            before = (r.gold, r.hp, r.max_hp, set(r.relics), len(r.deck))
            r.choose_event(i)
            _drain(r)
            if not o.prompt and not o.relic:  # a relic can pay out (Old Coin) or heal (Lee's Waffle)
                assert r.gold - before[0] == int(o.gold), (name, i)
            if not o.heal and o.max_hp == 0 and not o.relic:
                assert before[1] - r.hp == o.hp_loss, (name, i, before[1], r.hp)
            assert r.max_hp - before[2] == o.max_hp or o.relic, (name, i)
            assert (o.relic_lost is None) == (r.relics >= before[3]) and (o.relic_lost is None or o.relic_lost not in r.relics), (name, i)
            gained = r.relics - before[3]
            assert len(gained) == (o.relic_n if o.relic else 0), (name, i, gained)
            assert o.relic in ("BAG", None) or gained == {o.relic}, (name, i)
            assert o.card is None or o.card in r.deck, (name, i)
print("act 2 events task 2 ok")


# --- Act 2 events plan, Task 3: multi-page events, potions and run-level relics ---
from sim.act import QUEST_CARD as _QC  # noqa: E402

assert _ME[21:] == ("AMALGAMATOR", "INFESTED_AUTOMATON", "LOST_WISP", "RANWID_THE_ELDER", "RELIC_TRADER", "BUGSLAYER",
                    "SPIRIT_GRAFTER", "ZEN_WEAVER", "COLOSSAL_FLOWER", "FIELD_OF_MAN_SIZED_HOLES", "POTION_COURIER",
                    "STONE_OF_ALL_TIME", "SYMBIOTE", "DOLL_ROOM", "THE_LANTERN_KEY", "WELCOME_TO_WONGOS")

# Colossal Flower: Extract 35 / 75 / 135, or Reach Deeper for 5 then 6 HP; the 3rd page's Pollinous Core costs 7 HP.
for digs, prize in enumerate((35, 75, 135)):
    r = _ev2("COLOSSAL_FLOWER", hp=50, gold=0)
    for _ in range(digs):
        r.choose_event(1)
    assert r.flower_digs == digs and r.event == "COLOSSAL_FLOWER" and r.hp == 50 - (0, 5, 11)[digs]
    assert r.event_opts[0].gold == prize and r.event_opts[1].hp_loss == (5, 6, 7)[digs]
    r.choose_event(0)
    assert r.gold == prize and r.event is None
r = _ev2("COLOSSAL_FLOWER", hp=50)
r.choose_event(1); r.choose_event(1)
assert r.event_opts[1].relic == "POLLINOUS_CORE"
r.choose_event(1)
assert r.hp == 32 and "POLLINOUS_CORE" in r.relics and r.event is None
r = _ev2("COLOSSAL_FLOWER", hp=5); r.choose_event(1)  # the dig kills: the event ends
assert r.hp == 0 and r.event is None
assert _allowed2("COLOSSAL_FLOWER", hp=19) and not _allowed2("COLOSSAL_FLOWER", hp=18)

# Doll Room: a random doll for free, 1 of 2 for 5 HP, 1 of 3 for 15 HP.
DOLLS = {"DAUGHTER_OF_THE_WIND", "MR_STRUGGLES", "BING_BONG"}
got = set()
for s in range(30):
    r = _ev2("DOLL_ROOM", s, hp=50); r.choose_event(0)
    new = r.relics & DOLLS
    assert len(new) == 1 and r.hp == 50 and r.event is None
    got |= new
assert got == DOLLS
r = _ev2("DOLL_ROOM", hp=50); r.choose_event(1)
offered = [x.relic for x in r.event_opts]
assert r.hp == 45 and r.event == "DOLL_ROOM" and len(set(offered)) == 2 and set(offered) <= DOLLS
r.choose_event(1)
assert r.relics & DOLLS == {offered[1]} and r.event is None
r = _ev2("DOLL_ROOM", hp=50); r.choose_event(2)
assert r.hp == 35 and {x.relic for x in r.event_opts} == DOLLS

# Potion Courier: 3 Foul Potions, or one Uncommon potion.
r = _ev2("POTION_COURIER"); o = r.event_opts[0]; r.choose_event(0)
assert o.potions == 3 and o.potion == "FOUL_POTION" and r.pending == [("potion", "FOUL_POTION")] * 3
for s in range(20):
    r = _ev2("POTION_COURIER", s); r.choose_event(1)
    assert len(r.pending) == 1 and r.pending[0][0] == "potion" and r.pending[0][1] in _PP["UNCOMMON"]

# Stone of All Time: the named potion for +10 max HP, or 6 HP for Vigorous 8 on an Attack.
r = _ev2("STONE_OF_ALL_TIME", potions=pots)
slot, m = r.event_opts[0].trade_slot, r.max_hp
assert slot in (1, 2) and r.event_opts[0].max_hp == 10
r.choose_event(0)
assert r.potions[slot] is None and r.max_hp == m + 10
r = _ev2("STONE_OF_ALL_TIME", potions=pots, hp=40); r.choose_event(1)
assert r.hp == 34 and r.next_reward() == ("deck", ("enchant", 1)) and r.enchant_offer == ("VIGOROUS", 8)
assert set(r.deck_choices()) == {"STRIKE_IRONCLAD", "BASH"}
assert not _ev2("STONE_OF_ALL_TIME", potions=pots, deck=["DEFEND_IRONCLAD"]).event_opts[1].available
assert "STONE_OF_ALL_TIME" not in _EA and not _allowed2("STONE_OF_ALL_TIME", potions=[None] * 3)

# The Lantern Key: 100 gold, or keep it and fight the Mysterious Knight for a Lantern Key card reward.
r = _ev2("THE_LANTERN_KEY", gold=0); r.choose_event(0)
assert r.gold == 100 and r.event is None and r.event_card_reward is None
r = _ev2("THE_LANTERN_KEY"); r.choose_event(1)
assert r.event == "THE_LANTERN_KEY" and len(r.event_opts) == 1 and r.event_opts[0].fight and r.event_opts[0].card == _QC
r.choose_event(0)
assert r.event is None and r.pending[-1] == ("fight", "MYSTERIOUS_KNIGHT_EVENT") and r.event_card_reward == _QC

# Welcome to Wongos: a Common shop relic for 100, the named Rare for 200, the Mystery Ticket for 300, or a downgrade.
r = _ev2("WELCOME_TO_WONGOS", gold=600)
o = r.event_opts
feat = o[1].relic
assert [x.gold for x in o] == [-100, -200, -300, 0] and o[0].relic == "BAG" and o[2].relic == "WONGOS_MYSTERY_TICKET"
assert o[3].downgrade == 1 and relic_rarity(feat) == "RARE" and feat not in r.relics
r.choose_event(1)
assert r.gold == 400 and feat in r.relics
r = _ev2("WELCOME_TO_WONGOS", gold=600); k = set(r.relics); r.choose_event(0)
(new,) = r.relics - k
assert r.gold == 500 and relic_rarity(new) == "COMMON"
r = _ev2("WELCOME_TO_WONGOS", gold=600); r.choose_event(2)
assert r.gold == 300 and "WONGOS_MYSTERY_TICKET" in r.relics and r.relic_state["wongo_ticket"] == 5
r = _ev2("WELCOME_TO_WONGOS", deck=["BASH+", "STRIKE_IRONCLAD"]); r.choose_event(3)
assert r.deck == ["BASH", "STRIKE_IRONCLAD"]
assert _allowed2("WELCOME_TO_WONGOS", gold=100) and not _allowed2("WELCOME_TO_WONGOS", gold=99)
# Review Focus 4: Leave with nothing upgraded; locks at 150 gold; the ticket pays on the 5th combat after it's obtained.
r = _ev2("WELCOME_TO_WONGOS", deck=["BASH", "STRIKE_IRONCLAD"]); r.choose_event(3)
assert r.deck == ["BASH", "STRIKE_IRONCLAD"]
assert [x.available for x in _ev2("WELCOME_TO_WONGOS", gold=150).event_opts] == [True, False, False, True]
r = _Run(random.Random(3)); r.next_act(); r.obtain("WONGOS_MYSTERY_TICKET", "event")
for n in range(1, 7):
    k = len(r.relics); r.win("Monster"); r.pending = []
    assert len(r.relics) - k == (3 if n == 5 else 0), (n, len(r.relics) - k)

# Foul Potion: thrown at a merchant for 100 gold.
r = _Run(random.Random(1)); r.last_room, r.gold, r.potions = "Shop", 0, ["FIRE_POTION", "FOUL_POTION", None]
r.throw_foul()
assert r.gold == 100 and r.potions == ["FIRE_POTION", None, None]

# Review Focus 3: Bing Bong copies each card added to the deck once (a reward pick, an event card, a transform), not the deck
# it finds.
r = _Run(random.Random(2)); n = len(r.deck); r.obtain("BING_BONG", "event")
assert len(r.deck) == n
r.add_card("POMMEL_STRIKE")
assert r.deck.count("POMMEL_STRIKE") == 2
r.next_act(); r.relics.add("BING_BONG"); r.start_event("BUGSLAYER"); r.choose_event(1)
assert r.deck.count("SQUASH") == 2
r.pending = [("deck", ("transform", 1))]
r.next_reward(); n = len(r.deck); i = r.deck.index("DEFEND_IRONCLAD")
r.deck_pick("DEFEND_IRONCLAD")
assert len(r.deck) == n + 1 and r.deck[i] != "DEFEND_IRONCLAD" and r.deck[-1] == r.deck[i] and r.deck_prompt is None
r.pending = [("deck", ("transform", 2))]; r.next_reward(); n = len(r.deck)
r.deck_pick("DEFEND_IRONCLAD")
assert len(r._transformed) == 2 and len(r.deck) - 1 in r._transformed  # the clone isn't picked by the same prompt
print("act 2 events task 3 ok")
