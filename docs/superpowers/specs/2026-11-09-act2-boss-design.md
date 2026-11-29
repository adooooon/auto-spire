# Act 2 boss: design

Date: 2026-11-09. Requested by the user: "beat it in most of the fights in the sim, and then be able to do it most of the time in the real game", and "put in any of the missing cards/artifacts", with card upgrades, the Neow and Act 2 Ancient relics, and the colorless cards that single-player allows included.

## Why

After Act 2 training (`docs/superpowers/specs/2026-11-06-act2-design.md`, "Results"), the agent clears Act 2 in 2.2% of runs. It wins 11 of the 117 Act 2 boss fights it reaches (9%), and the boss accounts for 106 of 384 Act 2 deaths. The sim still lacks parts of the game that matter more in Act 2: card upgrades, most potions, 25 relics, the Neow and Ancient relic offers, and colorless cards.

## Success

1. **Sim:** the agent wins more than 50% of the Act 2 boss fights it reaches in whole runs on generated maps. Measure over at least 300 boss fights (evaluate on more maps than the usual 500 if needed), and report each boss separately.
   - **Guard (my call):** the share of runs that reach the Act 2 boss (117 of 500 now) and the Act 2 clear rate (2.2%) must not fall. Otherwise a bot that dies earlier, so only strong runs arrive, would pass without getting better at bosses.
2. **Real game, staged:** more than 50% of staged real boss fights won (see stage 5).
3. **Real game, full runs:** a few full real runs as a final check.

## Anti-goals (user's)

A higher number counts as failure if it comes from the sim being easier than the game: a boss that's weaker than the real one, a missing rule that helps the player, or removing hard content. Gains must come from the sim matching the game more closely and the agent playing better.

## Constraints

- Act 1 must not get worse beyond noise: Act 1 clear no more than 4 points below the grown reference measured before retraining (my call, the same limit as earlier projects).
- Every new mechanic is checked against the live game, as the Hive monsters were (`sim.validate`, `live_check.py`-style staged checks). Write rules from the decompiled source (`decompiled/`), not from memory of Slay the Spire 1.
- Training needs AC power, the lid open, and `caffeinate -i`. It runs from a frozen worktree as a queue under `.superpowers/queue/` with `status.txt`, like `act2.sh`.
- Git: push only to the `mine` remote, never `origin`. Leave `mod/AutoSpire/obj/*` uncommitted. Don't change sim code in a checkout while a queue runs from it.

## Order (agreed with the user)

### 1. Boss analysis (read-only)

Find out why boss fights are lost before changing anything, so the result can be checked against it afterwards. Use the current models (`ppo_sts2_sim_act2_b_final` + `ppo_sts2_sim_act2_run_v1_final`). Report per boss (Kaiser Crab, Knowledge Demon, The Insatiable): fights reached and won, HP and max HP on arrival, deck size and makeup, relics, potions held and used, the turn of death, and damage taken per turn. Results go in this spec under "Analysis". No code changes beyond a throwaway or reusable analysis script.

### 2. Card upgrades

- **Upgraded versions** of every card the sim models (89), from each card's upgrade in the decompiled source. Check against the live game.
- **Rest sites** offer Heal or Smith (`SmithRestSiteOption`), and the run policy learns the choice and which card to upgrade. Rest-site relics that change these options come in here.
- **Upgraded cards wherever the game makes them:** card rewards (the upgrade roll grows with the act index, see "Card reward picks" in `docs/modding-approach.md`), shops, events, relics and card effects that upgrade.
- **Armaments** joins the Common pool, offers and shops.
- **Upgrade relics:** Whetstone, War Paint, Frozen Egg, Molten Egg, Toxic Egg, Girya, Shovel and others that need upgrades.
- **Inputs:** the combat and run observations tell an upgraded card from a plain one. Models grow into the new inputs and actions (`grow.py`), keeping their Act 1 results.
- **Live:** the mod reports whether each card is upgraded and can answer the Smith choice. `live.py` uses the run policy at rest sites instead of always healing.

### 3. Missing potions, relics and colorless cards

