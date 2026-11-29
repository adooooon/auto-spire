# Patch Re-sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring the sim's cards, powers and encounter tags in line with the game's 2026-11-20 code, live-check them, and re-evaluate the r2c models on the re-synced sim.

**Architecture:** Port each real change from the spec's triage table into `agent/sim/` (card data in `cards.py`, card and turn logic in `engine.py`, encounter tags in `act.py`), pin every value with a test in the existing self-checks, then check against the live game and run the standard eval.

**Tech Stack:** Python 3.13 (`.venv` symlinked to the main checkout), the repo's assert-based self-checks, the AutoSpire mod for live checks.

**Spec:** `docs/superpowers/specs/2026-11-28-patch-resync-design.md`

## Global Constraints

- Work in worktree `~/projects/sts2-rl-bot/auto-spire-resync`, branch `resync`. `decompiled/` (symlink) is the 2026-11-20 game; the old one is `~/projects/sts2-rl-bot/decompiled_2026-09-15`; the filtered diff is `~/projects/sts2-rl-bot/auto-spire/.superpowers/resync/patch-diff.md`.
- The sim must never be easier than the game. Every rule comes from the new decompile; cite the file in a comment where the code isn't self-evident.
- No change to the observation or action layout. The r2c models (`models/ppo_sts2_sim_r2c_b_final.zip`, `models/ppo_sts2_sim_r2c_run_final.zip`) must load and run unchanged.
- Ascension changes are out of scope (the sim plays Ascension 0).
- Self-checks, from `agent/`, `PY=../.venv/bin/python`: `$PY -m sim.test_engine`, `$PY -m sim.test_act`, `$PY test_run_env.py`, `$PY test_grow.py`, `$PY test_choice_test.py`. Run `sim.test_engine` under a hang guard: `$PY -X faulthandler -c "import faulthandler,runpy,sys; faulthandler.dump_traceback_later(300, exit=True); sys.argv=['x']; runpy.run_module('sim.test_engine', run_name='__main__')"`.
- Seeded tests that change because of the rarity shifts are updated from the new rules (say why in the commit), never re-recorded blindly.
- Never commit `.superpowers/`, `decompiled/` or `mod/AutoSpire/obj/*`; stage files by name. Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push; merging into `rl-agent-sim` and pushing to `mine` wait for the user.
- Evals and live checks run under `caffeinate -i` with the laptop on AC.

## Review Focus

1. **Upgraded copies.** Every changed card's "+" version must carry the new upgrade step (Setup Strike+ 9 damage / 4 Strength, Taunt+ 7 Block / 2 Vulnerable, Colossus+ 7 Block, Rend+ base 12 and +8, Rampage+ grows by 10). Pinned by the data table in Task 1.
2. **Expect a Fight with odd Strength.** Negative Strength counts as 0 (`Math.Max(0, …)`); temporary Strength (Setup Strike) counts; the Block still goes through Dexterity and Frail like any card Block. Pinned in Task 2.
3. **Rarity pools.** Taunt must now show up in Common card rewards and Dominate/Splash only at Rare odds; a card in the wrong pool changes every reward roll. Pinned by the rarity assertions in Task 1.
4. **Juggling's third Attack exhausting the hand.** The clone is added before the card resolves, so Fiend Fire as the third Attack exhausts its own clone too. Pinned in Task 3.
5. **Regen with Burn at low HP.** Regen now heals before in-hand end-of-turn damage, so 2 HP + Regen 3 + Burn in hand survives where it used to die. Pinned in Task 3.

---

### Task 1: Card values and rarities

**Files:**
- Modify: `agent/sim/cards.py` (CardDefs for COLOSSUS, CRIMSON_MANTLE, DEMON_FORM, GIANT_ROCK, HOWL_FROM_BEYOND, MANGLE, PACTS_END, RAMPAGE, REND, SETUP_STRIKE, TAUNT, BLOODLETTING, CRUELTY, SALVO, DOMINATE, SPLASH; the upgrade table at ~262-350)
- Modify: `agent/sim/engine.py` (RAMPAGE branch ~1501, REND branch ~1656)
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Produces: `CARDS[cid]` / `CARDS[cid + "+"]` with the values below; no new names.

