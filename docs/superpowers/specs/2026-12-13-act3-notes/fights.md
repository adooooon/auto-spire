# Act 3 (Glory) fights: research notes

Paths: M = decompiled/MegaCrit.Sts2.Core.Models.Monsters/, E = ...Models.Encounters/, P = ...Models.Powers/. All numbers A0 (AscensionHelper false branch = the second value). Line cites are file:line of the class, "GenerateMoveStateMachine" etc. (files are small; the cited method name is findable in one grep).

## 0. How the sim models monsters today (patterns to reuse)

- `agent/sim/engine.py`: `Move` dataclass (l.86: damage, block, strength, hits, vulnerable/frail/weak, slimed, dazed, wound, infection, toxic, summon, revive, plow, shrink, tangled, constrict, ringing, `effect` = string handled in `SimCombat._move_effect` l.2319). `MonsterDef` (l.122: hp range inclusive, moves, `first`, `follow`, start_block, artifact, slippery, illusion, minion, territorial, on_death_spawn, powers (stored in `_Enemy.pw`), reattach, strength).
- State machine: `follow[move]` is a move id, a `Branch` (tuple of `(move, maxRepeat[, cooldown[, weight]])` = RandomBranchState, `ONCE`=0, `FOREVER`), or a string key of a hard-coded conditional in `_next_move` (l.2310: `SUMMON_BRANCH_STATE`, `CURSE_BRANCH`). `first` may be a Branch (rolled at spawn). Roster strings `"ID:MOVE"` override the opening move (`hive_roster`/`encounter_roster` l.504-560, `HIVE_ENCOUNTERS` l.568). Encounters are listed in tuples (`ENCOUNTERS`, `HIVE_*`); new acts should get their own `GLORY_*` tuples + `glory_roster` to avoid moving Act 1/2 RNG (same reason `hive_roster` is separate).
- Enemy turn = `_run_enemy_turn` l.2896: block cleared for all first, then each enemy in `alive` snapshot (summons act next turn) does hits (each hit `monster_hit_damage(e, dmg+e.strength)` then `_damage_player`), then block/strength/status cards/debuffs from the Move fields, `e.log.append`, `_move_effect`, then next move. End-of-turn: debuff tick, Mangle, Territorial strength, Plating block, etc.
- Win = no non-minion/non-illusion enemy alive (`_check_win` l.1261). `minion=True` and `illusion=True` flags; `reattach` + `pw["reviving"]` is the existing "dead but stays in combat" pattern (`_Enemy.in_combat` l.640, `_hive_death`).
- Death hook: `_damage_enemy` l.2207 (HardToKillPower cap l.2210 is a per-hit damage cap = reusable for Intangible; `on_death_spawn` l.2236 = reusable for Axebot respawn).
- Status cards: `Move.slimed/dazed/wound/infection/toxic` go to discard (toxic to hand via `_add_to_hand` l.2161, which overflows to discard at MAX_HAND_SIZE). Random draw-pile insert pattern: `draw_pile.insert(rng.randint(0, len(draw_pile)), "DAZED")` (`_hive_attacked`). Cards already in `agent/sim/cards.py`: SLIMED, DAZED(ethereal), BURN (end_turn_damage=2), WITHER (end_turn_damage=3, l.73), WOUND. Turn-end order (l.2815): Ethereal exhaust via `_is_ethereal` (l.781, single hook point), then in-hand end-turn damage via `_damage_player`.
- Player powers: `SimCombat.pw` dict + int fields (strength, dexterity, weak, frail, vulnerable); `_apply_power`. Player max-HP loss in combat already exists (l.1587, a card) and `player_max_hp` flows back to the run (`agent/run_env.py:151`). Cards are id strings (`+` suffix = upgraded); `DeckCard(str)` subclass carries a deck link; `cards.upgrade(cid)`. Player has no Artifact in the sim (only enemies do).
- Player-damage on enemies: `player_attack_damage` (l.~600) does one integer-math multiply (Vulnerable, Shrink, Weak, Slow) then a single truncation. Soar (x0.5) fits there.
- Docs: game-architecture.md "Act 2 (the Hive)" (l.753; encounter lists, tags, "Monsters: 26 in HIVE_MONSTERS") and "The 2026-11-20 patch" (l.818; tags are in `act.TAGS` act.py:68, used by `AddWithoutRepeatingTags`). sim.validate loads `ENEMY_PW` (engine l.~662) and `BRANCHES` from live /combat: every new enemy power / conditional needs adding there.
- Already in sim: CUBEX_CONSTRUCT (Act 1; 65 HP, Block 13, Artifact 1, charge up / 2x blast / expel: identical to CubexConstruct.cs, reuse as is), MYSTERIOUS_KNIGHT (= FlailKnight + event buffs). PlatingPower (enemy) exists. Enemy Artifact exists. Enemy `territorial` strength-per-turn exists (not equal to Ritual or HighVoltage, see below).

## 1. Encounters (Glory.GenerateAllEncounters, Glory.cs:67-88; NumberOfWeakEncounters 2, BaseNumberOfRooms 13, Glory.cs:41-43)

Class -> sim id (snake case of class, like HIVE ids). Room type and tags from the E files.

