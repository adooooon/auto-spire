"""Checks for the combat env's loop guard and the run policy env. Run from agent/: python test_run_env.py"""
from env import END_TURN, STS2CombatEnv
from env import N_ACTIONS as COMBAT_ACTIONS, OBS_DIM as COMBAT_OBS, POTION_ACTION, MAX_ENEMIES, _encode, random_relics
from sim.relics import COMBAT_RELICS, RELIC_IDS
from sim.potions import POTION_IDS
from env import ENCHANT_FEATURES, MAX_HAND
from sim.cards import ENCHANTMENTS
# g4 (the r2c pair: 4201 inputs, 470 actions) + the 10 enchantment relics + the per-hand-slot enchantment block (plan 2026-11-28-enchantments)
# = g5 (4351, 470); + 4 event card ids in every card one-hot (10 hand slots, 3 piles, 3 generated options, a draw prompt) and the
# discard / draw actions, + 4 event relics (plan 2026-11-29-act1-events) = g6 (4423, 478; the r3 pair). Act 2 events: + 4 card ids
# again, + 6 relics, + Foul Potion in each of the 10 potion slots, + the Mysterious Knight per enemy, + 3 enchantments per hand slot.
from env import GENERATED_OPTIONS as _GO, MAX_HAND as _MH  # noqa: E402
from sim.potions import POTION_CAP as _PC  # noqa: E402
assert ENCHANT_FEATURES == MAX_HAND * (len(ENCHANTMENTS) + 1) and COMBAT_ACTIONS == 478 + 2 * 4
assert COMBAT_OBS == 4423 + 4 * (_MH + 3 + _GO + 1) + 6 + _PC + MAX_ENEMIES + 3 * _MH
from env import CHOICE_FEATURES, RELIC_2C_FEATURES, POTION_FEATURES, POTION_PROMPT_FEATURES, PROMPT_FEATURES, RELIC_FEATURES, UPGRADE_FEATURES
POT0 = COMBAT_OBS - POTION_PROMPT_FEATURES - PROMPT_FEATURES - UPGRADE_FEATURES - CHOICE_FEATURES - RELIC_FEATURES - RELIC_2C_FEATURES - ENCHANT_FEATURES  # where the relic block starts
from sim.engine import SimClient, SimLoopError

# Review focus 1: a sim infinite loop ends the episode as aborted instead of hanging or raising.
env = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False, episodes_per_restart=10**9)
env._episode_count = 1
env.reset(seed=0)


def boom(*args, **kwargs):
    raise SimLoopError("test")


env.client.end_turn = boom
_, reward, terminated, truncated, info = env.step(END_TURN)
assert terminated and not truncated and info.get("aborted") and reward == -1.0, info

import numpy as np

# Relics: live /combat has no sim keys, so every appended feature is zero.
env = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False, episodes_per_restart=10**9)
env._episode_count = 1
env.relics, env.relic_state, env.potions = {"VAJRA", "POTION_BELT"}, {"pen_nib": 3}, ["BLOCK_POTION"] * 5
obs, _ = env.reset(seed=0)
live = {k: v for k, v in env._combat.items() if k not in ("simRelics", "relicCounters", "potionSlots")}
assert not _encode(live)[POT0:].any()
assert obs.max() <= 10
assert obs[POT0 + 2 * len(POTION_IDS) + RELIC_IDS.index("VAJRA")] == 1
pen = POT0 + 2 * len(POTION_IDS) + len(RELIC_IDS)
assert abs(obs[pen] - 0.3) < 1e-6
assert env.action_masks()[POTION_ACTION + 4 * MAX_ENEMIES]
env._combat = live
assert not env.action_masks()[POTION_ACTION:].any()
env.relics = {"VAJRA"}
env._combat = None
env.reset(seed=0)
assert not env.action_masks()[POTION_ACTION + 4 * MAX_ENEMIES:].any()
rng = np.random.default_rng(0)
seen, sizes = set(), set()
for i in range(5000):
    r, st = random_relics(rng)
    assert len(r) <= 6 and r <= set(RELIC_IDS)
    sizes.add(len(r))
    owner = {"lizard_used": "LIZARD_TAIL", "tea_set": "VENERABLE_TEA_SET"}
    cap = {"pen_nib": 9, "nunchaku": 9, "tuning_fork": 9, "happy_flower": 2, "pendulum": 2, "joss_paper": 4, "lizard_used": 1, "tea_set": 1}
    assert all(k in cap and 0 <= v <= cap[k] and owner.get(k, k.upper()) in r for k, v in st.items()), (r, st)
    seen |= r
assert seen == COMBAT_RELICS and {0, 6} <= sizes

from run_env import CARD_INDEX, COLORLESS_OBS, SHOP_COLORLESS_ACTION, EVENT_OBS, N_ACTIONS, OBS_DIM, PICK, REMOVE, SHOP, SHOP_LEAVE, SHOP_REMOVE, UPGRADE_OBS
from run_env import RunPolicyEnv as _RealEnv


class RunPolicyEnv(_RealEnv):
    """Starts at the first path decision (Neow already skipped): the tests below predate the Ancient decision. Plan 2c task 5's tests use _RealEnv."""

    def reset(self, **kw):
        out = super().reset(**kw)
        self.run.ancient, self.decision = None, "path"
        return self._obs(), out[1]
from sim.act import Shop

from run_env import SHOP_RELIC, potion_take_action, drink_action, POTION_TAKE_2, DRINK_2

from sim.act import SHOP_RELICS as _SR  # noqa: E402
from run_env import ANCIENT, ANCIENT_OBS  # noqa: E402
from run_env import ENCHANT_OBS, EVENT2_OBS, EVENT3_OBS  # noqa: E402
_EO = ENCHANT_OBS + EVENT2_OBS + EVENT3_OBS  # everything after the Ancient block (the end-relative offsets below)
assert N_ACTIONS == 339 + 2 * 19 + 17 + 2 + 2 * 4 + 1 + 2 * 4 + 2 and OBS_DIM - ANCIENT_OBS - _EO == 2067 + 324 + COLORLESS_OBS + 8 * (19 + 4 + 4) + 9 * 2 + (len(RELIC_IDS) - 108) * (1 + _SR) == 2067 + 324 + 2 * (len(CARD_INDEX) + 3) + 8 * (19 + 4 + 4) + 9 * 2 + (len(RELIC_IDS) - 108) * (1 + _SR)  # Act 2 events: +4 card ids (2 actions, 8 obs + 2 colorless each), +6 relics, +1 potion id (9 obs), EVENT_4, SHOP_THROW. Act 1 events: +4 card ids (2 actions, 8 obs + 2 colorless each), +4 relics, EVENT_3. plan 2c task 1: +19 card ids (2 actions, 8 obs + 2 colorless each), +1 potion id (9 obs). Before that: plan 2b task 4: +5 status card ids: +10 actions, +40 obs (329 / 2027 before). 48 potion ids (was 12): +36 per one-hot, 9 of them in the run obs (3 slots, drop, 3 shop, 2 belt slots), 5 in the combat. colorless shop slots: +2 actions, 2 x (card one-hot + price, affordable, upgraded) obs. +53 colorless card ids (was 221 / 1603). Act 2: 3 more bosses, an act flag, 2 more card ids; Armaments adds 1 action, 7 obs;  11 relics modeled in Task 4: +11 relic obs in the combat env, +44 in the run env; rest: 3 + 90 actions, 5 + 90 + 5 obs

# Smoke: random run decisions + random combat. Masks never empty, obs in bounds, every run ends. Review Focus 5 (Act 1 events):
# with event practice on, every newly modeled event comes up, and none of its states (grids, prompts, fights) lacks a legal action.
renv, rng, floors, met = RunPolicyEnv(event_practice=True), np.random.default_rng(0), [], set()
for seed in range(200):
    obs, _ = renv.reset(seed=seed)
    if seed % 4 == 0:
        renv.run.obtain("POTION_BELT", "elite")  # 5 slots must not change the observation size
        obs = renv._obs()
    if seed % 5 == 1:  # Tea Master needs 150 gold and The Future of Potions 2 potions, which random runs rarely hold
        renv.run.gold, renv.run.potions[:2] = 200, ["FIRE_POTION", "BLOCK_POTION"]
    done = trunc = False
    while not (done or trunc):
        assert obs.shape == (OBS_DIM,) and obs.min() >= -1 and obs.max() <= 10, (obs.min(), obs.max())
        mask = renv.action_masks()
        assert mask.shape == (N_ACTIONS,) and mask.any(), renv.decision
        obs, reward, done, trunc, info = renv.step(int(rng.choice(np.flatnonzero(mask))))
    assert done and not trunc, f"seed {seed} never ended"
    assert info["died_at"] or info["cleared"]
    floors.append(info["floor"])
    met |= {e for e, *_ in info["event_log"]}
assert np.mean(floors) > 1.5, np.mean(floors)  # random combat dies early, but climbs a little
from sim.events import MODELED_EVENTS as _ME  # noqa: E402

# Review focus 5: same seed, same map.
a, b = RunPolicyEnv(), RunPolicyEnv()
a.reset(seed=11)
b.reset(seed=11)
assert [(n.col, n.row, n.type) for n in a.run.map.nodes()] == [(n.col, n.row, n.type) for n in b.run.map.nodes()]

# Review focus 2: an offer of only unmodeled cards leaves only "skip".
renv.reset(seed=1)
renv.decision, renv.offered = "pick", ["NOT_A_CARD"]
assert np.flatnonzero(renv.action_masks()).tolist() == [PICK + 3]

# Review focus 3: a broke player in a shop can only leave; removal is masked once used.
renv.decision, renv.run.gold = "shop", 0
renv.run.shop = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75)
assert np.flatnonzero(renv.action_masks()).tolist() == [SHOP_LEAVE]
renv.run.gold, renv.run.shop = 1000, Shop(["SHRUG_IT_OFF", None, "NOT_A_CARD", None, None], [50] * 5, 75)
assert np.flatnonzero(renv.action_masks()).tolist() == [SHOP, SHOP_REMOVE, SHOP_LEAVE]
renv.step(SHOP_REMOVE)
assert renv.decision == "remove" and renv.action_masks()[REMOVE + CARD_INDEX["BASH"]]
renv.step(REMOVE + CARD_INDEX["BASH"])
assert renv.decision == "shop" and "BASH" not in renv.run.deck and not renv.action_masks()[SHOP_REMOVE]

# Review focus 4: max HP goes into the fight and comes back out.
renv.reset(seed=2)
renv.run.hp, renv.run.max_hp = 50, 90
renv.play(renv.run.normals[0])
assert renv.run.max_hp == 90 and renv.fight_env.client._combat.player_max_hp == 90

# Hand of Greed's gold goes to the run after the fight.
import run_env as _run_env
renv.reset(seed=2)
gold, real_fight = renv.run.gold, _run_env.play_fight


def greedy(model, env, seed=None):
    env.reset(seed=seed)
    env.client._combat.gold_gained = 25
    return True, 0


_run_env.play_fight = greedy
try:
    renv.play(renv.run.normals[0])
finally:
    _run_env.play_fight = real_fight
assert renv.run.gold == gold + 25, (gold, renv.run.gold)

# Review focus 1: a sim error inside a fight ends the run as a loss.
renv.reset(seed=3)
renv.fight_env.client.exec = boom
_, _, done, _, info = renv.step(int(np.flatnonzero(renv.action_masks())[0]))
assert done and info["died_at"] == "A1:Monster" and not info["cleared"]

# MapRunModeEnv: fights chain through generated-map runs; HP carries between fights.
from run import MapRunModeEnv
from run_env import RandomCombat

menv, rng2 = MapRunModeEnv(run_model=None), np.random.default_rng(1)
fights = 0
for _ in range(30):
    obs, _ = menv.reset()
    hp_in = menv.client._combat.player_hp
    # Blood Vial heals 2 at fight start, after the run HP is synced: allow exactly that, only when held (the run model is unseeded).
    assert 0 <= hp_in - menv.driver.run.hp <= (2 if "BLOOD_VIAL" in menv.driver.run.relics else 0), (hp_in, menv.driver.run.hp)
    done = False
    while not done:
        obs, _, term, trunc, info = menv.step(int(rng2.choice(np.flatnonzero(menv.action_masks()))))
        done = term or trunc
    fights += 1
assert fights == 30 and menv.driver.run is not None

# Review fix: "remove a card" commits (no cancel), so shop -> remove -> cancel can't loop forever.
renv.reset(seed=4)
renv.decision, renv.run.gold = "shop", 1000
renv.run.shop = Shop(["SHRUG_IT_OFF", None, None, None, None], [50] * 5, 75)
renv.step(SHOP_REMOVE)
assert not renv.action_masks()[REMOVE + len(CARD_INDEX)], "remove has no cancel"

# Review fix: train.py refuses flag combinations that would silently train the wrong thing.
import subprocess
import sys

for bad in (["--backend", "sim", "--run-policy"], ["--backend", "sim", "--run-model", "x.zip"], ["--run-policy", "--combat-model", "x.zip"]):
    p = subprocess.run([sys.executable, "train.py", *bad, "--timesteps", "0", "--name", "guard_check"], capture_output=True, text=True)
    assert p.returncode == 2 and "error:" in p.stderr, (bad, p.returncode, p.stderr[-300:])

# Combat env potions (sub-project 2).
from env import N_ACTIONS as COMBAT_ACTIONS, OBS_DIM as COMBAT_OBS, POTION_ACTION, POTION_COST_HP
from sim.potions import POTION_IDS

