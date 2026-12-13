# Act 3 (the Glory): map, act change, run/live plumbing — research notes

Read-only research, 2026-12-13. Paths under `decompiled/` are relative to the repo root. "Sim" = `agent/sim/`.
Retrain 4 runs from its own frozen worktree on the current obs layout: do all Act 3 work in a separate worktree
and do not change `OBS_DIM` / `ALL_BOSSES` / `ANCIENTS` in the checkout the retrain imports.

## 0. How Act 2 was added (what to copy)

- `Run.next_act` (`agent/sim/act.py:1066-1081`): sets `act = 1`, `generate_map(rng, hive=True)`, node = map.start, pools (`HIVE_NORMALS/ELITES`,
  `HIVE_EVENT_ALLOWED`), `encounter_queue(rng, 14, 2, HIVE_WEAK, HIVE_NORMALS, HIVE_ELITES, HIVE_BOSSES)`, shuffled events, fresh `UnknownOdds`,
  `hp = max_hp`, Ancient from `["OROBAS","PAEL","TEZCATARA"] + ["DARV"]*(random<0.5)` with options from its own rng. It is hard-coded to Act 2.
- `Run._win` (`act.py:1016`): `if room == "Boss" and self.act == 1: return []` is the end of the sim's run.
- `RunPolicyEnv.after_fight` (`run_env.py:273-279`): `if self.run.act == 1: done = cleared = True`; else `acts_cleared += 1; run.next_act()`.
- `generate_map(rng, hive=False)` (`sim/map.py:118`): `last_row = LAST_ROW - hive` (15 -> 14), rests `gaussian(6 if hive else 7, 1, 6, 7)`,
  unknowns `gaussian(12,1,10,14) - hive`. Treasure row = `last_row + 1 - 7`; rest row = `last_row`. MapPathPruning/PostProcessing skipped (ponytail).
- Events: `HIVE_EVENT_ALLOWED` (`sim/events.py:96`) lists every event allowed in that act incl. unmodeled ones; `start_event` leaves `self.event=None` for an
  event not in `MODELED_EVENTS` = empty room (`act.py:688-691`). Unmodeled events keep their real `IsAllowed`, so they use up a "?" and the odds of
  meeting a modeled one stay right. Live: unmodeled event -> `_fallback_option` (leave if allowed else first safe option) (`live.py:416-419`).
- Doc: `docs/game-architecture.md` "Act 2 (the Hive)" says "the sim runs on through the Hive, and its run ends at the Act 2 boss" — must be rewritten.

## 1. Map (Glory vs Hive vs Overgrowth)

Source: `Glory.cs`, `Hive.cs`, `Overgrowth.cs`, `ActModel.cs`, `Map/StandardActMap.cs`, `Map/MapPointTypeCounts.cs`.

| | Overgrowth | Hive | Glory | cite |
|---|---|---|---|---|
| BaseNumberOfRooms | 15 | 14 | **13** | Overgrowth.cs:47, Hive.cs:47, Glory.cs:43 |
| rooms rows / boss row | 1-15 / 16 | 1-14 / 15 | **1-13 / 14** | `_mapLength = rooms+1`; boss at `GetRowCount()` StandardActMap.cs:104-108 (GetNumberOfFloors = rooms+2, ActModel.cs "GetNumberOfFloors") |
| NumberOfWeakEncounters | 3 (default) | 2 | **2** | ActModel.cs `NumberOfWeakEncounters => 3`; Hive.cs:45; Glory.cs:41 |
| rest count | `NextGaussianInt(7,1,6,7)` -> 6..7 | `NextGaussianInt(6,1,6,7)` -> 6..7 | **`NextInt(5,7)`: uniform 5 or 6** (max exclusive, Rng.cs:95-103) | Overgrowth.cs:136, Hive.cs:~118, Glory.cs:112 |
| unknown count | `StandardRandomUnknownCount` = `NextGaussianInt(12,1,10,14)` | that - 1 | **that - 1** | MapPointTypeCounts.cs:~25, Glory.cs:113 |
| elites / shops | 5 / 3 | same | same (A0) | MapPointTypeCounts.cs (`NumOfElites` 5, `NumOfShops` 3) |

Everything else is shared `StandardActMap`, no Glory override (`ActModel.CreateMap` -> `StandardActMap.CreateFor`, ActModel.cs; seeded `act_{index+1}_map`):
- 7 columns, 7 paths; row 1 all Monster; row `rowCount-1` (= last room row, 13) all RestSite; treasure row = `GetRowCount() - 7` = **row 7** (boss row 14 - 7), all Treasure
  (StandardActMap.cs `AssignPointTypes`; elites instead of treasure only when `shouldReplaceTreasureWithElites`, the Warden ascension; `RunManager.GenerateMap` passes `false`, RunManager.cs:818).