| Encounter | Type / tag | Monsters in list order (slots) | HP A0 |
|---|---|---|---|
| DevotedSculptorWeak | weak (E:IsWeak) | DevotedSculptor | 162 |
| ScrollsOfBitingWeak | weak, tag Scrolls | 3x ScrollOfBiting | 30-37 each |
| TurretOperatorWeak | weak | LivingShield, TurretOperator (in that order) | 55, 41 |
| AxebotsNormal | normal | Axebot (slot "front", only ONE) | 70-78 (+10/+20 on respawns) |
| ConstructMenagerieNormal | normal | PunchConstruct, CubexConstruct, CubexConstruct | 55, 65, 65 |
| FabricatorNormal | normal | Fabricator (slot "fabricator") + spawned bots | 150; Guardbot 16-20, Noisebot/Stabbot/Zapbot 18-23 |
| FrogKnightNormal | normal | FrogKnight | 191 |
| GlobeHeadNormal | normal | GlobeHead | 148 |
| OwlMagistrateNormal | normal | OwlMagistrate | 231 |
| ScrollsOfBitingNormal | normal, tag Scrolls | 4x ScrollOfBiting | 30-37 each |
| SlimedBerserkerNormal | normal | SlimedBerserker | 261 |
| TheLostAndForgottenNormal | normal | TheLost, TheForgotten | 93, 106 |
| KnightsElite | elite, tag Knights | FlailKnight "first", SpectralKnight "second", MagiKnight "third" | 101, 93, 82 |
| MechaKnightElite | elite | MechaKnight | 300 |
| SoulNexusElite | elite | SoulNexus | 234 |
| QueenBoss | boss | TorchHeadAmalgam slot "amalgam" (acts first), Queen slot "queen" | 199, 400 |
| TestSubjectBoss | boss | TestSubject | 100 -> 200 -> 300 |
| AeonglassBoss | boss | Aeonglass | 512 |

Citations: weak flags E/DevotedSculptorWeak.cs, ScrollsOfBitingWeak.cs, TurretOperatorWeak.cs (`IsWeak => true`); tags E/KnightsElite.cs, ScrollsOfBiting{Normal,Weak}.cs; Queen slots E/QueenBoss.cs (`Slots` = amalgam, queen; GenerateMonsters lists amalgam first); Fabricator slots E/FabricatorNormal.cs (`Slots` = bot1, bot2, fabricator, bot3, bot4). Elites: 3 (Knights, Mecha, Soul Nexus). Normal pool: 9. Weak pool: 3. Bosses: 3 (Glory.cs:16-20 BossDiscoveryOrder).
Tags are NEW for `act.TAGS`: Knights {KNIGHTS_ELITE}, Scrolls {SCROLLS_OF_BITING_WEAK, SCROLLS_OF_BITING_NORMAL}. (Mecha and Soul Nexus have none.)
Encounter-level setup: ScrollsOfBiting: `n = encounterRng.NextInt(3)`; scroll i starts with idx (n+i)%3; in Normal the 4th scroll is idx 2 (E/ScrollsOfBitingNormal.cs, Weak.cs). ConstructMenagerie: no overrides (PunchConstruct.StartsWithFastPunch=false, StartingHpReduction=0 by default; those two setters are for another encounter/event). Other encounters have no setup. Roster `"ID:MOVE"` strings already express the starter moves.

## 2. Monsters

Notation: move chain `A -> B` = FollowUpState. "branch(W)" = RandomBranchState with the listed AddBranch args (default weight 1; `int n` = may repeat n times in a row = sim `(move, n)`; `CannotRepeat` = `(move, 1)`).

### Axebot (M/Axebot.cs) — 70-78 HP + 10*respawns, "Stock" respawn
- Powers: StockPower 2 (applied in AfterAddedToRoom if StockAmount>0). Original Axebot has StockAmount 2; respawned ones carry `Amount-1`.
- Moves: BOOT_UP (Block 10, Strength +3*RespawnCount; RespawnCount = 2 - StockAmount) -> HAMMER_UPPERCUT (14, Weak 2 + Frail 2 on player) -> ONE_TWO (10x2) -> HAMMER_UPPERCUT -> ONE_TWO ... (loop Hammer/OneTwo). Original opens with HAMMER_UPPERCUT (machine start = moveState3 when no override); respawns open with BOOT_UP.
- Death: StockPower.AfterDeath (P/StockPower.cs) spawns a fresh Axebot in the same slot with StockAmount-1; ShouldStopCombatFromEnding true. So 3 lives: HP 70-78 (Stock 2->1 when it dies), then 80-88 with Boot Up Str +3 and Stock 1, then 90-98 with Boot Up Str +6 and NO Stock power (amount 0 not applied). Powers, block, debuffs of the dead one are gone.
- NEW: StockPower / respawn-on-death. Medium. Reuse `on_death_spawn`, but it must pass HP bonus, stock count, and opening move, and the respawn replaces the dead one's slot; the fight must not end between lives (win check runs after the new one is added). Risk of easier: skipping respawn is a big gift (3x HP); don't.

### CubexConstruct (M/CubexConstruct.cs) — already in sim (CUBEX_CONSTRUCT). 65 HP, Block 13, Artifact 1; CHARGE_UP (+2 Str) -> REPEATER_BLAST (7, +2 Str) -> REPEATER_BLAST_2 (7, +2 Str) -> EXPEL (5x2) -> REPEATER_BLAST ... Matches engine l.229-235. Reused 2x in Menagerie.