cenv = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=1), heal=False, episodes_per_restart=10**9)
cenv._episode_count = 1
assert cenv.action_space.n == COMBAT_ACTIONS == 402 + 2 * (19 + 4 + 4) + 5 * MAX_ENEMIES and COMBAT_OBS == 3559 + (19 + 4 + 4) * 17 + 6 + (len(RELIC_IDS) - 108) + 2 + 1 + 5 * len(POTION_IDS) + 5 + MAX_ENEMIES + ENCHANT_FEATURES  # + 4: the Act 1 events' cards; + 4, Foul Potion in slots 0-4, the knight: Act 2 events
# Review focus 1: live play (no potionSlots in /combat) never offers a potion.
cenv._combat = {"player": {"hand": []}, "enemies": [{"isAlive": True, "combatId": 1}, {"isAlive": True, "combatId": 2}]}
assert not cenv.action_masks()[POTION_ACTION:].any()
cenv._combat["potionSlots"] = ["FIRE_POTION", "NOT_A_POTION", "BLOCK_POTION"]  # an id the sim does not know stays masked
assert np.flatnonzero(cenv.action_masks()[POTION_ACTION:]).tolist() == [0, 1, 2 * MAX_ENEMIES]  # Fire x2 targets, Block on 0
# Review focus 2: a potion that ends the fight is a win, minus the use cost.
cenv.potions = ["EXPLOSIVE_AMPOULE", None, None]
obs, _ = cenv.reset(seed=0)
assert obs.shape == (COMBAT_OBS,) and obs[POT0 - POTION_FEATURES + POTION_IDS.index("EXPLOSIVE_AMPOULE")] == 1
alive = [e for e in cenv.client._combat.enemies if e.is_alive]
for e in alive:
    e.hp = 5
cenv._combat = cenv.client.combat()
_, r, term, _, info = cenv.step(POTION_ACTION)
assert term and info["won"] and cenv.client._combat.potions == [None, None, None]
assert abs(r - (5 * len(alive) / 10 + 5.0 - POTION_COST_HP / 10)) < 1e-6, r

# Run env potions (sub-project 2).
from run_env import HEAD_DECISIONS, DRINK, POTION_SKIP, POTION_TAKE, SHOP_POTION

# Review focus 3: shop potions need a free slot and a modeled potion.
renv.reset(seed=6)
renv.decision, renv.run.gold = "shop", 1000
renv.run.potions = ["FIRE_POTION", "FIRE_POTION", "FIRE_POTION"]
renv.run.shop = Shop([None] * 5, [50] * 5, 75, potions=["BLOCK_POTION", "NOT_A_POTION", None], potion_prices=[50, 50, 0])
assert not renv.action_masks()[SHOP_POTION:SHOP_POTION + 3].any()
renv.run.potions[1] = None
assert renv.action_masks()[SHOP_POTION:SHOP_POTION + 3].tolist() == [True, False, False]
renv.step(SHOP_POTION)
assert renv.run.potions[1] == "BLOCK_POTION" and renv.decision == "shop"
# Review focus 3: an unmodeled drop is skipped without a decision; a modeled one asks where it goes.
renv.decision, renv.offered, renv.run.pending = "pick", ["ARMAMENTS", "HEADBUTT", "BRAND"], [("potion", "NOT_A_POTION")]
renv.step(PICK + 3)
assert renv.decision == "path" and renv.run.potion_drop is None
renv.decision, renv.run.pending = "pick", [("potion", "WEAK_POTION")]
renv.step(PICK + 3)
assert renv.decision == "potion"
assert np.flatnonzero(renv.action_masks()).tolist() == [POTION_TAKE, POTION_TAKE + 1, POTION_TAKE + 2, POTION_SKIP]
renv.step(POTION_TAKE + 2)  # replaces the Fire Potion in slot 2
assert renv.run.potions == ["FIRE_POTION", "BLOCK_POTION", "WEAK_POTION"] and renv.decision == "path"
# Blood Potion between fights: only below max HP; drinking keeps the path decision.
renv.run.potions, renv.run.hp, renv.run.max_hp = ["BLOOD_POTION", None, None], 80, 80
assert not renv.action_masks()[DRINK]
renv.run.hp = 40
assert renv.action_masks()[DRINK]
renv.step(DRINK)
assert renv.run.hp == 56 and renv.run.potions == [None, None, None] and renv.decision == "path"
assert renv.used["BLOOD_POTION"] == 1  # drinks between fights count as uses too


# Review focus 5: potions go into the fight and what's left comes back; uses are counted.
class PotionFirst:
    """A combat model that uses a potion whenever one is legal."""

    def predict(self, obs, action_masks, deterministic=True):
        legal = np.flatnonzero(action_masks)
        potions = legal[legal >= POTION_ACTION]
        return (potions[0] if len(potions) else legal[0]), None


renv.reset(seed=7)
renv.combat = PotionFirst()
renv.run.potions = ["FIRE_POTION", "BLOCK_POTION", None]
renv.play(renv.run.normals[0])
held = [p for p in renv.run.potions if p]
assert renv.used["FIRE_POTION"] == 1 and sum(renv.used.values()) + len(held) == 2, (renv.used, held)


# --- Relics (sub-project 3) ---
from sim.act import SHOP_RELICS
from sim.relics import INERT_RELICS

assert POTION_TAKE_2 == SHOP_RELIC + SHOP_RELICS and DRINK_2 == POTION_TAKE_2 + 2
assert [potion_take_action(i) for i in range(5)] == [POTION_TAKE + i for i in range(3)] + [POTION_TAKE_2, POTION_TAKE_2 + 1]
assert [drink_action(i) for i in range(5)] == [DRINK + i for i in range(3)] + [DRINK_2, DRINK_2 + 1]


def shop_env(relics, prices, gold, held=()):
    e = RunPolicyEnv()
    e.reset(seed=0)
    e.run.relics |= set(held)
    e.run.shop = Shop([None] * 5, [0] * 5, 75, relics=relics, relic_prices=prices)
    e.run.gold, e.decision, e.back = gold, "shop", "shop"
    return e


# Orrery bought mid-shop runs its 5 picks, then returns to the shop.
renv = shop_env(["ORRERY", "MEMBERSHIP_CARD", "POTION_BELT"], [200, 100, 100], 1000)
renv.step(SHOP_RELIC)
for _ in range(5):
    assert renv.decision == "pick"
    renv.step(PICK + 3)
assert renv.decision == "shop" and renv.run.gold == 800

# Masks: unmodeled relic never legal; unaffordable relic masked; Membership Card halves entries (mask and obs).
unm = sorted(INERT_RELICS)[0]
renv = shop_env([unm, "MEMBERSHIP_CARD", "POTION_BELT"], [10, 100, 120], 110)
assert renv.action_masks()[SHOP_RELIC:SHOP_RELIC + 3].tolist() == [False, True, False]
renv.step(SHOP_RELIC + 1)
assert renv.run.gold == 10 and renv.run.relics == {"MEMBERSHIP_CARD"}
renv.run.gold = 60
assert renv.action_masks()[SHOP_RELIC + 2]  # 120 -> 60: affordable only at half price
o = renv._obs()
base = (OBS_DIM - _EO - ANCIENT_OBS - COLORLESS_OBS) - UPGRADE_OBS - 1 - EVENT_OBS - 3 * (len(RELIC_IDS) + 2)
assert abs(o[base + 2 * (len(RELIC_IDS) + 2) + len(RELIC_IDS)] - 0.6) < 1e-6
assert not o[base:base + len(RELIC_IDS)].any() and o[base + len(RELIC_IDS)] > 0  # unmodeled: no one-hot, price shown
assert o[base - len(RELIC_IDS) + RELIC_IDS.index("MEMBERSHIP_CARD")] == 1
renv.step(SHOP_RELIC + 2)
assert renv.run.gold == 0 and len(renv.run.potions) == 5

# Potion Belt: slots 3-4 usable.
renv.reset(seed=1)
renv.run.potions = ["FIRE_POTION"] * 3
renv.decision, renv.run.gold = "shop", 1000
renv.run.shop = Shop([None] * 5, [0] * 5, 75, potions=["BLOCK_POTION", None, None], potion_prices=[10, 0, 0])
assert not renv.action_masks()[SHOP_POTION]
renv.run.obtain("POTION_BELT", "shop")
assert renv.action_masks()[SHOP_POTION]
renv.decision, renv.run.potion_drop = "potion", "WEAK_POTION"
assert renv.action_masks()[potion_take_action(4)] and renv.action_masks()[potion_take_action(3)]
renv.step(potion_take_action(4))
assert renv.run.potions[4] == "WEAK_POTION"
renv.decision, renv.run.potions[4], renv.run.hp = "path", "BLOOD_POTION", 10
assert renv.action_masks()[drink_action(4)]
renv.step(drink_action(4))
assert renv.run.potions[4] is None and renv.run.hp > 10
renv.reset(seed=1)
renv.run.potions = [None] * 3
renv.decision, renv.run.potion_drop = "potion", "WEAK_POTION"
assert not renv.action_masks()[POTION_TAKE_2:POTION_TAKE_2 + 2].any()

# Cauldron with full slots: 5 potion decisions in a row, unmodeled skipped.
renv.reset(seed=2)
renv.run.potions = ["FIRE_POTION"] * 3
renv.run.pending = [("potion", "WEAK_POTION"), ("potion", "NOT_A_POTION"), ("potion", "FIRE_POTION")] + [("potion", "BLOCK_POTION")] * 2
renv._advance()
seen = 0
while renv.decision == "potion":
    assert renv.action_masks()[POTION_SKIP] and renv.action_masks()[POTION_TAKE:POTION_TAKE + 3].all()
    seen += 1
    renv.step(POTION_SKIP)
assert seen == 4 and renv.decision == "path" and renv.run.potion_drop is None

# Elite drop of an unmodeled relic: next decision is pick, relic in relic_log.
renv.reset(seed=3)
renv.run.bags.pull = lambda *a, **k: unm
renv.room = "Elite"
renv.run.node = renv.run.map.start
renv.run.potion_odds.roll = lambda *a, **k: False
renv.after_fight(True)
assert (unm, "elite") in renv.run.relic_log and renv.decision == "pick"
renv.step(PICK + 3)
assert renv.decision == "path"

# Carry through play: Pen Nib count, Lizard Tail flag, Strawberry max HP.
renv.reset(seed=4)
renv.run.obtain("STRAWBERRY", "elite")
renv.run.relics |= {"PEN_NIB", "LIZARD_TAIL"}
renv.run.relic_state.update(pen_nib=5, lizard_used=1)
assert renv.run.max_hp == 87
renv.play(renv.run.normals[0])
assert renv.fight_env.client._combat.player_max_hp == 87 and renv.run.max_hp == 87
p1 = renv.run.relic_state["pen_nib"]
assert renv.run.relic_state["lizard_used"] == 1 and p1 != 5, renv.run.relic_state
renv.play(renv.run.normals[1])  # second fight: counts on from p1, not from 5 or 0
assert renv.run.relic_state["lizard_used"] == 1 and renv.run.max_hp >= 87
assert renv.run.relic_state["pen_nib"] != p1, renv.run.relic_state

# Potion Belt must not change the observation size or move earlier indices.
renv.reset(seed=4)
renv.decision, renv.run.potion_drop = "potion", "WEAK_POTION"
before = renv._obs()
renv.run.obtain("POTION_BELT", "elite")
after = renv._obs()
assert after.shape == (OBS_DIM,)
cut = (OBS_DIM - _EO - ANCIENT_OBS - COLORLESS_OBS) - UPGRADE_OBS - 1 - EVENT_OBS - (2 * len(POTION_IDS) + len(RELIC_IDS) + 3 * (len(RELIC_IDS) + 2))
assert (after[:cut] == before[:cut]).all()

# MapRunModeEnv takes Hand of Greed's gold after a fight too: the same fight with and without it differs by that gold.
after = []
for greed in (0, 25):
    menv = MapRunModeEnv(run_model=None)
    menv.run_model = RandomCombat(np.random.default_rng(0))  # the same Neow pick both times
    menv.reset(seed=5)
    c = menv.client._combat
    c.gold_gained = greed
    for e in c.enemies:
        e.hp = 0
    c._check_win()
    _, _, term, trunc, _ = menv.step(int(np.flatnonzero(menv.action_masks())[0]))
    assert term or trunc
    after.append(menv.driver.run.gold)
assert after[1] - after[0] == 25, after

# Carry through MapRunModeEnv reset/step.
menv = MapRunModeEnv(run_model=None)
menv.driver.done = False
menv.driver.reset(seed=5)
menv.driver.run.obtain("STRAWBERRY", "elite")
menv.driver.run.relics |= {"PEN_NIB", "LIZARD_TAIL"}
menv.driver.run.relic_state.update(pen_nib=5, lizard_used=1)
menv.reset(seed=5)
c = menv.client._combat
assert c.player_max_hp == menv.driver.run.max_hp >= 87 and c.relic_state is menv.driver.run.relic_state, (c.player_max_hp, menv.driver.run.max_hp)
n0 = menv.driver.run.relic_state["pen_nib"]
assert n0 == 5
done = False
while not done:
    _, _, term, trunc, info = menv.step(int(rng2.choice(np.flatnonzero(menv.action_masks()))))
    done = term or trunc
st = menv.driver.run.relic_state
assert st["lizard_used"] == 1 and st["pen_nib"] != 5, st
assert menv.driver.run.max_hp == menv.client._combat.player_max_hp >= 87

# Bounds: Old Coin gold stays within the observation range.
renv.reset(seed=6)
renv.run.gold = 5000
assert renv._obs().max() <= 10
assert renv._obs()[len(HEAD_DECISIONS) + 2] == 10

# info keys
_, _, _, _, info = renv.step(int(np.flatnonzero(renv.action_masks())[0]))
assert {"relic_log", "relics_held", "elites_fought"} <= set(info)
import pickle
pickle.dumps(info)

# Baseline plays a whole run with Potion Belt held, no illegal action.
import run as runmod

runmod._model = RandomCombat(np.random.default_rng(0))
benv = RunPolicyEnv()
benv.reset(seed=8)
benv.run.obtain("POTION_BELT", "elite")
brng, done, trunc = __import__("random").Random(0), False, False
while not (done or trunc):
    _, _, done, trunc, info = benv.step(runmod.baseline_action(benv, brng, 1))
