# STS2 Game Architecture

What we know about Slay the Spire 2's internals. Update this as we decompile and explore.

## Engine

- Custom Godot 4.5.1 Mono build called "MegaDot v4.5.1.m.8.mono"
- .NET 9.0 runtime (osx-arm64)
- Godot binary has full C++ symbols (not stripped)

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| GodotSharp | 4.5.1 | Godot C# bindings |
| 0Harmony | 2.4.2 | Runtime method patching (modding) |
| MonoMod.Backports | 1.1.2 | Low-level .NET patching utilities |
| Steamworks.NET | 1.0.0 | Steam integration |
| Sentry | 5.0.0 | Error reporting |
| FMOD | - | Audio (native dylib) |
| SmartFormat | 3.3.0 | String formatting/localization |
| Spine | - | 2D skeletal animation (native GDExtension) |

## Game DLL: sts2.dll

The main game logic. C# assembly, fully decompilable with ILSpy.

### Known classes/namespaces

#### AutoSlay — Built-in Automation System (`MegaCrit.Sts2.Core.AutoSlay`)

The game ships with a complete built-in automation/testing framework. See detailed analysis below in [AutoSlay System](#autoslay-system).

#### Core Game Classes (discovered via AutoSlay references)

| Class/Namespace | Purpose |
|---|---|
| `RunManager.Instance` | Singleton managing run state; has `DebugOnlyGetState()` returning `RunState`, `RoomEntered` event |
| `RunState` | Run state: `TotalFloor`, `CurrentRoom`, `CurrentActIndex`, `ActFloor`, `VisitedMapCoords`, `Acts`, `CurrentRoomCount`, `BaseRoom` |
| `CombatManager.Instance` | Singleton for combat: `IsInProgress`, `IsPlayPhase`, `DebugOnlyGetState()` returning `CombatState`, `CheckWinCondition()` |
| `CombatState` | Combat state: `HittableEnemies`, `Enemies`, `PlayerCreatures` |
| `NGame.Instance` | Root game node singleton; has `DebugSeedOverride`, `GetTree()` |
| `SaveManager.Instance` | Saves: `PrefsSave` (has `FastMode`), `SetFtuesEnabled()`, `ObtainEpochOverride()` |
| `NOverlayStack.Instance` | UI overlay stack: `Peek()`, `ScreenCount`, `Remove()` |
| `NMapScreen.Instance` | Map screen: `IsOpen`, `IsVisibleInTree()` |
| `NModalContainer.Instance` | Modal dialogs: `OpenModal` |
| `LocalContext.GetMe(RunState)` | Gets local `Player` from run state |
| `Player` | Player: `Creature`, `Potions`, `HasOpenPotionSlots` |
| `Creature` | Creature: `IsAlive`, `Powers`, `CombatState` |
| `CardModel` | Card: `Id.Entry`, `CanPlay()`, `TargetType`, `CombatState` |
| `PotionModel` | Potion: `Id.Entry`, `TargetType`, `EnqueueManualUse()` |
| `AbstractRoom` | Room: `RoomType` |
| `RoomType` (enum) | `Monster`, `Elite`, `Boss`, `Event`, `Shop`, `Treasure`, `RestSite`, `Unassigned` |
| `PileType` (enum) | Card pile types; `.GetPile(player)` returns `CardPile` |
| `CardPile` | Has `Cards` list of `CardModel` |
| `MapPoint` / `MapCoord` | Map nodes: `coord` (row/col), `Children` |
| `NonInteractiveMode` | Has `AutoSlayerCheck` delegate |

#### Key Command Classes

| Class | Methods |
|---|---|
| `CardCmd` | `AutoPlay(context, card, target)` — plays a card programmatically |
| `PlayerCmd` | `EndTurn(player, canBackOut)` — ends the player's turn |
| `PowerCmd` | `Apply<T>(creature, amount, source, ...)` — applies a power; `Remove(power)` |
| `CreatureCmd` | `Kill(creatures)` — kills creatures directly |
| `CardSelectCmd` | `UseSelector(ICardSelector)` — injects custom card selection logic |

#### Built-in Mod System (`MegaCrit.Sts2.Core.Modding`)

See detailed analysis in [modding-approach.md](modding-approach.md#built-in-mod-loading-system).

#### Dev Console (`MegaCrit.Sts2.Core.DevConsole`)

See detailed analysis in [modding-approach.md](modding-approach.md#dev-console-commands).

#### Hooks System (`MegaCrit.Sts2.Core.Hooks`)

See detailed analysis in [modding-approach.md](modding-approach.md#hooks-system).

#### Debug Utilities (`MegaCrit.Sts2.Core.Debug`)

| Class | Purpose |
|---|---|
| `DebugSettings` | `DevSkip` reads `STS2_DEV_SKIP` env var; `IgnorePackedImages` always false |
| `DebugHotkey` | StringName constants for debug hotkeys (hide UI elements, speed controls, unlock chars) |
| `DebugActMap` | Test node for generating random act maps |
| `SentryService` | Error reporting; disables when mods loaded; `AttachGameState()` dumps rich game state |
| `ReleaseInfo/ReleaseInfoManager` | Build version/branch/commit/date tracking |

### Key systems to map

- [x] Combat state management — `CombatManager`, `CombatState`, play phase polling (see AutoSlay)
- [x] Card data model — `CardModel`, `CardPile`, `PileType`, `TargetType`
- [x] Player state — `Player`, `Creature`, `Potions`, `HasOpenPotionSlots`
- [x] Event/choice system — `NEventOptionButton`, `Option.IsLocked`, `Option.IsProceed`
- [x] Map/pathing system — `MapPoint`, `MapCoord`, `VisitedMapCoords`, `NMapPoint`
- [x] Modding system — `ModManager`, `ModManifest`, PCK+DLL loading, Harmony auto-patching
- [x] Dev console — 39 built-in commands, extensible via mods
- [x] Hooks system — 60+ game event hooks on `AbstractModel`
- [x] Enemy data model — `MonsterModel`, `MoveState`, `AbstractIntent`, `AttackIntent`
- [x] Core entity models — full property-level analysis of all game entities
- [ ] Save/serialization (how state is persisted)

## Core Entity Data Model

Documented from decompiled source in `decompiled/`. These are the concrete property names accessible via Harmony patches or reflection.

### Creature (`MegaCrit.Sts2.Core.Entities.Creatures.Creature`)

Base entity for both players and monsters.

| Property | Type | Notes |
|---|---|---|
| `Block` | `int` | Current block (0-999, cleared each turn) |
| `CurrentHp` | `int` | Current HP |
| `MaxHp` | `int` | Maximum HP |
| `IsAlive` / `IsDead` | `bool` | HP > 0 |
| `IsMonster` / `IsPlayer` | `bool` | Type check |
| `IsStunned` | `bool` | NextMove.Id == "STUNNED" |
| `IsHittable` | `bool` | Alive and not hook-protected |
| `IsEnemy` / `IsPrimaryEnemy` / `IsSecondaryEnemy` | `bool` | Side checks |
| `Side` | `CombatSide` | Player or Enemy |
| `CombatId` | `uint?` | Unique combat identifier |
| `Name` | `string` | Resolved display name |
| `Monster` | `MonsterModel?` | Non-null for monsters |
| `Player` | `Player?` | Non-null for players |
| `ModelId` | `ModelId` | Canonical identifier |
| `Powers` | `IReadOnlyList<PowerModel>` | Active buffs/debuffs |
| `CombatState` | `CombatState?` | Current combat context |
| `PetOwner` / `IsPet` | `Player?` / `bool` | Pet companion system |
| `Pets` | `IReadOnlyList<Creature>` | Via PlayerCombatState |

Events: `BlockChanged`, `CurrentHpChanged`, `MaxHpChanged`, `PowerApplied`, `PowerIncreased`, `PowerDecreased`, `PowerRemoved`, `Died`, `Revived`

### Player (`MegaCrit.Sts2.Core.Entities.Players.Player`)

| Property | Type | Notes |
|---|---|---|
| `Character` | `CharacterModel` | Which character (Deprived, etc.) |
| `Creature` | `Creature` | The player's Creature entity |
| `Gold` | `int` | Current gold |
| `MaxEnergy` | `int` | Base max energy for the run |
| `Deck` | `CardPile` | Persistent deck (PileType.Deck) |
| `Relics` | `IReadOnlyList<RelicModel>` | All relics |
| `PotionSlots` | `IReadOnlyList<PotionModel?>` | Slots (null = empty) |
| `Potions` | `IEnumerable<PotionModel>` | Non-null potions only |
| `MaxPotionCount` | `int` | Current slot count (starts at 3) |
| `HasOpenPotionSlots` | `bool` | Any empty slots |
| `PlayerCombatState` | `PlayerCombatState?` | Only during combat |
| `RunState` | `IRunState` | Run context |
| `BaseOrbSlotCount` | `int` | Orb capacity |
| `NetId` | `ulong` | Network/multiplayer ID |
| `Osty` | `Creature?` | Pet companion |
| `IsOstyAlive` | `bool` | Pet alive check |

### PlayerCombatState (`MegaCrit.Sts2.Core.Entities.Players.PlayerCombatState`)

Active only during combat. This is where the hand/draw/discard piles live.

| Property | Type | Notes |
|---|---|---|
| `Hand` | `CardPile` | Current hand (max 10 cards) |
| `DrawPile` | `CardPile` | Draw pile |
| `DiscardPile` | `CardPile` | Discard pile |
| `ExhaustPile` | `CardPile` | Exhaust pile |
| `PlayPile` | `CardPile` | Cards being played |
| `AllPiles` | `IReadOnlyList<CardPile>` | All 5 combat piles |
| `AllCards` | `IEnumerable<CardModel>` | All cards across piles |
| `Energy` | `int` | Current energy this turn |
| `MaxEnergy` | `int` | Effective max (after hooks) |
| `Stars` | `int` | Star resource (STS2 mechanic) |
| `OrbQueue` | `OrbQueue` | Orb slots |
| `Pets` | `IReadOnlyList<Creature>` | Pet creatures |

Methods: `HasCardsToPlay()`, `HasEnoughResourcesFor(card, out reason)`

### CardModel (`MegaCrit.Sts2.Core.Models.CardModel`) — abstract

Each card is a subclass. Constructor: `CardModel(int canonicalEnergyCost, CardType type, CardRarity rarity, TargetType targetType, bool shouldShowInCardLibrary = true)`

| Property | Type | Notes |
|---|---|---|
| `Id` | `ModelId` | Canonical card identifier |
| `Title` | `string` | Display name (with "+" if upgraded) |
| `Type` | `CardType` | Attack, Skill, Power, Status, Curse, Quest |
| `Rarity` | `CardRarity` | Basic, Common, Uncommon, Rare, Ancient, Event, Token, Status, Curse, Quest |
| `TargetType` | `TargetType` | None, Self, AnyEnemy, AllEnemies, RandomEnemy, AnyPlayer, AnyAlly, AllAllies, TargetedNoCreature, Osty |
| `EnergyCost` | `CardEnergyCost` | Energy cost object (see below) |
| `BaseStarCost` / `CurrentStarCost` | `int` | Star cost (-1 = no star cost) |
| `HasStarCostX` | `bool` | X star cost |
| `Keywords` | `IReadOnlySet<CardKeyword>` | Exhaust, Ethereal, Innate, Unplayable, Retain, Sly, Eternal |
| `Tags` | `IEnumerable<CardTag>` | Strike, Defend, Minion, OstyAttack, Shiv |
| `CurrentUpgradeLevel` / `MaxUpgradeLevel` | `int` | Upgrade tracking |
| `IsUpgraded` / `IsUpgradable` | `bool` | Upgrade status |
| `BaseReplayCount` | `int` | Extra plays |
| `Owner` | `Player` | Owning player |
| `Pile` | `CardPile?` | Current pile |
| `IsInCombat` | `bool` | In a combat pile |
| `IsPlayable` | `bool` | (protected virtual) |
| `IsRemovable` | `bool` | !Eternal keyword |
| `Enchantment` | `EnchantmentModel?` | Card enchantment |
| `Affliction` | `AfflictionModel?` | Card affliction |
| `DynamicVars` | `DynamicVarSet` | Runtime values (damage, block) |
| `Pool` | `CardPoolModel` | Character pool |
| `CombatState` | `CombatState?` | Combat context |
| `ExhaustOnNextPlay` | `bool` | Temporary exhaust |
| `ShouldRetainThisTurn` / `IsSlyThisTurn` | `bool` | Turn-scoped keywords |
| `CurrentTarget` | `Creature?` | Current target |
| `DeckVersion` | `CardModel?` | Link to deck copy |
| `HasBeenRemovedFromState` | `bool` | Removed from run |

#### CardEnergyCost (`MegaCrit.Sts2.Core.Entities.Cards.CardEnergyCost`)

| Property/Method | Type | Notes |
|---|---|---|
| `Canonical` | `int` | Original base cost |
| `CostsX` | `bool` | Is X-cost card |
| `GetWithModifiers(CostModifiers.All)` | `int` | Effective cost with all modifiers |
| `GetAmountToSpend()` | `int` | Actual amount to pay (X = all energy) |
| `CapturedXValue` | `int` | Resolved X value (only for X-cost) |
| `HasLocalModifiers` | `bool` | Has temporary cost changes |

### CardPile (`MegaCrit.Sts2.Core.Entities.Cards.CardPile`)

| Property | Type | Notes |
|---|---|---|
| `Type` | `PileType` | None, Draw, Hand, Discard, Exhaust, Play, Deck |
| `Cards` | `IReadOnlyList<CardModel>` | Cards in this pile |
| `IsEmpty` | `bool` | No cards |
| `IsCombatPile` | `bool` | Not Deck or None |
| `UpgradableCardCount` | `int` | Cards that can be upgraded |
| `maxCardsInHand` | `const int = 10` | Hand size limit |

### PowerModel (`MegaCrit.Sts2.Core.Models.PowerModel`) — abstract

| Property | Type | Notes |
|---|---|---|
| `Id` | `ModelId` | Power identifier |
| `Type` | `PowerType` | Buff or Debuff |
| `StackType` | `PowerStackType` | Counter (stacks) or Single |
| `Amount` | `int` | Stack count / duration |
| `AmountOnTurnStart` | `int` | Snapshot at turn start |
| `DisplayAmount` | `int` | Visual amount |
| `AllowNegative` | `bool` | Can go below 0 |
| `Owner` | `Creature` | Who has this power |
| `Applier` / `Target` | `Creature?` | Source and target |
| `IsVisible` | `bool` | Should display in UI |
| `IsInstanced` | `bool` | Multiple instances allowed |

### RelicModel (`MegaCrit.Sts2.Core.Models.RelicModel`) — abstract

| Property | Type | Notes |
|---|---|---|
| `Id` | `ModelId` | Relic identifier |
| `Rarity` | `RelicRarity` | Starter, Common, Uncommon, Rare, Shop, Event, Ancient |
| `Owner` | `Player` | Owning player |
| `Status` | `RelicStatus` | Normal, Active, Disabled |
| `IsUsedUp` | `bool` | One-time relic consumed |
| `IsMelted` / `IsWax` | `bool` | Wax relic system |
| `IsStackable` / `StackCount` | `bool` / `int` | Stackable relics |
| `FloorAddedToDeck` | `int` | When obtained |
| `MerchantCost` | `int` | Shop price (200-300 by rarity) |
| `DisplayAmount` | `int` | Counter display |
| `HasBeenRemovedFromState` | `bool` | Removed from run |

### PotionModel (`MegaCrit.Sts2.Core.Models.PotionModel`) — abstract

| Property | Type | Notes |
|---|---|---|
| `Id` | `ModelId` | Potion identifier |
| `Rarity` | `PotionRarity` | Common, Uncommon, Rare, Event, Token |
| `Usage` | `PotionUsage` | CombatOnly, AnyTime, Automatic |
| `TargetType` | `TargetType` | Targeting for use |
| `Owner` | `Player` | Owning player |
| `IsQueued` | `bool` | Queued for use |
| `CanBeGeneratedInCombat` | `bool` | Can appear mid-combat |
| `HasBeenRemovedFromState` | `bool` | Used/discarded |

### MonsterModel (`MegaCrit.Sts2.Core.Models.MonsterModel`) — abstract

| Property | Type | Notes |
|---|---|---|
| `Id` | `ModelId` | Monster identifier |
| `MinInitialHp` / `MaxInitialHp` | `int` | HP range |
| `Creature` | `Creature` | The creature entity |
| `CombatState` | `CombatState` | Combat context |
| `NextMove` | `MoveState` | Current planned move |
| `IntendsToAttack` | `bool` | Has Attack/DeathBlow intent |
| `IsPerformingMove` | `bool` | Currently executing |
| `SpawnedThisTurn` | `bool` | Just spawned (skips first turn) |
| `MoveStateMachine` | `MonsterMoveStateMachine?` | AI state machine |

### MoveState (`MegaCrit.Sts2.Core.MonsterMoves.MonsterMoveStateMachine.MoveState`)

| Property | Type | Notes |
|---|---|---|
| `Id` / `StateId` | `string` | Move identifier |
| `Intents` | `IReadOnlyList<AbstractIntent>` | What the move does |
| `FollowUpStateId` | `string?` | Next state after this move |
| `MustPerformOnceBeforeTransitioning` | `bool` | Lock to this move |
| `CanTransitionAway` | `bool` | Can change moves |

### AbstractIntent / AttackIntent

`IntentType` enum: Attack, Buff, Debuff, DebuffStrong, Defend, Escape, Heal, Hidden, Summon, Sleep, Stun, StatusCard, CardDebuff, DeathBlow, Unknown

`AttackIntent` adds:
- `Func<decimal>? DamageCalc` — damage calculation function
- `int Repeats` — extra hits (0 = single hit)
- `int GetTotalDamage(targets, owner)` — total damage (abstract)
- `int GetSingleDamage(targets, owner)` — per-hit after hooks

### Run State

#### IRunState / RunState (`MegaCrit.Sts2.Core.Runs`)

| Property | Type | Notes |
|---|---|---|
| `Players` | `IReadOnlyList<Player>` | All players |
| `Acts` | `IReadOnlyList<ActModel>` | Act definitions |
| `CurrentActIndex` | `int` | Which act (0-indexed) |
| `Act` | `ActModel` | Current act |
| `Map` | `ActMap` | Current map |
| `CurrentMapCoord` / `CurrentMapPoint` | `MapCoord?` / `MapPoint?` | Position |
| `CurrentLocation` | `RunLocation` | Full location |
| `ActFloor` / `TotalFloor` | `int` | Floor progress |
| `CurrentRoom` / `BaseRoom` | `AbstractRoom?` | Current room |
| `IsGameOver` | `bool` | All players dead |
| `AscensionLevel` | `int` | Difficulty |
| `Rng` | `RunRngSet` | RNG seeds |
| `Modifiers` | `IReadOnlyList<ModifierModel>` | Active modifiers |
| `ExtraFields` | `ExtraRunFields` | Additional state |

#### CombatState (`MegaCrit.Sts2.Core.Combat.CombatState`)

| Property | Type | Notes |
|---|---|---|
| `Allies` | `IReadOnlyList<Creature>` | Player-side creatures |
| `Enemies` | `IReadOnlyList<Creature>` | Enemy-side creatures |
| `Creatures` | `IReadOnlyList<Creature>` | All creatures |
| `PlayerCreatures` | `IReadOnlyList<Creature>` | Only player creatures |
| `Players` | `IReadOnlyList<Player>` | Players in combat |
| `HittableEnemies` | `IReadOnlyList<Creature>` | Alive + hittable enemies |
| `RoundNumber` | `int` | Current round |
| `CurrentSide` | `CombatSide` | Player or Enemy turn |
| `Encounter` | `EncounterModel?` | Encounter definition |
| `RunState` | `IRunState` | Parent run |

### Access Strategy for Mod

Key singleton access points:
- `RunManager.Instance` -> `DebugOnlyGetState()` -> `RunState` (run-level state)
- `CombatManager.Instance` -> `DebugOnlyGetState()` -> `CombatState` (combat-level state)
- `RunState.Players[0]` -> `Player` -> `Creature` (player entity)
- `Player.PlayerCombatState` -> `Hand`, `DrawPile`, `DiscardPile`, `Energy`, `Stars`
- `CombatState.Enemies` -> each `Creature` -> `Monster` -> `NextMove` -> `Intents`
- `AttackIntent.DamageCalc()` / `GetSingleDamage()` for damage numbers
- `CardModel.EnergyCost.GetWithModifiers(CostModifiers.All)` for effective card cost
- `CardModel.CanPlay()` to check if a card is playable
- `PotionModel.EnqueueManualUse(target)` to use potions programmatically
- `CardCmd.AutoPlay(context, card, target)` to play cards programmatically

## AutoSlay System

### Overview

AutoSlay is MegaCrit's **built-in automation/QA testing framework** that can play complete runs autonomously. It is a fully async, polling-based system that navigates the main menu, selects a character, plays through all rooms floor-by-floor, handles every screen/overlay, and quits the game when done.

### Architecture

**Pattern**: Async polling loop with handler dispatch.

The core loop in `AutoSlayer.PlayRunAsync()`:
1. Wait for game init, configure settings (fast mode, unlock all characters, set seed)
2. Navigate main menu: abandon existing run if needed, click Singleplayer, pick random character
3. Main floor loop (`while TotalFloor < 49`):
   - Get current room type from `RunState.CurrentRoom.RoomType`
   - Dispatch to appropriate `IRoomHandler`
   - After combat rooms: wait for rewards screen
   - Drain all overlay screens via `DrainOverlayScreensAsync()` (dispatches to `IScreenHandler`s)
   - Handle special post-room logic (rest site proceed, event proceed, boss act transitions)
   - Navigate map via `MapScreenHandler`

**No event loop or signals for coordination** — it uses `async/await` with `WaitHelper.Until()` polling at 100ms intervals. The one exception is `MapScreenHandler` which subscribes to `RunManager.Instance.RoomEntered` event.

### Activation

- `AutoSlayer.Start(seed, logFile)` — starts an async run
- Sets `IsActive = true`, `NonInteractiveMode.AutoSlayerCheck` returns `IsActive`
- Sets `SaveManager.Instance.PrefsSave.FastMode = FastModeType.Fast`
- Disables FTUEs, unlocks all epochs (characters)
- Uses a deterministic `Rng` seeded from the seed string
- On completion/failure, calls `NGame.Instance.GetTree().Quit(exitCode)`

### How it reads game state

- **Run state**: `RunManager.Instance.DebugOnlyGetState()` returns `RunState` with floor, act, room, visited coords
- **Combat state**: `CombatManager.Instance.IsInProgress`, `IsPlayPhase`, `DebugOnlyGetState()` for enemies/creatures
- **UI state**: Polls Godot scene tree nodes by absolute path (e.g. `/root/Game/RootSceneContainer/Run/RoomContainer/EventRoom`)
- **Overlay stack**: `NOverlayStack.Instance.Peek()` and `ScreenCount`
- **Buttons/options**: `UiHelper.FindAll<T>(node)` recursive search, then checks `IsEnabled`, `Visible`, `IsLocked`

### How it sends commands/actions

Two distinct mechanisms:

1. **Direct game commands** (bypasses UI):
   - `CardCmd.AutoPlay(context, card, target)` — plays cards
   - `PlayerCmd.EndTurn(player, canBackOut)` — ends turn
   - `PowerCmd.Apply<T>(creature, amount, source)` — applies buffs (999 Plating, 999 Regen for invincibility)
   - `CreatureCmd.Kill(creatures)` — kills enemies directly
   - `PotionModel.EnqueueManualUse(target)` — uses potions

2. **UI simulation** (clicks buttons):
   - `UiHelper.Click(button)` calls `button.ForceClick()` (not mouse simulation)
   - `EmitSignal(SignalName.Pressed, ...)` / `EmitSignal(SignalName.Released, ...)` for card holders and clickable controls
   - Node path navigation: `root.GetNode<T>(path)`, `GetNodeOrNull<T>(path)`

### Combat Strategy

The combat handler is **not intelligent** — it's a QA stress-test tool:
- Applies 999 Plating + 999 Regen at combat start (effectively invincible)
- Uses all potions at start of each turn
- Plays random playable cards at random targets
- Ends turn when no more playable cards remain
- For event combat: also applies 100 Strength and directly kills enemies via `CreatureCmd.Kill()`

### Handler Registry

**Room Handlers** (`IRoomHandler` — dispatched by `RoomType`):
| RoomType | Handler | Strategy |
|---|---|---|
| Monster, Elite, Boss | `CombatRoomHandler` | Apply buffs, play random cards |
| Event | `EventRoomHandler` | Click random unlocked options, handle Ancient dialogue, FakeMerchant |
| Shop | `ShopRoomHandler` | Buy all affordable items randomly (except card removal) |
| Treasure | `TreasureRoomHandler` | Open chest, pick up all relics |
| RestSite | `RestSiteRoomHandler` | Pick random enabled option |

**Screen Handlers** (`IScreenHandler` — dispatched by `Type`):
| Screen Type | Handler | Strategy |
|---|---|---|
| `NRewardsScreen` | `RewardsScreenHandler` | Click all reward buttons (skip potions if full) |
| `NCardRewardSelectionScreen` | `CardRewardScreenHandler` | Pick random card |
| `NDeckUpgradeSelectScreen` | `DeckUpgradeScreenHandler` | Upgrade random card |
| `NDeckTransformSelectScreen` | `DeckTransformScreenHandler` | Transform random card |
| `NDeckEnchantSelectScreen` | `DeckEnchantScreenHandler` | Enchant random card |
| `NDeckCardSelectScreen` | `DeckCardSelectScreenHandler` | Select random cards |
| `NSimpleCardSelectScreen` | `SimpleCardSelectScreenHandler` | Select random cards |
| `NChooseACardSelectionScreen` | `ChooseACardScreenHandler` | Pick random card |
| `NChooseABundleSelectionScreen` | `ChooseABundleScreenHandler` | Pick random bundle |
| `NChooseARelicSelection` | `ChooseARelicScreenHandler` | Pick random relic |
| `NGameOverScreen` | `GameOverScreenHandler` | Click continue, then return to main menu |
| `NCrystalSphereScreen` | `CrystalSphereScreenHandler` | Click random hidden cells, then proceed |

### Helper Classes

- **`UiHelper`**: `Click(button)` via `ForceClick()`, `FindAll<T>(node)` recursive node search, `FindFirst<T>(node)`
- **`WaitHelper`**: `Until(condition, ct, timeout)` polls at 100ms, `ForNode<T>(root, path)` waits for node existence+visibility+enabled, `WithTimeout()` wraps async operations, `ForTask()` waits for task completion. Includes `DumpSceneTreeContext()` for debugging.
- **`Watchdog`**: Tracks last activity time, throws `AutoSlayTimeoutException` if no progress for 30s, logs warnings every 5s
- **`AutoSlayCardSelector`**: Implements `ICardSelector` for random card selection when game prompts for card choices (injected via `CardSelectCmd.UseSelector()`)

### Timeouts (from `AutoSlayConfig`)

| Config | Value |
|---|---|
| `runTimeout` | 25 minutes |
| `defaultRoomTimeout` | 2 minutes |
| `defaultScreenTimeout` | 30 seconds |
| `gameInitTimeout` | 10 seconds |
| `pollingInterval` | 100ms |
| `buttonClickDelay` | 100ms |
| `maxFloor` | 49 |
| `watchdogTimeout` | 30 seconds |

## Act 1 runs (map, rooms, shop)

Ported to the sim in `agent/sim/map.py` and `agent/sim/act.py`.

- **Map** (`Map/StandardActMap.cs`):
  - **Grid:** 7 columns. Row 0 is the Ancient (Neow), rows 1–15 are rooms (`Overgrowth.BaseNumberOfRooms`) and row 16 is the boss.
  - **Paths:** 7 paths start on row 1, the second always on a new column. Each path steps to column −1, 0 or +1 in shuffled order, skipping a step that would cross the neighbor's diagonal.
  - **Fixed rows:** row 1 is all Monster, row 9 (rows − 7) all Treasure, row 15 all RestSite.
  - **Random rooms:** a queue of RestSite × N(7,1)∈[6,7], Shop × 3, Elite × 5 and Unknown × N(12,1)∈[10,14] is placed at random. Up to 3 passes are made over unassigned points, and invalid types rotate to the back of the queue. Leftover points become Monster.
  - **Placement rules:** no RestSite or Elite below row 6, and no RestSite in rows 13+. Elite, RestSite, Treasure and Shop can't sit next to the same type (parent or child). RestSite, Monster, Unknown, Elite and Shop can't sit beside the same type (siblings, meaning a parent's other children).
  - **After generation:** `MapPathPruning` removes duplicate parallel segments, and `MapPostProcessing` moves columns only.
- **Encounters** (`ActModel.GenerateRooms`):
  - The monster-room queue is 3 weak encounters, then 12 regular ones, each drawn from a refilling bag that avoids the previous encounter and any shared `EncounterTag`.
  - Elites come from their own bag (15 deep).
  - The boss is drawn at run start, but a not-yet-seen boss is forced first (`BossDiscoveryOrder`: Vantom, Ceremonial Beast, Kin).
- **"?" rooms** (`Odds/UnknownMapPointOdds.cs`):
  - Base odds are Monster 10%, Treasure 2%, Shop 3%, otherwise Event; Elite is −1, so never.
  - A rolled type resets to its base, and each unrolled allowed type grows by its base.
  - Shop is blacklisted after a shop, or when every next point is a shop (`RunManager.BuildRoomTypeBlacklist`).
  - On a profile's first run, the first two "?" rooms are events and the third is a monster.
- **Gold:** the Ironclad starts with 99. Fights pay Monster 10–20, Elite 35–45, Boss 100 (`EncounterModel.Min/MaxGoldReward`).
- **Shop** (`Entities/Merchant/`):
  - **Character cards:** 5 slots typed Attack, Attack, Skill, Skill, Power. Rarity uses the shop odds (Rare 9% + the card-rarity offset, which this roll doesn't advance; Uncommon 37%). If a type has no card of that rarity, it falls to the next rarity (Common → Uncommon → Rare → Common). Already-stocked cards are excluded.
  - **Price:** 50/75/150 by rarity × U(0.95, 1.05), rounded; colorless cards ×1.15. One random character card is half price.
  - **Other stock:** 2 colorless cards (Uncommon, Rare), 3 relics (2 rolled + 1 Shop rarity) and 3 potions.
  - **Card removal:** once per shop, 75 + 25 per removal used this run.
- **Rest site:** Heal restores 30% of max HP (`HealRestSiteOption`); see "Card upgrades" for Smith and the other options.

## Potions

Ported to the sim in `agent/sim/potions.py` and `SimCombat.use_potion`; drops and shops in `agent/sim/act.py`.

- **Pools:** `SharedPotionPool` plus the character's pool. Ironclad's is `Ironclad4Epoch.Potions` (Blood Potion, Ashwater, Soldier's Stew) once that epoch is revealed. Each rarity has 16 potions across the two pools, 48 in all (`POTION_POOL`, `POTIONS`).
- **Damage and block types:** potion damage and Block Potion's block are `ValueProp.Unpowered` ("damage from relics, potions, and powers").
  - Strength, Vulnerable, Weak, Shrink and Slow only modify `IsPoweredAttack` damage (Move and not Unpowered).
  - Dexterity and Frail only modify `IsPoweredCardOrMonsterMoveBlock` block.
  - So potion damage is flat, block still absorbs it, and Block Potion gives exactly 12.
- **Direct-effect Commons:**
  - Block 12
  - Dexterity +2
  - Speed +5 Dexterity this turn (`SpeedPotionPower`)
  - Energy +2
  - Strength +2
  - Flex +5 Strength this turn (`FlexPotionPower`)
  - Swift: draw 3
  - Fire: 20 damage
  - Explosive Ampoule: 10 to each `HittableEnemies`
  - Vulnerable 3
  - Weak 3
  - Blood (Ironclad): heal 20% of max HP.
- **Card-choice Commons:** Attack, Skill, Power and Colorless Potion pick 1 of 3 generated cards.
- **Healing truncates:** `Creature.SetCurrentHpInternal` casts to int, so 20% of 83 heals 16.
- **Dexterity** (`DexterityPower.ModifyBlockAdditive`) adds before Frail's ×0.75 (`ModifyBlockMultiplicative`).
- **Target kinds** (`POTIONS`, from `PotionModel.TargetType`): `self` (Self, AnyPlayer), `enemy` (AnyEnemy: Fire, Vulnerable, Weak, Beetle Juice, Powdered Demise), `all` (AllEnemies: Explosive Ampoule, Potion of Binding, Shackling), and `auto` for Fairy in a Bottle.
- **Usage:** Blood Potion, Fruit Juice and Entropic Brew are `AnyTime`, Fairy in a Bottle is `Automatic` (never drunk by hand, in or out of combat), the rest `CombatOnly`.
  - **Between fights** (`Run.drink`; the run env's `DRINK` actions at the path decision): Blood heals 20%; Fruit Juice is `GainMaxHp(5)`, max HP and HP both +5; Entropic Brew empties its slot, then fills every open slot (Potion Belt's too) with an out-of-combat random potion; the game draws from `RunState.Rng.CombatPotionGeneration`, the sim's run rng is an approximation. The env masks Blood at full HP and Entropic Brew with no other open slot.
  - **Rewards and shops** take every pool potion. A potion made mid-fight (Alchemize, Entropic Brew) is still held after the fight.
- **Rarity roll, in combat** (`PotionFactory`): the same roll, but potions with `CanBeGeneratedInCombat` false (Regen, Fairy in a Bottle, Fruit Juice) are dropped from the pool first. Out of combat (rewards, shops, Entropic Brew between fights) they stay.
- **Powers and hooks:**
  - Self powers: Heart of Iron Plating 7; Liquid Bronze Thorns 3; Stable Serum `RetainHandPower` 2; Ship in a Bottle 10 block now + `BlockNextTurnPower` 10; Clarity draw 1 + `ClarityPower` 3; Duplicator `DuplicationPower` 1; Radiant Tincture 1 energy + `RadiancePower` 3; Regen `RegenPower` 5; Gigantification `GigantificationPower` 1; Lucky Tonic Buffer 1; Mazaleth's Gift Ritual 1.
  - Enemy powers: Powdered Demise `DemisePower` 9; Beetle Juice Shrink 4; Shackling `ShacklingPotionPower` 7 (the sim stores it as `DarkShacklesPower`) on each hittable enemy (a `TemporaryStrengthPower`); Binding Weak then Vulnerable 1.
  - Plain effects: Cure All 1 energy + draw 2; Fortifier block x3 (adds the block held, Unpowered); Fysh Oil +1 Strength and Dexterity; Snecko Oil draw 7 and each costed card gets a random 0-3 cost; Soldier's Stew +1 replay on every Strike in every pile; Orobic Acid one random Attack, Skill and Power, free this turn; Distilled Chaos plays the top 3 draw cards; Bottled Potential shuffles the hand into the draw pile (and the discard pile) and draws 5; Blessing of the Forge upgrades the hand.
  - Potion use runs `AfterPotionUsed` (Reptile Trinket, Belt Buckle), and a procure runs `AfterPotionProcured` (Belt Buckle).
- **Prompts** (`SimCombat.pending_choice`): Attack, Skill, Power and Colorless Potion `generated` (1 of 3, skippable); Gambler's Brew and Ashwater `hand_multi` (discard any number); Touch of Insanity `hand` (a card that costs energy; it is free for the rest of the combat); Liquid Memories `discard`; Droplet of Precognition `draw`. A prompt with nothing to pick doesn't pause. Attack Potion with 10 cards in hand sends its card to the discard pile.
- **Free this turn is per copy:** `CardModel.SetToFreeThisTurn` is `EnergyCost.SetThisTurnOrUntilPlayed(0)` on that card, the same local modifier as Snecko Oil's costs (the sim's `CardCopy.cost_override`). It ends with the play or the turn, and other copies of the same card keep their cost. That covers Liquid Memories, the generated potions, Discovery, Infernal Blade, Orobic Acid, Mummified Hand and Vexing Puzzlebox. Until 2026-11-15 the sim made every copy of the id free (a live check of Liquid Memories caught it). Touch of Insanity's `SetToFreeThisCombat` (`SetThisCombat(0)`) is a local absolute modifier in the same list: Tangled's global +1 still applies after it, and the last absolute modifier wins (`LocalCostModifier.Modify`). So a later Snecko Oil cost takes over until it expires, and Touch of Insanity after Snecko Oil makes the card 0.
- **Fairy in a Bottle and Lizard Tail:** `Hook.ShouldDie` (Fairy: heal 30% of max HP, at least 1, slot emptied) is asked before `ShouldDieLate` (Lizard Tail), so Fairy saves the player first and Lizard Tail stays unused. Fairy also catches self-inflicted HP loss.
- **Random-deck training** (`random_potions`): every potion but Fairy, which can't be used by hand and would only block a slot.
- **Left out** (`ponytail:`): Wither's `FakeUpgrade`, which only the Act 3 monster Aeonglass calls.
- **Drops** (`PotionRewardOdds`):
  - The chance starts at 0.4. A roll succeeds when a random number is below the chance (plus 0.25 × 0.5 in elite rooms).
  - Success lowers the chance by 0.1; failure raises it by 0.1.
  - Monster, Elite and Boss rewards each roll (`RewardsSet.RollForPotionAndAddTo`).
- **Rarity** (`PotionFactory.CreateRandomPotion`): a random float ≤ 0.10 is Rare, ≤ 0.35 Uncommon, otherwise Common. The potion is then uniform within that rarity, and multi-potion rolls don't repeat.
- **Shop** (`MerchantInventory.PopulatePotionEntries`):
  - 3 random potions, priced 50 / 75 / 100 by rarity × U(0.95, 1.05), rounded (`MerchantPotionEntry.GetCost`).
  - A potion can only be bought into a free slot.

## Relics

108 of the 122 relics are modeled: ids and rarities in `agent/sim/relics.py` (`RELIC_POOL`, `NOT_MODELED`, `RELICS`), effects in `SimCombat` (`agent/sim/engine.py`), drops and shops in `agent/sim/act.py`. Relic state lives on `Run` and carries across fights (Pen Nib, Nunchaku, Lizard Tail's used flag ...).

- **Pool:** `SharedRelicPool` plus `IroncladRelicPool`: Common 26, Uncommon 32, Rare 38, Shop 26 = 122.
- **Unmodeled relics** (14) still drop, use up that reward and stock shops, so the odds stay honest. They do nothing and can't be bought.

| Rarity | Modeled |
|---|---|
| Common (26 of 26) | Amethyst Aubergine, Anchor, Bag of Marbles, Bag of Preparation, Blood Vial, Book of Five Rings, Bronze Scales, Centennial Puzzle, Festive Popper, Gorget, Happy Flower, Juzu Bracelet, Lantern, Meal Ticket, Oddly Smooth Stone, Pendulum, Potion Belt, Red Mask, Red Skull, Regal Pillow, Strawberry, Strike Dummy, Vajra, Venerable Tea Set, War Paint, Whetstone |
| Uncommon (30 of 32) | Akabeko, Bowler Hat, Candelabra, Eternal Feather, Gremlin Horn, Horn Cleat, Joss Paper, Kusarigama, Letter Opener, Lucky Fysh, Mercury Hourglass, Miniature Cannon, Nunchaku, Orichalcum, Ornamental Fan, Pantograph, Paper Phrog, Parrying Shield, Pear, Pen Nib, Permafrost, Planisphere, Reptile Trinket, Ripple Basin, Self-Forming Clay, Sparkling Rouge, Stone Cracker, Tiny Mailbox, Tuning Fork, Vambrace |
| Rare (36 of 38) | Art of War, Beating Remnant, Bellows, Captain's Wheel, Chandelier, Charon's Ashes, Cloak Clasp, Demon Tongue, Frozen Egg, Game Piece, Girya, Ice Cream, Intimidating Helmet, Kunai, Lizard Tail, Mango, Meat on the Bone, Molten Egg, Mummified Hand, Old Coin, Pocketwatch, Prayer Wheel, Rainbow Ring, Ruined Helmet, Shovel, Shuriken, Stone Calendar, Sturdy Clamp, The Courier, Toxic Egg, Tungsten Rod, Unceasing Top, Unsettling Lamp, Vexing Puzzlebox, White Beast Statue, White Star |
| Shop (16 of 26) | Belt Buckle, Bread, Brimstone, Burning Sticks, Cauldron, Chemical X, Dragon Fruit, Ghost Seed, Lava Lamp, Lee's Waffle, Membership Card, Orrery, Ringing Triangle, Screaming Flagon, Sling of Courage, The Abacus |

| Not modeled (14) | Why |
|---|---|
| Razor Tooth | upgrades the deck copy of each Attack or Skill played, and the sim keeps in-combat upgrades off the deck |
| Gambling Chip, Dolly's Mirror | choosing a card |
| Dingy Rug, Toolbox | colorless cards |
| Lasting Candy | 4-card reward offers |
| Petrified Toad | a new potion (the rock) |
| Miniature Tent | lets the player take every rest option (`ShouldDisableRemainingRestSiteOptions`), which the sim's one-choice rest site doesn't do |

### Drops

- **Rarity** (`RelicFactory.RollRarity`): under 0.5 Common, under 0.83 Uncommon, otherwise Rare.
- **Grab bags** (`RelicGrabBag`): one shuffled list per rarity, in two bags.
  - The player bag holds the shared and Ironclad pools (elites pull from the front, shops from the back). The shared bag holds only the shared pool (`RunManager.InitializeNewRun`) and serves treasure, so chests never give Ironclad relics (Brimstone, Charon's Ashes, Demon Tongue, Paper Phrog, Red Skull, Ruined Helmet, Self-Forming Clay).
  - A relic pulled from either bag leaves both, so none repeats in a run.
  - Fall-through is Shop, Common, Uncommon, Rare (`RelicGrabBag.GetAvailableDeque`). It happens when nothing in the rarity passes the filter, not only when the rarity is empty. Shops filter out `IsAllowedInShops => false`: Amethyst Aubergine, Bowler Hat, Lucky Fysh, Old Coin, The Courier.
- **Elites** (`RewardsSet`): always one relic; bosses give none. A relic won from an elite can't modify that same reward set, because `RewardsSet.GenerateWithoutOffering` runs before `RelicReward.OnSelect`.
- **Treasure** (`OneOffSynchronizer.cs:133`): gold `NextInt(42, 53)` (upper bound exclusive, so 42 to 52), awarded before the relic.
- **Shop** (`MerchantInventory.PopulateRelicEntries`): 3 relics, 2 rolled rarities and 1 Shop. Base price 175 / 225 / 275 / 200 (Common / Uncommon / Rare / Shop) × U(0.85, 1.15), rounded.

### Rules

- **Prices** (`MerchantEntry.Cost`): discounts multiply, then truncate. The discount reads live, so Membership Card (50%) reprices the whole shop at once; The Courier is 80%. The sim prices a Membership Card purchase before the card is held.
- **Courier restock** (`RestockAfterPurchase`): buying a card, potion or relic refills that slot. The card refill excludes the card just bought. Card removal doesn't refill.
- **Gold** (`PlayerCmd.GainGold`): Bowler Hat's x1.25 truncates; Dragon Fruit then adds 1 max HP per gain.
- **Card rarity for reward relics** (`CardFactory.RollForRarity`, `CardRarityOdds.RollWithBaseOdds`):
  - Orrery uses base odds (3% Rare, 34% Uncommon) and doesn't move the rarity offset.
  - White Star uses boss odds (all Rare), which resets the offset.
- **Combat start** (`CombatRoom.StartCombat`): AfterRoomEntered, then BeforeCombatStart.
- **Block:**
  - Turn-1 block isn't cleared (`Creature.AfterTurnStart` returns on turn 1).
  - AfterBlockCleared fires every turn, even when block is kept (Barricade, Sturdy Clamp's 10).
- **Hook order** (`CombatState.IterateHookListeners`): a creature's powers come before its relics. Among relics, the game uses the player's relic list order.
- **Death** (`CreatureCmd`): a lethal hit skips AfterDamageReceived, so Lizard Tail's survival doesn't trigger those relics.
- **Ending** (`CardCmd`): a kill makes combat "ending". Exhausts and autoplays no-op, but AfterCardPlayed still runs.

### Simplifications

Known shortcuts are marked `ponytail:` in `engine.py` and `act.py` (grep for them); most are relic order where the source doesn't fix it. The one with a visible limit is Vexing Puzzlebox, which draws from the sim's `GENERATED` pool, not the game's unlocked pool, so it can't create a card the sim doesn't model.

## Events

21 events can appear in Act 1: Overgrowth's 13 and 8 shared ones. All 21 are modeled. The pool, each event's `IsAllowed` and `MODELED_EVENTS` are in `agent/sim/events.py`; each option's effect description (`Option`) is built in `Run.start_event` and applied by `Run.choose_event` (`agent/sim/act.py`). Live play asks the run policy for every one of them.

- **Pool:** `ActModel.GenerateRooms` shuffles `AllEvents + AllSharedEvents`.
- **Drawing:** `RoomSet.EnsureNextEventIsValid` skips events that are disallowed or already visited. If all are exhausted, they repeat.
- **Row:** `RunManager` creates the room before adding it to the history, so row r means `TotalFloor == r` when `IsAllowed` runs.
- **What the run policy sees:** the event, and per option (up to 3) its HP, max HP and gold changes, heal, relic, the card it adds (or a transform's fixed result), the deck prompt it opens, a card reward or grid, potions gained or traded, and whether it starts a fight or kills. Locked options are masked.
- **Order inside an option:** damage, gold, max HP, heal, relic, the deck prompt, then the card it adds (after the prompt, so a removal can't take it), then potion rewards.

| Event | Allowed when | Options |
|---|---|---|
| Byrdonis Nest | always | +7 max HP / Egg: an Unplayable card |
| Jungle Maze | always | 18 HP, then 150±15 gold / 50±15 gold |
| Slippery Bridge | row > 6, deck not empty | lose the card at risk / 3 HP, then 4, 5 ...: a new card is at risk |
| Sunken Statue | always | Sword of Stone / 111±10 gold, then 7 HP |
| The Legends Were True | deck not empty, HP >= 10 | Spoils Map: an Unplayable card / 8 HP for a potion, uniform over the pool |
| Aroma of Chaos | always | transform 1 / upgrade 1 |
| Dense Vegetation | always | 8 HP, then 61-99 gold / a rest-site heal (Stone Humidifier too), then a fight with 4 Wrigglers (not stunned) and a Monster room's rewards |
| Luminous Choir | gold >= 149 | remove 2, then Spore Mind / pay 149 - (0-49) for a bag relic (locked if short) |
| Morphic Grove | gold >= 100, 2+ transformable cards | lose all gold, transform 2 / +5 max HP |
| Sapphire Seed | always | heal 9, upgrade 1 / Sown on 1 card |
| Tablet of Truth | always | Decipher: lose 3 max HP and upgrade a random card, then 6, 12, 24, then max HP - 1, which upgrades every card; a cost >= max HP kills / Smash (first page): heal 20; Give Up ends it |
| Unrest Site | HP <= 70% | heal to full, Poor Sleep / lose 8 max HP, a bag relic |
| Wellspring | always | a potion, uniform over the Ironclad and shared pools / remove 1, then Guilty |
| Whispering Hollow | gold >= 44 | pay 35±9 for 2 rolled potions / transform 1, 9 HP |
| Wood Carvings | a removable Basic card | a Basic card becomes Peck / Slither on 1 card (locked if none can take it) / a Basic card becomes Toric Toughness |
| Brain Leech | Acts 1-2 | pick 1 of 5 cards (base odds, must pick) / 5 HP, a colorless 3-card reward |
| Room Full of Cheese | Acts 1-2 | pick 2 of 8 Commons (both required) / 14 HP, Chosen Cheese |
| Self Help Book | always | Sharp 2 on an Attack / Nimble 2 on a Skill / Swift 2 on a Power; each locked without an eligible card, and with none only "leave" |
| Tea Master | Acts 1-2, gold >= 150 | Bone Tea (50 gold) / Ember Tea (150 gold) / Tea of Discourtesy (free) |
| The Future of Potions | 2+ potions | one per held potion (up to 3): discard it for 3 upgraded cards of its rarity (Common/Token: Common, Uncommon, Rare/Event: Rare) and a type rolled when the event opens (no Power for Common and Token potions) |
| This or That | always | 6 HP, then 41-68 gold / a bag relic, then Clumsy |

- **New relics:** Bone Tea upgrades the first hand of the next fight; Ember Tea gives +2 Strength at the start of each of the next 5 fights; Tea of Discourtesy shuffles 2 Dazed into the next fight's draw pile; Chosen Cheese gives +1 max HP after every fight. They are Event rarity and never in a relic bag.
- **New cards:** Peck (1 energy, 2 damage x3, x4 upgraded), Toric Toughness (2 energy, 5 Block now and again after Block clears on each of the next 2 turns; 7 upgraded), Spore Mind (a 1-cost curse with Exhaust), Poor Sleep (an Unplayable curse with Retain).
- **Grids:** Brain Leech's and Room Full of Cheese's card grids are the "grid" decision, picked one card at a time by id.
- **Dense Vegetation's fight** (`EnterCombatWithoutExitingEvent`) is a Monster room: its encounter keeps `ShouldGiveRewards`, so 10-20 gold, a potion roll and a card offer follow (the event adds no extra rewards), and the event ends. Dying in it ends the run in the event.
- **Act 2:** the 6 shared events (Brain Leech, Room Full of Cheese, Self Help Book, Tea Master, The Future of Potions, This or That) play there too. Their cards never roll Act 2's upgrade: `ForNonCombatWith*Odds` set `NoUpgradeRoll`.
- **HP loss outside combat:** Tungsten Rod applies, Beating Remnant doesn't (combat only), and Lizard Tail saves the player at max(1, 50% of max HP).
- **Gold:** `GainGold` truncates decimals. Jungle Maze deals its damage first, so dying there pays no gold.
- **Sim shortcut:** the egg and the map act as a Wound in fights, which behaves the same and needs no new card id.

### Act 2 events

16 more events play in Act 2 only, so 23 of its 26 are modeled (the other 3, Colorful Philosophers, Crystal Sphere and Fake Merchant, are empty rooms). The rules are in `Run.start_event` / `Run.choose_event` (`agent/sim/act.py`); `IsAllowed` is in `HIVE_EVENT_ALLOWED` (`agent/sim/events.py`). HP losses are unblockable. "Bag relic" is the next relic from the front of the relic bag. "Prompt" is the deck prompt (remove, upgrade, transform, enchant). Live results: `docs/modding-approach.md` (2026-12-10).

| Event | Allowed when | Options |
|---|---|---|
| Amalgamator | 2+ removable Basic Strikes and 2+ removable Basic Defends | remove 2 Strikes, Ultimate Strike / remove 2 Defends, Ultimate Defend |
| Infested Automaton | always | a random Power from the Ironclad pool / a random 0-cost (not X) card from it |
| Lost Wisp | always | Decay and the Lost Wisp relic / 60±15 gold |
| Ranwid the Elder | gold >= 100, a potion, a tradable relic | give a random held potion (named when the event opens), a bag relic / pay 100, a bag relic / give a random tradable relic (named), 2 bag relics |
| Relic Trader | 5+ tradable relics | three trades: lose a named tradable relic, gain a named bag relic (all six named when the event opens) |
| Bugslayer | always | Exterminate / Squash |
| Spirit Grafter | always | heal 25, Metamorphosis / upgrade 1, then 10 HP |
| Zen Weaver | gold >= 125 | pay 50, 2 Enlightenment / remove 1, pay 125 / remove 2, pay 250 (locked if short) |
| Colossal Flower | HP >= 19 | page 1: 35 gold / 5 HP; page 2: 75 gold / 6 HP; page 3: 135 gold / 7 HP and Pollinous Core. Gold ends it; HP goes to the next page |
| Field of Man-Sized Holes | a card that can take Perfect Fit | remove 2, Normality / Perfect Fit on 1 |
| Potion Courier | always | 3 Foul Potions / 1 random Uncommon potion (Ironclad and shared pools) |
| Stone of All Time | a potion | discard a random held potion (named when the event opens), +10 max HP / 6 HP, then Vigorous 8 on 1 Attack (locked if none can take it) |
| Symbiote | always | Corrupted on 1 Attack (locked if none can take it) / transform 1 |
| Doll Room | always | a random doll / 5 HP, pick 1 of 2 random dolls / 15 HP, pick 1 of all 3 (Daughter of the Wind, Mr. Struggles, Bing Bong) |
| The Lantern Key | always | 100 gold / Keep: a second page with one option, the Mysterious Knight fight |
| Welcome to Wongos | gold >= 100 | pay 100, a Common shop relic / pay 200, a named Rare shop relic / pay 300, Wongo's Mystery Ticket / leave: a random upgraded card is downgraded. Paid options are locked if unaffordable |

- **Potions and relics held:** Ranwid and Stone name the item they take when the event opens, and potions can't be used or discarded during them.
- **The Lantern Key's fight** is a Monster room (`MYSTERIOUS_KNIGHT_EVENT`): a Flail Knight with 101 HP, +6 Strength and 6 Plating at the start. Winning gives the room's normal rewards and a Lantern Key card, then the event ends. The Lantern Key is an Unplayable Quest card whose effects are in Act 3, so it is dead in Acts 1-2.
- **New cards:** Squash (1 energy, 10 damage and 2 Vulnerable; 12 and 3 upgraded), Exterminate (1 energy, 3 damage x4 to all enemies; 4 x4 upgraded), Metamorphosis (2 energy, Exhaust, adds 3 random Ironclad Attacks to the draw pile, free this combat; 5 upgraded), Enlightenment (0 energy, Exhaust, hand cards cost at most 1 this turn; this combat upgraded), Ultimate Strike and Ultimate Defend, Normality, Decay, and the Lantern Key.
- **New relics:** Pollinous Core (every 4th turn, draw 2 more), Lost Wisp (playing a Power deals 8 damage to all enemies), Daughter of the Wind (playing an Attack gives 1 Block), Mr. Struggles (each turn start, damage equal to the turn number to all enemies), Bing Bong (every card added to the deck is added again; copies don't copy), Wongo's Mystery Ticket (the 5th combat's own rewards include 3 more relics, because AfterCombatEnd counts before ModifyRewards; then it is used up). Event relics are never in a relic bag.
- **New enchantments:** Perfect Fit (a reshuffled draw pile, not the first shuffle, puts the card on top), Vigorous N (the card's attacks deal +N damage until it is played, then it is disabled), Corrupted (the Attack deals 1.5x and costs 2 HP to play).
- **Foul Potion:** in combat, 12 damage to every non-pet creature, the player too. At a shop it can be thrown for 100 gold (`Run.throw_foul`, a shop action in the run env).
- **Sim shortcut:** Wongo points and their badge relic are not modeled (`ponytail:` in `act.py`), so the badge is never given.

## Card choices

Headbutt, Burning Pact, Brand, Armaments and True Grit+ ask the player to choose another card. Both the sim and live play answer them.

| Card | Rarity | Cost | Effect, in order |
|---|---|---|---|
| Headbutt | Common | 1 | 9 damage, then choose a card from the discard pile to put on top of the draw pile |
| Burning Pact | Uncommon | 1 | choose a card in hand to exhaust, then draw 2 |
| Brand | Rare | 0 | lose 1 HP (Unblockable, Unpowered), choose a card in hand to exhaust, then gain 1 Strength |
| Armaments | Common | 1 | 5 block, then choose an upgradable card in hand to upgrade (`FromHandForUpgrade`). Armaments+ upgrades every upgradable hand card with no prompt |
| True Grit+ | Common | 1 | 9 block, then choose a card in hand to exhaust (base True Grit exhausts a random one) |

Rules from `CardSelectCmd` (`decompiled/MegaCrit.Sts2.Core.Commands/CardSelectCmd.cs`):

- The player must choose exactly 1 card, with no cancel.
- With no legal cards, nothing happens and the rest of the card still resolves.
- With exactly 1 legal card, it's chosen with no prompt.
- If combat is ending, there's no prompt, as when Headbutt kills the last enemy.
- Armaments offers only upgradable cards (not statuses, not cards already upgraded). Both the mod and the sim report its prompt as kind `upgrade`.

**Sim:** `SimCombat._ask` holds the play in `pending_choice` until the answer arrives. While it's held, the env masks every action except the legal choices: 10 hand slots, or a discard card by id.

**Sim shortcut:** a prompt card played by an autoplay (Havoc and similar) picks at random, though the game prompts there too. Autoplays nest inside other effects, so holding one would need a stack of paused plays.

**Live:** `CardSelectCmd.Selector`, the game's test hook, answers every prompt without its selection screen. See "2026-11-06" in `docs/modding-approach.md`.

## Card upgrades

Ported in `agent/sim/act.py` (the run), `agent/sim/relics.py` and `agent/sim/engine.py` (combat). Upgraded cards are ids with a "+" (`BASH+`); `UPGRADABLE` in `agent/sim/cards.py` lists the base ids that can be upgraded.

- **`MaxUpgradeLevel`** (`CardModel`): every card here has 1, except statuses and curses, which have 0 and can't be upgraded.
- **Reward upgrade roll** (`CardFactory.RollForUpgrade`, `CardFactory.cs:288`): after a card is picked for a reward, a float is drawn and the card is upgraded if it's at most `act index × UpgradedCardOddScaling` (0.25 at A0, 0.125 from `Scarcity`). That's 0 in Act 1 and 25% in Act 2. Rares get no act term, so they're never upgraded without a relic. The sim draws no float when the chance is 0.
- **Shops never upgrade:** `CreateForMerchant` calls `RollForUpgrade(..., -999999999)`. The egg relics are the exception (below).
- **Smith** (`SmithRestSiteOption`): enabled iff `Deck.UpgradableCardCount != 0`. It upgrades 1 chosen card. Rest options come in the order Heal, Smith, then relics' options (`TryModifyRestSiteOptions`): Girya's Lift, Shovel's Dig. Entering a rest site heals nothing; Heal is an option (30% of max HP, `HealRestSiteOption`, plus Regal Pillow's 15). Eternal Feather and Venerable Tea Set still act on entry. Tiny Mailbox's 2 potions come with a heal (`TryModifyRestSiteHealRewards`), including Dense Vegetation's mimicked one.
- **Relics** (all in `decompiled/MegaCrit.Sts2.Core.Models.Relics/`):
  - **Whetstone** / **War Paint** (`AfterObtained`): upgrade 2 random upgradable Attacks / Skills in the deck.
  - **Molten / Toxic / Frozen Egg:** cards of that type (Attack / Skill / Power) are upgraded in card rewards (any rarity) and shop stock (`EggRelicHelper.UpgradeValidCards`, from `TryModifyCardRewardOptionsLate` and `ModifyMerchantCardCreationResults`), and again when added to the deck (`TryModifyCardBeingAddedToDeck`), which changes nothing already upgraded. A shop price depends on rarity only (`MerchantCardEntry.GetCost`), so it is unchanged. The sim does all three.
  - **Lava Lamp** (`LavaLamp.cs`): if no hit got through block this combat (`AfterDamageReceived`: `UnblockedDamage > 0` and not Unblockable, so card self-damage doesn't count), every upgradable card in that combat's rewards is upgraded, Rares too (`TryModifyCardRewardOptionsLate`; only in a CombatRoom, so not in shops).
  - **Girya** (`Girya.cs`): Lift at a rest site, up to 3 times (`maxLifts`). Each combat starts with Strength equal to the lifts.
  - **Shovel** (`DigRestSiteOption`): Dig gives a relic (`PullNextRelicFromFront` with a rolled rarity), every rest site, no limit.
- **Choosing a rest option** (`NRestSiteButton.SelectOption`): `RestSiteSynchronizer.ChooseLocalOption(index)` runs the option's `OnSelect`, then `NRestSiteRoom.AfterSelectingOption` hides the choices and shows Proceed. The index is into `GetLocalOptions()`, which keeps disabled options (Smith with nothing upgradable) and drops chosen ones. One choice per visit: `ShouldDisableRemainingRestSiteOptions` clears the rest.
  - Smith's card comes from `CardSelectCmd.FromDeckForUpgrade` (the deck's `IsUpgradable` cards, `RequireManualConfirmation`), which asks `CardSelectCmd.Selector` when one is set. If it gets nothing back, `OnSelect` returns false and the option stays.
  - Lift is just `Girya.TimesLifted++`. Girya's displayed counter is `TimesLifted`, and its Strength comes in `AfterRoomEntered` (the debug `fight` command counts).
  - Dig is `RelicCmd.Obtain`, with no reward screen.
  - Byrdonis Egg (a deck card) adds a Hatch option that gives Byrdpip. The sim doesn't model it, and live play never chooses it.
- **In-combat upgrade prompt:** Armaments calls `CardSelectCmd.FromHandForUpgrade` (the hand's upgradable cards, choose 1, no prompt for 0 or 1). Armaments+ upgrades every upgradable hand card itself (`CardCmd.Upgrade`). True Grit+ asks through `FromHand` (any hand card, to exhaust).
  - **Miniature Cannon:** +3 damage (`ModifyDamageAdditive`) on Attacks from upgraded cards.
  - **Bellows:** upgrades the hand on turn 1. **Stone Cracker:** upgrades 2 random upgradable cards in the draw pile at combat start. Both last for that fight only.
  - No relic overrides `ModifyCardRewardUpgradeOdds`; only the hook exists.
- **Armaments** is a Common in the reward pool and in shops, and Stoke and Infernal Blade can create it (they draw from the character's unlocked pool through `CardFactory.FilterForCombat`, and Armaments is in it). See "Card choices" for its prompt.
- **In combat:** an upgrade in a fight never changes the run deck. The rules the engine follows are in `agent/sim/engine.py`:
  - **Innate:** Juggling+ and Aggression+ go on top of the draw pile on turn 1, and the opening draw is at least that many (`CombatManager.cs:665-671`).
  - **Aggression** upgrades the Attacks it returns (`AggressionPower.cs`). **Stoke+** upgrades the cards it makes. **Primal Force+** makes GIANT_ROCK+. **Cascade+** plays X+1.
  - **True Grit+** prompts for the card to exhaust (`TrueGrit.cs:30`).
  - Other values follow `UPGRADES` in `agent/sim/cards.py`, and the source for each is cited beside it.

## Colorless cards

53 single-player cards from `ColorlessCardPool`, in `agent/sim/cards.py` (`COLORLESS_UNCOMMONS`, `COLORLESS_RARES`, `NOT_BUYABLE`), played in `agent/sim/engine.py`. Multiplayer-only cards are out.

- **Pool:** Uncommon and Rare only. They are in no Ironclad reward pool, only shops (below) and the generators (`COLORLESS_GENERATED`: Jack of All Trades, Colorless Potion and so on, by `CanBeGeneratedInCombat`).
- **Shop slots** (`MerchantInventory.CreateForNormalMerchant`): after the 5 character slots and before the relics, `PopulateColorlessCardEntries` stocks one Uncommon and one Rare (`_colorlessCardRarities`). `CardFactory.CreateForMerchant(player, pool.Except(stocked), rarity)` picks uniformly within that rarity from the shop rng, with no rarity roll or fall-through. Never on sale.
  - **Price** (`MerchantCardEntry.GetCost`): `RoundToInt(75 or 150 × 1.15)` = 86 / 172, then × U(0.95, 1.05) rounded. Eggs upgrade by card type as for character cards, and the price stays by rarity.
  - **The Courier** restocks the slot from the same rarity (`Populate`, with the bought card still counting as stocked).
  - Splash and Alchemize stock, so the odds stay right, but can't be bought (`NOT_BUYABLE`; `Run.buy` asserts, the run env masks them).
  - Run env: the 2 slots are the last obs block (card one-hot, price / 100, affordable, upgraded) and the last 2 actions (`SHOP_COLORLESS_ACTION`), appended so older models still map (`run_maps`).
- **Keywords:** Innate (opening hand, `CardDef.innate`; Entropy upgraded gets it); Retain; `RetainHandPower` (Equilibrium, Salvo) keeps the whole hand at end of turn.
- **Powers:** Automation, Calamity, Entropy, Fasten, Mayhem, Nostalgia, Panache, Prep Time, Rolling Boulder, Stratagem, The Gambit, plus Strength and No Block through existing powers. Eternal Armor reuses the existing Plating (Stone Armor).
  - `PowerStackType.Single` (Barricade, The Gambit, No Draw, ...) only hides the number on the icon (`NPower`). `PowerCmd.Apply` adds to an existing power's Amount whatever its StackType, so a second The Gambit shows Amount 2. None of these powers reads its Amount.
- **Prompts** (`SimCombat.pending_choice`): `generated` (choose 1 of N new cards, skippable), `draw` (pick from the draw pile), `hand_multi` (pick up to N from the hand, ends early with an empty pick). Entropy's prompt pauses the start of the turn. Stratagem's shuffle pick is random, not asked.
- **Left out** (`ponytail:`): Splash (needs other characters' Attacks), Alchemize (random potion, with the potions), and 5 of Entropy's statuses that the sim doesn't have.

## Act 2 (the Hive)

The sim runs on through the Hive, and its run ends at the Act 2 boss. Fights are in `agent/sim/engine.py` (`HIVE_*`), the act change is `Run.next_act` in `agent/sim/act.py`, and Act 1's rules above apply unless noted.

- **Act 1 boss rewards** (`RewardsSet`): 100 gold, a potion roll and a card offer that's all Rare. There's no boss relic.
- **Act change** (`RunManager.EnterAct`): a new map, encounter queue and event pool. Deck, relics, potions, gold, and the card-rarity and potion odds carry over.
- **Ancient:** the first room of the new act heals to full (A0) and offers a relic, rolled as in "Relics, Neow and Ancients" below.
- **Map:** `Hive.BaseNumberOfRooms` is 14, so the boss is on row 15. Rest sites are N(6,1)∈[6,7] and "?" rooms one fewer than Act 1.
- **Encounters:** 2 weak, then regular ones.
  - Weak: Bowlbugs, Exoskeletons, Thieving Hopper, Tunneler.
  - Regular: Bowlbugs, Chompers, Exoskeletons, Hunter Killer, Louse Progenitor, Mytes, Ovicopter, Slumbering Beetle, Spiny Toad, The Obscura.
  - Elites: Decimillipede, Entomancer, Infested Prisms.
  - Bosses: Kaiser Crab, Knowledge Demon, The Insatiable.
  - New `EncounterTag`s: Workers (Bowlbugs, Slumbering Beetle), Chomper, Exoskeletons.
- **Monsters:** 26, listed in `HIVE_MONSTERS`.
- **Thieving Hopper** steals only cards that are in the deck. A generated card has no `DeckVersion`, so it's never taken.
- **Events:** 26 can appear (`HIVE_EVENT_ALLOWED` in `agent/sim/events.py`). 23 are modeled: the 7 shared with Act 1 (Slippery Bridge and the 6 above) and 16 Act 2 events ("Act 2 events" under Events); Colorful Philosophers, Crystal Sphere and Fake Merchant are empty rooms.
- **Sim shortcut:** `HIVE_EVENT_ALLOWED` models the real `IsAllowed` for Amalgamator, Zen Weaver, Ranwid, Relic Trader and Field of Man-Sized Holes. The `_always` entries and stand-ins in `agent/sim/events.py` are the only shortcuts; Fake Merchant, Crystal Sphere and Colorful Philosophers are empty rooms.

## Relics, Neow and Ancients

Neow (Act 1) and Act 2's Ancient each offer 3 relics, all of `RelicRarity.Ancient`. None of them can come from a bag (treasure, elite, shop, Dig). The rules are in `agent/sim/relics.py` (`neow_options`, `ancient_options`) and `agent/sim/act.py` (`Run.ancient`, `choose_ancient`, `obtain`).

- **Own rng:** `EventModel.BeginEvent` seeds each Ancient's options with `Rng(seed + playerSlot + hash(id))`. The options never draw from the run's rng, so a seed's map and encounters don't change, and one seed always gets the same Neow.
- **Neow** (`Neow.GenerateInitialOptions`):
  1. The curse is `NextItem` of 10: Cursed Pearl, Dowsing Rod, Hefty Tablet, Large Capsule, Leafy Poultice, Neow's Bones, Neow's Sacrifice, Precarious Shears, Silken Tress, Silver Crucible. It is always the 3rd option.
  2. The positives are 14, minus the curse's partner (Cursed Pearl: Golden Pearl; Hefty Tablet: Arcane Scroll; Leafy Poultice: New Leaf; Precarious Shears: Precise Scissors; Neow's Sacrifice: Phial Holster and Lost Coffer), minus Massive Scroll (never allowed in single player).
  3. Unless the curse is Large Capsule, a `NextBool` adds Lava Rock or Small Capsule. Then a `NextBool` adds Nutritious Oyster or Stone Humidifier, and one adds Neow's Talisman or Pomander.
  4. `UnstableShuffle`, take 2.
- **Act 2's Ancient** (`RunManager.GenerateRooms`, the last `UpFront` call of Act 2's rooms): Darv joins the list with probability 1/2, then `NextItem` of Orobas, Pael, Tezcatara (+ Darv). Darv is 1/8, each of the others 7/24.
- **Orobas:** the first option is `NextItem` of Electric Shrymp, Glass Eye and one of Prismatic Gem (1/3) or Sea Glass. The second is Alchemical Coffer, Driftwood, Radiant Pearl or Sand Castle. The third is Touch of Orobas, plus Archaic Tooth only when the deck holds Bash.
- **Pael:** Pael's Flesh, Horn or Tears; then Pael's Wing, plus Pael's Claw with 3 or more Defends and Pael's Tooth with 5 or more removable cards, each twice and Pael's Growth once; then Pael's Eye or Blood, plus Pael's Legion without an event pet.
- **Tezcatara:** Very Hot Cocoa or Yummy Cookie, plus Nutritious Soup with a basic Strike; Biiig Hug, Storybook or Toasty Mittens; Golden Compass, Pumpkin Candle, Toy Box or Seal of Gold.
- **Darv:** one relic from each set that passes (Astrolabe, Black Star, Calling Bell, Empty Cage, Pandora's Box, Runic Pyramid, Snecko Eye, and Ectoplasm or Sozu in Act 2; Philosopher's Stone and Velvet Choker are Act 2 or later since the 2026-11-20 patch), `UnstableShuffle`, then a `NextBool` for the first 2 plus Dusty Tome (a Corruption+ for Ironclad) or the first 3.
- **Deck prompts:** relics that ask for cards open one prompt of a kind and a count: remove (Precise Scissors 1, Empty Cage 2, Precarious Shears 2, Biiig Hug 4), upgrade (Pomander 1), transform (New Leaf 1), transform and upgrade (Astrolabe 3), clone (Dolly's Mirror 1), store (Pael's Tooth 5, one comes back upgraded after each fight). A prompt takes what qualifies and ends when nothing else does. Eternal cards (Greed, Curse of the Bell) are never offered for removal or transform. Precarious Shears deals its 16 damage when its prompt closes. A transform result is a random card of the card's own pool (never the same card).
- **Card rewards:** Driftwood lets a combat card reward be rerolled once, into a fresh offer made the same way (`CardReward.Reroll`). Pael's Wing lets a card reward be sacrificed instead of taken; every 2nd gives a bag relic. A reward can show only 2 alternatives besides the cards (Skip counts as one). Lasting Candy adds a Power to every 2nd combat's offers.
- **Potion slots:** 3, plus Potion Belt 2, Phial Holster 1 and Alchemical Coffer 4, so up to 10. Sozu blocks every potion gain (rewards, shops, Petrified Toad's rock).
- **Left out** (`INERT_RELICS`: offered and held, but they do nothing, so a pick is never better than in the game). Each lacks one system:
  - Dowsing Rod (a quest card that turns into Abundance after 5 Unknown rooms) and Neow's Sacrifice (Ambergris; the sim adds only its Guilty curse, gone after 5 combats). The enchantment relics are modeled since plan 2026-11-28-enchantments (see "Enchantments").
  - Multi-option rests: Miniature Tent. Other characters' card pools: Kaleidoscope, Sea Glass. Free travel: Winged Boots. Extra turns: Pael's Eye. Pets: Pael's Legion. Map changes: Golden Compass. Wax relics: Toy Box.
- **Partly modeled:** Prismatic Gem gives its energy but not its extra card pools. Scroll Boxes takes a random one of its 2 bundles instead of asking. Orobas's "other character" draw is a placeholder (the draw is made, the character isn't used).
- **2026-11-20 patch rules** (from before `decompiled/` was updated to the 2026-11-20 build): Seal of Gold gives 3 gold per energy. Toasty Mittens is a turn-start prompt after the draw (exhaust a hand card of your choice, then +1 Strength). Unsettling Lamp: a target with Artifact doesn't count as the first debuff. Pendulum counts in `BeforeHandDraw` and adds its card in `ModifyHandDraw`. Lasting Candy's counter moves in `BeforeCombatRewardOffered`, after the reward set is populated, and the extra Power comes on odd counts (the 2nd, 4th ... card reward). Brightest Flame loses 2 Max HP; Relax gives 16 Block (18 upgraded).

## Enchantments

A card copy can hold one enchantment (`CardModel.Enchantment`, `Models.Enchantments/<Name>.cs`); the sim keeps it on the card object (`sim/cards.py`: `enchanted`, `enchantment`, `can_enchant`, `keywords`) and copies it into every combat copy. `CardCmd.Enchant` throws if `CanEnchant` is false: never Status, Curse or Quest cards, never an Unplayable deck card, and none of the 13 the sim models stack (`IsStackable` false), so an enchanted card can't take another. Damage and Block additions are additive card modifiers before Strength, Vulnerable, Dexterity and Frail; damage ones count only powered attack hits. `Enchantment.OnPlay` runs right after the card's own `OnPlay` (`CardModel.OnPlayWrapper`).

| Enchantment | Can enchant | Effect |
|---|---|---|
| Sharp (n) | Attacks | +n damage |
| Adroit (n) | any | on play, n Block |
| Momentum (n) | Attacks | + its ExtraDamage; each play adds n to it (this combat) |
| Royally Approved | Attacks, Skills | on enchant: Innate and Retain |
| Swift (n) | any | first play each combat: draw n (then Status Disabled) |
| Goopy | Defend-tagged | on enchant: Exhaust; Block + (amount - 1); each play adds 1 to the amount, on the deck card too |
| Clone (n) | any | nothing in combat; Pael's Growth's CLONE rest option adds a copy of every Clone deck card |
| Imbued | Skills | turn 1: moved to the bottom of the draw pile before the hand draw, then autoplayed when AutoPrePlay starts |
| Tezcatara's Ember | any | on enchant: cost 0 and Eternal; +3 damage |
| Sown (n) | any | first play each combat: n energy |
| Slither | playable, not X-cost | each draw into hand sets its cost this combat to `CombatEnergyCosts.NextInt(4)` |
| Nimble (n) | `GainsBlock` overrides (20 modeled cards) | +n Block |
| Glam | any | first play each combat plays it once more (`EnchantPlayCount`) |

**Relics:** Gnarled Hammer (up to 3 deck cards: Sharp 3), Kifuda (up to 3: Adroit 3), Punch Dagger (1: Momentum 5), Royal Stamp (1 of the shuffled enchantable cards: Royally Approved), Electric Shrymp (1: Imbued), Pael's Growth (1: Clone 4, plus the CLONE rest option) ask through `CardSelectCmd.FromDeckForEnchantment`; Pael's Claw (every Defend: Goopy 1) and Nutritious Soup (every Basic Strike: Tezcatara's Ember) enchant on obtain; Wing Charm puts Swift 1 on one random enchantable card of each card reward, and Silken Tress's next card reward is all Glam 1 (`TryModifyCardRewardOptionsLate`); Mystic Lighter adds 9 to an enchanted card's powered hits.

## The 2026-11-20 patch: cards, powers and encounters

What the 2026-11-20 build changed among the cards, powers and encounters the sim models (the full file-by-file triage, including what turned out cosmetic, is in `docs/superpowers/specs/2026-11-28-patch-resync-design.md`; relic, Neow and Ancient changes are under "Relics, Neow and Ancients"). Values are base / upgraded.

- **Numbers:** Colossus Block 4 / 7; Crimson Mantle 7 / 10; Demon Form Strength 3 / 4; Giant Rock 20 / 24; Howl from Beyond 18 / 24; Mangle 20 / 26 (Strength loss 10 / 15 as before); Pact's End 18 / 24; Rampage 10, Increase +5 / +10; Rend costs 1, 10 + 5 per debuff / 12 + 8; Setup Strike 7 damage + 3 Strength / 9 + 4; Taunt Block 6 / 7 (Vulnerable 1 / 2).
- **Expect a Fight** (rebuilt): cost 3; gain Block = 15 + 5 × max(0, Strength), upgraded 16 + 8 ×, as card Block (`CalculatedBlockVar`, Move: Dexterity and Frail apply). It no longer gains energy or applies NoEnergyGainPower.
- **Forgotten Ritual:** gains 3 / 4 energy unconditionally (no "a card was exhausted this turn" check).
- **Rarity:** Bloodletting, Cruelty and Salvo are Uncommon; Dominate and Splash are Rare; Taunt is Common.
- **RegenPower** heals in `BeforeSideTurnEndEarly` (inside `Hook.BeforeSideTurnEnd`, `CombatManager.cs:1559`), before the in-hand turn-end effects (Burn, Decay, Regret, ...); it used to heal in `AfterSideTurnEnd`, after them.
- **JugglingPower** clones the 3rd Attack of the turn in `BeforeCardPlayed`, so the clone is in hand while that Attack resolves (a third-Attack Fiend Fire exhausts its own clone); it used to be `AfterCardPlayed`.
- **Encounter tags** (used by `AddWithoutRepeatingTags` so similar fights don't follow each other): Slithering Strangler {Jaxfruit, Slimes} (had none), Snapping Jaxfruit {Mushroom, Jaxfruit} (was {Mushroom}).
- **Tough Egg** hatchlings roll `NextInt(19, 22 + 1)`: 22 is now reachable.

## File structure

### PCK contents

_TODO: Extract and document after running gdre_tools or similar_

### Save files

Located at `~/Library/Application Support/SlayTheSpire2/steam/<steam_id>/`

- `profile.save` / `profile.save.backup`
- `settings.save` / `settings.save.backup`
- Per-profile directory (e.g. `profile1/`)

### Logs

`~/Library/Application Support/SlayTheSpire2/logs/godot.log`

Useful log lines observed:
- AtlasManager loads: `card_atlas` (840 sprites), `relic_atlas` (336), `power_atlas` (268), `potion_atlas` (63), `intent_atlas` (310)
- ModelIdSerializationCache: 19 categories, 1597 entries, 57 epochs
- Save system: PrefsSave v2, ProfileSave v2, SerializableProgress v21, RunHistory v8, SerializableRun v14, SettingsSave v4