### PunchConstruct (M/PunchConstruct.cs) — 55 HP, Artifact 1
- READY (Block 10) -> FAST_PUNCH (5x2, Frail 1) -> STRONG_PUNCH (14) -> READY ... Opens READY (StartsWithFastPunch false in the encounter).
- Easy: existing fields (block, hits, frail, enemy artifact).

### DevotedSculptor (M/DevotedSculptor.cs) — 162 HP
- FORBIDDEN_INCANTATION (apply RitualPower 9 to itself, applier null) -> SAVAGE (12) -> SAVAGE ...
- NEW: enemy RitualPower (P/RitualPower.cs): AfterSideTurnEnd of its own side grants Strength = Amount, except the first end of turn after it was applied (`WasJustAppliedByEnemy`). So Strength 0 on the first Savage... timeline: T1 Incantation (end of T1: skipped), T2 Savage 12 (end: +9), T3 Savage 21 (+9), T4 30 ... Easy. NOT the same as `territorial` (no skip). Encode as `pw["RitualPower"]=9` + a `fresh` flag. Easy.

### Fabricator (M/Fabricator.cs) + Guardbot, Noisebot, Stabbot, Zapbot — 150 HP
- State machine: initial state = ConditionalBranch("fabricateBranch"): if `CanFabricate` (alive creatures on its side incl. itself < 4) -> RAND(FABRICATE, FABRICATING_STRIKE; both CanRepeatForever, weight 1/1), else DISINTEGRATE (11). Every move's follow-up is the same conditional. So opening move is a 50/50 roll between FABRICATE and FABRICATING_STRIKE.
- FABRICATE: spawn one defense bot (Guardbot or Noisebot) then one aggro bot (Zapbot or Stabbot). FABRICATING_STRIKE: 18 damage then spawn one aggro bot. DISINTEGRATE: 11 damage. No block or buffs.
- `SpawnBot` (Fabricator.cs): only if live combat; pool = set minus `_lastSpawned` (single field shared by both sets; effectively: consecutive aggro spawns can't repeat the previous aggro bot, i.e. after any move the next FABRICATING_STRIKE spawns the OTHER aggro bot, and within one FABRICATE the aggro pick is free); pick via `RunRng.MonsterAi.NextItem`. Bot added to `Encounter.GetNextSlot` (first free of bot1, bot2, [fabricator], bot3, bot4; EncounterModel.cs:240); acts in slot order (`SortEnemiesBySlotName`, CombatManager.cs:1109): bot1, bot2, Fabricator, bot3, bot4. Freed slots are refilled when a bot dies. MinionPower on each bot (applier = Fabricator).
- Bots (all single-move loops): Guardbot GUARD (Block 15, Unpowered, to every Fabricator; 16-20 HP). Noisebot NOISE (1 Dazed to discard + 1 Dazed at random position of draw pile; 18-23 HP). Stabbot STAB (11 + Frail 1; 18-23). Zapbot ZAP (14; 18-23) with HighVoltagePower 2 (P/HighVoltagePower.cs: at the end of ITS side's turn gain Strength = Amount; this includes the end of the enemy turn it was spawned in, since listeners are read live; the sim's `alive` snapshot would miss that tick: live-check, errs easy by 2 Str if skipped).
- Fabricator death kills minion bots (CreatureCmd.cs:~577 secondary enemies) so the win check "no non-minion alive" covers it.
- NEW: `FABRICATE_BRANCH` conditional (alive count < 4 incl. self; Ovicopter `SUMMON_BRANCH_STATE` is the template, `_next_move`), spawn effect with slot ordering and random-pick rule (new `_move_effect` "fabricate"/"fab_strike"; Move.summon only takes a fixed id), HighVoltage tick (enemy-side power, like `territorial` but amount 2 on the bot; can reuse `MonsterDef.territorial=2` for Zapbot if the spawn-turn tick is confirmed/replicated), Noisebot's draw-pile Dazed insertion. Medium. Slot/order: `enemies.insert` index per slot (ponytail: cosmetic except for the agent's enemy index consistency with the live game).

### FrogKnight (M/FrogKnight.cs) — 191 HP, PlatingPower 15 (AfterAddedToRoom)
- Start: TONGUE_LASH (13 + Frail 2). Chain: TONGUE_LASH -> STRIKE_DOWN_EVIL (21) -> FOR_THE_QUEEN (Strength +5) -> HALF_HEALTH branch -> {TONGUE_LASH if `HasBeetleCharged || HP >= MaxHp/2` ; BEETLE_CHARGE (35) if `!HasBeetleCharged && HP < MaxHp/2`}; BEETLE_CHARGE -> TONGUE_LASH (HasBeetleCharged set true when the charge is performed). Integer division: HP < 95.
- Existing: Plating (enemy `pw["PlatingPower"]`, decays per round, adds block at turn end: engine l.2900ff). NEW: HALF_HEALTH conditional + a per-enemy flag (`HasBeetleCharged` = "BEETLE_CHARGE" in e.log). Easy. Check the condition is evaluated when the move after FOR_THE_QUEEN is chosen (end of its enemy turn), as `_next_move` does.

