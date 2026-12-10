# Act 1 events: design

## Intent

The sim models 5 of the 21 events Act 1's "?" rooms draw from. The other 16 are empty rooms: the sim walks the player through and nothing happens. The game offers real choices there: upgrades, transforms, removals, relics, curses, potions, enchantments, a fight. The user wants all 16 modeled from the decompiled source and checked live, so that the one retrain that follows learns from a sim that matches the game. This is the second half of "the missing events and relics" (the enchantments plan was the first), chosen as the highest-impact work before that retrain.

## Goals

- All 16 events play in the sim exactly as in the game, in every act whose pool holds them (the user's call: the 6 shared events, Brain Leech, Room Full of Cheese, Self Help Book, Tea Master, The Future of Potions and This or That, play in Act 2 too, with Act 2's values such as its card-reward odds, as Slippery Bridge already does): options, conditions (IsAllowed, locked options), rolled values (CalculateVars) and every effect.
- What they need is modeled too: 4 relics (Bone Tea, Ember Tea, Tea of Discourtesy, Chosen Cheese), 4 cards (Peck, Toric Toughness with ToricToughnessPower, Spore Mind, Poor Sleep) and Dense Vegetation's event fight.
- The run policy sees each option as a description of what it does (approach A below), so what it learns at one event carries over to others.
- The live bot plays all 21 events with the run policy, and each new event has a live check.
- The grown models (from `ppo_sts2_sim_ench_g5` / `ppo_sts2_sim_ench_run_g5`) act exactly as before on old states (`test_grow`).

## Non-goals

- The retrain. It comes after this plan is merged, as its own step.
- Act 2's own events (Hive.AllEvents). They stay empty rooms. The option description is built so they can use it later. The 6 shared events are not in this group: they play in Act 2.
- Act 3.

## Anti-goals

- The sim must never be easier than the game. A rule that can't be modeled exactly is modeled in the harder direction and marked with a `ponytail:` comment.
- No change to the odds of meeting any event: the pool, its order and IsAllowed already match the game, and an event becoming "modeled" must not change which events a seed meets.
- No reshuffled old indices: new observation inputs and actions are appended (relic one-hots excepted, which grow.py maps by name, as before).

## Constraints

- Every rule comes from `decompiled/MegaCrit.Sts2.Core.Models.Events/<Name>.cs` and the relic, card and power files it uses.
- The obs and action layout grows only by appending; `grow.py` grows the two models; `test_grow` must still pass on the recorded fixture.
- Live checks run against the modded game; training and evals need AC power and `caffeinate -i`.

## Approaches

The choice was how the run policy sees an event's options. Today it sees the event's one-hot and each option's HP / gold / max-HP change.

- **A. Describe what each option does (picked).** Each option gets the same effect description: HP, max HP and gold changes, relic gained, card or curse added, the deck prompt it opens, card reward, potions gained or traded, a fight. Each event is met in roughly 1 run in 5, too rarely to learn each one by itself; with a shared description, "upgrade a card" learned at Aroma of Chaos carries to Sapphire Seed and Tablet of Truth, and later to Act 2 and 3 events. Cost: more inputs, and a description written for each event.
- **B. Event identity plus numbers.** Grow the event one-hot to 21, widen to 3 options with the same three numbers, plus the few things that vary (Tablet's page, Future of Potions' potion per option). Less work, but each event is learned alone from a few visits, and nothing carries to later acts.
- Dropped: only widening the options. The policy couldn't tell a relic from a curse.

The user picked A, as one plan (not split into "existing pieces first, new cards/relics second").

## The 16 events (from the source)

Values in brackets are rolled when the event starts. "Prompt" means the existing deck prompt (`deck_choices` / `deck_pick`), which already handles upgrade, transform, remove and enchant with Eternal and can-enchant rules.