assert done

# Report: the honesty line counts per source from relic_log.
line = runmod.honesty([{"relic_log": [("VAJRA", "elite"), ("LANTERN", "elite"), ("RAZOR_TOOTH", "treasure"), ("ORRERY", "shop")]}])
assert line == ("honesty: elite n=2 common=100% uncommon=0% rare=0% unmodeled=0% (expect 50/33/17, 11.6) | "
                "treasure n=1 common=0% uncommon=0% rare=100% unmodeled=0% (expect 50/33/17, 12.3) | bought n=1"), line

print("run env checks ok")

# --- events ---------------------------------------------------------------------------------------------
from run_env import ENCHANT_DONE, EVENT, EVENT_3, EVENT_OBS, OPTION_FEATURES, PATH, REST, event_action
E0 = (OBS_DIM - _EO - ANCIENT_OBS - COLORLESS_OBS) - UPGRADE_OBS - 1 - EVENT_OBS  # where the event block starts
from sim.cards import base_id
from sim.events import ACT1_EVENTS
from sim.potions import POTION_POOL
N0 = OBS_DIM - EVENT3_OBS - EVENT2_OBS  # the Act 1 events' block (plan 2026-11-29-act1-events)
N1 = OBS_DIM - EVENT3_OBS  # the Act 2 events' block (plan 2026-12-10-act2-events)
G0 = N0 + len(ACT1_EVENTS) + 3 * OPTION_FEATURES + 2  # its grid flag

assert REST == EVENT + 2 == 186 + 19 + 4 + 4 and EVENT_3 == N_ACTIONS - 3 and EVENT_OBS == 1 + 5 + 6 + len(CARD_INDEX)
renv = RunPolicyEnv()
obs, _ = renv.reset(seed=11)
assert not obs[E0:E0 + EVENT_OBS].any() and not obs[N0:].any()  # all zero off an event, so a grown model sees what it knew


def enter_event(env, name, gold=200, hp=40):
    """Force the next path step onto `name`, through the real enter(), with every IsAllowed met."""
    run = env.run
    run.gold, run.hp = gold, hp
    run.potions[:2] = POTION_POOL["COMMON"][0], POTION_POOL["RARE"][0]
    for child in run.node.children:
        child.row = 7  # Slippery Bridge needs floor > 6
    node = run.choices()[0]
    node.type = "Unknown"
    run.unknown_odds.roll = lambda rng, block: "Event"
    run.events[:] = [name] + [e for e in run.events if e != name]
    run.events_visited = 0
    env.step(PATH + node.col)
    assert run.events_seen[-1] == name, (name, run.events_seen)


# Every modeled event: the old inputs (flag, the old 5-event one-hot, the first 2 options' HP loss / gold / max HP) are filled
# truthfully, the new block holds its one-hot and its 3 option slots, and the mask is exactly the available options.
for name in ACT1_EVENTS:
    renv.reset(seed=11)
    renv.run.deck.append("ANGER")
    enter_event(renv, name)
    assert renv.decision == "event", name
    opts, m, o = renv.run.event_opts, renv.action_masks(), renv._obs()
    assert [m[event_action(i)] for i in range(len(opts))] == [x.available for x in opts] and m.sum() == sum(x.available for x in opts), name
    tail = o[E0:E0 + EVENT_OBS]
    assert tail[0] == 1 and tail[1:6].tolist() == [float(name == e) for e in ACT1_EVENTS[:5]], name
    for i, x in enumerate(opts[:2]):
        assert np.allclose(tail[6 + 3 * i:9 + 3 * i], np.clip([x.hp_loss / 80, x.gold / 100, x.max_hp / 80], -1, 10)), (name, i)
    new = o[N0:N1]
    assert new[ACT1_EVENTS.index(name)] == 1 and new[:len(ACT1_EVENTS)].sum() == 1 and not o[N1:N1 + 16].any(), name
    for i in range(3):
        slot = new[len(ACT1_EVENTS) + i * OPTION_FEATURES:][:OPTION_FEATURES]
        if i < len(opts):
            assert slot[0] == opts[i].available and np.isclose(slot[1], opts[i].hp_loss / 80), (name, i)
        else:
            assert not slot.any(), (name, i)
    if name == "SLIPPERY_BRIDGE":
        assert tail[12 + CARD_INDEX[base_id(renv.run.deck[renv.run.bridge_card])]] == 1
    if name == "SUNKEN_STATUE":
        assert tail[6 + 3] == 7 / 80 and 1.0 < tail[6 + 4] < 1.3
    if name == "SELF_HELP_BOOK":  # no Power in the starter deck: the third option is locked
        assert m[EVENT] and m[EVENT + 1] and not m[EVENT_3]
    if name == "TEA_MASTER":
        assert m[EVENT_3]
        renv.step(EVENT_3)
        assert "TEA_OF_DISCOURTESY" in renv.run.relics and renv.decision == "path"

# The Legends Were True: choosing the potion leads to the potion decision (if modeled), then back to the path.
for seed in range(40):
    renv.reset(seed=seed)
    enter_event(renv, "THE_LEGENDS_WERE_TRUE")
    renv.step(EVENT + 1)
    assert renv.run.event is None and renv.decision in ("potion", "path") and not renv.done
    if renv.decision == "potion":
        assert renv.run.potion_drop
        renv.step(renv.action_masks().nonzero()[0][-1])
    assert renv.decision == "path"
    assert renv.action_masks()[PATH:PATH + 7].any()

# Dying in an event ends the run like a lost fight, with no clear bonus.
renv.reset(seed=11)
enter_event(renv, "SUNKEN_STATUE", hp=5)
o, rew, done, trunc, info = renv.step(EVENT + 1)
assert done and rew == 0 and not info["cleared"] and info["died_at"] == "A1:Event"
assert info["event_log"][0][:3] == ("SUNKEN_STATUE", 1, 5) and info["events_seen"] == ["SUNKEN_STATUE"]
assert renv.action_masks().any()

# Card grids: only the grid's cards; Share Knowledge closes after its 1 pick, Gorge after 2; ENCHANT_DONE only once the minimum is met.
renv.reset(seed=11)
enter_event(renv, "BRAIN_LEECH")
renv.step(EVENT)
cards, n = list(renv.run.grid), len(renv.run.deck)
m, o = renv.action_masks(), renv._obs()
assert renv.decision == "grid" and set(np.flatnonzero(m)) == {REMOVE + CARD_INDEX[base_id(c)] for c in cards}
assert o[G0] == 1 and o[G0 + 1:G0 + 1 + len(CARD_INDEX)].sum() == 5 and np.isclose(o[N1 - 2], 1 / 5) and np.isclose(o[N1 - 1], 1 / 5)
renv.step(REMOVE + CARD_INDEX[base_id(cards[3])])
assert renv.decision == "path" and renv.run.deck[-1] == cards[3] and len(renv.run.deck) == n + 1 and not renv._obs()[G0:].any()
renv.reset(seed=11)
enter_event(renv, "ROOM_FULL_OF_CHEESE")
renv.step(EVENT)
cards = list(renv.run.grid)
renv.step(REMOVE + CARD_INDEX[base_id(cards[0])])
assert renv.decision == "grid" and not renv.action_masks()[ENCHANT_DONE] and not renv.action_masks()[REMOVE + CARD_INDEX[base_id(cards[0])]] or cards.count(cards[0]) > 1
renv.step(REMOVE + CARD_INDEX[base_id(cards[1])])
assert renv.decision == "path" and renv.run.deck[-2:] == cards[:2]
renv.reset(seed=11)  # a grid whose minimum is below its picks
renv.run.pending.append(("grid", (["ANGER", "BASH", "HEADBUTT"], 2, 1)))
renv._advance()
assert renv.decision == "grid" and not renv.action_masks()[ENCHANT_DONE]
renv.step(REMOVE + CARD_INDEX["BASH"])
assert renv.decision == "grid" and renv.action_masks()[ENCHANT_DONE]
renv.step(ENCHANT_DONE)
assert renv.decision == "path" and renv.run.grid is None

# Review Focus 4: Dense Vegetation's Rest plays a fight in a Monster room: its normal rewards follow (10-20 gold, a card offer,
# a potion roll), Chosen Cheese fires, then the path. Losing it ends the run in the event.
outcomes = set()
for seed in range(30):
    renv.reset(seed=seed)
    win = seed % 2 == 0
    renv.run.relics.add("CHOSEN_CHEESE")
    enter_event(renv, "DENSE_VEGETATION", hp=40)
    if win:
        renv.run.max_hp = renv.run.hp = 900
    else:
        renv.run.hp = 1
    gold, deck, m0 = renv.run.gold, list(renv.run.deck), renv.run.max_hp
    o, rew, done, trunc, info = renv.step(EVENT + 1)
    if done:
        assert info["died_at"] == "A1:Event" and rew == 0 and not info["cleared"], info["died_at"]
        outcomes.add("lost")
    else:
        assert renv.decision == "pick" and len(renv.offered) == 3 and renv.back == "path" and renv.run.event is None
        assert 10 <= renv.run.gold - gold <= 20 and renv.run.max_hp == m0 + 1, (renv.run.gold, gold)
        outcomes.add("won")
assert outcomes == {"won", "lost"}, outcomes

# Act 2's unmodeled events stay empty rooms.
renv.reset(seed=11)
renv.run.next_act()
renv.run.ancient, renv.decision = None, "path"
enter_event(renv, "CRYSTAL_SPHERE")
assert renv.decision == "path" and renv.run.event is None
# Event practice (training only): half of modeled events start from random HP and gold, and the options follow them.
penv = RunPolicyEnv(event_practice=True)
changed = 0
for i in range(200):
    penv.reset(seed=i)
    enter_event(penv, "TEA_MASTER", gold=77 + 100, hp=40)
    assert penv.decision == "event" and penv.run.event == "TEA_MASTER"
    assert 1 <= penv.run.hp <= penv.run.max_hp and 150 <= penv.run.gold <= 400  # Tea Master needs 150 gold
    g = penv.run.gold
    assert [o.available for o in penv.run.event_opts] == [g >= 50, g >= 150, True], g
    changed += (penv.run.hp, penv.run.gold) != (40, 177)
assert 70 <= changed <= 130, changed
low = set()
for i in range(100):  # HP can go down to 1, even under 10 max HP (Tablet of Truth); Legends still needs HP >= 10
    penv.reset(seed=i)
    penv.run.max_hp = 2
    enter_event(penv, "TEA_MASTER", gold=177, hp=2)
    assert penv.decision == "event" and 1 <= penv.run.hp <= 2
    low.add(penv.run.hp)
    penv.reset(seed=i)
    enter_event(penv, "THE_LEGENDS_WERE_TRUE", hp=40)
    assert penv.run.hp >= 10
assert low == {1, 2}, low
for i in range(20):  # off by default, so evaluation stays on real runs
    renv.reset(seed=i)
    enter_event(renv, "THE_LEGENDS_WERE_TRUE", gold=77)
    assert (renv.run.hp, renv.run.gold) == (40, 77)
# The Future of Potions needs 2 potions held, which random runs rarely still have: play it through from a forced entry.
for i in range(20):
    renv.reset(seed=i)
    enter_event(renv, "THE_FUTURE_OF_POTIONS")
    obs, done = renv._obs(), False
    while not done:
        mask = renv.action_masks()
        assert mask.any() and obs.min() >= -1 and obs.max() <= 10, renv.decision
        obs, _, done, _, info = renv.step(int(rng.choice(np.flatnonzero(mask))))
    met |= {e for e, *_ in info["event_log"]}
assert set(ACT1_EVENTS[5:]) <= met, sorted(set(ACT1_EVENTS[5:]) - met)  # the random sweep (top of file) met the rest
print("event env checks ok")

import gzip
import pickle
from env import CHOOSE_DISCARD, CHOOSE_HAND, CHOICE_FEATURES, CARD_IDS, NEW_CARDS, UPGRADE_FEATURES, combat_maps, random_deck
from sim.cards import CHOICE_CARDS
from sim.cards import card_to_dict
fx = pickle.load(gzip.open("test_data/grow_fixture.pkl.gz"))  # recorded at 69a011d with the r3 pair (test_data/record_grow_fixture.py)

# Every old input has the same value at its new index, and new inputs read 0 (no Act 2 event cards, relics, Foul Potion, knight or
# new enchantments in g6 states).
obs_map, act_map = combat_maps()
assert len(fx["combat"]) >= 40 and sum(bool(c.get("choice")) for c, _ in fx["combat"]) >= 5
for c, old in fx["combat"]:
    new_obs = _encode(c)
    assert np.array_equal(new_obs[obs_map], old)
    assert not np.delete(new_obs, obs_map).any()
assert len(act_map) == 478 and len(obs_map) == 4423 and COMBAT_OBS == len(new_obs)  # the g6 action count and input count
assert act_map[:CHOOSE_DISCARD] == list(range(CHOOSE_DISCARD)) and not {CHOOSE_DISCARD + CARD_IDS.index(c) for c in NEW_CARDS} & set(act_map)


def choice_env(hand, discard=(), draw=None):
    env = STS2CombatEnv(encounter="MAWLER_NORMAL", client=SimClient(seed=0))
    env.deck, env.potions, env.relics, env.relic_state = list(hand), [], set(), {}
    env._episode_count = 1
    env.reset(seed=0)
    c = env.client._combat
    c.hand, c.discard_pile, c.energy = list(hand), list(discard), 3
    if draw is not None:
        c.draw_pile = list(draw)
    env._combat = env.client.combat()
    return env, c