- **All 36 missing potions** (every Uncommon and Rare, plus Attack, Skill, Power and Colorless Potion).
- **The remaining relics** (25 of 122 before stage 2, minus those added there).
- **Colorless cards (user's call: all but multiplayer-only):** the 53 cards of `ColorlessCardPool` (64) without `CardMultiplayerConstraint.MultiplayerOnly`. The 11 left out: Beacon of Hope, Believe In You, Coordinate, Gang Up, Huddle Up, Intercept, Knockdown, Lift, Mimic, Rally, Tag Team. Each with its upgrade. They appear in shops and wherever relics, potions or cards produce them (Dingy Rug, Toolbox, Colorless Potion, Discovery and similar), filtered for one player as the game does (`FilterForPlayerCount`).
- **Neow and Ancient relics (user's call):** the sim gets Neow at the start of Act 1 and the Act 2 Ancient's relic offer, with their real options, and the run policy learns the choice. `live.py` drops its fixed Neow rule for the policy. Check in the source which Ancients can appear in Act 2 (the live check met Pael).

**Update 2026-11-10 (user's calls):** stage 3 turned out about three times the size of stage 2, so it's three plans, each merged before the next: 2a colorless cards, 2b potions, 2c relics plus Neow and the Act 2 Ancient. The modded profile was fully unlocked with the dev console's `unlock all` (backup in `.superpowers/profile_backup_2026-11-10/`), so the sim models everything with no epoch filter. Act 2's Ancient is one of Orobas, Pael and Tezcatara (`Hive.AllAncients`), or Darv when `RunManager.GenerateRooms` gives the shared Ancient to Act 2 rather than Act 3.

Stage 3 was first estimated at about the size of stage 2. If one item would take far more work than the rest (for example a potion that rewrites core rules), the builder may leave it out with a `ponytail:` comment and say why in the Results. That's a fallback, not a plan.

### 4. Retrain and evaluate in the sim

Grow the current models, measure a grown reference, then retrain combat and run policy as in the Act 2 queue (stages A, B and R, step counts left to the builder). Evaluate as in success 1. Compare per-boss results with stage 1's analysis.

If the bot still loses to one boss after this, the next step is boss-specific practice: training fights against that boss from realistic arrival states. That's a follow-up decision for the user, not part of this run.

**Gate (my call):** if the sim misses success 1 or its guard, stop and report before any real-game fights, and bring the boss-practice decision to the user. The live tooling for stage 5 (mod Smith support, upgraded-card reporting, staging commands) is built while training runs, so the gate costs no time.

### 5. Real game

- **Staged boss fights first.** Debug commands set up the real game in states taken from sim runs that reached the Act 2 boss (deck with upgrades, relics including Neow and Ancient ones, potions, HP), then start that boss. The bot plays the fight for real. My call: 30 fights, 10 per boss. Success is more than 50% won overall, reported per boss.
- **Then a few full real runs.** My call: 5 runs with the final models. These are too few to measure a rate, so report them without a bar. Each must play through without `[ERROR]` lines in `godot.log` from the mod.

## Analysis (2026-11-09)

Data: `ppo_sts2_sim_act2_b_final` (combat) and `ppo_sts2_sim_act2_run_v1_final` (run), 1,500 runs on generated maps at commit 969cae9, 331 Act 2 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis.jsonl`. Summary: `python boss_report.py --summarize <that file>` from `agent/`.

| Boss | Reached | Won | Arrival HP / max | Deck | Relics | Potions held / used | Turn of death (median, range) |
|---|---|---|---|---|---|---|---|
| Kaiser Crab | 104 | 0 (0%) | 63.9 / 82.8 | 24.3 | 4.6 | 0.62 / 0.61 | 5 (2-11) |
| Knowledge Demon | 103 | 10 (10%) | 64.8 / 82.3 | 24.9 | 4.4 | 0.91 / 0.86 | 6 (3-8) |
| The Insatiable | 124 | 11 (9%) | 64.0 / 83.2 | 25.0 | 4.7 | 0.78 / 0.67 | 6 (3-10) |

Mean HP lost on each turn, over fights that lasted past that turn (turns 1 to 6):

| Boss | T1 | T2 | T3 | T4 | T5 | T6 |
|---|---|---|---|---|---|---|
| Kaiser Crab | 7.8 | 19.7 | 6.5 | 26.0 | 7.9 | 11.3 |
| Knowledge Demon | 0.2 | 16.8 | 22.6 | 9.9 | 3.0 | 20.7 |
| The Insatiable | 0.5 | 10.5 | 20.9 | 0.5 | 14.3 | 9.1 |

Ten most common cards in the decks, with copy counts over all fights at that boss:

- Kaiser Crab: Strike 513, Defend 403, Anger 162, Bash 102, Twin Strike 80, Pommel Strike 70, Perfected Strike 69, Iron Wave 65, Shrug It Off 56, Unrelenting 54.
- Knowledge Demon: Strike 511, Defend 402, Anger 161, Bash 103, Twin Strike 84, Iron Wave 68, Pommel Strike 64, Fight Me 62, Taunt 58, Inflame 57.
- The Insatiable: Strike 613, Defend 486, Anger 183, Bash 124, Iron Wave 101, Twin Strike 96, Pommel Strike 74, Inflame 71, Unrelenting 69, Rage 68.

Findings:

1. The bot wins 21 of 331 boss fights (6%). Kaiser Crab is never beaten (0 of 104).
2. Damage comes in spikes. Kaiser Crab costs 19.7 HP on turn 2 and 26.0 on turn 4, against 6.5 on turn 3. The Insatiable costs 20.9 on turn 3 and 0.5 on turn 4. Knowledge Demon costs 22.6 on turn 3 and 20.7 on turn 6. Median death is turn 5 or 6.
3. Fights that start with more HP are won more often. Fights that start at 75 HP or more are won 16 of 129 times (12%). Fights that start below 75 are won 5 of 202 times (2.5%). Mean arrival HP is 77.9 in wins and 63.3 in losses, while max HP is about 82 in both.
4. Decks do not separate wins from losses. Wins average 24.3 cards and 8.8 Strikes and Defends. Losses average 24.8 cards and 8.9. Strike and Defend are the two most common cards at every boss.
5. Potions are rarely left unused. The bot holds 0.6 to 0.9 potions on arrival. A potion was unused at death in 18 of 310 losses (1 Kaiser Crab, 4 Knowledge Demon, 13 The Insatiable).

Player HP at the start of the last turn of a loss: median 13, 221 of 310 at 20 or less, 19 at 40 or more.

## Part 1 results (2026-11-10)

Grow commands, run from `agent/`, both exit 0:

- `grow.py models/ppo_sts2_sim_act2_b_final.zip models/ppo_sts2_sim_boss_g1.zip --env combat --insert-cards` gave "grow self-check ok: 1952->1979 inputs, 190->191 actions".
- `grow.py models/ppo_sts2_sim_act2_run_v1_final.zip models/ppo_sts2_sim_boss_run_g1.zip --env run --insert-cards` gave "grow self-check ok: 1452->1603 inputs, 127->221 actions".

Same 500 generated maps, picker N = 16 (`run.py --model models/ppo_sts2_sim_boss_g1.zip --maps generated --run-model models/ppo_sts2_sim_boss_run_g1.zip --runs 500 --n 16`, exit 0):

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Reference: act2_b + act2_run_v1 | 79.0% | 2.2% | 10.9 | 289 | 3.79 | 2.91 | 93 / 205 / 73 / 106 |
| boss_g1 + boss_run_g1 | 79.4% | 1.6% | 10.8 | 294 | 3.76 | 2.89 | 91 / 194 / 82 / 113 |

- Act 1 is 0.4 points above the reference, well within 4 points. `stuck=0`, and no fight crashed (no traceback in the log).
- Of the runs that reached the Act 2 boss, 8 of 121 won (7%), against 11 of 117 (9%) for the reference. The denominator here is boss reachers in the 500-run eval.

Boss analysis (`boss_report.py` on the same pair, 1,500 runs, 337 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_g1.jsonl`, exit 0), against the analysis above:

| Boss | Reference won | g1 won |
|---|---|---|
| Kaiser Crab | 0 / 104 (0%) | 3 / 116 (3%) |
| Knowledge Demon | 10 / 103 (10%) | 7 / 117 (6%) |
| The Insatiable | 11 / 124 (9%) | 15 / 104 (14%) |
| All | 21 / 331 (6%) | 25 / 337 (7%) |

The rest logits of the grown run model start at zero, and generated-map eval predicts with `deterministic=True` (`run.py:211`), so it picks HEAL at every rest site, the same as the old auto-heal.

The 500-run eval and the 1,500-run report use different denominators: 8 of 121 boss reachers in the eval, and 25 of 337 boss fights in the report. The Act 2 clear change (2.2% to 1.6%, 11 vs 8 of 500) and the per-boss changes are within sampling noise at these sizes. g1 is untrained on upgrades. These numbers were measured before the two fixes after them (Act 2 offers deduped by base card, Headbutt keeping its deck copy), which touch only Act 2 offers and Headbutt-then-Hopper fights.

This pair, boss_g1 + boss_run_g1, is part 3's starting point.

The first eval crashed on `run.deck.remove` after a Thieving Hopper fight: `_steal` recorded the base id of the deck's last upgraded copy (UPPERCUT for UPPERCUT+), and commit 879f235 fixed it by having each combat copy of a deck card carry its deck card.

## Part 2a results (2026-11-13)

Grow commands, run from `agent/`, both exit 0:

- `grow.py models/ppo_sts2_sim_boss_g1.zip models/ppo_sts2_sim_boss_g2.zip --env combat --insert-cards` gave "grow self-check ok: 1979->3122 inputs, 191->392 actions".
- `grow.py models/ppo_sts2_sim_boss_run_g1.zip models/ppo_sts2_sim_boss_run_g2.zip --env run --insert-cards` gave "grow self-check ok: 1603->2319 inputs, 221->329 actions".

Same eval as part 1 (`run.py --model models/ppo_sts2_sim_boss_g2.zip --maps generated --run-model models/ppo_sts2_sim_boss_run_g2.zip --runs 500 --n 16`, run under `caffeinate -i`, no traceback in the log):

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Reference: act2_b + act2_run_v1 | 79.0% | 2.2% | 10.9 | 289 | 3.79 | 2.91 | 93 / 205 / 73 / 106 |
| Part 1: boss_g1 + boss_run_g1 | 79.4% | 1.6% | 10.8 | 294 | 3.76 | 2.89 | 91 / 194 / 82 / 113 |
| Part 2a: boss_g2 + boss_run_g2 | 81.0% | 1.2% | 10.7 | 304 | 3.76 | 2.92 | 76 / 206 / 76 / 117 |

- Act 1 is 1.6 points above part 1's 79.4%, so no regression. `stuck=0`, no crashes.
- Of the runs that reached the Act 2 boss, 6 of 123 won (5%), against 8 of 121 (7%) for part 1.
- The grown models are untrained on the colorless cards, the new powers and the prompt block.

Boss analysis (`boss_report.py` on the grown pair, 1,500 runs, 372 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_g2.jsonl`, exit 0):

| Boss | Reference won | g1 won | g2 won |
|---|---|---|---|
| Kaiser Crab | 0 / 104 (0%) | 3 / 116 (3%) | 4 / 114 (4%) |
| Knowledge Demon | 10 / 103 (10%) | 7 / 117 (6%) | 6 / 127 (5%) |
| The Insatiable | 11 / 124 (9%) | 15 / 104 (14%) | 15 / 131 (11%) |
| All | 21 / 331 (6%) | 25 / 337 (7%) | 25 / 372 (7%) |

Noise: at 500 runs one standard error on Act 1 is about 1.8 points, and the Act 2 clear (6 to 11 runs of 500) and per-boss counts (4 to 15 wins) move by several wins from the seed alone. The Act 1 rise and the Act 2 and per-boss changes are all within sampling noise. The "died" counts differ in total because the Act 1 clears differ. The two evals use different denominators (boss reachers vs boss fights), as in part 1.

## Part 3 results

Run: `.superpowers/queue/boss.sh` (git-ignored), from the frozen worktree `auto-spire-retraint` at commit 2f97332. Stages: combat A 20M steps, combat B 20M, run policy 6M, eval 500 runs, boss report 1500 runs. Commands, from `agent/` (`G=models/ppo_sts2_sim_boss_g2.zip`, `GR=models/ppo_sts2_sim_boss_run_g2.zip`, `A`, `B` and `R` the `_final.zip` of `ppo_sts2_sim_boss_a`, `ppo_sts2_sim_boss_b` and `ppo_sts2_sim_boss_run_v1`):

- `train.py --backend sim --encounters hive,act1 --random-decks --prompt-practice --resume $G --n-envs 6 --net 256 256 --timesteps 20000000 --name ppo_sts2_sim_boss_a`
- `train.py --backend sim --run-mode --run-model $GR --resume $A --n-envs 6 --net 256 256 --timesteps 20000000 --name ppo_sts2_sim_boss_b`
- `train.py --backend sim --run-policy --event-practice --combat-model $B --resume $GR --n-envs 6 --net 256 256 --timesteps 6000000 --name ppo_sts2_sim_boss_run_v1`
- `run.py --model $B --maps generated --run-model $R --runs 500 --n 16`
- `boss_report.py --model $B --run-model $R --runs 1500 --n 16 --out ~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_v1.jsonl`

Training, all stages exit 0 (`status.txt`): combat A 2026-11-14 00:22 to 03:53, combat B to 12:09, run policy to 20:02, then the eval (23:59 to 01:19 on 2026-11-15) and the report (01:21), all exit 0. Mean episode reward (`ep_rew_mean`, first and last table in each log; the step counter continues from the grown model):

| Stage | First | Last | Steps (counter) |
|---|---|---|---|
| A: combat, `--encounters hive,act1 --random-decks --prompt-practice` | 9.36 | 10.2 | 225,066,624 to 245,059,200 |
| B: combat, run mode | 8.08 | 7.97 | 245,071,488 to 265,064,064 |
| R: run policy, `--event-practice` | 2.53 | 3.35 | 23,064,576 to 29,061,120 |

The stages have different reward scales, so the rows do not compare with each other.

Same eval as parts 1 and 2a (`boss_eval.log`, exit 0, `stuck=0`, no traceback in the log). The g2 eval ran before b2297b6 (Plow also strips Dark Shackles) and before the `_power` change; both effects are tiny:

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Reference: act2_b + act2_run_v1 | 79.0% | 2.2% | 10.9 | 289 | 3.79 | 2.91 | 93 / 205 / 73 / 106 |
| Part 1: boss_g1 + boss_run_g1 | 79.4% | 1.6% | 10.8 | 294 | 3.76 | 2.89 | 91 / 194 / 82 / 113 |
| Part 2a: boss_g2 + boss_run_g2 | 81.0% | 1.2% | 10.7 | 304 | 3.76 | 2.92 | 76 / 206 / 76 / 117 |
| Part 3: boss_v1 pair | 88.8% | 8.8% | 11.7 | 335 | 4.21 | 3.30 | 47 / 163 / 72 / 165 |

The part 3 row also has 4 Act 1 elite and 5 Act 1 monster deaths. Of the runs that reached the Act 2 boss, 44 of 209 won (21%): 165 boss deaths plus 44 clears. For part 2a it was 6 of 123 (5%), for the reference 11 of 117 (9%).

Boss analysis (`boss_report.py`, 1,500 runs, 635 boss fights in `boss_analysis_v1.jsonl`, exit 0), against the earlier analyses:

| Boss | Reference won | g1 won | g2 won | Part 3 won |
|---|---|---|---|---|
| Kaiser Crab | 0 / 104 (0%) | 3 / 116 (3%) | 4 / 114 (4%) | 21 / 221 (10%) |
| Knowledge Demon | 10 / 103 (10%) | 7 / 117 (6%) | 6 / 127 (5%) | 40 / 204 (20%) |
| The Insatiable | 11 / 124 (9%) | 15 / 104 (14%) | 15 / 131 (11%) | 58 / 210 (28%) |
| All | 21 / 331 (6%) | 25 / 337 (7%) | 25 / 372 (7%) | 119 / 635 (19%) |

Mean HP lost on each turn (turns 1 to 6, fights that lasted past that turn), stage 1 analysis then part 3:

| Boss | | T1 | T2 | T3 | T4 | T5 | T6 |
|---|---|---|---|---|---|---|---|
| Kaiser Crab | stage 1 | 7.8 | 19.7 | 6.5 | 26.0 | 7.9 | 11.3 |
| | part 3 | 8.4 | 18.0 | 7.3 | 23.6 | 8.5 | 10.3 |
| Knowledge Demon | stage 1 | 0.2 | 16.8 | 22.6 | 9.9 | 3.0 | 20.7 |
| | part 3 | 0.5 | 14.8 | 21.4 | 9.8 | 2.7 | 19.4 |
| The Insatiable | stage 1 | 0.5 | 10.5 | 20.9 | 0.5 | 14.3 | 9.1 |
| | part 3 | 0.3 | 9.4 | 19.7 | 0.5 | 14.0 | 12.7 |

The spike shape is unchanged: the same turns cost the most HP, mixed, mostly slightly lower (12 of 18 cells lower, 5 higher: Kaiser Crab T1, T3, T5, Knowledge Demon T1 and The Insatiable T6; 1 unchanged: The Insatiable T4). Median death turn is still 5 (Kaiser Crab) and 6 (the other two). Arrival HP is 66.9 to 67.5 of about 82.5 (stage 1: 63.9 to 64.8), decks are 23.4 to 23.7 cards (stage 1: 24.3 to 25.0), and 19% of deck cards are upgraded (6 to 7% in part 2a). Part 2a arrived with about the same HP (65.2 to 68.8, `boss_g2_report.log`), so the gain is better play in the fight, not better arrival HP.

Gate (spec stage 4):

- **Success 1 is not met.** The bot wins 119 of 635 boss fights (19%), above the 300-fight minimum but far below 50%. Per boss: Kaiser Crab 10%, Knowledge Demon 20%, The Insatiable 28%. In the 500-run eval it is 44 of 209 (21%). The 1,500-run report's seeds include the eval's seeds 0 to 499, and each run has at most one Act 2 boss fight, so the first 500 runs reproduce the eval exactly (209 fights, 44 wins; g2: 123 and 6). 44 of 209 is the first-500 subset of 119 of 635; 119 of 635 is the figure to quote.
- **The guard holds.** Boss reachers are 209 of 500 (41.8%), against 123 (24.6%) for part 2a and 117 (23.4%) for the reference. Act 2 clears are 8.8%, against 1.2% (part 2a) and 2.2% (reference).
- **Act 1 rule met.** 88.8% is 7.8 points above 81.0%; the rule only fails on a drop of more than 4 points.

Because success 1 is missed, work stops here. Whether to practice the bosses directly (spec stage 4) is the user's decision.

Noise: at 500 runs one standard error on Act 1 at 88.8% is about 1.4 points. The standard error of the difference between 81.0% and 88.8% is about 2.2 points (sqrt(0.81 x 0.19 / 500 + 0.888 x 0.112 / 500)), and the 7.8-point rise is about 3.5 of those. The Act 2 clear (44 runs, against 6 to 11 before) and the boss win rates (119 vs 25 wins, 19% vs 7%) are also far larger than the earlier seed-to-seed movement of a few wins, though one eval and one 1,500-run report are a single seed set each. g2 played the same sim and won 7% of boss fights, so the rise comes from the retrain. The data does not separate its parts: combat training on decks with upgrades and colorless cards, the run policy learning to Smith (19% of deck cards upgraded vs 6 to 7% for g2), or the 46M extra training steps. The 44 of 209 in the 500-run eval is the first-500 subset of the 119 of 635 in the 1,500-run report (see Success 1); quote 119 of 635.

## Part 2b results (2026-11-16)

Part 3's pair, grown into the potion layout (48 potions, the potion powers, Entropy's statuses, the potion prompt block) at d943e51. Grow commands, from `agent/`, both exit 0:

- `grow.py models/ppo_sts2_sim_boss_b_final.zip models/ppo_sts2_sim_boss_g3.zip --env combat --insert-cards` gave "grow self-check ok: 3122->3559 inputs, 392->402 actions".
- `grow.py models/ppo_sts2_sim_boss_run_v1_final.zip models/ppo_sts2_sim_boss_run_g3.zip --env run --insert-cards` gave "grow self-check ok: 2319->2693 inputs, 329->339 actions".

`test_grow` checks that the grown pair takes the same action as part 3's on states recorded at 698b7ae: 200 run decisions and 43 combat states.

Same eval as before (`run.py --model models/ppo_sts2_sim_boss_g3.zip --maps generated --run-model models/ppo_sts2_sim_boss_run_g3.zip --runs 500 --n 16`, under `caffeinate -i`, exit 0, `stuck=0`, no traceback, 32 min):

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Part 3: boss_v1 pair | 88.8% | 8.8% | 11.7 | 335 | 4.21 | 3.30 | 47 / 163 / 72 / 165 |
| Part 2b: boss_g3 pair | 93.8% | 7.8% | 12.1 | 352 | 7.04 | 3.31 | 28 / 145 / 67 / 218 |

- **Act 1 rule met.** 93.8% is 5.0 points above part 3's 88.8%. The standard error of the difference is about 1.8 points, so the rise is about 2.8 of those. The part 2b row also has 1 Act 1 elite and 2 Act 1 monster deaths.
- The grown models have never trained on the 36 new potions, but they hold and drink them. Potions used rose from 4.21 to 7.04 per run, and every one of the 48 potions was used at least 9 times. Before this plan, the 36 unmodeled potions were dead slots and could not be bought. The Act 1 rise most likely comes from these extra potions. Act 1 boss deaths fell from 47 to 28.
- Of the runs that reached the Act 2 boss, 39 of 257 won (15%). Part 3 won 44 of 209 (21%). The difference is about 1.7 standard errors, so it is within noise. More runs reach the Act 2 boss (257 vs 209), so more die there (218 vs 165).

Boss analysis (`boss_report.py` on the grown pair, 1,500 runs, 742 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_g3.jsonl` (regenerated 2026-11-16 at c1aac2b, same counts), exit 0, 2 min):

| Boss | Reference won | g1 won | g2 won | Part 3 won | Part 2b (g3) won |
|---|---|---|---|---|---|
| Kaiser Crab | 0 / 104 (0%) | 3 / 116 (3%) | 4 / 114 (4%) | 21 / 221 (10%) | 21 / 264 (8%) |
| Knowledge Demon | 10 / 103 (10%) | 7 / 117 (6%) | 6 / 127 (5%) | 40 / 204 (20%) | 49 / 241 (20%) |
| The Insatiable | 11 / 124 (9%) | 15 / 104 (14%) | 15 / 131 (11%) | 58 / 210 (28%) | 72 / 237 (30%) |
| All | 21 / 331 (6%) | 25 / 337 (7%) | 25 / 372 (7%) | 119 / 635 (19%) | 142 / 742 (19%) |

- The boss win rate is unchanged at 19%: 142 of 742 fights, against part 3's 119 of 635.
- Arrival HP is 66.5 to 67.0 of about 82.5, decks are 23.8 to 23.9 cards, and 18 to 19% of deck cards are upgraded. These are all part 3's values.
- Players arrive at the boss holding 1.27 to 1.45 potions and use 1.20 to 1.34 of them in the fight.
- Median death turn is still 5 for Kaiser Crab and 6 for the other two bosses.

The models have not trained on any of the new content yet. Plan 2c starts after the merge, and the retrain on all new content comes after 2c.

## Part 2c results (2026-11-21)

Part 2b's pair (`ppo_sts2_sim_boss_g3` and `ppo_sts2_sim_boss_run_g3`), grown into the plan 2c layout at the maps commit (relics by name, 19 new cards and curses, Shaped Rock appended to each potion one-hot, the Ancient observation block and the new actions appended). No training. Grow commands, from `agent/`, both exit 0:

- `grow.py models/ppo_sts2_sim_boss_g3.zip models/ppo_sts2_sim_boss_g4.zip --env combat --insert-cards` gave "grow self-check ok: 3559->4201 inputs, 402->470 actions".
- `grow.py models/ppo_sts2_sim_boss_run_g3.zip models/ppo_sts2_sim_boss_run_g4.zip --env run --insert-cards` gave "grow self-check ok: 2693->4100 inputs, 339->394 actions".

`test_grow` checks that the grown pair takes the same action as g3 on states recorded at 3f3d51b: 200 run decisions and 40 combat states.

Same eval as before (`run.py --model models/ppo_sts2_sim_boss_g4.zip --maps generated --run-model models/ppo_sts2_sim_boss_run_g4.zip --runs 500 --n 16`, under `caffeinate -i`, exit 0, `stuck=0`, no traceback, 33 min):

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Part 2b: boss_g3 pair | 93.8% | 7.8% | 12.1 | 352 | 7.04 | 3.31 | 28 / 145 / 67 / 218 |
| Part 2c: boss_g4 pair | 93.4% | 18.4% | 13.1 | 377 | 7.46 | 5.66 | 26 / 101 / 44 / 230 |

- **Act 1 rule met.** 93.4% is above the 89.8% floor (0.4 points under 2b's 93.8%, inside noise). The part 2c row also has 3 Act 1 elite and 4 Act 1 monster deaths.
- Act 2 clear rose from 7.8% to 18.4%. The run model is untrained on the Ancient decision, so its zero logits take option 0 at every Ancient (Neow's option 0 across seeds 0-499: Winged Boots 52 (inert), Scroll Boxes 34, Kaleidoscope 34, Arcane Scroll 33, Fishing Rod 32, Neow's Torment 32, Golden Pearl 32, Phial Holster 30, Lost Coffer 27, Precise Scissors 25, Lead Paperweight 25, Booming Conch 24, New Leaf 24, Pomander 21, Stone Humidifier 19, Small Capsule 18, Lava Rock 14, Nutritious Oyster 13, Neow's Talisman 11). Runs now hold 5.66 relics against 3.31, and the extra ones are free Neow and Act 2 Ancient relics, which the game gives too. No single relic accounts for the rise (Paels Flesh, held at 109 boss fights, won 40% against 30% overall). The retrain will show how much of it holds.

- **Patch scope.** Relics, Neow and the Ancients follow the game's 2026-11-20 patch; cards and monsters were still pre-patch here (the 2026-09-15 decompile). They were re-synced on 2026-11-28: see `2026-11-28-patch-resync-design.md`.
- **Final-review fixes postdate these numbers.** The 500-run results above predate the final-review fixes: Glass Eye no longer rolls upgrades (the game never did), Brightest Flame (loses 2 Max HP) and Relax (16 Block) are re-synced to the patched game, and the Entropic Brew hang under Sozu is fixed. A 100-run sanity eval of the same pair (`--runs 100 --n 16`, exit 0, `stuck=0`) gave Act 1 89.0%, Act 2 18.0%, avg floor 13.6; 100 runs have about 3 points of noise, so 89.0% against the 89.8% floor is not distinguishable from the 93.4% above. A 500-run re-eval at the fixed head (70691b0, same flags as above) settled it: Act 1 93.4%, Act 2 18.6%, avg floor 13.1, `stuck=0`, relics/run 5.67. That is the same as before the fixes.

Boss analysis (`boss_report.py` on the grown pair, 1,500 runs, 917 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_g4.jsonl`, exit 0):

| Boss | Reference won | g1 won | g2 won | Part 3 won | Part 2b (g3) won | Part 2c (g4) won |
|---|---|---|---|---|---|---|
| Kaiser Crab | 0 / 104 (0%) | 3 / 116 (3%) | 4 / 114 (4%) | 21 / 221 (10%) | 21 / 264 (8%) | 60 / 299 (20%) |
| Knowledge Demon | 10 / 103 (10%) | 7 / 117 (6%) | 6 / 127 (5%) | 40 / 204 (20%) | 49 / 241 (20%) | 104 / 297 (35%) |
| The Insatiable | 11 / 124 (9%) | 15 / 104 (14%) | 15 / 131 (11%) | 58 / 210 (28%) | 72 / 237 (30%) | 111 / 321 (35%) |
| All | 21 / 331 (6%) | 25 / 337 (7%) | 25 / 372 (7%) | 119 / 635 (19%) | 142 / 742 (19%) | 275 / 917 (30%) |

- Arrival HP is 69.6 to 70.4 of about 83.5, decks are 24.7 to 25.1 cards, 22% of deck cards are upgraded, and players hold 6.3 to 6.5 relics.
- Players arrive holding 1.33 to 1.57 potions and use 1.13 to 1.43 of them in the fight.
- Median death turn is 6 for all three bosses.

The models have not trained on any of the new content yet. The retrain on all new content follows the merge.

## Retrain on all new content (2026-11-24)

The part 3 queue rerun on the g4 pair (`.superpowers/queue/boss2c.sh`, from a frozen worktree at a957a0f, all stages exit 0):

| Stage | Resumes | Steps | ep_rew_mean first / last | Output |
|---|---|---|---|---|
| A: combat, single fights (`--encounters hive,act1 --random-decks --prompt-practice`) | boss_g4 | 265.08M to 285.07M | 11.0 / 10.8 | `ppo_sts2_sim_r2c_a_final` |
| B: combat inside runs (`--run-mode --run-model boss_run_g4`) | r2c_a | 285.08M to 305.07M | 9.49 / 9.52 | `ppo_sts2_sim_r2c_b_final` |
| R: run policy (`--run-policy --event-practice --combat-model r2c_b`) | boss_run_g4 | 29.07M to 35.07M | 3.95 / 4.08 | `ppo_sts2_sim_r2c_run_final` |

Same eval as before (`run.py --model models/ppo_sts2_sim_r2c_b_final.zip --maps generated --run-model models/ppo_sts2_sim_r2c_run_final.zip --runs 500 --n 16`, exit 0, `stuck=0`):

| Pair | Act 1 | Act 2 | Avg floor | Gold spent | Potions used | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|---|---|
| Part 2c: boss_g4 pair (re-eval at 70691b0) | 93.4% | 18.6% | 13.1 | 379 | 7.47 | 5.67 | 26 / 100 / 48 / 226 |
| Retrain: r2c pair | 91.2% | 39.2% | 13.8 | 369 | 6.72 | 6.38 | 34 / 56 / 37 / 167 |

- Act 2 clear more than doubled, from 18.6% to 39.2%. Act 1 fell 2.2 points (500 runs have about 1.3 points of standard error), so it may be a small real loss.
- The run policy now learns the Neow and Ancient choices instead of always taking option 0.
- Event choices sharpened against g4: Byrdonis Nest takes the max HP 99% (66 of 67), Jungle Maze takes the safe gold 100% (62 of 62), Sunken Statue takes Sword of Stone 82%, The Legends Were True pays 8 HP for a potion 96%. The random baseline stays near 50% on each.

Boss analysis (`boss_report.py`, 1,500 runs, 1,083 boss fights in `~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_r2c.jsonl`, exit 0):

| Boss | Part 3 won | Part 2c (g4) won | Retrain (r2c) won |
|---|---|---|---|
| Kaiser Crab | 21 / 221 (10%) | 60 / 299 (20%) | 146 / 343 (43%) |
| Knowledge Demon | 40 / 204 (20%) | 104 / 297 (35%) | 239 / 398 (60%) |
| The Insatiable | 58 / 210 (28%) | 111 / 321 (35%) | 221 / 342 (65%) |
| All | 119 / 635 (19%) | 275 / 917 (30%) | 606 / 1,083 (56%) |

- Success 1 (win more than half of the Act 2 boss fights) is met: 606 of 1,083 (56%). Its guard holds: 363 of 500 eval runs reach the Act 2 boss (117 before) and Act 2 clear is 39.2% (2.2% before). In the 500-run eval the bot wins 196 of 363 boss fights (54%). Kaiser Crab stays the hardest at 43%. Success 2 (staged real-game boss fights) is not run.
- Won against lost fights (averages at arrival): HP 92% against 83% of max, potions held 1.85 against 1.41, used 1.62 against 1.38; decks are alike (23.9 against 24.1 cards, 28% against 26% upgraded).
- Arrival HP rose to 73.5 to 74.7 of about 84 (g4: 69.6 to 70.4), and 26% to 28% of deck cards are upgraded (g4: 22%).
- Cards and monsters were still pre-patch for this retrain (see Part 2c results); the re-evaluation on the re-synced sim is in `2026-11-28-patch-resync-design.md`.

## Not in scope

- Act 3, Ascension, other characters.
- Making any boss or fight easier, or skipping hard content (anti-goal).

## Left to the builder

- Branch and worktree layout. Follow the `act2` pattern: a working worktree and a frozen copy for training.
- How the analysis is computed, observation encoding, network size, step counts and training stages.
- The debug commands for staging live fights. Check the dev console (`MegaCrit.Sts2.Core.DevConsole`) for setting the deck, upgrading cards and starting a chosen encounter.
- Where each new rule is documented. Follow `CLAUDE.md`'s doc scopes, with results in this spec.
