# Act 2 boss, part 2c: relics, Neow and the Act 2 Ancient — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the sim Neow at the start of Act 1 and the Act 2 Ancient's relic offer, with their real options, have the run policy learn the choice, and model the 7 remaining pool relics plus every Neow and Ancient relic that fits the sim's existing systems.

**Architecture:** Relic data stays in `sim/relics.py`, combat effects in `SimCombat` (`sim/engine.py`), and run effects in `Run.obtain` and the `Run` hooks (`sim/act.py`). Neow and the Ancients are a new run decision, `"ancient"` (choose 1 of 3 relics). Relics that ask the player for deck cards queue a new pending kind, `("deck", (kind, n))`, answered through a new `"deck"` decision that reuses the card-id actions. New observation and action blocks are appended at the end, as every earlier plan did, so `grow.py` can carry the models over.

**Tech Stack:** Python 3 (agent/, gymnasium, sb3-contrib MaskablePPO), C# Harmony mod (mod/AutoSpire/), decompiled game source in `decompiled/`.

**Spec:** `docs/superpowers/specs/2026-11-09-act2-boss-design.md`, stage 3, the Neow and Ancient item and "the remaining relics". 2c is the last of three plans (2a colorless, merged 2026-11-13; 2b potions, merged 2026-11-16). The retrain on all new content comes after this plan (user, 2026-11-16).

**Research:** `.superpowers/relic_catalogue.md` in the worktree (untracked; never commit it) has one row per relic with the source's numbers, hooks and rng, plus how each Ancient picks its options. Implementers read the rows for their task's relics; the source in `decompiled/` stays the authority.

## Global Constraints

