"""Card definitions ported from the game's decompiled source.

Sources (see ../../decompiled/MegaCrit.Sts2.Core.Models.Cards/): the Ironclad
starter cards, the status cards Act 1 monsters add, and the whole Ironclad pool
(IroncladCardPool.cs) except the multiplayer-only Demonic Shield and Tank. CARDS also holds
an "<ID>+" for every upgradable card (UPGRADES, from each card's OnUpgrade).

The generic fields resolve in this order, which matches every card using them:
self HP loss -> block -> damage -> Vulnerable/Weak -> temporary Strength -> draw ->
energy -> heal -> exhaust a random hand card -> copy to discard -> autoplay -> powers.
Cards with their own logic (`special`) are handled by id in engine.SimCombat._special.
CHOICE_CARDS ask the player to choose another card (engine.SimCombat.pending_choice).
"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class CardDef:
    id: str
    title: str
    type: str  # "Attack" | "Skill" | "Power" | "Status" | "Curse"
    cost: int  # -1 = Unplayable
    target_type: str  # "AnyEnemy" | "AllEnemies" | "RandomEnemy" | "Self" | "None"
    damage: int = 0
    hits: int = 1  # RandomEnemy cards pick a fresh target per hit
    block: int = 0
    vulnerable: int = 0  # applied to the target (AllEnemies: every hittable enemy)
    draw: int = 0
    exhaust: bool = False
    ethereal: bool = False  # exhausted if still in hand at end of turn
    strike: bool = False  # CardTag.Strike (Perfected Strike counts these)
    hp_loss: int = 0  # unblockable self-damage, before anything else
    energy: int = 0  # gained
    temp_strength: int = 0  # TemporaryStrengthPower: Strength until the end of this turn
    damage_per_strike: int = 0  # Perfected Strike: + this per Strike-tagged card in combat
    damage_from_block: bool = False  # Body Slam: damage = current block
    double_vulnerable: bool = False  # Molten Fist: re-apply the target's current Vulnerable
    exhaust_random: bool = False  # Cinder / True Grit: exhaust a random card from hand
    autoplay_top: bool = False  # Havoc: play the top draw-pile card for free, then exhaust it
    copy_to_discard: bool = False  # Anger: add a copy of itself to the discard pile
    end_turn_hp_loss: int = 0  # Beckon: Unblockable HP loss if in hand at end of turn
    end_turn_damage: int = 0  # Infection: blockable damage to the player if in hand at end of turn
    rarity: str = "Basic"  # "Basic" | "Common" | "Uncommon" | "Rare" | "Status" | "Token" | "Curse" | "Ancient"
    weak: int = 0  # Weak applied to the target (Uppercut applies it before its Vulnerable)
    heal: int = 0
    x_cost: bool = False  # spends all energy; X = energy spent (autoplays: current energy)
    powers: tuple[tuple[str, int], ...] = ()  # (power class name, amount) applied to the player, last
    special: bool = False  # OnPlay has card-specific logic in the engine
    generated: bool = True  # CardModel.CanBeGeneratedInCombat (Stoke / Infernal Blade can create it)
    colorless: bool = False  # ColorlessCardPool (not in any Ironclad pool, reward or shop slot)
    innate: bool = False  # CardKeyword.Innate: starts in the opening hand
    retain: bool = False  # CardKeyword.Retain: kept in hand at end of turn
    defend: bool = False  # CardTag.Defend (Fasten's bonus block)


CARDS: dict[str, CardDef] = {c.id: c for c in [
    CardDef("STRIKE_IRONCLAD", "Strike", "Attack", 1, "AnyEnemy", damage=6, strike=True),
    CardDef("DEFEND_IRONCLAD", "Defend", "Skill", 1, "Self", block=5, defend=True),
    CardDef("BASH", "Bash", "Attack", 2, "AnyEnemy", damage=8, vulnerable=2),
    # Status card slimes shuffle into the discard pile: 1 energy, draw 1, Exhaust.
    CardDef("SLIMED", "Slimed", "Status", 1, "None", rarity="Status", draw=1, exhaust=True),
    # Status card Eye With Teeth shuffles into the discard pile: Unplayable, Ethereal.
    CardDef("DAZED", "Dazed", "Status", -1, "None", rarity="Status", ethereal=True),
    # Phrog Parasite / Wriggler: Unplayable; 3 damage (Unpowered, so blockable) if held at end of turn.
    CardDef("INFECTION", "Infection", "Status", -1, "None", rarity="Status", end_turn_damage=3),
    # Entropy's other statuses (StatusCardPool). Beckon's loss is Unblockable (HP loss); Burn and Wither's are blockable.
    CardDef("BECKON", "Beckon", "Status", 1, "None", rarity="Status", end_turn_hp_loss=6),
    CardDef("BURN", "Burn", "Status", -1, "None", rarity="Status", end_turn_damage=2),
    CardDef("DEBRIS", "Debris", "Status", 1, "None", rarity="Status", exhaust=True),
    # ponytail: Wither's FakeUpgrade (+3 damage) is only called by Aeonglass, an Act 3 monster; add it with that monster.
    CardDef("WITHER", "Wither", "Status", -1, "None", rarity="Status", end_turn_damage=3),
    CardDef("VOID", "Void", "Status", -1, "None", rarity="Status", ethereal=True),  # engine._draw_one: drawn, lose 1 energy
    # Vantom's Dismember: Unplayable, does nothing else.
    CardDef("WOUND", "Wound", "Status", -1, "None", rarity="Status"),
    CardDef("TOXIC", "Toxic", "Status", 1, "None", rarity="Status", exhaust=True, end_turn_damage=5, generated=False),
    # Curses (CurseCardPool): Unplayable, MaxUpgradeLevel 0. Their in-hand effects are in engine.end_turn / can_play.
    CardDef("CLUMSY", "Clumsy", "Curse", -1, "None", rarity="Curse", ethereal=True, generated=False),
    CardDef("DEBT", "Debt", "Curse", -1, "None", rarity="Curse", generated=False),  # engine: lose Min(10, gold) at turn end
    CardDef("DECAY", "Decay", "Curse", -1, "None", rarity="Curse", end_turn_damage=2, generated=False),  # Unpowered, blockable
    CardDef("DOUBT", "Doubt", "Curse", -1, "None", rarity="Curse", generated=False),  # engine: 1 Weak at turn end
    CardDef("GUILTY", "Guilty", "Curse", -1, "None", rarity="Curse", generated=False),  # run: gone after 5 combats
    CardDef("INJURY", "Injury", "Curse", -1, "None", rarity="Curse", generated=False),
    CardDef("NORMALITY", "Normality", "Curse", -1, "None", rarity="Curse", generated=False),  # engine.can_play: 3 cards a turn
    CardDef("REGRET", "Regret", "Curse", -1, "None", rarity="Curse", generated=False),  # engine: HP loss = hand size
    CardDef("SHAME", "Shame", "Curse", -1, "None", rarity="Curse", generated=False),  # engine: 1 Frail at turn end
    CardDef("WRITHE", "Writhe", "Curse", -1, "None", rarity="Curse", innate=True, generated=False),
    # Eternal (never removed or transformed): Neow's Cursed Pearl / Calling Bell.
    CardDef("GREED", "Greed", "Curse", -1, "None", rarity="Curse", generated=False),
    CardDef("CURSE_OF_THE_BELL", "Curse of the Bell", "Curse", -1, "None", rarity="Curse", generated=False),
    # Act 1 events' curses: Luminous Choir's Spore Mind (a playable 1-cost curse, Exhaust) and Unrest Site's Poor Sleep.
    CardDef("SPORE_MIND", "Spore Mind", "Curse", 1, "None", rarity="Curse", exhaust=True, generated=False),
    CardDef("POOR_SLEEP", "Poor Sleep", "Curse", -1, "None", rarity="Curse", retain=True, generated=False),
    # Wood Carvings' event cards (CardRarity.Event). Toric Toughness: 5 Block, and again after each of the next 2 block clears.
    CardDef("PECK", "Peck", "Attack", 1, "AnyEnemy", rarity="Event", damage=2, hits=3, generated=False),
    CardDef("TORIC_TOUGHNESS", "Toric Toughness", "Skill", 2, "Self", rarity="Event", block=5, special=True, generated=False),
    # Act 2 events' cards (CardRarity.Event): Bugslayer's Squash and Exterminate, Spirit Grafter's Metamorphosis (3 random Ironclad
    # Attacks into the draw pile, free this combat), Zen Weaver's Enlightenment (hand costs at most 1 this turn; upgraded: this combat).
    CardDef("SQUASH", "Squash", "Attack", 1, "AnyEnemy", rarity="Event", damage=10, vulnerable=2, generated=False),
    CardDef("EXTERMINATE", "Exterminate", "Attack", 1, "AllEnemies", rarity="Event", damage=3, hits=4, generated=False),
    CardDef("METAMORPHOSIS", "Metamorphosis", "Skill", 2, "Self", rarity="Event", exhaust=True, special=True, generated=False),
    CardDef("ENLIGHTENMENT", "Enlightenment", "Skill", 0, "Self", rarity="Event", exhaust=True, special=True, generated=False),
    # Ancient cards (the Ancients' relics add them) and tokens.
    CardDef("NEOWS_FURY", "Neow's Fury", "Attack", 1, "AnyEnemy", rarity="Ancient", damage=10, exhaust=True, special=True,
            generated=False),  # then up to 2 discard cards to hand
    CardDef("BREAK", "Break", "Attack", 1, "AnyEnemy", rarity="Ancient", damage=20, vulnerable=5),
    CardDef("RELAX", "Relax", "Skill", 3, "Self", rarity="Ancient", block=16, exhaust=True, special=True),
    CardDef("BRIGHTEST_FLAME", "Brightest Flame", "Skill", 0, "Self", rarity="Ancient", draw=2, energy=2, special=True),
    CardDef("CORRUPTION", "Corruption", "Power", 3, "Self", rarity="Ancient", powers=(("CorruptionPower", 1),)),
    CardDef("LUMINESCE", "Luminesce", "Skill", 0, "Self", rarity="Token", energy=2, exhaust=True, retain=True),
    CardDef("SOOT", "Soot", "Status", -1, "None", rarity="Status", generated=False),
    # Each copy costs 1 more each time it's played (engine: CardCopy).
    CardDef("FRANTIC_ESCAPE", "Frantic Escape", "Status", 1, "Self", rarity="Status", special=True, generated=False),
    # Ironclad Commons.
    CardDef("ANGER", "Anger", "Attack", 0, "AnyEnemy", rarity="Common", damage=6, copy_to_discard=True),
    CardDef("BLOOD_WALL", "Blood Wall", "Skill", 2, "Self", rarity="Common", hp_loss=2, block=16),
    CardDef("BLOODLETTING", "Bloodletting", "Skill", 0, "Self", rarity="Uncommon", hp_loss=3, energy=2),
    CardDef("BODY_SLAM", "Body Slam", "Attack", 1, "AnyEnemy", rarity="Common", damage_from_block=True),
    CardDef("BREAKTHROUGH", "Breakthrough", "Attack", 1, "AllEnemies", rarity="Common", hp_loss=1, damage=9),
    CardDef("CINDER", "Cinder", "Attack", 2, "AnyEnemy", rarity="Common", damage=18, exhaust_random=True),
    # Havoc's Exhaust is only a hover tip: Havoc itself is discarded; the card it plays is exhausted.
    CardDef("HAVOC", "Havoc", "Skill", 1, "Self", rarity="Common", autoplay_top=True),
    CardDef("HEADBUTT", "Headbutt", "Attack", 1, "AnyEnemy", rarity="Common", damage=9, special=True),
    CardDef("IRON_WAVE", "Iron Wave", "Attack", 1, "AnyEnemy", rarity="Common", block=5, damage=5),
    CardDef("MOLTEN_FIST", "Molten Fist", "Attack", 1, "AnyEnemy", rarity="Common", damage=10, double_vulnerable=True, exhaust=True),
    CardDef("PERFECTED_STRIKE", "Perfected Strike", "Attack", 2, "AnyEnemy", rarity="Common", damage=6, damage_per_strike=2,
            strike=True),
    CardDef("POMMEL_STRIKE", "Pommel Strike", "Attack", 1, "AnyEnemy", rarity="Common", damage=9, draw=1, strike=True),
    CardDef("SETUP_STRIKE", "Setup Strike", "Attack", 1, "AnyEnemy", rarity="Common", damage=7, temp_strength=3, strike=True),
    CardDef("SHRUG_IT_OFF", "Shrug It Off", "Skill", 1, "Self", rarity="Common", block=8, draw=1),
    CardDef("SWORD_BOOMERANG", "Sword Boomerang", "Attack", 1, "RandomEnemy", rarity="Common", damage=3, hits=3),
    CardDef("THUNDERCLAP", "Thunderclap", "Attack", 1, "AllEnemies", rarity="Common", damage=4, vulnerable=1),
    CardDef("TREMBLE", "Tremble", "Skill", 1, "AnyEnemy", rarity="Common", vulnerable=3, exhaust=True),
    CardDef("TRUE_GRIT", "True Grit", "Skill", 1, "Self", rarity="Common", block=7, exhaust_random=True),
    CardDef("TWIN_STRIKE", "Twin Strike", "Attack", 1, "AnyEnemy", rarity="Common", damage=5, hits=2, strike=True),
    # Block 5, then chooses a card in hand to upgrade (all of them when upgraded): engine._special.
    CardDef("ARMAMENTS", "Armaments", "Skill", 1, "Self", rarity="Common", block=5, special=True),
    # Ironclad Uncommons. special=True: the engine's _special has the rest of the card.
    CardDef("ASHEN_STRIKE", "Ashen Strike", "Attack", 1, "AnyEnemy", rarity="Uncommon", damage=6, strike=True,
            special=True),  # +3 damage per card in the exhaust pile
    CardDef("BLUDGEON", "Bludgeon", "Attack", 3, "AnyEnemy", rarity="Uncommon", damage=32),
    CardDef("BULLY", "Bully", "Attack", 0, "AnyEnemy", rarity="Uncommon", damage=4, special=True),  # +2 per Vulnerable
    CardDef("DISMANTLE", "Dismantle", "Attack", 1, "AnyEnemy", rarity="Uncommon", damage=8, special=True),  # 2 hits if Vulnerable
    CardDef("FIGHT_ME", "Fight Me!", "Attack", 2, "AnyEnemy", rarity="Uncommon", damage=5, hits=2, special=True),
    CardDef("HEMOKINESIS", "Hemokinesis", "Attack", 1, "AnyEnemy", rarity="Uncommon", hp_loss=2, damage=15),
    # Also autoplays from the exhaust pile at the end of each of your turns (engine.end_turn).
    CardDef("HOWL_FROM_BEYOND", "Howl from Beyond", "Attack", 3, "AllEnemies", rarity="Uncommon", damage=18),
    CardDef("PILLAGE", "Pillage", "Attack", 1, "AnyEnemy", rarity="Uncommon", damage=6, special=True),
    CardDef("RAMPAGE", "Rampage", "Attack", 1, "AnyEnemy", rarity="Uncommon", damage=10, special=True),
    CardDef("SPITE", "Spite", "Attack", 0, "AnyEnemy", rarity="Uncommon", damage=5, special=True),
    CardDef("STOMP", "Stomp", "Attack", 3, "AllEnemies", rarity="Uncommon", damage=12),  # -1 cost per Attack this turn
    CardDef("UNRELENTING", "Unrelenting", "Attack", 2, "AnyEnemy", rarity="Uncommon", damage=14,
            powers=(("FreeAttackPower", 1),)),
    CardDef("UPPERCUT", "Uppercut", "Attack", 2, "AnyEnemy", rarity="Uncommon", damage=13, weak=1, vulnerable=1),
    CardDef("WHIRLWIND", "Whirlwind", "Attack", 0, "AllEnemies", rarity="Uncommon", damage=5, x_cost=True),
    CardDef("BATTLE_TRANCE", "Battle Trance", "Skill", 0, "Self", rarity="Uncommon", draw=3,
            powers=(("NoDrawPower", 1),)),
    CardDef("BURNING_PACT", "Burning Pact", "Skill", 1, "Self", rarity="Uncommon", special=True),
    CardDef("COLOSSUS", "Colossus", "Skill", 1, "Self", rarity="Uncommon", block=4, powers=(("ColossusPower", 1),)),
    CardDef("DOMINATE", "Dominate", "Skill", 1, "AnyEnemy", rarity="Rare", vulnerable=1, exhaust=True, special=True),
    # Its Exhaust is only a hover tip: when something else exhausts it, gain 2 energy.
    CardDef("DRUM_OF_BATTLE", "Drum of Battle", "Skill", 1, "Self", rarity="Uncommon", draw=2),
    CardDef("EVIL_EYE", "Evil Eye", "Skill", 1, "Self", rarity="Uncommon", block=8, special=True),
    CardDef("EXPECT_A_FIGHT", "Expect a Fight", "Skill", 3, "Self", rarity="Uncommon", special=True),  # Block 15 + 5 x Strength
    CardDef("FLAME_BARRIER", "Flame Barrier", "Skill", 2, "Self", rarity="Uncommon", block=12,
            powers=(("FlameBarrierPower", 4),)),
    CardDef("FORGOTTEN_RITUAL", "Forgotten Ritual", "Skill", 1, "Self", rarity="Uncommon", exhaust=True, special=True),
    CardDef("INFERNAL_BLADE", "Infernal Blade", "Skill", 1, "Self", rarity="Uncommon", exhaust=True, special=True),
    CardDef("RAGE", "Rage", "Skill", 0, "Self", rarity="Uncommon", powers=(("RagePower", 3),)),
    CardDef("SECOND_WIND", "Second Wind", "Skill", 1, "Self", rarity="Uncommon", special=True),
    CardDef("TAUNT", "Taunt", "Skill", 1, "AnyEnemy", rarity="Common", block=6, vulnerable=1),
    CardDef("FEEL_NO_PAIN", "Feel No Pain", "Power", 1, "Self", rarity="Uncommon", powers=(("FeelNoPainPower", 3),)),
    CardDef("INFERNO", "Inferno", "Power", 1, "Self", rarity="Uncommon", powers=(("InfernoPower", 6),)),
    CardDef("INFLAME", "Inflame", "Power", 1, "Self", rarity="Uncommon", powers=(("StrengthPower", 2),)),
    CardDef("JUGGLING", "Juggling", "Power", 1, "Self", rarity="Uncommon", powers=(("JugglingPower", 1),)),
    CardDef("RUPTURE", "Rupture", "Power", 1, "Self", rarity="Uncommon", powers=(("RupturePower", 1),)),
    CardDef("STAMPEDE", "Stampede", "Power", 2, "Self", rarity="Uncommon", powers=(("StampedePower", 1),)),
    CardDef("STONE_ARMOR", "Stone Armor", "Power", 1, "Self", rarity="Uncommon", powers=(("PlatingPower", 4),)),
    CardDef("VICIOUS", "Vicious", "Power", 1, "Self", rarity="Uncommon", powers=(("ViciousPower", 1),)),
    # Ironclad Rares.
    CardDef("CONFLAGRATION", "Conflagration", "Attack", 1, "AllEnemies", rarity="Rare", damage=2, hits=4),
    CardDef("FEED", "Feed", "Attack", 1, "AnyEnemy", rarity="Rare", damage=10, exhaust=True, special=True,
            generated=False),  # +3 max HP on a kill
    CardDef("FIEND_FIRE", "Fiend Fire", "Attack", 2, "AnyEnemy", rarity="Rare", damage=7, exhaust=True, special=True),
    CardDef("MANGLE", "Mangle", "Attack", 3, "AnyEnemy", rarity="Rare", damage=20, special=True),
    CardDef("PACTS_END", "Pact's End", "Attack", 0, "AllEnemies", rarity="Rare", damage=18, special=True),
    CardDef("TEAR_ASUNDER", "Tear Asunder", "Attack", 2, "AnyEnemy", rarity="Rare", damage=5, special=True),
    CardDef("THRASH", "Thrash", "Attack", 1, "AnyEnemy", rarity="Rare", damage=4, hits=2, special=True),
    CardDef("BRAND", "Brand", "Skill", 0, "Self", rarity="Rare", special=True),
    CardDef("CASCADE", "Cascade", "Skill", 0, "Self", rarity="Rare", x_cost=True, special=True),
    CardDef("IMPERVIOUS", "Impervious", "Skill", 2, "Self", rarity="Rare", block=30, exhaust=True),
    CardDef("NOT_YET", "Not Yet", "Skill", 2, "Self", rarity="Rare", heal=10, exhaust=True, generated=False),
    CardDef("OFFERING", "Offering", "Skill", 0, "Self", rarity="Rare", hp_loss=6, energy=2, draw=3, exhaust=True),
    CardDef("ONE_TWO_PUNCH", "One-Two Punch", "Skill", 1, "Self", rarity="Rare", powers=(("OneTwoPunchPower", 1),)),
    CardDef("PRIMAL_FORCE", "Primal Force", "Skill", 0, "Self", rarity="Rare", special=True),
    CardDef("STOKE", "Stoke", "Skill", 1, "Self", rarity="Rare", special=True),
    CardDef("AGGRESSION", "Aggression", "Power", 1, "Self", rarity="Rare", powers=(("AggressionPower", 1),)),
    CardDef("BARRICADE", "Barricade", "Power", 3, "Self", rarity="Rare", powers=(("BarricadePower", 1),)),
    CardDef("CRIMSON_MANTLE", "Crimson Mantle", "Power", 1, "Self", rarity="Rare",
            powers=(("CrimsonMantlePower", 7),)),
    CardDef("CRUELTY", "Cruelty", "Power", 1, "Self", rarity="Uncommon", powers=(("CrueltyPower", 25),)),
    CardDef("DARK_EMBRACE", "Dark Embrace", "Power", 2, "Self", rarity="Rare", powers=(("DarkEmbracePower", 1),)),
    CardDef("DEMON_FORM", "Demon Form", "Power", 3, "Self", rarity="Rare", powers=(("DemonFormPower", 3),)),
    CardDef("HELLRAISER", "Hellraiser", "Power", 2, "Self", rarity="Rare", powers=(("HellraiserPower", 1),)),
    CardDef("JUGGERNAUT", "Juggernaut", "Power", 2, "Self", rarity="Rare", powers=(("JuggernautPower", 6),)),
    CardDef("PYRE", "Pyre", "Power", 2, "Self", rarity="Rare", powers=(("PyrePower", 1),)),
    CardDef("UNMOVABLE", "Unmovable", "Power", 2, "Self", rarity="Rare", powers=(("UnmovablePower", 1),)),
    # Primal Force turns Attacks in hand into this.
    CardDef("GIANT_ROCK", "Giant Rock", "Attack", 1, "AnyEnemy", rarity="Token", damage=20),
    # The 53 single-player ColorlessCardPool cards, in pool order (multiplayer-only ones left out). special=True ones are
    # data only until Tasks 2-4 of the colorless plan add their logic.
    CardDef("ALCHEMIZE", "Alchemize", "Skill", 1, "Self", rarity="Rare", colorless=True, exhaust=True, generated=False, special=True),
    CardDef("ANOINTED", "Anointed", "Skill", 1, "Self", rarity="Rare", colorless=True, exhaust=True, special=True),
    CardDef("AUTOMATION", "Automation", "Power", 1, "Self", rarity="Uncommon", colorless=True, powers=(("AutomationPower", 1),)),
    CardDef("BEAT_DOWN", "Beat Down", "Skill", 3, "RandomEnemy", rarity="Rare", colorless=True, special=True),
    CardDef("BOLAS", "Bolas", "Attack", 0, "AnyEnemy", rarity="Rare", colorless=True, damage=3, special=True),
    CardDef("CALAMITY", "Calamity", "Power", 3, "Self", rarity="Rare", colorless=True, powers=(("CalamityPower", 1),)),
    CardDef("CATASTROPHE", "Catastrophe", "Skill", 2, "Self", rarity="Uncommon", colorless=True, special=True),
    CardDef("DARK_SHACKLES", "Dark Shackles", "Skill", 0, "AnyEnemy", rarity="Uncommon", colorless=True, exhaust=True, special=True),
    CardDef("DISCOVERY", "Discovery", "Skill", 1, "Self", rarity="Uncommon", colorless=True, exhaust=True, special=True),
    CardDef("DRAMATIC_ENTRANCE", "Dramatic Entrance", "Attack", 0, "AllEnemies", rarity="Uncommon", colorless=True, damage=11, exhaust=True, innate=True),
    CardDef("ENTROPY", "Entropy", "Power", 1, "Self", rarity="Rare", colorless=True, powers=(("EntropyPower", 1),)),
    CardDef("EQUILIBRIUM", "Equilibrium", "Skill", 2, "Self", rarity="Uncommon", colorless=True, block=13, powers=(("RetainHandPower", 1),)),
    CardDef("ETERNAL_ARMOR", "Eternal Armor", "Power", 3, "Self", rarity="Rare", colorless=True, powers=(("PlatingPower", 9),)),
    CardDef("FASTEN", "Fasten", "Power", 1, "Self", rarity="Uncommon", colorless=True, powers=(("FastenPower", 4),)),
    CardDef("FINESSE", "Finesse", "Skill", 0, "Self", rarity="Uncommon", colorless=True, block=4, draw=1),
    CardDef("FISTICUFFS", "Fisticuffs", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, damage=7, special=True),
    CardDef("FLASH_OF_STEEL", "Flash of Steel", "Attack", 0, "AnyEnemy", rarity="Uncommon", colorless=True, damage=5, draw=1),
    CardDef("GOLD_AXE", "Gold Axe", "Attack", 1, "AnyEnemy", rarity="Rare", colorless=True, special=True),
    CardDef("HAND_OF_GREED", "Hand of Greed", "Attack", 2, "AnyEnemy", rarity="Rare", colorless=True, damage=20, generated=False, special=True),
    CardDef("HIDDEN_GEM", "Hidden Gem", "Skill", 1, "Self", rarity="Rare", colorless=True, generated=False, special=True),
    CardDef("IMPATIENCE", "Impatience", "Skill", 0, "Self", rarity="Uncommon", colorless=True, special=True),
    CardDef("JACK_OF_ALL_TRADES", "Jack of All Trades", "Skill", 0, "Self", rarity="Uncommon", colorless=True, exhaust=True, special=True),
    CardDef("JACKPOT", "Jackpot", "Attack", 3, "AnyEnemy", rarity="Rare", colorless=True, damage=25, special=True),
    CardDef("MASTER_OF_STRATEGY", "Master of Strategy", "Skill", 0, "Self", rarity="Rare", colorless=True, draw=3, exhaust=True),
    CardDef("MAYHEM", "Mayhem", "Power", 2, "Self", rarity="Rare", colorless=True, powers=(("MayhemPower", 1),)),
    CardDef("MIND_BLAST", "Mind Blast", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, innate=True, special=True),
    CardDef("NOSTALGIA", "Nostalgia", "Power", 1, "Self", rarity="Rare", colorless=True, powers=(("NostalgiaPower", 1),)),
    CardDef("OMNISLICE", "Omnislice", "Attack", 0, "AnyEnemy", rarity="Uncommon", colorless=True, damage=8, special=True),
    CardDef("PANACHE", "Panache", "Power", 0, "Self", rarity="Uncommon", colorless=True, powers=(("PanachePower", 10),)),
    CardDef("PANIC_BUTTON", "Panic Button", "Skill", 0, "Self", rarity="Uncommon", colorless=True, block=30, exhaust=True, powers=(("NoBlockPower", 2),)),
    CardDef("PREP_TIME", "Prep Time", "Power", 1, "Self", rarity="Uncommon", colorless=True, powers=(("PrepTimePower", 4),)),
    CardDef("PRODUCTION", "Production", "Skill", 0, "Self", rarity="Uncommon", colorless=True, energy=2, exhaust=True),
    CardDef("PROLONG", "Prolong", "Skill", 0, "Self", rarity="Uncommon", colorless=True, exhaust=True, special=True),
    CardDef("PROWESS", "Prowess", "Power", 1, "Self", rarity="Uncommon", colorless=True, powers=(("StrengthPower", 1), ("DexterityPower", 1))),
    CardDef("PURITY", "Purity", "Skill", 0, "Self", rarity="Uncommon", colorless=True, exhaust=True, retain=True, special=True),
    CardDef("REND", "Rend", "Attack", 1, "AnyEnemy", rarity="Rare", colorless=True, special=True),
    CardDef("RESTLESSNESS", "Restlessness", "Skill", 0, "Self", rarity="Uncommon", colorless=True, retain=True, special=True),
    CardDef("ROLLING_BOULDER", "Rolling Boulder", "Power", 3, "Self", rarity="Rare", colorless=True, powers=(("RollingBoulderPower", 5),)),
    CardDef("SALVO", "Salvo", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, damage=12, powers=(("RetainHandPower", 1),)),
    CardDef("SCRAWL", "Scrawl", "Skill", 1, "Self", rarity="Rare", colorless=True, exhaust=True, special=True),
    CardDef("SECRET_TECHNIQUE", "Secret Technique", "Skill", 0, "Self", rarity="Rare", colorless=True, exhaust=True, special=True),
    CardDef("SECRET_WEAPON", "Secret Weapon", "Skill", 0, "Self", rarity="Rare", colorless=True, exhaust=True, special=True),
    CardDef("SEEKER_STRIKE", "Seeker Strike", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, damage=9, strike=True, special=True),
    CardDef("SHOCKWAVE", "Shockwave", "Skill", 2, "AllEnemies", rarity="Uncommon", colorless=True, weak=3, vulnerable=3, exhaust=True),
    # ponytail: Splash offers 3 other-character Attacks; the sim has Ironclad only, so its logic waits for those cards.
    CardDef("SPLASH", "Splash", "Skill", 1, "Self", rarity="Rare", colorless=True, special=True),
    CardDef("STRATAGEM", "Stratagem", "Power", 1, "Self", rarity="Uncommon", colorless=True, powers=(("StratagemPower", 1),)),
    CardDef("THE_BOMB", "The Bomb", "Skill", 2, "Self", rarity="Uncommon", colorless=True, special=True),
    CardDef("THE_GAMBIT", "The Gambit", "Skill", 0, "Self", rarity="Rare", colorless=True, block=50, powers=(("TheGambitPower", 1),)),
    CardDef("THINKING_AHEAD", "Thinking Ahead", "Skill", 0, "Self", rarity="Uncommon", colorless=True, exhaust=True, special=True),
    CardDef("THRUMMING_HATCHET", "Thrumming Hatchet", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, damage=11, special=True),
    CardDef("ULTIMATE_DEFEND", "Ultimate Defend", "Skill", 1, "Self", rarity="Uncommon", colorless=True, block=11, defend=True),
    CardDef("ULTIMATE_STRIKE", "Ultimate Strike", "Attack", 1, "AnyEnemy", rarity="Uncommon", colorless=True, damage=14, strike=True),
    CardDef("VOLLEY", "Volley", "Attack", 0, "RandomEnemy", rarity="Uncommon", colorless=True, damage=10, x_cost=True),
]}
# CardDef field changes for the upgraded card, from each card's OnUpgrade (MaxUpgradeLevel is 1 for all of these;
# statuses and Wound have 0 and no entry). An empty entry is upgradable, but the upgrade changes no CardDef field: the
# comment says what the engine does with it. `special` cards read card.damage etc. where a field changes here.
UPGRADES: dict[str, dict] = {
    "STRIKE_IRONCLAD": dict(damage=9), "DEFEND_IRONCLAD": dict(block=8), "BASH": dict(damage=10, vulnerable=3),
    "ANGER": dict(damage=8), "BLOOD_WALL": dict(block=20), "BLOODLETTING": dict(energy=3),
    "BODY_SLAM": dict(cost=0), "BREAKTHROUGH": dict(damage=13), "CINDER": dict(damage=24), "HAVOC": dict(cost=0),
    "HEADBUTT": dict(damage=12), "IRON_WAVE": dict(block=7, damage=7), "MOLTEN_FIST": dict(damage=14),
    "PERFECTED_STRIKE": dict(damage_per_strike=3), "POMMEL_STRIKE": dict(damage=10, draw=2),
    "SETUP_STRIKE": dict(damage=9, temp_strength=4), "SHRUG_IT_OFF": dict(block=11),
    "SWORD_BOOMERANG": dict(hits=4), "THUNDERCLAP": dict(damage=7), "TREMBLE": dict(vulnerable=4),
    "TRUE_GRIT": dict(block=9),  # engine: the player chooses the card to exhaust
    "TWIN_STRIKE": dict(damage=7),
    "ARMAMENTS": {},  # engine: upgrade every upgradable card in hand instead of choosing one
    "ASHEN_STRIKE": {},  # engine: +4 per exhausted card
    "BLUDGEON": dict(damage=42),
    "BULLY": {},  # engine: +3 per Vulnerable
    "DISMANTLE": dict(damage=10),
    "FIGHT_ME": dict(damage=6),  # engine: 4 Strength to you, enemy still +1
    "HEMOKINESIS": dict(damage=20), "HOWL_FROM_BEYOND": dict(damage=24),
    "PILLAGE": dict(damage=9),
    "RAMPAGE": {},  # engine: +10 per play
    "SPITE": {},  # engine: 3 hits when HP was lost this turn
    "STOMP": dict(damage=15), "UNRELENTING": dict(damage=20), "UPPERCUT": dict(weak=2, vulnerable=2),
    "WHIRLWIND": dict(damage=8), "BATTLE_TRANCE": dict(draw=4),
    "BURNING_PACT": {},  # engine: draw 3
    "COLOSSUS": dict(block=7),
    "DOMINATE": {},  # engine: 2 Vulnerable
    "DRUM_OF_BATTLE": {},  # engine: 3 energy when it is exhausted
    "EVIL_EYE": {},  # engine: block 11
    "EXPECT_A_FIGHT": {},  # engine: Block 16 + 8 x Strength
    "FLAME_BARRIER": dict(block=16, powers=(("FlameBarrierPower", 6),)),
    "FORGOTTEN_RITUAL": {},  # engine: 4 energy
    "INFERNAL_BLADE": dict(cost=0),
    "RAGE": dict(powers=(("RagePower", 5),)),
    "SECOND_WIND": {},  # engine: 7 block per exhausted card
    "TAUNT": dict(block=7, vulnerable=2),
    "FEEL_NO_PAIN": dict(powers=(("FeelNoPainPower", 4),)), "INFERNO": dict(powers=(("InfernoPower", 9),)),
    "INFLAME": dict(powers=(("StrengthPower", 3),)),
    "JUGGLING": dict(innate=True),
    "RUPTURE": dict(powers=(("RupturePower", 2),)), "STAMPEDE": dict(cost=1),
    "STONE_ARMOR": dict(powers=(("PlatingPower", 6),)), "VICIOUS": dict(powers=(("ViciousPower", 2),)),
    "CONFLAGRATION": dict(hits=5),
    "FEED": dict(damage=12),  # engine: +4 max HP on a kill
    "FIEND_FIRE": dict(damage=10),
    "MANGLE": dict(damage=26),  # engine: Strength loss 15
    "PACTS_END": dict(damage=24),
    "TEAR_ASUNDER": dict(damage=7),
    "THRASH": dict(damage=6),
    "BRAND": {},  # engine: gain 2 Strength
    "CASCADE": {},  # engine: upgraded plays X+1 cards (see Cascade.cs IsUpgraded)
    "IMPERVIOUS": dict(block=40), "NOT_YET": dict(heal=13), "OFFERING": dict(draw=5),
    "ONE_TWO_PUNCH": dict(powers=(("OneTwoPunchPower", 2),)),
    "PRIMAL_FORCE": {},  # engine: the Giant Rocks it makes are upgraded (GIANT_ROCK+)
    "STOKE": {},  # engine: upgrade the cards it adds to hand
    "AGGRESSION": dict(innate=True),
    "BARRICADE": dict(cost=2), "CRIMSON_MANTLE": dict(powers=(("CrimsonMantlePower", 10),)),
    "CRUELTY": dict(powers=(("CrueltyPower", 50),)), "DARK_EMBRACE": dict(cost=1),
    "DEMON_FORM": dict(powers=(("DemonFormPower", 4),)), "HELLRAISER": dict(cost=1),
    "JUGGERNAUT": dict(powers=(("JuggernautPower", 8),)),
    "PYRE": dict(powers=(("PyrePower", 2),)),  # PyrePower amount is the energy per turn
    "UNMOVABLE": dict(cost=1), "GIANT_ROCK": dict(damage=24),
    # Colorless. Field changes from OnUpgrade; "engine:" notes say what a special card's logic reads.
    "ALCHEMIZE": dict(cost=0), "ANOINTED": dict(retain=True), "AUTOMATION": dict(cost=0),
    "BEAT_DOWN": {},  # engine: 4 cards instead of 3
    "BOLAS": dict(damage=4), "CALAMITY": dict(cost=2),
    "CATASTROPHE": {},  # engine: 3 cards instead of 2
    "DARK_SHACKLES": {},  # engine: Strength loss 15 instead of 9
    "DISCOVERY": dict(exhaust=False), "DRAMATIC_ENTRANCE": dict(damage=15), "ENTROPY": dict(innate=True),
    "EQUILIBRIUM": dict(block=16), "ETERNAL_ARMOR": dict(powers=(("PlatingPower", 12),)),
    "FASTEN": dict(powers=(("FastenPower", 6),)),
    "FINESSE": dict(block=7), "FISTICUFFS": dict(damage=9), "FLASH_OF_STEEL": dict(damage=8),
    "GOLD_AXE": dict(retain=True),
    "HAND_OF_GREED": dict(damage=25),  # engine: 25 gold on a kill
    "HIDDEN_GEM": {},  # engine: Replay 3 instead of 2
    "IMPATIENCE": {},  # engine: 3 cards instead of 2
    "JACK_OF_ALL_TRADES": {},  # engine: 2 cards instead of 1
    "JACKPOT": dict(damage=30),  # engine: the 3 cards it creates are upgraded
    "MASTER_OF_STRATEGY": dict(draw=4), "MAYHEM": dict(cost=1),
    "MIND_BLAST": dict(cost=0), "NOSTALGIA": dict(cost=0), "OMNISLICE": dict(damage=11),
    "PANACHE": dict(powers=(("PanachePower", 14),)),
    "PANIC_BUTTON": dict(block=40), "PREP_TIME": dict(powers=(("PrepTimePower", 6),)),
    "PRODUCTION": dict(energy=3), "PROLONG": dict(exhaust=False),
    "PROWESS": dict(powers=(("StrengthPower", 2), ("DexterityPower", 2))),
    "PURITY": {},  # engine: exhaust up to 5 cards instead of 3
    "REND": {},  # engine: 12 base, +8 per debuff instead of 10, +5
    "RESTLESSNESS": {},  # engine: 3 cards and 3 energy instead of 2 and 2
    "ROLLING_BOULDER": dict(powers=(("RollingBoulderPower", 10),)),
    "SALVO": dict(damage=16), "SCRAWL": dict(retain=True), "SECRET_TECHNIQUE": dict(exhaust=False),
    "SECRET_WEAPON": dict(exhaust=False), "SEEKER_STRIKE": dict(damage=12),
    "SHOCKWAVE": dict(weak=5, vulnerable=5),
    "SPLASH": {},  # engine: the 3 Attacks it offers are upgraded
    "STRATAGEM": dict(cost=0),
    "THE_BOMB": {},  # engine: 50 damage instead of 40
    "THE_GAMBIT": dict(block=75), "THINKING_AHEAD": dict(exhaust=False), "THRUMMING_HATCHET": dict(damage=14),
    "NEOWS_FURY": dict(damage=14), "BREAK": dict(damage=30, vulnerable=7), "RELAX": dict(block=18),
    "PECK": dict(hits=4), "TORIC_TOUGHNESS": dict(block=7),
    "SQUASH": dict(damage=12, vulnerable=3), "EXTERMINATE": dict(damage=4),
    "METAMORPHOSIS": {},  # engine: 5 Attacks instead of 3
    "ENLIGHTENMENT": {},  # engine: for the rest of combat instead of this turn
    "BRIGHTEST_FLAME": dict(energy=3, draw=3), "CORRUPTION": dict(cost=2), "LUMINESCE": dict(energy=3),
    "ULTIMATE_DEFEND": dict(block=15), "ULTIMATE_STRIKE": dict(damage=20), "VOLLEY": dict(damage=14),
}
UPGRADABLE = frozenset(UPGRADES)
for _id, _changes in UPGRADES.items():
    _c = CARDS[_id]
    CARDS[_id + "+"] = replace(_c, id=_id + "+", title=_c.title + "+", **_changes)  # CardModel.Title appends "+"


def is_upgraded(cid: str) -> bool:
    return cid.endswith("+")


def base_id(cid: str) -> str:
    return cid[:-1] if is_upgraded(cid) else cid


ENCH_FIELDS = ("ench", "ench_amount", "src")  # an enchanted copy's name, amount and the run-deck card it came from


def carry_enchantment(src: str, dst: str) -> str:
    """Copy src's enchantment onto dst (a str subclass); returns dst."""
    for f in ENCH_FIELDS:
        if hasattr(src, f):
            setattr(dst, f, getattr(src, f))
    return dst