- Rules: no RestSite/Elite below row 6; no RestSite in rows >= `_mapLength - 3` (= `last_row - 2` = row 11 for Glory); Elite/RestSite/Treasure/Shop not adjacent to same type;
  RestSite/Monster/Unknown/Elite/Shop not siblings (StandardActMap.cs `IsValidFor*`). The sim's `_valid` already takes `last_row`.
- Row 0 is the Ancient (`StartingMapPoint.PointType = Ancient`) in every act (StandardActMap.cs end of `AssignPointTypes`).
- `ShouldReplaceTreasureWithElites` ascension-only: ignore. Second boss: Double Boss ascension only (`RunManager.GenerateRooms` RunManager.cs:761): ignore at A0.
- `SetActInternal` resets `Odds.UnknownMapPoint.ResetToBase()` per act (RunManager.cs:1383-1386): sim already makes a fresh `UnknownOdds()`.

**generate_map change:** replace `hive: bool` with the act index `act` (0/1/2): `last_row = 15 - act`; `unknowns = gaussian(12,1,10,14) - (act > 0)`;
rests = `gaussian(7,1,6,7)` / `gaussian(6,1,6,7)` / `rng.randint(5, 6)`. Keep draw order rest-then-unknown as in the game (Glory draws one uniform for rests, then the gaussian).
Callers: `act.py:368` (Run init), `act.py:1070`; no others (`BOSS_ROW`/`ROOM_TYPES` imported by run_env only). Glory has 1-2 fewer rests than Hive, one fewer room -> a harder act, so nothing here can make it easier.
Treat `hive=True` callers/tests (`sim/test_act.py:607-623`) as `act=1`.

## 2. Encounter pools (Glory.GenerateAllEncounters, Glory.cs:~70-92; ActModel.GenerateRooms, ActModel.cs)

- 18 encounters. Weak (`IsWeak`): `DevotedSculptorWeak`, `ScrollsOfBitingWeak`, `TurretOperatorWeak` (3; only 2 are drawn).
  Regular (Monster, non-weak, 9): `AxebotsNormal`, `ConstructMenagerieNormal`, `FabricatorNormal`, `FrogKnightNormal`, `GlobeHeadNormal`,
  `OwlMagistrateNormal`, `ScrollsOfBitingNormal`, `SlimedBerserkerNormal`, `TheLostAndForgottenNormal`.
  Elite (3): `KnightsElite`, `MechaKnightElite`, `SoulNexusElite`. Boss (3): `QueenBoss`, `TestSubjectBoss`, `AeonglassBoss`.
  RoomType/IsWeak checked in each `Models/Encounters/*.cs`. Ids in sim style: `DEVOTED_SCULPTOR_WEAK`, `SCROLLS_OF_BITING_WEAK/NORMAL`, `TURRET_OPERATOR_WEAK`,
  `AXEBOTS_NORMAL`, `CONSTRUCT_MENAGERIE_NORMAL`, `FABRICATOR_NORMAL`, `FROG_KNIGHT_NORMAL`, `GLOBE_HEAD_NORMAL`, `OWL_MAGISTRATE_NORMAL`, `SLIMED_BERSERKER_NORMAL`,
  `THE_LOST_AND_FORGOTTEN_NORMAL`, `KNIGHTS_ELITE`, `MECHA_KNIGHT_ELITE`, `SOUL_NEXUS_ELITE`, `QUEEN_BOSS`, `TEST_SUBJECT_BOSS`, `AEONGLASS_BOSS`. (Boss id shows up live as
  `rs.Act.BossEncounter.Id.Entry`, `mod/AutoSpire/AutoSpireRun.cs:170`, so these names must match what the mod sends.)
- Queue: 2 weak (from a refilling bag), then 13-2 = 11 regular (bag of 9 refills once), elites: 15 draws from a bag of 3 (ActModel.GenerateRooms).
  Sim call: `encounter_queue(rng, 13, 2, GLORY_WEAK, GLORY_NORMALS, GLORY_ELITES, GLORY_BOSSES)` — works unchanged.
- No-repeat (`AddWithoutRepeatingTags`, ActModel.cs): not equal to the previous entry and no shared `EncounterTag`; falls back to any bag item. The "previous" is the last of the whole
  list, so the first regular can't share a tag with the 2nd weak. Tags in Glory: `Scrolls` (ScrollsOfBitingWeak and ScrollsOfBitingNormal), `Knights` (KnightsElite). **Add to `TAGS`
  (`act.py:68`)**: `SCROLLS_OF_BITING_WEAK`/`_NORMAL` -> {"Scrolls"}, `KNIGHTS_ELITE` -> {"Knights"}. All other Glory encounters have no tags (grep of `Tags =>` in the 18 files).