- Gains must come from the sim matching the game more closely, never from the sim being easier (spec, anti-goals).
- Write every rule from `decompiled/` (`MegaCrit.Sts2.Core.Models.Relics/`, `Models.Events/Neow.cs`, `Orobas.cs`, `Pael.cs`, `Tezcatara.cs`, `Darv.cs`, `Models.Cards/`, `CardFactory`, `RelicFactory`, `RunManager.GenerateRooms`), not from Slay the Spire 1.
- Every new mechanic is checked against the live game (`sim.validate`, `live_check.py`).
- Act 1 clear no more than 4 points below the grown 2b pair's 93.8%, so 89.8% or more (spec constraint; reference = part 2b results).
- Push only to `mine`, never `origin`. Leave `mod/AutoSpire/obj/*` uncommitted. Never commit `.superpowers/` (it is untracked, not ignored: stage files by name, never `git add -A` or `git add .`). Don't change sim code in a checkout while a queue runs from it.
- Work in the worktree `~/projects/sts2-rl-bot/auto-spire-relics`, branch `relics`, from `rl-agent-sim` at 3f3d51b. `.venv`, `decompiled` and `agent/models` are symlinks into the main checkout.
- Commands run from `agent/` with `PY=~/projects/sts2-rl-bot/auto-spire/.venv/bin/python`. Self-checks: `$PY -m sim.test_engine`, `$PY -m sim.test_act`, `$PY -m test_run_env`, `$PY -m test_grow`, `$PY -m test_choice_test`. Each prints its `... ok` lines and exits 0. `test_grow` is exempt in Tasks 1–6 (the layout changes from Task 1 and the grow maps are rewritten in Task 7).
- Commit messages follow the repo's style (`Sim: ...`, `Run env: ...`, `Live: ...`, `Docs: ...`) and end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Docs follow `CLAUDE.md`'s scopes: rules in `docs/game-architecture.md` (new section "Relics, Neow and Ancients"), live progress in `docs/modding-approach.md`, results in the spec.
- **Scope (user's call, 2026-11-16, "core 2c"):** relics that need a system the sim lacks stay offered but do nothing (in `INERT_RELICS`, one `ponytail:` comment naming the missing system). Picking one is never better than in the game, so the sim stays harder, not easier:
  - Pool (already unmodeled): GNARLED_HAMMER, KIFUDA, PUNCH_DAGGER, ROYAL_STAMP, WING_CHARM, MYSTIC_LIGHTER (enchantments), MINIATURE_TENT (multi-option rest).
  - Neow: KALEIDOSCOPE (other characters' pools), WINGED_BOOTS (free travel).
  - Orobas: SEA_GLASS (other characters' pools), ELECTRIC_SHRYMP (enchantment).
  - Pael: PAELS_CLAW, PAELS_GROWTH (enchantments), PAELS_EYE (extra turns), PAELS_LEGION (pet).
  - Tezcatara: NUTRITIOUS_SOUP (enchantment), GOLDEN_COMPASS (map change), TOY_BOX (wax relics).
  - **Partly modeled:** SILKEN_TRESS loses all gold (modeled) but its Glam is left out; PRISMATIC_GEM gives +1 energy (modeled) but its extra card pools are left out. Both leave out only the helpful half.
  - **Approximation:** SCROLL_BOXES takes a random one of its 2 bundles instead of asking (never better than choosing).
  - MASSIVE_SCROLL is never offered in single player (`IsAllowed`: more than 1 player), so it isn't modeled at all.
- Source facts this plan relies on (checked 2026-11-16, details in the catalogue):
  - Each Ancient's options come from its own event rng, `Rng(seed + playerSlot + hash(id))` (`EventModel.BeginEvent`), not from a run stream.
  - Neow: curse = `NextItem(8 curse options)`; positives = 14 minus the curse's partner (Cursed Pearl→Golden Pearl, Hefty Tablet→Arcane Scroll, Leafy Poultice→New Leaf, Precarious Shears→Precise Scissors) minus Massive Scroll; unless the curse is Large Capsule, `NextBool` adds Lava Rock else Small Capsule; `NextBool` adds Nutritious Oyster else Stone Humidifier; `NextBool` adds Neow's Talisman else Pomander; `UnstableShuffle`, take 2; the curse is always the 3rd option.
  - Act 2's Ancient: Darv joins Act 2's list with probability 1/2 (`NextInt(2)` over the one shared Ancient), then `NextItem` of {Orobas, Pael, Tezcatara} (+ Darv): Darv 1/8, each other 7/24. It is the last `UpFront` call of Act 2's room generation.
  - Every Neow and Ancient relic has `RelicRarity.Ancient`; none can appear in bags, treasure, shops or Dig.
  - Darv in Act 2 offers Ectoplasm or Sozu, never Philosopher's Stone or Velvet Choker (those are Act 3); Dusty Tome gives an Ironclad Corruption+.

## Review Focus

1. **A deck prompt asking for more cards than qualify:** Precarious Shears or Empty Cage with 1 removable card, Pael's Tooth with fewer than 5 upgradable cards, Yummy Cookie with 2 upgradable cards, Astrolabe with 2 cards. The prompt takes what qualifies and ends without hanging. Eternal curses (Greed, Curse of the Bell) are never offered for removal or transform. Test in Task 4.
2. **Seeds:** for seeds 0–9, the Act 1 map and encounter queue match 3f3d51b, and generating Neow's options leaves the run rng's state unchanged. Two runs with the same seed get the same Neow options. Test in Task 4.
3. **Neow's Bones nesting:** it grants 2 other allowed Neow relics (never itself), each running its own on-obtain effect and prompts, then adds a random curse. Every prompt resolves before the first path decision. Test in Task 4.
4. **More than 5 potion slots:** Potion Belt + Phial Holster + Alchemical Coffer gives 10 slots; a potion in slot 9 shows in both observations and can be drunk. Sozu blocks every later potion gain, including Petrified Toad's rock and potion rewards. Test in Task 3 (sim) and Task 5 (envs).
5. **Ancient options depend on the deck:** Orobas without Bash offers no Archaic Tooth; Pael offers Pael's Tooth only with 5 or more removable cards and Pael's Legion only without an event pet; Tezcatara offers Nutritious Soup only with a basic Strike; Darv in Act 2 never offers Philosopher's Stone or Velvet Choker. Test in Task 4.

---

### Task 1: New cards, curses and the Shaped Rock

**Files:**
- Modify: `agent/sim/cards.py`, `agent/sim/engine.py`, `agent/sim/potions.py`
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Produces, in `sim/cards.py`:
  - Curse cards `CLUMSY, DEBT, DECAY, DOUBT, GUILTY, INJURY, NORMALITY, REGRET, SHAME, WRITHE, GREED, CURSE_OF_THE_BELL`, each with its upgrade-less `CardDef` (type `"Curse"`), `generated=False`.
  - `CURSE_POOL`: the curses whose class does not set `CanBeGeneratedByModifiers => false` (Clumsy, Debt, Decay, Doubt, Guilty, Injury, Normality, Regret, Shame, Writhe), ordered by id as `CurseCardPool` is.
  - `ETERNAL = frozenset({"GREED", "CURSE_OF_THE_BELL"})`: never removable, transformable or offered by a deck prompt.
  - Ancient cards `NEOWS_FURY, BREAK, RELAX, BRIGHTEST_FLAME, CORRUPTION` and tokens `LUMINESCE, SOOT`, with upgrades where the source has them, `generated=False`.
- In `sim/potions.py`: `SHAPED_ROCK` (Token, CombatOnly, AnyEnemy, 15 Unpowered damage), in `POTIONS` and `POTION_IDS` but never rolled (`random_potion` and the pools skip Token rarity).
- Curse effects in `SimCombat`, from each card's class: end-of-turn-in-hand effects (Bad Luck is not in the pool; Debt, Decay, Doubt, Regret, Shame), `ShouldPlay` limits (Normality), Innate (Writhe), Ethereal (Clumsy), Guilty's after-combat self-removal. Corruption: Skills cost 0 and exhaust when played (`CorruptionPower`).

- [ ] **Step 1: Write the failing tests** in `sim/test_engine.py`: `test_curses_in_hand` (Decay deals 2 at end of turn, Doubt gives 1 Weak, Regret loses HP equal to hand size, Shame gives 1 Frail, Normality stops the 4th card, with each card's source numbers), `test_corruption` (a Skill costs 0 and goes to the exhaust pile), `test_ancient_cards` (Break deals 20 and applies 5 Vulnerable; Relax gives 15 block, draws 2, gives 2 energy and exhausts; Luminesce gives 2 energy; Neow's Fury deals 10 and opens a discard prompt for up to 2 cards), `test_shaped_rock` (15 unblockable-by-Strength damage, never from `random_potion` over 10,000 rolls).
- [ ] **Step 2: Run** `$PY -m sim.test_engine`. Expected: FAIL on the new tests.
- [ ] **Step 3: Implement** the cards, curse hooks, Corruption and the Shaped Rock. Curse hooks run where the existing end-of-turn and `can_play` checks are.
- [ ] **Step 4: Run** the four self-checks (not `test_grow`). Expected: all ok.
- [ ] **Step 5: Commit** `Sim: curses, Ancient cards, Corruption and the Shaped Rock`.

### Task 2: Relic data and combat relics

**Files:**
- Modify: `agent/sim/relics.py`, `agent/sim/engine.py`, `agent/env.py` (`random_relics`, `RELIC_COUNTERS` if a counter is added)
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Produces, in `sim/relics.py`:
  - `NEOW_POSITIVE`, `NEOW_CURSE`, `NEOW_PAIRS` (the three `NextBool` pairs, in source order), `NEOW_PARTNER` (curse → removed positive).
  - `ANCIENTS = {"OROBAS": (pool1, pool2, pool3), "PAEL": ..., "TEZCATARA": ...}` with the source's base pools (conditional entries added by Task 4), and `DARV_SETS` (the 9 sets in source order, each tagged with its act filter).
  - `ANCIENT_RELICS`: every Neow and Ancient relic (69, Massive Scroll left out).
  - `INERT_RELICS`: the scope list in Global Constraints.
  - `RELICS = (pool ∪ ANCIENT_RELICS) − INERT_RELICS`; `RELIC_IDS = sorted(RELICS)`. Ancient relics never enter `RELIC_POOL` or the bags.
  - `NOT_MODELED` is replaced by `INERT_RELICS`.
- Combat effects in `SimCombat` (relics reach it through `set_relics` as now): Booming Conch (elite: +2 draw and +1 energy on turn 1), Pael's Flesh (+1 energy from turn 3), Pael's Tears (+2 energy after a turn that ended with energy left), Pael's Blood (+1 draw), Very Hot Cocoa (+4 energy turn 1), Toasty Mittens (exhaust the top draw card, then +1 Strength, before each draw), Seal of Gold (−5 gold for +1 energy each turn while gold ≥ 5; `SimCombat` takes run gold in and writes it back as `gold_gained` does), Radiant Pearl (Luminesce on turn 1), Runic Pyramid (no end-of-turn discard; Ethereal still exhausts), Snecko Eye (+2 draw; drawn cards with cost ≥ 0 get a random cost 0–3 for the combat), Ectoplasm, Sozu and Prismatic Gem (+1 energy each; Sozu blocks `_procure_potion`), Biiig Hug (a Soot at a random draw-pile position after each shuffle), Petrified Toad (a Shaped Rock at combat start if a slot is open), Gambling Chip (turn-1 `hand_multi` discard-and-redraw prompt), Toolbox (turn-1 `generated` prompt of 3 colorless cards), Razor Tooth (upgrades the played Attack or Skill; the deck copy too, through `DeckCard.deck`).
- `random_relics` samples only relics with a combat effect (a new `COMBAT_RELICS` set), so combat training doesn't waste draws on run-only relics.

- [ ] **Step 1: Write the failing tests**: `test_relic_data` (`len(ANCIENT_RELICS) == 69`, `ANCIENT_RELICS` ∩ every `RELIC_POOL` list is empty, `INERT_RELICS` ∩ `RELICS` is empty, `MASSIVE_SCROLL` in neither), and one test per combat relic above with the source's numbers, including `test_runic_pyramid_ethereal` and `test_sozu_blocks_toad` (Sozu and Petrified Toad together: no rock).
- [ ] **Step 2: Run** `$PY -m sim.test_engine`. Expected: FAIL.
- [ ] **Step 3: Implement** the data and effects.
- [ ] **Step 4: Run** the four self-checks. Expected: all ok.
- [ ] **Step 5: Commit** `Sim: Neow and Ancient relic data, combat relics`.

### Task 3: Run effects of relics

**Files:**
- Modify: `agent/sim/act.py` (`Run.obtain`, `_win`, `enter`, `rest_options`, `rest`, `offer`, `gain_gold`, `take_potion`, `buy_potion`), `agent/sim/potions.py`
- Test: `agent/sim/test_act.py`

**Interfaces:**
- Consumes: Task 1's cards and `SHAPED_ROCK`; Task 2's relic sets.
- Produces:
  - `POTION_CAP = 10` in `sim/potions.py` (3 + Belt 2 + Phial Holster 1 + Alchemical Coffer 4). `MAX_POTION_SLOTS` stays 5: it sizes the existing blocks, and Task 5 appends slots 5–9.
  - `Run.transform(i: int) -> None` from `CardFactory.CreateRandomCardForTransform` (read the source for the pool and exclusions), keeping the upgrade only where the source does (Astrolabe upgrades its results).
  - `Run.relic_from_bag() -> str`: `bags.pull("player", roll_relic_rarity(rng))` + `obtain`, for Small and Large Capsule, Lava Rock, Black Star, Calling Bell (by rarity) and Pael's Wing.
  - `Run.event_seed: int`, set in `__init__` from the run rng's state without drawing from it (`zlib.crc32(repr(rng.getstate()).encode())`), for Task 4.
  - New pending kinds `("deck", (kind, n))` (kind in `"remove"`, `"upgrade"`, `"transform"`, `"clone"`, `"store"`) and `("bundle", None)`; Task 4 answers them.
- On-obtain and hook effects with the source's numbers (catalogue rows): Golden Pearl, Cursed Pearl (+ Greed), Nutritious Oyster, Stone Humidifier (+5 max HP per Heal), Leafy Poultice (−12 max HP, transform the first basic Strike and Defend), Neow's Talisman (upgrade the last basic Strike and Defend), Neow's Torment (+ Neow's Fury), Arcane Scroll (a random Rare), Large Capsule (2 bag relics + Strike + Defend), Small Capsule, Lava Rock (2 bag relics after the Act 1 boss), Phial Holster (+1 slot, 2 out-of-combat potions), Lost Coffer (a card offer and a potion, queued), Hefty Tablet (an offer of 3 Rares, skippable, + Injury), Lead Paperweight (2 colorless, skippable), Silver Crucible (the first 3 card offers upgraded; the first treasure room empty), Silken Tress (lose all gold), Fishing Rod (every 3rd Monster win upgrades a random card), Sand Castle (6 random upgrades), Glass Eye (5 offers: Common, Common, Uncommon, Uncommon, Rare), Alchemical Coffer (+4 slots, 4 potions), Driftwood (offers can be rerolled once), Touch of Orobas (Black Blood: heal 12 after a win instead of Burning Blood's 6), Archaic Tooth (the first Bash becomes Break, keeping its upgrade), Pael's Horn (+2 Relax), Pael's Wing (a sacrifice option; every 2nd sacrifice gives a bag relic), Pael's Tooth (stores 5 chosen upgradable cards; after each won fight one returns upgraded), Storybook (+ Brightest Flame), Pumpkin Candle (+1 energy while Kindle > 0; Kindle 5, −1 per fight; a `"KINDLE"` rest option adds 5), Calling Bell (Curse of the Bell + one Common, one Uncommon, one Rare bag relic), Dusty Tome (Corruption+), Ectoplasm (no gold from any source), Sozu (no potions from any source), Black Star (an extra bag relic per elite), Pandora's Box (transform every removable basic Strike and Defend), Dingy Rug (colorless cards join card-reward offers), Lasting Candy (every 2nd fight's offer gets a 4th card, a Power), Dolly's Mirror (`("deck", ("clone", 1))`), New Leaf, Pomander, Precise Scissors, Precarious Shears (+16 Unpowered damage after), Empty Cage, Biiig Hug, Yummy Cookie, Astrolabe (each a `("deck", ...)` with the source's count), Scroll Boxes (`("bundle", None)`; ponytail: random bundle), Neow's Bones (2 other allowed Neow relics through `obtain`, then `rng.choice(CURSE_POOL)`).

- [ ] **Step 1: Write the failing tests** in `sim/test_act.py`, one per effect group: max HP and gold, card adds (curses land in the deck; Eternal ones survive `Run.remove`), transforms (`Run.transform` never returns the same card or a curse), bag relics (Large Capsule's 2 relics run their own on-obtain effects), Lava Rock after the Act 1 boss only, Silver Crucible's empty first chest, Fishing Rod's counter, Pael's Tooth returning one upgraded card per win until empty, Pumpkin Candle's Kindle and rest option, Ectoplasm blocking gold, `test_potion_cap` (Belt + Phial + Coffer = 10 slots, all filled), `test_sozu_after_phial` (potions from before Sozu stay, later ones are refused).
- [ ] **Step 2: Run** `$PY -m sim.test_act`. Expected: FAIL.
- [ ] **Step 3: Implement** the effects in `Run.obtain` and the hooks named above.
- [ ] **Step 4: Run** the four self-checks. Expected: all ok.
- [ ] **Step 5: Commit** `Sim: run effects of Neow, Ancient and pool relics`.

### Task 4: Neow, the Act 2 Ancient and relic prompts in the run

**Files:**
- Modify: `agent/sim/act.py`, `agent/sim/relics.py` (option generation)
- Test: `agent/sim/test_act.py`

**Interfaces:**
- Consumes: Task 2's pools, Task 3's `event_seed`, pending kinds and `transform`.
- Produces:
  - `neow_options(rng: random.Random, run: Run) -> list[str]` and `ancient_options(ancient: str, rng: random.Random, run: Run) -> list[str]`, each 3 relic ids in the source's order and rng order (catalogue sections 1–2). The rng is `random.Random(run.event_seed + zlib.crc32(ancient.encode()))`.
  - `Run.ancient: str | None` (`"NEOW"`, `"OROBAS"`, `"PAEL"`, `"TEZCATARA"`, `"DARV"`) and `Run.ancient_opts: list[str]`. `Run.__init__` sets Neow's; `next_act` rolls Act 2's Ancient last, after its encounter queue (Darv joins with `rng.random() < 0.5`, then `rng.choice`), and sets its options.
  - `Run.choose_ancient(i: int) -> None`: `obtain(ancient_opts[i], "ancient")`, then clears `ancient`.
  - `Run.deck_prompt: tuple[str, int] | None` and `Run.deck_choices() -> list[str]` (eligible base ids for the open prompt: removable and not Eternal for remove/store/transform, upgradable for upgrade and store, any non-Eternal for clone); `Run.deck_pick(card: str) -> None` applies one pick and closes the prompt when its count is reached or nothing else qualifies.
  - `next_reward` surfaces `"deck"` and `"bundle"` pending items; `"bundle"` resolves at once (random bundle).
- Neow's Bones calls `obtain` on its 2 picks, so their prompts queue behind it in `pending`.

- [ ] **Step 1: Write the failing tests**: `test_neow_options` (seeds 0–99: always 3 distinct ids, the 3rd in `NEOW_CURSE`, never a curse's partner, never Massive Scroll, Lava Rock / Small Capsule absent iff the curse is Large Capsule; run rng state unchanged), `test_seeds_unchanged` (seeds 0–9: Act 1 map and encounter queue equal the values recorded at 3f3d51b), `test_act2_ancient_odds` (10,000 seeds: Darv 12.5% ± 1.5, each other 29.2% ± 2), the five Review Focus 5 cases, the four Review Focus 1 cases, `test_neows_bones` (Review Focus 3; seeds where Bones picks a prompting relic).
- [ ] **Step 2: Run** `$PY -m sim.test_act`. Expected: FAIL.
- [ ] **Step 3: Implement** the option generators, the Act 2 roll, `choose_ancient` and the deck prompt.
- [ ] **Step 4: Run** the four self-checks. Expected: all ok.
- [ ] **Step 5: Commit** `Sim: Neow and the Act 2 Ancient, relic deck prompts`.

### Task 5: The run policy's new decisions and observations

**Files:**
- Modify: `agent/run_env.py`, `agent/env.py`, `agent/run.py` (if `MapRunModeEnv` drives decisions), `docs/game-architecture.md`
- Test: `agent/test_run_env.py`

**Interfaces:**
- Consumes: Task 4's `Run.ancient`, `ancient_opts`, `choose_ancient`, `deck_prompt`, `deck_choices`, `deck_pick`; Task 3's `POTION_CAP`.
- Produces, appended after `N_ACTIONS` in this order (keep every old index):
  - `ANCIENT` (3 actions: option 0–2), decision `"ancient"`.
  - `"deck"` decision: reuses `REMOVE + CARD_INDEX[card]`, masked by `deck_choices()`.
  - `PICK_REROLL`, `PICK_SACRIFICE` (Driftwood, Pael's Wing) and `PICK_4` (Lasting Candy's 4th card).
  - `REST_KINDLE` (Pumpkin Candle).
  - `POTION_TAKE_3`, `DRINK_3`: slots 5–9 (`potion_take_action` / `drink_action` / `*_slot` cover all 10).
- Observations appended after the current end, in both envs where the item applies: the run env gets the `"ancient"` flag, which Ancient (5), each option's relic one-hot over `RELIC_IDS` (all zero for an inert relic), the `"deck"` flag, the prompt kind (5) and picks left / 5, the 4th offered card, reroll and sacrifice availability, Kindle / 5, slots 5–9. The combat env gets slots 5–9 and the new relic counters. `RELIC_IDS` grows by name inside the existing relic blocks; Task 7's grow maps handle that.
- `reset` opens on `"ancient"` (Neow) before the first `"path"`; `next_act` opens on `"ancient"` again.
- `docs/game-architecture.md` gets the section "Relics, Neow and Ancients": the option algorithms, the Act 2 roll, the inert list with each missing system.

- [ ] **Step 1: Write the failing tests** in `test_run_env.py`: a run starts on `"ancient"` with exactly 3 legal actions; choosing Precise Scissors opens `"deck"` with only removable cards legal; Glass Eye queues 5 `"pick"` decisions; Driftwood's reroll gives a new offer once; slot 9 holds and drinks a potion (Review Focus 4); 200 random-policy runs finish with `stuck=0` and no exception; `OBS_DIM` equals `_obs().shape[0]` in both envs.
- [ ] **Step 2: Run** `$PY -m test_run_env`. Expected: FAIL.
- [ ] **Step 3: Implement** the actions, masks, observations, the reset change and the docs section.
- [ ] **Step 4: Run** the four self-checks. Expected: all ok.
- [ ] **Step 5: Commit** `Run env: Neow and Ancient choices, relic prompts, ten potion slots`.

### Task 6: Live

**Files:**
- Modify: `mod/AutoSpire/AutoSpireRun.cs`, `agent/live.py`, `agent/live_check.py`, `agent/sim/validate.py`, `docs/modding-approach.md`

**Interfaces:**
- Consumes: Task 5's decisions; the mod's `AgentSelector` already answers deck prompts over `/exec`.
- Produces:
  - The mod reports an Ancient event's id and each option's relic id (the `relic` key `_fallback_option` reads), and the deck prompt kind and count a relic opens.
  - `live.py`: Neow and the Act 2 Ancient use the `"ancient"` decision (the fixed Neow rule in the module docstring goes away); relic deck prompts use `"deck"`; reroll, sacrifice and Kindle use their actions; unmodeled options fall back as now.
  - `live_check.py`: one check per kind: an Ancient choice (Neow at a run start, Pael via `event PAEL`), a deck prompt of each kind (`relic add` for Precise Scissors, Pomander, New Leaf, Dolly's Mirror, Pael's Tooth), a combat relic of each hook (Snecko Eye, Runic Pyramid, Toasty Mittens, Seal of Gold, Pael's Tears), Driftwood's reroll, Sozu's refusal, a potion in slot 5 or later.
  - `sim.validate` stages relics from the modeled set and reports 0 relic mismatches.

- [ ] **Step 1: Build** the mod and confirm it loads (`godot.log` without `[ERROR]` from AutoSpire).
- [ ] **Step 2: Run** `$PY live_check.py` with the game open. Expected: every new check passes, and the old checks still pass.
- [ ] **Step 3: Run** `$PY -m sim.validate` with relics. Expected: 0 relic mismatches (other mismatches listed and explained in the report).
- [ ] **Step 4: Write** the live progress note in `docs/modding-approach.md`.
- [ ] **Step 5: Commit** `Live: Neow and Ancient choices, relic prompts`.

### Task 7: Grow the models and check nothing regressed

**Files:**
- Modify: `agent/env.py` (`combat_maps`), `agent/run_env.py` (`run_maps`), `agent/test_grow.py`, `agent/test_data/record_grow_fixture.py`, `agent/test_data/grow_fixture.pkl.gz`, `docs/superpowers/specs/2026-11-09-act2-boss-design.md` (add "Part 2c results")

**Interfaces:**
- Produces: `combat_maps()` and `run_maps()` map the 2b layout (the `ppo_sts2_sim_boss_g3` and `ppo_sts2_sim_boss_run_g3` models) to the new one: `RELIC_IDS` by name, `CARD_IDS` by name (`"cards"` segments), the Shaped Rock appended to each potion one-hot, the new blocks unmapped. The 2b-era maps they replace go away.

- [ ] **Step 1:** Re-record the grow fixture at 3f3d51b (the main checkout, read-only) and point `test_grow` at `ppo_sts2_sim_boss_g3.zip` and `ppo_sts2_sim_boss_run_g3.zip`. Expected: `$PY -m test_grow` passes.
- [ ] **Step 2:** Grow both: `$PY grow.py models/ppo_sts2_sim_boss_g3.zip models/ppo_sts2_sim_boss_g4.zip --env combat --insert-cards` and `$PY grow.py models/ppo_sts2_sim_boss_run_g3.zip models/ppo_sts2_sim_boss_run_g4.zip --env run --insert-cards`. Expected: both print `grow self-check ok`.
- [ ] **Step 3:** Evaluate under `caffeinate -i` on AC power: `$PY run.py --model models/ppo_sts2_sim_boss_g4.zip --maps generated --run-model models/ppo_sts2_sim_boss_run_g4.zip --runs 500 --n 16`. Expected: no crashes, `stuck=0`, Act 1 at 89.8% or more. The untrained run model's zero logits pick option 0 at every Ancient.
- [ ] **Step 4:** Run `boss_report.py` on the grown pair (1,500 runs, `--out ~/projects/sts2-rl-bot/auto-spire/.superpowers/queue/boss_analysis_g4.jsonl`) and add "Part 2c results" to the spec, with the per-boss table next to 2b's.
- [ ] **Step 5:** Commit `Docs: Act 2 boss part 2c results`. The retrain on all new content follows the merge.