class DeckCard(str):
    """A combat copy of a run-deck card (CardModel.DeckVersion is set): deck is that deck card's id. Upgrading it
    this fight keeps the link; generated cards and clones are plain strs, with no deck card. An enchantment rides along."""

    def __new__(cls, cid: str, deck: str | None = None):
        card = super().__new__(cls, cid)
        card.deck = deck or cid
        return carry_enchantment(cid, card)


def upgrade(cid: str) -> str:
    """The upgraded id, or cid unchanged if it's upgraded already or can't be (statuses, Wound). An enchantment stays."""
    if cid not in UPGRADABLE:
        return cid
    if isinstance(cid, DeckCard):
        up = carry_enchantment(cid, DeckCard(cid + "+", cid.deck))
    else:
        up = carry_enchantment(cid, DeckCard(cid + "+")) if enchantment(cid) else cid + "+"
    if hasattr(cid, "ench_state"):  # CardCmd.Upgrade upgrades the card in place: Swift / Sown / Glam stay fired, Momentum keeps its growth
        up.ench_state = cid.ench_state
    return up


# --- Enchantments (EnchantmentModel.cs, Models.Enchantments/<Name>.cs). The order is the observation order. ---
ENCHANTMENTS = ("SHARP", "ADROIT", "MOMENTUM", "ROYALLY_APPROVED", "SWIFT", "GOOPY", "CLONE", "IMBUED", "TEZCATARAS_EMBER",
                "SOWN", "SLITHER", "NIMBLE", "GLAM",
                "PERFECT_FIT", "VIGOROUS", "CORRUPTED")  # Act 2 events: Field of Man-Sized Holes, Stone of All Time, Symbiote