# A hand prompt: only the legal slots are open, and the action resolves it.
env, c = choice_env(["BURNING_PACT", "WOUND", "BASH"])
env.step(0)
m = env.action_masks()
assert m.nonzero()[0].tolist() == [CHOOSE_HAND, CHOOSE_HAND + 1]
obs = _encode(env._combat)
C0 = COMBAT_OBS - ENCHANT_FEATURES - RELIC_2C_FEATURES - POTION_PROMPT_FEATURES - PROMPT_FEATURES - UPGRADE_FEATURES - CHOICE_FEATURES  # where the prompt block starts
U0 = C0 + CHOICE_FEATURES  # the upgrade prompt block
assert obs[C0] == 1 and obs[C0 + 2 + CHOICE_CARDS.index("BURNING_PACT")] == 1 and not obs[C0 + CHOICE_FEATURES:].any()
env.step(CHOOSE_HAND + 1)
assert c.exhaust_pile == ["BASH"] and c.pending_choice is None and env.action_masks()[END_TURN]

# A discard prompt: open by card id.
env, c = choice_env(["HEADBUTT"], ["BASH", "WOUND", "WOUND"])
env.step(0)
m = env.action_masks()
assert m.nonzero()[0].tolist() == sorted(CHOOSE_DISCARD + CARD_IDS.index(x) for x in ("BASH", "WOUND"))
env.step(CHOOSE_DISCARD + CARD_IDS.index("BASH"))
assert c.draw_pile[-1] == "BASH"

# An upgrade prompt (Armaments): only the upgradable slots are open, and the action upgrades that slot.
env, c = choice_env(["ARMAMENTS", "WOUND", "BASH+", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD"])
env.step(0)
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND + 2, CHOOSE_HAND + 3]
obs = _encode(env._combat)
assert obs[U0:U0 + UPGRADE_FEATURES].tolist() == [1, 0, 1]  # the upgrade prompt, asked by Armaments
assert not obs[C0:U0].any() and not obs[U0 + UPGRADE_FEATURES:].any()  # not a hand or discard prompt
env.step(CHOOSE_HAND + 3)
assert c.hand == ["WOUND", "BASH+", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD+"] and c.pending_choice is None

# True Grit+ asks which hand card to exhaust: a hand prompt, with True Grit as its source.
env, c = choice_env(["TRUE_GRIT+", "WOUND", "BASH"])
env.step(0)
obs = _encode(env._combat)
assert obs[C0] == 1 and obs[U0:U0 + UPGRADE_FEATURES].tolist() == [0, 1, 0]

# The colorless prompts (appended actions and the last obs block): each kind's mask holds exactly its legal answers.
from env import CHOOSE_DONE, CHOOSE_DRAW, CHOOSE_GENERATED, CHOOSE_SKIP, COLORLESS_PROMPT_CARDS, N_ACTIONS as CA
assert (CHOOSE_GENERATED, CHOOSE_SKIP, CHOOSE_DRAW, CHOOSE_DONE, CA) == \
    (CHOOSE_DISCARD + len(CARD_IDS), CHOOSE_DISCARD + len(CARD_IDS) + 3, CHOOSE_DISCARD + len(CARD_IDS) + 4,
     CHOOSE_DISCARD + 2 * len(CARD_IDS) + 4, CHOOSE_DISCARD + 2 * len(CARD_IDS) + 5 + 5 * MAX_ENEMIES)
Q0 = COMBAT_OBS - ENCHANT_FEATURES - RELIC_2C_FEATURES - POTION_PROMPT_FEATURES  # the potion prompt block: source, picks left, draw options
P0, NC = Q0 - PROMPT_FEATURES, len(CARD_IDS)
SRC0 = P0 + 3 + 3 * NC
assert PROMPT_FEATURES == 3 + 3 * NC + len(COLORLESS_PROMPT_CARDS) and "STRATAGEM" not in COLORLESS_PROMPT_CARDS


def prompt_obs(env, kind, source):
    obs = _encode(env._combat)
    assert obs.shape == (COMBAT_OBS,) == env.observation_space.shape
    assert obs[P0:P0 + 3].tolist() == [float(kind == k) for k in ("generated", "draw", "hand_multi")]
    assert obs[SRC0:Q0].tolist() == [float(source == s) for s in COLORLESS_PROMPT_CARDS]
    return obs


env, c = choice_env(["DISCOVERY"])  # generated: the 3 options and skip
env.step(0); opts = c.pending_choice["options"]
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_GENERATED, CHOOSE_GENERATED + 1, CHOOSE_GENERATED + 2, CHOOSE_SKIP]
obs = prompt_obs(env, "generated", "DISCOVERY")
assert not obs[C0:P0].any() and obs[P0 + 3:SRC0].sum() == 3
assert [int(np.flatnonzero(obs[P0 + 3 + k * NC:P0 + 3 + (k + 1) * NC])[0]) for k in range(3)] == [CARD_IDS.index(o) for o in opts]
env.step(CHOOSE_GENERATED + 2); assert c.hand == [opts[2]] and c.pending_choice is None and env.action_masks()[END_TURN]
env, c = choice_env(["DISCOVERY"]); env.step(0); env.step(CHOOSE_SKIP); assert c.hand == [] and c.pending_choice is None
env, c = choice_env(["SECRET_TECHNIQUE"], draw=["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "SHRUG_IT_OFF", "DEFEND_IRONCLAD"])  # draw, by id
env.step(0)
assert env.action_masks().nonzero()[0].tolist() == sorted(CHOOSE_DRAW + CARD_IDS.index(x) for x in ("DEFEND_IRONCLAD", "SHRUG_IT_OFF"))
prompt_obs(env, "draw", "SECRET_TECHNIQUE")
env.step(CHOOSE_DRAW + CARD_IDS.index("SHRUG_IT_OFF")); assert c.hand == ["SHRUG_IT_OFF"] and c.pending_choice is None
env, c = choice_env(["SEEKER_STRIKE"], draw=["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH", "ANGER", "SHRUG_IT_OFF"])
env.step(0); opts = c.pending_choice["options"]
assert env.action_masks().nonzero()[0].tolist() == sorted(CHOOSE_DRAW + CARD_IDS.index(x) for x in opts)
prompt_obs(env, "draw", "SEEKER_STRIKE")
env.step(CHOOSE_DRAW + CARD_IDS.index(opts[0])); assert c.hand == [opts[0]] and c.pending_choice is None
env, c = choice_env(["PURITY", "WOUND", "BASH"])  # hand_multi: the hand slots and done
env.step(0)
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND, CHOOSE_HAND + 1, CHOOSE_DONE]
prompt_obs(env, "hand_multi", "PURITY")
env.step(CHOOSE_HAND); assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND, CHOOSE_DONE]
env.step(CHOOSE_DONE); assert c.exhaust_pile == ["WOUND", "PURITY"] and c.hand == ["BASH"] and c.pending_choice is None
env, c = choice_env(["THINKING_AHEAD", "WOUND"], draw=["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"])  # hand, its own source
env.step(0)
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND, CHOOSE_HAND + 1, CHOOSE_HAND + 2]
assert prompt_obs(env, None, "THINKING_AHEAD")[C0] == 1
env.step(CHOOSE_HAND); assert c.draw_pile[-1] == "WOUND"
env, c = choice_env(["ENTROPY"], draw=["STRIKE_IRONCLAD"] * 10)  # Entropy's hand prompt opens at the next turn start
env.step(0); env.step(END_TURN)
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND + i for i in range(5)]
assert prompt_obs(env, None, "ENTROPY")[C0] == 1
env.step(CHOOSE_HAND + 1); assert c.hand[1] != "STRIKE_IRONCLAD" and c.pending_choice is None and env.action_masks()[END_TURN]

# The potion prompt block (plan 2b task 3): which potion asked, a hand_multi's picks left, a draw prompt's offered cards.
from env import POTION_PROMPTS
NP = len(POTION_PROMPTS)
assert POTION_PROMPT_FEATURES == NP + 1 + NC and Q0 + POTION_PROMPT_FEATURES + RELIC_2C_FEATURES + ENCHANT_FEATURES == COMBAT_OBS == _encode(env._combat).shape[0]
env, c = choice_env(["PURITY+"] + ["WOUND"] * 6)  # picks left: 5, then 0.1 less per pick
env.step(0)
left = []
for _ in range(3):
    left.append(round(float(_encode(env._combat)[Q0 + NP]), 6)); env.step(CHOOSE_HAND)
assert left == [0.5, 0.4, 0.3] and not _encode(env._combat)[Q0:Q0 + NP].any()
env, c = choice_env(["SEEKER_STRIKE"], draw=["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH", "ANGER", "SHRUG_IT_OFF"])
env.step(0); opts = c.pending_choice["options"]
obs = _encode(env._combat)
assert np.flatnonzero(obs[Q0 + NP + 1:]).tolist() == sorted(CARD_IDS.index(x) for x in opts) and not obs[Q0:Q0 + NP + 1].any()


def potion_env(pid, hand, draw=None, discard=()):
    env, c = choice_env(hand, discard, draw)
    c.potions = [pid, None, None]
    env._combat = env.client.combat()
    env.step(POTION_ACTION)
    obs = _encode(env._combat)
    assert obs[Q0:Q0 + NP].tolist() == [float(pid == p) for p in POTION_PROMPTS], pid
    return env, c, obs


for pid in ("ATTACK_POTION", "SKILL_POTION", "POWER_POTION", "COLORLESS_POTION"):
    env, c, obs = potion_env(pid, ["BASH"])
    assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_GENERATED, CHOOSE_GENERATED + 1, CHOOSE_GENERATED + 2, CHOOSE_SKIP]
    opts = c.pending_choice["options"]; env.step(CHOOSE_GENERATED)
    assert c.hand == ["BASH", opts[0]] and c.pending_choice is None and env.action_masks()[END_TURN]
for pid in ("GAMBLERS_BREW", "ASHWATER"):
    env, c, obs = potion_env(pid, ["BASH", "WOUND"], draw=["ANGER"] * 3)
    assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND, CHOOSE_HAND + 1, CHOOSE_DONE] and abs(obs[Q0 + NP] - 0.2) < 1e-6
    env.step(CHOOSE_HAND + 1); env.step(CHOOSE_DONE)
    assert c.hand == ["BASH"] + ["ANGER"] * (pid == "GAMBLERS_BREW") and c.pending_choice is None
env, c, obs = potion_env("TOUCH_OF_INSANITY", ["WOUND", "BASH", "ANGER", "STRIKE_IRONCLAD"])  # only the cards that cost energy
assert env.action_masks().nonzero()[0].tolist() == [CHOOSE_HAND + 1, CHOOSE_HAND + 3] and obs[C0] == 1
env.step(CHOOSE_HAND + 1); assert c.cost(c.hand[1]) == 0 and c.pending_choice is None
env, c, obs = potion_env("DROPLET_OF_PRECOGNITION", [], draw=["BASH", "ANGER", "BASH"])
assert env.action_masks().nonzero()[0].tolist() == sorted(CHOOSE_DRAW + CARD_IDS.index(x) for x in ("BASH", "ANGER"))
assert np.flatnonzero(obs[Q0 + NP + 1:]).tolist() == sorted(CARD_IDS.index(x) for x in ("BASH", "ANGER"))
env.step(CHOOSE_DRAW + CARD_IDS.index("ANGER")); assert c.hand == ["ANGER"] and c.draw_pile == ["BASH", "BASH"]
env, c, obs = potion_env("LIQUID_MEMORIES", [], discard=["BASH", "WOUND"])
assert env.action_masks().nonzero()[0].tolist() == sorted(CHOOSE_DISCARD + CARD_IDS.index(x) for x in ("BASH", "WOUND"))
env.step(CHOOSE_DISCARD + CARD_IDS.index("BASH")); assert c.hand == ["BASH"] and c.cost(c.hand[0]) == 0

# Review focus 5: live has no simRelics, so the three cards stay masked and a live pick can't take them.
live = {k: v for k, v in env.client.combat().items() if k != "simRelics"}
live["choice"] = None
live["player"]["hand"] = [card_to_dict(c, 0, True) for c in ("BRAND", "BRAND+", "ARMAMENTS", "TRUE_GRIT+", "ARMAMENTS+", "TRUE_GRIT")]
env._combat = live
assert env.action_masks()[:6 * MAX_ENEMIES:MAX_ENEMIES].tolist() == [False] * 4 + [True] * 2
live["player"]["hand"] = [card_to_dict(x, 0, True) for x in COLORLESS_PROMPT_CARDS + ("STRATAGEM",)]  # Stratagem picks at random
assert env.action_masks()[:8 * MAX_ENEMIES:MAX_ENEMIES].tolist() == [False] * 7 + [True]

# Prompt practice, in decks only and only when asked.
rng = np.random.default_rng(0)
decks = [random_deck(rng, prompt_practice=True) for _ in range(4000)]
assert 0.25 < np.mean([any(x in CHOICE_CARDS for x in d) for d in decks]) < 0.35  # measured 0.297: half the seeded cards are Headbutt/Burning Pact/Brand
assert 0.20 < np.mean(["WOUND" in d for d in decks]) < 0.30
assert all(d.count("WOUND") <= 2 for d in decks)
assert set(CHOICE_CARDS) <= {x for d in decks for x in d}
assert not any("WOUND" in random_deck(rng) for _ in range(500))
print("choice env checks ok")

