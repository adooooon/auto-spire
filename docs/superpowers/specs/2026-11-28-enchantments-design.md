# Enchantments and the relics that use them

## Intent

Ten relics the sim offers do nothing today because the sim has no enchantments, and three Act 1 events (the next plan) enchant cards. The game enchants a single card copy with an effect that lives on that copy (extra damage, Block on play, a draw on first play, ...). This plan adds enchantments to the sim, makes those relics real, and shows enchantments to the policies, so the one retrain after the Act 1 events trains on a sim that matches the game. It is the first of two plans the user chose ("highest impact first"): enchantments + their relics, then the 16 missing Act 1 events, then one retrain.

## Goals

- The 13 enchantments below behave in the sim exactly as in the 2026-11-20 code, carried on the deck card and on every combat copy made from it.
- Gnarled Hammer, Kifuda, Punch Dagger, Royal Stamp, Wing Charm, Mystic Lighter, Pael's Claw, Pael's Growth, Electric Shrymp and Nutritious Soup leave `INERT_RELICS` and work; Silken Tress gets its Glam half.
- The combat policy sees each hand card's enchantment; the run policy sees the deck's enchantments, answers the new enchant prompts and can take Pael's Growth's Clone rest option.
- The mod reports enchantments; live checks confirm each relic and enchantment against the game.
- The current models grow into the new layout and lose nothing (grow test + a 500-run eval).

## Non-goals