| Event | IsAllowed | Options |
|---|---|---|
| Aroma of Chaos | always | Let Go: transform 1 (prompt). Maintain Control: upgrade 1 (prompt). |
| Dense Vegetation | always (solo) | Trudge On: 8 HP (unblockable), then gain [61-99] gold. Rest: heal the rest-site amount (`HealRestSiteOption.GetHealAmount`), then a fight with Wrigglers (`DenseVegetationEventEncounter`, not stunned) with a Monster room's normal rewards (corrected from the live check: `ShouldGiveRewards` stays true; the event adds no extra rewards), then the event ends. |
| Luminous Choir | gold ≥ cost [149 − 0..49] | Reach Into the Flesh: remove 2 (prompt), add Spore Mind. Offer Tribute: pay the cost, gain a bag relic (locked if gold < cost). |
| Morphic Grove | gold ≥ 100 and ≥ 2 transformable cards | Group: lose all gold, transform 2 (prompt). Loner: +5 max HP. |
| Sapphire Seed | always | Eat: heal 9, upgrade 1 (prompt). Plant: Sown on 1 (enchant prompt). |
| Tablet of Truth | always | Decipher: lose 3 max HP and upgrade a random upgradable card; again for 6, 12, 24, then max HP − 1, which upgrades every card; a cost ≥ max HP kills. Give Up ends it after the first. Smash (first page only): heal 20. |
| Unrest Site | HP ≤ 70% of max | Rest: heal to full, add Poor Sleep. Kill: lose 8 max HP, gain a bag relic. |
| Wellspring | always | Bottle: one random potion offer (Ironclad + shared pools, `PlayerRng.Rewards`). Bathe: remove 1 (prompt), add Guilty. |
| Whispering Hollow | gold ≥ 44 | Gold: pay [35 ± 9], two potion rewards. Hug: transform 1 (prompt), then 9 HP (unblockable). |
| Wood Carvings | a removable Basic card | Bird: transform a Basic card into Peck. Snake: Slither on 1 (enchant prompt; locked if nothing can take it). Torus: transform a Basic card into Toric Toughness. |
| Brain Leech | Act 1 or 2 | Share Knowledge: pick 1 of 5 cards (default odds, not cancelable). Rip: 5 HP, then a colorless 3-card reward. |
| Room Full of Cheese | Act 1 or 2 | Gorge: pick 2 of 8 cards (uniform odds). Search: 14 HP, gain Chosen Cheese. |
| Self Help Book | always | Read the Back: Sharp 2 on an Attack. Read Passage: Nimble 2 on a Skill. Read Entire Book: Swift 2 on a Power. Each is locked without an eligible card; with none, only "leave". |
| Tea Master | Act 1 or 2, gold ≥ 150 | Bone Tea (50 gold), Ember Tea (150 gold), Tea of Discourtesy (free). Paid ones locked if unaffordable. |
| The Future of Potions | ≥ 2 potions | One option per potion, up to 3: discard it for an upgraded 3-card reward of a rolled type (no Power for Common / Token potions) and a rarity set by the potion's rarity (uniform odds). |
| This or That | always | Plain: 6 HP (unblockable), gain [41-68] gold. Ornate: a bag relic, add Clumsy. |