from run_env import REMOVE, run_maps
obs_map, act_map = run_maps()
renv.reset(seed=1)
assert {s["decision"] for s in fx["run_states"]} == {"path", "pick", "shop", "potion", "event", "rest", "ancient", "deck", "grid"}
from run_env import SLOT_FEATURES
from sim.act import ALL_BOSSES
S0 = len(HEAD_DECISIONS) + 5 + len(CARD_IDS) + len(ALL_BOSSES)  # the offer / shop slots
not_old = np.isin(np.arange(OBS_DIM), obs_map, invert=True)
import copy as _copy
import random
from sim.act import Run as _Run
from sim.events import Option as _Option
_fresh = _Run(random.Random(0)).__dict__
for s in fx["run_states"]:  # g6 states, read by the new env: old inputs and mask carry over, new inputs read 0 off an event
    run = s["run"]
    for k, v in _fresh.items():  # a pickled g6 Run lacks this plan's fields (its Options take the new fields' defaults)
        run.__dict__.setdefault(k, _copy.copy(v))
    renv.run, renv.decision, renv.offered, renv.back = run, s["decision"], s["offered"], s["back"]
    new_obs, new_mask = renv._obs(), renv.action_masks()
    assert np.array_equal(new_obs[obs_map], s["obs"]), s["decision"]
    # New inputs: the new ids' one-hots (absent from g6 states) and the Act 2 events block, which only an open event fills.
    assert not new_obs[not_old & (np.arange(OBS_DIM) < OBS_DIM - EVENT3_OBS)].any(), s["decision"]
    assert s["decision"] == "event" or not new_obs[OBS_DIM - EVENT3_OBS:].any(), s["decision"]
    assert np.array_equal(new_mask[act_map], s["mask"]) and not np.delete(new_mask, act_map).any(), s["decision"]
assert fx["run_obs"].shape == (200, len(obs_map)) and len(obs_map) == 5208 and fx["run_mask"].shape == (200, len(act_map)) == (200, 405)
old_ids = [c for c in CARD_IDS if c not in NEW_CARDS]
assert act_map[REMOVE + old_ids.index("TRUE_GRIT")] == REMOVE + CARD_IDS.index("TRUE_GRIT")
from run_env import EVENT_4, SHOP_THROW  # noqa: E402
assert not {REMOVE + CARD_IDS.index(c) for c in NEW_CARDS} & set(act_map) and not {EVENT_4, SHOP_THROW} & set(act_map)

# All three cards can be picked.
renv.reset(seed=1)
renv.decision, renv.offered = "pick", ["HEADBUTT", "ARMAMENTS", "BRAND"]
m = renv.action_masks()
assert m[PICK] and m[PICK + 1] and m[PICK + 2]

# Choices made in a run's fights reach info, and the report reads them.
from run import choice_report
line = choice_report([{"choice_log": [("BRAND", "WOUND", ("WOUND", "BASH")), ("HEADBUTT", "BASH", ("BASH", "WOUND"))]}])
assert "BRAND: 1 (junk 100% of 1)" in line and "HEADBUTT: 1 (non-basic non-junk 100% of 1)" in line
line = choice_report([{"choice_log": [("HEADBUTT", "WOUND", ("WOUND", "BASH")), ("BRAND", "BASH", ("BASH", "BASH"))]}])
assert "HEADBUTT: 1 (non-basic non-junk 0% of 1)" in line and "BRAND: 1 (junk n=0)" in line
print("run choice checks ok")

# --- rest sites and upgraded cards -----------------------------------------------------------------------
import time
from collections import Counter
from run_env import REST, REST_OPTIONS, SMITH
from sim.act import SHOP_SLOTS
from sim.cards import is_upgraded, upgrade
from sim.relics import UPGRADE_RELICS

assert REST_OPTIONS == ("HEAL", "LIFT", "DIG") and SMITH == REST + 3 and ANCIENT == SHOP_COLORLESS_ACTION + 2 == SMITH + len(CARD_IDS) + 2
U0 = (OBS_DIM - _EO - ANCIENT_OBS - COLORLESS_OBS) - UPGRADE_OBS  # rest flag, Heal/Smith/Lift/Dig available, deck upgraded counts, slot upgraded flags


def enter_rest(env, deck, relics=()):
    """Through the real enter(): the next path step is a rest site."""
    env.reset(seed=1)
    env.run.deck, env.run.hp = list(deck), 30
    env.run.relics |= set(relics)
    node = env.run.choices()[0]
    node.type = "RestSite"
    env.step(PATH + node.col)
    assert env.decision == "rest" and env.run.hp == 30  # entering no longer heals