# CardModel.GainsBlock overrides (=> true) among the modeled cards: Nimble's CanEnchant.
GAINS_BLOCK = frozenset({"ARMAMENTS", "BLOOD_WALL", "COLOSSUS", "DEFEND_IRONCLAD", "EQUILIBRIUM", "EVIL_EYE", "EXPECT_A_FIGHT",
                         "FINESSE", "FISTICUFFS", "FLAME_BARRIER", "IMPERVIOUS", "IRON_WAVE", "PANIC_BUTTON", "RELAX",
                         "SECOND_WIND", "SHRUG_IT_OFF", "TAUNT", "THE_GAMBIT", "TRUE_GRIT", "ULTIMATE_DEFEND"})
# OnEnchant keywords: Royally Approved (Innate, Retain), Goopy (Exhaust), Tezcatara's Ember (Eternal; its cost 0 is in engine.cost).
ENCHANT_KEYWORDS = {"ROYALLY_APPROVED": frozenset({"Innate", "Retain"}), "GOOPY": frozenset({"Exhaust"}),
                    "TEZCATARAS_EMBER": frozenset({"Eternal"})}


def enchantment(card: str) -> tuple[str, int] | None:
    name = getattr(card, "ench", None)
    return (name, card.ench_amount) if name else None


def can_enchant(card: str, name: str) -> bool:
    """EnchantmentModel.CanEnchant: not Status / Curse / Quest, not Unplayable (in the deck), not already enchanted (none of
    these stack), then the enchantment's own rule."""
    c = CARDS[card]
    if enchantment(card) or c.type in ("Status", "Curse", "Quest") or c.cost < 0:
        return False
    if name in ("SHARP", "MOMENTUM", "VIGOROUS", "CORRUPTED"):
        return c.type == "Attack"
    if name == "ROYALLY_APPROVED":
        return c.type in ("Attack", "Skill")
    if name == "GOOPY":
        return c.defend
    if name == "IMBUED":
        return c.type == "Skill"
    if name == "SLITHER":
        return not c.x_cost
    if name == "NIMBLE":
        return base_id(card) in GAINS_BLOCK
    return True