### GlobeHead (M/GlobeHead.cs) — 148 HP, GalvanicPower 6
- SHOCKING_SLAP (13 + Frail 2) -> THUNDER_STRIKE (6x3) -> GALVANIC_BURST (16 + Strength 2) -> SHOCKING_SLAP ... opens SHOCKING_SLAP.
- GalvanicPower (P/GalvanicPower.cs): at combat start, and for every card entering combat later, each Power-type card gets the `Galvanized` affliction (Amount 6); after such a card is played the player takes 6 damage (Unpowered|Move: blocked by block, no Strength/Vuln scaling; `CreatureCmd.Damage` with no dealer). Power is gone when GlobeHead dies.
- NEW power + affliction; sim: `pw`-style enemy power; on each Power card played while the owner lives, `_damage_player(6)` (not a monster hit, so no Thorns/Flame Barrier; `dealer=None`). Easy. Check dupes: cards cloned in combat are afflicted too (condition is `card.Affliction == null && Type == Power`), so a Power played via Echo/Duplication also hurts. Score as easy.

### OwlMagistrate (M/OwlMagistrate.cs) — 231 HP
- MAGISTRATE_SCRUTINY (16) -> PECK_ASSAULT (4x6) -> JUDICIAL_FLIGHT (apply SoarPower) -> VERDICT (33 + Vulnerable 4; removes SoarPower) -> SCRUTINY ... opens SCRUTINY.
- SoarPower (P/SoarPower.cs): `ModifyDamageMultiplicative`: x0.5 to powered attacks on the owner (`IsPoweredAttack`: card attacks, not Thorns/unpowered). It's up during the player turn between Flight and Verdict.
- NEW: Soar. Easy-medium: fold a x1/2 into `player_attack_damage` (one extra factor, single truncation like Vulnerable). Missing it = easier.

### MechaKnight (M/MechaKnight.cs) — 300 HP, Artifact 3
- CHARGE (25) -> FLAMETHROWER (8 + 4 Burn into HAND) -> WINDUP (Block 15, Strength +5) -> HEAVY_CLEAVE (35) -> FLAMETHROWER -> WINDUP -> CLEAVE ... opens CHARGE.
- Burn goes to the hand (`AddToCombatAndPreview<Burn>(Hand, 4)`): it lands during the enemy turn, so the 4 Burns are still in the player's hand next turn (hand-size pressure + 2 dmg each at end of turn). Reuse `_add_to_hand("BURN")` (Toxic pattern: Move.toxic). Enemy Artifact exists.
- Easy: add `Move.burn` (hand) or reuse a generic field.

### Knights elite (E/KnightsElite.cs)
- FlailKnight (M/FlailKnight.cs) 101 HP: WAR_CHANT (+3 Str) / FLAIL (9x2) / RAM (15); opens RAM; RAND = WAR_CHANT cannot repeat, FLAIL 2, RAM 2. Identical to MYSTERIOUS_KNIGHT's moves (engine ~l.476) but with NO +6 Str/+6 Plating (those come from the Lantern Key event). Share the move dict; new id FLAIL_KNIGHT. Easy.
- SpectralKnight (M/SpectralKnight.cs) 93 HP: HEX (apply HexPower 2 to player) -> SOUL_SLASH (15) -> RAND { SOUL_SLASH (max 2 in a row), SOUL_FLAME (3x3, cannot repeat) }; SOUL_FLAME -> RAND. Opens HEX.
- MagiKnight (M/MagiKnight.cs) 82 HP: POWER_SHIELD (6 dmg + Block 5) -> DAMPEN (add itself as caster of DampenPower on player) -> RAM (spear 10) -> PREP (Block 5) -> MAGIC_BOMB (35) -> RAM -> PREP -> BOMB ... Opens POWER_SHIELD.
- NEW HexPower (P/HexPower.cs, Debuff, Single): every card in the player's combat piles (and every card entering combat while it lives) gets affliction Hexed, which makes it Ethereal (TryModifyKeywordsInCombat). Removed (and afflictions cleared) when its applier (Spectral Knight) dies. Note `CanAfflictUnplayableCards` default true, so Wounds, Dazed etc. are Ethereal too. Sim: `_is_ethereal` (l.781) is the one hook: return True while `pw["HexPower"]`. Hex cleared on Spectral Knight death. Easy. (Debuff: not blockable in the sim, player Artifact not modeled; fine for A0 with no player Artifact source. If a player-Artifact source exists later, Hex/Dampen/Chains respect it.)
- NEW DampenPower (P/DampenPower.cs, Debuff): on apply, EVERY upgraded card in the player's combat piles (hand/draw/discard/exhaust) is downgraded (`CardCmd.Downgrade`) and remembered; on removal re-upgraded. Removed when all casters die (only Magi Knight). Cards upgraded later in the fight are not tracked. Sim: replace `X+` ids with `X` in all piles (keep DeckCard link/enchantment via the `cards.upgrade` machinery in reverse), remember original objects, restore on Magi Knight death. HARD-ish (card identity; plain-str piles can't distinguish copies; use a DeckCard subclass with `.dampened=orig` or restore by multiset count per pile). Skipping it = easier. Also decide what observation the agent sees.