The two existing IsAllowed shortcuts that the enchantments made wrong are fixed: Morphic Grove counts transformable cards and Wood Carvings removable Basic cards (Tezcatara's Ember Strikes are Eternal).

New pieces:

- **Bone Tea**: on turn 1 of the next combat, upgrade the hand; one use.
- **Ember Tea**: +2 Strength on entering each of the next 5 combats.
- **Tea of Discourtesy**: shuffle 2 Dazed into the draw pile before the next combat; one use.
- **Chosen Cheese**: +1 max HP after every combat.
- **Peck**: an event Attack, 2 damage × 3.
- **Toric Toughness**: a 2-cost event Skill, 5 Block (7 upgraded) now and again after Block clears on each of the next 2 turns.
- **Spore Mind**: a 1-cost curse with Exhaust.
- **Poor Sleep**: an Unplayable, Retain curse.

The builder reads each file for anything not shown here (upgrade values, hooks).

## What the run policy sees (approach A)

- An **event one-hot** over all 21 Act 1 events (the 6 shared events use the same slot in Act 2).
- **Up to 3 option slots** (Self Help Book, Tea Master, Wood Carvings and Future of Potions have 3). Each slot holds:
  - whether the option is available (locked options are masked);
  - HP, max HP and gold changes, including "lose all gold" as its amount and heals as HP;
  - a relic one-hot over the 4 new event relics plus "random bag relic";
  - a card one-hot over `CARD_IDS` for a card or curse it adds, or the card a transform turns into (Peck, Toric Toughness);
  - the deck prompt it opens: kind (upgrade, transform, remove, enchant, random upgrade, upgrade all), count, and the enchantment one-hot with its amount;
  - a card reward: number of cards, picks, rarity, card type, colorless, upgraded;
  - potions gained, and the potion slot it trades;
  - whether it starts a fight.
- **Event-level state**: Tablet of Truth's page and next cost.
- The 5 already-modeled events fill the same description as the new ones. Their old inputs keep their values, so old states look the same to the grown models.
- The old per-option HP / gold / max-HP inputs are filled in truthfully for the new events too (the user's call), so the grown models see part of each new option's cost before the retrain: Decipher's max-HP loss, Unrest Site's Kill, This or That's HP.
- The exact encoding (scales, field order) is the builder's.

## Actions and follow-ups

- **A third event option is an appended action** (as `PICK_4` was), so `REST = EVENT + 2` and everything after it stay where they are.
- **Deck prompts** reuse the existing "deck" decision.
- **Card rewards** reuse "pick": Brain Leech's Rip and Future of Potions' 3 upgraded cards.
- **Potion offers** reuse "potion": Wellspring's Bottle and Whispering Hollow's 2.
- **Grid picks** (Brain Leech's 1 of 5, Room Full of Cheese's 2 of 8) are wider than "pick", which holds 4. My call: they reuse the deck prompt's pick-a-card-by-id actions over the offered cards, with the grid's cards shown as appended inputs. Share Knowledge must take one; Gorge takes 2 (whether it can stop early comes from the source).
- **Tablet of Truth's later pages** are the same event with new options, as Slippery Bridge's "hold on" is now.
- **Dense Vegetation's fight** runs through the run env's normal fight path as a Monster room, rewards included, and then the event ends. Whether it counts as a combat for Ember Tea, Chosen Cheese, Guilty, Burning Blood and potion drops comes from the source (`EnterCombatWithoutExitingEvent`, the room type).

## Live

- `live.py` plays every modeled event through the run policy, building the option descriptions from the mod's event state.
- The mod may need to send more of each event's state: rolled vars, locked flags, Future of Potions' potion-to-type map, and Tablet's page. The builder checks what `/event` sends now.
- **Live checks**: one per new event (plus an Act 2 check for each of the 6 shared events), plus one per new relic and card. Each checks the outcome against the sim, the way the enchantment checks did.
- `sim.validate` covers the new cards and relics in fights.

## Eval and done

- Same eval as before: `run.py --maps generated --runs 500 --n 16` with the grown models. `stuck=0` is the hard check. The models haven't trained on events yet, and some new options are costly when chosen blindly (Tablet of Truth's Decipher, Unrest Site's Kill, Dense Vegetation's fight), so the numbers may drop for the right reason. The user's call: if Act 1 lands below the usual 89.2% floor, it is recorded as expected before the retrain, not treated as a blocker, and the retrain is the real test. The spec's Results section records Act 1, Act 2 and the Act 2 boss against the g5 row (91.2 / 38.4).
- Docs: `docs/game-architecture.md` (events, new relics and cards), `docs/modding-approach.md` (live checks), the README's coverage line.

## Left to the builder

- The encoding details above.
- Task split and order.
- How the event fight plugs into `run_env`.
- Mod changes, and the console commands used for live checks.
- Any rule detail the table summarizes, read from the source.

## Results

Eval: `run.py --maps generated --runs 500 --n 16` with the grown, untrained g6 pair (`ppo_sts2_sim_events_g6` / `_run_g6`), on the final code (Dense Vegetation's fight with its Monster-room rewards, no upgrade roll on event cards, Tiny Mailbox on the heal), log `.superpowers/events/eval500b.log`. Exit 0, `stuck=0`.

| | Act 1 | Act 2 | Act 2 boss won | Avg floor |
|---|---|---|---|---|
| g5 (enchantments, grown) | 91.2% | 38.4% | | |
| g6 (Act 1 events, grown) | 90.0% | 39.6% | 198 / 368 (53.8%) | 13.8 |

- **Deaths by room:** A2 Boss 170, A2 Monster 42, A2 Elite 40, A1 Boss 28, A1 Monster 13, A1 Elite 9. No run died in an event.
- **Act 1 is above the 89.2% floor.** An earlier run on the pre-review code (no rewards after Dense Vegetation's fight, upgrade rolls on event cards) gave 89.2 / 40.4.
- **Costliest blind choices** (share of that event's decisions): Tablet of Truth's Decipher 67% of 120 (max HP lost on every page), Dense Vegetation's Rest-and-fight 96% of 47, Morphic Grove's "lose all gold" 90% of 42, Unrest Site's Rest (Poor Sleep) 88% of 8.
- **The third option is never chosen** (EVENT_3 is a new action at logit 0, below the old options' logits); the retrain is what teaches it.
- The retrain is the real test of this work.

### Retrain 3

From the g6 pair, the same stages as retrain 2 (r2c): combat on Act 1 fights with random decks (20M steps, 8.2 h), combat in full runs (20M, 13.9 h), the run policy with event practice (6M, 9.6 h), then the 500-run eval and the 1500-run boss report. Models: `ppo_sts2_sim_r3_b_final` (combat) and `ppo_sts2_sim_r3_run_final` (run). Logs: `.superpowers/queue/r3_*.log`.

The run stage first crashed: event practice drew HP from `randint(10, max_hp)`, and Tablet of Truth can take max HP under 10. Fixed in 3a60b6d: HP is drawn from 1 to max HP and gold from 0 to 400, redrawn until the event's IsAllowed holds (Legends HP >= 10, Unrest Site HP <= 70%, Tea Master 150 gold).

| | Act 1 | Act 2 | Act 2 boss won | Avg floor |
|---|---|---|---|---|
| r2c (retrain 2) | 91.2% | 39.2% | 56.0% (1500-run report) | 13.8 |
| g6 (untrained) | 90.0% | 39.6% | 198 / 368 (53.8%) | 13.8 |
| **r3 (retrain 3)** | **96.2%** | **52.0%** | **260 / 417 (62.4%)**; 772 / 1238 (62.4%) in the 1500-run report | **14.1** |

- **Bosses (1500-run report):** Kaiser Crab 48% (r2c 43%), Knowledge Demon 68% (60%), The Insatiable 71% (65%).
- **Deaths by room (500 runs):** A2 Boss 157, A2 Monster 36, A2 Elite 28, A1 Boss 11, A1 Elite 5, A1 Monster 3. No run died in an event; `stuck=0`.
- **Event choices changed:** Tablet of Truth now always heals 20 instead of deciphering; Morphic Grove always takes 5 max HP instead of losing all gold; Dense Vegetation still always rests and fights (100% of 44), which the Monster-room rewards make worthwhile.
- **The third option is learned:** Wood Carvings takes Toric Toughness 97% of the time, Self-Help Book's third enchant 40%, The Future of Potions' third potion 25%.
- **Choices that never vary:** Legends (potion, 8 HP), Aroma of Chaos (upgrade), This or That (relic and Clumsy), Tea Master (Ember Tea). Only Sapphire Seed, Unrest Site, Wellspring, Whispering Hollow, Brain Leech and Room Full of Cheese split by HP or gold.