- Boss: `_rooms.Boss = rng.NextItem(AllBossEncounters)` — uniform among 3 (ActModel.cs GenerateRooms). `BossDiscoveryOrder` (Queen, Test Subject, Aeonglass; Glory.cs:14-19) only applies in
  `ApplyDiscoveryOrderModifications`, called only when `ShouldApplyTutorialModifications()` (RunManager.cs:757, :773-790: standard game mode, not test mode): the FIRST boss in that
  order the profile hasn't seen (`HasSeenEncounter`) replaces the roll. Sim: uniform `rng.choice`, as for Hive. Live: see open questions (profile may force Queen first).
- Rewards of these fights: `MinGoldReward/MaxGoldReward` is by RoomType only (Monster 10-20, Elite 35-45, Boss 100) (EncounterModel.cs:64-104): same as Acts 1-2.

## 3. Act change Act 2 -> Act 3

- `RunManager.EnterNextAct` (RunManager.cs:1308-1332): if `CurrentActIndex >= Acts.Count - 1` -> Architect event (see 4); else `EnterAct(CurrentActIndex + 1)`. `Acts.Count` = 3
  (`ModelDb.ActsByIndex`: index 0 Overgrowth/Underdocks, 1 Hive, 2 **only Glory** — Glory.cs:45, Hive.cs:49, Underdocks.cs:44). So Act 3 is always Glory.
- `EnterAct` -> `SetActInternal` (RunManager.cs:1344-1390): `CurrentActIndex = n`, new map (`GenerateMap`), unknown odds reset, then a `MapRoom`. No HP/relic/gold/deck change here.
  The heal is the Ancient: `AncientEventModel.BeforeEventStarted` heals `MaxHp - CurrentHp` (x0.8 only with WearyTraveler ascension) for every Ancient (AncientEventModel.cs:172-190). Same as Act 2: `hp = max_hp`.
- Ancient placement: row 0 of every act; `rooms.Ancient = rng.NextItem(GetUnlockedAncients(...).Concat(_sharedAncientSubset))` (ActModel.cs end of `GenerateRooms`).
  Glory's own: **Nonupeipe, Tanx, Vakuu**, all unlocked (`Glory.GetUnlockedAncients`, no epoch gate; Hive gates Orobas). Other agents write their options; plug points listed in section 7/8.
- Darv (the only shared Ancient, `ModelDb.AllSharedAncients`, ModelDb.cs:189) is dealt at run start in `RunManager.GenerateRooms` (RunManager.cs:743-752): shuffle shared list; for each act after the
  first `count = NextInt(list.Count + 1)`, take `count`, remove them from the list. With one shared Ancient: Act 2 gets Darv with p = 1/2 (sim already models that). **Act 3 gets Darv only if Act 2 didn't:
  P = 1/2 x 1/2 = 1/4, and never in both.** Sim `next_act` must remember "Darv used in Act 2" (e.g. `self.darv_used`) and use `["NONUPEIPE","TANX","VAKUU"] + ["DARV"]*(not used and random<0.5)`.
  Darv's relic sets by act (Darv.cs:180-197): Ectoplasm and Sozu only at act index 1; Philosopher's Stone, Velvet Choker at >= 1; the rest always. Sim `DARV_SETS` (`sim/relics.py:55-59`) already encodes this with `run.act`
  (act 2 drops Ectoplasm/Sozu, keeps Stone/Choker) — only needs `run.act == 2` set before `ancient_options`.
- Carry over (as Act 2): deck, relics, potions, gold, `card_odds` (rarity offset), `potion_odds`, `removals`, `relics`, `relic_state`, `RelicBags`, `events_seen` (the game keeps `VisitedEventIds` across acts,
  RoomSet.cs `EnsureNextEventIsValid`; RunState.cs `AddVisitedEvent`). Reset: map, node, `unknown_odds`, `last_room`, `shop`, queues, event list, `events_visited`.
- Relics with act hooks: Lava Rock only act index 0 (LavaRock.cs:48; sim `act.py:1026` already `act == 0`); Amethyst Aubergine / rewards skip on the last boss (AmethystAubergine.cs:39); Fur Coat / Golden Compass / Spoils Map
  track their own act index (unmodeled or inert in the sim; making them inert only hurts).
- **Act 2 boss rewards once an act follows**: `RewardsSet.WithRewardsFromRoom` returns NOTHING only when `CurrentActIndex >= Acts.Count - 1` (RewardsSet.cs:88); for a non-final boss the usual Boss branch applies.
  The sim already has this branch for the Act 1 boss (`act.py:1021-1031`: `roll_potions` if `potion_odds.roll`, Lava Rock x2 relics only act 0, all-Rare card offer via `offer(boss=True)`, gold 100 gained earlier).
  So the change is `self.act == 1` -> `self.act == LAST_ACT (2)` and nothing else: the Act 2 boss will then hand out the Act 1-style rewards. Hive boss in `run_env` also yields `reward += CLEAR_REWARD` already (every boss).
  `run_env.after_fight` then `acts_cleared += 1; run.next_act()` for acts 0 and 1, `done = cleared = True` at act 2.