# The mask is exactly rest_options(), and Smith only the deck's un-upgraded upgradable base ids.
enter_rest(renv, ["BASH", "BASH+", "STRIKE_IRONCLAD+", "WOUND", "DEFEND_IRONCLAD"], ["GIRYA"])
assert renv.run.rest_options() == ["HEAL", "SMITH", "LIFT"]
assert np.flatnonzero(renv.action_masks()).tolist() == [REST, REST + 1] + sorted(SMITH + CARD_INDEX[c] for c in ("BASH", "DEFEND_IRONCLAD"))
o = renv._obs()
assert o.shape == (OBS_DIM,) and o[U0:U0 + 5].tolist() == [1, 1, 1, 1, 0] and not o[:len(HEAD_DECISIONS)].any()
up = o[U0 + 5:U0 + 5 + len(CARD_IDS)]
assert up[CARD_INDEX["BASH"]] == up[CARD_INDEX["STRIKE_IRONCLAD"]] == 0.5 and up.sum() == 1
renv.step(SMITH + CARD_INDEX["BASH"])
assert sorted(renv.run.deck) == ["BASH+", "BASH+", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD+", "WOUND"] and renv.decision == "path"
assert renv.run.hp == 30 and not renv._obs()[U0:U0 + 5].any()
# Nothing to Smith: no Smith actions. Lift counts on Girya; Dig obtains a relic.
enter_rest(renv, ["BASH+", "WOUND"], ["GIRYA", "SHOVEL"])
assert np.flatnonzero(renv.action_masks()).tolist() == [REST, REST + 1, REST + 2]
renv.step(REST + 1)
assert renv.run.relic_state["girya"] == 1 and renv.run.hp == 30
enter_rest(renv, ["BASH"], ["SHOVEL"])
renv.step(REST + 2)
assert renv.run.relic_log[-1][1] == "dig" and renv.decision in ("path", "pick", "potion")
enter_rest(renv, ["BASH"])
assert np.flatnonzero(renv.action_masks()).tolist() == [REST, SMITH + CARD_INDEX["BASH"]]
renv.step(REST)
assert renv.run.hp == 30 + int(renv.run.max_hp * 0.3) and renv.decision == "path"

# A deck holding only "BASH+" removes it by the base id.
renv.reset(seed=1)
renv.decision, renv.run.gold, renv.run.deck = "shop", 1000, ["BASH+", "STRIKE_IRONCLAD"]
renv.run.shop = Shop(["ANGER+", "BASH", None, None, None], [50] * 5, 75)
o = renv._obs()
assert o[S0 + CARD_INDEX["ANGER"]] == 1 and o[S0 + SLOT_FEATURES - 2] == 0.5 and o[S0 + SLOT_FEATURES + CARD_INDEX["BASH"]] == 1
assert o[-_EO - ANCIENT_OBS - COLORLESS_OBS - len(SHOP_SLOTS):-_EO - ANCIENT_OBS - COLORLESS_OBS].tolist() == [1, 0, 0, 0, 0] and renv.action_masks()[SHOP]
renv.step(SHOP_REMOVE)
assert np.flatnonzero(renv.action_masks()).tolist() == sorted(REMOVE + CARD_INDEX[c] for c in ("BASH", "STRIKE_IRONCLAD"))
renv.step(REMOVE + CARD_INDEX["BASH"])
assert renv.run.deck == ["STRIKE_IRONCLAD"] and renv.decision == "shop"
# An upgraded offer: identity at its base id, the flag in its slot, and picking adds the upgraded card.
renv.decision, renv.offered = "pick", ["ANGER", "BASH+", "NOT_A_CARD"]
o = renv._obs()
assert o[S0 + CARD_INDEX["ANGER"]] == 1 and o[S0 + SLOT_FEATURES + CARD_INDEX["BASH"]] == 1
assert o[-_EO - ANCIENT_OBS - COLORLESS_OBS - len(SHOP_SLOTS):-_EO - ANCIENT_OBS - COLORLESS_OBS].tolist() == [0, 1, 0, 0, 0] and renv.action_masks()[PICK + 1] and not renv.action_masks()[PICK + 2]
renv.step(PICK + 1)
assert renv.run.deck[-1] == "BASH+"

# Baseline: Heal below half HP, else Smith the first upgradable non-basic card, else Heal.
brng = __import__("random").Random(0)
enter_rest(renv, ["STRIKE_IRONCLAD", "WOUND", "ANGER+", "INFLAME", "SHRUG_IT_OFF"])
renv.run.hp = renv.run.max_hp // 2
assert runmod.baseline_action(renv, brng, 1) == SMITH + CARD_INDEX["INFLAME"]
renv.run.hp -= 1
assert runmod.baseline_action(renv, brng, 1) == REST
enter_rest(renv, ["STRIKE_IRONCLAD", "BASH", "ANGER+"])
renv.run.hp = renv.run.max_hp
assert runmod.baseline_action(renv, brng, 1) == REST

# Review focus 1: 300 random-policy runs, each deck seeded with 6 upgraded cards (a third also hold 3 upgrade relics), end
# without an exception. Fights count as wins so every run reaches rest sites, shops and Act 2's upgraded offers; a
# third of them first play a real random-policy fight against Thieving Hopper, whose steal leaves the run deck.
t0 = time.time()
fenv, frng, seen = RunPolicyEnv(), np.random.default_rng(5), Counter()
real_play = fenv.play


def win(encounter):
    if frng.integers(3) == 0:
        deck, hp = Counter(fenv.run.deck), fenv.run.hp
        real_play("THIEVING_HOPPER_WEAK")
        stolen = fenv.fight_env.client._combat.stolen
        after = Counter(fenv.run.deck)  # Guilty (Wellspring) leaves after its 5th combat, which can be this one
        assert after == deck - Counter(stolen) - Counter({"GUILTY": deck["GUILTY"] - after["GUILTY"]}) and len(stolen) <= 1, (stolen, deck)
        seen["stolen"] += len(stolen)
        seen["stolen upgraded"] += sum(map(is_upgraded, stolen))
        fenv.run.hp = hp
    fenv.run.fight_hit = bool(frng.integers(2))  # Lava Lamp lights after a fight with no hit
    return True


fenv.play = win
for seed in range(300):
    fenv.reset(seed=seed)
    run = fenv.run
    for i in frng.choice(len(run.deck), 6, replace=False):
        run.deck[i] = upgrade(run.deck[i])
    if seed % 3 == 0:
        for r in frng.choice(sorted(UPGRADE_RELICS), 3, replace=False):
            run.obtain(str(r), "elite")
    obs, done, trunc = fenv._obs(), False, False
    while not (done or trunc):
        mask = fenv.action_masks()
        assert obs.shape == (OBS_DIM,) and obs.min() >= -1 and obs.max() <= 10 and mask.any(), fenv.decision
        a, d = int(frng.choice(np.flatnonzero(mask))), fenv.decision
        seen[d] += 1
        if d == "rest":
            seen["SMITH" if a >= SMITH else REST_OPTIONS[a - REST]] += 1
        elif d == "remove":
            seen["remove upgraded"] += CARD_IDS[a - REMOVE] not in run.deck
        elif d == "pick" and a < PICK + 3:
            seen["pick upgraded"] += is_upgraded(fenv.offered[a - PICK])
        elif d == "shop" and a < SHOP_REMOVE:
            seen["buy upgraded"] += is_upgraded(run.shop.cards[a - SHOP])
        obs, _, done, trunc, info = fenv.step(a)
    assert done and info["cleared"], seed
assert all(seen[k] for k in ("HEAL", "SMITH", "LIFT", "DIG", "remove", "remove upgraded", "pick upgraded", "buy upgraded", "stolen", "stolen upgraded")), seen
print(f"rest and upgrade checks ok ({time.time() - t0:.0f}s for 300 runs: {dict(seen)})")

# A client without set_relics (the live game) never gets a prompt card in a random deck.
from sim.cards import CHOICE_CARDS as _CC
class _Live:
    def __init__(self): self._c = SimClient(seed=0)
    def __getattr__(self, n):
        if n in ("set_relics", "set_potions"): raise AttributeError(n)
        return getattr(self._c, n)
    def set_deck(self, d): self.last = d; self._c.set_deck(d)
_live = _Live()
_e = STS2CombatEnv(client=_live, random_decks=True, prompt_practice=True, heal=False)
for _s in range(60):
    _e.reset(seed=_s)
    assert not set(_live.last) & set(_CC), _live.last
print("live deck strip ok")

# Live run: the game's state fills what the policy reads, and its fallback for unreadable events is safe.
from live import LiveRun, _event_opts, _fallback_option, _shop
from run_env import OBS_DIM as RUN_OBS_DIM

live_env = RunPolicyEnv()
live = LiveRun()
live.sync({"player": {"hp": 50, "maxHp": 80, "gold": 200, "deck": [{"id": "BASH"}, {"id": "NOT_A_SIM_CARD"}],
                      "relics": [{"id": "GORGET"}]}, "potionSlots": ["SPEED_POTION", None, None]})
live.sync_map({"current": {"col": 3, "row": 0}, "boss": "VANTOM_BOSS", "points": [
    {"col": 3, "row": 0, "type": "Ancient", "children": [{"col": 2, "row": 1}, {"col": 4, "row": 1}]},
    {"col": 2, "row": 1, "type": "Monster", "children": [{"col": 3, "row": 16}]},
    {"col": 4, "row": 1, "type": "Unknown", "children": [{"col": 3, "row": 16}]},
    {"col": 3, "row": 16, "type": "Boss", "children": []}]})
live_env.run, live_env.done, live_env.decision, live_env.offered = live, False, "path", []
assert live.deck == ["BASH"] and live_env._obs().shape == (RUN_OBS_DIM,)
assert list(np.flatnonzero(live_env.action_masks())) == [PATH + 2, PATH + 4]
live.shop = _shop({"cards": [{"id": "BASH", "cost": 50}, {"cost": 60}], "relics": [], "potions": []})
live_env.decision = "shop"
assert len(live.shop.cards) == 7 and live.shop.removal_used and live_env.action_masks()[SHOP]
# The mod lists the 5 character slots, then the 2 colorless ones: they map to the colorless actions.
live.shop = _shop({"cards": [{"cost": 50}] * 5 + [{"id": "FINESSE", "cost": 86}, {"id": "SPLASH", "cost": 170}], "relics": [], "potions": []})
from run_env import SHOP_COLORLESS_ACTION
assert live.shop.cards[5:] == ["FINESSE", "SPLASH"] and live.shop.prices[5:] == [86, 170]
assert list(live_env.action_masks()[SHOP_COLORLESS_ACTION:SHOP_COLORLESS_ACTION + 2]) == [True, False]  # Splash: never bought
# Live Options match the sim's (Run.start_event) from the mod's event details: rolled vars, locked / kills flags, card types.
from sim.act import Run as _SimRun  # noqa: E402
from sim.events import Option as _O  # noqa: E402
_opts = lambda keys, locked=(), kills=(): [{"key": k, "locked": i in locked, "kills": i in kills, "proceed": False}  # noqa: E731
                                           for i, k in enumerate(keys)]
assert _event_opts("JUNGLE_MAZE_ADVENTURE", {"vars": {"SoloGold": 140, "JoinForcesGold": 55}, "options": _opts("ab")}, live) == [
    _O(hp_loss=18, gold=140), _O(gold=55)]
live.gold = 120
sim = _SimRun(__import__("random").Random(3))
sim.gold = 120
sim.start_event("TEA_MASTER")
assert _event_opts("TEA_MASTER", {"vars": {"BoneTeaCost": 50, "EmberTeaCost": 150}, "options": _opts("abc", locked=(1,))}, live) == sim.event_opts
sim.start_event("MORPHIC_GROVE")
assert _event_opts("MORPHIC_GROVE", {"vars": {"MaxHp": 5}, "options": _opts("ab")}, live) == sim.event_opts
sim.start_event("WOOD_CARVINGS")
assert _event_opts("WOOD_CARVINGS", {"vars": {}, "options": _opts("abc")}, live) == sim.event_opts
page2 = _opts(["TABLET_OF_TRUTH.pages.DECIPHER_2.options.DECIPHER", "TABLET_OF_TRUTH.pages.DECIPHER.options.GIVE_UP"])
assert _event_opts("TABLET_OF_TRUTH", {"vars": {"DecipherMaxHpLoss": 12, "SmashHPGain": 20}, "options": page2}, live) == [
    _O(max_hp=-12, prompt="random_upgrade", prompt_n=1), _O()] and (live.tablet_page, live.tablet_cost) == (2, 12)
first = _opts(["TABLET_OF_TRUTH.pages.INITIAL.options.DECIPHER_1", "TABLET_OF_TRUTH.pages.INITIAL.options.SMASH"], kills=(0,))
assert _event_opts("TABLET_OF_TRUTH", {"vars": {"DecipherMaxHpLoss": 3, "SmashHPGain": 20}, "options": first}, live) == [
    _O(max_hp=-3, prompt="random_upgrade", prompt_n=1, kills=True), _O(heal=20)] and live.tablet_page == 0
live.potions = [None, "FIRE_POTION", None, "BLOCK_POTION"]
fut = _event_opts("THE_FUTURE_OF_POTIONS", {"vars": {}, "options": _opts("ab"), "cardTypes": [
    {"potion": "FIRE_POTION", "type": "Skill"}, {"potion": "BLOCK_POTION", "type": "Attack"}]}, live)
assert [(x.trade_slot, x.reward_type, x.reward_rarity, x.upgraded) for x in fut] == [(1, "Skill", "COMMON", True), (3, "Attack", "COMMON", True)]
opt = lambda key, **kw: {"key": key, "locked": False, "kills": False, **kw}
assert _fallback_option([opt("A"), opt("B.LEAVE")]) == 1
assert _fallback_option([opt("A", kills=True), opt("B")]) == 1
assert _fallback_option([opt("A"), opt("B", relic="GORGET")]) == 1
# Upgrades: "X+" ids from the upgraded flag, the live rest mask, and removal taking the plain copy first (Run.remove).
from live import _removal_index
from run_env import REST, SMITH
live.sync({"player": {"hp": 50, "maxHp": 80, "gold": 200, "relics": [], "deck": [
    {"id": "BASH", "upgraded": True}, {"id": "STRIKE_IRONCLAD", "upgraded": True}, {"id": "STRIKE_IRONCLAD", "upgraded": False}]},
    "potionSlots": [None] * 3})
assert live.deck == ["BASH+", "STRIKE_IRONCLAD+", "STRIKE_IRONCLAD"]
live.rest_opts, live_env.decision = ["HEAL", "SMITH", "HATCH"], "rest"
assert list(np.flatnonzero(live_env.action_masks())) == [REST, SMITH + CARD_INDEX["STRIKE_IRONCLAD"]]
assert _shop({"cards": [{"id": "BASH", "upgraded": True, "cost": 50}], "relics": [], "potions": []}).cards[0] == "BASH+"
assert _removal_index(["STRIKE_IRONCLAD", "BASH", "STRIKE_IRONCLAD"], [True, False, False], "STRIKE_IRONCLAD") == 2
assert _removal_index(["STRIKE_IRONCLAD", "BASH"], [True, False], "STRIKE_IRONCLAD") == 0
assert _removal_index(["BASH"], [False], "INFLAME") == 0 and _removal_index(["BASH"], [False], None) == 0
print("live run mapping ok")

# --- colorless cards in the run ---------------------------------------------------------------------------
from sim.act import SHOP_COLORLESS
from sim.cards import COLORLESS, NOT_BUYABLE
BUY = [c for c in COLORLESS if c not in NOT_BUYABLE]

# 300 runs with a random legal policy and 4 random colorless cards in each deck finish without an exception.
renv, rng = RunPolicyEnv(), np.random.default_rng(7)
for seed in range(300):
    renv.reset(seed=seed)
    renv.run.deck += [BUY[i] for i in rng.integers(len(BUY), size=4)]
    obs, done, trunc = renv._obs(), False, False
    while not (done or trunc):
        mask = renv.action_masks()
        assert mask.any() and not mask[SHOP_COLORLESS_ACTION:ANCIENT][[c in NOT_BUYABLE for c in renv.run.shop.cards[5:]]].any() if renv.decision == "shop" else mask.any()
        obs, _, done, trunc, _ = renv.step(int(rng.choice(np.flatnonzero(mask))))
    assert done and not trunc, seed

# The colorless slots are bought by their own actions, shown in the appended obs, and Splash is masked out.
renv.reset(seed=1)
renv.decision, renv.run.gold = "shop", 1000
renv.run.shop = Shop(["BASH", None, None, None, None, "SPLASH", "MAYHEM"], [50] * 5 + [86, 172], 75)
m = renv.action_masks()
assert not m[SHOP_COLORLESS_ACTION] and m[SHOP_COLORLESS_ACTION + 1] and m[SHOP]
o = renv._obs()[-_EO - ANCIENT_OBS - COLORLESS_OBS:-_EO - ANCIENT_OBS].reshape(2, -1)
assert o[0, CARD_INDEX["SPLASH"]] == 1 and abs(o[1, -3] - 1.72) < 1e-6 and o[1, -2] == 1 and o[1, CARD_INDEX["MAYHEM"]] == 1
renv.step(SHOP_COLORLESS_ACTION + 1)
assert renv.run.deck[-1] == "MAYHEM" and renv.run.gold == 1000 - 172 and renv.run.shop.cards[6] is None
print("colorless run env checks ok")

# AutoSpireClient never resends an /exec POST that may have reached the game (read timeout); it retries a failed
# connection, and GETs as before.
import requests as _rq
import client as _client
calls = []
def _fake(exc):
    def request(method, url, **kw):
        calls.append(method)
        raise exc
    return request
_real, c = _client.requests.request, _client.AutoSpireClient(retries=3)
try:
    for exc, method, want in ((_rq.ReadTimeout(), "POST", 1), (_rq.ConnectionError(), "POST", 3), (_rq.ReadTimeout(), "GET", 3)):
        calls.clear()
        _client.requests.request = _fake(exc)
        try:
            c.exec("choose 0", settle=0) if method == "POST" else c.state()
        except _rq.RequestException:
            pass
        assert calls == [method] * want, (exc, calls)
finally:
    _client.requests.request = _real
print("client retry checks ok")

# Training decks: upgrades, Armaments, colorless cards; every copy of a stackable power is observed.
import hashlib
import numpy as np
from env import COLORLESS_PROMPT_CARDS, _power, random_deck
from sim.cards import COLORLESS, NOT_BUYABLE, UPGRADABLE, base_id, is_upgraded
_rng = np.random.default_rng(0)
_decks = [random_deck(_rng) for _ in range(2000)]
_ups = [is_upgraded(c) for d in _decks for c in d if base_id(c) in UPGRADABLE]
assert 0.17 < sum(_ups) / len(_ups) < 0.23, sum(_ups) / len(_ups)
assert any("ARMAMENTS" in d for d in _decks)
_col = sum(any(base_id(c) in COLORLESS for c in d) for d in _decks) / 2000
assert 0.45 < _col < 0.55, _col
assert not any(base_id(c) in NOT_BUYABLE or (is_upgraded(c) and base_id(c) not in UPGRADABLE) for d in _decks for c in d)
_pp = [c for _ in range(500) for c in random_deck(_rng, prompt_practice=True)]
assert any(c in COLORLESS_PROMPT_CARDS for c in _pp) and any(base_id(c) == "ARMAMENTS" for c in _pp)
_e = lambda *ps: {"powers": [{"name": n, "amount": a} for n, a in ps]}
assert _power(_e(("RollingBoulderPower", 5), ("RollingBoulderPower", 10)), "RollingBoulderPower") == 15
assert _power(_e(("TheBombPower", 3), ("TheBombPower", 1)), "TheBombPower") == 1
assert _power(_e(("PanachePower", 3), ("AutomationPower", 2)), "PanachePower") == 3 and _power(_e(), "TheBombPower") == 0
_c = {"player": {"hp": 50, "maxHp": 80, "block": 0, "energy": 3, "hand": [], "powers": [{"name": n, "amount": a} for n, a in
      [("AutomationPower", 2), ("PanachePower", 3), ("RollingBoulderPower", 5), ("TheBombPower", 3), ("StrengthPower", 2)]]},
      "enemies": [{"isAlive": True, "hp": 40, "maxHp": 40, "block": 0, "powers": [{"name": "VulnerablePower", "amount": 2}], "intents": []}]}
assert hashlib.md5(np.asarray(_encode(_c))[combat_maps()[0]].tobytes()).hexdigest() == "10451e49696fcda614f7e8f067daa559"  # the g6 projection (Act 2 events plan: combat_maps now map g6): equal to this vector's full md5 at 69a011d, whose own g5 projection was 126a1e036088cd7aab8d02712a240d8f, so no value moved. Before (Act 1 events plan): the g5 projection equal to the full md5 at 493e452, whose own g4 projection was be9deff01a1036605316c0dc3d9f7ff1. Before: the g4 projection is unchanged by the enchantments plan; re-recorded for plan 2c task 5 (Kindle counter and potion slots 5-9 appended as the last obs columns; the md5 before was 9f21a7a0ba20395903063318483281a2). Before, for plan 2c task 3 (Dolly's Mirror, Dingy Rug and Lasting Candy modeled again: +3 relic ids; the md5 before was 317e06d3c9a9b5d28890056a042e8e2d). Before, for plan 2c task 2 (+65 relic ids, +2 relic prompt sources; 9f21a7a0 before Dolly's Mirror, Dingy Rug and Lasting Candy went inert; was 7479165cc57a5cb2e422225b73303206). Before, for plan 2c task 1 (+19 card ids, Shaped Rock, CorruptionPower; the md5 before was fbdc3d10cbd7cf531d1c476704f873db). Earlier: re-recorded for plan 2b task 4 (+5 status card ids; the md5 before was 7b0eb826bb10abb6e432e99d50fc48f9). Earlier: re-recorded when the potion ids went from 12 to 48, for plan 2b task 2 (+7 player and 2 x 6 enemy powers) and task 3 (+153 potion prompt columns, the last); each time the values are unchanged (the old md5s fdb31545... and 72e91298... are this vector minus the new columns)
print("training deck checks ok")

# Potions in the run (plan 2b task 5).
from sim.potions import ANY_TIME, POTIONS, POTION_IDS as _PIDS
from env import random_potions as _rp, STS2CombatEnv as _CE
from run_env import take_fight_results

# The DRINK mask: exactly the ANY_TIME potions (Blood only when hurt); CombatOnly never, Fairy never, at any HP.
renv.reset(seed=3)
renv.decision = "path"
for pid in _PIDS:
    renv.run.potions, renv.run.max_hp, renv.run.hp = [pid, None, None], 80, 40
    assert bool(renv.action_masks()[DRINK]) == (pid in ANY_TIME), pid
    renv.run.hp = 80
    assert bool(renv.action_masks()[DRINK]) == (pid in ANY_TIME and pid != "BLOOD_POTION"), pid
assert POTIONS["FAIRY_IN_A_BOTTLE"] == "auto"
renv.run.potions, renv.run.hp, renv.run.max_hp = ["FRUIT_JUICE", None, None], 40, 80
renv.step(DRINK)
assert (renv.run.hp, renv.run.max_hp) == (45, 85) and renv.used["FRUIT_JUICE"] == 1
renv.run.potions = [None, "ENTROPIC_BREW", None]
renv.step(DRINK + 1)
assert None not in renv.run.potions and renv.used["ENTROPIC_BREW"] == 1

# Every pool potion can be taken from a reward and bought in a shop.
for pid in _PIDS:
    renv.reset(seed=4)
    renv.decision, renv.run.potion_drop = "potion", pid
    assert renv.action_masks()[POTION_TAKE]
    renv.decision, renv.run.gold = "shop", 1000
    renv.run.shop = Shop([None] * 5, [50] * 5, 75, potions=[pid, None, None], potion_prices=[50, 0, 0])
    assert renv.action_masks()[SHOP_POTION], pid

# A potion gained mid-fight (Alchemize, Entropic Brew) is in run.potions after the fight.
from sim.act import Run
import random as _random
for pid in ("ENTROPIC_BREW",):
    ce = _CE(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False, episodes_per_restart=10**9)
    ce._episode_count = 1
    ce.potions = [pid, None, None]
    ce.reset(seed=0)
    ce.step(POTION_ACTION)
    combat = ce.client._combat
    assert None not in combat.potions
    run = Run(_random.Random(0))
    take_fight_results(run, combat)
    assert run.potions == list(combat.potions) and None not in run.potions

# random-deck potions never include Fairy in a Bottle, and cover the rest.
_prng, _got = np.random.default_rng(0), set()
for _ in range(3000):
    _got |= set(_rp(_prng, 5))
assert _got == set(_PIDS) - {"FAIRY_IN_A_BOTTLE"}, set(_PIDS) - _got

# 300 runs with a random legal policy, starting with 3 random potions, finish without an exception.
renv, rng = RunPolicyEnv(), np.random.default_rng(11)
for seed in range(300):
    renv.reset(seed=seed)
    renv.run.potions = [str(p) for p in rng.choice(_PIDS, 3)]
    done, trunc = False, False
    while not (done or trunc):
        _, _, done, trunc, _ = renv.step(int(rng.choice(np.flatnonzero(renv.action_masks()))))
    assert done and not trunc, seed
print("potions in the run ok")


# --- plan 2c task 5: Neow and Ancient choices, relic prompts, ten potion slots -------------------------------------------
from env import POTION_CAP, POTION_ACTION_2, MAX_POTION_SLOTS, potion_action
from run_env import POTION_INDEX, DRINK_3, PICK_4, PICK_REROLL, PICK_SACRIFICE, POTION_TAKE_3, REST_KINDLE, drink_slot, potion_take_slot
from sim.cards import ETERNAL


def fresh(seed=0, **kw):
    env = _RealEnv(**kw)
    env.reset(seed=seed)
    return env


def choose_relic(env, relic):
    env.run.ancient_opts[0] = relic
    env.step(ANCIENT)


# A run opens on Neow: exactly 3 legal actions, the same ones across two envs with one seed; one observation size in both envs.
env = fresh(3)
assert env.decision == "ancient" and np.flatnonzero(env.action_masks()).tolist() == [ANCIENT, ANCIENT + 1, ANCIENT + 2]
assert env._obs().shape == (OBS_DIM,) and env._obs()[-_EO - ANCIENT_OBS] == 1 and env._obs()[-_EO - ANCIENT_OBS + 1] == 1  # the ancient flag and NEOW
assert fresh(3).run.ancient_opts == env.run.ancient_opts
cenv = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False)
assert cenv.reset(seed=0)[0].shape == (COMBAT_OBS,) == cenv.observation_space.shape and cenv.action_masks().shape == (COMBAT_ACTIONS,)