### SoulNexus (M/SoulNexus.cs) — 234 HP
- SOUL_BURN (29) / MAELSTROM (6x4) / DRAIN_LIFE (18 + Vulnerable 2 + Weak 2); every move cannot repeat; weights equal; opens SOUL_BURN, then RAND from each.
- Easy: existing fields/branch. (In sim `Branch` entries `(m, 1)`.)

### SlimedBerserker (M/SlimedBerserker.cs) — 261 HP
- VOMIT_ICHOR (10 Slimed to DISCARD) -> FURIOUS_PUMMELING (4x4) -> LEECHING_HUG (Weak 3 on player [applier null], Strength +3 on itself) -> SMOTHER (30) -> VOMIT ... opens VOMIT_ICHOR.
- Easy (Move.slimed=10 existing; `SLIMED` card exists, costs 1, exhausts, draws).

### TheLost (M/TheLost.cs) 93 HP + TheForgotten (M/TheForgotten.cs) 106 HP (one encounter)
- TheLost: PossessStrengthPower 1. DEBILITATING_SMOG (player Strength -2 [PowerCmd.Apply, applier=Lost], itself +2 Strength) -> EYE_LASERS (4x2) -> SMOG ... opens SMOG.
- TheForgotten: PossessSpeedPower 1. MIASMA (player Dexterity -2, itself Block 8 [Move block: gets its Dex], itself Dexterity +2) -> DREAD (13 + its own Dexterity, via DreadDamage property, so it grows 2 per Miasma: 13, 15, 17 ...) -> MIASMA ... opens MIASMA. Block formula: Move block with Dexterity: 8 + current Dex at the time (Dex applied after the block in code order).
- Possess powers (P/PossessStrengthPower.cs, PossessSpeedPower.cs): track every NEGATIVE Strength (Dex) change the owner applied to the player; when the owner DIES, apply the opposite amount back to the player (applier null). So killing the Lost returns the stolen Strength; killing the Forgotten returns Dex. The stolen amounts are each -2 per Smog/Miasma, regardless of the player's other Strength.
- NEW: enemy Dexterity (no `e.dex` in sim; Dread damage and Miasma block use it), stolen-stat bookkeeping with give-back on death, player negative Strength/Dex (sim ints allow negative; check temp_strength interplay). Medium. Ease: not returning the stats is HARDER than the game (OK to err this way), ignoring the steal is easier (not OK). Recommend: Move fields `steal_str`, `steal_dex` + per-enemy `stolen` + `e.dex` (or `pw["DexterityPower"]`), Dread = 13 + e.dex as the base passed to `monster_hit_damage`.

### LivingShield (M/LivingShield.cs) 55 HP + TurretOperator (M/TurretOperator.cs) 41 HP
- LivingShield: RampartPower 25 (AfterAddedToRoom). SHIELD_SLAM (6) -> conditional: another ally alive -> SHIELD_SLAM, else SMASH (16 + itself Strength +3) -> SMASH ... opens SHIELD_SLAM. Ally count = other creatures alive on its side (not minions-aware).
- RampartPower (P/RampartPower.cs): AfterSideTurnStart, side == Player and no extra turns: every TurretOperator on its side gains Amount (25) Block, Unpowered. The block is gained at the START of each player turn (round 1 included) so it sits in front of the Turret during the whole player turn and clears at the enemy turn start. Disappears when LivingShield dies.
- TurretOperator: UNLOAD (3x5) -> UNLOAD_2 (3x5) -> RELOAD (itself Strength +1) -> UNLOAD ... opens UNLOAD.
- NEW: Rampart (a hook in `_start_player_turn`, gives block to specific enemies while the owner lives), ally-count conditional (`SHIELD_SLAM_BRANCH`). Easy-medium. Without Rampart the Turret is far easier to kill.

### ScrollOfBiting (M/ScrollOfBiting.cs) — 30-37 HP, PaperCutsPower 2
- CHOMP (14) -> MORE_TEETH (Strength +2) -> CHEW (5x2) -> RAND { CHOMP cannot repeat, CHEW 2 }; CHEW -> RAND. Starter by StarterMoveIdx%3: 0 CHOMP, 1 CHEW, 2 MORE_TEETH.
- PaperCutsPower (P/PaperCutsPower.cs): AfterDamageGiven: if dealer is the owner, target is the player, the attack is powered, and UnblockedDamage > 0 -> `LoseMaxHp(player, Amount=2)` per HIT that got through block (a multi-hit like Chew can take 2 hits x 2 = 4 Max HP). Max HP is gone for the run (`CreatureCmd.LoseMaxHp`; current HP clamped).
- NEW: per-hit max HP loss on unblocked hits. Easy-medium (add `PaperCutsPower` check where `_damage_player(dmg, dealer=e)` returns whether HP was lost; engine l.1587 already does `player_max_hp -= n` with HP clamp). MUST NOT be skipped: it is the whole point of the Scrolls (a run-long cost). Check whether the loss uses actual HP lost > 0 after Buffer/Tungsten Rod caps (UnblockedDamage is before ModifyHpLostAfterOsty: Tungsten Rod still lets the max-HP loss through? live check) and Intangible.