## 4. End of run (what beating the Act 3 boss does)

- Final boss: `WithRewardsFromRoom` skipped -> **no gold, no potion, no cards, no relic** from the boss (RewardsSet.cs:88; Amethyst Aubergine also skips, AmethystAubergine.cs:39).
  `CombatManager` sets `WinTime` when the last-act boss is won (CombatManager.cs:1337). Sim already returns `[]` at the last boss.
- The rewards screen's proceed (`NRewardsScreen.OnProceedButtonPressed`, Nodes.Screens/NRewardsScreen.cs:572-586) sets the local player ready -> `ActChangeSynchronizer.MoveToNextAct` (ActChangeSynchronizer.cs:80-92)
  -> `EnterNextAct` -> at the last act enters `EventRoom(TheArchitect)` (RunManager.cs:1316-1328).
- **No Act 4, no further map, no real fight.** `TheArchitect` (`Models/Events/TheArchitect.cs`) is the victory room: `AbstractRoom.IsVictoryRoom` is true for its EventRoom (AbstractRoom.cs:37-45).
  Its `CanonicalEncounter` is `TheArchitectEventEncounter` (a single `Architect` monster, RoomType Monster) but only for the scripted attack animation (`AnimPlayerAttackIfNecessary`, score-based damage numbers, TheArchitect.cs:~358+); the
  flow is dialogue lines ("Continue"/"Respond" options, `ThatWontSaveToChoiceHistory`) then a "PROCEED" option bound to `WinRun` (TheArchitect.cs:328-358) -> `RunManager.WinRun` -> `OnEnded(isVictory: true)` (RunManager.cs:1335-1342).
  `NGameOverScreen` reads `win = CurrentRoom.IsVictoryRoom` (NGameOverScreen.cs:435). `EnterNextAct` throws if called at a victory room (RunManager.cs:1319-1322).
- Therefore the sim's end is right: a win at the Act 3 boss = `cleared`. The Architect screens only matter live (the bot can stop at the combat win as it does now, `live.py:574`, or click through to confirm victory).
- Everything keyed on "last act" in the source: `RewardsSet.cs:88`, `AmethystAubergine.cs:39`, `CombatManager.cs:1337`, `RunManager.EnterNextAct`. Nothing else reads `Acts.Count`.

## 5. Act-index-keyed numbers (grep of every `CurrentActIndex` / `ActIndex` use in decompiled/)

Only these affect the run sim; everything else is act-independent.