- The other 9 enchantments (Corrupted, Inky, Instinct, Perfect Fit, Slumbering Essence, Soul's Power, Spiral, Steady, Vigorous): only Act 2 events, Act 3 or other characters apply them.
- The Act 1 events (next plan), Act 2 events, the other 10 inert relics (map movement, other characters' cards, pets, extra turn, wax, Miniature Tent, Dowsing Rod, Neow's Sacrifice).
- Retraining (after the events plan).

## Anti-goals

- A sim easier than the game. Where a rule isn't modeled, leave it out in the harder direction and mark it `ponytail:`.
- Breaking the current models: new inputs and actions are appended (old indices unchanged) and grown with `grow.py`, as in plans 2b/2c.

## Approaches

1. **An enchantment on the card copy (chosen).** The sim's card ids are `str` subclasses that already carry per-copy state (`CardCopy.cost_override`, `DeckCard.deck`). An enchantment is `(name, amount)` plus per-combat state on that object; the engine applies it where the game's hooks fire.
2. Enchanted cards as new card ids (e.g. `STRIKE_IRONCLAD~SHARP3`): multiplies the card table and every card one-hot, and amounts change mid-combat (Goopy, Momentum). Rejected.
3. Deck-level approximations (e.g. Gnarled Hammer as "+3 damage on some Attacks"): inexact and easier in places. Rejected.

## Rules (from `decompiled/MegaCrit.Sts2.Core.Models.Enchantments/`, `EnchantmentModel.cs`, `CardCmd.Enchant`)

**Base:** a card holds at most one enchantment; none of these 13 stack (`IsStackable` false), so enchanting an enchanted card is not allowed. `CanEnchant` is false for Status, Curse and Quest cards and for Unplayable cards in the deck, then each enchantment's own `CanEnchantCardType` / `CanEnchant`. A combat copy takes the deck card's enchantment and amount; per-combat state (Status Disabled, Momentum's growth, Glam's use) starts fresh each combat. Damage and Block additions go through the normal damage/Block pipeline as additive card modifiers (Strength/Vulnerable/Weak, Dexterity/Frail apply as for the card's own value; `IsPoweredAttack` only).

| Enchantment | Can enchant | Effect |
|---|---|---|
| Sharp (n) | Attacks | +n damage on powered attack hits |
| Adroit (n) | any | on play, gain n Block (Move) |
| Momentum (n) | Attacks | +ExtraDamage on powered hits; each play adds n to ExtraDamage (per combat) |
| Royally Approved | Attacks, Skills | on enchant: the card gains Innate and Retain |
| Swift (n) | any | first play each combat draws n, then Disabled |
| Goopy | Defend-tagged | on enchant: Exhaust; Block + (amount − 1); each play adds 1 to amount, also on the deck card |
| Clone (n) | any | no combat effect; Pael's Growth's rest option copies Clone cards |
| Imbued | Skills | starts at the bottom of the draw pile; autoplayed when the turn-1 AutoPrePlay phase starts |
| Tezcatara's Ember | any | on enchant: cost becomes 0 and the card gains Eternal; +3 damage on powered hits |
| Sown (n) | any | first play each combat gains n energy, then Disabled |
| Slither | playable, not X-cost | when drawn into hand: cost set this combat to `CombatEnergyCosts.NextInt(4)` (0-3) |
| Nimble (n) | cards that gain Block | +n Block |
| Glam (Times 1) | any | first play each combat plays the card one extra time, then Disabled |

**Relics** (`decompiled/MegaCrit.Sts2.Core.Models.Relics/`):

| Relic | On obtain / effect |
|---|---|
| Gnarled Hammer (Shop) | choose up to 3 deck cards (0-3, manual confirm): Sharp 3 |
| Kifuda (Shop) | choose up to 3 deck cards: Adroit 3 |
| Punch Dagger (Shop) | choose 1 deck card: Momentum 5 |
| Royal Stamp (Shop) | choose 1 card from the shuffled enchantable deck cards: Royally Approved |
| Wing Charm (Shop) | each card reward: one random enchantable offered card (Rng.Niche) is replaced by a clone with Swift 1 |
| Mystic Lighter (Shop) | +9 damage on powered hits from an enchanted card |
| Pael's Claw (Ancient) | every enchantable deck card (Defends): Goopy 1 |
| Pael's Growth (Ancient) | choose 1 deck card: Clone 4; rest sites gain CLONE: add a copy of every Clone deck card to the deck |
| Electric Shrymp (Ancient) | choose 1 deck card: Imbued |
| Nutritious Soup (Ancient) | every Basic Strike: Tezcatara's Ember |
| Silken Tress (partly modeled today) | on obtain: lose all gold (modeled). The next card reward (IsCardReward, once: `IsUsed`): every enchantable offered card is replaced by a clone with Glam 1 |

## How it's built (decided)

- **Sim:** the enchantment lives on the card object (Approach 1), in `agent/sim/cards.py` (data and `can_enchant`) and `engine.py` (combat hooks); deck-side effects (on-enchant keywords and cost, the relic pickups, Wing Charm's reward change, the Clone rest option) in `act.py`. Every rule cites its C# file.
- **Prompts:** "choose deck cards to enchant" is a new deck-prompt kind `enchant` alongside `remove`/`upgrade`/`transform`/`clone`/`store`, offering only cards `can_enchant` allows; up to N picks with a "done" when the minimum is 0.
- **Policies:** combat observation gets, per hand slot, a one-hot over the 13 enchantments plus the amount; the run observation gets per-enchantment counts over the deck, the open prompt's enchantment, and each card-reward option's enchantment (Wing Charm and Silken Tress enchant offered cards); the run env gets the `enchant` prompt kind and a `REST_CLONE` action. All appended; `grow.py` maps them like plan 2c's.
- **Mod:** `/state` card dicts carry `enchantment` (id) and `enchantmentAmount`; the enchant prompt reports its kind and source like the other relic deck prompts; `live.py` passes them through.
- **Checks:** self-checks for every enchantment and relic; live checks for each relic's pickup and each enchantment's effect in a fight (`live_check.py`; `sim.validate` stages enchanted hand cards with the game's console command `enchant <id> [amount] [hand-index]`, `EnchantConsoleCmd.cs`).
- **Grow and eval:** grow the r2c pair into the new layout (`test_grow` proves identical actions on recorded states), then the 500-run eval: no crash, `stuck=0`, Act 1 not below 89.2% (91.2% − 2 points, the usual floor).
- **Git:** branch `enchant`, worktree `auto-spire-enchant`; merge into `rl-agent-sim` and push to `mine` only when the user says.

## Left to the builder

- Where exactly each hook sits in the engine's play / draw / turn sequence, read from the game's hook order.
- The observation encoding details within the decisions above.
- Which fights and decks the live checks use.

## Results

The r2c pair grown into the enchantments layout (`ppo_sts2_sim_ench_g5`, 4,201 -> 4,351 inputs; `ppo_sts2_sim_ench_run_g5`, 4,100 -> 4,264 inputs, 394 -> 396 actions; `test_grow`: the same actions as the r2c pair on 200 recorded run decisions and 43 combat states). No training. Same eval as before (`run.py ... --runs 500 --n 16`, exit 0, `stuck=0`; log `~/projects/sts2-rl-bot/auto-spire/.superpowers/enchant/eval500.log`):

| Pair | Act 1 | Act 2 | Avg floor | Relics | Died: A1 boss / A2 monster / A2 elite / A2 boss |
|---|---|---|---|---|---|
| r2c on the re-synced sim (2026-11-28) | 91.2% | 38.6% | 14.0 | 6.42 | 35 / 40 / 35 / 188 |
| g5 (grown, enchantments modeled) | 91.2% | 38.4% | 14.0 | 6.42 | 35 / 41 / 36 / 187 |

- Act 1 rule met (91.2% against the 89.2% floor). Nothing moved beyond noise: the grown models see enchantments as inputs with zero weights until the retrain, and the 10 relics now doing something are rare picks (6 shop relics, 4 Ancient options).
- Live: 11 new live checks pass; `sim.validate --enchant` 390 steps, 0 mismatches (see `docs/modding-approach.md`, 2026-11-29).
- The eval's baseline strategy crashed once on an illegal removal (every Strike Eternal after Nutritious Soup); `run.py` fixed (7168662).
