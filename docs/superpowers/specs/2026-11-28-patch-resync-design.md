# Patch re-sync: cards, monsters, powers and encounters to the 2026-11-20 game

## Intent

The game was patched on 2026-11-20. Plan 2c synced relics, Neow and the Ancients to it, but the sim's cards, monsters, powers and encounter lists still follow the 2026-09-15 decompile. The sim should match the game being played, under the project's main rule: the sim is never easier than the game. Later work (the 16 missing events, the 20 inert relics, Act 3) will be ported from the patched code, so the rest of the sim has to match it first.

After the re-sync, the current models (`ppo_sts2_sim_r2c_b_final` + `ppo_sts2_sim_r2c_run_final`) are re-evaluated on the re-synced sim, to measure how much the patch moved the numbers. No retraining here: the user chose to retrain once later, after events and relics.

## Goals

- Every rule change in the 2026-11-20 code that touches something the sim models is ported, with a test per changed value.
- The changed cards and monsters are checked against the live game.
- 500-run eval and 1,500-run boss report of the r2c pair on the re-synced sim, written up next to the 2026-11-24 numbers (Act 1 91.2%, Act 2 39.2%, boss fights 56%).
- Docs stop calling cards and monsters pre-patch.

## Non-goals

- New content: the 16 unmodeled events, the 20 inert relics, Act 3.
- Retraining or growing the models.
- Ascension. Several monster changes only apply on Ascension (Entomancer, Exoskeleton, Louse Progenitor HP and Strength); the sim plays Ascension 0, so they don't apply.

## Anti-goals

- A sim that is easier than the game anywhere a change was skipped.
- Changing the observation or action layout. No cards are added or removed, so the r2c models must load and run as they are.

## Approaches

1. **Checklist port (chosen).** Diff the two decompiles over the files the sim uses, filter out refactors, sort what's left into real and cosmetic changes, and port each real change by hand. It touches only what changed.
2. Re-port every card, monster and power from the new code. That redoes hundreds of unchanged rules for nothing, with risk of new mistakes.
3. Fix only what the live checks flag. That misses changes the live checks don't reach: rarity shifts, rare cards, encounter tags.

## Inputs

- New decompile: `decompiled/` in the main checkout (the installed `sts2.dll` of 2026-11-20, decompiled 2026-11-28). The worktree symlinks it.
- Old decompile: `~/projects/sts2-rl-bot/decompiled_2026-09-15`.
- Filtered diff of every file the sim uses: `~/projects/sts2-rl-bot/auto-spire/.superpowers/resync/patch-diff.md`. It is whitespace-insensitive and drops the `FromCard(this)` → `FromCard(this, cardPlay)` refactor. Counts: cards 38 of 167 changed, monsters 24 of 55, powers 26 of 89, potions 17 of 49, events 3 of 5, encounters 3 of 41.

## Triage: real changes to port

Values are base / upgraded; "+n" is the upgrade step.

**Cards**

| Card | Change |
|---|---|
| Colossus | Block 5 → 4 |
| Crimson Mantle | CrimsonMantlePower 8 → 7, upgrade +2 → +3 |
| Demon Form | Strength per turn 2 → 3 |
| Expect a Fight | rebuilt: cost 2 → 3; no longer gains energy per Attack in hand or applies NoEnergyGain; now gains Block = 15 + 5 × max(0, Strength) (CalculatedBlockVar, Move). Upgrade: base +1, extra +3 (was cost −1) |
| Forgotten Ritual | energy is unconditional (the "a card was exhausted this turn" check is gone) |
| Giant Rock | damage 16 → 20 |
| Howl from Beyond | damage 16 → 18, upgrade +5 → +6 |
| Mangle | damage 15 → 20, upgrade +5 → +6 |
| Pact's End | damage 17 → 18 |
| Rampage | damage 9 → 10, Increase upgrade +4 → +5 |
| Rend | cost 2 → 1, base 15 → 10, base upgrade +3 → +2 |
| Setup Strike | Strength 2 → 3 |
| Taunt | Block 7 → 6 |
| Rarity | Bloodletting, Cruelty, Salvo → Uncommon; Dominate, Splash → Rare; Taunt → Common |

Brightest Flame (2 Max HP) and Relax (16 Block) were already re-synced in plan 2c.

**Monsters:** none to port. Two changes looked real and are not:

| Monster | Change | Why no sim change |
|---|---|---|
| Tough Egg | hatchling HP is `NextInt(19, 22 + 1)`: 22 is now reachable | the sim already rolls `randint(19, 22)` inclusive, so it now matches (before the patch the sim's hatchlings could have 1 more HP than the game's 19-21: harder, never easier); pin it with a test |
| Tunneler | each move sets `IsStunned = false` first | `IsStunned` is only read by the animator (`Tunneler.cs:171-172`) |

**Powers**

| Power | Change |
|---|---|
| Regen | heals in `BeforeSideTurnEndEarly` (was `AfterSideTurnEnd`) |
| Juggling | triggers in `BeforeCardPlayed` (was `AfterCardPlayed`) |