def enchanted(card: str, name: str, amount: int) -> "DeckCard":
    """CardCmd.Enchant on a copy of card (same id, deck link kept)."""
    out = DeckCard(str(card), getattr(card, "deck", None))
    out.ench, out.ench_amount = name, amount
    out.src = getattr(card, "src", None)
    return out


def keywords(card: str) -> frozenset[str]:
    """The card's keywords plus its enchantment's."""
    c = CARDS[card]
    own = {k for k, on in (("Exhaust", c.exhaust), ("Ethereal", c.ethereal), ("Retain", c.retain), ("Innate", c.innate)) if on}
    e = enchantment(card)
    return frozenset(own | (ENCHANT_KEYWORDS.get(e[0], frozenset()) if e else set()))


# CurseCardPool minus the ones with CanBeGeneratedByModifiers false (Greed, Curse of the Bell) and the unmodeled curses.
CURSE_POOL = ("CLUMSY", "DEBT", "DECAY", "DOUBT", "GUILTY", "INJURY", "NORMALITY", "REGRET", "SHAME", "WRITHE")
ETERNAL = frozenset({"GREED", "CURSE_OF_THE_BELL"})  # CardKeyword.Eternal: not removable, transformable or offered by a deck prompt

# ponytail: COMMONS leaves Armaments out; act.REWARD_POOLS appends it last so seeded offers keep their order.
COMMONS, UNCOMMONS, RARES = (tuple(sorted(cid for cid in CARDS if CARDS[cid].rarity == r and cid != "ARMAMENTS" and not is_upgraded(cid)
                                           and not CARDS[cid].colorless))
                              for r in ("Common", "Uncommon", "Rare"))