# The Ancient observation block: option relic one-hots, then (on a deck prompt) the kind and picks left / 5.
env = fresh(3)
o, base = env._obs(), len(env._obs()) - _EO - ANCIENT_OBS
env.run.ancient_opts[:] = ["PRECISE_SCISSORS", "GOLDEN_PEARL", "LAVA_ROCK"]
o = env._obs()[base:]
for i, r in enumerate(env.run.ancient_opts):
    assert o[1 + 5 + i * len(RELIC_IDS):1 + 5 + (i + 1) * len(RELIC_IDS)].argmax() == RELIC_IDS.index(r) and o[1 + 5 + i * len(RELIC_IDS):1 + 5 + (i + 1) * len(RELIC_IDS)].sum() == 1
env.step(ANCIENT)  # Precise Scissors: remove 1
o = env._obs()[base:]; d = 1 + 5 + 3 * len(RELIC_IDS)
assert env.decision == "deck" and o[d] == 1 and o[d + 1] == 1 and o[d + 2:d + 6].sum() == 0 and o[d + 6] == 1 / 5

# Precise Scissors: a "deck" decision where only removable cards are legal (Greed is Eternal); removing leaves for the path.
env = fresh()
env.run.deck.append("GREED")
choose_relic(env, "PRECISE_SCISSORS")
assert env.decision == "deck" and env.run.deck_prompt == ("remove", 1)
legal = {CARD_IDS[i - REMOVE] for i in np.flatnonzero(env.action_masks())}
assert legal == set(env.run.deck) - ETERNAL and "GREED" not in legal
o = env._obs()
assert o[-_EO - ANCIENT_OBS + 1 + 5 + 3 * len(RELIC_IDS)] == 1  # the deck flag
n = len(env.run.deck)
env.step(REMOVE + CARD_INDEX["STRIKE_IRONCLAD"])
assert env.decision == "path" and len(env.run.deck) == n - 1

# Precarious Shears with one removable card: the prompt ends after it and the 16 damage lands.
env = fresh()
env.run.deck[:] = ["BASH", "GREED"]
hp = env.run.hp
choose_relic(env, "PRECARIOUS_SHEARS")
assert env.decision == "deck" and env.run.shears_damage == 16
env.step(REMOVE + CARD_INDEX["BASH"])
assert env.decision == "path" and env.run.hp == hp - 16 and env.run.shears_damage == 0 and env.run.deck_prompt is None

# A death as a deck prompt closes ends the run with a readable obs (retrain 4 stage B crashed reading the closed prompt).
env = fresh()
env.run.deck[:], env.run.hp = ["BASH", "GREED"], 10
choose_relic(env, "PRECARIOUS_SHEARS")
o, rew, done, trunc, info = env.step(REMOVE + CARD_INDEX["BASH"])  # the Shears' 16 lands as its prompt closes
assert done and env.run.hp <= 0
env = fresh()
env.run.deck[:] = ["BASH", "GREED"]
choose_relic(env, "PRECARIOUS_SHEARS")
env.run.shears_damage, env.run.upgrade_damage = 0, env.run.hp
env.run.pending.append(("deck", ("upgrade", 1)))  # queued behind it: nothing upgradable, so it closes unopened and kills
o, rew, done, trunc, info = env.step(REMOVE + CARD_INDEX["BASH"])
assert done and env.run.hp <= 0

# Glass Eye queues 5 card picks (the 5th is rare), then the path.
env = fresh()
choose_relic(env, "GLASS_EYE")
for _ in range(5):
    assert env.decision == "pick"
    env.step(PICK + 3)
assert env.decision == "path"

# Driftwood: the first card reward of a fight can be rerolled once; Pael's Wing can sacrifice any card reward.
env = fresh(5)
env.run.relics |= {"DRIFTWOOD", "PAELS_WING"}
env.decision, env.room = "path", "Monster"
env.after_fight(True)
assert env.decision == "pick" and env.action_masks()[PICK_REROLL] and env.action_masks()[PICK_SACRIFICE]
first = list(env.offered)
env.step(PICK_REROLL)
assert env.decision == "pick" and env.offered != first and not env.action_masks()[PICK_REROLL]
assert env._obs()[-_EO - ANCIENT_OBS + 1 + 5 + 3 * len(RELIC_IDS) + 1 + 5 + 1 + len(CARD_INDEX) + 1] == 0  # reroll gone from the obs
env.step(PICK_SACRIFICE)
assert env.run.relic_state["pael_wing"] == 1 and env.decision in ("path", "potion") and len(env.run.deck) == 10, (env.decision, len(env.run.deck))
env = fresh()
assert not env.action_masks()[PICK_REROLL] and not env.action_masks()[PICK_SACRIFICE]

# Lasting Candy's 4th card is pickable.
env = fresh()
env.decision, env.offered = "pick", ["HEADBUTT", "ARMAMENTS", "BRAND", "INFLAME"]
assert env.action_masks()[PICK_4] and env.action_masks()[PICK + 2] 
FOURTH = -_EO - ANCIENT_OBS + 1 + 5 + 3 * len(RELIC_IDS) + 1 + 5 + 1
assert env._obs()[FOURTH + CARD_INDEX["INFLAME"]] == 1 and env._obs()[FOURTH:FOURTH + len(CARD_INDEX) + 1].sum() == 1
env.step(PICK_4)
assert env.run.deck[-1] == "INFLAME" and env.decision == "path"

# Pumpkin Candle: Kindle is a rest option.
env = fresh()
env.run.relics.add("PUMPKIN_CANDLE")
env.decision = "rest"
assert env.action_masks()[REST_KINDLE]
env.step(REST_KINDLE)
assert env.run.relic_state["kindle"] == 5 and env._obs()[-_EO - (POTION_CAP - MAX_POTION_SLOTS) * len(POTION_IDS) - 1] == 1

# Ten potion slots (Review Focus 4): a potion in slot 9 shows in the run obs and the combat obs, and is drunk by DRINK_3.
env = fresh()
for relic in ("POTION_BELT", "PHIAL_HOLSTER", "ALCHEMICAL_COFFER"):
    env.run.obtain(relic, "test")
env.decision = "path"
assert len(env.run.potions) == POTION_CAP
env.run.potions[:] = [None] * 9 + ["BLOOD_POTION"]  # the Coffer filled them
env.run.hp = 20
assert drink_action(9) == DRINK_3 + 4 and drink_slot(drink_action(9)) == 9 and env.action_masks()[drink_action(9)]
assert [drink_slot(drink_action(i)) for i in range(10)] == list(range(10)) and len({drink_action(i) for i in range(10)}) == 10
o = env._obs()
assert o[-_EO - len(POTION_IDS):-_EO][POTION_INDEX["BLOOD_POTION"]] == 1
cenv = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False)
cenv.potions, cenv.relics, cenv.relic_state = list(env.run.potions), env.run.relics, env.run.relic_state
cobs, _ = cenv.reset(seed=0)
assert cobs.shape == (COMBAT_OBS,) and cobs[-ENCHANT_FEATURES - len(POTION_IDS):-ENCHANT_FEATURES][POTION_INDEX["BLOOD_POTION"]] == 1
assert cenv.action_masks()[potion_action(9)] and not cenv.action_masks()[potion_action(8)]
cenv.step(potion_action(9))
assert cenv._combat["potionSlots"][9] is None
env.step(drink_action(9))
assert env.run.potions[9] is None and env.run.hp > 20
env.decision, env.run.potion_drop = "potion", "WEAK_POTION"
assert env.action_masks()[potion_take_action(9)] and potion_take_slot(potion_take_action(9)) == 9 and POTION_TAKE_3 == potion_take_action(5)
env.step(potion_take_action(9))
assert env.run.potions[9] == "WEAK_POTION"

# Sozu: no potion take or buy is ever legal.
env = fresh()
env.run.relics.add("SOZU")
env.decision, env.run.potion_drop = "potion", "WEAK_POTION"
assert not env.action_masks()[POTION_TAKE:POTION_SKIP].any() and env.action_masks()[POTION_SKIP]
env.run.shop = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75)
env.run.shop.potions, env.run.shop.potion_prices, env.decision, env.run.gold = ["WEAK_POTION"] * 3, [10] * 3, "shop", 500
assert not env.action_masks()[SHOP_POTION:SHOP_POTION + 3].any()

# Act 2 opens on its Ancient, after the boss's card pick.
env = fresh(2)
env.step(ANCIENT)
env.decision, env.room = "path", "Boss"
env.run.act = 0
env.after_fight(True)
assert env.run.act == 1 and env.decision == "pick"
while env.decision in ("pick", "potion"):
    env.step(PICK + 3 if env.decision == "pick" else POTION_SKIP)
assert env.decision == "ancient" and env.run.ancient in ("OROBAS", "PAEL", "TEZCATARA", "DARV")
env.step(ANCIENT + 1)
assert env.decision in ("path", "pick", "deck")

# 200 random-policy runs: every prompt is answered (nothing left open at a path decision), no hang, no exception.
rng = np.random.default_rng(21)
stuck = 0
for seed in range(200):
    env = fresh(seed)
    done = trunc = False
    while not (done or trunc):
        if env.decision == "path":
            assert env.run.deck_prompt is None and env.run.shears_damage == 0 and not env.run.pending, seed
        mask = env.action_masks()
        assert mask.any(), (seed, env.decision)
        obs, _, done, trunc, _ = env.step(int(rng.choice(np.flatnonzero(mask))))
        assert obs.shape == (OBS_DIM,)
    stuck += trunc
assert stuck == 0, stuck
# Shop removal never offers an Eternal curse (Run.remove asserts on it).
env = fresh()
env.run.deck.append("GREED")
env.decision, env.run.gold = "remove", 500
env.run.shop = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75)
m = env.action_masks()
assert not m[REMOVE + CARD_INDEX["GREED"]] and m[REMOVE + CARD_INDEX["STRIKE_IRONCLAD"]]
env.step(REMOVE + CARD_INDEX["STRIKE_IRONCLAD"])
print("relic run env checks ok")