**Encounters** (`sim/act.py` `TAGS`)

| Encounter | Tags |
|---|---|
| SLITHERING_STRANGLER_NORMAL | none → {Jaxfruit, Slimes} |
| SNAPPING_JAXFRUIT_NORMAL | {Mushroom} → {Mushroom, Jaxfruit} |

**Checked and cosmetic** (no sim change): the `CreatureCmd.Damage` / `ModifyDamage*` signature changes (an extra `CardPlay` argument), owner checks rewritten as `CardPlay.Player` (Evil Eye, Normality, Stomp, Ringing, Unmovable; same in a solo game), Corruption and Nostalgia moved to `CardLocation`, Vulnerable's Cruelty lookup now also checks a pet's owner (no pets in the sim), monster visual and animation code, Knowledge Demon's counter guarded by `IsLiveCombat`, Jungle Maze's new `IsAllowed` (always true solo), potions retargeted Self → AnyPlayer (the mod already targets the player; live logs show it).

**To investigate:** Ashen Strike. The live relic runs in plan 2c flagged it as drifted, but its file only has the `FromCard` refactor. Find what it depends on (a power, a count, a calculation) and whether that changed; port or explain.

## How it's built (decided)

- Port each real change in `agent/sim/` (cards, engine, act), citing the new file, with tests in the existing self-checks (`sim/test_engine.py`, `sim/test_act.py`).
- Rarity changes move cards between reward pools. Seeded tests that assert exact offers may change; update them from the new rules, not by re-recording blindly.
- Live checks: `live_check.py` stays green (63 checks), and `sim.validate` runs fights with the changed cards and monsters with 0 mismatches from them, or each mismatch explained.
- `test_grow` must still pass: the layout doesn't change.
- Eval: the same commands as the 2026-11-24 results (`run.py --model models/ppo_sts2_sim_r2c_b_final.zip --maps generated --run-model models/ppo_sts2_sim_r2c_run_final.zip --runs 500 --n 16`, then `boss_report.py ... --runs 1500`) under `caffeinate -i`, laptop on AC. No pass floor (the patch legitimately changes difficulty); `stuck=0` and no crash are required.
- Docs: game-architecture.md records the patched rules; modding-approach.md drops the "card drift" item; the README and the act2-boss spec lose the pre-patch caveat; a results section goes in this spec.
- Git: branch `resync` in worktree `auto-spire-resync`; merge into `rl-agent-sim` and push to `mine` only when the user says.

## Left to the builder

- How to fit Expect a Fight's calculated Block into the sim's card model.
- Exact timing placement of Regen and Juggling inside the engine's turn sequence, read from the hooks' order in the new code.
- Which seeds and decks `sim.validate` uses to reach the changed cards and monsters.

## Results

The r2c pair (`ppo_sts2_sim_r2c_b_final` + `ppo_sts2_sim_r2c_run_final`), unchanged, on the re-synced sim (branch `resync` at 9fb0173). Same commands as the 2026-11-24 results (`run.py ... --runs 500 --n 16`, `boss_report.py ... --runs 1500 --n 16`), both exit 0, `stuck=0`. Logs: `~/projects/sts2-rl-bot/auto-spire/.superpowers/resync/eval500.log` and `boss_report.log`; boss records in `.superpowers/queue/boss_analysis_resync.jsonl`.

| Sim | Act 1 | Act 2 | Avg floor | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|
| Pre-patch cards and monsters (2026-11-24) | 91.2% | 39.2% | 13.8 | 6.38 | 34 / 56 / 37 / 167 |
| Re-synced (2026-11-28) | 91.2% | 38.6% | 14.0 | 6.42 | 35 / 40 / 35 / 188 |

| Boss | 2026-11-24 won | Re-synced won |
|---|---|---|
| Kaiser Crab | 146 / 343 (43%) | 153 / 367 (42%) |
| Knowledge Demon | 239 / 398 (60%) | 200 / 390 (51%) |
| The Insatiable | 221 / 342 (65%) | 219 / 342 (64%) |
| All | 606 / 1,083 (56%) | 572 / 1,099 (52%) |

- Act 1 and Act 2 clear barely move (Act 2 −0.6 points, inside noise). Runs reach the Act 2 boss a little more often (Act 2 monster deaths 56 → 40) and lose there a little more often.
- The boss drop is Knowledge Demon (−9 points, about 2.5 standard errors); Kaiser Crab and The Insatiable are unchanged. Its own file didn't change. The rarity shifts changed the decks that reach it: Dominate (now Rare) is in 20% of Knowledge Demon decks against 42% before, and those decks won 74% / 65%; Taunt (now Common, 6 Block) is in 72% against 35%. The run policy still drafts by the old odds, so a retrain should recover part of this.
- No card the re-sync changed shows a live mismatch (Task 4 in `docs/modding-approach.md`).