- [ ] **Step 1: Write the failing data test** (new block in `sim/test_engine.py`, next to the `SPECIAL` table)

```python
# 2026-11-20 patch: <Card>.cs CanonicalVars / OnUpgrade. (field, base, upgraded)
PATCHED = {
    "COLOSSUS": ("block", 4, 7), "GIANT_ROCK": ("damage", 20, 24), "HOWL_FROM_BEYOND": ("damage", 18, 24),
    "MANGLE": ("damage", 20, 26), "PACTS_END": ("damage", 18, 24), "RAMPAGE": ("damage", 10, 10),
    "SETUP_STRIKE": ("damage", 7, 9), "TAUNT": ("block", 6, 7), "REND": ("cost", 1, 1),
}
for cid, (field, b, u) in PATCHED.items():
    assert (getattr(CARDS[cid], field), getattr(CARDS[cid + "+"], field)) == (b, u), cid
assert (CARDS["SETUP_STRIKE"].temp_strength, CARDS["SETUP_STRIKE+"].temp_strength) == (3, 4)
assert (CARDS["TAUNT"].vulnerable, CARDS["TAUNT+"].vulnerable) == (1, 2)
assert dict(CARDS["DEMON_FORM"].powers)["DemonFormPower"] == 3 and dict(CARDS["DEMON_FORM+"].powers)["DemonFormPower"] == 4
assert dict(CARDS["CRIMSON_MANTLE"].powers)["CrimsonMantlePower"] == 7 and dict(CARDS["CRIMSON_MANTLE+"].powers)["CrimsonMantlePower"] == 10
assert {c: CARDS[c].rarity for c in ("BLOODLETTING", "CRUELTY", "SALVO", "DOMINATE", "SPLASH", "TAUNT")} == {
    "BLOODLETTING": "Uncommon", "CRUELTY": "Uncommon", "SALVO": "Uncommon", "DOMINATE": "Rare", "SPLASH": "Rare", "TAUNT": "Common"}
```

- [ ] **Step 2: Update the existing behaviour tests to the new values**

In the `SPECIAL` table: `"RAMPAGE": (..., (10, {"RAMPAGE": 5}), (10, {"RAMPAGE+": 10}))`, `"MANGLE": (..., (20, 10), (26, 15))`, `"PACTS_END": ((), wounds(3), dmg, 18, 24)`. In the colorless table: `"REND": ((), None, dmg, 10, 12)`. Single tests: Pact's End `72 - 17` → `72 - 18` (~line 265); Rampage `72 - 9 - 14` → `72 - 10 - 15` (~278); Howl from Beyond+ `500 - 21` → `500 - 24` (~1825); Rend at ~2082-2088: `(15 + 10) * 3 // 2` → `(10 + 10) * 3 // 2`, `== 15` → `== 10`, `== 20` → `== 15`.

- [ ] **Step 3: Run it to verify it fails**

Run: the guarded `sim.test_engine` command (Global Constraints).
Expected: FAIL (AssertionError on the first changed card).

- [ ] **Step 4: Port the values**

In `cards.py`, base CardDefs and the upgrade table, to: Colossus block 4 (+ 7); Crimson Mantle CrimsonMantlePower 7 (+ 10); Demon Form DemonFormPower 3 (+ 4); Giant Rock 20 (+ 24); Howl from Beyond 18 (+ 24); Mangle 20 (+ 26; Strength loss stays 10 / 15); Pact's End 18 (+ 24); Rampage damage 10 (upgraded damage stays 10); Rend cost 2 → 1; Setup Strike temp_strength 3 (+ 9 damage, 4); Taunt block 6, rarity Common (+ 7 block, 2 Vulnerable); rarities Bloodletting/Cruelty/Salvo Uncommon, Dominate/Splash Rare. In `engine.py`: Rampage's Increase is `5 + 5 * up` (Rampage.cs: Increase 5, OnUpgrade +5); Rend is `10 + 2 * up + (5 + 3 * up) * n` (Rend.cs: CalculationBase 10, +2; ExtraDamage 5, +3); update their comments.