| What | Rule | cite | Sim status |
|---|---|---|---|
| Card reward upgrade chance | non-Rare: `baseChance + CurrentActIndex x 0.25` (A0; 0.125 with Scarcity ascension) -> Act 3 = +0.50 | CardFactory.cs:23, 285-299 | `roll_upgrade(..., act)` is `act x 0.25` (`act.py:122`): works for act 2 unchanged. NB it draws `rng.random()` whenever `act` truthy |
| Card rarity odds, rare offset | no act term | CardRarityOdds (no ActIndex hit) | same as Act 1-2 |
| Gold per fight | by RoomType only: M 10-20, E 35-45, B 100 | EncounterModel.cs:64-104 | same |
| Treasure gold / relic | `NextInt(42,53)`, `RelicFactory.RollRarity`; `TreasureRoom(actIndex)` only validates 0..2 | OneOffSynchronizer.cs:127-137, TreasureRoom.cs:26-31 | same |
| Potion odds, shop prices, rest heal (30% max HP) | no act term | none found | same |
| Unknown-room odds | reset per act | RunManager.cs:1386 | already |
| Lava Rock | act 0 only | LavaRock.cs:48 | already |
| Darv sets | Ectoplasm/Sozu act 1 only; Stone/Choker >= 1 | Darv.cs:191-197 | already (run.act) |
| Events | see 6 | | |
| Monster HP | `ScaleHpForMultiplayer(..., actIndex)` is multiplayer-only scaling | Creature.ScaleHpForMultiplayer callers | n/a single player |
| Combat monster rng | `seed + col + row + CurrentActIndex + CombatId` | CombatState.cs:245 | n/a |
| Act 3 quest cards | Lantern Key (picked in Act 2's Lantern Key event): in Act 3 (`_gloryActIndex = 2`) it forces every "?" to be an Event, and the next event is War Historian Repy (IsAllowed false, but ModifyNextEvent overrides); Repy removes the key and gives either the History Course relic or 2 potions + 2 relics (and a second pick with a 2nd key) | LanternKey.cs:23-37, WarHistorianRepy.cs | The sim's Lantern Key is the inert `QUEST_CARD` (Wound stand-in). Skipping it makes Act 3 harder than the game (missing payoff), not easier. Spoils Map targets act index 1 only (SpoilsMap.cs:46) |

Potion/relic bag capacity: `RelicBags.pull` asserts if all rarities are empty ("Act 1 can't use up 122", `act.py:276`). Three acts of elites (5 each), 3 shops, chests: still far below the pool size, but check the number
of RARE/COMMON per bag if a seed ever trips it.

## 6. Act 3 events

Glory.AllEvents (7, Glory.cs:21-30) and their `IsAllowed` (`EventModel.IsAllowed` default true, EventModel.cs:324):
`BattlewornDummy` (always; fight event, 3 settings; scales HP by act only in multiplayer), `GraveOfTheForgotten` (some deck card can take Souls Power: `SoulsPower.CanEnchant`, GraveOfTheForgotten.cs:36-39,73-77),
`HungryForMushrooms` (always), `Reflections` (always), `RoundTeaParty` (HP >= 12, RoundTeaParty.cs:26-29), `Trial` (always), `TinkerTime` (always).
Shared events (ModelDb.AllSharedEvents, ModelDb.cs:157-177), allowed at act index 2:
- allowed: `CrystalSphere` (gold >= 100 and act > 0), `FakeMerchant` (act >= 1, single player, gold >= 100 or a Foul Potion), `PotionCourier` (act > 0), `RanwidTheElder` (act != 0, a valid relic, gold >= 100, a potion),
  `RelicTrader` (act != 0, >= 5 valid relics), `SelfHelpBook`, `SlipperyBridge` (TotalFloor > 6 and a removable card; always true in Act 3), `Symbiote` (act > 0), `TheFutureOfPotions` (>= 2 potions), `ThisOrThat`.
- NOT allowed in Act 3: `BrainLeech` (act < 2), `RoomFullOfCheese` (act < 2), `TeaMaster` (act < 2), `DollRoom` (act == 1), `StoneOfAllTime` (act == 1), `WelcomeToWongos` (act == 1),
  `TheLegendsWereTrue` (act == 0), `WarHistorianRepy` (never; only forced by Lantern Key).
- `Event3Epoch` hides ColorfulPhilosophers until revealed (sim and the modded profile: fully unlocked, no gating).
Already-modeled shared events keep their `HIVE_EVENT_ALLOWED` lambdas; the ones modeled but not allowed in Act 3 simply aren't listed (Brain Leech, Room Full of Cheese, Tea Master, Doll Room, Stone of All Time, Wongos).
**Start as empty rooms, like Act 2 first**: `GLORY_EVENT_ALLOWED` dict = the 7 Glory events (new ids, not in `MODELED_EVENTS` -> `start_event` returns, empty room) + the 10 allowed shared ones
(copy the lambdas from `HIVE_EVENT_ALLOWED`; modeled ones keep working: Crystal Sphere/Fake Merchant/Ranwid/Relic Trader/Potion Courier/Self Help/Slippery Bridge/Symbiote/Future of Potions/This or That).
`Run.next_act` sets `self.events = sorted(...)` then shuffle, `event_allowed`, `pull_event` skips `events_seen` and disallowed. Beware: modeled-but-unwanted `MODELED_EVENTS` entries are only reached via the dict.
Never-easier note: an empty room drops both the downside (HP/gold/curse) and the upside. Act 2 accepted this; keep the same live fallback (leave if allowed, else first safe option) so live and sim agree.

## 7. run_env.py: what is keyed on 2 acts

- **Done at `act == 1`** (`run_env.py:275`) -> `act == 2` (use a shared `LAST_ACT` constant, also for `live.py:33` and `act.py:1016`).
- **Act obs**: `[float(getattr(run, "act", 0))]` (`run_env.py:572`): a scalar 0/1/2, NOT a one-hot, 1 input, counted as the "+ 1: which act" in `OBS_DIM` (`:143`); no growth needed. The existing model never saw 2.0
  (`observation_space` high = 10, fine). If the extrapolation matters, optionally append `act == 2` flag at the end (appended input = zero-weight grow). Cheapest: leave the scalar.
- **Boss one-hot**: `[float(b == run.boss) for b in ALL_BOSSES]` (`:504`), `ALL_BOSSES = BOSSES + HIVE_BOSSES` (`act.py:66`). Must become `+ GLORY_BOSSES` (3 more inputs, **in the middle of the obs**, after the deck block).
  `run_maps` currently writes it as a fixed `len(ALL_BOSSES)` (`:647`): after growth write the OLD boss count (6) then `("skip", 3)`, or `(OLD_BOSSES, ALL_BOSSES)` pair, so old weights keep their positions.
  `test_run_env.py:822` computes `S0 = ... + len(ALL_BOSSES)`.
- **Ancients**: `ANCIENTS = ("NEOW","OROBAS","PAEL","TEZCATARA","DARV")` (`:120`) feeds `ANCIENT_OBS` (`1 + len(ANCIENTS) + ...`), the obs (`:490`) and `run_maps` (`:652` writes `[1 + len(ANCIENTS)]` as fixed). Append NONUPEIPE, TANX, VAKUU
  (append keeps old indices) and make that segment `[1, (OLD_ANCIENTS, ANCIENTS)]`. The 3 relic one-hots per ancient use `RELIC_IDS`, which grows by name via the `[rel]` pairs (new Act 3 ancient relics = `NEW_RELICS`, in `env.py`).
  Action space: ANCIENT actions are 3 relic slots, not per Ancient: no action growth for the Ancients themselves.
- `HEAD_DECISIONS`, `ROOM_TYPES`, `CELL_FEATURES`, `LOOKAHEAD` (5 rows): act-independent. `run.node.row / BOSS_ROW` (`:500`, BOSS_ROW = 16): Act 3 rows go 0..14; fine, same feature the model already sees for Act 2 (0..15).
- Rewards/constants: `FLOOR_REWARD = 0.1`, `CLEAR_REWARD = 1.0` added at every boss (`:272-274`): Act 3 boss = +1.1 then done. No change needed unless you want a bigger terminal reward.
- `MAX_DECISIONS = 500` (`:145`, comment says ~40/run): a 3-act run is ~3x; Act 2 events also made multi-step rooms. Measure the longest 3-act run before leaving 500 (a truncation before the final boss would look like a stall).
- `info`: `acts_cleared + cleared` gives 0..3 automatically; `died_at = f"A{act+1}:{room}"` handles "A3". Update printers: `run.py:293` prints `act1`/`act2` only; add `act3`. `boss_report.py` iterates `HIVE_BOSSES`.
- Other act-1/2-only assumptions to sweep: `sim/test_act.py:894` ("Lava Rock ... r.act = 1; r.win('Boss') == []  # Act 1 only"), `:1016` semantics, `test_run_env.py:983` (`assert done and info["cleared"]`
  scripted clear runs through 2 acts) and any test that calls `next_act()` once and then expects `done` at the Hive boss.
- **Growth** (`agent/grow.py`): `grow()` copies each old weight into the new net through `obs_map` (columns of `policy_net.0` and `value_net.0`) and `act_map` (rows of `action_net`); new inputs and actions start at zero weights, `check()`
  verifies identical logits. New inputs must be appended OR mapped via name pairs: `insert_map(segments, OLD_CARD_IDS, CARD_IDS)` handles `"cards"`, `(old_names, new_names)` pairs, `("skip", n)`. `run_maps()` (`run_env.py:640-659`) describes
  ONE old layout ("g6"); the base for Act 3 growth is the retrain-4 model, whose layout is the layout at the moment this work starts, so: (1) freeze that layout as the new `run_maps` "old" description
  (the OLD_* lists: `OLD_RELIC_IDS` etc. in `env.py:166-170` are computed from `NEW_*` lists; do the same for bosses/ancients: `NEW_BOSSES`, `NEW_ANCIENTS`), or (2) chain grows. Frozen blocks the notes in `run_maps`
  name: the Act 1 events block (`EVENT2_OBS`, "frozen"), the Act 2 events block (`EVENT3_OBS`, appended). Adding Act 3 events later (not now: empty rooms) would append a new block after `EVENT3_OBS`.
  New RELIC_IDS (Act 3 ancients' relics) and possibly new CARD_IDS / POTION_IDS ride the existing `[rel]`, `"cards"`, `[pot]` pairs. The combat model (`env.combat_maps`) separately needs the new monsters (other agents).
- One-way door: `Run` keeps `self.act` as an int that `RunPolicyEnv.reset`/obs read; `live.LiveRun.act` is set from `/state.actIndex` (`live.py:576`), so a live Act 3 sends 2.0 as well.

## 8. live.py and the mod

- `LAST_ACT = 1` (`live.py:33`) with `if act == LAST_ACT: return True` (`:574`) right after the boss combat win: change to 2. At act 1 (Hive boss) the code falls through, sets `self.run.act = act + 1` (`:576`)
  and continues: rewards screen (`do_rewards`: gold, potion, card reward as the Act 1 boss already did), the single "proceed" press (`:329-331`, once per floor: "loading the next act can take a while"), the map screen with `atStart` (`do_map` `:533-537`,
  moves onto the Ancient), then `do_event` -> `do_ancient` (`:375-385`). That path already works for Act 1 -> 2, and `live_act2_check.py` stages it with `room Boss`, `damage`, `win`.
- Ancients: `do_ancient` requires `d["id"] in ANCIENTS` (run_env tuple) and every offered relic in `RELICS | INERT_RELICS` (`:377`); otherwise the first safe option (`_fallback_option`). So `ANCIENTS` must gain the new ids
  exactly as the mod reports `ev.Id.Entry` (`NONUPEIPE`, `TANX`, `VAKUU`; Darv works already) — confirm live.
- Mod (`mod/AutoSpire/AutoSpireRun.cs`): `MapState` sends `boss = rs.Act.BossEncounter.Id.Entry`, `atStart`, all map points (`:155-176`); `Screen()` has `gameOver` (NGameOverScreen on top), `event`, `rewards`, `map` (`:116-134`).
  Everything is act-agnostic; `actIndex` comes from `AutoSpireMod.cs:179`. Dev-console commands pass through (`AutoSpireMod.cs:430-436`): `act 3` (ActConsoleCmd: jumps to act N, `EnterAct`; ActConsoleCmd.cs:25-56) stages Act 3 directly,
  `room Boss`, `win`, `fight <ENC>`, `event <ID>`. No mod change needed to enter Act 3.
- Mod gap: no win flag. After the final boss, a victory is `CurrentRoom.IsVictoryRoom` (the Architect EventRoom) then `NGameOverScreen` with `win = IsVictoryRoom` (NGameOverScreen.cs:435). The mod's `gameOver` screen does not say win/loss.
  Options: (a) keep "boss combat win at actIndex 2 = run won" as `live.py` does now, no mod change; (b) add `victory = rs.CurrentRoom?.IsVictoryRoom` to `/state`, and let `play()` click the Architect's `proceed`
  options (`do_event` already clicks any option with `proceed`). The rewards screen after the last boss has no rewards: `do_rewards` just presses "proceed" (empty list path, `:329-331`).
- `live.sync_map` finds the boss as the max-row node (`:71`): works for row 14.
- `live_check.py`/`live_act2_check.py`: write `live_act3_check.py` (`act 3` then fights from Act 3 pools; `fight QUEEN_BOSS` etc.) — needs the other agents' monsters first.
- Live differences to expect: boss discovery order (section 2), Lantern Key's Act 3 behavior (section 5), unmodeled Glory events (fallback), Act 3's Ancients' options (other agents).

## 9. Docs to update
`docs/game-architecture.md` "Act 2 (the Hive)" text "its run ends at the Act 2 boss"; add an "Act 3 (the Glory)" section; "Act 1 runs" says Act 1 boss rewards: now also Act 2's.
`live.py` module docstring ("Acts 1 and 2"), `run_env.py` constants comment (`MAX_DECISIONS`), `agent/sim/map.py` docstring, MEMORY note.

---

## A. Proposed plan tasks (about 5)

1. **Map and act table (small, ~60 lines + tests).** `generate_map(rng, act=0)` replaces `hive`; `ACTS` table in `act.py` (rooms, weak count, pools, event dict, ancients, boss pool) so `next_act()` is
   generic (`self.act += 1`). Add Glory constants and `GLORY_EVENT_ALLOWED`; `TAGS` for Scrolls/Knights; Darv-in-Act-3 rule (`darv_used`). Tests: map shape (rows 1-13, boss row 14, treasure row 7, rests 5-6, unknowns 9-13),
   queue sizes (13 normals: 2 weak + 11, 15 elites, 3 weak/9 normal/3 elite/3 boss pools), Darv probabilities (Act 3 about 1/4, never twice).
   Depends on: engine constants `GLORY_WEAK/NORMALS/ELITES/BOSSES` from the monsters agent (can be stub tuples first).
2. **End of run and boss rewards (small, ~15 lines + test edits).** `LAST_ACT = 2` shared constant (`act.py`, `run_env.py`, `live.py`); `_win` returns `[]` only at act 2, so the Act 2 boss pays gold + potion roll + all-Rare card offer and
   no Lava Rock relics; `after_fight` done at act 2. Fix tests that assumed the Hive boss ends the run (`test_act.py:894`, `test_run_env.py:983`, any `next_act` once then done). `acts_cleared` 0..3.
3. **Ancient hook-in (medium; owned by the Ancients agent).** `ANCIENTS` in `relics.py` + `ancient_options` branches for NONUPEIPE/TANX/VAKUU; `run_env.ANCIENTS` append; the act-3 pool in `next_act`; relic ids into `RELIC_IDS`.
4. **Run-env obs growth and grow maps (medium).** `ALL_BOSSES += GLORY_BOSSES`, `ANCIENTS` append, `NEW_BOSSES`/`OLD_*` lists, rewrite `run_maps()` for the post-retrain-4 layout (boss block, ancient block, new relics), `OBS_DIM` check, a grow
   test (`test_grow.py`) that the grown model gives identical logits; update `run.py`/`boss_report.py` printers; measure `MAX_DECISIONS` on random 3-act runs.
5. **Live (small-medium).** `LAST_ACT = 2`, `ANCIENTS` ids, optional mod `victory` flag, `live_act3_check.py` using `act 3` staging; then a real live run. Docs update (section 9).
6. (Later, optional) Model Act 3 events and the Lantern Key / War Historian Repy payoff; retrain.

Order: 1+2 are independent of the monsters; 3 needs the Ancients agent; 4 needs 1-3's constants; 5 needs everything else.

## B. Open questions for a live check

1. Do the mod's ids for the Ancients read `NONUPEIPE`/`TANX`/`VAKUU`, and does `d["options"][i]["relic"]` carry the relic ids the sim must know?
2. Is the modded profile's "seen" state for Queen/Test Subject/Aeonglass set? If not, `ApplyDiscoveryOrderModifications` forces Queen, then Test Subject, then Aeonglass (RunManager.cs:757-760, ActModel.cs): the live boss is not random until all three have been seen (the staged `act 3` + `fight` commands can mark them).
3. Does `act 3` via the console (ActConsoleCmd) generate Act 3's rooms/map correctly in a run that started in Act 1 (it calls `EnterAct` only; rooms already exist from `GenerateRooms` at run start, so yes) and does the Ancient room appear with `atStart`?
4. After the Act 3 boss: does the rewards screen show with an empty list and a proceed button, then the Architect event (id `THE_ARCHITECT`, options with `proceed`)? What does `/state` report during it (screen "event")? Is `NGameOverScreen` reached and with `win` true?
5. Is the Act 2 boss rewards screen the same as Act 1's (gold, potion roll, all-Rare card), with no relic? (Source says yes; the sim now has to produce this.)
6. Do the Act 2 boss's rewards/proceed/map-transition timings need a longer wait than Act 1 -> 2 (`live.py:329` waits 5 s)?
7. Act 3 map row count 14 and `Ancient` at row 0: confirm `rs.Map` has no second boss point (A0) and the same 7 columns.
8. Which Act 3 events actually appear in the pool of this build (7 + 10 shared)? Is `GraveOfTheForgotten`'s IsAllowed (SoulsPower.CanEnchant) as read?
9. With a Lantern Key in the deck, Act 3 "?" rooms are all events and the first is War Historian Repy: confirm it appears and what the bot does with it (unmodeled -> fallback).
10. Check `Ancient` heal at Act 3 is to full at A0 (BeforeEventStarted) — same as Act 2.

## C. What would make the sim easier than the game if skipped

- **Upgrade chance:** `act x 0.25` is already by `run.act`; skipping the `run.act = 2` assignment (stuck at 1) would give cards at +0.25 instead of +0.50 upgraded: that favors the player. Act 3 offers are upgraded 50% of the time for non-Rares; make sure `next_act` sets `act = 2`.
- **Map:** Glory has 13 rooms and 5-6 rests (vs Hive 14, 6-7). Reusing Hive's map (more rests, more rooms to heal/shop) would be easier. Elites: still 5 per act, 3 shops, treasure on row 7.
- **Boss rewards for the Act 2 boss:** if `_win` keeps returning `[]` at the Hive boss the player skips a free all-Rare card + potion roll (that is harder, not easier). Conversely returning gold/cards after the Act 3 boss is harmless (run is over), but the Act 3 boss must be the last fight: no extra Architect fight, no Act 4.
- **Darv:** allowing Darv in both Act 2 and 3, or 1/2 each, would give more strong relics than the game (it is at most once per run, P(Act 3) = 1/4).
- **Encounter pools/tags:** a repeated encounter or Scrolls-after-Scrolls (tags) is a different distribution; fix `TAGS`. A boss pool of 3 that is uniform: ok.
- **Events:** an empty room is easier on downside only; the same as Act 2. Lantern Key payoff left out is harder. WarHistorianRepy excluded: fine.
- **Heal:** the Ancient heals to full at A0; not healing would be harder, fine. Do NOT heal after the Act 3 boss (nothing follows).
- **Ancient relics:** Act 3 Ancient options must follow the game's gating (e.g. conditions on deck). A permissive stand-in would be easier (other agents).
- **Rest-site:** unchanged 30%; nothing act-keyed.
- **MAX_DECISIONS** truncation would make an unfinished run look like a non-clear (not easier, but biases the score).