# CardFactory.FilterForCombat: what Stoke / Infernal Blade draw from (uniformly, unlocked pool).
# Armaments is last (it isn't in COMMONS), so the draws over the other cards keep their order.
GENERATED = tuple(c for c in COMMONS + UNCOMMONS + RARES + ("ARMAMENTS",) if CARDS[c].generated)
# ColorlessCardPool order (Anointed etc. are Rare, the rest Uncommon). The shop sells all but NOT_BUYABLE.
COLORLESS_UNCOMMONS, COLORLESS_RARES = (tuple(c for c in CARDS if CARDS[c].colorless and CARDS[c].rarity == r and not is_upgraded(c))
                                        for r in ("Uncommon", "Rare"))
COLORLESS = COLORLESS_UNCOMMONS + COLORLESS_RARES
# ponytail: Splash offers other characters' Attacks (the sim has Ironclad only), so it is unsold and never created.
NOT_BUYABLE = frozenset({"SPLASH"})
# Colorless cards Jack of All Trades etc. can create (CanBeGeneratedInCombat).
# ponytail: Splash is left out (its effect needs other characters' Attacks); add it with those cards.
COLORLESS_GENERATED = tuple(c for c in COLORLESS if CARDS[c].generated and c != "SPLASH")
CHOICE_CARDS = ("BRAND", "BURNING_PACT", "HEADBUTT")


def starter_deck() -> list[str]:
    """5x Strike, 4x Defend, 1x Bash — the Ironclad's starting deck."""
    return ["STRIKE_IRONCLAD"] * 5 + ["DEFEND_IRONCLAD"] * 4 + ["BASH"]


def card_to_dict(card_id: str, cost: int, can_play: bool) -> dict:
    """cost/can_play come from the engine (SimCombat.cost), which knows this turn's modifiers."""
    c = CARDS[card_id]
    up, base = is_upgraded(card_id), CARDS[base_id(card_id)]
    return {
        "id": base_id(card_id),
        "name": base.title.replace(" ", "") + ("Ironclad" if base.id.endswith("IRONCLAD") else ""),
        "title": c.title,
        "type": c.type,
        "rarity": c.rarity,
        "cost": cost,
        "canPlay": can_play,
        "targetType": c.target_type,
        "upgraded": up,
        "upgradeLevel": int(up),
        "keywords": ["Exhaust"] * c.exhaust + ["Ethereal", "Unplayable"] * c.ethereal + ["Retain"] * c.retain + ["Innate"] * c.innate,
        "enchantment": (enchantment(card_id) or (None, 0))[0],
        "enchantmentAmount": (enchantment(card_id) or (None, 0))[1],
    }
