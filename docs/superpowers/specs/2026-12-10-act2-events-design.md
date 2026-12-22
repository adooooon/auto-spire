# Act 2 events: design

## Intent

Act 2 is where runs end: in the retrain 3 eval, 221 of 240 deaths were in Act 2 (157 at its boss). Act 2's "?" rooms draw from 26 events. 7 are modeled: the 6 shared events from the Act 1 events plan and Slippery Bridge. The other 19 are empty rooms, so the run policy never practices the choices the game offers there: card removals, relic trades, enchantments, new cards, a knight fight. The user wants 16 of the 19 modeled from the decompiled source and checked live, then a retrain (retrain 4) on a sim that matches the game's Act 2.

## Goals

- 16 events play in the sim exactly as in the game: options, IsAllowed, locked options, rolled values and every effect.
- What they need is modeled too: 5 cards, 6 relics, 3 enchantments, 1 potion and 1 monster (below).
- The run policy sees each option through the same option description the Act 1 events use (`Option`), extended where these events need it, so what it learned at Act 1 events carries over.
- The live bot plays all 16 with the run policy, and each has a live check.
- Grown models (from the retrain 3 pair) act exactly as before on old states (`test_grow`).

## Non-goals

- The retrain itself. It runs after this plan is merged, as its own step, the same recipe as retrain 3.
- Fake Merchant, Crystal Sphere and Colorful Philosophers. They stay empty rooms (the user's call: Fake Merchant needs a shop inside an event, 10 fake relics and a new monster; Crystal Sphere is an 11×11 minigame; Colorful Philosophers needs the other characters' card pools). A later plan may take the first two.
- Act 3 (also The Lantern Key card's Act 3 effect, below).

## Anti-goals

- The sim must never be easier than the game. A rule that can't be modeled exactly is modeled in the harder direction and marked with a `ponytail:` comment.
- No change to the odds of meeting any event beyond fixing IsAllowed to match the source: the pool, its order and the visit counter already match the game.
- No reshuffled old indices: new inputs and actions are appended (relic one-hots excepted, which `grow.py` maps by name, as before).

## Constraints

- Every rule comes from `decompiled/MegaCrit.Sts2.Core.Models.Events/<Name>.cs` and the card, relic, enchantment, potion, power and monster files it uses. The builder reads each file for anything this table summarizes.
- The obs and action layout grows only by appending; `grow.py` grows both models from `ppo_sts2_sim_r3_b_final` / `ppo_sts2_sim_r3_run_final`; `test_grow` passes on a re-recorded fixture.
- Live checks run against the modded game; training and evals need AC power and `caffeinate -i`.

## Approaches

- **Extend the Act 1 events machinery (picked).** Each option gets the existing general description (HP, gold, max HP, relic, card added, prompt, card reward, potions, fight), plus the few fields these events add. The models are grown by name from the retrain 3 pair, then retrained.
- **Train fresh models:** dropped. It throws away about 340M steps of training, and Act 2 would be learned from nothing on an 8 GB laptop.
- **One input per event instead of a general description:** dropped. Nothing learned at one event carries to another, and it needs far more inputs.
- **Cap event options at 3 (drop one of Wongos' buttons):** dropped. The models grow for the new cards and relics anyway, so a 4th option slot costs almost nothing.

The user also chose the scope: 16 of the 19 unmodeled events (groups 1 and 2 below, plus The Lantern Key and Welcome to Wongos).

## The 16 events (from the source)

All are in Act 2's pool (`HIVE_EVENT_ALLOWED`); "Act 2 only" marks shared events whose IsAllowed rules out Act 1. "Prompt" means the existing deck prompt (`deck_choices` / `deck_pick`). "Bag relic" means `RelicFactory.PullNextRelicFromFront`. HP losses are unblockable.

**Existing pieces only**

| Event | IsAllowed | Options |
|---|---|---|
| Amalgamator | ≥ 2 removable Basic Strikes and ≥ 2 removable Basic Defends | Combine Strikes: remove 2 Basic Strikes (prompt), add Ultimate Strike. Combine Defends: same with Defends, add Ultimate Defend. |
| Infested Automaton | always | Study: add a random Power from the Ironclad pool (default odds, the creation path's NoUpgradeRoll rules apply). Touch Core: add a random 0-cost (not X-cost) card from the Ironclad pool. |
| Lost Wisp | always | Claim: add Decay, gain the Lost Wisp relic. Search: gain [60 ± 15] gold. |
| Ranwid the Elder | Act 2 only; gold ≥ 100, a potion, a tradable relic | Potion: give a random held potion (named when the event starts), gain a bag relic. Gold: pay 100, gain a bag relic. Relic: give a random tradable relic (named when the event starts), gain 2 bag relics. Potions can't be used or discarded during the event. |
| Relic Trader | Act 2 only; ≥ 5 tradable relics (sim: ≥ 5 relics, fix) | 3 trades, each: lose a named owned relic (3 random tradable ones), gain a named new relic (3 bag relics, pulled when the event starts). |

**One small addition each**

| Event | IsAllowed | Options |
|---|---|---|
| Bugslayer | always | Extermination: add Exterminate. Squash: add Squash. |
| Spirit Grafter | always | Let It In: heal 25, add Metamorphosis. Rejection: upgrade 1 (prompt), then 10 HP. |
| Zen Weaver | gold ≥ 125 | Breathing Techniques: pay 50, add 2 Enlightenment. Emotional Awareness: remove 1 (prompt), pay 125. Arachnid Acupuncture: remove 2 (prompt), pay 250 (locked if gold < 250). |
| Colossal Flower | HP ≥ 19 | Up to 3 pages. Page 1: Extract (35 gold) or Reach Deeper (5 HP). Page 2: Extract (75 gold) or Reach Deeper (6 HP). Page 3: Extract Instead (135 gold) or Pollinous Core (7 HP, gain the relic). |
| Field of Man-Sized Holes | a card that can take Perfect Fit | Resist: remove 2 (prompt), add Normality. Enter Your Hole: Perfect Fit on 1 (enchant prompt). |
| Potion Courier | Act 2 only | Grab Potions: 3 Foul Potion offers. Ransack: 1 random Uncommon potion offer (Ironclad + shared pools, `PlayerRng.Rewards`). |
| Stone of All Time | Act 2 only; a potion | Lift: discard a random held potion (named when the event starts), +10 max HP. Push: 6 HP, then Vigorous 8 on 1 Attack (enchant prompt; locked if nothing can take it). Potions can't be used or discarded during the event. |
| Symbiote | Act 2 only | Approach: Corrupted on 1 Attack (enchant prompt; locked if nothing can take it). Kill With Fire: transform 1 (prompt). |
| Doll Room | Act 2 only | Random: gain a random one of the 3 doll relics. Take Some Time: 5 HP, then choose 1 of 2 random dolls. Examine: 15 HP, then choose 1 of all 3. |

**Medium**

| Event | IsAllowed | Options |
|---|---|---|
| The Lantern Key | always | Return the Key: gain 100 gold. Keep the Key: a second page with one option, Fight: the Mysterious Knight (`MysteriousKnightEventEncounter`, a Monster room). Winning gives the Monster room's normal rewards plus a Lantern Key card reward (`SpecialCardReward`), then the event ends. |
| Welcome to Wongos | Act 2 only; gold ≥ 100 | Bargain Bin: pay 100, gain a Common shop relic. Featured Item: pay 200, gain a named Rare shop relic (pulled when the event starts). Mystery Box: pay 300, gain Wongo's Mystery Ticket. Leave: downgrade a random upgraded card (if any). Each paid option is locked if unaffordable. Wongo points (saved in the profile, a badge relic every 2,000) are not modeled (`ponytail:`, harder: the sim never gives the badge). |

## New pieces

The builder reads each file for exact values, upgrades and hooks.

- **Cards**
  - **Squash**: 1-cost Attack, 10 damage and 2 Vulnerable (upgraded 12 and 3).
  - **Exterminate**: 1-cost Attack, 3 damage × 4 to all enemies (upgraded 4 × 4).
  - **Metamorphosis**: 2-cost Skill, Exhaust; adds 3 random Ironclad Attacks to the draw pile, free this combat (upgraded 5).
  - **Enlightenment**: 0-cost Skill, Exhaust; cards in hand cost at most 1 this turn (upgraded: this combat).
  - **Lantern Key**: Unplayable Quest card. Its only effects are in Act 3, so in Acts 1–2 it is a dead card. Modeled like the existing quest card (`QUEST_CARD`).
- **Relics**
  - **Pollinous Core**: every 4th turn, draw 2 more cards.
  - **Lost Wisp**: playing a Power deals 8 damage to all enemies.
  - **Daughter of the Wind**: playing an Attack gives 1 Block.
  - **Mr. Struggles**: at the start of each turn, deal damage equal to the turn number to all enemies.
  - **Bing Bong**: every card added to the deck is added again as a copy (copies don't copy).
  - **Wongo's Mystery Ticket**: the 5th combat's own rewards include 3 extra relics (AfterCombatEnd counts before ModifyRewards); then it is used up.
- **Enchantments**
  - **Perfect Fit**: when the draw pile is reshuffled (not the first shuffle), the card goes on top.
  - **Vigorous N**: the card's attacks deal +N damage until it's played; then it is disabled. Whether that resets each combat comes from the source.
  - **Corrupted**: the Attack deals 1.5× damage, and playing it costs 2 HP.
- **Potion**
  - **Foul Potion**: in combat, 12 damage to every non-pet creature, the player included (from the source: `Creatures.Where(!IsPet)`). Out of combat it can be thrown at a merchant for 100 gold. My call: the sim models the shop throw (the run policy gets it as a shop action) because skipping it would make the sim harder only by a little, and it's cheap; if it turns out costly, it's dropped with a `ponytail:` comment.
- **Monster**
  - **Mysterious Knight**: Flail Knight (`Monsters/FlailKnight.cs`, not in the sim yet) with +6 Strength and 6 Plating at the start of the fight.

## What the run policy sees

- The **event one-hot** grows by the 16 new events (appended).
- **Option slots go from 3 to 4** (Wongos). The 4th slot is appended.
- Each slot keeps the Act 1 description and adds (encoding is the builder's):
  - **the relic gained by identity**, over all relic ids plus "bag relic", replacing the 5-slot event-relic one-hot's role for new events (Relic Trader, Wongos' Featured Item, the dolls, Pollinous Core, Lost Wisp, the Mystery Ticket);
  - **the relic lost by identity** (Ranwid's Relic, Relic Trader);
  - **how many bag relics** (Ranwid's Relic gives 2);
  - **a random card downgraded** (Wongos' Leave);
  - **which potion an offer gives** when it's known (Foul Potion), next to the existing count.
- **Event-level state**: Colossal Flower's page; Doll Room's second page shows the offered dolls through the relic-gained field.
- Old events fill the new fields with zeros or their true values, and old inputs keep their values, so old states look the same to the grown models.

## Actions and follow-ups

- **A 4th event option is an appended action**, like the 3rd was.
- **Deck prompts** reuse the "deck" decision (removals, upgrade, transform, enchant).
- **Card additions** go through the normal deck-add path, so Bing Bong copies them.
- **Potion offers** reuse "potion".
- **Multi-page events** (Colossal Flower, Doll Room, The Lantern Key) are the same event with new options, as Tablet of Truth's pages are.
- **The Lantern Key's fight** runs through the run env's normal event-fight path (as Dense Vegetation's does), with the Lantern Key card reward added to the Monster room's rewards.
- **Foul Potion's shop throw** is a shop action when a Foul Potion is held.

## Live

- `live.py` plays all 16 events through the run policy, building option descriptions from the mod's event state. The mod may need to send more of it: the named potion and relic (Ranwid, Stone, Relic Trader, Wongos), Colossal Flower's page, Doll Room's offered dolls. The builder checks what `/state` sends now.
- **Live checks**: one per event, plus one per new card, relic, enchantment and Foul Potion, each comparing the outcome with the sim, as the Act 1 event checks did. Act 2 events need the run moved to Act 2 (`live_act2_check.py` shows how).
- `sim.validate` covers the new cards, relics and enchantments in fights, and the Mysterious Knight.

## Eval and done

- `run.py --maps generated --runs 500 --n 16` with the grown, untrained models. `stuck=0` is the hard check.
- Act 1 states look the same to the grown models, so **Act 1 must stay within noise of retrain 3's 96.2%** (floor 94%). Act 2 may drop before the retrain: the new options are chosen blindly, and some are costly (Doll Room's Examine, Corrupted, Spirit Grafter's Rejection). That's recorded, not a blocker; retrain 4 is the real test.
- The spec's Results section records Act 1, Act 2 and the Act 2 boss against the r3 row (96.2 / 52.0 / 62.4%).
- Docs: `docs/game-architecture.md` (events, new pieces), `docs/modding-approach.md` (live checks), the README's coverage line.

## Calls made in writing this (for the user to check)

- Foul Potion's shop throw (100 gold) is modeled.
- Wongo points and the badge relic are not modeled (harder direction).
- The Lantern Key card is a dead card in Acts 1–2, modeled like the existing quest card.
- The relic gained and lost are shown by identity over all relic ids. That adds roughly 1,500 inputs (4 slots × about 375); the builder may use a smaller encoding if it keeps the identity.
- The retrain stays a separate step after the merge, with retrain 3's recipe.

## Left to the builder

- The encoding of the new option fields, and their scales.
- Task split and order.
- How Bing Bong, the Mystery Ticket and Foul Potion's shop throw hook into the sim and run env.
- Mod changes and the console commands used for live checks.
- Any rule detail the tables summarize, read from the source.

## Results

Eval: `run.py --maps generated --runs 500 --n 16` with the grown, untrained g7 pair (`ppo_sts2_sim_act2ev_g7` / `_run_g7`): the r3 pair with the new inputs added, not trained on the new events. Log `.superpowers/act2events/eval500.log`. Exit 0, `stuck=0`. The next step is retrain 4.

| | Act 1 | Act 2 | Act 2 boss won | Avg floor |
|---|---|---|---|---|
| r3 (retrain 3) | 96.2% | 52.0% | 62.4% (1500-run report) | 14.1 |
| **g7 (Act 2 events, grown)** | **96.2%** | **55.8%** | **279 / 423 (66.0%)** | **14.1** |
| r4 (retrain 4, from g7) | 94.6% | 49.8% | 249 / 400 (62.3%); 1500-run report 794 / 1216 (65.3%) | 14.1 |

- **Act 1 is unchanged** from r3 (96.2%, above the 94% floor), as expected: Act 1 states look the same to the grown models.
- **Act 2 rose** (52.0% to 55.8%) with the new events chosen by models that haven't seen them. Both runs are 500 runs, so a few points is within noise.
- **The boss rate is not the same measurement as r3's 62.4%.** r3's came from a separate 1500-run boss report. Here it is Act 2 clears / (clears + deaths at A2 Boss) in this 500-run eval: 279 clears (55.8% of 500) and 144 boss deaths.
- **Deaths by room:** A2 Boss 144, A2 Monster 34, A2 Elite 24, A1 Boss 11, A1 Elite 5, A1 Monster 3. No run died in an event.
- **Events:** 3.47 per run, 95% modeled.
- **New events' option shares** (first / second / third option; n = decisions in the 500 runs): Amalgamator 35/65/0 of 37, Infested Automaton 32/68/0 of 41, Lost Wisp 45/55/0 of 42, Ranwid the Elder 0/56/44 of 16, Relic Trader 12/12/75 of 8, Bugslayer 23/77/0 of 39, Spirit Grafter 16/84/0 of 32, Zen Weaver 24/19/57 of 21, Colossal Flower 7/93/0 of 81 (every page), Field of Man-Sized Holes 22/78/0 of 32, Potion Courier 37/63/0 of 35, Stone of All Time 70/30/0 of 37, Symbiote 62/38/0 of 47, Doll Room 4/22/74 of 101, The Lantern Key 52/48/0 of 65, Welcome to Wongos 11/29/21 of 28 (the log prints three shares; the remaining 39% is the 4th option, Leave).
- **Costly blind choices:** Doll Room's Examine (the third option, 15 HP) is taken 74% of the time, and Colossal Flower's "Reach Deeper" 93% (HP at every page). The Lantern Key's Keep (the Mysterious Knight fight) is taken 48%. None showed up as deaths in an event; the Act 2 total still rose.
- The retrain is the real test. The live results are in `docs/modding-approach.md` (2026-12-10).
- **Retrain 4 did not beat g7** (2026-12-22; log `.superpowers/queue/r4_eval.log`, boss report `r4_report.log`). Act 1 fell 96.2 to 94.6% and Act 2 55.8 to 49.8%, with the same 500-run eval. Act 2's drop is about 2.7 standard errors, so probably real. On the same measurement the boss fell 66.0 to 62.3%. The separate 1500-run boss report (Kaiser Crab 54%, Knowledge Demon 68%, The Insatiable 73%) gives 65.3%, against r3's 62.4% on that report. Deaths: A2 Boss 151, A2 Monster 48, A2 Elite 25, A1 Boss 22. g7 stays the best pair; retrain 5 starts from g7, not r4.