- [ ] **Step 5: Run all five self-checks**

Run: the five commands in Global Constraints.
Expected: all print their `ok` line. A seeded reward or deck expectation in `sim.test_act` / `test_run_env` / `test_choice_test` that changes because of the new rarities: confirm the cause (the card's pool moved) and update the expectation, noting it in the commit message.

- [ ] **Step 6: Commit**

```bash
git add agent/sim/cards.py agent/sim/engine.py agent/sim/test_engine.py   # plus any test file updated in Step 5
git commit -m "Sim: card values and rarities follow the 2026-11-20 patch"
```

### Task 2: Expect a Fight and Forgotten Ritual

**Files:**
- Modify: `agent/sim/cards.py:153` (EXPECT_A_FIGHT), its upgrade-table entry (~287)
- Modify: `agent/sim/engine.py` (EXPECT_A_FIGHT and FORGOTTEN_RITUAL branches, ~1547-1551)
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Consumes: Task 1's card table.
- Produces: no new names.

- [ ] **Step 1: Write the failing tests**

```python
# ExpectAFight.cs (2026-11-20): cost 3, Block 15 + 5 x max(0, Strength); upgraded 16 + 8 x. No energy, no NoEnergyGain.
assert CARDS["EXPECT_A_FIGHT"].cost == CARDS["EXPECT_A_FIGHT+"].cost == 3
c = solo(["EXPECT_A_FIGHT", "STRIKE_IRONCLAD"]); c.strength = 2; c.play_card(0)
assert c.player_block == 25 and c.energy == 0 and "NoEnergyGainPower" not in c.pw
c = solo(["EXPECT_A_FIGHT"]); c.strength = -3; c.play_card(0); assert c.player_block == 15   # negative Strength counts as 0
c = solo(["SETUP_STRIKE", "EXPECT_A_FIGHT"]); c.energy = 4; c.play_card(0, 1); c.play_card(0)
assert c.player_block == 15 + 5 * 3                                                         # temporary Strength counts
c = solo(["EXPECT_A_FIGHT"]); c.dexterity, c.frail = 2, 1; c.play_card(0); assert c.player_block == (15 + 2) * 3 // 4
# ForgottenRitual.cs (2026-11-20): the energy no longer needs an exhausted card this turn.
c = solo(["FORGOTTEN_RITUAL"]); c.play_card(0); assert c.energy == 3 - 1 + 3
```

In the `SPECIAL` table: `"EXPECT_A_FIGHT": ((), lambda c: setattr(c, "strength", 2), lambda c: c.player_block, 25, 32)` and `"FORGOTTEN_RITUAL": ((), None, lambda c: c.energy, 12, 13)`. Delete the old Expect a Fight test at ~line 281 (it tests the removed energy rule).

The last Expect a Fight line is Block after Dexterity, then Frail's ×0.75 rounded down, the same as any card Block (`_gain_block(card=True)`).

- [ ] **Step 2: Run it to verify it fails**

Run: the guarded `sim.test_engine` command. Expected: FAIL on the Expect a Fight cost assertion.

- [ ] **Step 3: Implement**

Expect a Fight: cost 3 (upgraded 3), drop its `NoEnergyGainPower`, upgrade-table entry no longer changes cost; engine branch gains `15 + up + (5 + 3 * up) * max(0, self.strength)` Block through the normal card-Block path (`self._gain_block(..., card=True)`). Forgotten Ritual: gain `3 + up` energy unconditionally. If `NoEnergyGainPower` is now used by nothing, leave it in `TURN_POWERS` (harmless) and say so in the commit.

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok`.

- [ ] **Step 5: Commit**

```bash
git add agent/sim/cards.py agent/sim/engine.py agent/sim/test_engine.py
git commit -m "Sim: Expect a Fight and Forgotten Ritual follow the 2026-11-20 patch"
```

### Task 3: Regen and Juggling timing, encounter tags

**Files:**
- Modify: `agent/sim/engine.py` (Regen in the end-turn sequence ~2680; Juggling ~1291)
- Modify: `agent/sim/act.py:60-62` (`TAGS`)
- Test: `agent/sim/test_engine.py`, `agent/sim/test_act.py`

**Interfaces:**
- Produces: no new names.

- [ ] **Step 1: Write the failing tests**

```python
# RegenPower.BeforeSideTurnEndEarly (2026-11-20): heals in Hook.BeforeSideTurnEnd (CombatManager.cs:1559),
# before DoTurnEnd's in-hand effects (Burn 2). Was AfterSideTurnEnd, after them.
c = solo(["BURN"]); c._run_enemy_turn = lambda: None
c.player_hp, c.player_block, c.pw["RegenPower"] = 2, 0, 3
c.end_turn()
assert c.in_combat and c.player_hp == 2 + 3 - 2 and c.pw["RegenPower"] == 2
# JugglingPower.BeforeCardPlayed (2026-11-20): the 3rd Attack's clone is in hand before the card resolves,
# so a third-Attack Fiend Fire exhausts its own clone.
c = big(solo(["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "FIEND_FIRE", "DEFEND_IRONCLAD"])); c.energy = 10; c.pw["JugglingPower"] = 1
c.play_card(0, 1); c.play_card(0, 1); c.play_card(0, 1)
assert c.hand == [] and "FIEND_FIRE" in c.exhaust_pile and c.exhaust_pile.count("DEFEND_IRONCLAD") == 1
```

In `sim/test_act.py`, next to the existing encounter-repeat checks:

```python
from sim.act import TAGS
# 2026-11-20 tags: SlitheringStranglerNormal {Jaxfruit, Slimes}; SnappingJaxfruitNormal {Mushroom, Jaxfruit}.
assert TAGS["SLITHERING_STRANGLER_NORMAL"] == {"Jaxfruit", "Slimes"}
assert TAGS["SNAPPING_JAXFRUIT_NORMAL"] == {"Mushroom", "Jaxfruit"}
```

Also pin the Tough Egg range the patch made match: hatchlings roll 19-22 inclusive (`ToughEgg.cs`: `NextInt(19, 22 + 1)`); assert it over enough seeded hatches to see both 19 and 22, or by reading the `hatch` effect's bounds.

- [ ] **Step 2: Run them to verify they fail.** Expected: FAIL on the Regen assertion (Burn kills first today).

- [ ] **Step 3: Implement**

Regen: heal and decrement at the start of the player's end-turn sequence, before the in-hand turn-end effects (Burn, Decay, Regret, Toxic, Infection, Wither). Juggling: count the Attack and add the clone(s) before the card's own effect resolves (keep the existing `attack_plays == 3` rule and `JugglingPower` stack count). `TAGS`: add `"SLITHERING_STRANGLER_NORMAL": {"Jaxfruit", "Slimes"}` and set `"SNAPPING_JAXFRUIT_NORMAL": {"Mushroom", "Jaxfruit"}`.

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok`. A seeded encounter sequence in `sim.test_act` that changes because of the new tags: confirm and update, noting it in the commit.

- [ ] **Step 5: Commit**

```bash
git add agent/sim/engine.py agent/sim/act.py agent/sim/test_engine.py agent/sim/test_act.py
git commit -m "Sim: Regen and Juggling timing and encounter tags follow the 2026-11-20 patch"
```

### Task 4: Ashen Strike and live checks

**Files:**
- Modify: whatever the Ashen Strike investigation shows (likely `agent/sim/engine.py`), with a test in `agent/sim/test_engine.py`
- Modify: `docs/modding-approach.md` (live-check results; drop the "Card drift the relic runs show" item at ~862 and the stale-`decompiled/` note at ~844, keeping the history in one line)

**Interfaces:**
- Consumes: Tasks 1-3.

- [ ] **Step 1: Find Ashen Strike's drift.** `AshenStrike.cs` is unchanged except the `FromCard` refactor and the sim's `_ashen_damage` matches it (6 + (3 + up) × exhaust pile). Play it live through `sim.validate` with cards in the exhaust pile (and once with Strike Dummy / Pen Nib if the earlier mismatch involved them) and compare. Either port the real cause with a failing-then-passing test, or record why the earlier mismatch isn't Ashen Strike's (e.g. a harness field not loaded) in the commit and in `docs/modding-approach.md`.

- [ ] **Step 2: Live-check the changed cards.** With the modded game running (`client.full_restart()` or the launch snippet the demo used), run `sim.validate` on fights whose decks hold the Task 1-2 cards (Colossus, Crimson Mantle, Demon Form, Expect a Fight, Forgotten Ritual, Mangle, Pact's End, Rampage, Rend, Setup Strike, Taunt, Howl from Beyond, Primal Force for Giant Rock) and a Regen Potion. Expected: no mismatch caused by these cards; any other mismatch explained.

- [ ] **Step 3: Run `live_check.py`.** Expected: 63/63 pass (it uses the FirstLegal stand-in policy).

- [ ] **Step 4: Commit**

```bash
git add docs/modding-approach.md   # plus any sim/test change from Step 1
git commit -m "Live checks after the 2026-11-20 re-sync"
```

### Task 5: Re-evaluate and document

**Files:**
- Modify: `docs/superpowers/specs/2026-11-28-patch-resync-design.md` (Results), `docs/game-architecture.md` (patched card rules), `README.md` (line 22), `docs/superpowers/specs/2026-11-09-act2-boss-design.md` (lines ~283 and ~334)

- [ ] **Step 1: Eval.** From `agent/`, on AC: `caffeinate -i $PY -u run.py --model models/ppo_sts2_sim_r2c_b_final.zip --maps generated --run-model models/ppo_sts2_sim_r2c_run_final.zip --runs 500 --n 16 > ../../auto-spire/.superpowers/resync/eval500.log`. Expected: exit 0, `stuck=0`.

- [ ] **Step 2: Boss report.** `caffeinate -i $PY -u boss_report.py --model models/ppo_sts2_sim_r2c_b_final.zip --run-model models/ppo_sts2_sim_r2c_run_final.zip --runs 1500 --n 16 --out ../../auto-spire/.superpowers/queue/boss_analysis_resync.jsonl`. Expected: exit 0.

- [ ] **Step 3: Results.** In the spec's Results section: a table of Act 1 / Act 2 / avg floor / relics / died-at for the 2026-11-24 row (91.2%, 39.2%, 13.8, 6.38) and the re-synced row; the per-boss table (2026-11-24: Kaiser Crab 146/343, Knowledge Demon 239/398, The Insatiable 221/342, all 606/1,083); one paragraph on what moved and which re-synced changes plausibly did it.

- [ ] **Step 4: Docs.** `game-architecture.md`: the patched card rules (Expect a Fight, Forgotten Ritual, the rarity shifts, Regen/Juggling timing, the encounter tags) where cards and powers are described. README line 22 and the act2-boss spec lines: cards and monsters now follow the 2026-11-20 patch (point to this spec). No duplicated text across docs.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-11-28-patch-resync-design.md docs/game-architecture.md README.md docs/superpowers/specs/2026-11-09-act2-boss-design.md
git commit -m "Docs: patch re-sync results and patched rules"
```