# --- Plan 2026-11-28-enchantments, Task 4: enchantments in both observations, the enchant prompt, Clone, Eternal removal ---
import random as _random
from run_env import ENCHANT_OBS, ENCHANT_DONE, REST_CLONE, REMOVE, CARD_INDEX, OBS_DIM as RUN_OBS, N_ACTIONS as RUN_ACTIONS
from run_env import SHOP_RELICS, SHOP_SLOTS
from sim.cards import enchanted, enchantment
from sim.engine import SimCombat
from run_env import EVENT3_OBS as _E3  # noqa: E402
assert RUN_OBS == 4100 + 10 * (1 + SHOP_RELICS + 3) + ENCHANT_OBS + 4 * (9 + 2) + 4 * (1 + SHOP_RELICS + 3) + EVENT2_OBS + 4 * (9 + 2) + 6 * (1 + SHOP_RELICS + 3) + 14 + _E3 and RUN_ACTIONS == 394 + 2 + 2 * 4 + 1 + 2 * 4 + 2  # + the Act 1 events plan: 4 card ids (9 one-hots, 2 colorless slots), 4 relics, the events block, EVENT_3; + the Act 2 events plan: 4 card ids, 6 relics, Foul Potion in 14 potion one-hots, its events block, EVENT_4, SHOP_THROW
assert ENCHANT_OBS == len(ENCHANTMENTS) + 1 + len(ENCHANTMENTS) + 1 + 1 + len(SHOP_SLOTS) * len(ENCHANTMENTS)
SH = ENCHANTMENTS.index("SHARP")
sc = SimCombat(rng=_random.Random(0)); sc.fight("MAWLER_NORMAL"); sc.hand = [enchanted("STRIKE_IRONCLAD", "SHARP", 3)]
o = _encode(sc.combat_dict()); b0 = COMBAT_OBS - ENCHANT_FEATURES
assert o[b0 + SH] == 1 and o[b0 + len(ENCHANTMENTS)] == 3 / 5 and not o[b0 + len(ENCHANTMENTS) + 1:].any()
E0 = RUN_OBS - _E3 - EVENT2_OBS - ENCHANT_OBS
renv.reset(seed=1); r = renv.run; r.obtain("GNARLED_HAMMER", "t"); assert r.next_reward() == ("deck", ("enchant", 3))
renv.decision = "deck"; o, m = renv._obs(), renv.action_masks()
assert o[E0 + len(ENCHANTMENTS)] == 1 and o[E0 + len(ENCHANTMENTS) + 1 + SH] == 1 and o[E0 + 2 * len(ENCHANTMENTS) + 1] == 3 / 5
assert m[ENCHANT_DONE] and m[REMOVE + CARD_INDEX["BASH"]] and not m[REMOVE + CARD_INDEX["DEFEND_IRONCLAD"]]
renv.step(REMOVE + CARD_INDEX["BASH"]); assert renv.decision == "deck"
renv.step(ENCHANT_DONE); assert renv.run.deck_prompt is None and sum(enchantment(c) == ("SHARP", 3) for c in renv.run.deck) == 1
renv.decision = "path"; assert renv._obs()[E0 + SH] == 0.5  # deck counts, 0.5 per copy like the deck block
renv.run.relics.add("PAELS_GROWTH"); renv.decision = "rest"
assert renv.action_masks()[REST_CLONE] and renv._obs()[E0 + 2 * len(ENCHANTMENTS) + 2] == 1
renv.decision, renv.offered = "pick", [enchanted("STRIKE_IRONCLAD", "SWIFT", 1), "BASH", "ANGER"]
assert renv._obs()[E0 + 2 * len(ENCHANTMENTS) + 3 + ENCHANTMENTS.index("SWIFT")] == 1
renv.reset(seed=1); r = renv.run; r.shop = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75); r.gold = 500
r.deck = [enchanted("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1), "STRIKE_IRONCLAD"]; renv.decision = "remove"
assert renv.action_masks()[REMOVE + CARD_INDEX["STRIKE_IRONCLAD"]]
renv.step(REMOVE + CARD_INDEX["STRIKE_IRONCLAD"]); assert [enchantment(c) for c in r.deck] == [("TEZCATARAS_EMBER", 1)]  # the Eternal one stays
renv.decision = "remove"; assert not renv.action_masks()[REMOVE + CARD_INDEX["STRIKE_IRONCLAD"]]
print("enchantment run env checks ok")
# run.py's baseline never takes a masked action: with every Strike Eternal (Nutritious Soup) it doesn't remove a Strike.
import random as _r2
from run import baseline_action
renv.reset(seed=1); r = renv.run; r.shop = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75); r.gold = 500
r.deck = [enchanted("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1), "DEFEND_IRONCLAD"]
for d in ("shop", "remove"):
    renv.decision = d
    assert renv.action_masks()[baseline_action(renv, _r2.Random(0), 1)], d
print("baseline mask checks ok")
# Final review 3: a stolen enchanted copy leaves the deck by identity; a stolen plain id takes a plain copy, not the enchanted one.
from types import SimpleNamespace as _NS
from run_env import take_fight_results
x = enchanted("STRIKE_IRONCLAD", "SHARP", 3)
for stolen, left in (([x], [None]), (["STRIKE_IRONCLAD"], [("SHARP", 3)])):
    renv.reset(seed=1); r = renv.run; r.deck = [x, "STRIKE_IRONCLAD"]
    take_fight_results(r, _NS(lamp_hit=False, player_hp=r.hp, player_max_hp=r.max_hp, potions=list(r.potions), stolen=stolen, gold_gained=0))
    assert [enchantment(c) for c in r.deck] == left, (stolen, r.deck)
print("stolen enchanted card checks ok")


# --- Act 2 events plan, Task 4: the Act 2 events block, EVENT_4, SHOP_THROW, the knight fight ---
from run_env import DRINK, EVENT_4, EXT_FEATURES, NEW_EVENTS, OPTION_FEATURES, SHOP_THROW, event_action  # noqa: E402
from run_env import EVENT3_OBS, POTION_INDEX, RELIC_INDEX  # noqa: E402
from sim.act import QUEST_CARD  # noqa: E402
from sim.events import ACT1_EVENTS, MODELED_EVENTS  # noqa: E402
N1 = RUN_OBS - EVENT3_OBS
X0 = N1 + len(NEW_EVENTS) + OPTION_FEATURES  # the per-slot extension fields
assert NEW_EVENTS == MODELED_EVENTS[21:] and len(NEW_EVENTS) == 16 and EVENT_4 == RUN_ACTIONS - 2 and SHOP_THROW == RUN_ACTIONS - 1
assert [event_action(i) for i in range(4)] == [EVENT, EVENT + 1, EVENT_3, EVENT_4]
TRADE4 = {"ANCHOR", "VAJRA", "PEN_NIB", "NUNCHAKU", "BOOK_OF_FIVE_RINGS"}


def enter_act2(env, name, gold=300, hp=40, seed=11):
    env.reset(seed=seed)
    env.run.next_act()
    env.run.ancient, env.decision = None, "path"
    env.run.relics |= TRADE4
    enter_event(env, name, gold=gold, hp=hp)


# Old inputs: at every Act 2 event the Act 1 one-hot is zero and its 3 slots describe the first 3 options; the new block holds the
# event's one-hot, the 4th slot and every slot's relic / potion fields; the mask is exactly the available options.
renv = RunPolicyEnv()
for name in NEW_EVENTS:
    enter_act2(renv, name)
    assert renv.decision == "event" and renv.run.event == name, name
    opts, m, o = renv.run.event_opts, renv.action_masks(), renv._obs()
    assert [m[event_action(i)] for i in range(len(opts))] == [x.available for x in opts] and m.sum() == sum(x.available for x in opts), name
    assert not o[N0:N0 + len(ACT1_EVENTS)].any() and o[N1 + NEW_EVENTS.index(name)] == 1 and o[N1:N1 + 16].sum() == 1, name
    for i, x in enumerate(opts[:3]):
        slot = o[N0 + len(ACT1_EVENTS) + i * OPTION_FEATURES:][:OPTION_FEATURES]
        assert slot[0] == x.available and np.isclose(slot[1], x.hp_loss / 80) and np.isclose(slot[2], np.clip(x.gold / 200, -1, 10)), (name, i)
    fourth = o[N1 + 16:N1 + 16 + OPTION_FEATURES]
    assert (fourth[0] == opts[3].available) if len(opts) > 3 else not fourth.any(), name
    for i, x in enumerate(opts):
        ext = o[X0 + i * EXT_FEATURES:X0 + (i + 1) * EXT_FEATURES]
        want = np.zeros(EXT_FEATURES)
        if x.relic == "BAG":
            want[len(RELIC_IDS)] = 1
        elif x.relic:
            want[RELIC_INDEX[x.relic]] = 1
        if x.relic_lost:
            want[len(RELIC_IDS) + 1 + RELIC_INDEX[x.relic_lost]] = 1
        want[2 * len(RELIC_IDS) + 1:2 * len(RELIC_IDS) + 3] = (x.relic_n if x.relic else 0) / 2, x.downgrade
        if x.potion:
            want[2 * len(RELIC_IDS) + 3 + POTION_INDEX[x.potion]] = 1
        assert np.allclose(ext, want), (name, i)
    assert not m[DRINK:DRINK + 3].any() and not m[SHOP_THROW]  # Review Focus 1: no potion use or discard during any event
enter_act2(renv, "RANWID_THE_ELDER")
o = renv._obs()
assert o[X0 + 2 * EXT_FEATURES + len(RELIC_IDS) + 1 + RELIC_INDEX[renv.run.event_opts[2].relic_lost]] == 1
assert o[X0 + 2 * EXT_FEATURES + 2 * len(RELIC_IDS) + 1] == 1  # 2 bag relics
enter_act2(renv, "POTION_COURIER")
assert renv._obs()[X0 + 2 * len(RELIC_IDS) + 3 + POTION_INDEX["FOUL_POTION"]] == 1
enter_act2(renv, "COLOSSAL_FLOWER", hp=60)
renv.step(EVENT + 1)
assert renv.decision == "event" and renv._obs()[RUN_OBS - 1] == 0.5 and renv.run.hp == 55
print("act 2 event obs checks ok")

# EVENT_4: only Wongos' Leave (or a paid option at 300 gold) reaches it; it downgrades a card.
enter_act2(renv, "WELCOME_TO_WONGOS", gold=150)
m = renv.action_masks()
assert m[EVENT] and not m[EVENT + 1] and not m[EVENT_3] and m[EVENT_4]
renv.run.deck[0] = "STRIKE_IRONCLAD+"
renv.step(EVENT_4)
assert renv.decision == "path" and "STRIKE_IRONCLAD+" not in renv.run.deck
enter_act2(renv, "WELCOME_TO_WONGOS", gold=300)
assert renv.action_masks()[EVENT_3]
renv.step(EVENT_3)
assert "WONGOS_MYSTERY_TICKET" in renv.run.relics and renv.run.gold == 0
enter_act2(renv, "BUGSLAYER")
assert not renv.action_masks()[EVENT_4]

# SHOP_THROW: only in a shop, with a Foul Potion held; +100 gold, the potion gone, still in the shop.
renv.reset(seed=1)
renv.run.shop, renv.run.last_room, renv.decision, renv.run.gold = Shop(["NOT_A_CARD"] * 5, [50] * 5, 75), "Shop", "shop", 0
assert not renv.action_masks()[SHOP_THROW]
renv.run.potions[1] = "FOUL_POTION"
assert renv.action_masks()[SHOP_THROW]
renv.step(SHOP_THROW)
assert renv.decision == "shop" and renv.run.gold == 100 and "FOUL_POTION" not in renv.run.potions and not renv.action_masks()[SHOP_THROW]
renv.decision = "path"
renv.run.potions[1] = "FOUL_POTION"
assert not renv.action_masks()[SHOP_THROW]

# Review Focus 5: The Lantern Key's Fight plays the Mysterious Knight in a Monster room: its rewards, then the Lantern Key card,
# then the path. Losing ends the run in the event.
outcomes = set()
for seed in range(20):
    enter_act2(renv, "THE_LANTERN_KEY", seed=seed)
    renv.step(EVENT + 1)
    assert renv.decision == "event" and renv.run.event_opts[0].fight
    win = seed % 2 == 0
    if win:
        renv.run.max_hp = renv.run.hp = 900
    else:
        renv.run.hp = 1
    gold = renv.run.gold
    o, rew, done, trunc, info = renv.step(EVENT)
    if done:
        assert info["died_at"] == "A2:Event" and not info["cleared"], info["died_at"]
        outcomes.add("lost")
        continue
    assert renv.decision == "pick" and len(renv.offered) == 3 and 10 <= renv.run.gold - gold <= 20 and renv.run.event is None
    assert ("cards", [QUEST_CARD]) in renv.run.pending and renv.run.event_card_reward is None
    renv.step(PICK + 3)  # skip the room's card offer
    while renv.decision == "potion":
        renv.step(renv.action_masks().nonzero()[0][-1])
    assert renv.decision == "pick" and renv.offered == [QUEST_CARD]
    renv.step(PICK)
    assert renv.decision == "path" and renv.run.deck[-1] == QUEST_CARD
    outcomes.add("won")
assert outcomes == {"won", "lost"}, outcomes

# A prompt that closes unopened can still kill (Spirit Grafter's Rejection with nothing to upgrade).
enter_act2(renv, "SPIRIT_GRAFTER", hp=8)
renv.run.deck = ["BASH+"]
o, rew, done, trunc, info = renv.step(EVENT + 1)
assert done and info["died_at"] == "A2:Event"

# The policy can always act: every Act 2 event played through from a forced entry with random legal actions, event practice on.
penv, rng2, met2 = RunPolicyEnv(event_practice=True), np.random.default_rng(1), set()
for name in NEW_EVENTS:
    for seed in range(8):
        enter_act2(penv, name, seed=seed)
        if penv.run.event is None:  # event practice found it not allowed at the drawn HP / gold: an empty room
            continue
        done, steps = False, 0
        while not done and (penv.run.event or penv.decision != "path") and steps < 60:
            mask = penv.action_masks()
            o = penv._obs()
            assert mask.any() and o.min() >= -1 and o.max() <= 10, (name, penv.decision)
            o, _, done, _, info = penv.step(int(rng2.choice(np.flatnonzero(mask))))
            steps += 1
        assert done or penv.decision == "path", (name, penv.decision)
        met2.add(name)
assert met2 == set(NEW_EVENTS), sorted(set(NEW_EVENTS) - met2)
print("act 2 event env checks ok")
