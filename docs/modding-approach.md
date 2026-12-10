# Modding Approach

## Chosen strategy: .NET Harmony patching

Since STS2 ships with HarmonyLib and runs on .NET 9, we can write a C# mod DLL that patches game methods at runtime. This is the same technique used by BepInEx, SMAPI, and most .NET game modding frameworks.

## Goal: CommunicationMod for STS2

Build a mod that:
1. Hooks into game state (combat, cards, enemies, events, map)
2. Exposes state as JSON over a local WebSocket server
3. Accepts commands (play card, end turn, choose event option, etc.)
4. An external Python client connects and drives the game

## Built-in Mod Loading System

**STS2 has a complete, official mod loading system.** No need for BepInEx or startup hooks.

### How it works (`ModManager.Initialize()`)

1. **Mod directory scanning**: Looks for `.pck` files recursively in `<game_dir>/mods/`
2. **Steam Workshop**: Also loads subscribed Workshop items (app ID `2868840`)
3. **For each `.pck` file found**:
   - Checks if the player has agreed to mod loading (`PlayerAgreedToModLoading` in settings)
   - Checks if the mod is disabled in settings
   - Loads a companion DLL with the same name (e.g. `mymod.pck` + `mymod.dll`)
   - DLL is loaded via `AssemblyLoadContext.LoadFromAssemblyPath()`
   - Loads the PCK into Godot via `ProjectSettings.LoadResourcePack()`
   - Reads `res://mod_manifest.json` from the PCK
   - If the DLL has classes with `[ModInitializer("MethodName")]` attribute, calls those static methods
   - If NO `ModInitializerAttribute` found, falls back to `Harmony.PatchAll(assembly)` automatically
4. **Assembly resolution**: `HandleAssemblyResolveFailure()` automatically resolves references to `sts2` and `0Harmony` assemblies

### Mod Manifest Format (`mod_manifest.json`)

```json
{
  "pck_name": "mymod",
  "name": "My Mod Display Name",
  "author": "AuthorName",
  "description": "What the mod does",
  "version": "1.0.0"
}
```

### Key Classes

| Class | Purpose |
|---|---|
| `ModManager` | Static class, loads/manages all mods, fires `OnModDetected` event |
| `Mod` | Mod instance: `pckName`, `modSource`, `wasLoaded`, `manifest`, `assembly` |
| `ModManifest` | JSON-deserialized manifest with name, author, version, etc. |
| `ModInitializerAttribute` | `[ModInitializer("Init")]` on a class — specifies static init method to call |
| `ModHelper` | `AddModelToPool<TPoolType, TModelType>()` — lets mods add content to game pools |
| `ModSettings` | Per-mod enable/disable tracking in player settings |
| `ModSource` | Enum: `None`, `ModsDirectory`, `SteamWorkshop` |
| `DisabledMod` | Serializable record of disabled mod name + source |

### Loading Approaches for Our Mod