### TorchHeadAmalgam (M/TorchHeadAmalgam.cs) 199 HP, MinionPower (secondary enemy) + Queen (M/Queen.cs) 400 HP
- Amalgam: STRONG_TACKLE (26) -> TACKLE_2 (18) -> BEAM (8x3) -> TACKLE_3 (14) -> TACKLE_4 (14) -> BEAM -> TACKLE_3 -> TACKLE_4 -> BEAM ... opens STRONG_TACKLE.
- Queen: PUPPET_STRINGS (apply ChainsOfBindingPower 3 to the player) -> YOU_ARE_MINE (Frail 99, Weak 99, Vulnerable 99 on the player; i.e. permanent for the fight) -> YOURE_MINE_NOW_BRANCH {Amalgam alive: BURN_BRIGHT_FOR_ME ; Amalgam dead: OFF_WITH_YOUR_HEAD} . BURN_BRIGHT_FOR_ME (every OTHER teammate gets Strength +1; itself Block 20) -> same branch (Amalgam alive: BURN_BRIGHT again, forever). OFF_WITH_YOUR_HEAD (4x5) -> EXECUTION (15) -> ENRAGE (Strength +2 on itself) -> OFF_WITH_YOUR_HEAD ... loop (OFF, EXECUTION, ENRAGE). 
- Queen.AfterDeath: when the Amalgam dies while the Queen lives: `HasAmalgamDied = true`; if her queued next move is BURN_BRIGHT_FOR_ME she is immediately switched to ENRAGE (`SetMoveImmediate`). The Queen kill ends combat (Amalgam is a minion: CreatureCmd.cs kills secondary enemies when the last primary dies). Queen does not go through the Amalgam's death for combat end.
- ChainsOfBindingPower (P/ChainsOfBindingPower.cs, Debuff, Counter 3): in the player's turn, each card drawn gets affliction `Bound` as long as fewer than 3 cards have been Bound this turn (counts afflictions this turn, so the first 3 drawn cards each turn, including draws after the turn start). Once ONE Bound card has been played (non-dupe), `ShouldPlay` is false for every other Bound card for the rest of the turn. At the player's turn end all Bound afflictions are cleared and the flag resets. Not decremented by turns (stays all fight).
- NEW: Chains/Bound; Amalgam-dead conditional with an immediate move override; enemy-targeted Strength to teammates. Chains is HARD (per-card tagging of drawn cards; Bound cards need identity inside the hand list since identical ids can't be told apart; `_draw` counter per turn; `can_play` hook; clear at end of turn). Suggested approach: keep a per-hand-instance mark by wrapping drawn cards in a `str` subclass (like DeckCard, must keep deck link) so can_play returns False for any Bound card after the first Bound play. If the agent can't see which is Bound, the sim would be easier than the game for the agent only if hidden info is leaked; the state encoder should expose a per-card flag. Open question: what `/combat` returns for afflictions (docs only mention it: grep found no code).
- Existing parts: minion flag, frail/weak/vulnerable fields (99 stacks are fine with the ticking), strength to teammates (like Entomancer/"wail" effect `x.strength += n`).

### TestSubject (M/TestSubject.cs) — three forms
- HP: 100 -> (revive) 200 -> (revive) 300. Powers at start: AdaptablePower 1, EnragePower 2.
- Form 1 (opens BITE): BITE (20) -> SKULL_BASH (14 + Vulnerable 1) -> BITE ... 
- Death with Adaptable (P/AdaptablePower.cs): the creature really dies (`CreatureCmd.Kill`, CreatureCmd.cs:~535-600) but `ShouldStopCombatFromEnding`, `ShouldCreatureBeRemovedFromCombatAfterDeath` false (stays in combat), un-hittable while `isReviving` (ShouldAllowHitting), and `TestSubject.TriggerDeadState` forces move RESPAWN (Heal + Buff intent, `MustPerformOnceBeforeTransitioning`). `RemoveAllPowersAfterDeath` removes every power except those that return false in ShouldPowerBeRemovedAfterOwnerDeath (Adaptable, PainfulStabs): so ENRAGE, Strength, Vulnerable etc. are wiped on the first death and never come back.
- RESPAWN (performed on the enemy turn): Respawns++; Revive(hp): SetMaxHp(hp) then Heal(hp) (full). Respawn 1: HP 200, apply PainfulStabsPower 1. Respawn 2: HP 300, apply NemesisPower 1, remove Adaptable AND PainfulStabs. Then follow-up branch: Respawns < 2 -> MULTI_CLAW; else PHASE3_LACERATE.
- Form 2: MULTI_CLAW (10 x (3 + ExtraCount), ExtraCount += 1 after each use; repeats forever: 3, 4, 5 ... hits).
- Form 3: PHASE3_LACERATE (10x3) -> BIG_POUNCE (45) -> BURNING_GROWL (3 Burn to DISCARD, itself Strength +2) -> LACERATE ...
- PainfulStabs (P/PainfulStabsPower.cs): after its powered attack, for each hit that dealt unblocked damage to the player add Amount (1) Wound to DISCARD per such hit (Multi Claw: up to 3+ wounds per use).
- Nemesis (P/NemesisPower.cs): at the end of each enemy-side turn toggles: odd calls apply IntangiblePower 1, even calls remove it. Together with IntangiblePower (P/IntangiblePower.cs): `ModifyDamageCap` = 1 per hit and HP-loss cap 1; Intangible's own AfterSideTurnEnd (Enemy side) decrements. Effective timeline (assuming power-list snapshot): Intangible is on during the player turn right after RESPAWN-2 and every second player turn after; plan to live-check.
- Enrage (P/EnragePower.cs): after ANY Skill card played (no owner check), owner gets Strength = Amount (2). Only in form 1 (wiped at first death).
- NEW: Adaptable (3-form revive with set-max-HP), Enrage, PainfulStabs, Nemesis, enemy Intangible. HARD overall: the revive reuses the `reattach`/`reviving` in-combat-while-dead pattern, but with: HP set per form, power wipe (keep Adaptable/PainfulStabs), per-form move set, conditional follow, unhittable while dead (sim `_hittable()` must exclude it), RESPAWN as a no-damage enemy move that the sim must still run (`illusion` + `REVIVE_MOVE` pattern does this). Intangible: `_damage_enemy` cap like HardToKillPower (cap 1 for all damage incl. unblockable) = easy. Win check: only after the final death (third form).
- Ease risks: forgetting the power wipe at first death is HARDER on the player (Enrage gone = less scaling), but forgetting Painful Stabs/Intangible is easier.

### Aeonglass (M/Aeonglass.cs) — 512 HP, Artifact 3, WitheringPresencePower 6
- EBB (22 + Block 33) -> EYE_LASERS (11x2) -> INCREASING_INTENSITY (adds WitherAmount=1 Wither to DISCARD; FakeUpgrades every Wither in all the player's piles first; Strength +(3 + n) where n = number of previous uses: +3, +4, +5 ...) -> EBB ... opens EBB.
- WitheringPresencePower (P/WitheringPresencePower.cs, owner Aeonglass, target player): counts every card the player plays; each 6th card adds 1 Wither to the HAND (counter then resets to 6; carries across turns).
- Wither (Cards/Wither.cs): Unplayable status, end-of-turn-in-hand damage 3 (Unpowered|Move, blockable) and `FakeUpgrade()` = +3 damage per level. `AfterCardGeneratedForCombat` matches every new Wither to the current level. So all Withers in the fight share one level L (= number of INCREASING_INTENSITY uses); end-of-turn damage = 3*(1+L). 
- Sim today: WITHER is `end_turn_damage=3` (cards.py:73). NEW: a per-fight `wither_level` counter (engine reads `3*(1+level)`), the plays counter on Aeonglass, adding a Wither to the hand every 6th card (`_add_to_hand`), enemy Strength ramp +3, +4, ... (needs `Move.strength` that changes per use or an effect "intensity"). Easy-medium. This closes the "Wither FakeUpgrade left out" ponytail note in docs/game-architecture.md:543. Skipping the level is EASIER than the game (the damage keeps growing 3,6,9,...). Skipping the 6-card counter is easier too.
- AfterDeath only changes music.

## 3. New powers / cards / mechanics list (not in the sim today; checked `grep -w` over agent/ and agent/sim/*.py: none appear)

Powers (19): StockPower (M), WitheringPresencePower (M, + Wither level), HighVoltagePower (E), GalvanicPower (E, + Galvanized affliction), HexPower (E, + Hexed), DampenPower (H), SoarPower (E-M), ChainsOfBindingPower (H, + Bound affliction), PaperCutsPower (E-M), PossessStrengthPower (M), PossessSpeedPower (M), RampartPower (E-M), AdaptablePower (H), EnragePower (E), PainfulStabsPower (E), NemesisPower (M), IntangiblePower on an enemy (E, one-liner cap like HardToKillPower), enemy RitualPower (E), enemy Dexterity (M, Forgotten block and Dread).
Cards: 0 new (Burn, Wither, Slimed, Dazed, Wound exist). Wither needs a level (not a new id).
Mechanics (non-power): respawn-on-death (Axebot); Test Subject 3-form revive; Fabricator summons with slot ordering and the 4-alive conditional; Frog Knight half-HP conditional; Queen's Amalgam-dead branch with immediate move override; LivingShield ally-count conditional; Burn into the hand; draw-pile Dazed insert by a monster; per-hit max-HP loss; give-back of stolen Str/Dex on death; Scroll starter indexes; Flail Knight with no event buffs (new id).

Effort: Easy = Move fields/branches/pw dict only; Medium = a new hook but one place; Hard = card identity tracking or multi-phase state.

## 4. Proposed plan tasks

1. Foundation + data-only fights (S-M): `GLORY_*` encounter tuples, `glory_roster` (own function), `GLORY_MONSTERS`, TAGS (Knights, Scrolls), weak/normal/elite/boss lists, validate `ENEMY_PW`/`BRANCHES` hooks; monsters with only existing mechanics: PunchConstruct (+Menagerie with existing Cubex), SoulNexus, SlimedBerserker, FlailKnight (shared dict with Mysterious Knight), TurretOperator moves, FrogKnight (+half-HP conditional), DevotedSculptor (+enemy Ritual), MechaKnight (+Burn to hand), GlobeHead moves. ~12 monster defs.
2. Player-debuff powers on common fights (M): PaperCuts + Scrolls (starter idx), Possess Str/Dex + Lost/Forgotten (enemy dex, give-back), Galvanic (GlobeHead), Rampart + LivingShield (turn-start block, ally branch), Soar + Owl (damage factor).
3. Knights elite (M-L): Spectral Knight Hex (`_is_ethereal` hook, clear on death), Magi Knight Dampen (card downgrade/restore with identity), Flail Knight roster; the only hard-ish one is Dampen.
4. Respawn and summon fights (M): Axebot Stock respawn (HP bonus, opening move), Fabricator (+4 bots, conditional, slot order, HighVoltage tick, random-pick rule).
5. Aeonglass and Queen (M-L): Aeonglass (Withering Presence counter, Wither level in end-of-turn damage, Strength ramp, Artifact 3); Queen + Amalgam (Chains/Bound with card identity, Amalgam-dead branch, Burn Bright to teammates, 99 debuffs). Bound is the hard part.
6. Test Subject (L): Adaptable revive framework (reuse reattach/illusion pattern), Enrage, PainfulStabs per-hit wounds, Nemesis/Intangible, per-form move sets and HP.
7. Validation + live check + docs (S-M): sim.validate coverage for the new powers (ENEMY_PW), BRANCHES for the new conditionals, a live-check list (below), update game-architecture.md (monsters list, Wither FakeUpgrade note), test per monster in test_engine.py.

Suggested order: 1, 2, 4, 3, 5, 6, 7 (hardest last; 6 and the Bound half of 5 can be split off if time runs short).

## 5. Open questions / risky rules a live check must confirm

1. Zapbot HighVoltage: does it gain its first +2 Strength at the end of the enemy turn it spawns (so its first Zap is 16), as the code suggests?
2. Fabricator: first move 50/50 FABRICATE vs FABRICATING_STRIKE? Alive-count test includes the Fabricator itself and counts all alive bots (< 4)? Do bots act on the turn they spawn (sim assumes no)? Slot order of bots on screen (bot1, bot2, Fabricator, bot3, bot4)?
3. Axebot respawn: does the new Axebot act on the enemy turn it appears (sim: no, from next turn), is the opening BOOT_UP, Str +3/+6, HP 80-88 / 90-98, and does the second respawn truly have no StockPower?
4. Test Subject: powers wiped on first death (Enrage gone)? Is Intangible active on the first player turn after RESPAWN-2 and every second turn (Nemesis vs Intangible decrement order in the AfterSideTurnEnd iteration)? Does Block carry through revive? Is Strength from Burning Growl kept? Does MULTI_CLAW's count continue growing across the whole form 2 (ExtraMultiClawCount is not reset)?
5. Queen: Chains/Bound: the "first 3 drawn this turn" rule (including mid-turn draws; `CurrentSide == Owner.Side` during the opening draw); one Bound card playable per turn; is Frail/Weak/Vuln 99 refreshed or ticking down (99 turns, irrelevant)? What does /combat expose about afflictions?
6. Dampen: removal on Magi Knight death restores upgraded cards; are cards upgraded during Dampen kept? (not tracked in the code, so upgraded again on removal only if in the dict.)
7. PaperCuts: does Tungsten Rod/Buffer/Intangible change `UnblockedDamage` for the Max HP loss? (Code uses `result.UnblockedDamage > 0` from DamageResult; Tungsten Rod reduces HP lost after, probably still counts.)
8. Possess: when Strength is negative and the player has Artifact (not modeled), amounts don't count; give-back amount = sum of applied negatives; does Lost's death return it before the win?
9. Rampart: first player turn (round 1) gives the Turret 25 Block? Does Living Shield's block go away at the enemy turn start (yes by sim's rule)?
10. Wither: does a Wither obtained from other sources in the Aeonglass fight (Transform to Wither, Entropy potion) match the level (`AfterCardGeneratedForCombat` fires for all generated cards)?
11. Magi Knight PREP/POWER_SHIELD blocks 5 (A0), Spectral Soul Slash opening after Hex: confirm via live intents (these are straight from code).

## 6. What makes the sim easier than the game if skipped

- Axebot respawns (3x the effective HP, Str +3/+6 on later lives).
- Test Subject: 2 revives (HP 100 -> 200 -> 300), Painful Stabs wounds, Nemesis Intangible (every other player turn deals 1 per hit), Multi Claw growth.
- Aeonglass: Wither FakeUpgrade (damage 3 -> 6 -> 9 ...), the 6-card Wither counter, Artifact 3, Strength ramp.
- Queen: Chains of Binding / Bound (limits to one Bound card per turn out of the first 3 drawn), 99 Frail/Weak/Vulnerable, the Amalgam Strength ramp.
- PaperCuts max HP loss (Scrolls) and Possess Str/Dex steal (Lost/Forgotten).
- Rampart (Turret operator 25 block per player turn while Living Shield lives), Soar (x0.5 damage), Galvanic 6 damage per Power played, Dampen (all upgrades lost until Magi Knight dies), Hex (Ethereal on every card).
- Fabricator's bot spawns including Guardbot's 15 Block on the Fabricator and Zapbot's Strength.
- Approximations that err the HARD way (acceptable): not returning stolen Strength/Dex on death; treating identical-id Bound copies pessimistically; ignoring slot order (cosmetic).