The simplest approach:
1. Create `mymod.pck` (can be minimal/empty Godot PCK with just `mod_manifest.json`)
2. Create `mymod.dll` (our C# mod assembly referencing `sts2.dll` and `0Harmony.dll`)
3. Place both in `<game_dir>/mods/`
4. Either use `[ModInitializer]` for custom init, or let Harmony auto-patch

The game will auto-resolve references to `sts2` and `0Harmony`, so our DLL only needs to reference those.

### Mod Console Commands

The `DevConsole` constructor includes: `ReflectionHelper.GetSubtypesInMods<AbstractConsoleCmd>()` — meaning **mods can register their own console commands** by simply subclassing `AbstractConsoleCmd` in their assembly.

### Command Line Args

- `--nomods` — skips mod initialization entirely

## Loading mechanism (RESOLVED)

Use the built-in mod system. No external tools needed.

- [x] Built-in mod system via `<game_dir>/mods/` directory (PCK + DLL)
- [ ] ~~`DOTNET_STARTUP_HOOKS` environment variable~~ (not needed)
- [ ] ~~BepInEx for Godot/.NET~~ (not needed)
- [ ] ~~Patching sts2.runtimeconfig.json~~ (not needed)
- [ ] ~~GDExtension that bootstraps C# code~~ (not needed)
- [ ] ~~Modifying the game's entry point~~ (not needed)

## Harmony patching basics

```csharp
// Prefix: runs before the original method
[HarmonyPatch(typeof(SomeGameClass), "SomeMethod")]
class MyPatch {
    static void Prefix(SomeGameClass __instance) {
        // read state from __instance
    }

    static void Postfix(ref ReturnType __result) {
        // modify return value or react to method completion
    }
}
```

## Alternative tools explored

See `docs/research.md` for full analysis. Summary:
- Frida: good for prototyping, can attach to running game
- Godot remote debugger: possible but protocol is undocumented
- PCK modding: game logic is in C# not GDScript, so limited value
- OS-level input: fallback only, no state reading
- Screenshots: last resort

## Dev Console Commands

The game has 39 built-in console commands. Most are debug-only (not available in release builds) but `open`, `cloud`, `log`, and `getlogs` are available in release. The `DevConsole` constructor also loads subtypes from mods, so **our mod can add custom commands**.

### Command Reference

| Command | Args | Description | Networked | Debug-Only |
|---|---|---|---|---|
| `achievement` | `<unlock\|revoke\|check> [id]` | Unlock/revoke achievements | No | Yes |
| `act` | `<int\|string>` | Jump to act by index or replace current act | Yes | Yes |
| `afflict` | `<id> [amount] [hand-index]` | Apply affliction to hand card | Yes | Yes |
| `ancient` | `<id> <choice>` | Open ancient event with forced choice | Yes | Yes |
| `art` | `<type>` | List content missing art (affliction/card/enchantment/power/relic) | No | Yes |
| `block` | `<amount> [target-index]` | Give block to creature (0=player) | Yes | Yes |
| `card` | `<card-id> [pile]` | Spawn card into pile (hand default). SCREAMING_SNAKE_CASE | Yes | Yes |
| `cloud` | `delete` | Delete all Steam cloud saves | No | No |
| `damage` | `<amount> [target-index]` | Damage enemies or specific creature | Yes | Yes |
| `die` | | Kill the player | Yes | Yes |
| `draw` | `[count]` | Draw cards (default 1) | Yes | Yes |
| `dump` | | Dump Model ID database to logs | No | Yes |
| `enchant` | `<id> [amount] [hand-index]` | Enchant a hand card | Yes | Yes |
| `energy` | `<amount>` | Add energy to player | Yes | Yes |
| `event` | `<id>` | Jump to specific event | Yes | Yes |
| `fight` | `<id>` | Jump to specific encounter | Yes | Yes |
| `getlogs` | `[name]` | Zip logs and open directory | No | No |
| `godmode` | | Toggle invincibility (9999 Strength/Buffer/Regen) | Yes | Yes |
| `gold` | `<amount>` | Add/remove gold | Yes | Yes |
| `heal` | `<amount> [index]` | Heal player or ally | Yes | Yes |
| `instant` | | Toggle instant animation mode | No | Yes |
| `kill` | `[index\|all]` | Kill enemies | Yes | Yes |
| `leaderboard` | `[upload\|random] ...` | Manipulate leaderboard scores | No | Yes |
| `log` | `[type] <level>` | Set log level for log types | No | No |
| `log-history` | | Save command history to file | No | Yes |
| `multiplayer` | `[test]` | Open multiplayer menu or test scene | No | Yes |
| `open` | `logs\|saves\|root\|build-logs\|loc-override` | Open directory in file manager | No | No |
| `potion` | `<id>` | Add potion to belt. SCREAMING_SNAKE_CASE | Yes | Yes |
| `power` | `<id> <amount> <target-index>` | Apply power to creature | Yes | Yes |
| `relic` | `[add\|remove] <id>` | Add or remove relic | Yes | Yes |
| `remove_card` | `<id> [pile]` | Remove card from hand or deck | Yes | Yes |
| `room` | `<RoomType>` | Jump to room type | Yes | Yes |
| `sentry` | `<test\|message\|exception\|crash\|status>` | Test Sentry error reporting | No | Yes |
| `stars` | `<amount>` | Add stars (in combat) | Yes | Yes |
| `trailer` | | Toggle trailer mode (show/hide UI via hotkeys) | No | Yes |
| `travel` | | Toggle free map travel | Yes | Yes |
| `unlock` | `<cards\|potions\|relics\|monsters\|events\|epochs\|ascensions\|all>` | Mark content as discovered | No | Yes |
| `upgrade` | `[hand-index]` | Upgrade card in hand | Yes | Yes |
| `win` | | Win current combat (kill all enemies) | Yes | Yes |

### Key APIs Used by Console Commands

These show what programmatic operations the game supports:
- `ModelDb.AllCards`, `AllRelics`, `AllPotions`, `AllEncounters`, `AllEvents`, `AllAncients`, `AllPowers`, `Monsters`, `Acts`, `AllCharacters` — access to all game content
- `RunManager.Instance.EnterRoomDebug(roomType)`, `EnterRoom(room)`, `EnterAct(index)` — room/act navigation
- `CombatManager.Instance.DebugOnlyGetState()` — combat state access
- `CombatManager.Instance.CheckWinCondition()` — trigger win check
- `PileType.Hand.GetPile(player).Cards` — hand inspection
- `CardCmd.Upgrade(card)`, `CardCmd.Enchant(enchantment, card, amount)`, `CardCmd.Afflict(affliction, card, amount)` — card manipulation
- `CreatureCmd.Kill(creature)`, `CreatureCmd.Heal(creature, amount)`, `CreatureCmd.Damage(...)`, `CreatureCmd.GainBlock(...)` — creature manipulation
- `PlayerCmd.GainGold(amount, player)`, `PlayerCmd.GainEnergy(amount, player)`, `PlayerCmd.GainStars(amount, player)` — player resource manipulation
- `PotionCmd.TryToProcure(potion, player)` — add potions
- `RelicCmd.Obtain(relic, player)`, `RelicCmd.Remove(relic)` — relic manipulation
- `CardPileCmd.Add(card, pile)`, `CardPileCmd.Draw(context, count, player)`, `CardPileCmd.RemoveFromCombat(card)`, `CardPileCmd.RemoveFromDeck(card)` — card pile manipulation
- `PowerCmd.Apply(power, creature, amount)`, `PowerCmd.ModifyAmount(power, amount)`, `PowerCmd.Remove<T>(creature)` — power manipulation
- `SaveManager.Instance.PrefsSave.FastMode = FastModeType.Instant` — animation speed control

## Hooks System

The `Hook` static class (`MegaCrit.Sts2.Core.Hooks`) dispatches 60+ game events to all `AbstractModel` instances that are registered as "hook listeners" in the current run/combat state. These are **not modding hooks in the Harmony sense** — they are the game's internal event system used by relics, powers, and cards to react to game events.

### How Hooks Work

Each hook method:
1. Iterates `runState.IterateHookListeners(combatState)` or `combatState.IterateHookListeners()`
2. For each `AbstractModel` listener, calls the corresponding virtual method
3. Calls `model.InvokeExecutionFinished()` after each listener

The listeners are `AbstractModel` subclasses (relics, powers, cards, etc.) that override the virtual hook methods. They are **not extensible through a subscribe/unsubscribe API** — the iteration order comes from the game's internal model registration.

### Hook Categories

**Combat Flow**: `BeforeCombatStart`/Late, `AfterCombatEnd`, `AfterCombatVictory`/Early, `BeforePlayPhaseStart`, `AfterPlayerTurnStart`/Early/Late, `BeforeSideTurnStart`, `AfterSideTurnStart`, `BeforeTurnEnd`/VeryEarly/Late, `AfterTakingExtraTurn`

**Cards**: `BeforeCardPlayed`, `AfterCardPlayed`/Late, `BeforeCardAutoPlayed`, `AfterCardDrawn`/Early, `AfterCardDiscarded`, `AfterCardExhausted`, `AfterCardRetained`, `AfterCardChangedPiles`/Late, `AfterCardEnteredCombat`, `AfterCardGeneratedForCombat`, `BeforeCardRemoved`

**Damage/Block**: `BeforeAttack`, `AfterAttack`, `BeforeDamageReceived`, `AfterDamageReceived`/Late, `AfterDamageGiven`, `BeforeBlockGained`, `AfterBlockGained`, `AfterBlockBroken`, `AfterBlockCleared`

**Creatures**: `AfterCreatureAddedToCombat`, `AfterCurrentHpChanged`, `BeforeDeath`, `AfterDeath`, `AfterDiedToDoom`

**Powers**: `BeforePowerAmountChanged`, `AfterPowerAmountChanged`

**Resources**: `AfterEnergyReset`/Late, `AfterEnergySpent`, `AfterGoldGained`, `AfterStarsGained`, `AfterStarsSpent`, `AfterForge`

**Cards/Hand**: `BeforeHandDraw`/Late, `AfterHandEmptied`, `AfterShuffle`, `BeforeFlush`/Late

**Orbs**: `AfterOrbChanneled`, `AfterOrbEvoked`

**Potions**: `AfterPotionDiscarded`, `AfterPotionProcured`, `BeforePotionUsed`, `AfterPotionUsed`

**Map/Run**: `AfterActEntered`, `BeforeRoomEntered`, `AfterRoomEntered`, `AfterMapGenerated`, `AfterItemPurchased`, `BeforeRewardsOffered`, `AfterRewardTaken`, `AfterRestSiteHeal`, `AfterRestSiteSmith`

**Modifiers**: `AfterModifyingBlockAmount`, `AfterModifyingCardPlayCount`, `AfterModifyingCardRewardOptions`, `AfterModifyingDamageAmount`, `AfterModifyingHandDraw`, `AfterModifyingOrbPassiveTriggerCount`, `AfterModifyingPowerAmountGiven`/Received, `AfterModifyingRewards`, `AfterModifyingHpLostBeforeOsty`, `AfterModifyingHpLostAfterOsty`

**Prevention**: `AfterPreventingBlockClear`, `AfterPreventingDeath`, `AfterPreventingDraw`

**Other**: `AfterSummon`, `AfterOstyRevived`

### Modding Relevance

While we cannot directly add hook listeners through this system (they require being registered `AbstractModel` instances in the game state), we can:
1. **Harmony-patch the `Hook` methods** to intercept any game event
2. **Harmony-patch `AbstractModel` virtual methods** to add behavior to existing game objects
3. Use the hooks as a reference for what events the game fires and when

### ModifyDamageHookType

Flags enum: `None=0`, `Additive=2`, `Multiplicative=4`, `All=6`

## Mod API Summary

The game provides these extension points for mods:
1. **PCK + DLL loading** — drop files in `mods/` directory
2. **`[ModInitializer]` attribute** — custom initialization entry point
3. **Auto Harmony patching** — fallback if no initializer found
4. **`ModHelper.AddModelToPool()`** — add custom cards/relics/etc. to game pools
5. **Custom console commands** — subclass `AbstractConsoleCmd` in mod assembly
6. **Modded localization tables** — place in `res://<pck_name>/localization/<lang>/<file>`
7. **`ModManager.OnMetricsUpload`** — hook into run metrics

## Debug Features

- **`STS2_DEV_SKIP`** env var: enables `DebugSettings.DevSkip`
- **Debug hotkeys**: hide/show individual UI elements (combat UI, hand, HP bars, intents, etc.), speed controls, unlock characters
- **`shouldAllowDebugCommands`**: flag in `DevConsole` constructor controls whether debug-only commands are available
- **`FastModeType.Instant`**: skip all animations

## Progress log

### 2026-03-16: First mod build + PCK format debugging

**DLL loading: WORKS.** The game finds our PCK in `Contents/MacOS/mods/`, loads `AutoSpire.dll` via `AssemblyLoadContext`, and the assembly loads without errors. The `[ModInitializer("Initialize")]` attribute is properly detected.

**PCK manifest loading: NOT WORKING YET.** `ProjectSettings.LoadResourcePack()` returns true (no error), but `ResourceLoader.Exists("res://mod_manifest.json")` returns false. Our hand-rolled PCK writer has a format issue.

#### What we tried:
- **v2 PCK, absolute offsets (files_base=0)**: DLL loads, PCK loads, but manifest not found
- **v3 PCK (matching game's format)**: Crashes the engine with `Unreferenced static string` errors — do NOT use v3
- **v2 PCK, relative offsets (files_base=data_offset, file offset=0)**: Deployed, not yet tested

#### PCK format notes (Godot 4 pack v2):
- Magic: `GDPC`, version: `2`, engine: `4.5.1`
- `files_base_offset` field at header offset 0x18 (int64): when loading, Godot adds this to each file's offset
- Per-file entry has: path_len(4) + path(padded) + offset(8) + size(8) + md5(16) + flags(4)
- The flags(4) per-file field is v2-only — v1 doesn't have it

#### Next steps:
- [ ] Test the relative-offset PCK (files_base=164, file offset=0)
- [ ] If still failing: install Godot editor to create PCK properly, or find a working community PCK tool
- [ ] Alternative: skip PCK entirely — Harmony-patch `ModManager.TryLoadModFromPck` to bypass manifest check

#### Mod architecture (ready once PCK loads):
- HTTP server on `localhost:31452` (background thread)
- `GET /ping` — health check
- `GET /state` — full game state JSON (run + combat + player)
- `GET /combat` — combat-specific state
- `POST /act` — send commands (play_card, end_turn, use_potion)
- Uses `RunManager.Instance.DebugOnlyGetState()` and `CombatManager.Instance.DebugOnlyGetState()` for state
- Uses `CardCmd.AutoPlay()`, `PlayerCmd.EndTurn()`, `PotionModel.EnqueueManualUse()` for commands

### 2026-09-15: Game updated since last session — mod loading rewritten, working again

The game patched since the 2026-03-16 session. Two breaking changes found by re-decompiling `sts2.dll` (see `decompiled/`, gitignored, regenerate with the ilspycmd command below):

**1. Mod discovery no longer uses PCK scanning at all.** `ModManager.Initialize()` now scans `mods/` for `*.json` manifest files directly (not `*.pck`). The new manifest schema uses `id` (not `pck_name`), and adds explicit `has_pck` / `has_dll` booleans — so a DLL-only mod with `has_pck: false` needs **no PCK file whatsoever**. This makes the whole `ModBootstrap`/Harmony-patch-the-loader workaround (and the Godot PCK-export step in `build.sh`) unnecessary. Deleted both. Current layout: `mods/AutoSpire/manifest.json` + `mods/AutoSpire/AutoSpire.dll`, loaded via the normal `[ModInitializer]` path.

**2. `CombatManager.IsPlayPhase` was removed.** Turn phase is now tracked per-player via `player.PlayerCombatState.Phase` (`PlayerTurnPhase` enum: `None, Start, AutoPrePlay, Play, AutoPostPlay, End`), presumably for multiplayer support. Fixed by replacing all `CombatManager.Instance.IsPlayPhase` checks with a local `IsPlayPhase(Player? player) => player?.PlayerCombatState?.Phase == PlayerTurnPhase.Play` helper.

**3. New gotcha: `DevConsole`'s constructor throws if called too early.** It calls `ReflectionHelper.GetSubtypesInMods<T>()`, which throws `InvalidOperationException` if `ModManager` hasn't finished its own `Initialize()` yet. Our mod's `[ModInitializer]`-attributed `Initialize()` runs *synchronously from inside* `ModManager.Initialize()`, so constructing `DevConsole` there fails silently (caught, logged, but it aborted the whole init — including starting the HTTP listener). Fixed by constructing `_console` lazily on first `/exec` call instead (still marshaled onto the Godot main thread via `CallDeferred`, since `DevConsole` likely touches the scene tree).

### 2026-09-16: Fast custom simulator (`agent/sim/`) built and validated against the live game

Ported Ironclad's starter deck (Strike/Defend/Bash), VulnerablePower, StrengthPower, and Nibbit's move state machine directly from decompiled source (see `agent/sim/engine.py` docstring for the exact file-by-file mapping) into a pure-Python `SimCombat`/`SimClient`. `SimClient` duck-types `AutoSpireClient`'s interface exactly, so `STS2CombatEnv(client=SimClient())` works with **zero changes to `env.py`**. Throughput: ~26,000 steps/sec vs. the live game's ~1-5 steps/sec — a 5,000x+ speedup, and no restart-automation machinery needed since there's no engine to backlog.

Validated with `agent/sim/validate.py`: same scripted policy run against both backends. Nibbit's starting HP and hand-shuffle order are randomized in both with no shared seed control via the mod, so this doesn't diff exact HP numbers — it diffs the mechanics. All matched exactly: Strike -6, Defend +5 block, Bash -8 (+2 Vulnerable applied after, not before, matching `Bash.cs`'s command order), BUTT_MOVE -12, SLICE_MOVE -6 with Nibbit gaining +5 block, Hiss granting Nibbit +2 Strength (confirmed: a later BUTT_MOVE dealt 14, not 12, after a Hiss). Move cycle order (BUTT→SLICE→HISS→repeat) matched in both.

One real timing quirk found, not a mechanics bug: in the live trace, Bash's damage showed up one `/combat` poll *later* than in the sim (energy dropped immediately, but `enemy.hp` lagged by one log entry). Bash's `OnPlay` does a `DamageCmd.Attack` *and* a separate deferred `PowerCmd.Apply<VulnerablePower>` (see `Bash.cs`); Strike only does the former. `env.py`'s post-action poll loop (`step()`) exits as soon as `isPlayPhase` is true again — which it already was, since playing a card doesn't change phase — so it can return before a multi-part card's second effect has fully resolved. Net effect: reward attribution for a card like Bash can occasionally land one step later than the action that caused it, not lost — `prev_enemy_hp`/`enemy_hp` are read fresh each `step()`, so a delayed HP change is still captured, just attributed to whichever action comes next. Not worth fixing for this scope (starter deck only has one multi-effect card), but worth knowing if combat rotation expands to cards with more deferred sub-effects.

All four HTTP endpoints (`/ping`, `/state`, `/combat`, `/exec`) verified working end-to-end against a live run: state reads (deck/hand/enemy intent with real damage numbers), `exec play <idx> <targetId>` (energy spent, damage dealt), `exec end` (enemy turn resolves, HP changes correctly), and `exec instant` (toggles `FastModeType.Instant`, the animation-skip mode — this is our SuperFastMode-equivalent for training throughput).

Redecompile command (needed dotnet runtime 8.0 installed alongside the 9.0 SDK, since `ilspycmd` 9.1.0 targets net8.0):
```bash
.dotnet-tools/ilspycmd "$HOME/Library/Application Support/Steam/steamapps/common/Slay the Spire 2/SlayTheSpire2.app/Contents/Resources/data_sts2_macos_arm64/sts2.dll" -p -o ./decompiled/
```

### 2026-10-09: State reads moved to the main thread (fixes a wedged combat turn loop)

During a live eval, a fight froze mid-combat (`inCombat=true`, `isPlayPhase=false`, permanently). `godot.log` showed SmartFormat errors on the main thread — `InvalidOperationException: Collection was modified` in `SmartFormatter.Format`, then `ArgumentOutOfRangeException` in `SmartFormat.Core.Parsing.Selector.get_Operator` from `CardPileCmd.Draw` → `NCard.UpdateVisuals` — which faulted `CombatManager.SetupPlayerTurn` so the player turn never started. Cause: `/state` and `/combat` ran on the HttpListener's thread-pool thread, and `SerializeCard` reads `card.Title`, which goes through `LocManager.SmartFormat`; SmartFormat's shared parser state is not thread-safe. Fix: `OnMainThread()` in `AutoSpireMod.cs` marshals both reads via `CallDeferred`, same as all commands. Rule: **nothing in the mod touches game objects off the main thread, reads included.** `env.step()` now also aborts an episode if the turn never comes back to the player within 8s, instead of silently continuing.

Second bug found the same day: `/exec play|end` only *enqueues* the action (via `ActionQueueSynchronizer.RequestEnqueue` on the main thread) and returns, so `env.step()`'s first `/combat` poll often saw the pre-action state with `isPlayPhase=true` and handed the policy a stale observation — it then repeated the action, which the game silently dropped. Symptom: every `exec:` line doubled in `godot.log`, live episodes ~2x longer than sim (23.6 vs 12.5 steps), and two wins misreported as non-wins. Fix: `/combat` now includes `actionsIdle` (`ActionQueueSet.IsEmpty && !ActionExecutor.IsRunning`), and `env.py`'s `_ready()` waits for it. After the fix, live matched sim: 20/20 wins, 12.9 steps/ep, 196 play commands = 196 cards played, 62 end-turns = 62 enemy moves, 0 errors.

### 2026-10-09: Sim extended to all Act 1 weak encounters

`agent/sim/engine.py` now models NIBBITS_WEAK, SLIMES_WEAK, SHRINKER_BEETLE_WEAK and FUZZY_WURM_CRAWLER_WEAK (all seven monsters, ascension 0), with monsters as data (`MONSTERS`) and move selection ported from `RandomBranchState.GetStateWeight` (CannotRepeat / CanRepeatXTimes). New mechanics: multiple enemies, Shrink (player attacks ×0.7), the Slimed status card (1 energy, draw 1, Exhaust). Live-game facts learned while validating:
- **Dead enemies are removed from `/combat`'s `enemies` list** (combatIds of the survivors stay stable) — the sim matches this so observation slots line up.
- **Power `id`s are not the bare names** — match powers by `name` (`VulnerablePower`, `StrengthPower`, `ShrinkPower`).
- **Damage rounding**: modifiers multiply as decimals (`Hook.ModifyDamage`), HP loss is truncated (`Creature.LoseHpInternal`) — equivalent to flooring before block for integer block.
- **Enemy turns with a Slimed card preview can take >8s** with the window backgrounded — `env.step()` now waits up to 20s.

`agent/sim/validate.py` is now a one-step check: load each live "before" state into the sim, apply the same action, diff against the live "after" (everything except post-draw hand contents; random enemy moves checked for legality). Result: 127 steps over 12 live fights (3 per encounter, all 4 slime variants seen), 0 mismatches. `python -m sim.test_engine` covers the rules that are easy to get subtly wrong (rounding, repeat limits, Slimed).

Initially enemy-targeted cards always hit the first living enemy (the mod's auto-target), so the agent couldn't focus a specific slime — fixed by target selection, below.

Training switched to sb3-contrib `MaskablePPO` with `env.action_masks()` (playable hand cards + end turn): the unmasked policy won 19/20 live fights, and the miss was a SLIMES_WEAK fight where it chose the same unplayable card 58 times until truncation. The masked model (`ppo_sts2_sim_weak_final`, 500k sim steps over all four weak encounters) went 100% in sim on each encounter (1,000 episodes each) and **20/20 live** (mean 12.1 steps, 0 invalid actions, 0 errors in `godot.log`). The direct binary launch in `full_restart` needs the Steam client running — otherwise Steamworks init fails with "Could not determine Steam client install directory" and the game shows an error popup instead of the menu.

### 2026-10-09: Target selection

The mod's `play <idx> <targetId>` already took an optional target; the env now uses it. Action space is `Discrete(MAX_HAND * MAX_ENEMIES + 1)` = 31: card `a // 3` at enemy slot `a % 3`, where the slot indexes the living-enemy list (stable within a step, since dead enemies are dropped) and is sent as that enemy's `combatId`. `action_masks()` opens every living slot for `AnyEnemy` cards and only slot 0 for the rest, so there are no duplicate actions. Enemy features gained absolute HP and Vulnerable (7 per enemy), since "which one dies first" is not visible from the HP fraction alone. `sim.validate` now plays random targets: 41 live slime steps hitting combatIds 1/2/3, 0 mismatches. Retrained 1M sim steps: 100% sim win rate on every weak encounter, **20/20 live** (mean 10.0 steps vs 12.1 untargeted, 0 invalid, 0 errors). In SLIMES_WEAK it learned to ignore the medium slime and kill both smalls first, usually the Twig Slime S (attacks every turn) — the old auto-target hit the medium second.

### 2026-10-09: Sim extended to Act 1 normal encounters

Added NIBBITS_NORMAL, SLIMES_NORMAL (4 slimes, so `MAX_ENEMIES` = 4), OVERGROWTH_CRAWLERS, MAWLER_NORMAL, FLYCONID_NORMAL and RUBY_RAIDERS_NORMAL (3 distinct of 5 raiders) — 10 Act 1 encounters total (the other 6 normals were added 2026-10-15, below); `--encounters weak|normal|act1` selects groups. Game rules learned from source and confirmed live:
- **Shrink is removed when its applier dies** (`ShrinkPower.AfterDeath`) — killing the Shrinker Beetle first in OVERGROWTH_CRAWLERS restores full attack damage.
- **A debuff newly applied to the player skips its next tick** (`PowerCmd.Apply` sets `SkipNextDurationTick` for player-side debuffs; stacking onto an existing one doesn't). Vulnerable and Frail both tick at the end of the *enemy* turn, so a fresh Vulnerable 3 lasts 3 full player turns.
- **`AddBranch(state, int, MoveRepeatType)` takes a cooldown, not a weight** (Flyconid's 3 and 2), and `UseOnlyOnce` zeroes a move once it's in the log (Mawler's Roar).
- **When every branch weight is 0, `GetNextState` returns the first branch** (`NextFloat(0)` = 0 satisfies `num <= 0` immediately). Flyconid hits this after Vulnerable → Frail → Smash.
- Nibbit's opener depends on its slot: alone → BUTT, NibbitsNormal front → SLICE, back → HISS.
- Live intent damage includes the player's Vulnerable (×1.5 per hit, floored).

The observation gained player Shrink/Vulnerable/Frail. `sim.validate` now also checks player debuffs and intent damage (when sim and live picked the same move): 356 live steps over all 10 encounters, 0 mismatches.

**Bug found: deaths were scored as wins** (in `env.py` since the first version). Once combat ends `/combat` returns only `{"inCombat": false}`, and the env decided the outcome from the last in-combat snapshot — which predates the killing blow, so the player always still had HP. Deaths got +5 instead of −5, in training and in sim evals (live evals were unaffected in practice: they were cross-checked against `godot.log`'s "has won against" lines). Fix: on termination the env reads the player's final HP from `/state`, which still carries the player after combat (confirmed live: HP 0, `won=False`). Re-scored, the model trained under the bug was really 91.6% on OVERGROWTH_CRAWLERS and 99.8% on RUBY_RAIDERS_NORMAL, not 100%.

Act 1 model (`ppo_sts2_sim_act1_final`, 3M sim steps over all 10 encounters), sim, 500 fights each — win rate / HP lost per fight (of 80):

| Encounter | Win | HP lost | | Encounter | Win | HP lost |
|---|---|---|---|---|---|---|
| NIBBITS_WEAK | 100% | 12.3 | | SLIMES_NORMAL | 100% | 44.1 |
| SLIMES_WEAK | 100% | 12.1 | | OVERGROWTH_CRAWLERS | 94.6% | 69.0 |
| SHRINKER_BEETLE_WEAK | 100% | 8.0 | | MAWLER_NORMAL | 100% | 27.2 |
| FUZZY_WURM_CRAWLER_WEAK | 100% | 7.4 | | FLYCONID_NORMAL | 100% | 32.7 |
| NIBBITS_NORMAL | 100% | 34.3 | | RUBY_RAIDERS_NORMAL | 100% | 46.6 |

Win rate is saturated except OVERGROWTH_CRAWLERS; HP lost is the number to push down, since in a real run HP carries between fights (`evaluate.py` now reports it).

Live, 24 fights over the 6 normal encounters (2–8 of each, sampled): **24/24 wins**, mean 34.2 HP lost (the sim predicts ~38 for that mix), 19.8 steps/fight, 0 invalid actions, 0 errors in `godot.log`.

### 2026-10-14: Closing the OVERGROWTH_CRAWLERS gap (v2 model)

The v1 model always killed the Fuzzy Wurm Crawler first and won 94.6% of OVERGROWTH_CRAWLERS fights at ~69 HP lost; all failures were real deaths (none hit `MAX_STEPS`). A scripted greedy policy did far worse either way (Beetle-first 56%, Wurm-first 15%), so the agent wasn't missing an obvious line — but its observation was missing what this fight turns on: the Wurm's stacking Strength is only visible through attack intents (invisible while it Inhales), monster identity (who applies Shrink) could only be guessed from HP, and there was nothing about the draw pile. Added: enemy Strength, a monster-identity one-hot over the sim's `MONSTERS`, per-card draw/discard pile counts, and the round number (`OBS_DIM` 164). `train.py --n-envs 8` runs parallel sim envs (`SubprocVecEnv`, ~5.5k steps/s); trained 10M steps.

v2 (`ppo_sts2_sim_act1_v2_final`), sim, 1,000 fights each — win rate / HP lost (v1 HP lost in parentheses):

| Encounter | Win | HP lost | | Encounter | Win | HP lost |
|---|---|---|---|---|---|---|
| NIBBITS_WEAK | 100% | 11.8 (12.3) | | SLIMES_NORMAL | 100% | **27.3** (44.1) |
| SLIMES_WEAK | 100% | 10.8 (12.1) | | OVERGROWTH_CRAWLERS | **100%** | **39.0** (69.0) |
| SHRINKER_BEETLE_WEAK | 100% | 6.9 (8.0) | | MAWLER_NORMAL | 100% | 26.5 (27.2) |
| FUZZY_WURM_CRAWLER_WEAK | 100% | 7.5 (7.4) | | FLYCONID_NORMAL | 100% | 33.5 (32.7) |
| NIBBITS_NORMAL | 100% | 39.9 (34.3) | | RUBY_RAIDERS_NORMAL | 100% | 43.0 (46.6) |

It flipped strategy: it now kills the Shrinker Beetle first in every OVERGROWTH_CRAWLERS fight (500/500), removing Shrink, instead of racing the Wurm. NIBBITS_NORMAL got slightly worse (34.3 → 39.9). Live: **10/10 OVERGROWTH_CRAWLERS** (mean 32.9 HP lost vs v1's ~69 in sim) and **20/20 over all 10 Act 1 encounters** (21.6 HP lost, 0 invalid actions); every win confirmed in `godot.log`, 0 errors.

### 2026-10-15: Sim covers all 16 Act 1 weak + normal encounters

Added INKLETS_NORMAL, CUBEX_CONSTRUCT_NORMAL, VINE_SHAMBLER_NORMAL, FOGMOG_NORMAL, SNAPPING_JAXFRUIT_NORMAL and SLITHERING_STRANGLER_NORMAL. Still not modeled: elites and bosses. Game rules learned from source and confirmed live:
- **Slippery** (Inklets, 1 stack): the next HP loss of ≥1 after block is capped at 1, then the stack is spent (`ModifyHpLostAfterOsty` + `AfterDamageReceived`).
- **Artifact** (Cubex, 1): negates the next debuff applied to it — Bash's Vulnerable — and spends a charge. Cubex also starts with 13 block (`AfterAddedToRoom`), which clears at the start of its first turn.
- **Tangled** (Vine Shambler): Attack cards cost +amount; removed at the end of the player's next turn. `/combat`'s card `cost` already includes it (`EnergyCost.GetWithModifiers`).
- **Constrict** (Slithering Strangler, +3 per use, stacks): damage at the end of the *player's* turn. It's `ValueProp.Unpowered`, not `Unblockable`, so block absorbs it and Vulnerable doesn't apply. Removed when the Strangler dies.
- **Summons and illusions** (Fogmog): `ILLUSION_MOVE` adds an Eye With Teeth. Creatures are ordered by encounter slot and `FogmogNormal.Slots` = `["illusion", "fogmog"]`, so the Eye goes **in front** of Fogmog in `/combat` and acts first. `ExecuteEnemyTurn` iterates a snapshot, so a summon first acts the turn after. The Eye has IllusionPower + MinionPower: when killed it **stays in `/combat`'s enemy list with `isAlive=false`** (the one exception to "dead enemies are removed"), loses its debuffs, and on its next turn performs `REVIVE_MOVE` (heal to full) then resumes `DISTRACT_MOVE` (3 Dazed into the discard pile). Combat ends when no *primary* enemy is alive (`CombatManager.IsEnding`), so killing Fogmog wins with the Eye alive.
- **Dazed**: Unplayable (cost −1), Ethereal (exhausted if still in hand at end of turn).
- Weighted branches exist: Fogmog's `SWIPE_RANDOM` 0.4 / `HEADBUTT` 0.6. `CanRepeatForever` (Strangler) never zeroes a weight. Inklet builds an `INIT_RAND` it never uses: the opener is JAB, or WHIRLWIND for the middle Inklet.

Env: action slots and observations now index *living* enemies only (`env._living()`), since a dead illusion can't be targeted. The observation gained player Tangled/Constrict and enemy Artifact/Slippery. `sim.validate` now pairs enemies by list position (summons shift ids) and checks Dazed counts, attack costs (when hands match), Tangled/Constrict/Artifact/Slippery and the enemy list itself. Result: 173 + 160 + the Inklets/Cubex/Vine runs, 0 mismatches. The Eye revived 12 times in those fights (`godot.log`: "EYE_WITH_TEETH performing move REVIVE_MOVE").

v3 (`ppo_sts2_sim_act1_v3_final`, 15M steps over all 16, 64×64 net): 100% in sim on all 6 new encounters (HP lost 24–39) and **18/18 live** on them (24.3 HP lost, 0 errors). But it regressed on two old ones vs v2 — OVERGROWTH_CRAWLERS 99.1% / 63.9 HP lost (back to killing the Wurm first) and SLIMES_NORMAL 42.8 HP lost — so v4 retrains with a 256×256 net (`train.py --net 256 256`).

v4 (`ppo_sts2_sim_act1_v4_final`, 20M steps, 256×256): the bigger net fixed the regressions — capacity, not the 16-encounter mix, was the problem (the 11.7M checkpoint already had them fixed). Sim, 1,000 fights each — all **100%**, HP lost per fight:

| Encounter | HP lost | | Encounter | HP lost |
|---|---|---|---|---|
| NIBBITS_WEAK | 6.3 | | RUBY_RAIDERS_NORMAL | 36.6 |
| SLIMES_WEAK | 8.2 | | INKLETS_NORMAL | 20.9 |
| SHRINKER_BEETLE_WEAK | 7.6 | | CUBEX_CONSTRUCT_NORMAL | 37.7 |
| FUZZY_WURM_CRAWLER_WEAK | 7.0 | | VINE_SHAMBLER_NORMAL | 33.4 |
| NIBBITS_NORMAL | 31.4 | | FOGMOG_NORMAL | 23.7 |
| SLIMES_NORMAL | 22.8 | | SNAPPING_JAXFRUIT_NORMAL | 34.8 |
| OVERGROWTH_CRAWLERS | 38.3 | | SLITHERING_STRANGLER_NORMAL | 29.9 |
| MAWLER_NORMAL | 25.0 | | FLYCONID_NORMAL | 28.2 |

Live, 32 fights sampled across all 16 (13 encounters came up): **32/32 wins**, 16.8 HP lost, 0 invalid actions, 0 errors in `godot.log`. Training took ~5h wall-clock on battery with a sleep in the middle; the 256×256 update step (main process) is the bottleneck, not the sim workers.

### 2026-10-16: Decks beyond the starter cards (Ironclad Commons)

The sim now models 18 of the 20 Ironclad Commons (`sim/cards.py`): Anger, Blood Wall, Bloodletting, Body Slam, Breakthrough, Cinder, Havoc, Iron Wave, Molten Fist, Perfected Strike, Pommel Strike, Setup Strike, Shrug It Off, Sword Boomerang, Thunderclap, Tremble, True Grit, Twin Strike. Unupgraded only. **Armaments and Headbutt are left out**: they open a card-choice prompt (`CardSelectCmd`) that the mod had no command to answer at the time. (Headbutt joined the sim on 2026-11-05 and the mod has answered prompts since 2026-11-06. Armaments stays out because the sim has no upgrades.)
- **Deck control, live**: the dev console's `card <ID> Deck` and `remove_card <ID> Deck` (via `/exec` passthrough) edit the run's deck between fights. Edits persist for the rest of the run, so `AutoSpireClient.set_deck()` diffs against `/state`'s `player.deck` and the env sets the deck every episode. `SimClient.set_deck()` mirrors it.
- **`env.random_deck`**: the starter deck minus 0–3 Strikes/Defends (never Bash), plus 0–8 random Commons. Use `--random-decks` on train/evaluate. The observation gained a card-identity one-hot per hand slot and player Strength. `MAX_STEPS` went from 60 to 100.
- **Mod bug found and fixed**: `ExecPlay` auto-targeted any card whose `TargetType` string contained "Enemy". That included `RandomEnemy` (Sword Boomerang), and **the game silently drops a RandomEnemy card played with a target**: `/exec` returned ok, but nothing happened and there was no "playing card" line in `godot.log`. `AllEnemies` escaped by luck, since "Enemies" doesn't contain "Enemy". Now only `AnyEnemy` is auto-targeted.
- Rules confirmed live:
  - **Havoc's "Exhaust" is only a hover tip.** Havoc itself is discarded, and the card it autoplays (the *top* of the draw pile) is exhausted, unplayable ones included. `/combat` lists `drawPile` **top-first**, while the sim draws from the end, so `sim.validate.load()` reverses it.
  - Setup Strike's +2 is `TemporaryStrengthPower`, which shows as `StrengthPower` + `SetupStrikePower` and is removed at the end of the player's turn.
  - Perfected Strike counts Strike-tagged cards in every pile plus itself.
  - Breakthrough / Blood Wall / Bloodletting HP loss is unblockable.
  - Cinder / True Grit (unupgraded) exhaust a random hand card.
- `sim.validate` now uses random decks and random playable cards (or `--deck a,b,c`), and skips only the comparisons a random pick changes. Result: 327 steps over all 16 encounters + 46 steps with a forced deck of the rarely drawn cards, 0 mismatches. Plus a Havoc/Dazed check, 4/4 exact pile matches.

v5 (`ppo_sts2_sim_act1_decks_v5_final`, 30M steps with `--random-decks`, 256×256, ~2h on AC power), sim, 500 random-deck fights per encounter: 100% on 15/16 and 99.6% on OVERGROWTH_CRAWLERS; HP lost 2.8–25.0 per fight (weak 3–6, normals 14–25). On the plain starter deck across all 16: 100%, 23.2 HP lost (v4's per-encounter average was ~24.5), so learning the new cards didn't cost starter-deck play. Live, random decks over all 16 (13 came up), 27.9M-step checkpoint: **20/20 wins**, 6.6 HP lost, 0 invalid actions, 0 errors. It played 18 different cards: Perfected Strike 14×, Anger 14×, Cinder 9×, Molten Fist 7×, down to Havoc and Bloodletting once each.

### 2026-10-16: Card reward picks (`agent/picker.py`)

- **Reading rewards, live**: `/state` now has `rewards` whenever the post-combat `NRewardsScreen` is the top overlay (`NOverlayStack.Instance.Peek()`). Its `RewardsSet` is the private `_rewardsSet`, read by reflection. Each reward gives its type (`GoldReward`, `PotionReward`, `CardReward`, …), and card rewards also list the offered cards (same shape as hand cards). The agent never clicks the screen: it adds its pick with `card <ID> Deck`, and the next `fight` clears the screen.
- **Reward generation** (`CardFactory.CreateForReward`, `CardRarityOdds`): 3 distinct cards from the character pool. Each card rolls Rare 3% + a pity offset (starts −5%, +1% per non-Rare roll, cap 40%, reset on a Rare), Uncommon 37%, else Common. Act 1 offers are never upgraded: the upgrade roll's base chance is 0 and only grows with the act index. So most real offers include an Uncommon the sim can't play yet.
- **The picker**: for each option (skip, or each offered card the sim models), simulate N full-HP fights over the normal encounters with the v5 combat policy, using the same seeds for every option. Take the option with the least mean HP lost (a death counts as all HP lost). Unmodeled offers are never picked. This needs no training; it's a one-step lookahead using the combat policy as the evaluator.
- **Mini-run harness**: 3 weak + 4 normal fights, HP carries over. Burning Blood (`BurningBlood.cs`, the starter relic) heals 6 after each win, and a rest site partway heals 30% of max HP (`HealRestSiteOption`, 24). Offers use the game's odds. Uncommon/Rare slots are placeholders and Armaments/Headbutt couldn't be played yet, so roughly half the slots are unpickable, like live. 200 runs per strategy, N = 24:

| Strategy | Survive all 7 | Fights won | HP at end | Cards added |
|---|---|---|---|---|
| Always skip | 53.5% | 6.44 | 10.9 | 0 |
| Random pick | 86.5% | 6.83 | 34.1 | 3.8 |
| **Simulated pick** | **98.5%** | 6.99 | **51.6** | 5.1 |

  Its favourite is Anger (0-cost damage), then a spread of efficient attacks and Shrug It Off. It rarely takes Blood Wall, Havoc or Body Slam.
- **Live** (originally `python picker.py --live`, now `python run.py --live`): the same mini-run in the real game, picking from real reward screens. 7/7 fights won, ended at 72/80 HP, took Setup Strike ×2, Anger, Iron Wave, True Grit, and skipped twice. In the game, Burning Blood's heal lands *after* the reward screen appears (even at the start of the next fight), so the live log's per-fight HP-lost numbers are off by its 6.

### 2026-10-16: Act 1 elites and bosses

The sim covers all 22 Act 1 encounters: 4 weak, 12 normal, 3 elites and 3 bosses. Groups: `--encounters elite`, `boss`, `hallway` (weak+normal), `act1` (all); comma lists mix groups and ids. `MAX_STEPS` is now 250. Rules from source, all confirmed live:
- **Bygone Effigy** (127 HP): SLEEP → WAKE (+10 Strength) → SLASHES 13 forever. Its `SLEEP_MOVE_2` is in the state list, but nothing leads to it. **SlowPower**: it takes ×(1 + 0.1·n) damage, where n = cards the player has already played this turn. The counter resets at the start of the enemy turn.
- **Byrdonis** (81–84): SWOOP 17 ↔ PECK 3×3. **TerritorialPower** 1: gains 1 Strength at the end of each of its turns.
- **Phrog Parasite** (61–64): INFECT (3 Infection) ↔ LASH 4×4. **InfestedPower**: on death it spawns 4 **Wrigglers** (17–21 HP) in slots `wriggler1..4`, stunned (`SPAWNED_MOVE`). It also returns `ShouldStopCombatFromEnding`, so the fight continues. Each Wriggler's opener depends on its slot: 1/3 NASTY_BITE 6, 2/4 WRIGGLE (+2 Strength, 1 Infection). Then they alternate.
- **Infection**: Unplayable status. If it's in hand at end of turn it deals 3 damage (Unpowered, so block applies and Vulnerable doesn't).
- **Vantom** (173): Slippery **8**. INK_BLOT 7 → INKY_LANCE 6×2 → DISMEMBER 26 + 3 **Wounds** (Unplayable, no effect) → PREPARE +2 Strength.
- **Ceremonial Beast** (252):
  - Phase 1: STAMP (Plow 150 on itself) → PLOW 18 +2 Strength, repeated.
  - **PlowPower**: once unblocked damage leaves it at **≤ its Plow amount**, it loses all Strength, Plow is removed, and it's stunned.
  - `CreatureCmd.Stun` → `Creature.StunInternal` builds a fresh move state with id **`STUNNED`** (the Beast's own `STUN_MOVE` is never used). Its follow-up is the given `nextMoveId`, here BEAST_CRY.
  - Phase 2: BEAST_CRY (**Ringing**) → STOMP 15 → CRUSH 17 +3 Strength.
- **RingingPower**: on the player's next turn every card is afflicted, and `ShouldPlay` refuses a second card play. `/combat` gains `cardsPlayedThisTurn` (from `CombatManager.History.CardPlaysStarted`), which feeds both Ringing and Slow.
- **The Kin**: KIN_PRIEST (190): ORB_OF_FRAILTY 8 + Frail 1 → ORB_OF_WEAKNESS 8 + **Weak** 1 → BEAM 3×3 → RITUAL +2 Strength. Two KIN_FOLLOWERs (58–59, **MinionPower**, so not needed to win): QUICK_SLASH 5 → BOOMERANG 2×2 → POWER_DANCE +2 Strength. The slot-1 follower opens with the dance.
- **Weak** on the player: their attacks deal ×0.75. It ticks like Vulnerable/Frail.

Live validation (random decks, random play): 196 steps over Phrog/Vantom/Beast/Kin and 4 Effigy/Byrdonis fights, 0 mismatches. A forced damage deck reached Beast phase 2 in 3/3 fights: 82 steps, 0 mismatches. The one `godot.log` error in these runs was the game's own `VfxCmd` inside `CreatureCmd.Heal` (a disposed `Marker2D`), probably Burning Blood firing as `fight` swaps the room.

### 2026-10-17: Training on elites/bosses, and whole Act 1 runs (`agent/run.py`)

**v6**: 40M steps on all 22 encounters (`--encounters act1 --random-decks`, 256×256). Sim, random decks, 300 fights each:

| Encounters | Win rate | HP lost |
|---|---|---|
| 4 weak | 100% | 4–9 |
| 12 normal | 99.7–100% | 15–28 |
| Byrdonis / Bygone Effigy / Phrog Parasite | 99.7% / 81% / 60% | 45 / 59 / 60 |
| Vantom / Ceremonial Beast / The Kin | 6% / 3% / 1% | ~80 (deaths) |

- **More boss practice barely helps.** v6b (+10M steps, bosses ~37% of fights via `--encounters act1,elite,elite,boss,boss,boss,boss`, since repeating a group upweights it) moved bosses by at most 2 points.
- **Deck strength does help.** v6b with the starter deck plus 0–2 / 3–5 / 6–8 random Commons:
  - Phrog Parasite: 55 → 84 → 95%
  - Vantom: 6 → 12 → 19%
  - Beast: 4 → 11 → 12%
  - Kin: 0 → 7 → 5%
- **Whole runs.** `ACT1_PATH` is 3 weak → 2 normal → rest → elite → 2 normal → rest → elite → normal → rest → boss: 11 fights. HP and deck carry over, with Burning Blood +6 per win, rests +24, and a pick after every win.
- **Run-mode training.** `train.py --run-mode` (`RunModeEnv`) is one fight per episode, but each fight starts where the run left off, with random picks.
  - v7 resumed v6b for 10M steps.
  - v7b added 15M more with **HP lost weighted 3×** (`hp_weight`; the default reward values a lost HP the same as a point of damage dealt, and damage dealt per win is fixed, so a lone fight barely cares about HP).
- **Results**, 150 sim runs per strategy, picker N = 16:

| Model | Skip: fights won | Random | Picker | Picker: reach boss / clear |
|---|---|---|---|---|
| v6b | 4.91 | 5.82 | 7.31 | 20% / 0% |
| v7 (run mode) | 5.02 | 6.09 | 7.53 | 19% / 0% |
| v7b (run mode, HP ×3) | 5.15 | 6.17 | **7.91** | **29% / 1.3%** |

  Runs die of HP attrition (normal fights cost 15–28 HP at full health) or at the boss.
- **Live full run** (`python run.py --live`, v7b): it won all 10 fights before the boss, with HP 80 → 80 (weak ×3) → 73 → rest 80 → elite 39 → 26 → rest 50 → elite 21 → 18 → rest 42. Then it lost to Vantom. Picks: Setup Strike ×2, Anger ×2, Iron Wave, Shrug It Off, True Grit, Tremble; it skipped both elite offers, since every option was an unmodeled Uncommon/Rare. A v7 run earlier was at 47 HP after the two normals, against v7b's 73.
- **The ceiling isn't the policy alone.** The sim deck can only grow with Commons. There are no Uncommons/Rares (about half of real offers), relics, potions, upgrades or shops yet, and those are what normally carry a deck through the boss.
- **Game crash under load.** A live run alongside 6-env training died mid-fight with a native SIGABRT in the **FMOD** audio thread (`std::mutex::lock` throwing, in `libGodotFmod`; macOS crash report, nothing in `godot.log`). It's the game's own, not the mod's. A crash ends the live run: the next reset would `full_restart` into a fresh one. `play_fight` now raises on aborted fights.

### 2026-10-17: Ironclad Uncommons and Rares

The sim models the whole Ironclad pool: 34 Uncommons and 24 Rares (84 cards with starters, statuses and Primal Force's Giant Rock token).

**Left out:**
- **Card-choice prompts:** Armaments, Headbutt, Brand and Burning Pact opened a prompt the mod couldn't answer then. Offers of them weren't picked, and the env masked them, since Stoke and Infernal Blade can still generate them live. (Since changed: see "2026-11-05: Prompt cards".)
- **Multiplayer-only:** Demonic Shield and Tank never appear in single-player rewards (`FilterForPlayerCount`).
- **Upgrades:** the sim has none, so Aggression returns its card unupgraded.

**Rules from source** (`Models.Cards`, `Models.Powers`, `CombatManager`) that the engine now follows:

- **Player turn start:**
  1. Block clears, unless Barricade.
  2. `BeforeSideTurnStart`: Aggression.
  3. Energy resets to 3 + Pyre.
  4. Draw 5. Hellraiser autoplays each drawn Strike-tagged card, on a random target.
  5. `AfterPlayerTurnStart`: Crimson Mantle and Inferno self-damage.
  6. `AfterSideTurnStart`: Demon Form, then Plating ticks down (not on turn 1).
- **Player turn end:**
  1. AutoPostPlay phase: Stampede autoplays random Attacks from hand. Howl from Beyond autoplays itself out of the exhaust pile, into the discard pile.
  2. Plating gives its block.
  3. Ethereal cards exhaust, *then* Infection hits. The old sim had these two the other way round.
  4. The hand is flushed.
  5. `AfterSideTurnEnd`: Constrict, Tangled, temporary Strength, and Rage/No Draw/No Energy Gain/One-Two Punch end. Dark Embrace draws for Ethereal exhausts *after* the flush, so those cards stay in hand into the next turn.
- **A card play** (`OnPlayWrapper`), repeated per play (One-Two Punch adds one, for Attacks):
  1. `BeforeCardPlayed`: Free Attack is spent, the Attack counter for Stomp/Juggling goes up, and Rupture registers the card.
  2. OnPlay.
  3. `AfterCardPlayed`: Rage block, Juggling's clone on the 3rd Attack, and Rupture's Strength for HP the card cost.

  Only then does the card go to its pile. Powers leave combat, so the exhaust triggers (Feel No Pain, Dark Embrace, Drum of Battle's energy) fire last.
- **Auto-plays** (`CardCmd.AutoPlay`) are free, pick a random target, and set X to current energy. Ringing still blocks them.
- **"This turn"** (`CombatHistoryEntry.HappenedThisTurn`) means the same round *and* side. Evil Eye, Forgotten Ritual, Spite and Unmovable only count things from the player's side. Tear Asunder counts every unblocked hit taken this combat.
- **Unpowered damage** gets no Strength, Vulnerable or Weak, but Plow and Slippery still apply. That covers Juggernaut, Flame Barrier, Inferno, Constrict and Infection. Power block (Plating, Feel No Pain, Rage, Crimson Mantle) ignores Frail.
- **Individual cards and powers:**
  - **Rupture and Inferno** only trigger on HP lost during the player's side. That includes the turn-start self-damage and Constrict.
  - **Unmovable** doubles card block from the first block-gaining card play each turn; every gain within that play counts, e.g. Evil Eye's two.
  - **Colossus** halves attacks *from Vulnerable monsters*.
  - **Cruelty** adds its amount, in percent, to the Vulnerable multiplier.
  - **Mangle** is a temporary Strength-down on the enemy, restored at the end of its turn. Artifact blocks it, along with Weak and Vulnerable.
  - **Feed** gains max HP and heals the same amount (`GainMaxHp`).
  - **Drum of Battle's** Exhaust is only a hover tip. It gives energy when *something else* exhausts it.
  - **Generated cards** go to the discard pile when the hand is full (10). Draws stop at 10.

**Live validation** (`python -m sim.validate --new-cards`): decks of 4 starter cards plus 10 random Uncommons/Rares, on all 12 normals, 3 elites and 3 bosses (450 steps), then a fixed deck of the 12 cards those runs hadn't played (`--deck`, 88 steps, 0 mismatches). Every Uncommon and Rare has been played live.
- **Real mismatch:** one, a Thrash hit-count bug in the sim. Fixed.
- **Everything else** was randomness the validator now skips:
  - Draws after a reshuffle under Hellraiser.
  - Stampede's random Attack.
  - Aggression's upgraded card.
  - A history counter thrown off by an earlier random step. It's now capped at the live card-play count.
- **Validator mechanics:**
  - It carries history `/combat` doesn't show from the previous step's sim (`HISTORY_FIELDS`). Free-this-turn cards are read from live costs.
  - Mismatches are dumped to `agent/validate_mismatches.jsonl` for offline replay.

**FMOD crash:** it recurred with nothing else running, about once per few hundred live steps. It's the game's own.

**Pillage infinite loop (hung v8 training at 36.3M steps):** `Pillage.OnPlay` is `do Draw while (an Attack && hand not full)`. With Hellraiser, a drawn Strike is autoplayed out of the hand, and under Ringing (Ceremonial Beast's Beast Cry) the autoplay is blocked, so the Strike goes straight to discard. The loop then reshuffles and redraws forever. The sim caps it at one pass over the draw and discard piles. The real game probably soft-locks here too; not tested live.

**Retraining on the full pool.** The observation changed (`OBS_DIM` 1358), so v8 started from scratch: 40M steps, act1, random decks drawing 60/30/10% Common/Uncommon/Rare. v9 resumed it in run mode with HP ×3 for 15M steps, and v9b added 20M more.

- **Per encounter**, sim win rate, 300 fights each with random decks:

| Model | Effigy | Byrdonis | Phrog | Vantom | Beast | Kin |
|---|---|---|---|---|---|---|
| v6 (Commons only) | 81% | 99.7% | 60% | 6% | 3% | 1% |
| v8 | 77% | 99.3% | 62% | 11% | 15% | 7% |
| v9 | 82% | 99.0% | 55% | 9% | 7% | 5% |
| v9b | 85% | 99.7% | 59% | 7% | 12% | 4% |

  Weak and normal fights stay at 100% for all three. Run-mode training trades boss win rate in single fights for less HP lost in normals (v8 24.5 → v9b 20.9).
- **Deck size** (starter-like / +3–5 / +6–8 cards from the full pool):
  - v8 bosses are 9 → 13 → 18% (Vantom), 15 → 15 → 16% (Beast) and 7 → 5 → 15% (Kin). Phrog is 54 → 78 → 92%.
  - v9 is similar.
  - Against the Commons-only v6b (at most 12% on any boss), Uncommons and Rares help, but bosses stay at 25% or below.
- **Whole runs**, 150 sim runs, picker N = 16:

| Model | Skip: fights won | Random | Picker | Picker: reach boss / clear |
|---|---|---|---|---|
| v8 | 4.87 | 6.08 | 8.35 | 40% / 3.3% |
| v9 (run mode, HP ×3) | 5.08 | 6.53 | **9.03** | **59% / 8.7%** |
| v9b (+20M) | 5.21 | 6.78 | 9.05 | 58% / 8.7% |

  Run-mode training gets most runs to the boss, and the boss is where most then die (v9: 76 of 150). v9b's extra 20M steps added nothing, so run-mode training has plateaued at this network size.
- **Live full run** (v9): **cleared Act 1**, the first live clear. It beat the boss with 19 HP left; the game log names Vantom.
  - HP: 79 → 80 → 80 (weak ×3) → 59 → 62 → rest 80 → elite 68 → 72 → 70 → rest 80 → elite 66 → 61 → rest 80 → boss.
  - Picks: Setup Strike, Anger, Dismantle, Stomp, Rage, Evil Eye, Uppercut, Tremble, Rampage; it skipped the last offer.
  - v7b had 39 and 21 HP after the elites and reached the boss at 42. v9 left both elites above 65 HP.

### 2026-10-18: Generated maps, shops and a run policy

Sim runs now play on generated Act 1 maps (`agent/sim/map.py`) with gold, shops (5 Ironclad cards and card removal), "?" rooms and the real encounter queue (`agent/sim/act.py`). The game rules are in `docs/game-architecture.md`, "Act 1 runs".
- **Placeholders:** events, treasure and Neow are empty rooms until the relic and event sub-projects. So a "?" room is usually free, and elites drop no relic.
- **Map pruning** (`MapPathPruning`) is skipped, because it needs every path enumerated. Room counts still match the generator's queues.
- **Run policy** (`agent/run_env.py`): MaskablePPO over the path, card pick, shop and removal decisions, 103 actions. Fights inside it are played by a frozen combat model.
  - Trained with `train.py --run-policy --combat-model <zip>`: 6 envs, 256×256, 3M decisions (about 2 hours).
  - Combat was then retrained on the runs it builds: `--run-mode --run-model <zip>`, resumed from v9 for 15M steps, giving v10.
- **Sim guard:** a fight that reshuffles 1,000 times raises `SimLoopError` and ends the episode as aborted, instead of hanging training the way Pillage did.

**Results**, the same 500 generated maps per row, picker N = 16. The baseline uses a random path, the MC picker, and removes a Strike whenever it can afford to.

| Combat | Choices | Clear | Avg floor (of 16) | Gold spent | Died: boss / elite / monster |
|---|---|---|---|---|---|
| v9 | baseline | 15.4% | 14.4 | 59 | 261 / 101 / 61 |
| v9 | run policy v1 | 40.6% | 15.5 | 99 | 249 / 27 / 21 |
| v10 | baseline | 18.4% | 14.5 | 58 | 245 / 91 / 72 |
| v10 | run policy v1 | 47.6% | 15.7 | 100 | 228 / 15 / 19 |
| v10 | run policy v2 (+3M on v10) | **51.8%** | 15.6 | 104 | 202 / 22 / 17 |

- **What v1 learned** (60 runs each, per run, compared with the baseline):
  - It fights half as many elites (0.58 vs 1.08) and visits more rest sites (2.95 vs 1.9).
  - It spends its gold on about 2 shop cards per run and never removes a card.
  - It takes nearly every offer: 27 skips against the baseline's 91.
  - The decks end at 18.8 cards against 15.1.
  - Avoiding elites is partly a sim artifact while elites give no relic.
- **Rounds:** v2's gain over v1 (+4 points, about 2 standard errors) was half of v10's, so the rounds stopped there. The relic, potion and event sub-projects change the env and will need another round anyway.
- **On the fixed route** (150 runs, picker): v10 wins 9.04 of 11 fights and clears 12.7%, against v9's 9.03 and 8.7%. It reaches the boss about as often (55% vs 59%) and beats it more often.

### 2026-10-19: Potions

The sim now models 12 Act 1 potions: drops, shop potions, 3 slots, drinking in combat, and Blood Potion between fights. These are in the sim only. The rules are in `docs/game-architecture.md`, "Potions".
- **Growing the networks** (`agent/grow.py`): potions add observation inputs and actions. `grow.py` copies a trained MaskablePPO into the larger spaces and zero-initializes the new weights. So a grown model starts out as its parent on potion-free states.
  - Combat went from 1358 to 1396 inputs and from 41 to 53 actions.
  - The run policy went from 808 to 899 inputs and from 103 to 113 actions.
- **Training:**
  - **Phase A:** combat v10p, grown from v10, trained 10M steps on Act 1 fights with random decks and random potions, giving v11a.
  - **Phase B:** v11a trained 15M steps on real runs (`--run-mode`, run policy v2p), giving v11.
  - **Run policy v3:** v2p trained 3M decisions with v11 fighting.
  - Each used 6 envs and a 256×256 network. `POTION_COST_HP` stayed at 5, since runs rarely die holding potions.

**Results**, the same 500 generated maps per row, picker N = 16, run policy choices. Potions columns are per run. "Held" is potions still held at death.

| Combat | Run policy | Clear | Avg floor | Gold spent | Potions used | Held | Died: boss / elite / monster |
|---|---|---|---|---|---|---|---|
| v10 | v2 (no potions) | 51.8% | 15.6 | 104 | — | — | 202 / 22 / 17 |
| v10p | v2p | 55.0% | 15.7 | 106 | 1.78 | 0.00 | 197 / 15 / 13 |
| v11 | v2p | 60.6% | 15.7 | 107 | 1.38 | 0.02 | 167 / 15 / 15 |
| v11 | v3 | **66.6%** | 15.7 | 112 | 2.12 | 0.09 | 142 / 11 / 14 |
| v12 (+15M on v3 runs) | v3 | 66.2% | 15.7 | 112 | 2.17 | 0.04 | 142 / 17 / 10 |
| v12 | v4 (+3M on v12) | 65.2% | 15.8 | 106 | 2.21 | 0.01 | 151 / 11 / 12 |

- **v10p + v2p** drinks potions through untrained zero-logit actions, so it drinks nearly at random. Even that adds 3 points.
- **v11** drinks fewer potions than v10p but gains 6 points. So it learned when to drink them.
- **v3** buys and keeps more potions (2.12 per run) and adds 6 more points. Most of the gain is fewer boss deaths.
- **Most-used potions** with v11 + v3 (number drunk over 500 runs): Energy 113, Blood 109, Strength 101, Weak 97, Flex 90, Fire 86, Vulnerable 86, Block 85, Explosive Ampoule 85, Dexterity 83, Speed 73, Swift 50.
- **Bosses** with v11, 200 fights each, random decks, 0 or 2 random potions:

| Boss | 0 potions | 2 potions |
|---|---|---|
| Vantom | 9% | 29% |
| Ceremonial Beast | 15% | 36% |
| The Kin | 8% | 21% |

  These are low because the random decks are weaker than decks built over a run. They still show 2 potions roughly double or triple the win rate.
- **Rounds:** a second round (v12, then v4) gained nothing. Both rows are within about 1 point of 66.6%, while one standard error is about 2 points. So the rounds stopped, and v11 + v3 is the model to keep.

### 2026-11-04: Relics

The sim now models 97 of the 122 relics in the pool, in the sim only. The other 25 still drop, with no effect, so the odds of a useful relic stay honest. The rules are in `docs/game-architecture.md`, "Relics".
- **Training:** each stage used 6 envs and a 256×256 network. v11r and v3r are v11 and v3 grown with `agent/grow.py`.
  - **Phase A:** combat v11r trained 15M steps on Act 1 fights with random decks and random relics, giving v13a.
  - **Phase B:** v13a trained 20M steps on real runs (`--run-mode`, run policy v3r), giving v13.
  - **Run policy v5:** v3r trained 4M decisions with v13 fighting.

**Results**, the same 500 generated maps per row, picker N = 16, run policy choices. Potions, relics and elites columns are per run. A dash means that number wasn't recorded for that row.

| Combat | Run policy | Clear | Avg floor | Gold spent | Potions used | Relics | Elites | Died: boss / elite / monster |
|---|---|---|---|---|---|---|---|---|
| v11 | v3 (no relics) | 66.6% | 15.7 | 112 | 2.12 | — | — | 142 / 11 / 14 |
| v11r | v3r (the bar) | 78.8% | 15.7 | 130 | 2.10 | 1.64 | 0.60 | 83 / 12 / 11 |
| v13 | v3r | **80.0%** | 15.7 | 131 | 2.05 | 1.64 | 0.60 | 79 / 11 / 10 |
| v13 | v5 | 77.8% | 15.9 | 125 | 2.01 | 1.72 | 0.58 | 101 / 5 / 5 |

- **Most of the gain came from the relics themselves.** v11r + v3r are the older models grown to accept relics, with no training on them, yet they cleared 78.8%. In a smaller check (N = 2) the same pair cleared 69.4% with relic effects turned off.
- **Training on relics added no clear gain.** v13 + v3r is 1.2 points above the bar, and v13 + v5 is 1 point below it. One standard error is about 2 points, so both are within noise.
- **v5 buys more relics** (25 over 500 runs, against 4) and halves the deaths before the boss, but more runs then lose at the boss. The net result is no better.
- **Honesty report** for v13 + v3r, against the expected odds:

| Source | n | Common / uncommon / rare | Expected | No-effect | Expected |
|---|---|---|---|---|---|
| Elite drops | 287 | 48 / 37 / 14 | 50 / 33 / 17 | 11% | 11.6% |
| Treasure rooms | 531 | 52 / 33 / 15 | 50 / 33 / 17 | 13% | 12.3% |

- **Bosses** with v13, 200 fights each, random decks, no potions, 0 or 4 random modeled relics:

| Boss | 0 relics | 4 relics |
|---|---|---|
| Vantom | 12% | 30% |
| Ceremonial Beast | 16% | 39% |
| The Kin | 10% | 28% |

  These are low because the random decks are weaker than decks built over a run. 4 relics still raise the win rate by about 2.5 times.
- **Rounds:** no further round (v14, v6) was run, because neither new pair gained more than noise. v13 + v3r scored highest, so it is the pair kept and the base for events. v13a and v5 stay on disk.
### 2026-11-05: Events

The sim now models 5 of the 21 events that can appear in Act 1, in the sim only. The other 16 stay in the pool as empty rooms. The rules are in `docs/game-architecture.md`, "Events".

The run policy learned a near-fixed answer for most events, and the clear rate stayed level: v13 + v6p 79.8% against 80.0% before events. The goal was choices that change with HP and gold, and two training rounds didn't reach it. Tables and the HP and gold probe are in `docs/superpowers/specs/2026-11-05-events-design.md`, "Results".

### 2026-11-05: Prompt cards

The sim now models Headbutt, Burning Pact and Brand, and the agent answers their prompts. The rules are in `docs/game-architecture.md`, "Card choices". `grow.py` gained `--insert-cards`, which maps every old input and action to its new index by name, because new card ids land in the middle of sorted lists.

The clear rate held: v14 + v7 81.4% against 80.4% for the grown reference. The choice test wasn't met, with 1 of 4 rows passing. Headbutt picks improved clearly (95% non-basic, non-junk in real runs), but the agent doesn't reliably exhaust junk, and its Headbutt choice ignores HP. Full numbers are in the spec's "Results" (`docs/superpowers/specs/2026-11-05-prompt-cards-design.md`).

### Open problem: `fight`/`room` debug commands leak resources under repeated use

Built a first Gymnasium env (`agent/`) using `fight NIBBITS_WEAK` (via `/exec`) as the episode-reset mechanism, since `EnterRoomDebug` (which both the `fight` and `room` console commands call) does `ClearScreens()` before entering — meaning it force-dismisses any pending reward/game-over screen and drops straight into a fresh combat, no UI clicking ever required. This part works great and is validated: a random-action agent completed a real win (44 steps) with correct energy/damage/HP bookkeeping the whole way.

**The problem:** the game's CPU usage climbs steadily with each `fight` reset — observed 197% → 654%+ across roughly 50-90 resets — and eventually HTTP requests (even plain `GET /combat` reads with no game-state mutation) start stalling for 5-15+ seconds. A screenshot mid-stall showed overlapping "Player Turn" banners and duplicate card-play animations rendered simultaneously, i.e. an animation/transition backlog, not a true deadlock (the process stays in the `R` running state, not blocked). `/ping` (which doesn't touch game state) kept responding instantly throughout, confirming the HTTP layer itself is fine — the game's main thread specifically falls behind.

The source itself hints at this: `EnterRoomDebug`'s doc comment says "Should only be used in tests or dev commands, never in real flows" — it's a QA/debug shortcut, not built to be called thousands of times per training run. Adding a settle delay after each `/exec` call (`client.py`'s `exec(..., settle=0.15)`, `0.5` after `fight`) did not fix it, only delayed the eventual stall.

**Resolved (2026-09-16): periodic full-process restart, fully automated.**

Went with the "restart the game process every N episodes" workaround rather than root-causing the underlying leak (still unknown — not investigated further). The real engineering work was making the restart itself reliable and fully unattended, since naively doing "pkill + relaunch + click Singleplayer" defeats the purpose of an automated training loop. Three problems had to be solved, in order:

1. **No UI-free way to start a run.** Solved by adding a new `/exec newrun [CHARACTER]` command to the mod (`ExecNewRun`/`StartNewRunAsync` in `AutoSpireMod.cs`), reimplementing the sequence from `NSceneBootstrapper.StartNewRun()` (a dev-editor-only class we can't use directly in a shipped build — it needs a `BootstrapSettings.cs` file that doesn't exist outside the Godot editor project). The sequence: build a `Player` via `Player.CreateForNewRun(character, ...)`, a `RunState` via `RunState.CreateForTest(...)` (a convenience overload with sane defaults — don't need `NSceneBootstrapper`'s more elaborate `IBootstrapSettings` machinery), then `RunManager.Instance.SetUpNewSingleplayer(runState, shouldSave: false)` → `PreloadManager.LoadRunAssets(...)` → `RunManager.Instance.Launch()` → `NGame.Instance.RootSceneContainer.SetCurrentScene(NRun.Create(runState))` → `RunManager.Instance.EnterAct(0)`. This lands on the Act 1 map, `inRun: true`, no main menu interaction required at all. `shouldSave: false` so training runs don't clobber the real save file.

2. **`AssetSets.Act` null on the very first combat after a fresh `newrun`.** `EnterAct(0)`'s `SetActInternal` should already call `PreloadManager.LoadActAssets(State.Act)` (which sets the static `AssetSets.Act`), but the first `fight` command right after a bootstrap-path `newrun` reliably hit a `NullReferenceException` in `PreloadManager.LoadRoomCombatAssets` reading it. Root cause not fully pinned down (didn't dig further once the fix worked) — worked around by calling `PreloadManager.LoadActAssets(runState.Act)` again, explicitly, right after `EnterAct(0)` in `StartNewRunAsync`. Idempotent, cheap, fixed it.

3. **Two race conditions in the Python-side restart orchestration** (`AutoSpireClient.full_restart()` in `agent/client.py`):
   - The mod's HTTP server (and `/state` reporting `phase: "menu"`) comes up well before the game's own boot-time asset preload (`MainMenuEssentials`, `Common`, etc.) actually finishes. Calling `newrun` while that's still in flight races the engine's own `PreloadManager` calls and corrupts startup (`NullReferenceException` in `RunManager.ClearScreens()`, "Encountered error on game startup"). Total time-to-main-menu varies hugely by system load — observed anywhere from ~900ms to 13.5s+ — so a fixed sleep isn't reliable. Fixed by watching `godot.log` for the engine's own `"Time to main menu:"` line instead of guessing a delay.
     - Subtlety: **the log truncates on launch, it does not append** (despite earlier appearances to the contrary from less careful observation). A baseline "marker count" must be captured *after* confirming we're reading the new process's log (i.e. after its `/ping` first responds), not before the kill/relaunch — otherwise the post-relaunch count never exceeds the stale pre-relaunch baseline and the wait spuriously times out forever.
   - The mod's server-side `newrun` handler can legitimately take 5-13+ seconds (asset preloading), longer than the Python client's default 5s HTTP timeout. The client would time out and **retry** while the first attempt was still running server-side, kicking off a second concurrent `StartNewRunAsync` racing the first — this was the actual cause of several of the corrupted-startup crashes, not the asset-loading itself. Fixed by giving `newrun` specifically a long client-side timeout (45s) and `retries=1` (never retry it), and bumping the mod's own internal wait from 20s to 40s for headroom.

With all three fixed, `agent/env.py`'s `STS2CombatEnv(episodes_per_restart=N)` runs indefinitely: every Nth episode reset calls `client.full_restart()` (~30s, fully automated) instead of the lighter in-run `fight`-command reset, and CPU/animation backlog never gets the chance to accumulate. Validated over 6 episodes / 2 restarts with zero manual intervention and zero aborts.

### 2026-11-06: Real runs in the live game

`python run.py --live --model <combat> --run-model <run policy>` (`agent/live.py`) now plays a real Act 1: the game's own map, rewards, shops, events, rest sites and treasure, with no staged fights. It replaces the fixed route. `/state` reports `screen` and its `details`; the new `/exec` verbs are `map`, `reward`, `pick`, `proceed`, `option`, `rest`, `chest`, `chest_relic`, `buy`, `drop_potion`, `choose`, `choose_discard` and `choose_option` (`mod/AutoSpire/AutoSpireRun.cs`). `live.py` fills the fields of `sim.act.Run` that `RunPolicyEnv` reads, so the policy sees the same observation and mask as in training.

What the game taught us:
- `CardSelectCmd.Selector` is the game's test hook and answers every card prompt without its selection screen. The mod installs one on `newrun`. AutoSlay (`MegaCrit.Sts2.Core.AutoSlay`), the game's own test bot, is the model for most of this: it uses `ForceClick`, the same purchase call and `SetFtuesEnabled(false)`.
- First-time tutorials intercept Proceed, so `newrun` turns them off. This only touched the modded profile.
- The rewards screen stays on the overlay stack under an open map, so "is the map open" must be checked first.
- The mod's JSON leaves out null fields.
- Potions are addressed by slot (`PotionSlots`), which can have gaps.

First clear (v13c + v6pc): floors 1-16 won, ending at 29/80 HP against Vantom, with 0 `[ERROR]` lines in `godot.log`. One run says nothing about a clear rate.

`agent/live_check.py` stages what a run rarely reaches, using debug commands, and compares it with the sim's rules: the three prompt cards through `env.step`, both options of all five modeled events, relic and removal purchases, dropping a potion and drinking Blood Potion between fights. 16/16 pass. Taking a potion reward with full slots is still only covered in parts (the drop, and the claim).

Where live differs from the sim, all because the sim doesn't model it: Neow and unmodeled events use a fixed rule in `live.py` (leave if allowed, else a modeled relic, else the first safe option), prompts from those take the first card, and unmodeled potions are skipped. Rest sites heal, Smith, Lift or Dig as the run policy chooses (2026-11-10). `relicCounters` sends each relic's displayed number, which only matches the sim where they count the same way.

### 2026-11-06: Act 2 (the Hive)

A sim run now continues past the Act 1 boss through the Hive, and `live.py` plays on through the act change and the Ancient. The rules are in `docs/game-architecture.md`, "Act 2 (the Hive)". Models grow into the new inputs and actions, and the sim's Act 1 fights are unchanged, RNG included.

Training on it (2026-11-09) raised the Act 2 clear rate from 0.4% to 2.2%, with Act 1 holding at 79.0% against 81.4%. Most Act 2 deaths are now at the boss. Numbers and the training stages are in the spec's "Results" (`docs/superpowers/specs/2026-11-06-act2-design.md`).

### 2026-11-09: Upgraded cards in combat

The sim now plays upgraded cards ("X+" ids, `sim/cards.py` `UPGRADES`) and Armaments. Every special card reads its upgraded number from the card's `OnUpgrade`. Armaments prompts for an upgradable hand card, and Armaments+ upgrades the whole hand. True Grit+ prompts for the card it exhausts. Aggression upgrades the Attacks it returns, Stoke+ and Primal Force+ make upgraded cards, Cascade+ plays X+1, and Juggling+ and Aggression+ are Innate. The prompt rules are in `docs/game-architecture.md`, "Card choices".

**Live decks with upgrades:** the dev console's `upgrade` only takes hand cards, so the mod gained `upgrade_deck <ID>`, which upgrades the first un-upgraded deck copy, as Smith does. `AutoSpireClient.set_deck()` takes "X+" ids. `remove_card` can't tell the upgraded copy from the plain one, so a card whose copies differ is rebuilt. The live title format matches `card_to_dict`: "Bash+", "Strike+", "Armaments+".

**Live validation** (`python -m sim.validate --upgraded`): each deck is 4 starter cards, 6 special cards and 4 other cards, and each card is upgraded with p=0.5.
- One fight per Act 1 and Hive encounter: 701 steps, 33 with mismatches. None came from the upgrade logic.
  - 14 were upgraded prompt cards (Brand+, Headbutt+) getting into live decks: the env's `CHOICE_CARDS` filter missed "X+" ids (fixed).
  - 2 were True Grit+'s prompt, unmodeled until this run (fixed).
  - 11 came from random picks: Stampede, Hellraiser after a reshuffle, Cascade's targets and reshuffles, Thrash's eaten card.
  - 3 came from per-id ponytails: two Rampage+ copies sharing a bonus, and both Thrash copies free.
  - 3 were in Hive code from before this task: Slumbering Beetle's Plating in a mid-stun `load()`, and Kaiser Crab facing.
- A fixed deck of True Grit(+), Pillage(+), Second Wind(+), Armaments(+) and starters on the weak Act 1 and Hive encounters (2 fights each): 421 steps, 2 mismatches. Both were Pillage drawing from a fresh reshuffle (now skipped). 40 live prompts were answered (37 True Grit+, 3 Armaments), with no prompt mismatches.
- `sim.validate` now restarts the game and moves on when it stops responding. One earlier pass hung the game's main thread (100% CPU) on a card play against Vine Shambler. The log doesn't say which card it was.

### 2026-11-10: Live play with upgrades

`live.py` now plays upgrades the way the sim does:
- **Upgraded cards are "X+" everywhere the run policy looks.** `/state` already sent `upgraded` for deck, hand and reward cards. Shop cards now send it too, and Slippery Bridge's `atRisk` has the "+". `LiveRun` builds the deck, card offers and shop slots as `id + "+"`. Before this, upgraded deck cards came through as base ids, so the policy saw no upgrades and its Smith mask offered cards that were already upgraded.
- **Rest sites ask the run policy** (decision `"rest"`, the same mask as the sim). The mod's `rest <OPTION> [deck index]` takes an option id, not an index. `rest SMITH <i>` presets `AgentSelector.Next`, so Smith's `FromDeckForUpgrade` prompt takes that deck card without opening the choice screen. Like `NRestSiteButton`, it then calls `NRestSiteRoom.AfterSelectingOption`. The rest details list only enabled options, and Byrdonis Egg's `HATCH` shows up but is never chosen. The game internals are in `docs/game-architecture.md`, "Card upgrades".
- **Card prompts send `upgraded` per option** (`choice.upgraded`, beside the base-id `options` that `choose_discard` matches). Shop removal takes a plain copy first and an upgraded one only when no plain copy is left, as `Run.remove` does. Before, it took the first match in deck order. `AgentSelector.Next` is cleared once a rest option finishes, so an unused Smith card (LIFT or DIG sent with an index, or a Smith that fails) can't answer a later prompt.
- **Armaments' prompt** shows as kind `"upgrade"` (source `ARMAMENTS`), as in the sim, so the combat env masks to the upgradable hand cards. True Grit+'s prompt is kind `"hand"`, as before.
- **`env.py`'s prompt-card guard** (for clients without `simRelics`) now checks every card that opens a prompt, by base id: the three choice cards in any form, plain Armaments and True Grit+. Before, it missed "X+" ids, Armaments and True Grit+.
- **Event rewards:** The Legends Were True's "slowly find an exit" waits on its potion reward before the event finishes. Since 2026-11-06 the mod reported an unfinished event ahead of the rewards overlay, so both live play and `live_check` got stuck there. An event now shows as `rewards` while its rewards screen is on top.

`live_check.py` adds Armaments and Armaments+ in a real fight (the hand and block must match `sim.validate.load` after the same play and pick), Smith, Girya's Lift (the counter and the next fight's Strength), Shovel's Dig, an upgraded card reward with all three Eggs, and removing STRIKE from a deck holding STRIKE+ ahead of STRIKE (the plain copy goes). The rest checks go through `LiveGame.do_rest` with a fixed answer that the policy's mask must allow, and they compare the site's options with `Run.rest_options()`. 23/23 pass (the 16 old checks and 7 new, counting the plain-copy removal), with 0 `[ERROR]` lines in `godot.log`. These ran on scratch models grown from the Act 2 pair with `grow.py --insert-cards`, since the run models in `models/` predate the rest decision (Task 7 grows and trains them).

### 2026-11-10: Live play with colorless cards

The mod now answers the colorless prompt kinds the sim has (`combat_dict()["choice"]`), so the env's prompt actions work live:
- **Prompt kinds come from where the options are.** `AgentSelector` keeps each prompt's max picks (the game's `maxSelect`). If every option is in the hand, the kind is `hand_multi` when more than one pick is allowed and fewer are required (Purity's `FromHand(0, Cards)`), and `hand` otherwise. If every option is in the draw pile, it is `draw` (Secret Weapon, Secret Technique, Seeker Strike). Options in no pile, asked on the player's side with 0 to 1 picks, are `generated` (Discovery's `FromChooseACardScreen(canSkip)`). Knowledge Demon's curse asks the same way on the enemy's side and stays `deck`. A hand prompt with no card play in progress (more `CardPlaysStarted` than `CardPlaysFinished` means a play is running) while EntropyPower is held reports source `ENTROPY`.
- **New commands:** `choose_generated <i>`, `choose_skip` (only when 0 picks are allowed), `choose_draw <ID>` and `choose_done`. `choose <i>` adds one pick to a `hand_multi` prompt. The prompt ends at its max pick, when the hand runs out, or on `choose_done`. While it is open, `/combat`'s hand leaves out the picks so far, as the sim's does, so hand indices match.
- **`choose_draw` takes the bottom-most matching copy.** `FromCombatPile` gives the selector the draw pile sorted by rarity and id. LINQ's `OrderBy` is stable, so copies of one card keep the pile's top-first order. The sim's `choose_draw` takes the first copy in its own pile order, which is bottom-first, so the mod takes the last copy. Taking the first copy (the top-most) left a different draw pile whenever another card lay between two copies.
- **Shops:** `/state`'s shop `cards` is `MerchantInventory.CardEntries`: the 5 character slots, then the 2 colorless ones, as in the sim's `Shop`. `buy card 5|6` buys a colorless slot. `live.py` reads all 7 and maps the colorless ones to `SHOP_COLORLESS_ACTION`.

`live_check.py` adds Discovery (a pick and a skip), Purity (2 picks, then done), Secret Weapon and Thinking Ahead. Each one is played live and in the sim from the same `load()`ed state, through the same `env.step` actions, and the hand (ids and costs), all piles and energy must match. It also adds Hand of Greed's 20 gold from a fatal hit (matching the sim's `gold_gained`) and a shop's colorless slots (ids by rarity, prices within 86 or 172 x 0.95 to 1.05, and a purchase through `LiveGame.do_shop`). `--only <text>` runs just the checks whose name contains it. 31/31 pass (the 23 old checks and 8 new), with 0 `[ERROR]` lines in `godot.log`. Before the mod changes, the 7 new checks failed, and so did "upgraded card reward": an unanswered Discovery prompt wedged the fights after it. Scratch models grown with `grow.py --insert-cards`, as in the entry above.

`sim.validate` answers every prompt kind the same random way on both sides. For Discovery the sim is given the game's offered cards, and for Seeker Strike its random 3. The sim can't pause an autoplayed prompt card or Stratagem's mid-draw pick, so when only the game asks there, the piles aren't compared and no mismatch is reported. Calamity, Entropy and Stratagem are now random-pile powers.

**Live validation** (`python -m sim.validate --colorless --encounters act1,hive --fights 1`): decks of 4 starter cards, 3 other cards and 4 to 8 colorless cards (not Splash or Alchemize), each upgraded with p=0.5.
- First pass: 748 steps, 45 with mismatches. Every colorless card was played. One rule disagreed with the game. The rest were holes in `validate` itself:
  - **`load()` dropped history**, fixed:
    - Gold Axe's play count (`combat_plays` is now in `HISTORY_FIELDS`).
    - Bolas and Thrumming Hatchet played earlier in the turn, found again by id.
    - Hidden Gem's Replay, which goes on a random card, so the sim's pick isn't the game's. `/combat` now sends each card's `replay` (`GetEnchantedReplayCount()`), and `load()` reads it.
    - Prep Time's Vigor (a `RELIC_POWERS` entry, which `load()` skipped).
    - An instanced power the previous step's sim didn't have, such as a Rolling Boulder that a random autoplay played. It is now taken from `/combat`, with default counters. One such miss used to break the rest of a fight.
  - **Random effects with no skip rule**, now skipped:
    - Mayhem's turn-start autoplay after a reshuffle, and its random targets.
    - Volley's random targets.
    - Jackpot, Jack of All Trades and Anointed's random cards.
    - Beat Down and Catastrophe's random autoplays.
    - A fight ending on a random hit.
  - **Stun before the enemy's turn:** a stun that lands before the enemy acts (The Bomb breaking the Beast's Plow) leaves the "move just performed" in the log wrong. The sim's own next move now also counts as legal.
  - **The rule that disagreed:** The Gambit played twice showed Amount 2 live, 1 in the sim. `PowerCmd.Apply` adds to the Amount for every StackType, so the sim no longer caps `PowerStackType.Single` powers at 1 (see `game-architecture.md`).
  - **Known:** 2 mismatches came from Cascade's reshuffle and Stampede's random pick. 1 was a status that Entropy transformed into Burn, which the sim doesn't have (Task 3's ponytail).
- Second pass, with those fixes: 765 steps, 4 with mismatches.
  - 1 was Mayhem's random target, now skipped.
  - 2 found a second rule that disagreed: a Slumbering Beetle woken by a hit keeps its Plating until its STUNNED move. `SlumberPower` stuns it with `WakeUpMove` as the stunned move, and that move removes Plating. The sim removed Plating at once (now fixed, with a test).
  - 1 came from validate: Stomp cost 1 more live than in the sim after Catastrophe had autoplayed random cards earlier in the turn. The game counted 1 Attack and 3 Skills, while the sim's carried history had 2 and 2. `load()` now takes the turn's Attack and Skill counts from `/combat`'s `relicCounters`.
- Third pass, after review fixes: **783 steps, 0 with mismatches**. The game hung once after a Prep Time play against Knowledge Demon, and validate restarted it. The cause isn't in the log.

Review fixes:
- **Entropy after Armaments:** an Entropy prompt at the start of a turn showed as `upgrade` (source ARMAMENTS) when the last card played on the previous turn was Armaments. The mod now treats the last play as a prompt's source only while that play is still running (`CardPlaysStarted` count > `CardPlaysFinished` count). A live_check covers it.
- **No resent `exec`:** `AutoSpireClient` no longer resends an `/exec` POST after a read timeout or HTTP error, since the command may already have run (a second `fight`, `buy card` or multi-pick `choose`). It retries only a failed connection. GETs retry as before.

### 2026-11-15: Live play with every potion

All 48 potions now work in live play, in and out of combat. The combat env never masked potions live: `/combat` has sent `potionSlots` since 900f7cd, and only a stale comment said otherwise. `live.py` drinks between fights through `potion <slot>` and reads `run.potions` back from `/state`. Live checks cover this for Fruit Juice and Entropic Brew.

Mod changes (`AutoSpireRun.cs`):
- **A potion's prompt names the potion as its source.** `potion <slot>` records the potion it drinks (`RunBridge.PotionInUse`) until its `ExecutionFinished`. A prompt reports `source` = the potion id while three things hold: its `HasBeenRemovedFromState` is set (`OnUseWrapper` has started), a `UsePotionAction` is the `ActionExecutor`'s running action, and no card play is in progress. A card that Distilled Chaos autoplays names itself: live, an autoplayed Burning Pact's prompt reads `BURNING_PACT`. A use whose `OnUse` threw (no `ExecutionFinished`) can't label later prompts. A queued or cancelled use never counts, and the record is cleared on `newrun` and `drop_potion`. `CardSelectorPrefs` carries no source, and `ICardSelector` gets no context.
- **The choice dict sends `left` and `slots`, as the sim's does.** `left` is the picks left on a `hand_multi`. Gambler's Brew and Ashwater allow 999999999 picks, which counts as the hand they were asked with. `slots` lists the hand indices on offer for `hand` and `hand_multi` prompts, and Touch of Insanity offers only cards that cost energy. The env mask opens only those slots.

`live_check.py` adds 14 checks. Each one stages potions with `potion <ID>`, then plays the live game and the sim from the same `load()`ed state through the same `env.step` actions. Before each action both must show the same prompt (kind, source, picks left) and the same action mask:
- Attack Potion (a pick and a skip), Gambler's Brew and Ashwater (2 picks, then done), Touch of Insanity (Anger and a Wound in hand aren't offered), Droplet of Precognition and Liquid Memories. Hand ids and costs, all piles and energy must match.
- Clarity's hand sizes over the next 4 turns (6, 6, 6, then 5).
- Gigantification on Twin Strike: both hits tripled (30), then the power is gone.
- Fairy in a Bottle after a lethal hit, after Fruit Juice: the heal truncates (25 at a fresh run's 85 max HP, not 26). The slot empties and the fight goes on.
- Snecko Oil: 10 cards, every cost 0 to 3.
- Entropic Brew in a fight beside a held potion: both open slots fill.
- Fruit Juice and Entropic Brew on the map, through `LiveGame.do_map` with the run policy's drink action.
Before the mod change, the 7 prompt checks failed (no `source`), and so did Purity (no `left`). The other 7 passed on the old mod: those mechanics needed no bridge change, and the sim already matched the game. A failed check now answers any prompt it left open, so one failure no longer wedges the checks after it.

Harness fixes found by the full run:
- **A staged fight's rewards screen stays on the overlay stack, under the map too.** The debug `event` opens beneath it, so the screen reads `rewards`, and all 10 event checks timed out. The HEAD mod fails the same way, so this was not a regression. 2a's 31/31 didn't hit it, and why isn't known. Entering a room with `room` clears the stack, so `open_event` and `open_shop` now pass through a shop first.
- `open_shop` waits for the +999 gold to land. Before, the colorless purchase check could read the gold first and count the +999 as the purchase.
- Gigantification, Fairy and Snecko read the run's Strength, max HP and Unplayable cards from earlier checks (Girya, events) instead of assuming a fresh run.
- A draw prompt holding an unmodeled card (Spoils Map, from The Legends Were True) is compared with that card as the sim's Wound. Shovel's Dig compares base ids, since the dug relic can upgrade cards on pickup.

**A sim rule the live game corrected:** Liquid Memories made every Defend in hand free, while live only the picked copy was. `SetToFreeThisTurn` is `SetThisTurnOrUntilPlayed(0)` on that card, so free this turn is now per copy (`CardCopy.cost_override`, as Snecko Oil's costs) everywhere the sim used it. The rule is in `game-architecture.md`, "Potions".

**Live validation** (`python -m sim.validate --potions 3 --encounters act1,hive --fights 1`): each fight holds 3 potions, staged in turn so that every potion but Fairy in a Bottle comes up. The random policy drinks one 15% of the time (at a random enemy for targeted potions). `diff` now also compares potion slots. Snecko Oil, Orobic Acid, Bottled Potential and Distilled Chaos skip the pile comparison, and Entropic Brew skips the slots. After Snecko Oil, the rest of that turn loads the game's hand costs.
- First pass: 927 steps, 4 with mismatches. All 4 were holes in `validate`, now fixed:
  - Two came from a Touch of Insanity card in the draw or discard pile. It costs 0 for the combat, and `load()` read costs only in the hand. Now a 0-cost card outside the hand loads as free for the combat.
  - Flex Potion's and Speed Potion's temporary Strength and Dexterity weren't loaded (`FlexPotionPower`, `SpeedPotionPower`).
  - Havoc playing from a fresh reshuffle is random, as Cascade's is (now skipped).
- Second pass: **1090 steps, 2 with mismatches**. All 47 drinkable potions were drunk. Neither mismatch involved a potion:
  - Thrash's eaten card, a known random pick.
  - Pillage against Entomancer, where live drew one more card than the sim. Both sides follow the source (`Pillage.OnPlay`: the hit's `AfterDamageReceived` runs Personal Hive, which adds Dazed at `CardPilePosition.Random` in the draw pile, then the draws). The sim's Dazed landed on top and stopped Pillage after 1 draw; the game's landed lower. It is random, so validate now skips piles when an Attack that draws (Pillage, Pommel Strike) is played into Personal Hive. A sim test pins the order.
  - The game also hung once on an end turn against Fogmog, holding Bash and Dazed. Validate restarted it, and the log doesn't say why.

### 2026-11-21: Live play with relics, Neow and the Ancients (plan 2c, Task 6)

**The shipped game was newer than `decompiled/`.** `sts2.dll` was patched on 2026-11-20; `decompiled/` is from 2026-09-15 and the main checkout's copy is still that old. The live Neow offered DOWSING_ROD, which the sim and the decompile did not know. A fresh decompile (ilspycmd into a scratch dir) differs from `decompiled/` in about 550 files under `Models.*` (relics, events, cards, monsters; many only a signature change). The ones the relic work depends on, now in the sim:
- Neow: 10 curses (Dowsing Rod, Neow's Sacrifice added), and Neow's Sacrifice removes Phial Holster and Lost Coffer from the positives. Both new relics are inert in the sim, which is no easier than the game: Dowsing Rod (`DowsingRod.cs:21`) adds an unplayable quest card that `Dowsing.cs` turns into Abundance after 5 Unknown rooms, a dead card for a while and then a card, so the game nets a gain; Neow's Sacrifice (`NeowsSacrifice.cs:27-30`) gives Ambergris (heal 50%, left out) and the Guilty curse, which the sim does add (gone after 5 combats).
- Darv: 11 sets. Ectoplasm and Sozu are Act 2 only; Philosopher's Stone and Velvet Choker are Act 2 or later (they were Act 3 only).
- Orobas: Sand Castle moved to the second pool.
- The other patched rules (Seal of Gold, Toasty Mittens, Unsettling Lamp, Pendulum, Lasting Candy, Brightest Flame, Relax) are in `docs/game-architecture.md`, "Relics, Neow and Ancients". Regalite, Diamond Diadem, Signet Ring, Fur Coat and Hand Drill changed too and aren't modeled. Cards, powers and encounter tags were re-synced on 2026-11-28 (below).

**Mod** (`AutoSpireRun.cs`):
- A relic's deck prompt (Precise Scissors, Pomander, New Leaf, Dolly's Mirror, Pael's Tooth, ...) reports the relic as `source`, read from the stack in `GetSelectedCards` (its `AfterObtained` runs synchronously up to the prompt, also when added with the console's `relic`). Out of combat only. Such a prompt is answered one card at a time with `choose_deck <option index>` and hides picks already made from `options`; `left` is the picks still due.
- `/state` has `details` on the card reward screen: `cards` and `alts` (`Skip`, `REROLL` for Driftwood, `SACRIFICE` for Pael's Wing). `pick <n>` takes card n, or button `n - cards.Count`.
- Toasty Mittens' turn-start prompt is a `hand` prompt from `TOASTY_MITTENS`.
- The console has `relic remove <ID>`, which the checks use to keep relics from piling up.
- The game had set AutoSpire to disabled in `settings.save` (`mod_list[].is_enabled`); with the game closed, setting it back to true loads the mod.

**live.py:** Neow and an Act 2 Ancient (`details.options[].relic`, all three known to the sim) use the `"ancient"` decision; relic deck prompts use `"deck"`; the card reward screen asks `"pick"` itself (reroll, sacrifice, the 4th card, skip); Kindle is a rest action. An Ancient with a relic the sim doesn't know falls back to the first safe option as before.
**live_check.py:** the run model in `models/` predates the larger observation, so the checks now answer their own decisions (`FirstLegal`) until Task 7 retrains. New checks: Neow at the run start, Pael's, Orobas's and Darv's options against the sim's pools, a deck prompt of each kind (sim and game compared on offered cards, count and the deck afterwards), Snecko Eye, Runic Pyramid, Toasty Mittens, Seal of Gold, Pael's Tears, Pumpkin Candle's Kindle, Driftwood's one reroll, a potion in slot 5, Sozu's refusal.

**Live validation with relics** (`python -m sim.validate --relics 2 --encounters act1 --fights 1`): each fight starts with 2 random modeled combat relics (added with `relic` before `fight`, removed after; not Toolbox, Gambling Chip, Toasty Mittens, Biiig Hug, Potion Belt, Petrified Toad). `load()` now reads `simRelics`, gold and the relic hook counters (`attacks_done`, `attacks_last`, ... carried like the other history fields). Three harness holes showed first and are fixed: Kusarigama, Art of War and Ripple Basin (counters not loaded), Seal of Gold (gold not loaded), and Snecko Eye (random costs: hand costs aren't compared, the live costs are loaded). Prior run: 431 steps, 15 with mismatches, none from a relic except one unexplained step (Forgotten Ritual's energy with Runic Pyramid). The rest are cards the 2026-11-20 patch changed (Setup Strike +3 Strength, Rend, Taunt's block, Ashen Strike, Expect a Fight; a diff of `Models.Cards` lists about 280 changed files) and Seeker Strike's random pick with Kusarigama's random target (now skipped).

**Card drift the relic runs showed** (Setup Strike, Rend, Taunt, Ashen Strike, Expect a Fight, Forgotten Ritual) is resolved by the 2026-11-28 re-sync below.

**Mod notes:** a relic's deck prompt (source from the stack) is now a one-at-a-time prompt (`Multi`) whenever it takes more than 1 card, even when min == max (Precarious Shears, Empty Cage, Pael's Tooth); the old rule treated only min < max that way. A prompt whose relic isn't on the stack (asked after an await) has `source` null and gets live.py's first-option answer; the mod prints `[WARN] AutoSpire: out-of-combat deck prompt with null source` to godot.log (shop removals and event grids print it too). `/state` `details` on the card reward screen is null if the screen's private fields can't be read.

### 2026-11-28: Cards, powers and encounter tags re-synced to the 2026-11-20 patch

`decompiled/` in the main checkout is now the 2026-11-20 game (the 2026-09-15 copy is kept outside the repo at `~/projects/sts2-rl-bot/decompiled_2026-09-15`). The rules that changed are in `docs/game-architecture.md`; the triage of every changed file is in `docs/superpowers/specs/2026-11-28-patch-resync-design.md`.

**Live validation after the re-sync** (`sim.validate --deck ...`, decks of the changed cards):
- Base copies (Colossus, Crimson Mantle, Demon Form, Expect a Fight, Forgotten Ritual, Mangle, Pact's End, Rampage, Rend, Setup Strike, Taunt, Howl from Beyond, Primal Force, Ashen Strike, Juggling) on the weak encounters: 111 steps, 0 mismatches. The same deck upgraded: 106 steps, 0 mismatches.
- A focused deck (Expect a Fight, Mangle and Ashen Strike, base and upgraded, with True Grit and Burning Pact to fill the exhaust pile, Setup Strike and Inflame for Strength, Juggling) over every Act 1 encounter: 410 steps, 0 mismatches. With 2 random relics per fight: 444 steps, 2 mismatches, both Mummified Hand's random pick of which card turns free (two Mangles in hand), a relic RNG the harness can't sync, not a card rule.
- **Ashen Strike:** its file only has the `FromCard` refactor and it played without a mismatch in all of the above, with cards in the exhaust pile. The drift the 2026-11-21 relic runs attributed to it isn't reproduced; it most likely came from a patched card in the same fight (Expect a Fight's or Forgotten Ritual's energy, now fixed).
- **live_check.py** with the r2c models: 60/63 in one full pass; the 3 failures (Fairy in a Bottle, Fruit Juice on the map, potion slot 5) found 2 extra potion slots left over from an earlier check (the run ended with only Burning Blood but 12 slots; a slot relic's slots stay after `relic remove`), and all 3 pass on a fresh run (`--only "Fruit Juice|Fairy|potion slot 5"`, 3/3). A check-isolation gap in the harness, not a rule change.

### 2026-11-29: Enchantments live (plan 2026-11-28-enchantments)

**Mod:** `SerializeCard` reports `enchantment` (its `Id.Entry`, the sim's names), `enchantmentAmount`, `enchantmentDisabled` (Status Disabled: Swift, Sown, Glam fired this combat) and `enchantmentExtra` (Momentum's private `_extraDamage`, by reflection); the card reward screen's cards carry `enchantment` / `enchantmentAmount` (Wing Charm, Silken Tress). An enchanting relic's prompt is a "deck" prompt with the relic as `source`, answered one card at a time (`choose_deck`) or ended early with `choose_done` (Gnarled Hammer, Kifuda: 0-3).

**live.py:** `_cid` carries a card's enchantment; an enchanting relic's prompt is the run policy's "deck" decision (`ENCHANT_DONE` ends a 0-minimum one); Pael's Growth's rest option is `REST_CLONE`. `client.set_deck` treats an enchanted copy as different and rebuilds it plain.

**Checks:** `live_check.py` has 11 new checks, all passing: each enchanting relic's prompt (cards on offer and the enchanted deck afterwards match the sim), Pael's Growth's Clone 4 and its CLONE rest option, Pael's Claw (and a Goopy Defend in a fight: Block 5, exhausted, the deck card's amount 1 -> 2) and Nutritious Soup on obtain, Wing Charm's and Silken Tress's enchanted card rewards, Mystic Lighter on a Sharp Strike (6 + 1 + 9). A full pass is 72/74: Gigantification on Twin Strike and Fairy in a Bottle fail only after other checks (both pass alone), the same state leak between checks as the potion slots. `sim.validate --enchant 2 --new-cards --encounters act1 --fights 1` stages enchantments on hand cards with the console's `enchant <ID> <amount> <hand-index>`: 390 steps, 0 mismatches, all 11 stageable enchantments staged.

**Game quirks found:** the console's `enchant` on a combat copy leaves its deck card unenchanted, and the game's `Goopy.AfterCardPlayed` then throws a NullReferenceException on `DeckVersion.Enchantment` (the play is lost), so validate never stages Goopy; Goopy is checked through Pael's Claw. Slither's cost is random on draw, so validate loads the live costs when a hand card has it (as for Snecko Eye).


### 2026-11-30: All 21 Act 1 events live (plan 2026-11-29-act1-events)

**Mod:** an event's own card prompt (a transform, removal, upgrade or enchant it opens, and Brain Leech's and Room Full of Cheese's card grids) is tagged with the event id when no relic is on the stack (`AgentSelector.EventInRoom`), so it is answered one card at a time like a relic's. `/state`'s event details add `cardTypes`: The Future of Potions' rolled card type per held potion (its private `_cardTypes`).

**live.py:** every modeled event with 2-3 options asks the run policy, with each option's `Option` built from the event's rolled vars and locked / kills flags (`_event_opts`). The chosen option is remembered (`event_choice`), so its prompt goes through the "deck" decision and its grid through the "grid" decision. A page with one option (Dense Vegetation's Fight, Self Help Book's leave) is taken without asking. Dense Vegetation's fight plays as a normal fight, and its Monster-room rewards follow.

**Checks:** `live_check.py` checks every option of the 16 newer events (HP, max HP, gold, relic and deck changes match the option's `Option`), Tablet of Truth through 2 Deciphers and Give Up, the teas and Chosen Cheese across two fights, Peck, Toric Toughness and Spore Mind against the sim, and the 6 shared events again after `act 2`. A full pass is 114/121: Clarity's hand sizes fail only after other checks (it passes alone, the known state leak), and the 6 enchant-prompt checks failed on a test-side tuple fixed after the pass (they pass alone). `sim.validate --deck` with Peck, Toric Toughness (both upgraded and not), Spore Mind and Poor Sleep over the Act 1 encounters: 546 steps, 0 mismatches.

**Correction found live:** Dense Vegetation's fight gives a Monster room's normal rewards (10-20 gold, a potion roll, a card offer). `EnterCombatWithoutExitingEvent`'s `extraRewards` are in addition to them, and `DenseVegetationEventEncounter` keeps `ShouldGiveRewards`. The sim had dropped them.

### 2026-12-10: The 16 Act 2 events live (plan 2026-12-10-act2-events)

**Mod:** `/state`'s event details add each option's `models` (the relic and potion ids its hover tips carry: `HoverTip.CanonicalModel`) and the event's `relicFields` (its private relic fields: Relic Trader's `_ownedRelics` / `_newRelics`, Wongos' `_featuredItem`). Ranwid's potion and relic and Stone of All Time's potion live only in option closures, so the hover tips are the only place to read them; Doll Room's dolls are read the same way.

**live.py:** `_act2_event_opts` builds the same `Option`s as `Run.start_event` / `choose_event` for the 16 events, pages included (Colossal Flower's digs from its first option's key, Doll Room's and The Lantern Key's second page). A named relic the sim doesn't model reads as a bag relic (gained) or none (lost). The policy's 4th option (`EVENT_4`, Wongos' Leave) maps to option 3. The shop's `SHOP_THROW` drinks the Foul Potion with `potion <slot>` (the game's out-of-combat use at a merchant gives 100 gold). The Lantern Key's `SpecialCardReward` is offered to the run model as a 1-card pick, as in the sim.

**Checks:** `live_check.py` checks every option of the 16 events (relic trades, bag relic counts, the potion, the downgrade, Infested Automaton's card), Colossal Flower through 2 digs to Pollinous Core, The Lantern Key's knight (101 HP, Strength and Plating 6) and its key, the 4 combat relics, Vigorous and Corrupted, the 4 event cards and Foul Potion against the sim, the shop throw, Bing Bong on a card reward and the Mystery Ticket's 3 relics on the 5th fight: 55/55. A full pass is 165/166: Fairy in a Bottle fails only after other checks (it passes alone, the known state leak). Every new piece matched the game on first contact; the failures were in the checks (bag relics left over from earlier events; Bowler Hat's +25% gold showed it). `sim.validate --deck` with the 4 cards (upgraded and not), `--relic-pool` of the 4 relics and `--enchant-pool` of the 3 enchantments (new flags) over the Act 1 encounters: 278 steps, 0 mismatches, after three harness fixes: live costs are loaded for the round after Enlightenment and for the combat after Enlightenment+ (only costs show its cut), Pollinous Core's `TurnsSeen` is loaded at a fight's start (it is already 1 after the first draw), and Metamorphosis's random Attacks skip the pile comparison.
