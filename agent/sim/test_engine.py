"""Self-check for the sim's ported rules: python -m sim.test_engine (from agent/)."""
import random
from dataclasses import replace

from .cards import COLORLESS_GENERATED, DeckCard
from .engine import PLAYER_MAX_HP, MONSTERS, SimCombat, SimClient, pick_move, player_attack_damage, ENCOUNTERS

# Damage: floor(base * 1.5 vuln * 0.7 shrink), exact.
assert player_attack_damage(6, False, False) == 6
assert player_attack_damage(6, True, False) == 9
assert player_attack_damage(6, False, True) == 4  # 4.2
assert player_attack_damage(6, True, True) == 6  # 6.3
assert player_attack_damage(20, False, True) == 14  # float 20*0.7 would floor to 13

rng = random.Random(0)
# CannotRepeat on both branches => strict alternation after a random first move.
leaf = MONSTERS["LEAF_SLIME_S"]
log = [pick_move(leaf.first, [], rng)]
for _ in range(20):
    log.append(pick_move(leaf.follow[log[-1]], log, rng))
assert all(a != b for a, b in zip(log, log[1:])), log
# Twig M: Pokey Pounce at most twice in a row, Sticky Shot never twice in a row.
twig = MONSTERS["TWIG_SLIME_M"]
log = [twig.first]
for _ in range(500):
    log.append(pick_move(twig.follow[log[-1]], log, rng))
s = "".join("P" if m == "POKEY_POUNCE_MOVE" else "S" for m in log)
assert "PPP" not in s and "SS" not in s and "PP" in s, s[:40]

# Flyconid: cooldowns can zero every branch; the game then falls back to the first one.
fly = MONSTERS["FLYCONID"]
assert pick_move(fly.follow["SMASH_MOVE"], ["VULNERABLE_SPORES_MOVE", "FRAIL_SPORES_MOVE", "SMASH_MOVE"], rng) \
    == "VULNERABLE_SPORES_MOVE"
# Mawler: Roar at most once per fight.
log = ["CLAW_MOVE"]
for _ in range(200):
    log.append(pick_move(MONSTERS["MAWLER"].follow[log[-1]], log, rng))
assert log.count("ROAR_MOVE") <= 1, log

# Slimed: costs 1, draws 1, exhausts.
c = SimCombat(rng=random.Random(1))
c.fight("NIBBITS_WEAK")
c.hand[0] = "SLIMED"
n = len(c.hand)
c.play_card(0)
assert c.energy == 2 and len(c.hand) == n and c.exhaust_pile == ["SLIMED"]

# Targeting: hits the chosen combatId; dead/out-of-range targets are rejected.
c = SimCombat(rng=random.Random(3))
c.fight("SLIMES_WEAK")
c.hand[0] = "STRIKE_IRONCLAD"
hp = [e.hp for e in c.enemies]
c.play_card(0, 3)
assert [e.hp for e in c.enemies] == hp[:2] + [max(0, hp[2] - 6)], (hp, [e.hp for e in c.enemies])
c.enemies[1].hp = 0
c.hand[0] = "STRIKE_IRONCLAD"
assert c.play_card(0, 2)["error"] == "invalid_target" and c.play_card(0, 9)["error"] == "invalid_target"

# Killing the Shrinker Beetle removes the player's Shrink (ShrinkPower.AfterDeath).
c = SimCombat(rng=random.Random(5))
c.fight("OVERGROWTH_CRAWLERS")
c.shrunk, c.enemies[0].hp, c.hand[0] = True, 1, "STRIKE_IRONCLAD"
c.play_card(0, 1)
assert not c.shrunk and c.in_combat

# Slippery: first HP loss capped at 1. Artifact: eats Bash's Vulnerable.
c = SimCombat(rng=random.Random(6))
c.fight("INKLETS_NORMAL")
hp = c.enemies[0].hp
c.hand[0] = "STRIKE_IRONCLAD"
c.play_card(0, 1)
assert c.enemies[0].hp == hp - 1 and c.enemies[0].slippery == 0
c = SimCombat(rng=random.Random(6))
c.fight("CUBEX_CONSTRUCT_NORMAL")
assert c.enemies[0].block == 13 and c.enemies[0].artifact == 1
c.hand[0] = "BASH"
c.play_card(0, 1)
assert c.enemies[0].vulnerable == 0 and c.enemies[0].artifact == 0 and c.enemies[0].block == 5

# Tangled: Attacks cost +1 for one player turn.
c = SimCombat(rng=random.Random(7))
c.fight("VINE_SHAMBLER_NORMAL")
c.enemies[0].move = "GRASPING_VINES_MOVE"
c.end_turn()
assert c.tangled == 1 and c.combat_dict()["player"]["hand"][0]["cost"] in (1, 2, 3)
assert all(h["cost"] == 2 for h in c.combat_dict()["player"]["hand"] if h["id"] == "STRIKE_IRONCLAD")
c.end_turn()
assert c.tangled == 0

# Constrict: blockable damage at the end of the player's turn; gone when the Strangler dies.
c = SimCombat(rng=random.Random(8))
c.fight("SLITHERING_STRANGLER_NORMAL")
c.constrict, c.player_block, hp = 3, 1, c.player_hp
c.enemies[-1].move = "CONSTRICT"
for e in c.enemies[:-1]:
    e.hp = 0
c.end_turn()
assert c.player_hp == hp - 2 and c.constrict == 6, (c.player_hp, hp, c.constrict)
c.enemies[-1].hp, c.hand[0] = 1, "STRIKE_IRONCLAD"
c.play_card(0, len(c.enemies))
assert not c.in_combat and c.won and c.constrict == 0

# Fogmog: summons an Eye (acts next turn); the Eye revives, Dazed is Ethereal, and killing
# Fogmog wins with the Eye alive.
c = SimCombat(rng=random.Random(9))
c.fight("FOGMOG_NORMAL")
c.end_turn()
eye = c.enemies[0]  # summons go in front (FogmogNormal.Slots)
assert eye.defn.model_id == "EYE_WITH_TEETH" and eye.move == "DISTRACT_MOVE" and "DAZED" not in c.discard_pile
c.end_turn()
assert sum(pile.count("DAZED") for pile in (c.draw_pile, c.hand, c.discard_pile, c.exhaust_pile)) == 3
eye.hp = 1
c.hand[0] = "STRIKE_IRONCLAD"
c.play_card(0, 1)
assert not eye.is_alive and eye.in_combat and c.in_combat and eye.move == "REVIVE_MOVE"
assert [e["isAlive"] for e in c.combat_dict()["enemies"]] == [False, True]
c.hand.append("DAZED")
c.end_turn()
assert eye.hp == eye.max_hp and eye.move == "DISTRACT_MOVE" and "DAZED" in c.exhaust_pile
c.enemies[1].hp, c.hand[0] = 1, "STRIKE_IRONCLAD"
c.play_card(0, 2)
assert c.won and eye.is_alive
w = __import__("collections").Counter(pick_move(MONSTERS["FOGMOG"].follow["SWIPE_MOVE"], ["SWIPE_MOVE"], rng)
                                       for _ in range(5000))
assert 0.36 < w["SWIPE_RANDOM_MOVE"] / 5000 < 0.44, w

# Ironclad Commons.
def solo(hand, encounter="MAWLER_NORMAL", seed=10):
    """A fight with a known hand, empty piles and 3 energy."""
    c = SimCombat(rng=random.Random(seed))
    c.fight(encounter)
    c.hand, c.draw_pile, c.discard_pile, c.exhaust_pile = list(hand), ["DEFEND_IRONCLAD"] * 5, [], []
    c.player_block = 0
    return c


c = solo(["TWIN_STRIKE", "SETUP_STRIKE", "STRIKE_IRONCLAD"])
hp = c.enemies[0].hp
c.play_card(0, 1)  # Twin Strike 5x2
c.play_card(0, 1)  # Setup Strike 7, then +3 Strength this turn (2026-11-20 patch)
c.play_card(0, 1)  # Strike 6+3
assert hp - c.enemies[0].hp == 10 + 7 + 9 and c.strength == 3
c.end_turn()
assert c.strength == 0 and c.temp_strength == 0
c = solo(["IRON_WAVE", "BODY_SLAM"])
hp = c.enemies[0].hp
c.play_card(0, 1)
c.play_card(0, 1)  # Body Slam = current block (5)
assert hp - c.enemies[0].hp == 10 and c.player_block == 5
c = solo(["PERFECTED_STRIKE"])
c.draw_pile, hp = ["STRIKE_IRONCLAD"] * 3, c.enemies[0].hp
c.play_card(0, 1)  # 6 + 2 * (3 Strikes + itself)
assert hp - c.enemies[0].hp == 14
c = solo(["BASH", "MOLTEN_FIST"])
c.play_card(0, 1)
c.play_card(0, 1)  # Vulnerable 2 doubled to 4; Exhaust
assert c.enemies[0].vulnerable == 4 and c.exhaust_pile == ["MOLTEN_FIST"]
c = solo(["THUNDERCLAP", "BREAKTHROUGH"], "SLIMES_NORMAL")
hps = [e.hp for e in c.enemies]
c.play_card(0)
c.play_card(0)
assert all(e.vulnerable == 1 for e in c.enemies if e.is_alive) and c.player_hp == PLAYER_MAX_HP - 1
assert [max(0, h - 4 - 13) for h in hps] == [e.hp for e in c.enemies]  # 4, then 9 x1.5
c = solo(["BLOODLETTING", "BLOOD_WALL"])
c.play_card(0)
assert c.energy == 5 and c.player_hp == PLAYER_MAX_HP - 3
c.play_card(0)
assert c.player_block == 16 and c.player_hp == PLAYER_MAX_HP - 5
c = solo(["ANGER", "SHRUG_IT_OFF"])
c.play_card(0, 1)
assert sorted(c.discard_pile) == ["ANGER", "ANGER"] and c.energy == 3
c.play_card(0)
assert c.player_block == 8 and c.hand == ["DEFEND_IRONCLAD"]
c = solo(["CINDER", "DEFEND_IRONCLAD", "DEFEND_IRONCLAD"])
c.play_card(0, 1)
assert len(c.hand) == 1 and c.exhaust_pile == ["DEFEND_IRONCLAD"]
c = solo(["HAVOC"])
c.draw_pile = ["DEFEND_IRONCLAD", "TWIN_STRIKE"]  # top is the end
hp = c.enemies[0].hp
c.play_card(0)  # plays the top card (Twin Strike) for free and exhausts it; Havoc is discarded
assert hp - c.enemies[0].hp == 10 and c.energy == 2 and c.exhaust_pile == ["TWIN_STRIKE"] and c.discard_pile == ["HAVOC"]
c = solo(["TREMBLE"], "CUBEX_CONSTRUCT_NORMAL")
c.play_card(0, 1)  # Artifact eats it
assert c.enemies[0].vulnerable == 0 and c.enemies[0].artifact == 0
c = solo(["SWORD_BOOMERANG"], "SLIMES_NORMAL")
total = sum(e.hp for e in c.enemies)
c.play_card(0)
assert total - sum(e.hp for e in c.enemies) <= 9 and len(c.discard_pile) == 1

# Ironclad Uncommons and Rares (Mawler: 72 HP, opens CLAW 4x2).
c = solo(["WHIRLWIND"])
c.play_card(0)  # X = 3 energy: 3 x 5
assert c.enemies[0].hp == 72 - 15 and c.energy == 0
c = solo(["FEEL_NO_PAIN", "TRUE_GRIT", "STRIKE_IRONCLAD"])
c.play_card(0); c.play_card(0)  # 7 block, exhaust the Strike: +3
assert c.player_block == 10 and c.exhaust_pile == ["STRIKE_IRONCLAD"] and c.discard_pile == ["TRUE_GRIT"]
c = solo(["RUPTURE", "HEMOKINESIS", "STRIKE_IRONCLAD"])
c.play_card(0); c.play_card(0, 1)  # Strength comes after the card that cost the HP
assert c.enemies[0].hp == 72 - 15 and c.strength == 1 and c.player_hp == PLAYER_MAX_HP - 2
c.play_card(0, 1)
assert c.enemies[0].hp == 72 - 15 - 7
c = solo(["INFERNO"])
c.play_card(0); c.end_turn()  # Mawler's claw is blocked by nothing: 8 HP, then Inferno's 1 at turn start
assert c.player_hp == PLAYER_MAX_HP - 8 - 1 and c.enemies[0].hp == 72 - 6
c = solo(["UNMOVABLE", "DEFEND_IRONCLAD", "DEFEND_IRONCLAD"])
c.energy = 4
c.play_card(0); c.play_card(0); c.play_card(0)  # the first block card this turn is doubled
assert c.player_block == 10 + 5
c = solo(["TRUE_GRIT", "STRIKE_IRONCLAD"])
c.play_card(0)  # exhausts the Strike, so Evil Eye blocks twice
c.hand = ["EVIL_EYE"]
c.play_card(0)
assert c.player_block == 7 + 16
c = solo(["JUGGERNAUT", "DEFEND_IRONCLAD"])
c.play_card(0); c.play_card(0)
assert c.enemies[0].hp == 72 - 6
c = solo(["FLAME_BARRIER"])
c.play_card(0); c.end_turn()  # Claw 4x2 into 12 block: 4 back per hit
assert c.enemies[0].hp == 72 - 8 and c.player_hp == PLAYER_MAX_HP and "FlameBarrierPower" not in c.pw
c = solo(["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "STOMP"])
c.play_card(0, 1); c.play_card(0, 1)
assert c.cost("STOMP") == 1 and c.can_play("STOMP")
c = solo(["ONE_TWO_PUNCH", "STRIKE_IRONCLAD", "STRIKE_IRONCLAD"])
c.play_card(0); c.play_card(0, 1)
assert c.enemies[0].hp == 72 - 12 and "OneTwoPunchPower" not in c.pw
c.play_card(0, 1)
assert c.enemies[0].hp == 72 - 18
c = solo(["JUGGLING", "ANGER", "ANGER", "ANGER"])
c.play_card(0); c.play_card(0, 1); c.play_card(0, 1); c.play_card(0, 1)
assert c.hand == ["ANGER"]  # the 3rd Attack this turn is copied into hand
c = solo(["BATTLE_TRANCE", "POMMEL_STRIKE"])
c.play_card(0)
assert len(c.hand) == 4 and c.pw == {"NoDrawPower": 1}
c.play_card(c.hand.index("POMMEL_STRIKE"), 1)
assert len(c.hand) == 3
c.end_turn()
assert "NoDrawPower" not in c.pw and len(c.hand) == 5
c = solo(["BARRICADE", "DEFEND_IRONCLAD"])
c.energy = 4
c.play_card(0); c.play_card(0); c.end_turn()  # Claw 4x2 into 5 block: 2 left, kept
assert c.player_block == 0 and c.player_hp == PLAYER_MAX_HP - 3
c = solo(["COLOSSUS", "BASH"])
c.play_card(0); c.play_card(0, 1); c.end_turn()  # Vulnerable Mawler hits for half: 2 x 2 into 5 block
assert c.player_hp == PLAYER_MAX_HP and "ColossusPower" not in c.pw
c = solo(["UPPERCUT"])
c.play_card(0, 1)
assert c.enemies[0].weak == 1 and c.enemies[0].vulnerable == 1
assert c.combat_dict()["enemies"][0]["intent"]["intents"][0]["damage"] == 3  # 4 x 0.75
c.end_turn()
assert c.player_hp == PLAYER_MAX_HP - 6 and c.enemies[0].weak == 0
c = solo(["MANGLE"])
c.play_card(0, 1)
assert c.enemies[0].strength == -10 and c.enemies[0].mangle == 10
c.end_turn()
assert c.player_hp == PLAYER_MAX_HP and c.enemies[0].strength == 0
c = solo(["FEED"])
c.enemies[0].hp = 5
c.play_card(0, 1)
assert c.won and c.player_max_hp == PLAYER_MAX_HP + 3
c = solo(["PACTS_END", "PACTS_END"])
c.play_card(0)
assert c.enemies[0].hp == 72
c.exhaust_pile = ["WOUND"] * 3
c.play_card(0)
assert c.enemies[0].hp == 72 - 18
c = solo(["DARK_EMBRACE", "TRUE_GRIT", "STRIKE_IRONCLAD"])
c.play_card(0); c.play_card(0)  # exhausts the Strike, draws a Defend
assert c.hand == ["DEFEND_IRONCLAD"]
c = solo(["HELLRAISER"])
c.draw_pile = ["DEFEND_IRONCLAD"] * 4 + ["TWIN_STRIKE"]
c.play_card(0); c.end_turn()  # Claw 8, then the drawn Twin Strike plays itself
assert c.enemies[0].hp == 72 - 10 and "TWIN_STRIKE" in c.discard_pile and len(c.hand) == 4
c = solo(["PILLAGE"], encounter="CEREMONIAL_BEAST_BOSS")  # Ringing + Hellraiser: Strikes go to discard
c.ringing, c.pw["HellraiserPower"] = True, 1
c.draw_pile, c.discard_pile = ["STRIKE_IRONCLAD"] * 2, ["STRIKE_IRONCLAD"] * 3
c.play_card(0, 1)  # used to reshuffle forever; now stops after one pass
assert c.hand == [] and len(c.draw_pile) + len(c.discard_pile) == 6  # 5 Strikes + Pillage
c = solo(["RAMPAGE", "RAMPAGE"])
c.play_card(0, 1); c.play_card(0, 1)
assert c.enemies[0].hp == 72 - 10 - 15
# ExpectAFight.cs (2026-11-20): cost 3, Block 15 + 5 x max(0, Strength); upgraded 16 + 8 x. No energy, no NoEnergyGain.
from .cards import CARDS as _CARDS  # noqa: E402
assert _CARDS["EXPECT_A_FIGHT"].cost == _CARDS["EXPECT_A_FIGHT+"].cost == 3
c = solo(["EXPECT_A_FIGHT", "STRIKE_IRONCLAD"]); c.strength = 2; c.play_card(0)
assert c.player_block == 25 and c.energy == 0 and "NoEnergyGainPower" not in c.pw
c = solo(["EXPECT_A_FIGHT"]); c.strength = -3; c.play_card(0); assert c.player_block == 15  # negative Strength counts as 0
c = solo(["SETUP_STRIKE", "EXPECT_A_FIGHT"]); c.energy = 4; c.play_card(0, 1); c.play_card(0)
assert c.player_block == 15 + 5 * 3  # temporary Strength counts
c = solo(["EXPECT_A_FIGHT"]); c.dexterity, c.frail = 2, 1; c.play_card(0); assert c.player_block == (15 + 2) * 3 // 4
# ForgottenRitual.cs (2026-11-20): the energy no longer needs an exhausted card this turn.
c = solo(["FORGOTTEN_RITUAL"]); c.play_card(0); assert c.energy == 3 - 1 + 3
c = solo(["STONE_ARMOR"])
c.play_card(0); c.end_turn()  # 4 block at end of turn soaks the Claw's 8 down to 4
assert c.player_hp == PLAYER_MAX_HP - 4 and c.pw["PlatingPower"] == 3
c = solo(["INFERNAL_BLADE"])
c.play_card(0)
assert len(c.hand) == 1 and c.cost(c.hand[0]) == 0 and c.exhaust_pile == ["INFERNAL_BLADE"]
c = solo(["PRIMAL_FORCE", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD"])
c.play_card(0)
assert c.hand == ["GIANT_ROCK", "DEFEND_IRONCLAD"]
c = solo(["CRUELTY", "BASH", "STRIKE_IRONCLAD"])
c.energy = 4
c.play_card(0); c.play_card(0, 1); c.play_card(0, 1)  # 6 x 1.75
assert c.enemies[0].hp == 72 - 8 - 10
c = solo(["VICIOUS", "BASH"])
c.play_card(0); c.play_card(0, 1)
assert len(c.hand) == 1
c = solo(["TEAR_ASUNDER"])
c.end_turn()  # 2 unblocked Claw hits
c.hand = ["TEAR_ASUNDER"]
c.play_card(0, 1)
assert c.enemies[0].hp == 72 - 15
c = solo(["CASCADE"])
c.draw_pile = ["DEFEND_IRONCLAD", "STRIKE_IRONCLAD", "STRIKE_IRONCLAD"]
c.play_card(0)  # X = 3: plays the top 3 for free
assert c.enemies[0].hp == 72 - 12 and c.player_block == 5 and c.energy == 0

# Elites and bosses.
c = solo(["STRIKE_IRONCLAD"] * 3, "BYGONE_EFFIGY_ELITE")  # Slow: +10% per card already played
c.play_card(0, 1); c.play_card(0, 1); c.play_card(0, 1)
assert c.enemies[0].max_hp - c.enemies[0].hp == 6 + 6 + 7  # 6, 6.6, 7.2
c.end_turn()
assert c.cards_played == 0
c = solo([], "BYRDONIS_ELITE")
c.end_turn()
assert c.enemies[0].strength == 1  # Territorial, after its turn
c = solo(["STRIKE_IRONCLAD"], "PHROG_PARASITE_ELITE")
c.enemies[0].hp = 1
c.play_card(0, 1)
spawned = [e for e in c.enemies if e.is_alive]
assert c.in_combat and [e.move for e in spawned] == ["SPAWNED_MOVE"] * 4
c.end_turn()
assert [e.move for e in spawned] == ["NASTY_BITE_MOVE", "WRIGGLE_MOVE", "NASTY_BITE_MOVE", "WRIGGLE_MOVE"]
c = solo(["INFECTION", "DEFEND_IRONCLAD"], "PHROG_PARASITE_ELITE")
c.enemies[0].move = "INFECT_MOVE"
c.end_turn()  # 3 from the held Infection; the Phrog's turn adds 3 more to the discard pile
assert c.player_hp == PLAYER_MAX_HP - 3 and c.discard_pile.count("INFECTION") + c.hand.count("INFECTION") \
    + c.draw_pile.count("INFECTION") == 4
c = solo(["STRIKE_IRONCLAD"], "CEREMONIAL_BEAST_BOSS")
c.end_turn()  # STAMP: Plow 150
beast = c.enemies[0]
assert beast.plow == 150 and beast.move == "PLOW_MOVE"
c.end_turn()
beast.hp, c.hand[0] = 155, "STRIKE_IRONCLAD"
c.play_card(0, 1)
assert beast.plow == 0 and beast.strength == 0 and beast.move == "STUNNED"
c.end_turn(); c.end_turn()  # stunned turn, then BEAST_CRY: Ringing
assert c.ringing and beast.move == "STOMP_MOVE"
c.hand = ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD"]
c.play_card(0, 1)
assert c.play_card(0, 1)["error"] == "card_not_playable" and not c.combat_dict()["player"]["hand"][0]["canPlay"]
# Plow strips Dark Shackles too (a TemporaryStrengthPower): no Strength handed back at the end of the beast's turn.
c = solo(["STRIKE_IRONCLAD"], "CEREMONIAL_BEAST_BOSS"); c.end_turn(); c.end_turn(); c.hand = ["DARK_SHACKLES", "STRIKE_IRONCLAD"]
beast = c.enemies[0]; c.play_card(0, 1); assert beast.pw["DarkShacklesPower"] == 9
beast.hp = 155; c.play_card(0, 1); assert beast.plow == 0 and "DarkShacklesPower" not in beast.pw
c.end_turn(); assert beast.strength == 0
c = solo(["STRIKE_IRONCLAD"], "THE_KIN_BOSS")
assert [e.move for e in c.enemies] == ["POWER_DANCE_MOVE", "QUICK_SLASH_MOVE", "ORB_OF_FRAILTY_MOVE"]
c.weak, hp = 1, c.enemies[2].hp
c.play_card(0, 3)  # Weak: 6 * 0.75 = 4.5 -> 4
assert hp - c.enemies[2].hp == 4
c.enemies[2].hp, c.hand = 1, ["STRIKE_IRONCLAD"]
c.play_card(0, 3)
assert c.won and c.enemies[0].is_alive  # followers are minions

# Every encounter runs to completion under a random policy.
for enc in ENCOUNTERS:
    sim = SimClient(seed=2)
    for _ in range(50):
        sim.exec("fight " + enc)
        while sim.combat()["inCombat"]:
            hand = sim.combat()["player"]["hand"]
            playable = [i for i, h in enumerate(hand) if h["canPlay"]]
            (sim.play(rng.choice(playable)) if playable and rng.random() < 0.8 else sim.end_turn())

from env import ENCOUNTER_GROUPS  # noqa: E402

assert set(ENCOUNTER_GROUPS["act1"]) == set(ENCOUNTERS), "env encounter groups out of sync with the sim"

# Env: every masked-legal action is accepted by the sim (no invalid actions).
from env import END_TURN, STS2CombatEnv  # noqa: E402

env = STS2CombatEnv(encounter=list(ENCOUNTERS), client=SimClient(seed=4), random_decks=True)
for _i in range(100):
    env.reset(seed=_i)  # seeded: a hang or invalid action reproduces
    done = False
    while not done:
        _, _, term, trunc, info = env.step(int(rng.choice(env.action_masks().nonzero()[0])))
        assert not info.get("invalid_action"), info
        done = term or trunc
# Env: dying is a loss (the last in-combat snapshot still shows HP > 0).
env = STS2CombatEnv(encounter="OVERGROWTH_CRAWLERS", client=SimClient(seed=1))
env.reset()
done = False
while not done:
    _, r, term, trunc, info = env.step(END_TURN)  # only ever end turn
    done = term or trunc
assert term and info["won"] is False and info["player_hp"] == 0 and r < 0, (info, r)
# A reshuffle loop (like Pillage under Ringing + Hellraiser was) raises instead of hanging.
from .engine import MAX_SHUFFLES, SimLoopError
c = solo(["DEFEND_IRONCLAD"])
c.draw_pile, c.discard_pile, c.shuffles = [], ["STRIKE_IRONCLAD"], MAX_SHUFFLES
try:
    c._take_top()
    raise AssertionError("expected SimLoopError")
except SimLoopError:
    pass
c.fight("NIBBITS_WEAK")
assert c.shuffles == 0  # the cap is per fight
# Potions (sim/potions.py; effects from Models/Potions/*.OnUse). Potion damage and Block Potion's
# block are Unpowered: block absorbs the damage, but Strength/Vulnerable/Weak/Dexterity/Frail don't apply.
from .potions import ANY_TIME, NOT_IN_COMBAT_GEN, POTION_POOL, POTIONS, USABLE, random_potion

# Every pool id is in POTIONS, with the source's TargetType (Self/AnyPlayer -> self, AnyEnemy -> enemy, AllEnemies -> all);
# Fairy in a Bottle is Automatic.
assert set(POTIONS) - {"SHAPED_ROCK", "FOUL_POTION"} == {p for v in POTION_POOL.values() for p in v} and len(POTIONS) == 50  # Shaped Rock: Token; Foul Potion: Event; never rolled
assert all(len(v) == 16 for v in POTION_POOL.values())
_ENEMY = {"BEETLE_JUICE", "FIRE_POTION", "SHAPED_ROCK", "POWDERED_DEMISE", "VULNERABLE_POTION", "WEAK_POTION"}
_ALL = {"EXPLOSIVE_AMPOULE", "POTION_OF_BINDING", "SHACKLING_POTION", "FOUL_POTION"}
assert all(k == ("auto" if p == "FAIRY_IN_A_BOTTLE" else "enemy" if p in _ENEMY else "all" if p in _ALL else "self")
           for p, k in POTIONS.items())
assert ANY_TIME == {"BLOOD_POTION", "FRUIT_JUICE", "ENTROPIC_BREW"}
assert NOT_IN_COMBAT_GEN == {"REGEN_POTION", "FAIRY_IN_A_BOTTLE", "FRUIT_JUICE"}
assert USABLE == POTIONS  # every potion has its effect (plan 2b task 3)


def potion(pid, hand=("DEFEND_IRONCLAD",), encounter="MAWLER_NORMAL"):
    c = solo(list(hand), encounter)
    c.potions = [pid, None, None]
    return c


c = potion("BLOCK_POTION")
c.frail, c.dexterity = 2, 3
assert c.use_potion(0)["ok"] and c.player_block == 12 and c.potions == [None, None, None]
c = potion("DEXTERITY_POTION")
c.use_potion(0)
c.play_card(0)
assert c.player_block == 5 + 2
c = potion("DEXTERITY_POTION")
c.use_potion(0)
c.frail = 1
c.play_card(0)
assert c.player_block == (5 + 2) * 3 // 4  # Dexterity (additive) before Frail (multiplicative)
c = potion("SPEED_POTION")
c.use_potion(0)
c.play_card(0)
assert c.player_block == 10 and c.dexterity == 5
c.end_turn()
assert c.dexterity == 0 and c.temp_dexterity == 0
c = potion("ENERGY_POTION")
e0 = c.energy
c.use_potion(0)
assert c.energy == e0 + 2
c = potion("STRENGTH_POTION")
c.use_potion(0)
c.end_turn()
assert c.strength == 2
c = potion("FLEX_POTION")
c.use_potion(0)
assert c.strength == 5
c.end_turn()
assert c.strength == 0
c = potion("SWIFT_POTION", hand=())
c.use_potion(0)
assert len(c.hand) == 3
c = potion("FIRE_POTION")
m = c.enemies[0]
m.block, m.vulnerable, hp = 5, 2, m.hp
c.strength, c.weak = 3, 1
assert c.use_potion(0, 1)["ok"] and hp - m.hp == 15 and m.block == 0
c = potion("FIRE_POTION")
assert "error" in c.use_potion(0) and c.potions[0] == "FIRE_POTION"  # an enemy potion needs a target
c = potion("FIRE_POTION")
c.pw["SurroundedPower"], c.facing = 1, "Right"
c.enemies[0].pw["BackAttackLeftPower"] = 1
c.use_potion(0, 1)
assert c.facing == "Left"  # SurroundedPower.BeforePotionUsed
c = potion("EXPLOSIVE_AMPOULE", encounter="SLIMES_NORMAL")
before = [(e.hp, e.block) for e in c.enemies]
c.use_potion(0)
assert [e.hp for e in c.enemies[:len(before)]] == [max(0, h - max(0, 10 - b)) for h, b in before]
c = potion("VULNERABLE_POTION")
c.use_potion(0, 1)
assert c.enemies[0].vulnerable == 3
c = potion("WEAK_POTION")
c.use_potion(0, 1)
assert c.enemies[0].weak == 3
c = potion("BLOOD_POTION")
c.player_hp, c.player_max_hp = 40, 83
c.use_potion(0)
assert c.player_hp == 40 + 16  # 20% of max HP, truncated (Creature.SetCurrentHpInternal)
# Review focus 2: a potion that kills the last enemy wins the fight.
c = potion("FIRE_POTION")
c.enemies[0].hp = 15
c.use_potion(0, 1)
assert c.won and not c.in_combat
c = potion(None)
assert "error" in c.use_potion(0)
# The client sets potions; they survive fight() and show up as potionSlots.
s = SimClient(seed=0)
s.set_potions(["FIRE_POTION"])
s.exec("fight NIBBITS_WEAK")
assert s.combat()["potionSlots"] == ["FIRE_POTION", None, None]
nib = s.combat()["enemies"][0]["combatId"]
assert s.exec(f"potion 0 {nib}")["ok"] and s.combat()["potionSlots"] == [None, None, None]
# --- plan 2b task 1: plain potions, potions gained mid-fight, Alchemize -----------------------------------------
import copy  # noqa: E402

from .cards import CARDS as _CARDS, GENERATED  # noqa: E402


def use(pid, hand=(), **kw):
    c = potion(pid, hand=hand, **kw)
    assert c.use_potion(0)["ok"] and c.potions[0] is None
    return c


c = potion("CURE_ALL", hand=())
c.energy = 0
c.use_potion(0)
assert c.energy == 1 and len(c.hand) == 2  # EnergyVar 1, CardsVar 2
c = potion("FORTIFIER")
c.player_block = 7
c.use_potion(0)
assert c.player_block == 21  # GainBlock(Block * 2, Unpowered) on top of the block held
c = potion("FORTIFIER")
c.dexterity, c.frail = 5, 2
c.use_potion(0)
assert c.player_block == 0  # nothing to multiply
c = use("FYSH_OIL")
assert c.strength == 1 and c.dexterity == 1
c = use("HEART_OF_IRON")
assert c.pw["PlatingPower"] == 7
c = use("LIQUID_BRONZE")
assert c.pw["ThornsPower"] == 3
c = use("POTION_OF_BINDING", encounter="SLIMES_NORMAL")
assert len(c.enemies) > 1 and all(e.weak == 1 and e.vulnerable == 1 for e in c.enemies if e.is_alive)
c = potion("POTION_OF_BINDING", encounter="SLIMES_NORMAL")
c.enemies[0].hp = 0  # a dead enemy isn't hittable
c.use_potion(0)
assert c.enemies[0].weak == 0 and c.enemies[1].weak == 1
c = use("STABLE_SERUM", hand=("STRIKE_IRONCLAD", "ANOINTED"))
assert c.pw["RetainHandPower"] == 2
c.end_turn()
assert len(c.hand) >= 2 and c.pw["RetainHandPower"] == 1  # the whole hand is kept; one of its turns used
c = use("SHIP_IN_A_BOTTLE")
assert c.player_block == 10 and c.pw["BlockNextTurnPower"] == 10
c = potion("SHIP_IN_A_BOTTLE")
c.dexterity, c.frail = 5, 2
c.use_potion(0)
assert c.player_block == 10  # Unpowered: neither Dexterity nor Frail
# Blessing of the Forge: every upgradable hand card, for this combat.
c = use("BLESSING_OF_THE_FORGE", hand=("STRIKE_IRONCLAD", "BASH", "WOUND", "STRIKE_IRONCLAD+"))
assert list(c.hand) == ["STRIKE_IRONCLAD+", "BASH+", "WOUND", "STRIKE_IRONCLAD+"]
# Bottled Potential: hand into the draw pile, shuffle (the discard pile too), draw 5.
c = potion("BOTTLED_POTENTIAL", hand=("STRIKE_IRONCLAD", "BASH", "ANOINTED"))
c.draw_pile, c.discard_pile = ["DEFEND_IRONCLAD"] * 4, ["INFLAME"] * 3
c.use_potion(0)
assert len(c.hand) == 5 and len(c.draw_pile) == 5 and c.discard_pile == [] and c.shuffles == 1
assert sorted(c.hand + c.draw_pile) == sorted(["STRIKE_IRONCLAD", "BASH", "ANOINTED"] + ["DEFEND_IRONCLAD"] * 4 + ["INFLAME"] * 3)
c = potion("BOTTLED_POTENTIAL", hand=())
c.draw_pile = ["DEFEND_IRONCLAD"] * 2
c.use_potion(0)
assert len(c.hand) == 2 and c.draw_pile == []  # fewer than 5 to draw
# Fruit Juice: CreatureCmd.GainMaxHp raises max HP by 5 and heals that much.
c = potion("FRUIT_JUICE")
c.player_hp = 50
mx = c.player_max_hp
c.use_potion(0)
assert c.player_max_hp == mx + 5 and c.player_hp == 55
# Distilled Chaos: the top 3 draw-pile cards, autoplayed (free).
c = potion("DISTILLED_CHAOS", hand=())
c.draw_pile = ["BASH", "DEFEND_IRONCLAD", "INFLAME", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]  # the top is the last
c.energy, hp = 0, c.enemies[0].hp
c.use_potion(0)
assert c.energy == 0 and c.draw_pile == ["BASH", "DEFEND_IRONCLAD"] and c.player_block == 5  # a free Defend
assert c.strength == 2 and c.enemies[0].hp < hp  # Inflame, then Strike
assert c.discard_pile == ["DEFEND_IRONCLAD", "STRIKE_IRONCLAD"] and c.powers_done == 1, c.discard_pile
c = potion("DISTILLED_CHAOS", hand=())  # an empty draw pile shuffles the discard pile in
c.draw_pile, c.discard_pile = [], ["DEFEND_IRONCLAD"] * 4
c.use_potion(0)
assert len(c.discard_pile) == 3 and c.draw_pile == ["DEFEND_IRONCLAD"] * 1 and c.shuffles == 1 and c.player_block == 15, \
    (c.discard_pile, c.draw_pile, c.player_block)
# Orobic Acid: one random Attack, Skill and Power, each free this turn, into the hand.
c = potion("OROBIC_ACID", hand=())
c.use_potion(0)
assert [_CARDS[x].type for x in c.hand] == ["Attack", "Skill", "Power"] and all(c.cost(x) == 0 for x in c.hand)
assert all(x in GENERATED for x in c.hand)
c = potion("OROBIC_ACID", hand=("STRIKE_IRONCLAD",) * 9)  # a full hand: the rest go to the discard pile
c.use_potion(0)
assert len(c.hand) == 10 and len(c.discard_pile) == 2

# Snecko Oil: draw 7, then every non-X hand card with cost >= 0 costs randrange(4) (the combat's rng).
c = potion("SNECKO_OIL", hand=("WHIRLWIND", "WOUND", "STRIKE_IRONCLAD", "PURITY"))
c.draw_pile = ["DEFEND_IRONCLAD"] * 3 + ["BASH"] * 4
r = copy.deepcopy(c.rng)
c.use_potion(0)
assert len(c.hand) == 10  # 4 + 7 drawn, capped at the hand limit
want = [r.randrange(4) for x in c.hand if x not in ("WHIRLWIND", "WOUND")]
got = [c.cost(x) for x in c.hand if x not in ("WHIRLWIND", "WOUND")]
assert got == want, (got, want)
assert c.cost(c.hand[0]) == 0 and getattr(c.hand[0], "cost_override", None) is None  # X-cost: untouched
assert c.cost(c.hand[1]) == -1 and not c.can_play(c.hand[1])  # Unplayable: untouched
assert c.rng.getstate() == r.getstate()  # exactly one randrange(4) per changed card
# It lasts until the card is played or the turn ends, whichever is first (CardEnergyCost.SetThisTurnOrUntilPlayed).
c = potion("SNECKO_OIL", hand=("PURITY", "STRIKE_IRONCLAD"))
c.draw_pile = []
for seed in range(50):
    c.rng.seed(seed)
    c.potions[0] = "SNECKO_OIL"
    c.use_potion(0)
    if c.cost(c.hand[0]) != 0:
        break
assert c.cost(c.hand[0]) != 0 and c.cost(c.hand[1]) in range(4)
c.end_turn()  # Purity retains: its cost is back to base, since the modifier ended with the turn
assert "PURITY" in c.hand and c.cost("PURITY") == 0 and getattr(c.hand[0], "cost_override", None) is None
c = potion("SNECKO_OIL", hand=("STRIKE_IRONCLAD",))
c.draw_pile = []
c.rng.seed(5)
c.use_potion(0)
card = c.hand[0]
assert card.cost_override == c.cost(card)
c.energy = 9
c.play_card(0, 1)
assert card.cost_override is None and c.cost(card) == 1  # played: back to its base cost

# random_potion: one float picks the rarity (<= 0.1 Rare, <= 0.35 Uncommon, else Common); in combat the three
# can't-be-generated potions are left out.
rr = random.Random(0)
counts = {"COMMON": 0, "UNCOMMON": 0, "RARE": 0}
for _ in range(10000):
    p = random_potion(rr, True)
    assert p not in NOT_IN_COMBAT_GEN
    counts[next(k for k, v in POTION_POOL.items() if p in v)] += 1
assert abs(counts["RARE"] - 1000) <= 100 and abs(counts["UNCOMMON"] - 2500) <= 100 and abs(counts["COMMON"] - 6500) <= 100, counts
assert any(random_potion(rr, False) in NOT_IN_COMBAT_GEN for _ in range(2000))

# Gaining potions with full slots (PotionCmd.TryToProcure): no exception, nothing changes.
c = potion("BLOCK_POTION")
c.potions = ["FIRE_POTION", "FIRE_POTION", "FIRE_POTION"]
assert c._procure_potion("BLOCK_POTION") is False and c.potions == ["FIRE_POTION"] * 3
c.potions[1] = None
assert c._procure_potion("BLOCK_POTION") is True and c.potions == ["FIRE_POTION", "BLOCK_POTION", "FIRE_POTION"]
# Entropic Brew keeps gaining until the slots are full: 1 open slot of 3 fills that slot and stops.
c = potion("ENTROPIC_BREW")
c.potions = ["ENTROPIC_BREW", "FIRE_POTION", "FIRE_POTION"]
r = copy.deepcopy(c.rng)
c.use_potion(0)
assert c.potions == [random_potion(r, False), "FIRE_POTION", "FIRE_POTION"] and c.rng.getstate() == r.getstate()
c = potion("ENTROPIC_BREW")
c.potions = ["ENTROPIC_BREW", None, None]
r = copy.deepcopy(c.rng)
c.use_potion(0)
assert c.potions == [random_potion(r, False) for _ in range(3)]
c = potion("ENTROPIC_BREW")
c.potions = ["ENTROPIC_BREW"] + [None] * 4  # Potion Belt: five slots
r = copy.deepcopy(c.rng)
c.use_potion(0)
assert c.potions == [random_potion(r, False) for _ in range(5)]
# Alchemize: a random in-combat potion; with full slots it does nothing and the card is still spent.
c = solo(["ALCHEMIZE"])
c.potions = [None, "FIRE_POTION", None]
r = copy.deepcopy(c.rng)
c.play_card(0)
assert c.potions == [random_potion(r, True), "FIRE_POTION", None] and c.energy == 2 and c.exhaust_pile == ["ALCHEMIZE"]
c = solo(["ALCHEMIZE+"])
c.potions = ["FIRE_POTION"] * 3
assert c.cost("ALCHEMIZE+") == 0 and c.play_card(0)["ok"] and c.potions == ["FIRE_POTION"] * 3 and c.exhaust_pile == ["ALCHEMIZE+"]
# Belt Buckle (AfterPotionProcured): gaining a potion takes the +2 Dexterity away, using it gives it back, once at a time.
c = solo(["ALCHEMIZE"])
c.relics = {"BELT_BUCKLE"}
c.potions = [None, None, None]
c.fight("MAWLER_NORMAL")
c.hand, c.draw_pile, c.player_block = ["ALCHEMIZE"], ["DEFEND_IRONCLAD"] * 5, 0
assert c.dexterity == 2
c.play_card(0)
assert sum(bool(p) for p in c.potions) == 1 and c.dexterity == 0  # the game removes it; the sim must too
c.potions = ["BLOCK_POTION", None, None]
c.use_potion(0)
assert c.dexterity == 2  # +2, not +4
# A potion gained mid-fight is still there in the next fight.
c = potion("ENTROPIC_BREW")
c.use_potion(0)
held = list(c.potions)
c.fight("NIBBITS_WEAK")
assert c.potions == held and all(held)
print("plain potion checks ok")

# Golden pin: relic-less fights must never change (relic code must not leak into them).
import hashlib  # noqa: E402

from . import engine  # noqa: E402
from .cards import CHOICE_CARDS, COMMONS, RARES, UNCOMMONS, starter_deck, upgrade  # noqa: E402
# The golden trace predates the new potions: it holds the 12 the sim modeled first.
POTION_IDS = sorted(["BLOCK_POTION", "DEXTERITY_POTION", "SPEED_POTION", "ENERGY_POTION", "STRENGTH_POTION", "FLEX_POTION",
                     "SWIFT_POTION", "BLOOD_POTION", "FIRE_POTION", "VULNERABLE_POTION", "WEAK_POTION", "EXPLOSIVE_AMPOULE"])


def _no_relic_trace() -> str:
    """Every fight state on seeded random play. Any change here means relic code leaked into relic-less fights.
    The hash predates the choice cards, so they (and Armaments, which Stoke / Infernal Blade can now make) are held out of the decks and of the generated pool: it still
    pins that every other card plays the same, RNG included."""
    h = hashlib.sha256()
    pool = [c for c in COMMONS + UNCOMMONS + RARES if c not in CHOICE_CARDS]
    generated, engine.GENERATED = engine.GENERATED, tuple(c for c in engine.GENERATED if c not in CHOICE_CARDS + ("ARMAMENTS",))
    for seed in range(66):
        rng = random.Random(seed)
        c = SimCombat(rng=random.Random(seed))
        c.potions = [rng.choice(POTION_IDS), None, rng.choice(POTION_IDS)]
        c.fight(ENCOUNTERS[seed % len(ENCOUNTERS)], starter_deck() + rng.choices(pool, k=6))
        for _ in range(300):
            if not c.in_combat:
                break
            playable = [i for i, x in enumerate(c.hand) if c.can_play(x)]
            try:
                if rng.random() < 0.05:
                    c.use_potion(rng.randrange(3), 1)  # an empty slot or dead target just returns an error
                c.play_card(rng.choice(playable)) if playable and rng.random() < 0.8 else c.end_turn()
            except SimLoopError:
                break
            h.update(repr((c.player_hp, c.player_block, c.energy, c.hand, c.round, [e.hp for e in c.enemies])).encode())
    engine.GENERATED = generated
    return h.hexdigest()


# History: with engine.upgrade a no-op, the old hash b3732604... still held after Aggression began upgrading its Attack.
# The hash then changed to this one. Known: Aggression's pick out of its own slot, and _take's `del pile[i]` index pick,
# can both reorder piles (an index pick leaves a different order than remove-first-equal); which of them moved it is not isolated.
assert _no_relic_trace() == "524e2dc717ea07b5907f37cb745af514eed62b0a9e12506bd1ff4031979d19ee"  # re-pinned at the 2026-11-20 card re-sync
# --- relics (sim/relics.py) ---------------------------------------------------------------------
from .relics import ANCIENT_RELICS, EVENT_RELICS, INERT_RELICS, RELIC_POOL, RELICS, relic_rarity  # noqa: E402
from .potions import MAX_POTION_SLOTS  # noqa: E402

assert [len(v) for v in RELIC_POOL.values()] == [26, 32, 38, 26]
assert len({r for v in RELIC_POOL.values() for r in v}) == 122 and len(INERT_RELICS) == 10  # 10 left inert by the enchantments plan
assert len(RELICS) == 122 + len(ANCIENT_RELICS) + len(EVENT_RELICS) - len(INERT_RELICS)
assert [len([r for r in v if r in RELICS]) for v in RELIC_POOL.values()] == [26, 32, 38, 25]  # + 6 enchantment shop relics
assert relic_rarity("VAJRA") == "COMMON" and relic_rarity("BRIMSTONE") == "SHOP" and MAX_POTION_SLOTS == 5


def rc(*relics, deck=None, enc="NIBBITS_WEAK", state=None, hp=None, seed=0):
    c = SimCombat(rng=random.Random(seed))
    c.relics, c.relic_state = set(relics), {} if state is None else state
    if hp is not None:
        c.player_hp = hp
    c.fight(enc, deck or ["DEFEND_IRONCLAD"] * 20)
    return c


def energies(c, turns=3):
    """Energy at the start of each of the first `turns` turns, ending each turn unplayed."""
    out = []
    for _ in range(turns):
        out.append(c.energy)
        c.end_turn()
    return out


# GORGET: Plating 4 at turn 1 (3 on turn 2); its block at end of turn soaks 4 of the enemy's hit.
c, base = rc("GORGET"), rc()
assert c.pw["PlatingPower"] == 4
c.end_turn(), base.end_turn()
assert c.pw["PlatingPower"] == 3 and c.player_hp - base.player_hp == min(4, 80 - base.player_hp)
# ODDLY_SMOOTH_STONE: Defend gives 6.
c = rc("ODDLY_SMOOTH_STONE")
c.play_card(0)
assert c.player_block == 6
# VAJRA: Strike hits for 7.
c = rc("VAJRA", deck=["STRIKE_IRONCLAD"] * 20)
e = c.enemies[0]
hp = e.hp + e.block
c.play_card(0, 1)
assert hp - (e.hp + e.block) == 7
# SLING_OF_COURAGE: 2 Strength on elites only.
assert rc("SLING_OF_COURAGE", enc="BYRDONIS_ELITE").strength == 2 and rc("SLING_OF_COURAGE").strength == 0
# GIRYA: Strength = times lifted, at every combat start (AfterRoomEntered).
assert rc("GIRYA", state={"girya": 2}).strength == 2 and rc("GIRYA").strength == 0
# BELLOWS: the turn-1 hand is upgraded; later turns are not. STONE_CRACKER: 2 upgradable draw-pile cards at combat start.
c = rc("BELLOWS", deck=["STRIKE_IRONCLAD"] * 20)
assert c.hand == ["STRIKE_IRONCLAD+"] * 5 and set(c.draw_pile) == {"STRIKE_IRONCLAD"}, (c.hand, c.draw_pile)
c.end_turn(); assert "STRIKE_IRONCLAD+" not in c.hand
c = rc("STONE_CRACKER", deck=["STRIKE_IRONCLAD"] * 10 + ["WOUND"] * 10)
assert sum(x == "STRIKE_IRONCLAD+" for x in c.hand + c.draw_pile) == 2 and "WOUND+" not in c.hand + c.draw_pile
# A discard prompt answered by base id takes the upgraded copy when no plain one is left (Bellows puts them there).
c = solo(["HEADBUTT"]); c.discard_pile = ["STRIKE_IRONCLAD+", "DEFEND_IRONCLAD"]; c.play_card(0, 1)
assert c.pending_choice["kind"] == "discard" and c.choose_discard("STRIKE_IRONCLAD").get("ok") and c.draw_pile[-1] == "STRIKE_IRONCLAD+"
# MINIATURE_CANNON: +3 damage on an upgraded Attack only.
for card, dmg in (("STRIKE_IRONCLAD", 6), ("STRIKE_IRONCLAD+", 9 + 3)):
    c = rc("MINIATURE_CANNON", deck=[card] * 20); e = c.enemies[0]; hp = e.hp + e.block
    c.play_card(0, 1); assert hp - (e.hp + e.block) == dmg, (card, hp - (e.hp + e.block))
# ANCHOR: 10 block survives into turn 1, then clears normally on turn 2.
c = rc("ANCHOR")
assert c.player_block == 10
c.end_turn()
assert c.player_block == 0
# PANTOGRAPH: heal 25 before a boss fight only.
assert rc("PANTOGRAPH", hp=30, enc="VANTOM_BOSS").player_hp == 55 and rc("PANTOGRAPH", hp=30).player_hp == 30
# BELT_BUCKLE: +2 Dexterity while no potions are held; once, not twice.
assert rc("BELT_BUCKLE").dexterity == 2
c = SimCombat(rng=random.Random(0))
c.relics, c.potions = {"BELT_BUCKLE"}, ["BLOCK_POTION", None, None]
c.fight("NIBBITS_WEAK")
assert c.dexterity == 0
c.use_potion(0)
assert c.dexterity == 2 and "error" in c.use_potion(0) and c.dexterity == 2
# A no-potion fight, then a potion fight on the same combat: the second starts at 0 and gets +2 once.
c = SimCombat(rng=random.Random(0))
c.relics = {"BELT_BUCKLE"}
c.fight("NIBBITS_WEAK")
assert c.dexterity == 2
c.potions = ["BLOCK_POTION", None, None]
c.fight("NIBBITS_WEAK")
assert c.dexterity == 0
c.use_potion(0)
assert c.dexterity == 2
# BAG_OF_MARBLES: 1 Vulnerable on every enemy at turn 1; Artifact negates it.
c = rc("BAG_OF_MARBLES", enc="SLIMES_WEAK")
assert len(c.enemies) > 1 and all(e.vulnerable == 1 for e in c.enemies)
c = rc("BAG_OF_MARBLES", enc="CUBEX_CONSTRUCT_NORMAL")
assert c.enemies[0].vulnerable == 0 and c.enemies[0].artifact == 0
c = rc("BAG_OF_MARBLES", "RED_MASK", enc="CUBEX_CONSTRUCT_NORMAL")  # Marbles first spends the Artifact charge
assert (c.enemies[0].vulnerable, c.enemies[0].weak, c.enemies[0].artifact) == (0, 1, 0)
c = rc("BAG_OF_MARBLES", "RED_MASK", enc="SLIMES_WEAK")
c.end_turn()  # turn 1 only: the debuffs tick down in the enemy turn and are not re-applied
assert all(e.vulnerable == 0 and e.weak == 0 for e in c.enemies)
# RED_MASK: 1 Weak on every enemy at turn 1.
c = rc("RED_MASK", enc="SLIMES_WEAK")
assert all(e.weak == 1 for e in c.enemies)


def blocks(c, turns=4):
    out = []
    for _ in range(turns):
        out.append(c.player_block)
        c.end_turn()
    return out


# HORN_CLEAT / CAPTAINS_WHEEL: block when turn 2 / turn 3 starts, after the clear.
assert blocks(rc("HORN_CLEAT")) == [0, 14, 0, 0] and blocks(rc("CAPTAINS_WHEEL")) == [0, 0, 18, 0]
# SPARKLING_ROUGE: +1 Strength and Dexterity on turn 3.
c = rc("SPARKLING_ROUGE")
c.end_turn()
assert (c.strength, c.dexterity) == (0, 0)
c.end_turn()
assert (c.strength, c.dexterity) == (1, 1)
c.end_turn()
assert (c.strength, c.dexterity) == (1, 1)  # turn 4
# STURDY_CLAMP: block is kept at the start of a turn, capped at 10.
for have, kept in ((15, 10), (7, 7)):
    c = rc("STURDY_CLAMP")
    c.round, c.player_block = 2, have
    c._start_player_turn()
    assert c.player_block == kept
c = rc("STURDY_CLAMP", deck=["DEFEND_IRONCLAD"] * 20)
c.pw["BarricadePower"] = 1  # ponytail: Barricade assumed to be the block-clear preventer before Sturdy Clamp
c.round, c.player_block = 2, 15
c._start_player_turn()
assert c.player_block == 15
# ICE_CREAM: unspent energy carries from turn 2 on (1 unspent on turn 1 gives 4).
c = rc("ICE_CREAM")
c.play_card(0), c.play_card(0)
c.end_turn()
assert c.energy == 4
c.energy = 2
c.fight("NIBBITS_WEAK", ["DEFEND_IRONCLAD"] * 20)  # fight() never resets energy: no carry-over into turn 1
assert c.energy == 3
# BREAD: turn 1 loses 2 (to 1), then max energy is 4.
assert energies(rc("BREAD"), 2) == [1, 4]
# ART_OF_WAR: +1 on turn 2 only after a turn with no Attack.
c = rc("ART_OF_WAR")
c.play_card(0)  # a Skill is not an Attack
c.end_turn()
assert c.energy == 4
c = rc("ART_OF_WAR")
c.end_turn()
assert c.energy == 4
c = rc("ART_OF_WAR", deck=["STRIKE_IRONCLAD"] * 20)
c.play_card(0, 1)
c.end_turn()
assert c.energy == 3 and rc("ART_OF_WAR").energy == 3
# VENERABLE_TEA_SET: the flag gives +2 once and clears.
st = {"tea_set": 1}
c = rc("VENERABLE_TEA_SET", state=st)
assert c.energy == 5 and st["tea_set"] == 0
c.end_turn()
assert c.energy == 3
# LANTERN / CANDELABRA / CHANDELIER: +1 on turn 1, +2 on turn 2, +3 on turn 3.
assert energies(rc("LANTERN")) == [4, 3, 3] and energies(rc("CANDELABRA")) == [3, 5, 3]
assert energies(rc("CHANDELIER"), 4) == [3, 3, 6, 3]
# HAPPY_FLOWER: every 3rd turn, counted across fights.
assert energies(rc("HAPPY_FLOWER")) == [3, 3, 4]
st = {"happy_flower": 2}
c = rc("HAPPY_FLOWER", state=st)
assert c.energy == 4 and st["happy_flower"] == 0
c.end_turn()
c.fight("NIBBITS_WEAK", ["DEFEND_IRONCLAD"] * 20)
assert st["happy_flower"] == 2  # round 2 -> 1, then the new fight's turn 1 -> 2


def hands(c, turns=2):
    out = []
    for _ in range(turns):
        out.append(len(c.hand))
        c.end_turn()
    return out


# BAG_OF_PREPARATION: 2 extra cards on turn 1 only.
assert hands(rc("BAG_OF_PREPARATION")) == [7, 5]
# POCKETWATCH: +3 cards if at most 3 were played last turn (turn 2 on).
c = rc("POCKETWATCH")
c.energy = 10
for _ in range(3):
    c.play_card(0)
c.end_turn()
assert len(c.hand) == 8
c = rc("POCKETWATCH")
c.energy = 10
for _ in range(4):
    c.play_card(0)
c.end_turn()
assert len(c.hand) == 5 and len(rc("POCKETWATCH").hand) == 5
# PENDULUM: draws 1 every 3rd turn, counted across fights.
assert hands(rc("PENDULUM"), 3) == [5, 5, 6]
assert len(rc("PENDULUM", state={"pendulum": 2}).hand) == 6
# FESTIVE_POPPER / MERCURY_HOURGLASS: damage to all enemies as turns start.
base = rc(enc="SLIMES_WEAK")
c = rc("FESTIVE_POPPER", enc="SLIMES_WEAK")
assert [b.hp - e.hp for b, e in zip(base.enemies, c.enemies)] == [min(b.hp, max(0, 9 - b.block)) for b in base.enemies]
hp1 = [e.hp for e in c.enemies]
c.end_turn()
assert [e.hp for e in c.enemies] == hp1
c, base = rc("MERCURY_HOURGLASS"), rc()
assert base.enemies[0].hp - c.enemies[0].hp == 3
c.end_turn()
assert base.enemies[0].hp - c.enemies[0].hp == 6
# BLOOD_VIAL: heal 2 at turn 1 only.
c = rc("BLOOD_VIAL", hp=50)
assert c.player_hp == 52
c.round, c.player_hp = 2, 50
c._start_player_turn()
assert c.player_hp == 50
# VEXING_PUZZLEBOX: a free generated card on turn 1 (6 cards in hand).
c = rc("VEXING_PUZZLEBOX")
assert len(c.hand) == 6 and c.cost(c.hand[-1]) == 0
c.end_turn()
assert len(c.hand) == 5
# BRIMSTONE: +2 Strength to the player, +1 to each enemy, every turn.
c = rc("BRIMSTONE")
assert (c.strength, c.enemies[0].strength) == (2, 1)
c.end_turn()
assert (c.strength, c.enemies[0].strength) == (4, 2)
# Played-card counters (Art of War / Pocketwatch's inputs).
c = rc()
c.hand, c.energy = ["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "INFLAME"], 10
for _ in range(4):
    c.play_card(0, 1)
assert (c.attacks_done, c.skills_done, c.powers_done, c.cards_played) == (2, 1, 1, 4)
c.end_turn()
assert (c.attacks_last, c.cards_last, c.attacks_done, c.skills_done, c.powers_done) == (2, 4, 0, 0, 0)
# Pocketwatch counts a card autoplayed after the turn ends (Dark Embrace draws a Strike Hellraiser plays).
c = rc("POCKETWATCH")
c.pw.update(HellraiserPower=1, DarkEmbracePower=1)
c.hand, c.energy = ["DEFEND_IRONCLAD"] * 3 + ["DAZED"], 10
c.draw_pile.append("STRIKE_IRONCLAD")
for _ in range(3):
    c.play_card(0)
c.end_turn()
assert c.cards_last == 4 and len(c.hand) == 5
# Juggernaut can win the fight off a turn-start block relic: no more turn setup.
c = rc("HORN_CLEAT", "PENDULUM", state={"pendulum": 0})
c.pw["JuggernautPower"] = 999
c.pw["CrimsonMantlePower"], c.crimson_self = 1, 7
c.end_turn()
assert c.won and c.player_block == 14 and c.relic_state["pendulum"] == 1  # no Crimson Mantle block, no Pendulum tick
# SimClient.set_relics shares the caller's state dict and Potion Belt widens the potion slots.
s, st = SimClient(seed=0), {"happy_flower": 2}
s.set_relics({"HAPPY_FLOWER", "POTION_BELT"}, st)
s.set_potions(["FIRE_POTION"])
assert len(s._combat.potions) == MAX_POTION_SLOTS
s.exec("fight NIBBITS_WEAK")
assert st["happy_flower"] == 0
s.exec("newrun")
assert s._combat.relics == set()

# --- Task 2: card-play, damage-dealt and exhaust relics ---
S, D, B = "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"


def hand(c, *cards, energy=10):
    c.hand, c.energy = list(cards), energy
    return c


def dealt(c, i=0):
    """Damage the enemy took from the next play_card(i)."""
    e = c.enemies[0]
    hp = e.hp + e.block
    c.play_card(i, 1)
    return hp - e.hp - e.block


# PEN_NIB: the 10th Attack hits x2, the state wraps and carries into the next fight; a Skill doesn't count.
st = {"pen_nib": 8}
c = hand(rc("PEN_NIB", state=st), D, S, S, S)
c.enemies[0].hp = c.enemies[0].max_hp = 500
c.play_card(0)
assert st["pen_nib"] == 8
assert dealt(c) == 6 and st["pen_nib"] == 9
assert dealt(c) == 12 and st["pen_nib"] == 0
assert dealt(c) == 6 and st["pen_nib"] == 1
c2 = rc("PEN_NIB", state=st)
assert st["pen_nib"] == 1
# STRIKE_DUMMY: +3 on Strikes only.
c = hand(rc("STRIKE_DUMMY"), S, B)
assert dealt(c) == 9 and dealt(c) == 8
# PAPER_PHROG: Vulnerable x1.75.
c = hand(rc("PAPER_PHROG"), S)
c.enemies[0].vulnerable = 2
assert dealt(c) == 10
# AKABEKO: Vigor 8 on turn 1 only; every hit of one Attack, then spent.
c = hand(rc("AKABEKO"), "TWIN_STRIKE", S, S)
assert c.pw["VigorPower"] == 8
e = c.enemies[0]
e.hp = e.max_hp = 500
assert dealt(c) == 26 and "VigorPower" not in c.pw and dealt(c) == 6
c.end_turn()
assert "VigorPower" not in c.pw
# CHEMICAL_X: X + 2.
c = hand(rc("CHEMICAL_X"), "WHIRLWIND", energy=3)
e = c.enemies[0]
e.hp = e.max_hp = 500
hp = e.hp + e.block
c.play_card(0)
assert c.energy == 0 and hp - e.hp - e.block == 25
# INTIMIDATING_HELMET: +4 block only when 2+ energy was spent.
c = hand(rc("INTIMIDATING_HELMET"), B, S)
c.play_card(0, 1)
assert c.player_block == 4
c.play_card(0, 1)
assert c.player_block == 4
# NUNCHAKU: every 10th Attack +1 energy; Skills don't count; carried.
st = {"nunchaku": 8}
c = hand(rc("NUNCHAKU", state=st), D, S, S, energy=3)
c.play_card(0)
assert st["nunchaku"] == 8
c.play_card(0, 1)
assert (c.energy, st["nunchaku"]) == (1, 9)
c.play_card(0, 1)
assert (c.energy, st["nunchaku"]) == (1, 0)  # 1 - 1 + 1
assert rc("NUNCHAKU", state=st).relic_state["nunchaku"] == 0
# TUNING_FORK: 10th Skill +7 block, -10; Attacks don't count.
st = {"tuning_fork": 9}
c = hand(rc("TUNING_FORK", state=st), S, D)
c.play_card(0, 1)
assert st["tuning_fork"] == 9
c.play_card(0)
assert c.player_block == 12 and st["tuning_fork"] == 0
# KUSARIGAMA: each 3rd Attack 6 to a random enemy; Skills don't count; resets next turn.
c = hand(rc("KUSARIGAMA"), S, S, D, S, S, S, S)
c.enemies[0].hp = c.enemies[0].max_hp = 500
assert [dealt(c) for _ in range(2)] == [6, 6]
c.play_card(0)
assert dealt(c) == 12 and dealt(c) == 6  # third Attack: 6 + 6, the fourth: 6
c.end_turn()
hand(c, S, S, S)
assert [dealt(c) for _ in range(3)] == [6, 6, 12]
# LETTER_OPENER: each 3rd Skill 5 to all; Attacks don't count.
c = hand(rc("LETTER_OPENER", enc="SLIMES_WEAK"), D, S, D, D)
for e in c.enemies:
    e.hp = e.max_hp = 500
    e.block = 0
c.play_card(0), c.play_card(0, 1), c.play_card(0)  # Skill, Attack, Skill: two Skills so far
assert [e.hp for e in c.enemies] == [494] + [500] * (len(c.enemies) - 1)
hp = [e.hp for e in c.enemies]
c.play_card(0)  # the third Skill
assert [h - e.hp for h, e in zip(hp, c.enemies)] == [5] * len(hp)
# ORNAMENTAL_FAN / KUNAI / SHURIKEN: each 3rd Attack.
c = hand(rc("ORNAMENTAL_FAN", "KUNAI", "SHURIKEN"), S, S, D, S)
c.enemies[0].hp = c.enemies[0].max_hp = 500
c.play_card(0, 1), c.play_card(0, 1), c.play_card(0)
assert (c.player_block, c.dexterity, c.strength) == (5, 0, 0)  # Defend 5, nothing yet
c.play_card(0, 1)
assert (c.player_block, c.dexterity, c.strength) == (9, 1, 1)
c.end_turn()
hand(c, S, S, S)
for _ in range(2):
    c.play_card(0, 1)
assert (c.dexterity, c.strength) == (1, 1)  # the count reset
c.play_card(0, 1)
assert (c.dexterity, c.strength) == (2, 2)
# RAINBOW_RING: once a turn, when Attack, Skill and Power have all been played.
c = hand(rc("RAINBOW_RING"), S, D, "INFLAME", S, D, "INFLAME")
c.enemies[0].hp = c.enemies[0].max_hp = 500
c.play_card(0, 1), c.play_card(0)
assert (c.strength, c.dexterity) == (0, 0)
c.play_card(0)
assert (c.strength, c.dexterity) == (3, 1)  # Inflame's 2 + the ring's 1
c.play_card(0, 1), c.play_card(0), c.play_card(0)
assert (c.strength, c.dexterity) == (5, 1)  # not again this turn
c.end_turn()
hand(c, S, D, "INFLAME")
for _ in range(3):
    c.play_card(0, 1) if c.hand[0] == S else c.play_card(0)
assert (c.strength, c.dexterity) == (8, 2)
# PERMAFROST: the first Power each fight.
c = hand(rc("PERMAFROST"), "INFLAME", "INFLAME")
c.play_card(0)
assert c.player_block == 7
c.play_card(0)
assert c.player_block == 7
c = hand(rc("PERMAFROST"), "INFLAME")
c.play_card(0)
assert c.player_block == 7
# GAME_PIECE: a Power draws 1; a Skill doesn't.
c = hand(rc("GAME_PIECE"), D, "INFLAME")
c.play_card(0)
assert len(c.hand) == 1
c.play_card(0)
assert len(c.hand) == 1
# MUMMIFIED_HAND: a Power makes a costed hand card free; falls back to a free one.
c = hand(rc("MUMMIFIED_HAND"), "INFLAME", B, B)
c.play_card(0)
assert sorted(c.cost(x) for x in c.hand) == [0, 2]  # one copy (SetToFreeThisTurn), not every Bash
c = hand(rc("MUMMIFIED_HAND"), "INFLAME", D)
c.play_card(0)
assert c.cost(c.hand[0]) == 0
# VAMBRACE: the first card to gain block doubles all of it, after Frail; the second doesn't.
c = hand(rc("VAMBRACE"), S, D, D)
c.play_card(0, 1)
c.play_card(0)
assert c.player_block == 10
c.play_card(0)
assert c.player_block == 15
c = hand(rc("VAMBRACE"), D)
c.frail = 1
c.play_card(0)
assert c.player_block == 7  # 5 * 3/4 * 2 = 7.5
c = hand(rc("VAMBRACE"), "EVIL_EYE", D)  # two block gains from one card both double
c.exhausted_this_turn = True
c.play_card(0)
assert c.player_block == 32
# UNSETTLING_LAMP: the first card applying a debuff doubles it; a potion doesn't trigger it.
c = hand(rc("UNSETTLING_LAMP"), B, B, B)
c.potions = ["WEAK_POTION", None, None]
c.use_potion(0, 1)
assert c.enemies[0].weak == 3
c.enemies[0].hp = c.enemies[0].max_hp = 500
c.play_card(0, 1)
assert c.enemies[0].vulnerable == 4
c.play_card(0, 1)
assert c.enemies[0].vulnerable == 6
# an Artifact holder blocks the doubling and doesn't spend the first play's claim (2026-11-20 patch)
c = hand(rc("UNSETTLING_LAMP"), B, B); c.enemies[0].hp = c.enemies[0].max_hp = 500; c.enemies[0].artifact = 1
c.play_card(0, 1); assert c.enemies[0].vulnerable == 0 and c.enemies[0].artifact == 0
c.play_card(0, 1); assert c.enemies[0].vulnerable == 4
# UNCEASING_TOP: an emptied hand after a play draws 1; not at end of turn.
c = hand(rc("UNCEASING_TOP"), D, D)
c.play_card(0)
assert len(c.hand) == 1
c.play_card(0)
assert len(c.hand) == 1
c.end_turn()
assert len(c.hand) == 5
# RUINED_HELMET: the first positive Strength gain each fight doubles; Vajra 1 -> 2, later gains don't.
c = rc("RUINED_HELMET", "VAJRA")
assert c.strength == 2
c._gain_strength(3)
assert c.strength == 5
c._gain_strength(0)
assert c.strength == 5
c = rc("RUINED_HELMET")
c._gain_strength(0)
c._gain_strength(-2)
assert c.strength == -2
c._gain_strength(1)
assert c.strength == 0  # -2 + 2
assert rc("RUINED_HELMET").rt == {} and rc("RUINED_HELMET")._gain_strength(1) is None
# ...and temporary Strength: the doubled gain stays, only the temp amount is taken back (TemporaryStrengthPower).
c = rc("RUINED_HELMET")
c.potions = ["FLEX_POTION", None, None]
c.use_potion(0)
assert c.strength == 10
c.end_turn()
assert c.strength == 5
# GREMLIN_HORN: any enemy dying gives +1 energy and a card.
c = hand(rc("GREMLIN_HORN"), S, D, D, energy=3)
c.enemies[0].hp = 1
c.play_card(0, 1)
assert c.won
c = rc("GREMLIN_HORN", enc="SLIMES_WEAK")
c.hand, c.energy = [S, D, D], 3
c.enemies[0].hp, c.enemies[0].block = 1, 0
c.play_card(0, 1)
assert c.energy == 3 and len(c.hand) == 3 and not c.won
c.energy = 3
c.enemies[1].hp = 100
c.play_card(0)
assert c.energy == 2
# THE_ABACUS: a reshuffle gives 6 block.
c = rc("THE_ABACUS")
c.draw_pile, c.discard_pile = [], [D, D]
c._draw(1)
assert c.player_block == 6
c._draw(1)
assert c.player_block == 6
# CHARONS_ASHES: every exhaust (Ethereal too) hits every enemy for 3.
c = hand(rc("CHARONS_ASHES", enc="SLIMES_WEAK"), "TRUE_GRIT", D, energy=3)
hp = [e.hp + e.block for e in c.enemies]
c._exhaust(D)
assert [h - e.hp - e.block for h, e in zip(hp, c.enemies)] == [3] * len(hp)
c = rc("CHARONS_ASHES")
c.hand = ["DAZED"]
hp = c.enemies[0].hp + c.enemies[0].block
c.end_turn()
assert hp - c.enemies[0].hp - c.enemies[0].block == 3
# JOSS_PAPER: the 5th exhaust draws; Ethereal ones count at turn end; carried.
st = {"joss_paper": 4}
c = hand(rc("JOSS_PAPER", state=st), D)
c.draw_pile = [S] * 5
c._exhaust(D)
assert len(c.hand) == 2 and st["joss_paper"] == 0
c._exhaust(D)
assert len(c.hand) == 2 and st["joss_paper"] == 1
assert rc("JOSS_PAPER", state=st).relic_state["joss_paper"] == 1
st = {"joss_paper": 4}
c = rc("JOSS_PAPER", state=st)
c.hand = ["DAZED"]
c.end_turn()
assert st["joss_paper"] == 0 and len(c.hand) == 5 + 1  # the Ethereal Dazed counted, drew 1, then 5
# BURNING_STICKS: the first exhausted Skill each fight leaves a copy in hand; Attacks don't.
c = hand(rc("BURNING_STICKS"), D)
c._exhaust(S)
assert c.hand == [D]
c._exhaust(D)
assert c.hand == [D, D]
c._exhaust(D)
assert c.hand == [D, D]
c = rc("BURNING_STICKS")
c.hand = []
c._exhaust(D)
assert c.hand == [D]
# REPTILE_TRINKET: a potion gives 3 Strength until the end of the turn.
c = rc("REPTILE_TRINKET")
c.potions = ["BLOCK_POTION", None, None]
c.use_potion(0)
assert c.strength == 3
c.end_turn()
assert c.strength == 0

# --- Task 2 fix round 1 ---
def big(c, hp=500):
    for e in c.enemies:
        e.hp = e.max_hp = hp
        e.block = 0
    return c


# UNCEASING_TOP: any play or potion (autoplay too) outside a card effect with an empty hand draws 1.
c = rc("UNCEASING_TOP")
c.hand, c.potions = [], ["BLOCK_POTION", None, None]
c.use_potion(0)  # the hand was already empty and stays empty: the source still checks
assert len(c.hand) == 1
c = rc()
c.hand, c.potions = [], ["BLOCK_POTION", None, None]
c.use_potion(0)
assert c.hand == []
c = big(rc("UNCEASING_TOP"))  # Hellraiser: the drawn Strike autoplays, the hand is empty again, so it draws again
c.pw["HellraiserPower"] = 1
c.hand, c.draw_pile = [D], [D, S]
c.play_card(0)
assert c.hand == [D] and c.draw_pile == []
c = big(rc("UNCEASING_TOP"))  # Havoc's nested autoplay doesn't check; Havoc's own end does
c.hand, c.draw_pile, c.energy = ["HAVOC"], [D, D, S], 3
c.play_card(0)
assert c.hand == [D] and c.exhaust_pile == [S] and c.draw_pile == [D]
base = rc("UNCEASING_TOP")  # Stampede plays the last Attack in AutoPostPlay: draws 1 (then 5 next turn)
base.pw["StampedePower"], base.hand = 1, [S]
n = len(base.draw_pile)
base.end_turn()
assert len(base.draw_pile) == n - 6
c = rc()
c.pw["StampedePower"], c.hand = 1, [S]
c.end_turn()
assert len(c.draw_pile) == n - 5
# INTIMIDATING_HELMET: every play of a repeated card, and autoplays by their cost.
c = hand(rc("INTIMIDATING_HELMET"), B)
c.pw["OneTwoPunchPower"] = 1
c.play_card(0, 1)
assert c.player_block == 8
c = big(rc("INTIMIDATING_HELMET"))
c.hand, c.draw_pile, c.energy = ["HAVOC"], [B], 3
c.play_card(0)
assert c.player_block == 4 and c.exhaust_pile == [B]
# BURNING_STICKS: Fiend Fire / Stoke exhaust a snapshot of the hand, not the copy.
c = big(rc("BURNING_STICKS", "JOSS_PAPER", "CHARONS_ASHES"))
c.hand, c.energy = ["FIEND_FIRE", D, D], 3
hp = c.enemies[0].hp
c.play_card(0, 1)
assert c.hand == [D] and c.exhaust_pile.count(D) == 2
assert c.relic_state["joss_paper"] == 3 and hp - c.enemies[0].hp == 14 + 3 * 3  # 2 hits of 7, 3 Charon hits
c = rc("BURNING_STICKS")
c.hand, c.energy = ["STOKE", D, D], 3
c.play_card(0)
assert c.exhaust_pile.count(D) == 2 and len(c.hand) == 3 and D in c.hand  # 2 generated + the Sticks copy
# CHARONS_ASHES: a lethal exhaust only makes the fight "ending"; the rest of the card and the counters still run.
st = {"joss_paper": 4}
c = hand(rc("CHARONS_ASHES", "JOSS_PAPER", state=st), D)
c.enemies[0].hp = 3
c._exhaust(D)
assert c.in_combat and st["joss_paper"] == 0 and len(c.hand) == 1  # wrapped, no draw
c._check_win()
assert c.won
st = {"tuning_fork": 3}
c = hand(rc("CHARONS_ASHES", "TUNING_FORK", state=st), "TRUE_GRIT", D, energy=3)
c.enemies[0].hp = 3
c.play_card(0)
assert c.won and st["tuning_fork"] == 4
st = {"joss_paper": 0}
c = hand(rc("CHARONS_ASHES", "JOSS_PAPER", state=st), "SECOND_WIND", D, D, D, energy=3)
c.enemies[0].hp = 3
c.play_card(0)
assert c.won and st["joss_paper"] == 1  # the later exhausts no-op
# THRASH eats a Strike: Strike Dummy counts for the eaten card, Pen Nib doubles it when Thrash is the 9th Attack.
c = big(rc("STRIKE_DUMMY"))
c.hand, c.energy = ["THRASH", S], 3
c.play_card(0, 1)
assert c.bonus_damage["THRASH"] == 9
c = big(rc("PEN_NIB", state={"pen_nib": 8}))
c.hand, c.energy = ["THRASH", S], 3
c.play_card(0, 1)
assert c.bonus_damage["THRASH"] == 12
c = big(rc("PEN_NIB", state={"pen_nib": 7}))
c.hand, c.energy = ["THRASH", S], 3
c.play_card(0, 1)
assert c.bonus_damage["THRASH"] == 6
# Nested autoplays keep the outer card: Pen Nib on Fiend Fire, Vambrace on Second Wind.
c = big(rc("PEN_NIB", state={"pen_nib": 9}))
c.pw.update(DarkEmbracePower=1, HellraiserPower=1)
c.hand, c.draw_pile, c.energy = ["FIEND_FIRE", D], [D, S], 3
hp = c.enemies[0].hp
c.play_card(0, 1)
assert hp - c.enemies[0].hp == 14 + 6  # Fiend Fire doubled, the Strike it drew not
c = big(rc("VAMBRACE"))
c.pw.update(DarkEmbracePower=1, HellraiserPower=1)
c.hand, c.draw_pile, c.energy = ["SECOND_WIND", D, D], [S, S], 3
c.play_card(0)
assert c.player_block == 20

# A lethal Charon exhaust at an autoplayed card's result pile: later autoplays of untargeted cards no-op.
for setup in ("stampede", "cascade"):
    st = {"nunchaku": 0, "pen_nib": 0}
    c = rc("CHARONS_ASHES", "NUNCHAKU", "PEN_NIB", state=st)
    c.enemies[0].hp, c.enemies[0].block = 3, 10  # Molten Fist's 10 is absorbed, Charon's 3 kills
    if setup == "stampede":  # then Howl from Beyond (AllEnemies) from the exhaust pile
        c.pw["StampedePower"], c.hand, c.exhaust_pile = 1, ["MOLTEN_FIST"], ["HOWL_FROM_BEYOND"]
        c.end_turn()
    else:
        c.hand, c.draw_pile, c.energy = ["CASCADE"], ["HOWL_FROM_BEYOND", "MOLTEN_FIST"], 2
        c.play_card(0)
    assert c.won and st == {"nunchaku": 1, "pen_nib": 1}, (setup, st)

# --- Task 3: damage-taken, HP and end-of-turn relics ---
def hurt(c, dmg, hits=1, dealer=True):
    """An enemy-side hit (powered when dealer is set), then back to the player's side."""
    side, c.side = c.side, "Enemy"
    for _ in range(hits):
        c._damage_player(dmg, dealer=c.enemies[0] if dealer else None)
    c.side = side


def eot(c):
    """End the turn without running the enemy's, so end-of-turn block and damage can be read."""
    c._run_enemy_turn = lambda: None
    c.end_turn()
    return c


def win(c):
    c.enemies[0].hp = 0
    c._check_win()
    return c


# BRONZE_SCALES: Thorns 3 per powered monster hit (2-hit Claw = 6 back); Constrict, Infection, self-damage deal none.
c = big(rc("BRONZE_SCALES", enc="MAWLER_NORMAL"))
assert c.pw["ThornsPower"] == 3 and c.enemies[0].move == "CLAW_MOVE"
c.end_turn()
assert c.enemies[0].max_hp - c.enemies[0].hp == 6 and c.player_hp == 72
c = big(rc("BRONZE_SCALES"))
c.constrict, c.hand = 3, ["INFECTION"]
eot(c)
c._lose_hp(2, from_card=True)
hurt(c, 3, dealer=False)
assert c.enemies[0].hp == c.enemies[0].max_hp and c.player_hp == 80 - 3 - 3 - 2 - 3
c.fight("NIBBITS_WEAK")  # the power is rebuilt, not stacked
assert c.pw["ThornsPower"] == 3
c = rc("BRONZE_SCALES")  # a Thorns kill doesn't stop the hit; the fight ends after it
c.enemies[0].hp = 3
hurt(c, 5)
assert c.player_hp == 75 and c.won and not c.in_combat
assert "ThornsPower" not in rc().pw

# CENTENNIAL_PUZZLE: first unblocked HP loss each fight draws 3; a fully blocked hit and the second loss don't.
c = rc("CENTENNIAL_PUZZLE")
c.player_block = 5
hurt(c, 5)
assert len(c.hand) == 5
c._lose_hp(1, from_card=True)
assert len(c.hand) == 8
hurt(c, 1)
assert len(c.hand) == 8
c.fight("NIBBITS_WEAK", ["DEFEND_IRONCLAD"] * 20)  # next fight, same relic
c._lose_hp(1)
assert len(c.hand) == 8

# SELF_FORMING_CLAY: +3 per HP loss (any source); the next block clear grants it once.
c = rc("SELF_FORMING_CLAY")
c.player_block = 5
hurt(c, 5)
assert "SelfFormingClayPower" not in c.pw
c._lose_hp(1, from_card=True)
hurt(c, 1)
assert c.pw["SelfFormingClayPower"] == 6
c.player_block = 100
c.end_turn()
assert c.player_block == 6 and "SelfFormingClayPower" not in c.pw
c.player_block = 100
c.end_turn()
assert c.player_block == 0

# DEMON_TONGUE: the first HP loss each player-side turn is healed back; an enemy-side hit never is.
c = rc("DEMON_TONGUE", hp=50)
hand(c, "BLOODLETTING", "BLOODLETTING")
c.play_card(0)
assert c.player_hp == 50
c.play_card(0)
assert c.player_hp == 47
c.player_block = 100
c.end_turn()
assert c.player_hp == 47
hurt(c, 4)
assert c.player_hp == 43  # enemy side: not healed, and it doesn't use up the turn's heal
c._lose_hp(3, from_card=True)
assert c.player_hp == 43  # new turn, first loss: net 0

# TUNGSTEN_ROD: -1 per HP loss (floor 0); a 1-damage loss triggers nothing at all.
c = rc("TUNGSTEN_ROD", "CENTENNIAL_PUZZLE", "SELF_FORMING_CLAY", "DEMON_TONGUE")
n = c.hp_loss_events
c.player_hp = 50
c._lose_hp(1, from_card=True)
hurt(c, 1, hits=8)
assert c.player_hp == 50 and len(c.hand) == 5 and c.hp_loss_events == n and not c.hp_lost_this_turn
assert not c.pw.get("SelfFormingClayPower")
hurt(c, 6)
assert c.player_hp == 45 and c.hp_loss_events == n + 1 and len(c.hand) == 8

# BEATING_REMNANT: at most 20 HP lost per turn cycle (enemy hits count), resets at the next player turn.
c = rc("BEATING_REMNANT")
c._lose_hp(26, from_card=True)
assert c.player_hp == 60
c._lose_hp(5)
assert c.player_hp == 60
c.player_block = 100
c.end_turn()
c._lose_hp(15)
hurt(c, 15)
assert c.player_hp == 60 - 20
c = rc("BEATING_REMNANT", "TUNGSTEN_ROD")  # Tungsten first: 26 -> 25 -> capped to 20
c._lose_hp(26)
assert c.player_hp == 60 and c.rt["remnant"] == 20

# LIZARD_TAIL: a lethal hit once per run leaves max_hp // 2; AfterDamageReceived relics don't see it.
st = {}
c = rc("LIZARD_TAIL", "CENTENNIAL_PUZZLE", "SELF_FORMING_CLAY", "DEMON_TONGUE", state=st, hp=1)
hurt(c, 5)
assert c.player_hp == 40 and c.in_combat and st["lizard_used"] == 1
assert len(c.hand) == 5 and not c.pw.get("SelfFormingClayPower")
c.player_hp = 1
hurt(c, 5)
assert c.player_hp == 0 and not c.in_combat and c.won is False
c = rc("LIZARD_TAIL", state=st, hp=1)  # the flag carries into the next fight
c._lose_hp(3, from_card=True)
assert not c.in_combat
c = rc("LIZARD_TAIL", state={}, hp=3)  # card self-damage too; 81 max -> 40
c.player_max_hp = 81
c._lose_hp(3, from_card=True)
assert c.player_hp == 40 and c.in_combat
c = rc("LIZARD_TAIL", hp=5)  # only when lethal
hurt(c, 3)
assert c.player_hp == 2 and "lizard_used" not in c.relic_state

# RED_SKULL: +3 Strength while 2 * hp <= max_hp; no stacking, follows heal and loss, rebuilt each fight.
assert rc("RED_SKULL", hp=40).strength == 3 and rc("RED_SKULL", hp=41).strength == 0
c = rc("RED_SKULL", hp=41)
c.heal(1)
assert c.strength == 0
c._lose_hp(2)
assert c.player_hp == 40 and c.strength == 3
c._lose_hp(5)
c.heal(1)
assert c.player_hp == 36 and c.strength == 3
c.heal(5)
assert c.player_hp == 41 and c.strength == 0
c._lose_hp(1)
assert c.strength == 3
c.fight("NIBBITS_WEAK")  # same hp, new fight: 3, not 6
assert c.strength == 3
c = rc("RED_SKULL", "LIZARD_TAIL", hp=1)
c._lose_hp(1)
assert c.strength == 3 and c.player_hp == 40
c = rc("RED_SKULL", "RUINED_HELMET", hp=40)  # the first positive Strength gain is doubled (PowerCmd.Apply)
assert c.strength == 6
c.heal(5)
assert c.strength == 3

# MEAT_ON_THE_BONE: a win at hp <= max_hp // 2 heals 12; not above it, not on a loss.
assert win(rc("MEAT_ON_THE_BONE", hp=40)).player_hp == 52
assert win(rc("MEAT_ON_THE_BONE", hp=41)).player_hp == 41
c = rc("MEAT_ON_THE_BONE", hp=40)
c.player_max_hp = 81
assert win(c).player_hp == 52
assert win(rc("MEAT_ON_THE_BONE", hp=36)).player_hp == 48
c = rc("MEAT_ON_THE_BONE", hp=40)
c._end_combat(won=False)
assert c.player_hp == 40
assert win(rc(hp=40)).player_hp == 40

# End of turn: Orichalcum reads block before Plating (Gorget); 6 only at 0 block.
assert eot(rc("ORICHALCUM", "GORGET")).player_block == 10
c = rc("ORICHALCUM", "GORGET")
c.player_block = 1
assert eot(c).player_block == 1 + 4
# CLOAK_CLASP: 1 block per card in hand.
assert eot(rc("CLOAK_CLASP")).player_block == 5
c = rc("CLOAK_CLASP")
c.hand = []
assert eot(c).player_block == 0
# RIPPLE_BASIN: 4 block if no Attack was played this turn, per turn.
assert eot(rc("RIPPLE_BASIN")).player_block == 4
c = hand(rc("RIPPLE_BASIN"), S, D)
c.play_card(0, 1)
assert eot(c).player_block == 0
c = hand(rc("RIPPLE_BASIN"), D, S)
c.play_card(1, 1)
c.end_turn()
assert c.round == 2 and eot(c).player_block == 4  # turn 2 had no Attack: the counter reset
# SCREAMING_FLAGON: 20 to all enemies at end of turn with an empty hand only.
c = big(rc("SCREAMING_FLAGON", enc="RUBY_RAIDERS_NORMAL"))
assert len(c.enemies) > 1
c.hand = []
eot(c)
assert all(e.hp == 480 for e in c.enemies)
assert eot(big(rc("SCREAMING_FLAGON"))).enemies[0].hp == 500
c = rc("SCREAMING_FLAGON")  # lethal: the enemy turn doesn't run
c.hand = []
c.enemies[0].hp = 20
c.end_turn()
assert c.won and c.player_hp == 80 and c.round == 1
# STONE_CALENDAR: 52 to all enemies at the end of turn 7 only.
for r, d in ((6, 0), (7, 52), (8, 0)):
    c = big(rc("STONE_CALENDAR"))
    c.round = r
    assert eot(c).enemies[0].hp == 500 - d, r
c = rc("STONE_CALENDAR", "SCREAMING_FLAGON", "CLOAK_CLASP", "PARRYING_SHIELD")
c.round, c.hand = 7, []
c.enemies[0].hp = 52
c.end_turn()
assert c.won and c.round == 7 and c.player_hp == 80
# PARRYING_SHIELD: block >= 10 after the side's turn: 6 to a random enemy.
for b, d in ((10, 6), (9, 0)):
    c = big(rc("PARRYING_SHIELD"))
    c.player_block = b
    assert eot(c).enemies[0].hp == 500 - d, b
c = big(rc("PARRYING_SHIELD"))  # ponytail order: Constrict (a power) hits first and drops 10 below the line
c.player_block, c.constrict = 10, 3
assert eot(c).enemies[0].hp == 500
st = {}
c = rc("PARRYING_SHIELD", "JOSS_PAPER", state=st)  # lethal: Joss's Ethereal count is already banked
c.hand, c.player_block = ["DAZED", D], 10
c.enemies[0].hp = 6
c.end_turn()
assert c.won and c.player_hp == 80 and st["joss_paper"] == 1
# RINGING_TRIANGLE: turn 1's hand is held (draw tops it up to 10), later turns flush.
c = rc("RINGING_TRIANGLE")
old = list(c.hand) + [B, B]
c.hand = list(old)
c.end_turn()
assert c.round == 2 and c.hand[:7] == old and len(c.hand) == 10
c.end_turn()
assert len(c.hand) == 5
c = rc()
c.end_turn()
assert len(c.hand) == 5 and c.round == 2
# GHOST_SEED: basic Strike / Defend are Ethereal; Bash and other Strike-tagged cards aren't.
c = hand(rc("GHOST_SEED"), S, D, B, "POMMEL_STRIKE")
eot(c)
assert c.exhaust_pile == [S, D] and c.discard_pile == [B, "POMMEL_STRIKE"]
c = hand(rc(), S, D)
eot(c)
assert c.exhaust_pile == [] and c._is_ethereal("DAZED") and not c._is_ethereal(S)
c = rc("GHOST_SEED")
assert c._is_ethereal(S) and c._is_ethereal(D) and not c._is_ethereal(B)

# Fix round 1: a card drawn by Centennial mid-loop isn't a turn-end card; Demon Tongue heals past Inferno's kill.
c = rc("CENTENNIAL_PUZZLE")
c.hand, c.draw_pile = ["INFECTION"], ["DEFEND_IRONCLAD", "DEFEND_IRONCLAD", "INFECTION"]
eot(c)
assert c.player_hp == 77
for relics, hp, end in ((("DEMON_TONGUE",), 50, 50), (("DEMON_TONGUE", "MEAT_ON_THE_BONE"), 42, 42)):
    c = rc(*relics, hp=hp)
    c.pw["InfernoPower"], c.inferno_self = 5, 3
    c.enemies[0].hp, c.enemies[0].block = 5, 0
    hand(c, "BLOODLETTING")
    c.play_card(0)
    assert c.won and c.player_hp == end, (relics, c.player_hp)

# Headbutt: 9 damage, then a discard card goes on top of the draw pile.
c = solo(["HEADBUTT", "STRIKE_IRONCLAD"])
c.discard_pile = [DeckCard("BASH"), DeckCard("DEFEND_IRONCLAD")]
hp = c.enemies[0].hp
assert c.play_card(0, 1)["ok"]
assert c.pending_choice == {"kind": "discard", "source": "HEADBUTT"} and c.enemies[0].hp == hp - 9 and c.energy == 2
assert c.combat_dict()["choice"] == c.pending_choice
assert c.play_card(0, 1)["error"] == "choice_pending" and c.end_turn()["error"] == "choice_pending"
assert c.choose_discard("BASH")["ok"]
assert c.draw_pile[-1] == "BASH" and c.pending_choice is None and c.discard_pile == ["DEFEND_IRONCLAD", "HEADBUTT"]
assert isinstance(c.draw_pile[-1], DeckCard)  # the pick keeps its deck identity, so Hopper can still steal it
assert c.choice_log == [("HEADBUTT", "BASH", ("BASH", "DEFEND_IRONCLAD"))]

# Burning Pact: exhaust from hand, then draw 2.
c = solo(["BURNING_PACT", "WOUND", "STRIKE_IRONCLAD"])
c.play_card(0)
assert c.pending_choice["kind"] == "hand" and c.hand == ["WOUND", "STRIKE_IRONCLAD"]
assert c.choose_card(0)["ok"]
assert c.exhaust_pile == ["WOUND"] and len(c.hand) == 3 and c.discard_pile == ["BURNING_PACT"]

# Brand: lose 1 HP first, exhaust, then 1 Strength. Costs 0.
c = solo(["BRAND", "WOUND", "BASH"])
hp, s = c.player_hp, c.strength
c.play_card(0)
assert c.player_hp == hp - 1 and c.energy == 3 and c.strength == s
c.choose_card(1)
assert c.exhaust_pile == ["BASH"] and c.strength == s + 1

# CardSelectCmd: one legal card is taken with no prompt; none means the rest still resolves.
c = solo(["BURNING_PACT", "WOUND"]); c.play_card(0)
assert c.pending_choice is None and c.exhaust_pile == ["WOUND"] and len(c.hand) == 2 and not c.choice_log
c = solo(["BRAND"]); s = c.strength; c.play_card(0)
assert c.pending_choice is None and c.strength == s + 1 and not c.exhaust_pile
c = solo(["HEADBUTT"]); c.play_card(0, 1)
assert c.pending_choice is None and c.discard_pile == ["HEADBUTT"]

# Review focus 1: One-Two Punch plays Headbutt twice, so two prompts.
c = solo(["HEADBUTT"]); c.discard_pile = ["BASH", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD"]
c.pw["OneTwoPunchPower"] = 1
c.play_card(0, 1); c.choose_discard("BASH")
assert c.pending_choice == {"kind": "discard", "source": "HEADBUTT"}
c.choose_discard("DEFEND_IRONCLAD")
assert c.pending_choice is None and c.draw_pile[-2:] == ["BASH", "DEFEND_IRONCLAD"] and c.discard_pile == ["STRIKE_IRONCLAD", "HEADBUTT"]

# Review focus 2: killing the last enemy ends the fight with no prompt.
c = solo(["HEADBUTT"]); c.discard_pile = ["BASH", "DEFEND_IRONCLAD"]; c.enemies[0].hp = 1
c.play_card(0, 1)
assert not c.in_combat and c.pending_choice is None

# Review focus 3: Brand at 1 HP is lethal before the prompt.
c = solo(["BRAND", "WOUND", "BASH"]); c.player_hp = 1
c.play_card(0)
assert not c.in_combat and c.pending_choice is None

# Review focus 4: an autoplay can't pause. Havoc plays Headbutt and it picks at random.
c = solo(["HAVOC"]); c.draw_pile = ["HEADBUTT"]; c.discard_pile = ["BASH", "DEFEND_IRONCLAD"]
c.play_card(0)
assert c.pending_choice is None and c.in_combat and "HEADBUTT" in c.exhaust_pile and len(c.draw_pile) == 1

# A new fight clears a pending choice.
c = solo(["BRAND", "WOUND", "BASH"]); c.play_card(0); c.fight("MAWLER_NORMAL")
assert c.pending_choice is None and not c.choice_log

# Client commands, and all three enter the generated pool and the reward pools.
client = SimClient(seed=1); client.exec("fight MAWLER_NORMAL"); cc = client._combat
cc.hand, cc.discard_pile = ["BRAND", "WOUND", "BASH"], []
client.play(0); assert client.exec("choose 0")["ok"] and cc.exhaust_pile == ["WOUND"]
cc.hand, cc.discard_pile = ["HEADBUTT"], ["BASH", "WOUND"]
client.play(0, 1); assert client.exec("choose_discard WOUND")["ok"] and cc.draw_pile[-1] == "WOUND"
from sim.act import REWARD_POOLS
from sim.cards import CARDS, CHOICE_CARDS, GENERATED, UPGRADABLE, base_id, is_upgraded, upgrade, card_to_dict
assert set(CHOICE_CARDS) <= set(GENERATED) and "ARMAMENTS" in GENERATED  # the game includes it (FilterForCombat)
assert REWARD_POOLS["COMMON"] == ('ANGER', 'BLOOD_WALL', 'BODY_SLAM', 'BREAKTHROUGH', 'CINDER', 'HAVOC', 'HEADBUTT',
    'IRON_WAVE', 'MOLTEN_FIST', 'PERFECTED_STRIKE', 'POMMEL_STRIKE', 'SETUP_STRIKE', 'SHRUG_IT_OFF', 'SWORD_BOOMERANG',
    'TAUNT', 'THUNDERCLAP', 'TREMBLE', 'TRUE_GRIT', 'TWIN_STRIKE', 'ARMAMENTS')  # 2026-11-20: Bloodletting -> Uncommon, Taunt -> Common
assert not any(is_upgraded(c) for c in GENERATED + REWARD_POOLS["COMMON"] + REWARD_POOLS["UNCOMMON"] + REWARD_POOLS["RARE"])

# Upgraded cards (OnUpgrade in the decompiled source).
assert CARDS["STRIKE_IRONCLAD+"].damage == 9 and CARDS["DEFEND_IRONCLAD+"].block == 8
assert (CARDS["BASH+"].damage, CARDS["BASH+"].vulnerable) == (10, 3)
assert CARDS["BODY_SLAM+"].cost == 0 and CARDS["HEADBUTT+"].damage == 12 and CARDS["ANGER+"].damage == 8
assert upgrade("SLIMED") == "SLIMED" and "WOUND" not in UPGRADABLE
assert upgrade("BASH+") == "BASH+" and upgrade("BASH") == "BASH+" and base_id("BASH+") == "BASH"
assert is_upgraded("BASH+") and not is_upgraded("BASH")
assert all(c + "+" in CARDS for c in UPGRADABLE) and "ARMAMENTS" in UPGRADABLE
assert CARDS["BASH+"].id == "BASH+" and CARDS["BASH+"].title == "Bash+"
d = card_to_dict("BASH+", 2, True)
assert d["id"] == "BASH" and d["upgraded"] and d["upgradeLevel"] == 1 and d["title"] == "Bash+"
d = card_to_dict("BASH", 2, True)
assert d["upgraded"] is False and d["upgradeLevel"] == 0 and d["title"] == "Bash"
# Armaments with nothing to upgrade still blocks.
c = solo(["ARMAMENTS"]); c.play_card(0); assert c.player_block == 5, c.player_block
assert "BURNING_PACT" in REWARD_POOLS["UNCOMMON"] and "BRAND" in REWARD_POOLS["RARE"]

# Invalid answers change nothing; so does an answer with no prompt open.
c = solo(["BRAND", "WOUND", "BASH"]); c.play_card(0)
assert c.choose_card(2)["error"] == c.choose_card(-1)["error"] == c.choose_discard("WOUND")["error"] == "invalid_choice"
assert c.pending_choice and c.use_potion(0)["error"] == "choice_pending" and not c.choice_log
c = solo(["STRIKE_IRONCLAD"])
assert c.choose_card(0)["error"] == c.choose_discard("BASH")["error"] == "invalid_choice"

# A pause keeps the play open: Rupture's Strength for Brand's HP pays out after the card, and the effect depth
# comes back to 0 (Unceasing Top needs that). A new fight drops an abandoned play's depth.
c = solo(["BRAND", "WOUND", "BASH"]); s = c.strength; c.pw["RupturePower"] = 2
c.play_card(0)
assert c._effect_depth == 1 and c.strength == s and c.cards_played == 0
c.choose_card(0)
assert c._effect_depth == 0 and c.strength == s + 3 and c.cards_played == 1 and c._rupture is None
c = solo(["BRAND", "WOUND", "BASH"]); c.relics = {"UNCEASING_TOP"}
c.play_card(0); c.choose_card(0); c.play_card(0, 1)
assert c.hand == ["DEFEND_IRONCLAD"] and c._effect_depth == 0  # Bash emptied the hand: Top drew
c = solo(["BRAND", "WOUND", "BASH"]); c.play_card(0); c.fight("MAWLER_NORMAL")
assert c._effect_depth == 0 and c._rupture is None

# Exhaust goes through the hooks. A lethal exhaust (Charon's Ashes) makes the fight ending: no draw, no Strength.
c = solo(["BURNING_PACT", "DRUM_OF_BATTLE", "WOUND"]); c.pw["FeelNoPainPower"] = 3
c.play_card(0); c.choose_card(0)
assert c.player_block == 3 and c.energy == 4 and c.exhausted_this_turn
c = solo(["BURNING_PACT", "WOUND", "BASH"]); c.relics = {"CHARONS_ASHES"}; c.enemies[0].hp, c.enemies[0].block = 3, 0
c.play_card(0); c.choose_card(0)
assert not c.in_combat and c.won and len(c.hand) == 1

# Headbutt's damage takes Strength and Pen Nib like any attack.
c = solo(["HEADBUTT"]); c.strength = 2; c.relics, c.relic_state = {"PEN_NIB"}, {"pen_nib": 9}; hp = c.enemies[0].hp
c.play_card(0, 1)
assert c.enemies[0].hp == hp - 22

# Thieving Hopper takes only cards with a DeckVersion: a generated Uncommon outranks Basics but is never stolen.
c = SimCombat(rng=random.Random(7))
c.fight("THIEVING_HOPPER_WEAK", ["STRIKE_IRONCLAD"] * 10)
c.discard_pile.append("INFERNAL_BLADE")
c._steal(c.enemies[0])
assert c.stolen == ["STRIKE_IRONCLAD"] and "INFERNAL_BLADE" in c.discard_pile, c.stolen

# --- Upgraded cards in combat (each card's OnUpgrade / IsUpgraded branch) ---
c = SimCombat(rng=random.Random(3))
c.fight("MAWLER_NORMAL", ["BASH+"] * 10)
e = c.enemies[0]; hp = e.hp; assert e.block == 0
c.play_card(0, 1)
assert hp - e.hp == 10 and e.vulnerable == 3, (hp - e.hp, e.vulnerable)

# Armaments: block 5, then pick one upgradable hand card to upgrade in its slot.
c = solo(["ARMAMENTS", "WOUND", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD"])
c.play_card(0)
assert c.player_block == 5 and c.pending_choice == {"kind": "upgrade", "source": "ARMAMENTS"}
assert c.choose_card(0)["error"] == "invalid_choice" and c.pending_choice  # Wound can't be upgraded
assert c.choose_card(2)["ok"] and c.pending_choice is None
assert c.hand == ["WOUND", "DEFEND_IRONCLAD", "STRIKE_IRONCLAD+"] and c.discard_pile == ["ARMAMENTS"], c.hand
assert c.choice_log == [("ARMAMENTS", "STRIKE_IRONCLAD", ("DEFEND_IRONCLAD", "STRIKE_IRONCLAD"))]
c = solo(["ARMAMENTS", "BASH+", "STRIKE_IRONCLAD"]); c.play_card(0)  # one option: no prompt
assert c.pending_choice is None and c.hand == ["BASH+", "STRIKE_IRONCLAD+"]
client = SimClient(seed=1); client.exec("fight MAWLER_NORMAL"); cc = client._combat
cc.hand = ["ARMAMENTS", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD"]
client.play(0); assert client.exec("choose 1")["ok"] and cc.hand == ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD+"]
# Armaments+: every upgradable hand card, no prompt.
c = solo(["ARMAMENTS+", "STRIKE_IRONCLAD", "WOUND", "BASH+", "DEFEND_IRONCLAD"]); c.play_card(0)
assert c.pending_choice is None and c.player_block == 5
assert c.hand == ["STRIKE_IRONCLAD+", "WOUND", "BASH+", "DEFEND_IRONCLAD+"] and c.discard_pile == ["ARMAMENTS+"]
# In-combat upgrades are this fight's only: the deck passed to fight() is untouched.
deck = ["ARMAMENTS+"] + ["STRIKE_IRONCLAD"] * 9
c = SimCombat(rng=random.Random(4)); c.fight("MAWLER_NORMAL", deck)
c.hand = ["ARMAMENTS+", "STRIKE_IRONCLAD"]; c.play_card(0)
assert c.hand == ["STRIKE_IRONCLAD+"] and deck == ["ARMAMENTS+"] + ["STRIKE_IRONCLAD"] * 9

# Aggression upgrades the Attack it returns (an upgraded one stays as it is).
c = big(solo([])); c.discard_pile = ["STRIKE_IRONCLAD"]; c.pw["AggressionPower"] = 1
c.end_turn()
assert "STRIKE_IRONCLAD+" in c.hand and "STRIKE_IRONCLAD" not in c.hand + c.discard_pile, c.hand
c = big(solo([])); c.discard_pile = ["BASH+"]; c.pw["AggressionPower"] = 1; c.end_turn()
assert "BASH+" in c.hand
# Innate (Aggression+ and Juggling+): in the opening hand.
for _ in range(5):
    c = SimCombat(rng=random.Random(_)); c.fight("MAWLER_NORMAL", ["JUGGLING+", "AGGRESSION+"] + ["DEFEND_IRONCLAD"] * 20)
    assert {"JUGGLING+", "AGGRESSION+"} <= set(c.hand) and len(c.hand) == 5, c.hand

# True Grit+ chooses the card to exhaust (base True Grit takes a random one).
c = solo(["TRUE_GRIT+", "WOUND", "BASH", "STRIKE_IRONCLAD"]); c.play_card(0)
assert c.player_block == 9 and c.pending_choice == {"kind": "hand", "source": "TRUE_GRIT"}
assert c.choose_card(1)["ok"] and c.exhaust_pile == ["BASH"] and c.hand == ["WOUND", "STRIKE_IRONCLAD"]
assert c.discard_pile == ["TRUE_GRIT+"] and c.pending_choice is None
c = solo(["TRUE_GRIT", "WOUND", "BASH"]); c.play_card(0)
assert c.pending_choice is None and len(c.exhaust_pile) == 1

# Thieving Hopper steals the deck's upgraded card as it is.
c = SimCombat(rng=random.Random(7)); c.fight("THIEVING_HOPPER_WEAK", ["BASH+"] * 10)
c._steal(c.enemies[0])
assert c.stolen == ["BASH+"], c.stolen
# The deck's only copy: stolen as it is (it once came back as "UPPERCUT", not in the deck).
c = SimCombat(rng=random.Random(7)); c.fight("THIEVING_HOPPER_WEAK", ["UPPERCUT+"] + ["STRIKE_IRONCLAD"] * 9)
c.draw_pile += c.hand; c.hand = []  # the opening hand is out of reach
c._steal(c.enemies[0])
assert c.stolen == ["UPPERCUT+"] and "UPPERCUT+" not in c.draw_pile, c.stolen
# A deck copy upgraded this fight (Armaments) keeps its DeckVersion: the deck loses the plain card it came from,
# not one of the deck's own UPPERCUT+ (both in the exhaust pile, out of reach).
c = SimCombat(rng=random.Random(7)); c.fight("THIEVING_HOPPER_WEAK", ["UPPERCUT"] + ["UPPERCUT+"] * 2 + ["STRIKE_IRONCLAD"] * 7)
c.draw_pile += c.hand; c.hand = []  # the opening hand is out of reach
c.exhaust_pile += [c.draw_pile.pop(c.draw_pile.index("UPPERCUT+")) for _ in range(2)]
i = c.draw_pile.index("UPPERCUT"); c.draw_pile[i] = upgrade(c.draw_pile[i])  # in its slot, as Stone Cracker does
c._steal(c.enemies[0])
assert c.stolen == ["UPPERCUT"] and "UPPERCUT+" not in c.draw_pile, c.stolen
# A generated copy of a deck card's id has no DeckVersion: with the deck's copy exhausted, a Strike goes instead.
c = SimCombat(rng=random.Random(7)); c.fight("THIEVING_HOPPER_WEAK", ["UPPERCUT"] + ["STRIKE_IRONCLAD"] * 9)
c.draw_pile += c.hand; c.hand = []  # the opening hand is out of reach
c.exhaust_pile.append(c.draw_pile.pop(c.draw_pile.index("UPPERCUT")))
c.discard_pile.append("UPPERCUT")
c._steal(c.enemies[0])
assert c.stolen == ["STRIKE_IRONCLAD"] and c.discard_pile == ["UPPERCUT"], c.stolen

# Upgraded ids go through every id check: Stomp's discount, Ghost Seed, Howl from Beyond, Thrash eating Ashen Strike.
c = solo(["STRIKE_IRONCLAD", "STOMP+"]); c.play_card(0, 1); assert c.cost("STOMP+") == 2
c = solo(["STRIKE_IRONCLAD+"]); c.relics = {"GHOST_SEED"}; assert c._is_ethereal("STRIKE_IRONCLAD+")
c = big(solo([])); c.exhaust_pile = ["HOWL_FROM_BEYOND+"]; c._run_enemy_turn = lambda: None; c.end_turn()
assert c.enemies[0].hp == 500 - 24 and c.discard_pile == ["HOWL_FROM_BEYOND+"]
c = big(solo(["THRASH", "ASHEN_STRIKE+"])); c.exhaust_pile = ["WOUND"] * 2; c.rng = random.Random(0)
c.play_card(0, 1); assert c.bonus_damage["THRASH"] == 6 + 4 * 2, c.bonus_damage  # read before it joins the exhaust pile
c = solo(["BURNING_PACT", "DRUM_OF_BATTLE+", "WOUND"]); c.play_card(0); c.choose_card(0)
assert c.energy == 3 - 1 + 3  # Drum of Battle+'s exhaust: Energy 2, +1


def upgraded(cid, hand=(), setup=lambda c: None, target=1, pick=0):
    """Play cid and cid+ from the same start (after setup); answer a prompt with hand slot / discard pick."""
    out = []
    for x in (cid, cid + "+"):
        c = big(solo([x, *hand], seed=5)); c.energy = 10
        setup(c)
        c.play_card(0, target)
        if c.pending_choice:
            c.choose_card(pick) if c.pending_choice["kind"] != "discard" else c.choose_discard(c.discard_pile[pick])
        assert c.pending_choice is None, (x, c.pending_choice)
        out.append(c)
    return out


dmg = lambda c: 500 - c.enemies[0].hp  # noqa: E731
vuln2 = lambda c: setattr(c.enemies[0], "vulnerable", 2)  # noqa: E731
wounds = lambda n: lambda c: setattr(c, "exhaust_pile", ["WOUND"] * n)  # noqa: E731
# card: (hand, setup, measure, base value, upgraded value), the numbers from <Card>.cs's vars and OnUpgrade.
SPECIAL = {
    "ASHEN_STRIKE": ((), wounds(2), dmg, 6 + 3 * 2, 6 + 4 * 2),
    "BULLY": ((), vuln2, dmg, (4 + 2 * 2) * 3 // 2, (4 + 3 * 2) * 3 // 2),
    "DISMANTLE": ((), None, dmg, 8, 10),
    "FIGHT_ME": ((), None, lambda c: (dmg(c), c.strength, c.enemies[0].strength), (10, 3, 1), (12, 4, 1)),
    "PILLAGE": ((), None, dmg, 6, 9),
    "RAMPAGE": ((), None, lambda c: (dmg(c), c.bonus_damage), (10, {"RAMPAGE": 5}), (10, {"RAMPAGE+": 10})),
    "THRASH": ((), None, dmg, 8, 12),
    "SPITE": ((), lambda c: setattr(c, "hp_lost_this_turn", True), dmg, 10, 15),
    "FEED": ((), lambda c: setattr(c.enemies[0], "hp", 10), lambda c: c.player_max_hp - PLAYER_MAX_HP, 3, 4),
    "FIEND_FIRE": (("WOUND", "WOUND"), None, dmg, 14, 20),
    "MANGLE": ((), None, lambda c: (dmg(c), c.enemies[0].mangle), (20, 10), (26, 15)),
    "PACTS_END": ((), wounds(3), dmg, 18, 24),
    "TEAR_ASUNDER": ((), None, dmg, 5, 7),
    "DOMINATE": ((), None, lambda c: (c.enemies[0].vulnerable, c.strength), (1, 1), (2, 2)),
    "EVIL_EYE": ((), None, lambda c: c.player_block, 8, 11),
    "EXPECT_A_FIGHT": ((), lambda c: setattr(c, "strength", 2), lambda c: c.player_block, 25, 32),
    "FORGOTTEN_RITUAL": ((), None, lambda c: c.energy, 12, 13),
    "INFERNAL_BLADE": ((), None, lambda c: (c.energy, any(x.endswith("+") for x in c.hand)), (9, False), (10, False)),
    "SECOND_WIND": (("WOUND", "DEFEND_IRONCLAD"), None, lambda c: c.player_block, 10, 14),
    "CASCADE": ((), lambda c: setattr(c, "energy", 2), lambda c: c.player_block, 10, 15),
    "PRIMAL_FORCE": (("STRIKE_IRONCLAD",), None, lambda c: c.hand, ["GIANT_ROCK"], ["GIANT_ROCK+"]),
    "HEADBUTT": ((), None, dmg, 9, 12),
    "BURNING_PACT": (("WOUND", "STRIKE_IRONCLAD"), None, lambda c: len(c.hand), 3, 4),
    "BRAND": (("WOUND", "STRIKE_IRONCLAD"), None, lambda c: c.strength, 1, 2),
    "ARMAMENTS": (("STRIKE_IRONCLAD", "DEFEND_IRONCLAD"), None, lambda c: c.hand,
                  ["STRIKE_IRONCLAD+", "DEFEND_IRONCLAD"], ["STRIKE_IRONCLAD+", "DEFEND_IRONCLAD+"]),
    "STOKE": (("WOUND", "WOUND"), None, lambda c: sum(map(is_upgraded, c.hand)), 0, 2),
    "NEOWS_FURY": ((), None, dmg, 10, 14),  # the discard prompt is tested in test_ancient_cards
    "RELAX": ((), None, lambda c: (c.player_block, c.pw["DrawCardsNextTurnPower"]), (16, 2), (18, 3)),
    "BRIGHTEST_FLAME": ((), None, lambda c: (c.energy, len(c.hand)), (12, 2), (13, 3)),
    "TORIC_TOUGHNESS": ((), None, lambda c: (c.player_block, c.toric), (5, [[5, 2]]), (7, [[7, 2]])),  # Act 1 events plan
    "METAMORPHOSIS": ((), None, lambda c: len(c.draw_pile), 8, 10),  # Act 2 events plan: 5 Defends + 3 (5) Attacks
    "ENLIGHTENMENT": (("BLUDGEON",), None, lambda c: getattr(c.hand[0], "combat_cost", None), None, 1),
}
assert set(SPECIAL) == {c for c in UPGRADABLE if CARDS[c].special and not CARDS[c].colorless}
for cid, (hand_, setup, measure, want_b, want_u) in SPECIAL.items():
    b, u = upgraded(cid, hand_, setup or (lambda c: None))
    assert (measure(b), measure(u)) == (want_b, want_u), (cid, measure(b), measure(u))
# 2026-11-20 patch: <Card>.cs CanonicalVars / OnUpgrade. (field, base, upgraded)
PATCHED = {
    "COLOSSUS": ("block", 4, 7), "GIANT_ROCK": ("damage", 20, 24), "HOWL_FROM_BEYOND": ("damage", 18, 24),
    "MANGLE": ("damage", 20, 26), "PACTS_END": ("damage", 18, 24), "RAMPAGE": ("damage", 10, 10),
    "SETUP_STRIKE": ("damage", 7, 9), "TAUNT": ("block", 6, 7), "REND": ("cost", 1, 1),
}
for cid, (field, b_, u_) in PATCHED.items():
    assert (getattr(CARDS[cid], field), getattr(CARDS[cid + "+"], field)) == (b_, u_), (cid, getattr(CARDS[cid], field), getattr(CARDS[cid + "+"], field))
assert (CARDS["SETUP_STRIKE"].temp_strength, CARDS["SETUP_STRIKE+"].temp_strength) == (3, 4)
assert (CARDS["TAUNT"].vulnerable, CARDS["TAUNT+"].vulnerable) == (1, 2)
assert dict(CARDS["DEMON_FORM"].powers)["DemonFormPower"] == 3 and dict(CARDS["DEMON_FORM+"].powers)["DemonFormPower"] == 4
assert dict(CARDS["CRIMSON_MANTLE"].powers)["CrimsonMantlePower"] == 7 and dict(CARDS["CRIMSON_MANTLE+"].powers)["CrimsonMantlePower"] == 10
assert {c: CARDS[c].rarity for c in ("BLOODLETTING", "CRUELTY", "SALVO", "DOMINATE", "SPLASH", "TAUNT")} == {
    "BLOODLETTING": "Uncommon", "CRUELTY": "Uncommon", "SALVO": "Uncommon", "DOMINATE": "Rare", "SPLASH": "Rare", "TAUNT": "Common"}


# Lava Lamp's TookDamageThisCombat: a blockable hit that gets through sets lamp_hit; blocked hits and card self-damage don't.
c = solo(["STRIKE_IRONCLAD"]); assert not c.lamp_hit
c.player_block = 5; c._damage_player(4); assert not c.lamp_hit and c.player_hp == 80
c._damage_player(4); assert c.lamp_hit and c.player_hp == 77
c = solo(["STRIKE_IRONCLAD"]); c._lose_hp(3, from_card=True); assert not c.lamp_hit  # Unblockable self-damage
c.fight("MAWLER_NORMAL"); assert not c.lamp_hit
# Colorless cards (ColorlessCardPool minus multiplayer-only): data, Innate, Retain, RetainHandPower and the generic ones.
from sim.cards import COLORLESS, COLORLESS_GENERATED, COLORLESS_RARES, COLORLESS_UNCOMMONS, NOT_BUYABLE, UPGRADES  # noqa: E402
assert len(COLORLESS) == 53 and COLORLESS == COLORLESS_UNCOMMONS + COLORLESS_RARES and len(set(COLORLESS)) == 53
assert COLORLESS[:3] == ("AUTOMATION", "CATASTROPHE", "DARK_SHACKLES") and COLORLESS_RARES[:2] == ("ALCHEMIZE", "ANOINTED")
assert all(CARDS[c].colorless and c in UPGRADES and c + "+" in CARDS for c in COLORLESS)
assert NOT_BUYABLE == {"SPLASH"} and "SPLASH" not in COLORLESS_GENERATED and "HAND_OF_GREED" not in COLORLESS_GENERATED
from sim.cards import COMMONS, RARES, UNCOMMONS  # noqa: E402
assert not any(CARDS[c].colorless for c in GENERATED + COMMONS + UNCOMMONS + RARES)  # Ironclad pools only
for cid, spec in {"ULTIMATE_STRIKE": (1, "Attack", "Uncommon", "AnyEnemy"), "THE_BOMB": (2, "Skill", "Uncommon", "Self"),
                  "ANOINTED": (1, "Skill", "Rare", "Self"), "VOLLEY": (0, "Attack", "Uncommon", "RandomEnemy"),
                  "ETERNAL_ARMOR": (3, "Power", "Rare", "Self"), "BEAT_DOWN": (3, "Skill", "Rare", "RandomEnemy"),
                  "SPLASH": (1, "Skill", "Rare", "Self"), "JACKPOT": (3, "Attack", "Rare", "AnyEnemy")}.items():
    d = CARDS[cid]
    assert (d.cost, d.type, d.rarity, d.target_type) == spec, cid
# Innate: the opening hand holds Dramatic Entrance, Mind Blast and Entropy+ out of a 25-card deck.
c = SimCombat(rng=random.Random(2)); c.fight("MAWLER_NORMAL", ["STRIKE_IRONCLAD"] * 20 + ["DRAMATIC_ENTRANCE", "MIND_BLAST", "ENTROPY+"])
assert {"DRAMATIC_ENTRANCE", "MIND_BLAST", "ENTROPY+"} <= set(c.hand), c.hand
c = SimCombat(rng=random.Random(2)); c.fight("MAWLER_NORMAL", ["STRIKE_IRONCLAD"] * 20 + ["JUGGLING+", "AGGRESSION+", "ENTROPY"])
assert {"JUGGLING+", "AGGRESSION+"} <= set(c.hand) and "ENTROPY" not in c.hand, c.hand  # base Entropy isn't Innate
# Retain keeps a card; the rest is flushed. Equilibrium keeps the whole hand one turn; Ethereal still exhausts.
c = solo(["RESTLESSNESS", "STRIKE_IRONCLAD"]); c.end_turn()
assert "RESTLESSNESS" in c.hand and "STRIKE_IRONCLAD" not in c.hand and "STRIKE_IRONCLAD" in c.discard_pile
c = solo(["EQUILIBRIUM", "STRIKE_IRONCLAD", "DAZED"]); c.play_card(0); assert c.player_block == 13 and c.pw["RetainHandPower"] == 1
c.end_turn()
assert "STRIKE_IRONCLAD" in c.hand and "DAZED" in c.exhaust_pile and not c.pw.get("RetainHandPower")
c.end_turn(); assert "STRIKE_IRONCLAD" not in c.hand  # one turn only
c = solo(["SALVO+", "STRIKE_IRONCLAD"]); hp = c.enemies[0].hp; c.play_card(0, 1)
assert c.enemies[0].hp == hp - 16 and c.pw["RetainHandPower"] == 1
c.end_turn(); assert "STRIKE_IRONCLAD" in c.hand
# Generic colorless cards.
def hp_lost(hand, **kw):
    c = solo(hand, **kw); c.energy = 10; hp = c.enemies[0].hp; c.play_card(0, 1); return c, hp - c.enemies[0].hp
c, d = hp_lost(["ULTIMATE_STRIKE"]); assert d == 14 and c.energy == 9
assert hp_lost(["ULTIMATE_STRIKE+"])[1] == 20
assert hp_lost(["PERFECTED_STRIKE", "ULTIMATE_STRIKE"])[1] == 6 + 2 * 2 + 0  # Perfected + Ultimate are Strikes; draw pile has none
c, d = hp_lost(["FLASH_OF_STEEL", "STRIKE_IRONCLAD"]); assert d == 5 and len(c.hand) == 2 and c.energy == 10
c = solo(["FINESSE+"]); c.play_card(0); assert c.player_block == 7 and len(c.hand) == 1
c = solo(["MASTER_OF_STRATEGY"]); c.play_card(0); assert len(c.hand) == 3 and c.exhaust_pile == ["MASTER_OF_STRATEGY"] and c.energy == 3
c = solo(["PRODUCTION+"]); c.play_card(0); assert c.energy == 6 and c.exhaust_pile == ["PRODUCTION+"]
c = solo(["ULTIMATE_DEFEND"]); c.play_card(0); assert c.player_block == 11 and c.energy == 2
c = solo(["DRAMATIC_ENTRANCE+"], "SLIMES_WEAK")
for e in c.enemies:
    e.hp = e.max_hp = 100
hps = [e.hp for e in c.enemies]; c.play_card(0)
assert [h - e.hp for h, e in zip(hps, c.enemies)] == [15] * len(hps) and c.exhaust_pile == ["DRAMATIC_ENTRANCE+"]
c = solo(["SHOCKWAVE"], "SLIMES_WEAK"); c.energy = 3; c.play_card(0)
assert all((e.weak, e.vulnerable) == (3, 3) for e in c.enemies) and c.energy == 1
c = solo(["PROWESS+"]); c.play_card(0); assert (c.strength, c.dexterity) == (2, 2)
c = solo(["VOLLEY", "DEFEND_IRONCLAD"]); c.enemies[0].hp = c.enemies[0].max_hp = 100; c.energy = 3; c.play_card(0)
assert c.enemies[0].hp == 70 and c.energy == 0  # X = 3 hits of 10
c = solo(["VOLLEY"], "SLIMES_WEAK"); c.energy = 2
for e in c.enemies:
    e.hp = e.max_hp = 100
hps = sum(e.hp for e in c.enemies); c.play_card(0)
assert hps - sum(e.hp for e in c.enemies) == 20
# Colorless cards with their own logic (Dark Shackles, Panic Button and Prolong are powers: plan task 3).
RARES_ = [x for x in CARDS if CARDS[x].rarity == "Rare" and not CARDS[x].colorless and not is_upgraded(x)]
COLORLESS_SPECIAL = {  # card: (hand, setup, measure, base value, upgraded value) from <Card>.cs
    "ANOINTED": ((), lambda c: setattr(c, "draw_pile", [RARES_[0]]), lambda c: CARDS[c.exhaust_pile[0]].retain, False, True),
    "BEAT_DOWN": ((), lambda c: setattr(c, "discard_pile", [S] * 5), dmg, 18, 24),
    "BOLAS": ((), None, dmg, 3, 4),
    "CATASTROPHE": ((), lambda c: setattr(c, "draw_pile", [S] * 5), dmg, 12, 18),
    "FISTICUFFS": ((), None, lambda c: (dmg(c), c.player_block), (7, 7), (9, 9)),
    "GOLD_AXE": ((), None, lambda c: CARDS[c.discard_pile[-1]].retain, False, True),
    "HAND_OF_GREED": ((), lambda c: setattr(c.enemies[0], "hp", 20), lambda c: c.gold_gained, 20, 25),
    "HIDDEN_GEM": ((), lambda c: setattr(c, "draw_pile", [DeckCard(S)]), lambda c: tuple(c.replays.values()), (2,), (3,)),
    "IMPATIENCE": ((D,), None, lambda c: len(c.hand), 3, 4),
    "JACK_OF_ALL_TRADES": ((), None, lambda c: len(c.hand), 1, 2),
    "JACKPOT": ((), None, lambda c: (dmg(c), len(c.hand)), (25, 3), (30, 3)),
    "MIND_BLAST": ((), None, lambda c: c.energy, 9, 10),
    "OMNISLICE": ((), None, dmg, 8, 11),
    "REND": ((), None, dmg, 10, 12),
    "RESTLESSNESS": ((), None, lambda c: (len(c.hand), c.energy), (2, 12), (3, 13)),
    "SCRAWL": ((), lambda c: setattr(c, "draw_pile", [D] * 20), lambda c: CARDS[c.exhaust_pile[0]].retain, False, True),
    "THRUMMING_HATCHET": ((), None, dmg, 11, 14),
    # Task 3's powers (Entropy+ only gains Innate: checked with its power below).
    "AUTOMATION": ((), None, lambda c: c.energy, 9, 10),
    "CALAMITY": ((), None, lambda c: c.energy, 7, 8),
    "DARK_SHACKLES": ((), None, lambda c: c.enemies[0].strength, -9, -15),
    "ETERNAL_ARMOR": ((), None, lambda c: c.pw["PlatingPower"], 9, 12),
    "FASTEN": ((), None, lambda c: c.pw["FastenPower"], 4, 6),
    "MAYHEM": ((), None, lambda c: c.energy, 8, 9),
    "NOSTALGIA": ((), None, lambda c: c.energy, 9, 10),
    "PANACHE": ((), None, lambda c: c.inst["PanachePower"], [[10, 5, 1]], [[14, 5, 1]]),
    "PANIC_BUTTON": ((), None, lambda c: (c.player_block, c.pw["NoBlockPower"]), (30, 2), (40, 2)),
    "PREP_TIME": ((), None, lambda c: c.pw["PrepTimePower"], 4, 6),
    "PROLONG": ((), lambda c: setattr(c, "player_block", 7), lambda c: (c.pw["BlockNextTurnPower"], len(c.exhaust_pile)), (7, 1), (7, 0)),
    "ROLLING_BOULDER": ((), None, lambda c: c.inst["RollingBoulderPower"], [[5]], [[10]]),
    "STRATAGEM": ((), None, lambda c: c.energy, 9, 10),
    "THE_BOMB": ((), None, lambda c: c.inst["TheBombPower"], [[3, 40]], [[3, 50]]),
    "THE_GAMBIT": ((), None, lambda c: (c.player_block, c.pw["TheGambitPower"]), (50, 1), (75, 1)),
}
assert set(COLORLESS_SPECIAL) == {
    "ANOINTED", "BEAT_DOWN", "BOLAS", "CATASTROPHE", "FISTICUFFS", "GOLD_AXE", "HAND_OF_GREED", "HIDDEN_GEM", "IMPATIENCE",
    "JACK_OF_ALL_TRADES", "JACKPOT", "MIND_BLAST", "OMNISLICE", "REND", "RESTLESSNESS", "SCRAWL", "THRUMMING_HATCHET",
    "AUTOMATION", "CALAMITY", "DARK_SHACKLES", "ETERNAL_ARMOR", "FASTEN", "MAYHEM", "NOSTALGIA", "PANACHE", "PANIC_BUTTON",
    "PREP_TIME", "PROLONG", "ROLLING_BOULDER", "STRATAGEM", "THE_BOMB", "THE_GAMBIT"}, set(COLORLESS_SPECIAL)
for cid, (hand_, setup, measure, want_b, want_u) in COLORLESS_SPECIAL.items():
    b, u = upgraded(cid, hand_, setup or (lambda c: None))
    assert (measure(b), measure(u)) == (want_b, want_u), (cid, measure(b), measure(u))
# Anointed: a random Rare from the draw pile for each free hand slot (10 - hand), straight to hand.
c = solo(["ANOINTED"] + [D] * 8); c.draw_pile = [S, RARES_[0], RARES_[1], S, RARES_[2]]; c.play_card(0)
assert sorted(x for x in c.hand if x != D) == sorted(x for x in c.hand if x in RARES_) and len([x for x in c.hand if x in RARES_]) == 2
assert len(c.draw_pile) == 3 and sum(x in RARES_ for x in c.draw_pile) == 1 and c.exhaust_pile == ["ANOINTED"]
c = solo(["ANOINTED"] + [D] * 9); c.draw_pile = [RARES_[0]]; c.play_card(0); assert len(c.hand) == 10 and not c.draw_pile
# Beat Down: 3 (4) random Attacks from the discard pile, free; Skills and Unplayable cards stay.
c = big(solo(["BEAT_DOWN"])); c.discard_pile = [S, D, "WOUND", S, S, S]; c.energy = 3; c.play_card(0, 1)
assert dmg(c) == 18 and c.energy == 0 and c.discard_pile.count(S) == 4 and "WOUND" in c.discard_pile
c = big(solo(["BEAT_DOWN"])); c.discard_pile = [S, D]; c.play_card(0, 1); assert dmg(c) == 6
# Bolas / Thrumming Hatchet come back to hand at the next turn start, and only if played last turn.
for cid, d in (("BOLAS", 3), ("THRUMMING_HATCHET", 11)):
    c = big(solo([DeckCard(cid), DeckCard(cid), D])); c.draw_pile = [D] * 40
    assert dealt(c) == d
    c.end_turn()  # one copy played; the other (in hand) is discarded unplayed
    assert c.hand.count(cid) == 1 and c.discard_pile.count(cid) == 1, (cid, c.hand, c.discard_pile)
    c.end_turn()  # not played this turn: the discarded one stays there
    assert c.hand.count(cid) == 0 and c.discard_pile.count(cid) == 2, (cid, c.hand, c.discard_pile)
c = big(solo([DeckCard("BOLAS")])); c.play_card(0, 1); c.draw_pile = c.draw_pile + [c.discard_pile.pop()]  # reshuffled away, hand full
c.hand = ["RESTLESSNESS"] * 10; c._start_player_turn()
assert len(c.hand) == 10 and c.discard_pile == ["BOLAS"] and "BOLAS" not in c.draw_pile
c = big(solo([DeckCard("BOLAS")])); c.play_card(0, 1); c.hand = []; c._start_player_turn(); assert "BOLAS" in c.hand
# Catastrophe: 2 (3) random playable draw-pile cards, free; with only Unplayable ones left it plays one of those.
c = big(solo(["CATASTROPHE"])); c.draw_pile = [S, S, "WOUND", S]; c.energy = 2; c.play_card(0, 1)
assert dmg(c) == 12 and sorted(c.draw_pile) == sorted([S, "WOUND"])
c = big(solo(["CATASTROPHE"])); c.draw_pile = ["DAZED"]; c.play_card(0, 1); assert not c.draw_pile and "DAZED" in c.discard_pile
c = big(solo(["CATASTROPHE"])); c.draw_pile = []; c.play_card(0, 1); assert dmg(c) == 0
# Fisticuffs: block equals the damage dealt, blocked and overkill included, with Dexterity and Frail.
c = big(solo(["FISTICUFFS"])); c.enemies[0].block = 5; c.play_card(0, 1)
assert c.player_block == 7 and c.enemies[0].max_hp - c.enemies[0].hp == 2
c = solo(["FISTICUFFS"], "SLIMES_WEAK"); c.enemies[0].hp = 3; c.enemies[1].hp = 100; c.play_card(0, 1); assert c.player_block == 7
c = big(solo(["FISTICUFFS"])); c.dexterity = 2; c.frail = 1; c.play_card(0, 1); assert c.player_block == 9 * 3 // 4
# Gold Axe: 1 damage per card play finished this combat (earlier turns too), not counting itself.
c = big(solo([D, D, "GOLD_AXE", "GOLD_AXE"])); c.energy = 10; c.play_card(0); c.play_card(0)
assert dealt(c) == 2 and dealt(c) == 3
c = big(solo([D, "GOLD_AXE"])); c.play_card(0); c.end_turn(); c.hand = ["GOLD_AXE"]; c.energy = 3; assert dealt(c) == 1
# Hand of Greed: gold on a kill (not a minion).
c = solo(["HAND_OF_GREED"]); c.enemies[0].hp = 20; c.play_card(0, 1); assert c.won and c.gold_gained == 20
c = solo(["HAND_OF_GREED+"]); c.enemies[0].hp = 25; c.play_card(0, 1); assert c.won and c.gold_gained == 25
c = big(solo(["HAND_OF_GREED"])); c.play_card(0, 1); assert c.gold_gained == 0
c = solo(["HAND_OF_GREED"], "SLIMES_WEAK"); c.enemies[0].defn = replace(c.enemies[0].defn, minion=True); c.enemies[0].hp = 5
c.play_card(0, 1); assert not c.enemies[0].is_alive and c.gold_gained == 0
c.fight("MAWLER_NORMAL"); assert c.gold_gained == 0
# Hidden Gem: Replay on an Attack / Skill / Power in the draw pile (Status only as a fallback), plays 1 + Replay times.
c = big(solo(["HIDDEN_GEM"])); pick = DeckCard(S); c.draw_pile = ["SLIMED", pick]; c.play_card(0)
assert c.replays == {id(pick): 2}
c.hand = [pick]; c.draw_pile = []; assert dealt(c) == 18
c = big(solo(["HIDDEN_GEM+"])); pick = DeckCard(S); c.draw_pile = [pick]; c.play_card(0); c.hand = [pick]; assert dealt(c) == 24
c = solo(["HIDDEN_GEM"]); slimed = DeckCard("SLIMED"); c.draw_pile = ["DAZED", slimed]; c.play_card(0); assert c.replays == {id(slimed): 2}
c = solo(["HIDDEN_GEM"]); c.draw_pile = ["DAZED"]; c.play_card(0); assert not c.replays
c = solo(["HIDDEN_GEM"]); c.draw_pile = []; c.play_card(0); assert not c.replays
c = big(solo(["HIDDEN_GEM"])); c.draw_pile = [DeckCard(S)]; c.play_card(0); c.pw["OneTwoPunchPower"] = 1; c.hand = [c.draw_pile[0]]
assert dealt(c) == 24  # 1 + Replay 2 + One-Two Punch's 1
# Impatience: draws only with no Attack in hand.
c = solo(["IMPATIENCE", D]); c.play_card(0); assert len(c.hand) == 3
c = solo(["IMPATIENCE", S]); c.play_card(0); assert len(c.hand) == 1
# Jack of All Trades: distinct colorless cards from the generatable pool, never itself; a full hand sends them to discard.
from sim.cards import COLORLESS_GENERATED as CG  # noqa: E402
for seed in range(60):
    c = solo(["JACK_OF_ALL_TRADES+"], seed=seed); c.play_card(0)
    assert len(set(c.hand)) == 2 and set(c.hand) <= set(CG) - {"JACK_OF_ALL_TRADES"}, c.hand
c = solo(["JACK_OF_ALL_TRADES"] + [D] * 10); c.play_card(0)
assert len(c.hand) == 10 and len(c.discard_pile) == 1 and c.discard_pile[0] in CG and c.exhaust_pile == ["JACK_OF_ALL_TRADES"]
# Jackpot: 3 random 0-cost non-X Ironclad cards (upgraded if Jackpot is).
for cid, up in (("JACKPOT", False), ("JACKPOT+", True)):
    for seed in range(20):
        c = big(solo([cid], seed=seed)); c.energy = 3; c.play_card(0, 1)
        assert len(c.hand) == 3 and all(base_id(x) in GENERATED and CARDS[base_id(x)].cost == 0 and not CARDS[x].x_cost for x in c.hand), c.hand
        assert all(is_upgraded(x) == (up and base_id(x) in UPGRADABLE) for x in c.hand), c.hand
c = big(solo(["JACKPOT"] + [D] * 9)); c.energy = 3; c.play_card(0, 1); assert len(c.hand) == 10 and len(c.discard_pile) == 3  # Jackpot + 2 overflow
c = solo(["JACKPOT"]); c.enemies[0].hp = 25; c.play_card(0, 1); assert c.won and not c.hand  # nothing is created once the fight is over
# Mind Blast: 1 per draw-pile card; Innate (tested above); upgraded costs 0.
c = big(solo(["MIND_BLAST"])); c.draw_pile = [D] * 7; c.play_card(0, 1); assert dmg(c) == 7
c = big(solo(["MIND_BLAST"])); c.draw_pile = [D] * 7; c.strength = 2; c.play_card(0, 1); assert dmg(c) == 7 + 2
assert CARDS["MIND_BLAST"].innate and CARDS["MIND_BLAST+"].cost == 0 and CARDS["MIND_BLAST+"].innate
# Omnislice: the target takes a powered hit; every other enemy takes what it took (blocked and overkill too), Unpowered.
c = big(solo(["OMNISLICE"], "SLIMES_WEAK")); c.strength = 3; c.enemies[0].vulnerable = 2
for e in c.enemies[1:]:
    e.vulnerable, e.weak = 2, 1
c.play_card(0, 1)
assert [500 - e.hp for e in c.enemies] == [16] * len(c.enemies), [500 - e.hp for e in c.enemies]
c = solo(["OMNISLICE+"], "SLIMES_WEAK"); c.enemies[0].hp, c.enemies[0].block = 3, 0
for e in c.enemies[1:]:
    e.hp = e.max_hp = 100; e.block = 0
c.play_card(0, 1)
assert all(100 - e.hp == 11 for e in c.enemies[1:]) and not c.enemies[0].is_alive  # overkill counts
c = big(solo(["OMNISLICE"], "SLIMES_WEAK")); c.enemies[0].block = 5; c.play_card(0, 1)
assert all(500 - e.hp == 8 for e in c.enemies[1:])  # blocked damage counts
# Rend: 15 + 5 (18 + 8) per non-temporary debuff, then the usual damage modifiers.
c = big(solo(["REND"])); c.enemies[0].vulnerable, c.enemies[0].weak = 2, 1; c.play_card(0, 1); assert dmg(c) == (10 + 10) * 3 // 2
c = big(solo(["REND+"])); c.enemies[0].vulnerable, c.enemies[0].weak = 2, 1; c.play_card(0, 1); assert dmg(c) == (12 + 16) * 3 // 2
c = big(solo(["REND"])); c.play_card(0, 1); assert dmg(c) == 10
# Mangle's own power is temporary and doesn't count; the negative Strength it applies is a separate debuff that does.
c = big(solo(["REND"])); c.enemies[0].mangle, c.enemies[0].strength = 5, -5; c.play_card(0, 1); assert dmg(c) == 15
c = big(solo(["REND"])); c.enemies[0].strength = 5; c.play_card(0, 1); assert dmg(c) == 10  # positive Strength is a buff
c = big(solo(["REND"])); c.enemies[0].artifact = 1; c.play_card(0, 1); assert dmg(c) == 10
# Restlessness: only when it is the only card in hand.
c = solo(["RESTLESSNESS"]); c.play_card(0); assert len(c.hand) == 2 and c.energy == 5
c = solo(["RESTLESSNESS", D]); c.play_card(0); assert len(c.hand) == 1 and c.energy == 3
# Scrawl: draw to a full hand.
c = solo(["SCRAWL", D, D]); c.draw_pile = [D] * 20; c.play_card(0); assert len(c.hand) == 10 and c.exhaust_pile == ["SCRAWL"]
c = solo(["SCRAWL"] + [D] * 9); c.draw_pile = [D] * 20; c.play_card(0); assert len(c.hand) == 10
# A Decimillipede segment is fatal only once the other segments are dead (ReattachPower.ShouldOwnerDeathTriggerFatal).
for cid, read, want in (("HAND_OF_GREED", lambda c: c.gold_gained, 20), ("FEED", lambda c: c.player_max_hp - PLAYER_MAX_HP, 3)):
    c = solo([cid], "DECIMILLIPEDE_ELITE"); c.enemies[0].hp = 5; c.play_card(0, 1)
    assert not c.enemies[0].is_alive and read(c) == 0, cid  # the others live: no gold, no max HP
    c = solo([cid], "DECIMILLIPEDE_ELITE"); c.enemies[0].hp = 5
    for e in c.enemies[1:]:
        e.hp = 0
    c.play_card(0, 1); assert read(c) == want, cid  # the last segment
# Hidden Gem skips a card that already has Replay: two gems mark two different cards, a third finds none.
a, b = DeckCard(S), DeckCard(S)
c = solo(["HIDDEN_GEM", "HIDDEN_GEM", "HIDDEN_GEM"]); c.draw_pile = [a, b]; c.energy = 3
c.play_card(0); c.play_card(0); assert c.replays == {id(a): 2, id(b): 2}
c.play_card(0); assert c.replays == {id(a): 2, id(b): 2}
print("colorless card checks ok")

# --- Colorless powers (plan task 3), from each <Name>Power.cs ---
from env import PLAYER_POWERS as PP, _power  # noqa: E402
NEW_PP = {"AutomationPower", "CalamityPower", "EntropyPower", "FastenPower", "MayhemPower", "NostalgiaPower", "PanachePower",
          "PrepTimePower", "RollingBoulderPower", "StratagemPower", "TheBombPower", "TheGambitPower", "NoBlockPower", "BlockNextTurnPower"}
assert NEW_PP <= set(PP) and "PlatingPower" in PP
# Automation (AfterCardDrawn, Instanced): every 10th card drawn gives 1 energy; each copy counts on its own.
c = solo(["AUTOMATION"]); c.draw_pile = [D] * 40; c.play_card(0); assert c.energy == 2
c.hand = []; c._draw(9); assert c.energy == 2
c.hand = []; c._draw(1); assert c.energy == 3
c.hand = []; c._draw(5); c.hand = ["AUTOMATION+"]; c.play_card(0)  # a fresh count of 10
c.hand = []; c._draw(5); assert c.energy == 4  # the first copy's 10th
c.hand = []; c._draw(5); assert c.energy == 5  # the second copy's 10th
c = solo(["AUTOMATION"]); c.draw_pile = [D] * 40; c.play_card(0); c.hand = []; c._draw(5)
c.end_turn(); assert c.energy == 3 + 1  # the hand draw counts too
# Calamity (Before/AfterCardPlayed): each Attack played adds Amount random Ironclad Attacks to hand.
c = big(solo(["CALAMITY", S, D])); c.energy = 10; c.play_card(0); c.play_card(1); assert c.hand == [S]
c.play_card(0, 1); assert len(c.hand) == 1 and c.hand[0] in GENERATED and CARDS[c.hand[0]].type == "Attack", c.hand
c = big(solo(["CALAMITY", "CALAMITY", S] + [D] * 9)); c.energy = 10; c.play_card(0); c.play_card(0); c.play_card(0, 1)
assert len(c.hand) == 10 and len(c.discard_pile) == 2 and c.discard_pile[0] in GENERATED  # Amount 2; a full hand overflows
# Dark Shackles (TemporaryStrengthPower): the target loses 9 (15) Strength until the end of its turn; Artifact negates it.
c = solo(["DARK_SHACKLES"]); e = c.enemies[0]; e.strength = 2; c.play_card(0, 1)
assert e.strength == -7 and e.pw["DarkShacklesPower"] == 9 and c.exhaust_pile == ["DARK_SHACKLES"]
hp = c.player_hp; c.end_turn()  # Mawler's Claw 4x2 at -7 Strength deals 0
assert c.player_hp == hp and e.strength == 2 and "DarkShacklesPower" not in e.pw
c = solo(["DARK_SHACKLES"]); c.enemies[0].artifact = 1; c.play_card(0, 1); assert c.enemies[0].strength == 0 and not c.enemies[0].pw
# Entropy (AfterPlayerTurnStart): after the hand draw, transform Amount hand cards into a random card of the card's own pool
# (not itself); statuses into another status. The player picks it (a "hand" prompt at the turn start, see the prompt checks).
STATUSES = {"BECKON", "BURN", "DAZED", "DEBRIS", "INFECTION", "WITHER", "SLIMED", "TOXIC", "VOID", "WOUND"}
for seed in range(20):
    for top, pool in ((S, set(GENERATED)), ("FINESSE", set(CG) - {"FINESSE"}), ("WOUND", STATUSES - {"WOUND"})):
        c = solo(["ENTROPY"], seed=seed); c.play_card(0); c.draw_pile = [DeckCard(top) for _ in range(10)]; c.hand = []
        c._start_player_turn(); c.choose_card(3)
        new = [x for x in c.hand if x != top]
        assert len(c.hand) == 5 and new == [c.hand[3]] and new[0] in pool and not isinstance(new[0], DeckCard), (top, c.hand)
c = solo(["ENTROPY", "ENTROPY"]); c.energy = 3; c.play_card(0); c.play_card(0); c.draw_pile = [S] * 10; c.hand = []
c._start_player_turn(); c.choose_card(0)
assert c.hand[0] != S and sum(x != S for x in c.hand) == 2 and c.pending_choice is None  # Amount 2: one prompt, the 2nd at random
c = solo(["ENTROPY"]); c.play_card(0); c.draw_pile = [S]; c.hand = []; c._start_player_turn()
assert len(c.hand) == 1 and c.hand[0] != S  # fewer cards than Amount: all of them
assert CARDS["ENTROPY+"].innate and not CARDS["ENTROPY"].innate
# Eternal Armor: the player's Plating 9 (12): block at the end of the turn.
c = solo(["ETERNAL_ARMOR"]); c.play_card(0); assert eot(c).player_block == 9
# Fasten (ModifyBlockAdditive): +4 (6) to Defend-tagged cards' block, before Frail.
c = solo(["FASTEN", D, "ULTIMATE_DEFEND", "SHRUG_IT_OFF", D]); c.energy = 10; c.play_card(0)
c.play_card(0); assert c.player_block == 9
c.play_card(0); assert c.player_block == 9 + 15
c.play_card(0); assert c.player_block == 9 + 15 + 8  # not a Defend
c.frail = 1; c.play_card(0); assert c.player_block == 32 + (5 + 4) * 3 // 4
assert CARDS[D].defend and CARDS["ULTIMATE_DEFEND"].defend and not CARDS["SHRUG_IT_OFF"].defend
# Mayhem (AfterAutoPrePlayPhaseEntered): plays the top draw-pile card for free once the turn has started.
c = big(solo(["MAYHEM"])); c.play_card(0); c.draw_pile = [S] + [D] * 5; c.hand = []; c.end_turn()
assert dmg(c) == 6 and c.discard_pile == [S] and c.hand == [D] * 5 and c.energy == 3 and c.pending_choice is None
# Prep Time's Vigor (AfterSideTurnStart) is there before Mayhem's autoplay.
c = big(solo(["MAYHEM", "PREP_TIME"])); c.energy = 3; c.play_card(0); c.play_card(0); c.draw_pile = [S] + [D] * 5
c.hand = []; c.end_turn(); assert dmg(c) == 6 + 4 and "VigorPower" not in c.pw
# Prep Time: Vigor 4 (6) at the start of every turn; unspent Vigor stacks.
c = big(solo(["PREP_TIME"])); c.play_card(0); c.end_turn(); assert c.pw["VigorPower"] == 4
c.hand = []; c.end_turn(); assert c.pw["VigorPower"] == 8
# Nostalgia (ModifyCardPlayResultPile): the first Attack or Skill played each turn goes on top of the draw pile, not the discard.
c = big(solo(["NOSTALGIA", S, D, S])); c.energy = 10; c.play_card(0)  # a Power doesn't count
c.play_card(0, 1); assert c.draw_pile[-1] == S and c.discard_pile == []
c.play_card(0); c.play_card(0, 1); assert c.discard_pile == [D, S]
c.hand = []; c.end_turn(); assert c.hand[0] == S  # drawn first at the next turn start
c.hand = [D, S]; c.energy = 3; c.play_card(0); assert c.draw_pile[-1] == D  # a new turn
# An exhausted first card still counts as the turn's first play; two Nostalgias send the first two.
c = big(solo(["NOSTALGIA", "SHOCKWAVE", S])); c.energy = 10; c.play_card(0); c.play_card(0)
c.play_card(0, 1); assert c.exhaust_pile == ["SHOCKWAVE"] and c.discard_pile == [S]
c = big(solo(["NOSTALGIA", "NOSTALGIA", S, D, S])); c.energy = 10; c.play_card(0); c.play_card(0)
c.play_card(0, 1); c.play_card(0); c.play_card(0, 1); assert c.draw_pile[-2:] == [S, D] and c.discard_pile == [S]
# Panache (AfterCardPlayed, Instanced): every 5th card played in a turn after it deals 10 (14) to every enemy; resets at turn end.
c = big(solo(["PANACHE"] + [D] * 9, "SLIMES_WEAK")); c.energy = 10; c.play_card(0)
for _ in range(4):
    c.play_card(0)
assert all(e.hp == 500 for e in c.enemies)
c.play_card(0); assert all(e.hp == 490 for e in c.enemies)
for _ in range(4):
    c.play_card(0)
c.end_turn(); c.hand = [D]; c.energy = 3; c.play_card(0); assert all(e.hp == 490 for e in c.enemies)  # the count reset
c = big(solo(["PANACHE", "PANACHE+", D, D, D, D])); c.energy = 10; c.play_card(0); c.play_card(0)  # the 2nd counts for the 1st
for _ in range(4):
    c.play_card(0)
assert dmg(c) == 10 and c.inst["PanachePower"] == [[10, 5, 1], [14, 1, 1]]
# Panic Button: 30 (40) block, then no block from cards for the rest of this turn and the next (NoBlockPower 2, -1 per enemy
# turn); Unpowered block (Plating) still comes.
c = solo(["PANIC_BUTTON", D]); c.energy = 10; c.play_card(0); c.play_card(0); assert c.player_block == 30
c.pw["PlatingPower"] = 3; eot(c); assert c.player_block == 33
c = solo(["PANIC_BUTTON"]); c.play_card(0); c.end_turn(); assert c.pw["NoBlockPower"] == 1
c.hand, c.energy = [D], 3; c.play_card(0); assert c.player_block == 0
c.end_turn(); assert "NoBlockPower" not in c.pw; c.hand, c.energy = [D], 3; c.play_card(0); assert c.player_block == 5
# Prolong (BlockNextTurnPower.AfterBlockCleared): next turn, after block clears, gain this turn's block (Unpowered).
c = solo(["PROLONG"]); c.player_block = 12; c.play_card(0); assert c.pw["BlockNextTurnPower"] == 12 and c.exhaust_pile == ["PROLONG"]
c.frail = 3; c._run_enemy_turn = lambda: None; c.end_turn(); c.round += 1; c._start_player_turn()
assert c.player_block == 12 and "BlockNextTurnPower" not in c.pw
c = solo(["PROLONG+"]); c.play_card(0); assert "BlockNextTurnPower" not in c.pw and c.discard_pile == ["PROLONG+"]  # no block: no power
# Rolling Boulder (AfterPlayerTurnStart, Instanced): 5 (10) to every enemy each turn start, then +5; each copy grows on its own.
c = big(solo(["ROLLING_BOULDER", "ROLLING_BOULDER+"], "SLIMES_WEAK")); c.energy = 10; c.play_card(0); c.play_card(0)
c.strength = 5; c.end_turn(); assert all(e.hp == 500 - 15 for e in c.enemies)  # Unpowered: no Strength
c.end_turn(); assert all(e.hp == 500 - 15 - 25 for e in c.enemies) and c.inst["RollingBoulderPower"] == [[15], [20]]
# Stratagem (AfterShuffle): after the discard pile is shuffled in, a draw-pile card goes to hand. ponytail check: picked at
# random, since the shuffle fires inside a draw the sim can't pause.
c = solo(["STRATAGEM"]); c.play_card(0); c.draw_pile, c.discard_pile, c.hand = [], [S, S, D], []
c._draw(1); assert len(c.hand) == 2 and len(c.draw_pile) == 1
c.hand, c.draw_pile, c.discard_pile = [D] * 9, [], [S, B]; c._draw(1)
assert len(c.hand) == 10 and len(c.draw_pile) == 1  # the hand filled up during the shuffle: no draw
# The Bomb (BeforeSideTurnEnd, Instanced): 3 turns, then 40 (50) Unpowered to every enemy at the end of the 3rd; each counts down alone.
c = big(solo(["THE_BOMB"], "SLIMES_WEAK")); c.energy = 10; c.strength = 5; c.play_card(0); c.end_turn()
c.hand, c.energy = ["THE_BOMB+"], 10; c.play_card(0); c.end_turn(); assert all(e.hp == 500 for e in c.enemies)
assert c.inst["TheBombPower"] == [[1, 40], [2, 50]] and _power(c.combat_dict()["player"], "TheBombPower") == 1
c.end_turn(); assert all(e.hp == 460 for e in c.enemies) and c.inst["TheBombPower"] == [[1, 50]]
c.end_turn(); assert all(e.hp == 410 for e in c.enemies) and not c.inst["TheBombPower"]
# The Gambit (AfterDamageReceived): 50 (75) block; an unblocked powered attack kills you. Lizard Tail still saves you.
c = solo(["THE_GAMBIT"]); c.play_card(0); hurt(c, 49); assert c.in_combat and c.player_hp == 80
hurt(c, 2); assert c.won is False and c.player_hp == 0
c = solo(["THE_GAMBIT"]); c.play_card(0); c.player_block = 0; hurt(c, 3, dealer=False); assert c.in_combat and c.player_hp == 77
c = solo(["THE_GAMBIT"]); c.relics = {"LIZARD_TAIL"}; c.play_card(0); c.player_block = 0
hurt(c, 3); assert c.in_combat and c.player_hp == 40 and "TheGambitPower" not in c.pw
hurt(c, 3); assert c.in_combat and c.player_hp == 37
c = solo(["THE_GAMBIT", "THE_GAMBIT"]); c.play_card(0); c.play_card(0)  # a second copy stacks the Amount (seen live)
assert c.pw["TheGambitPower"] == 2 and _power(c.combat_dict()["player"], "TheGambitPower") == 2
print("colorless power checks ok")

# --- Colorless prompts (plan task 4), from each <Card>.cs's CardSelectCmd call ---
# Discovery (FromChooseACardScreen, canSkip): 3 distinct Ironclad cards (GetDistinctForCombat: CanBeGeneratedInCombat,
# not Basic); the pick goes to hand, free this turn. Discovery exhausts; Discovery+ doesn't.
c = solo(["DISCOVERY", D]); c.play_card(0); ch = c.pending_choice
assert ch["kind"] == "generated" and ch["source"] == "DISCOVERY" and len(set(ch["options"])) == 3 and set(ch["options"]) <= set(GENERATED)
assert c.combat_dict()["choice"] == ch and c.energy == 2 and c.choose_card(0)["error"] == c.choose_generated(3)["error"] == "invalid_choice"
pick = ch["options"][1]
assert c.choose_generated(1)["ok"] and c.pending_choice is None and c.hand == [D, pick] and c.cost(c.hand[1]) == 0  # the copy in hand is free
assert c.exhaust_pile == ["DISCOVERY"] and c.choice_log == [("DISCOVERY", pick, tuple(ch["options"]))]
c = solo(["DISCOVERY+"]); c.play_card(0); assert c.choose_skip()["ok"] and c.pending_choice is None
assert c.hand == [] and c.discard_pile == ["DISCOVERY+"] and not c.exhaust_pile  # the skip adds nothing
assert len({tuple(solo(["DISCOVERY"], seed=s).play_card(0)["choice"]["options"]) for s in range(10)}) > 1
# Purity (FromHand, min 0, max 3 / 5): pick hand cards one at a time, then done; the picks exhaust once the selection ends.
c = solo(["PURITY", "WOUND", S, D, "WOUND", B]); c.play_card(0)
assert c.pending_choice["kind"] == "hand_multi" and c.pending_choice["source"] == "PURITY"
c.choose_card(0); c.choose_card(2); assert c.pending_choice and not c.exhaust_pile and c.hand == [S, D, B]
assert c.choose_card(0)["ok"] and c.pending_choice is None  # the 3rd pick ends it
assert c.exhaust_pile == ["WOUND", "WOUND", S, "PURITY"] and c.hand == [D, B]
c = solo(["PURITY", "WOUND", S]); c.play_card(0); c.choose_card(0)
assert c.choose_done()["ok"] and c.pending_choice is None and c.exhaust_pile == ["WOUND", "PURITY"] and c.hand == [S]
c = solo(["PURITY", "WOUND"]); c.play_card(0); assert c.pending_choice  # min 0: one card still asks
assert c.choose_done()["ok"] and c.hand == ["WOUND"] and c.exhaust_pile == ["PURITY"]
c = solo(["PURITY", "WOUND", "WOUND"]); c.play_card(0); c.choose_card(0); c.choose_card(0); assert c.pending_choice is None  # hand used up
c = solo(["PURITY"]); c.play_card(0); assert c.pending_choice is None and c.exhaust_pile == ["PURITY"]
c = solo(["PURITY+"] + ["WOUND"] * 7); c.play_card(0)
for _ in range(5):
    c.choose_card(0)
assert c.pending_choice is None and c.exhaust_pile.count("WOUND") == 5 and len(c.hand) == 2
assert solo(["STRIKE_IRONCLAD"]).choose_done()["error"] == "invalid_choice"
# Secret Technique / Secret Weapon (FromCombatPile on the draw pile, a Skill / an Attack) to hand. Upgraded: no Exhaust.
c = solo(["SECRET_TECHNIQUE"]); c.draw_pile = [S, D, "SHRUG_IT_OFF", B]; c.play_card(0)
assert c.pending_choice == {"kind": "draw", "source": "SECRET_TECHNIQUE", "options": [D, "SHRUG_IT_OFF"]}
assert c.choose_draw(S)["error"] == "invalid_choice" and c.choose_card(0)["error"] == "invalid_choice"
assert c.choose_draw("SHRUG_IT_OFF")["ok"] and c.hand == ["SHRUG_IT_OFF"] and c.draw_pile == [S, D, B] and c.exhaust_pile == ["SECRET_TECHNIQUE"]
c = solo(["SECRET_TECHNIQUE+"]); c.draw_pile = [S, B]; c.play_card(0)  # no Skill: nothing, no pause
assert c.pending_choice is None and c.hand == [] and c.draw_pile == [S, B] and c.discard_pile == ["SECRET_TECHNIQUE+"]
c = solo(["SECRET_TECHNIQUE"]); c.draw_pile = [S, D]; c.play_card(0); assert c.pending_choice is None and c.hand == [D]  # one: no prompt
c = solo(["SECRET_WEAPON"]); c.draw_pile = ["STRIKE_IRONCLAD+", D, S]; c.play_card(0)
assert c.pending_choice["options"] == ["STRIKE_IRONCLAD+", S]
c.choose_draw(S); assert c.hand == [S] and c.draw_pile == ["STRIKE_IRONCLAD+", D]  # a plain copy before the upgraded one
c = solo(["SECRET_WEAPON"]); c.draw_pile = ["STRIKE_IRONCLAD+", D, B]; c.play_card(0); c.choose_draw(S)
assert c.hand == ["STRIKE_IRONCLAD+"] and c.draw_pile == [D, B]
# Seeker Strike: 9 (12) damage, then 3 random draw-pile cards (StableShuffle, Take 3); one of those to hand.
seen = set()
for seed in range(10):
    c = big(solo(["SEEKER_STRIKE"], seed=seed)); pile = [DeckCard(x) for x in (S, D, B, "ANGER", "SHRUG_IT_OFF")]; c.draw_pile = list(pile)
    c.play_card(0, 1); ch = c.pending_choice
    assert dmg(c) == 9 and ch["kind"] == "draw" and ch["source"] == "SEEKER_STRIKE" and len(set(ch["options"])) == 3
    seen.add(tuple(ch["options"]))
    other = next(x for x in pile if x not in ch["options"])
    assert c.choose_draw(other)["error"] == "invalid_choice"
    pick = ch["options"][seed % 3]
    assert c.choose_draw(pick)["ok"] and c.hand == [pick] and isinstance(c.hand[0], DeckCard) and len(c.draw_pile) == 4 and pick not in c.draw_pile
assert len(seen) > 1
c = big(solo(["SEEKER_STRIKE+"])); c.draw_pile = [D]; c.play_card(0, 1); assert dmg(c) == 12 and c.pending_choice is None and c.hand == [D]
c = solo(["SEEKER_STRIKE"]); c.draw_pile = [S, D]; c.enemies[0].hp = 1; c.play_card(0, 1); assert not c.in_combat and c.pending_choice is None
# Thinking Ahead: draw 2, then a hand card goes on top of the draw pile. Upgraded: no Exhaust.
c = solo(["THINKING_AHEAD", "WOUND"]); c.draw_pile = [S, D, B]; c.play_card(0)
assert c.pending_choice == {"kind": "hand", "source": "THINKING_AHEAD"} and c.hand == ["WOUND", B, D]
c.choose_card(0); assert c.draw_pile == [S, "WOUND"] and c.hand == [B, D] and c.exhaust_pile == ["THINKING_AHEAD"]
c = solo(["THINKING_AHEAD+"]); c.draw_pile = [S]; c.play_card(0)
assert c.pending_choice is None and c.draw_pile == [S] and c.hand == [] and c.discard_pile == ["THINKING_AHEAD+"]
# Entropy (AfterPlayerTurnStart): the turn start stops at the prompt; the rest of it (Mayhem here) runs after the answer.
c = big(solo(["ENTROPY"])); c.play_card(0); c.pw["MayhemPower"] = 1; c.draw_pile = [D] + [S] * 5; c.hand = []; c.end_turn()
assert c.pending_choice == {"kind": "hand", "source": "ENTROPY"} and c.is_play_phase and c.hand == [S] * 5 and c.draw_pile == [D]
assert c.play_card(0, 1)["error"] == c.end_turn()["error"] == "choice_pending"
assert c.choose_card(4)["ok"] and c.pending_choice is None and c.hand[:4] == [S] * 4 and c.hand[4] != S
assert c.draw_pile == [] and c.discard_pile == [D] and c.choice_log == [("ENTROPY", S, (S,) * 5)]  # Mayhem played Defend
# Review focus 1: Havoc and Mayhem autoplay each prompt card (an autoplay can't pause: picks are random).
PROMPTS = ("DISCOVERY", "PURITY", "SECRET_TECHNIQUE", "SECRET_WEAPON", "SEEKER_STRIKE", "THINKING_AHEAD", "ENTROPY", "STRATAGEM")
for seed in range(200):
    for cid in PROMPTS + tuple(x + "+" for x in PROMPTS):
        c = big(solo(["HAVOC", S, D, "WOUND"], seed=seed)); c.draw_pile = [S, D, B, "SHRUG_IT_OFF", cid]
        assert c.play_card(0)["ok"] and c.pending_choice is None and c.in_combat, (seed, cid)
        assert cid not in c.draw_pile, (seed, cid, "prompt card not autoplayed")
        c = big(solo(["MAYHEM"], seed=seed)); c.play_card(0); c.hand = [S, "WOUND"]; c.draw_pile = [S, D, B, "SHRUG_IT_OFF", cid] + [D] * 5
        assert c.end_turn()["ok"] and c.pending_choice is None and c.in_combat and c.is_play_phase, (seed, cid)
print("colorless prompt checks ok")
print("lava lamp engine checks ok")

# --- plan 2b task 2: potion powers and Fairy in a Bottle ----------------------------------------------------------
from .cards import DeckCard  # noqa: E402,F811


def tpot(pid, hand=(), enc="MAWLER_NORMAL", seed=10, **kw):
    c = big(solo(list(hand), enc, seed), 9999)
    c.potions = [pid, None, None]
    for k, v in kw.items():
        setattr(c, k, v)
    return c


# Clarity: draw 1 now, then each of the next 3 hand draws is 1 bigger (the power ticks after the draw).
c = big(rc(deck=[D] * 40), 9999)
c.potions = ["CLARITY", None, None]
n = len(c.hand)
assert c.use_potion(0)["ok"] and len(c.hand) == n + 1 and c.pw["ClarityPower"] == 3
sizes = []
for _ in range(4):
    c.player_block = 99
    c.end_turn()
    sizes.append(len(c.hand))
assert sizes == [6, 6, 6, 5] and "ClarityPower" not in c.pw, sizes
# Duplicator: the next card (any type) plays twice, then it's gone; unused it goes at the end of the turn.
c = tpot("DUPLICATOR", [S, S])
h = c.enemies[0].hp
c.use_potion(0)
c.play_card(0, 1)
assert h - c.enemies[0].hp == 12 and "DuplicationPower" not in c.pw
c.play_card(0, 1)
assert h - c.enemies[0].hp == 18
c = tpot("DUPLICATOR", [S])
c.use_potion(0)
eot(c)
assert "DuplicationPower" not in c.pw
c = tpot("DUPLICATOR", ["DEFEND_IRONCLAD"])
c.use_potion(0)
c.play_card(0)
assert c.player_block == 10
# Review focus 4: Duplicator on prompt and X-cost cards, 200 seeded fights each. The extra play prompts again (_run_plays
# with _pausable, like One-Two Punch: the game replays OnPlay with a real choice context). A Headbutt whose discard pile is
# down to one card has nothing to choose, so it doesn't ask.
for seed in range(200):
    for cid, discard, prompts in (("HEADBUTT", [S, D], ["discard"]), ("HEADBUTT", [S, D, B], ["discard", "discard"]),
                                  ("PURITY", [S, D], ["hand_multi"] * 2), ("DISCOVERY", [S, D], ["generated"] * 2),
                                  ("WHIRLWIND", [S, D], [])):
        c = tpot("DUPLICATOR", [cid, S, D, "WOUND"], seed=seed)
        c.draw_pile, c.discard_pile = [D, S, B, S], list(discard)
        c.use_potion(0)
        h, hand = c.enemies[0].hp, len(c.hand)
        assert c.play_card(0, 1)["ok"], (seed, cid)
        kinds = []
        for _ in range(6):
            ch = c.pending_choice
            if not ch:
                break
            kinds.append(ch["kind"])
            r = c.choose_done() if ch["kind"] == "hand_multi" else c.choose_generated(0) if ch["kind"] == "generated" \
                else c.choose_discard(c.discard_pile[0]) if ch["kind"] == "discard" else c.choose_card(0)
            assert r.get("ok"), (seed, cid, ch, r)
        assert kinds == prompts, (seed, cid, kinds)
        assert c.pending_choice is None and c.in_combat and c.is_play_phase and "DuplicationPower" not in c.pw, (seed, cid)
        if cid == "WHIRLWIND":  # X = 3 energy, spent once: 3 hits of 5, twice
            assert h - c.enemies[0].hp == 30 and c.energy == 0, (seed, h - c.enemies[0].hp, c.energy)
        elif cid == "DISCOVERY":  # two cards added (the Discovery itself leaves the hand)
            assert len(c.hand) == hand - 1 + 2, (seed, len(c.hand))
        elif cid == "HEADBUTT":
            assert h - c.enemies[0].hp == 18 and len(c.draw_pile) == 4 + 2, (seed, len(c.draw_pile))  # 9 twice; two discards moved
        assert c.end_turn()["ok"] and c.in_combat, (seed, cid)
# Powdered Demise: Unblockable, Unpowered at the end of each of the enemy's turns; never decrements; stacks.
c = tpot("POWDERED_DEMISE", [])
e, h = c.enemies[0], c.enemies[0].hp
c.potions = ["POWDERED_DEMISE", "POWDERED_DEMISE", None]
c.use_potion(0, 1)
assert e.pw["DemisePower"] == 9
c.end_turn()
assert h - e.hp == 9
c.use_potion(1, 1)
assert e.pw["DemisePower"] == 18
c.end_turn()
assert h - e.hp == 27 and e.pw["DemisePower"] == 18
e.pw["DemisePower"], e.hp = 5, 3  # a lethal tick ends the fight
c.end_turn()
assert c.won and not c.in_combat
c = tpot("POWDERED_DEMISE", [])
c.enemies[0].block = 40
c._damage_enemy(c.enemies[0], 9, unblockable=True)
assert c.enemies[0].block == 40 and c.enemies[0].hp == 9999 - 9
# Radiant Tincture: 1 energy now, then +1 after each of the next 3 energy resets.
c = tpot("RADIANT_TINCTURE", [])
c.use_potion(0)
assert c.energy == 4 and c.pw["RadiancePower"] == 3
en = []
for _ in range(4):
    c.player_block = 99
    c.end_turn()
    en.append(c.energy)
assert en == [4, 4, 4, 3] and "RadiancePower" not in c.pw, en
# Regen Potion: heal at the end of the player's turn, then decrement.
c = tpot("REGEN_POTION", [], player_hp=50)
c.use_potion(0)
assert c.pw["RegenPower"] == 5
eot(c)
assert c.player_hp == 55 and c.pw["RegenPower"] == 4
c.player_hp = c.player_max_hp - 2
c.is_play_phase = True
eot(c)
assert c.player_hp == c.player_max_hp
# Gigantification: the next Attack's powered damage x3 on every hit, then the power is spent.
c = tpot("GIGANTIFICATION_POTION", ["TWIN_STRIKE", S, D])
h = c.enemies[0].hp
c.use_potion(0)
c.play_card(0, 1)
assert h - c.enemies[0].hp == 30 and "GigantificationPower" not in c.pw
c.play_card(0, 1)
assert h - c.enemies[0].hp == 36
c = tpot("GIGANTIFICATION_POTION", [D, S], strength=2)
h = c.enemies[0].hp
c.use_potion(0)
c.play_card(0)  # a Skill leaves it
assert c.pw["GigantificationPower"] == 1
c.play_card(0, 1)
assert h - c.enemies[0].hp == 24
# Lucky Tonic (Buffer): the next HP loss above 0 becomes 0, after other reductions; a fully blocked hit leaves it.
c = tpot("LUCKY_TONIC", [])
c.use_potion(0)
c.player_block = 20
hurt(c, 5)
assert c.pw["BufferPower"] == 1 and c.player_block == 15 and c.player_hp == 80
c.player_block = 0
hurt(c, 5)
assert "BufferPower" not in c.pw and c.player_hp == 80
hurt(c, 5)
assert c.player_hp == 75
c = rc("TUNGSTEN_ROD")
c.pw["BufferPower"] = 1
c._lose_hp(1)  # Tungsten takes it to 0 first: Buffer is kept
assert c.pw["BufferPower"] == 1 and c.player_hp == 80
c = tpot("LUCKY_TONIC", ["OFFERING"])  # self-inflicted HP loss too
c.use_potion(0)
c.play_card(0)
assert c.player_hp == 80 and "BufferPower" not in c.pw
# Mazaleth's Gift: Ritual 1 -> +1 Strength at the end of each player turn.
c = tpot("MAZALETHS_GIFT", [])
c.use_potion(0)
assert c.strength == 0
eot(c)
assert c.strength == 1
c.is_play_phase = True
eot(c)
assert c.strength == 2
# Shackling Potion: every hittable enemy loses 7 Strength this turn; Artifact stops it.
c = tpot("SHACKLING_POTION", [], enc="SLIMES_WEAK")
c.enemies[1].artifact = 1
st = [e.strength for e in c.enemies]
c.use_potion(0)
assert [e.strength for e in c.enemies] == [st[0] - 7, st[1], st[2] - 7] and c.enemies[1].artifact == 0
c.end_turn()
assert [e.strength for e in c.enemies] == st
# Beetle Juice: the enemy's powered attacks x0.7 for 4 of its turns.
c = tpot("BEETLE_JUICE", [])
e = c.enemies[0]
full = c.monster_hit_damage(e, 20)
c.use_potion(0, 1)
assert e.pw["ShrinkPower"] == 4 and c.monster_hit_damage(e, 20) == 14 and full == 20
assert c.monster_hit_damage(e, 10) == 7 and c.monster_hit_damage(e, 6) == 4
for left in (3, 2, 1):
    c.player_block = 99
    c.end_turn()
    assert e.pw["ShrinkPower"] == left
c.player_block = 99
c.end_turn()
c.vulnerable = 0  # the Mawler hit us meanwhile
assert "ShrinkPower" not in e.pw and c.monster_hit_damage(e, 20) == 20
c = tpot("BEETLE_JUICE", [])
c.enemies[0].artifact = 1
c.use_potion(0, 1)
assert "ShrinkPower" not in c.enemies[0].pw
# The player's own Shrink is unchanged.
assert player_attack_damage(20, False, True) == 14
# Fairy in a Bottle: lethal damage heals 30% of max HP, empties its slot; Lizard Tail stays unused.
c = rc("LIZARD_TAIL", hp=5)
c.potions = [None, "FAIRY_IN_A_BOTTLE", None]
hurt(c, 50)
assert c.in_combat and c.player_hp == 24 and c.potions == [None, None, None] and not c.relic_state.get("lizard_used")
c.player_hp = 3
hurt(c, 50)  # no Fairy left: Lizard Tail now
assert c.in_combat and c.player_hp == 40 and c.relic_state["lizard_used"] == 1
c = rc(hp=5)
c.potions = ["FAIRY_IN_A_BOTTLE", None, None]
c.player_max_hp = 3
hurt(c, 50)
assert c.player_hp == 1  # max(0.9, 1)
c = rc(hp=5)
c.potions = ["BLOCK_POTION", "FAIRY_IN_A_BOTTLE", None]
hurt(c, 50)
assert c.in_combat and c.potions == ["BLOCK_POTION", None, None]
c = rc(hp=5)  # no Fairy: dead
hurt(c, 50)
assert not c.in_combat and c.won is False
# Self-inflicted HP loss too (Offering at 6 HP; an end-of-turn loss like Beckon's, which the sim lacks), and the fight goes on.
c = tpot("FAIRY_IN_A_BOTTLE", ["OFFERING"], player_hp=6)
c.play_card(0)
assert c.in_combat and c.player_hp == 24 and c.potions[0] is None
for status, dmg in (("TOXIC", 5), ("INFECTION", 3)):  # a real end-of-turn self-damage case: the status hits at DoTurnEnd
    c = tpot("FAIRY_IN_A_BOTTLE", [status], player_hp=2)
    c.player_block = 0
    eot(c)
    assert c.in_combat and c.potions[0] is None and c.player_hp == 24 and c.hp_loss_events == 1, (status, c.player_hp)
    c = tpot("FAIRY_IN_A_BOTTLE", [status], player_hp=dmg)  # exactly lethal; the real turn change goes on
    c.player_block = 0
    assert c.end_turn()["ok"] and c.in_combat and c.potions[0] is None and c.round == 2 and c.is_play_phase, status
# AfterPotionUsed runs for Fairy (Belt Buckle: the last potion gone gives Dexterity).
c = rc("BELT_BUCKLE", hp=5)
c.potions = ["FAIRY_IN_A_BOTTLE", None, None]
c._buckle(False)  # the fight started potionless (Dexterity on); with a potion it's off
assert c.dexterity == 0
c._lose_hp(9)
assert c.in_combat and c.dexterity == 2
# Fairy is never used by hand.
c = tpot("FAIRY_IN_A_BOTTLE", [])
assert c.use_potion(0)["error"] == "invalid_potion" and c.potions[0] == "FAIRY_IN_A_BOTTLE"
from env import MAX_ENEMIES, POTION_ACTION  # noqa: E402
senv = STS2CombatEnv(encounter="NIBBITS_WEAK", client=SimClient(seed=0), heal=False, episodes_per_restart=10**9)
senv.potions = ["FAIRY_IN_A_BOTTLE", "BLOCK_POTION", None]
senv.reset(seed=0)
m = senv.action_masks()
assert not m[POTION_ACTION:POTION_ACTION + MAX_ENEMIES].any() and m[POTION_ACTION + MAX_ENEMIES]  # slot 0 (Fairy) never, slot 1 (Block) yes
_, _, _, _, info = senv.step(POTION_ACTION)  # even forced, the exec path refuses it
assert senv.client._combat.potions[0] == "FAIRY_IN_A_BOTTLE"
# Soldier's Stew: every Strike in hand, draw, discard and exhaust piles gets Replay 1.
c = tpot("SOLDIERS_STEW", [DeckCard(S), DeckCard(D), DeckCard("TWIN_STRIKE")])
c.draw_pile, c.discard_pile, c.exhaust_pile = [DeckCard(S), DeckCard(D)], [DeckCard(S)], [DeckCard(S)]
c.use_potion(0)
assert sorted(c.replays.values()) == [1] * 5, c.replays  # 4 Strikes + Twin Strike
h = c.enemies[0].hp
c.play_card(0, 1)
assert h - c.enemies[0].hp == 12
c.play_card(1, 1)  # Twin Strike (a Strike too): 2 hits, twice
assert h - c.enemies[0].hp == 12 + 20
c.play_card(0)  # Defend: no replay
assert c.player_block == 5
c = tpot("SOLDIERS_STEW", [DeckCard(S)])
c.draw_pile = [DeckCard(S), DeckCard(D)]
c.use_potion(0)
c.hand = [c.draw_pile.pop(0)]  # a Strike that was in the draw pile, drawn later: still replays
h = c.enemies[0].hp
c.play_card(0, 1)
assert h - c.enemies[0].hp == 12
c = tpot("SOLDIERS_STEW", [S, D])  # a plain (generated) Strike doesn't share its Replay with later ones
c.use_potion(0)
c.hand.append(S)
h = c.enemies[0].hp
c.play_card(0, 1)
c.play_card(1, 1)
assert h - c.enemies[0].hp == 12 + 6

# validate.load rebuilds every card object, so a Bolas played on an earlier step must still come back next turn.
from collections import defaultdict  # noqa: E402
from .validate import load  # noqa: E402
c = SimCombat(rng=random.Random(1))
c.fight("NIBBITS_WEAK", ["BOLAS"] + ["DEFEND_IRONCLAD"] * 9)
if "BOLAS" not in c.hand:
    c.hand.append(c.draw_pile.pop(c.draw_pile.index("BOLAS")))
c.play_card(c.hand.index("BOLAS"), 1)
again = load(c.combat_dict(), defaultdict(list), prev=c)
again.end_turn()
assert "BOLAS" in again.hand, again.hand
assert c.combat_plays == again.combat_plays == 1  # Gold Axe's count (CardPlaysFinished this fight) carries over too
d = c.combat_dict()  # Hidden Gem's Replay comes from /combat's per-card count (the game's pick is random)
d["player"]["drawPile"][0]["replay"] = 2  # top first: the sim's last draw-pile card
again = load(d, defaultdict(list))
assert list(again.replays.values()) == [2] and id(again.draw_pile[-1]) in again.replays
d["player"]["powers"] = [{"name": "VigorPower", "amount": 4}]  # Prep Time's Vigor is a RELIC_POWERS entry, not PLAYER_POWERS
assert load(d, defaultdict(list)).pw.get("VigorPower") == 4
d["player"]["powers"] = [{"name": "RollingBoulderPower", "amount": 10}]  # an INSTANCED power prev never saw
assert load(d, defaultdict(list), prev=c).inst["RollingBoulderPower"] == [[10]]
# A Slumbering Beetle woken by a hit keeps its Plating until its STUNNED move (Stun(WakeUpMove)), as seen live.
c = solo(["BLUDGEON"], encounter="SLUMBERING_BEETLE_NORMAL")
c.energy, b = 9, c.enemies[2]
b.pw["SlumberPower"], b.block = 1, 0
c.play_card(0, 3)
assert b.move == "STUNNED" and b.pw.get("PlatingPower") == 15 and "SlumberPower" not in b.pw, (b.move, b.pw)
c.end_turn()
assert "PlatingPower" not in b.pw and b.block == 0 and b.move == "ROLL_OUT_MOVE", (b.move, b.pw, b.block)
c.attack_plays = 2  # a carried count gone wrong after a random step: /combat's per-turn counters win (Stomp's cost)
d = c.combat_dict()
d["relicCounters"] = {"attacks": 1, "skills": 3}
again = load(d, defaultdict(list), prev=c)
assert (again.attack_plays, again.skill_plays) == (1, 3)
# Shackling Potion live: the game reports ShacklingPotionPower (Strength already -7); the sim keeps it as DarkShacklesPower so
# the Strength comes back at the end of the enemy's turn.
c = solo([], "SLIMES_WEAK")
d = c.combat_dict()
base = [e.strength for e in c.enemies]
for x in d["enemies"]:
    x["powers"] = [{"name": "StrengthPower", "amount": -7}, {"name": "ShacklingPotionPower", "amount": 7}]
again = load(d, defaultdict(list), prev=c)
assert all(e.pw.get("DarkShacklesPower") == 7 and e.strength == -7 for e in again.enemies)
again.end_turn()
assert all(e.strength == 0 for e in again.enemies if e.is_alive), [e.strength for e in again.enemies]
d["enemies"][0]["powers"].append({"name": "DarkShacklesPower", "amount": 9})  # alongside Dark Shackles: they add up
assert load(d, defaultdict(list), prev=c).enemies[0].pw["DarkShacklesPower"] == 16
print("validate load checks ok")
# --- plan 2b task 3: potions that ask the player ------------------------------------------------------------------
from .cards import COLORLESS_GENERATED  # noqa: E402

for pid, kind in (("ATTACK_POTION", "Attack"), ("SKILL_POTION", "Skill"), ("POWER_POTION", "Power"), ("COLORLESS_POTION", None)):
    pool = COLORLESS_GENERATED if kind is None else [x for x in GENERATED if _CARDS[x].type == kind]
    c = tpot(pid, [D])
    r = c.use_potion(0); ch = c.pending_choice
    assert r["ok"] and r["choice"] is ch and c.potions[0] is None, r
    assert ch["kind"] == "generated" and ch["source"] == pid and len(set(ch["options"])) == 3 and set(ch["options"]) <= set(pool), ch
    assert c.play_card(0)["error"] == "choice_pending" and c.end_turn()["error"] == "choice_pending"
    pick = ch["options"][1]
    assert c.choose_generated(1)["ok"] and c.pending_choice is None and c.hand == [D, pick] and c.cost(c.hand[1]) == 0
    assert c.choice_log[-1] == (pid, pick, tuple(ch["options"]))
    c = tpot(pid, [D]); c.use_potion(0)
    assert c.choose_skip()["ok"] and c.hand == [D] and c.pending_choice is None
assert len({tuple(tpot("ATTACK_POTION", seed=s).use_potion(0)["choice"]["options"]) for s in range(10)}) > 1
# Review focus 1: with 10 cards in hand the pick goes to the discard pile (AddGeneratedCardToCombat).
c = tpot("ATTACK_POTION", [D] * 10); c.use_potion(0); pick = c.pending_choice["options"][0]
c.choose_generated(0); assert c.hand == [D] * 10 and c.discard_pile == [pick]
# AfterPotionUsed waits for the prompt: Reptile Trinket's Strength comes after the pick, not before.
c = tpot("ATTACK_POTION", [D]); c.relics = {"REPTILE_TRINKET"}
c.use_potion(0); assert c.strength == 0 and c.pending_choice
c.choose_skip(); assert c.strength == 3 and c.temp_strength == 3
c = tpot("GAMBLERS_BREW", []); c.relics = {"REPTILE_TRINKET"}
assert "choice" not in c.use_potion(0) and c.strength == 3  # no prompt: at once
# Gambler's Brew: any number of hand cards, discarded, then as many drawn (DiscardAndDraw).
c = tpot("GAMBLERS_BREW", [S, D, "WOUND", B]); c.draw_pile = ["ANGER", "SHRUG_IT_OFF", "BLOODLETTING"]
c.use_potion(0); ch = c.pending_choice
assert ch["kind"] == "hand_multi" and ch["source"] == "GAMBLERS_BREW" and ch["left"] == 4
c.choose_card(2); assert c.pending_choice["left"] == 3
c.choose_card(0); assert c.choose_done()["ok"] and c.pending_choice is None
assert c.discard_pile == ["WOUND", S] and c.hand == [D, B, "BLOODLETTING", "SHRUG_IT_OFF"] and c.draw_pile == ["ANGER"]
c = tpot("GAMBLERS_BREW", [S, D]); c.draw_pile = [B] * 5; c.use_potion(0); c.choose_card(0); c.choose_card(0)
assert c.pending_choice is None and c.discard_pile == [S, D] and c.hand == [B, B]  # the whole hand: done at once
c = tpot("GAMBLERS_BREW", [S]); c.use_potion(0); assert c.pending_choice  # min 0: one card still asks
assert c.choose_done()["ok"] and c.hand == [S] and not c.discard_pile
# Ashwater: any number of hand cards, exhausted.
c = tpot("ASHWATER", [S, "WOUND", D, "WOUND"]); c.pw["FeelNoPainPower"] = 3
c.use_potion(0); ch = c.pending_choice
assert ch["kind"] == "hand_multi" and ch["source"] == "ASHWATER" and ch["left"] == 4
c.choose_card(1); c.choose_card(2); c.choose_done()
assert c.exhaust_pile == ["WOUND", "WOUND"] and c.hand == [S, D] and c.player_block == 6 and c.pending_choice is None
# Touch of Insanity: a hand card that costs energy, free for the rest of combat (it stays where it is).
c = tpot("TOUCH_OF_INSANITY", ["WOUND", "WHIRLWIND", "ANGER", S, B])
c.use_potion(0); ch = c.pending_choice
assert ch["kind"] == "hand" and ch["source"] == "TOUCH_OF_INSANITY" and ch["slots"] == [3, 4], ch
assert c.choose_card(2)["error"] == "invalid_choice" and c.pending_choice
assert c.choose_card(4)["ok"] and c.pending_choice is None and c.hand == ["WOUND", "WHIRLWIND", "ANGER", S, B]
assert c.cost(c.hand[4]) == 0 and c.cost(c.hand[3]) == 1 and not c.exhaust_pile and c.hand[4].cost_override is None
card = c.hand[4]; c.player_block = 999; c.end_turn(); c.player_block = 999; c.end_turn()
assert c.cost(card) == 0 and c.round == 3  # this combat, not this turn
c = tpot("TOUCH_OF_INSANITY", [S, "ANGER"]); c.hand[0] = c._free_this_turn(S)  # free this turn already: not offered
assert "choice" not in c.use_potion(0) and c.pending_choice is None and not getattr(c.hand[0], "free_combat", False)
c = tpot("TOUCH_OF_INSANITY", ["ANGER", B, "WOUND"])  # one card costs energy: it's taken, no prompt
assert "choice" not in c.use_potion(0) and c.hand[1] == B and c.cost(c.hand[1]) == 0 and c.pending_choice is None
c = tpot("TOUCH_OF_INSANITY", [S, B]); c.pw["FreeAttackPower"] = 1  # free only by a global modifier: still offered
c.use_potion(0); assert c.pending_choice["slots"] == [0, 1]
# Droplet of Precognition: any draw-pile card to hand.
c = tpot("DROPLET_OF_PRECOGNITION", [D]); c.draw_pile = [S, B, "ANGER"]
c.use_potion(0); ch = c.pending_choice
assert ch["kind"] == "draw" and ch["source"] == "DROPLET_OF_PRECOGNITION" and ch["options"] == [S, B, "ANGER"]
assert c.choose_draw(B)["ok"] and c.hand == [D, B] and c.draw_pile == [S, "ANGER"] and c.pending_choice is None
c = tpot("DROPLET_OF_PRECOGNITION", [D]); c.draw_pile = [B]
assert "choice" not in c.use_potion(0) and c.hand == [D, B] and not c.draw_pile
# Liquid Memories: a discard-pile card to hand, free this turn.
c = tpot("LIQUID_MEMORIES", [D]); c.discard_pile = [S, B]
c.use_potion(0); ch = c.pending_choice
assert ch["kind"] == "discard" and ch["source"] == "LIQUID_MEMORIES"
assert c.choose_discard(B)["ok"] and c.hand == [D, B] and c.discard_pile == [S] and c.cost(c.hand[1]) == 0 and c.pending_choice is None
# Free this turn is that copy's (SetToFreeThisTurn = SetThisTurnOrUntilPlayed(0)): the other Defends still cost 1, as
# live (live_check "Liquid Memories" caught the sim making every copy free), and it ends with the turn or the play.
c = tpot("LIQUID_MEMORIES", [D, D]); c.discard_pile = [S, D]; c.use_potion(0); c.choose_discard(D)
assert [c.cost(x) for x in c.hand] == [1, 1, 0], [c.cost(x) for x in c.hand]
free = c.hand[2]; c.energy = 0; assert c.play_card(2)["ok"] and c.cost(free) == 1 and c.energy == 0
c = tpot("LIQUID_MEMORIES", [D]); c.discard_pile = [D, S]; c.use_potion(0); c.choose_discard(D)
free = c.hand[1]; c.player_block = 999; c.end_turn(); assert c.cost(free) == 1  # EndOfTurnCleanup
c = tpot("ATTACK_POTION", ["TWIN_STRIKE"]); c.use_potion(0)
c._options = c.pending_choice["options"] = ["TWIN_STRIKE", "ANGER", "CLASH"]; c.choose_generated(0)
assert [c.cost(x) for x in c.hand] == [1, 0]  # a generated copy beside one of the same id
# Review focus 1: nothing to pick does nothing and doesn't pause.
for pid, hand, draw, discard in (("GAMBLERS_BREW", [], [S], [D]), ("ASHWATER", [], [S], [D]),
                                 ("TOUCH_OF_INSANITY", ["WOUND", "ANGER", "WHIRLWIND"], [S], [D]),
                                 ("DROPLET_OF_PRECOGNITION", [B], [], [D]), ("LIQUID_MEMORIES", [B], [S], [])):
    c = tpot(pid, hand); c.draw_pile, c.discard_pile = list(draw), list(discard)
    r = c.use_potion(0)
    assert r["ok"] and "choice" not in r and c.pending_choice is None and c.potions[0] is None, pid
    assert (c.hand, c.draw_pile, c.discard_pile, c.exhaust_pile) == (hand, draw, discard, []), pid
    assert not getattr(c.hand[1] if pid == "TOUCH_OF_INSANITY" else None, "free_combat", False)
print("potion prompt checks ok")
# Pillage vs Personal Hive (live validate, 2026-11-15): the hit's Dazed go into the draw pile first
# (AfterDamageReceived, inside DamageCmd), then Pillage draws, so a Dazed it draws stops it. Empty piles: it draws a Dazed.
c = solo(["PILLAGE"], "ENTOMANCER_ELITE"); c.draw_pile = []; c.enemies[0].pw["PersonalHivePower"] = 3
assert c.play_card(0, 1)["ok"] and c.hand == ["DAZED"] and c.draw_pile == ["DAZED", "DAZED"], (c.hand, c.draw_pile)
print("pillage vs personal hive ok")
# Touch of Insanity's SetThisCombat(0) is a local absolute modifier like the others (CardEnergyCost._localModifiers):
# Tangled still adds afterwards, and the last absolute modifier wins (LocalCostModifier.Modify).
c = tpot("TOUCH_OF_INSANITY", [S, "ANGER"]); c.use_potion(0); assert getattr(c.hand[0], "free_combat", False)
c.tangled = 1; assert c.cost(c.hand[0]) == 1 and c.cost("ANGER") == 1  # Touch + Tangled on an Attack: 1
c.tangled = 0; c.hand[0].cost_override = 3; c.rt["snecko"] = 1  # then Snecko Oil's cost: Snecko's
assert c.cost(c.hand[0]) == 3
card = c.hand[0]; c.player_block = 999; c.end_turn(); assert c.cost(card) == 0  # Snecko's expires, Touch's stays
from .engine import CardCopy  # noqa: E402
c = tpot("TOUCH_OF_INSANITY", ["ANGER", B]); c.hand[1] = CardCopy(B); c.hand[1].cost_override = 3; c.rt["snecko"] = 1
assert "choice" not in c.use_potion(0) and c.cost(c.hand[1]) == 0  # Snecko first, then Touch: Touch's 0 wins
print("touch of insanity local cost ok")
# --- plan 2b task 4: Entropy's missing statuses ----------------------------------------------------------------------
from sim.engine import STATUS_TRANSFORMS
assert STATUS_TRANSFORMS == ("BECKON", "BURN", "DAZED", "DEBRIS", "INFECTION", "WITHER", "SLIMED", "TOXIC", "VOID", "WOUND")
seen = set()
for seed in range(2000):  # a transform from Wound reaches every other status
    seen.add(solo([], seed=seed)._transform("WOUND"))
assert seen == set(STATUS_TRANSFORMS) - {"WOUND"}, seen
# Beckon: cost 1, playable, does nothing; held at end of turn: 6 HP lost, Unblockable.
c = solo(["BECKON"]); c.energy = 3; c.player_hp = 50; c.player_block = 0
assert c.play_card(0).get("error") is None and c.energy == 2 and c.player_hp == 50 and "BECKON" in c.discard_pile
c = solo(["BECKON"]); c.player_hp = 50; c.player_block = 99
eot(c)
assert c.player_hp == 44 and c.player_block == 99, c.player_hp
# Burn / Wither: Unplayable; 2 / 3 damage at end of turn, blockable.
for cid, dmg in (("BURN", 2), ("WITHER", 3)):
    c = solo([cid]); c.energy = 3
    assert c.play_card(0).get("error") == "card_not_playable"
    c.player_hp = 50; c.player_block = 0
    eot(c)
    assert c.player_hp == 50 - dmg, (cid, c.player_hp)
    c = solo([cid]); c.player_hp = 50; c.player_block = 99
    eot(c)
    assert c.player_hp == 50, cid
# Debris: cost 1, Exhaust, does nothing; no end-of-turn effect.
c = solo(["DEBRIS"]); c.energy = 3; c.player_hp = 50
assert c.play_card(0).get("error") is None and c.energy == 2 and c.exhaust_pile == ["DEBRIS"]
c = solo(["DEBRIS"]); c.player_hp = 50; c.player_block = 0
eot(c)
assert c.player_hp == 50
# Void: Unplayable, Ethereal; drawing it loses 1 energy (not below 0).
c = solo([]); c.energy = 3; c.draw_pile = ["VOID", "DEFEND_IRONCLAD"]
c._draw_one(); assert c.energy == 3 and c.hand == ["DEFEND_IRONCLAD"]
c = solo([]); c.energy = 3; c.draw_pile = ["DEFEND_IRONCLAD", "VOID"]
c._draw_one(); assert c.energy == 2 and c.hand == ["VOID"], (c.energy, c.hand)
c = solo([]); c.energy = 0; c.draw_pile = ["VOID"]; c._draw_one(); assert c.energy == 0
c = solo(["VOID"]); assert c.play_card(0).get("error") == "card_not_playable"
c = solo(["VOID"]); eot(c); assert "VOID" in c.exhaust_pile and "VOID" not in c.discard_pile
# Fairy in a Bottle saves the player from Beckon's end-of-turn HP loss (review focus 2), and the fight goes on.
c = tpot("FAIRY_IN_A_BOTTLE", ["BECKON"], player_hp=6)
c.player_block = 0
eot(c)
assert c.in_combat and c.potions[0] is None and c.player_hp == 24 and c.hp_loss_events == 1, c.player_hp
c = tpot("FAIRY_IN_A_BOTTLE", ["BECKON"], player_hp=6)
c.player_block = 0
assert c.end_turn()["ok"] and c.in_combat and c.potions[0] is None and c.round == 2 and c.is_play_phase
print("entropy status checks ok")
# --- plan 2c task 1: curses, Ancient cards, Corruption, Shaped Rock ---------------------------------------------
from .cards import CURSE_POOL, ETERNAL
assert CURSE_POOL == ("CLUMSY", "DEBT", "DECAY", "DOUBT", "GUILTY", "INJURY", "NORMALITY", "REGRET", "SHAME", "WRITHE")
assert ETERNAL == {"GREED", "CURSE_OF_THE_BELL"}
assert all(CARDS[c].type == "Curse" and CARDS[c].cost == -1 and not CARDS[c].generated for c in CURSE_POOL + tuple(ETERNAL))
assert CARDS["WRITHE"].innate and CARDS["CLUMSY"].ethereal and CARDS["REGRET"].rarity == "Curse"


def test_curses_in_hand():
    c = solo(["DECAY"]); c.player_hp = 50
    eot(c); assert c.player_hp == 48 and c.discard_pile == ["DECAY"]  # 2 Unpowered damage, blockable
    c = solo(["DECAY"]); c.player_hp = 50; c.player_block = 9; eot(c); assert c.player_hp == 50
    c = solo(["DOUBT"]); eot(c); assert c.weak == 1 and "weak" in c.rt["fresh"]
    c = solo(["SHAME"]); eot(c); assert c.frail == 1
    c = solo(["SHAME"]); c.frail = 2; eot(c); assert c.frail == 3 and not c.rt.get("fresh")  # already had it: ticks
    c = solo(["REGRET", "DEFEND_IRONCLAD", "CLUMSY", "DEFEND_IRONCLAD"]); c.player_hp = 50; c.player_block = 99
    eot(c); assert c.player_hp == 46  # hand size at BeforeSideTurnEnd (Clumsy still in it), Unblockable
    assert "CLUMSY" in c.exhaust_pile  # Ethereal
    c = solo(["DEBT"]); c.gold = 25; eot(c); assert c.gold_gained == -10
    c = solo(["DEBT"]); c.gold = 4; c.gold_gained = 3; eot(c); assert c.gold_gained == -4  # Min(10, gold now)
    c = solo(["NORMALITY", "DEFEND_IRONCLAD", "DEFEND_IRONCLAD", "DEFEND_IRONCLAD", "DEFEND_IRONCLAD"]); c.energy = 9
    for _ in range(3):
        assert c.can_play(c.hand[1]) and c.play_card(1).get("error") is None
    assert not c.can_play(c.hand[1]) and c.play_card(1).get("error") == "card_not_playable"
    c = solo(["DEFEND_IRONCLAD"] * 4); c.energy = 9; [c.play_card(0) for _ in range(4)]  # no Normality: no limit
    assert c.cards_played == 4
    c = solo(["NORMALITY"] * 1 + ["DEFEND_IRONCLAD"] * 4); c.energy = 9
    for _ in range(3):
        c.play_card(1)
    c.hand.remove("NORMALITY"); assert c.can_play("DEFEND_IRONCLAD")  # only while it is in hand
    for cid in ("INJURY", "GREED", "CURSE_OF_THE_BELL", "CLUMSY", "WRITHE", "GUILTY"):
        c = solo([cid]); assert not c.can_play(cid) and c.play_card(0).get("error") == "card_not_playable"
    c = solo([]); c.draw_pile = ["DEFEND_IRONCLAD"] * 12 + ["WRITHE"]; c.discard_pile = []
    c._start_player_turn()  # Innate
    assert "WRITHE" in c.hand
    c = SimCombat(rng=random.Random(1)); c.fight("MAWLER_NORMAL", ["WRITHE"] + ["DEFEND_IRONCLAD"] * 9)
    assert "WRITHE" in c.hand


test_curses_in_hand()

from types import SimpleNamespace as _NS
from run_env import take_fight_results as _tfr
_run = _NS(deck=["STRIKE_IRONCLAD", "GUILTY"], relic_state={}, hp=0, max_hp=0, potions=[], gold=0, fight_hit=False)
_cb = _NS(lamp_hit=False, player_hp=40, player_max_hp=80, potions=[], stolen=[], gold_gained=0)
for _i in range(4):
    _tfr(_run, _cb); assert "GUILTY" in _run.deck, _i
_tfr(_run, _cb); assert _run.deck == ["STRIKE_IRONCLAD"]  # the 5th combat ends it


def test_corruption():
    c = solo(["CORRUPTION", "DEFEND_IRONCLAD", "BASH", "DEFEND_IRONCLAD"]); c.energy = 3
    assert c.play_card(0).get("error") is None and c.pw["CorruptionPower"] and c.energy == 0
    assert c.cost("DEFEND_IRONCLAD") == 0 and c.cost("BASH") == 2 and c.can_play("DEFEND_IRONCLAD")
    assert c.play_card(0).get("error") is None and c.player_block == 5 and c.exhaust_pile == ["DEFEND_IRONCLAD"]
    assert c.discard_pile == [] and "CORRUPTION" not in c.discard_pile and c.energy == 0
    hp = c.enemies[0].hp; assert c.play_card(1, 1).get("error") is None  # the 2nd Defend: free again and exhausted (CorruptionPower)
    assert c.energy == 0 and c.player_block == 10 and c.exhaust_pile == ["DEFEND_IRONCLAD"] * 2 and c.enemies[0].hp == hp
    c = solo(["CORRUPTION+"]); assert c.cost("CORRUPTION+") == 2
    c = solo(["DEFEND_IRONCLAD"]); c.energy = 0; assert not c.can_play("DEFEND_IRONCLAD")  # nothing without the power


test_corruption()


def test_ancient_cards():
    c = solo(["BREAK"]); m = c.enemies[0]; hp = m.hp; c.energy = 3
    c.play_card(0, 1); assert hp - m.hp == 20 and m.vulnerable == 5 and "BREAK" in c.discard_pile
    c = solo(["BREAK+"]); m = c.enemies[0]; hp = m.hp; c.play_card(0, 1); assert hp - m.hp == 30 and m.vulnerable == 7
    c = solo(["RELAX"]); c.energy = 3; c.draw_pile = ["DEFEND_IRONCLAD"] * 12; c.discard_pile = []
    assert c.cost("RELAX") == 3 and c.play_card(0).get("error") is None
    assert c.player_block == 16 and c.exhaust_pile == ["RELAX"] and c.pw["DrawCardsNextTurnPower"] == 2 and c.pw["EnergyNextTurnPower"] == 2
    eot(c); c._start_player_turn()  # the power draws and gives energy on the next turn only
    assert len(c.hand) == 7 and c.energy == c.max_energy + 2 and not c.pw.get("DrawCardsNextTurnPower") and not c.pw.get("EnergyNextTurnPower")
    c = solo(["RELAX+"]); c.energy = 3; c.play_card(0); assert c.player_block == 18 and c.pw["DrawCardsNextTurnPower"] == 3 and c.pw["EnergyNextTurnPower"] == 3
    c = solo(["LUMINESCE"]); c.energy = 0; assert c.cost("LUMINESCE") == 0
    c.play_card(0); assert c.energy == 2 and c.exhaust_pile == ["LUMINESCE"]
    c = solo(["LUMINESCE+"]); c.energy = 0; c.play_card(0); assert c.energy == 3
    c = solo(["LUMINESCE"]); eot(c); assert "LUMINESCE" in c.hand  # Retain
    c = solo(["SOOT"]); assert not c.can_play("SOOT") and CARDS["SOOT"].type == "Status" and not CARDS["SOOT"].generated
    c = solo(["BRIGHTEST_FLAME"]); c.energy = 0; hp, mx = c.player_hp, c.player_max_hp; c.draw_pile = ["DEFEND_IRONCLAD"] * 5
    c.play_card(0); assert c.energy == 2 and len(c.hand) == 2 and c.player_max_hp == mx - 2 and c.player_hp == min(hp, mx - 2)
    c = solo(["BRIGHTEST_FLAME+"]); c.energy = 0; c.play_card(0); assert c.energy == 3 and len(c.hand) == 3
    c = solo(["NEOWS_FURY", "BASH"]); m = c.enemies[0]; hp = m.hp
    c.discard_pile = ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"]
    r = c.play_card(0, 1); assert hp - m.hp == 10 and r["choice"]["kind"] == "discard_multi" and r["choice"]["left"] == 2
    assert c.choose_discard("DEFEND_IRONCLAD")["ok"] and c.pending_choice["left"] == 1
    assert c.choose_done()["ok"] and not c.pending_choice
    assert c.hand == ["BASH", "DEFEND_IRONCLAD"] and c.exhaust_pile == ["NEOWS_FURY"] and c.discard_pile == ["STRIKE_IRONCLAD", "BASH"]
    c = solo(["NEOWS_FURY"]); c.discard_pile = ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "BASH"]; c.play_card(0, 1)
    c.choose_discard("BASH"); r = c.choose_discard("STRIKE_IRONCLAD")  # the 2nd pick ends it
    assert not c.pending_choice and c.hand == ["BASH", "STRIKE_IRONCLAD"]
    c = solo(["NEOWS_FURY"]); c.play_card(0, 1); assert not c.pending_choice  # empty discard: no prompt
    c = solo(["NEOWS_FURY"] + ["DEFEND_IRONCLAD"] * 8); c.discard_pile = ["BASH", "BASH"]; c.play_card(0, 1)
    assert c.pending_choice["left"] == 2 and len(c.hand) == 8  # room for 2 (cap 10)
    c = solo(["NEOWS_FURY"] + ["DEFEND_IRONCLAD"] * 10); c.discard_pile = ["BASH"]; c.play_card(0, 1); assert not c.pending_choice  # full hand
    c = solo(["NEOWS_FURY"] + ["DEFEND_IRONCLAD"] * 9); c.discard_pile = ["BASH", "BASH"]; c.play_card(0, 1); assert c.pending_choice["left"] == 1
    c = solo(["NEOWS_FURY+"]); m = c.enemies[0]; hp = m.hp; c.discard_pile = ["BASH"] * 3; c.play_card(0, 1)
    assert hp - m.hp == 14 and c.pending_choice["left"] == 3


test_ancient_cards()


def test_shaped_rock():
    from .potions import POTION_IDS as PI
    assert POTIONS["SHAPED_ROCK"] == "enemy" and "SHAPED_ROCK" in PI and "SHAPED_ROCK" in USABLE
    assert "SHAPED_ROCK" not in ANY_TIME and "SHAPED_ROCK" not in {p for v in POTION_POOL.values() for p in v}
    c = potion("SHAPED_ROCK"); m = c.enemies[0]; m.block, m.vulnerable, hp = 5, 2, m.hp; c.strength, c.weak = 3, 1
    assert c.use_potion(0, 1)["ok"] and hp - m.hp == 10 and m.block == 0 and c.potions == [None] * 3  # Unpowered, block applies
    c = potion("SHAPED_ROCK"); m = c.enemies[0]; hp = m.hp; c.use_potion(0, 1); assert hp - m.hp == 15
    assert "error" in potion("SHAPED_ROCK").use_potion(0)
    import random as _r
    r = _r.Random(3)
    assert all(random_potion(r, k % 2 == 0) != "SHAPED_ROCK" for k in range(10000))


test_shaped_rock()


# --- plan 2c task 2: Neow / Ancient relic data and combat relics ---
def test_relic_data():
    from .relics import ANCIENTS, COMBAT_RELICS, DARV_SETS, NEOW_CURSE, NEOW_PAIRS, NEOW_PARTNER, NEOW_POSITIVE
    pool = {r for v in RELIC_POOL.values() for r in v}
    assert len(ANCIENT_RELICS) == 71 and not ANCIENT_RELICS & pool and "MASSIVE_SCROLL" not in ANCIENT_RELICS | pool
    assert not INERT_RELICS & RELICS and RELICS == (pool | ANCIENT_RELICS | EVENT_RELICS) - INERT_RELICS and COMBAT_RELICS <= RELICS
    assert len(NEOW_CURSE) == 10 and len(NEOW_POSITIVE) == 13 and NEOW_PAIRS[0] == ("LAVA_ROCK", "SMALL_CAPSULE")
    assert NEOW_PARTNER["PRECARIOUS_SHEARS"] == ("PRECISE_SCISSORS",) and {p for v in NEOW_PARTNER.values() for p in v} <= set(NEOW_POSITIVE)
    assert NEOW_PARTNER["NEOWS_SACRIFICE"] == ("PHIAL_HOLSTER", "LOST_COFFER") and {"DOWSING_ROD", "NEOWS_SACRIFICE"} <= INERT_RELICS
    assert [len(DARV_SETS), DARV_SETS[7], DARV_SETS[8], DARV_SETS[10]] == [11, (("ECTOPLASM",), 1), (("SOZU",), 1), (("VELVET_CHOKER",), 1, True)]
    assert ANCIENTS["PAEL"][0] == ("PAELS_FLESH", "PAELS_HORN", "PAELS_TEARS") and set(ANCIENTS) == {"OROBAS", "PAEL", "TEZCATARA"}
    assert {"DUSTY_TOME", "PRISMATIC_GEM", "TOUCH_OF_OROBAS"} <= ANCIENT_RELICS


test_relic_data()


def test_pendulum_in_hand_draw():  # 2026-11-20 patch: the 3rd turn's extra card is part of the hand draw (round 1's clamp, Innate)
    c = rc("PENDULUM", state={"pendulum": 2}); assert len(c.hand) == 6 and c.relic_state["pendulum"] == 0
    c = rc("PENDULUM"); assert len(c.hand) == 5 and c.relic_state["pendulum"] == 1


test_pendulum_in_hand_draw()


def test_energy_relics():
    for r in ("ECTOPLASM", "SOZU", "PRISMATIC_GEM", "PHILOSOPHERS_STONE", "VELVET_CHOKER"):
        c = rc(r); assert c.energy == 4 and c.max_energy == 4, r
    assert energies(rc("VERY_HOT_COCOA"), 2) == [7, 3]
    assert energies(rc("PAELS_FLESH"), 4) == [3, 3, 4, 4]  # +1 max energy from turn 3
    assert energies(rc("PAELS_TEARS"), 3) == [3, 5, 5]  # energy left at the end of turns 1 and 2
    c = rc("PAELS_TEARS"); c.energy = 0; c.end_turn(); assert c.energy == 3  # none left: nothing
    assert energies(rc("BOOMING_CONCH"), 2) == [3, 3]  # not an elite
    c = rc("BOOMING_CONCH", enc="BYGONE_EFFIGY_ELITE"); assert c.energy == 4 and len(c.hand) == 7  # +1 energy, +2 draw on turn 1 only
    c.end_turn(); assert c.energy == 3 and len(c.hand) == 5
    c = rc("BOOMING_CONCH", "ECTOPLASM", enc="BYGONE_EFFIGY_ELITE"); assert c.energy == 5


test_energy_relics()


def test_draw_relics():
    assert len(rc("PAELS_BLOOD").hand) == 6 and len(rc("SNECKO_EYE").hand) == 7
    c = rc("PAELS_BLOOD"); c.end_turn(); assert len(c.hand) == 6


test_draw_relics()


def test_snecko_eye():
    c = rc("SNECKO_EYE", deck=["BASH"] * 10 + ["WOUND"] * 10); assert len(c.hand) == 7
    for x in c.hand:  # a random 0-3 for every playable card; Unplayable keeps its cost
        assert (c.cost(x) == -1) if x == "WOUND" else 0 <= c.cost(x) <= 3, x
    held = [(x, c.cost(x)) for x in c.hand if x == "BASH"]
    assert len({id(x) for x in c.hand}) == len(c.hand)
    c.end_turn()  # SetThisCombat: the same copies keep their cost in the discard pile (no end-of-turn cleanup)
    for x, k in held:
        assert any(y is x for y in c.discard_pile) and c.cost(x) == k
    # a copy still in the draw pile is untouched
    c = rc("SNECKO_EYE", deck=["BASH"] * 20); assert all(getattr(x, "combat_cost", None) is None for x in c.draw_pile)
    # the costs are the rng's 0-3: all four values show up over many draws
    seen = {d.cost(x) for d in (rc("SNECKO_EYE", deck=["BASH"] * 20, seed=k) for k in range(10)) for x in d.hand}
    assert seen == {0, 1, 2, 3}


test_snecko_eye()


def test_toasty_mittens():
    # AfterPlayerTurnStart (2026-11-20 patch): the player exhausts a hand card, then +1 Strength
    c = rc("TOASTY_MITTENS", deck=["STRIKE_IRONCLAD"] * 19 + ["BASH"])
    assert c.pending_choice == {"kind": "hand", "source": "TOASTY_MITTENS"} and len(c.hand) == 5 and c.strength == 0
    assert c.choose_card(0).get("ok") and c.pending_choice is None and len(c.exhaust_pile) == 1 and c.strength == 1 and len(c.hand) == 4
    c.end_turn(); assert c.pending_choice and len(c.hand) == 5
    c.choose_card(2); assert len(c.exhaust_pile) == 2 and c.strength == 2
    # a hand of one card is exhausted without asking; an empty hand only gives the Strength
    c = rc("TOASTY_MITTENS", deck=["BASH"]); assert c.pending_choice is None and c.exhaust_pile == ["BASH"] and c.strength == 1
    c = rc("TOASTY_MITTENS", deck=["DEFEND_IRONCLAD"] * 20); c.choose_card(0)
    c.draw_pile, c.discard_pile = [], []; c.hand = []; c.end_turn(); assert c.pending_choice is None and c.strength == 2


test_toasty_mittens()


def test_seal_of_gold():
    # 3 gold per energy since the 2026-11-20 patch
    c = SimCombat(rng=random.Random(0)); c.relics, c.gold = {"SEAL_OF_GOLD"}, 7; c.fight("NIBBITS_WEAK")
    assert c.energy == 4 and c.gold_gained == -3
    c.end_turn(); assert c.energy == 4 and c.gold_gained == -6
    c.end_turn(); assert c.energy == 3 and c.gold_gained == -6  # 1 gold left: under 3
    c = SimCombat(rng=random.Random(0)); c.relics = {"SEAL_OF_GOLD"}; c.fight("NIBBITS_WEAK"); assert c.energy == 3 and c.gold_gained == 0
    c = SimCombat(rng=random.Random(0)); c.relics, c.gold = {"SEAL_OF_GOLD"}, 3; c.fight("NIBBITS_WEAK")
    assert c.energy == 4 and c.gold + c.gold_gained == 0


test_seal_of_gold()


def test_radiant_pearl():
    c = rc("RADIANT_PEARL"); assert c.hand.count("LUMINESCE") == 1 and len(c.hand) == 6
    c.end_turn(); assert c.hand.count("LUMINESCE") == 1 and "LUMINESCE" not in c.discard_pile  # Retain; none added on turn 2
    c.energy = 0; c.play_card(c.hand.index("LUMINESCE")); assert c.energy == 2


test_radiant_pearl()


def test_runic_pyramid_ethereal():
    c = rc("RUNIC_PYRAMID"); c.hand, c.draw_pile = ["BASH", "DAZED", "DEFEND_IRONCLAD"], ["DEFEND_IRONCLAD"] * 8
    c.end_turn()  # the hand stays (no flush) but the Ethereal Dazed still exhausts
    assert c.hand[:2] == ["BASH", "DEFEND_IRONCLAD"] and c.discard_pile == [] and c.exhaust_pile == ["DAZED"] and len(c.hand) == 7
    c = rc("RUNIC_PYRAMID"); [c.end_turn() for _ in range(4)]; assert len(c.hand) == 10  # draws stop at 10


test_runic_pyramid_ethereal()


def test_sozu_blocks_toad():
    c = rc("PETRIFIED_TOAD"); assert c.potions[0] == "SHAPED_ROCK"
    c = rc("PETRIFIED_TOAD", "SOZU"); assert c.potions == [None] * 3 and c.energy == 4
    c = SimCombat(rng=random.Random(0)); c.relics = {"PETRIFIED_TOAD"}; c.potions = ["FIRE_POTION"] * 3; c.fight("NIBBITS_WEAK")
    assert c.potions == ["FIRE_POTION"] * 3  # no open slot
    assert not rc("SOZU")._procure_potion("FIRE_POTION")
    c = rc("PETRIFIED_TOAD"); assert c.use_potion(0, 1)["ok"]


test_sozu_blocks_toad()


def test_entropic_brew_sozu():
    # TryToProcure fails under Sozu: Entropic Brew ends after its one roll instead of looping on the open slots.
    import faulthandler
    faulthandler.dump_traceback_later(20, exit=True)
    c = rc("SOZU"); c.potions = ["ENTROPIC_BREW", None, None]
    ref = random.Random(); ref.setstate(c.rng.getstate()); random_potion(ref, in_combat=False)
    assert c.use_potion(0)["ok"] and c.potions == [None] * 3
    assert c.rng.getstate() == ref.getstate()  # exactly one random_potion roll
    faulthandler.cancel_dump_traceback_later()


test_entropic_brew_sozu()


def test_biiig_hug():
    c = rc("BIIIG_HUG", deck=["BASH"] * 10); c.draw_pile, c.discard_pile, c.hand = [], ["BASH"] * 6, []
    c.end_turn(); assert c.shuffles == 1 and sum(x == "SOOT" for x in c.hand + c.draw_pile) == 1
    pos = set()
    for k in range(40):
        c = rc("BIIIG_HUG", seed=k); c.draw_pile, c.discard_pile = ["BASH"] * 5, ["BASH"] * 5; c._shuffle(); pos.add(c.draw_pile.index("SOOT"))
    assert len(pos) > 3 and max(pos) <= 10
    assert "SOOT" not in rc("BIIIG_HUG").draw_pile  # no shuffle at combat start


test_biiig_hug()


def test_philosophers_stone_velvet_choker():
    c = rc("PHILOSOPHERS_STONE", enc="MAWLER_NORMAL"); assert all(e.strength == 1 for e in c.enemies)
    assert all(e.strength == 0 for e in rc(enc="MAWLER_NORMAL").enemies)
    c = rc("VELVET_CHOKER", deck=["DEFEND_IRONCLAD"] * 20); c.energy, c.hand = 9, ["DEFEND_IRONCLAD"] * 8
    for _ in range(6):
        assert c.play_card(0).get("error") is None
    assert c.energy == 3 and not c.can_play(c.hand[0]) and c.play_card(0)["error"] == "card_not_playable"
    c.end_turn(); assert c.can_play(c.hand[0]) and c.play_card(0).get("error") is None  # the count resets each turn


test_philosophers_stone_velvet_choker()


def test_autoplay_gates():
    # Hook.ShouldPlay covers CardCmd.AutoPlay: Velvet Choker (6 cards) and Normality (3 cards, in hand) send the card to its pile unplayed
    def chaos(relics=(), hand=("DEFEND_IRONCLAD",), **st):
        c = potion("DISTILLED_CHAOS", hand); c.relics = set(relics); c.draw_pile = ["STRIKE_IRONCLAD"] * 3
        for k, v in st.items():
            setattr(c, k, v)
        hp = c.enemies[0].hp; assert c.use_potion(0, 1)["ok"]; return hp - c.enemies[0].hp
    assert chaos() == 18 and chaos(["VELVET_CHOKER"], cards_done=5) > 0
    assert chaos(["VELVET_CHOKER"], cards_done=6) == 0
    assert chaos(hand=("NORMALITY",), cards_played=2) > 0 and chaos(hand=("NORMALITY",), cards_played=3) == 0
    assert chaos(cards_played=3) == 18  # Normality not in hand


test_autoplay_gates()


def test_ectoplasm_gold():
    c = solo(["HAND_OF_GREED"]); c.relics = {"ECTOPLASM"}; c.enemies[0].hp = 1; c.play_card(0, 1); assert c.gold_gained == 0
    c = solo(["HAND_OF_GREED"]); c.enemies[0].hp = 1; c.play_card(0, 1); assert c.gold_gained == 20


test_ectoplasm_gold()


def test_razor_tooth():
    c = rc("RAZOR_TOOTH"); c.hand, c.draw_pile = ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "WOUND"], ["DEFEND_IRONCLAD"] * 8
    c.play_card(0, 1); c.play_card(0)
    assert c.discard_pile == ["STRIKE_IRONCLAD+", "DEFEND_IRONCLAD+"]
    c = rc("RAZOR_TOOTH"); c.hand = [DeckCard("STRIKE_IRONCLAD")]; c.play_card(0, 1)
    assert c.discard_pile == ["STRIKE_IRONCLAD+"] and c.discard_pile[0].deck == "STRIKE_IRONCLAD"  # the deck link is untouched
    c = rc("RAZOR_TOOTH"); c.hand = ["STRIKE_IRONCLAD+", "INFLAME", "TRUE_GRIT"]; c.play_card(0, 1); c.play_card(0)
    assert c.discard_pile == ["STRIKE_IRONCLAD+"] and "INFLAME" not in c.discard_pile  # already upgraded; Powers aren't upgraded
    c = rc("RAZOR_TOOTH"); c.hand = ["BASH"]; hp = c.enemies[0].hp; c.play_card(0, 1); assert hp - c.enemies[0].hp == 8 and c.discard_pile == ["BASH+"]
    c = rc(); c.hand = ["STRIKE_IRONCLAD"]; c.play_card(0, 1); assert c.discard_pile == ["STRIKE_IRONCLAD"]


test_razor_tooth()


def test_gambling_chip():
    c = rc("GAMBLING_CHIP", deck=["BASH"] * 5 + ["DEFEND_IRONCLAD"] * 15)
    ch = c.pending_choice
    assert ch["kind"] == "hand_multi" and ch["source"] == "GAMBLING_CHIP" and ch["left"] == 5 and c.is_play_phase
    assert c.play_card(0)["error"] == "choice_pending" and c.end_turn()["error"] == "choice_pending"
    hand = list(c.hand); r = c.choose_card(0); r = c.choose_card(0)
    assert c.pending_choice and c.pending_choice["left"] == 3
    r = c.choose_done()
    assert not c.pending_choice and len(c.hand) == 5 and len(c.discard_pile) == 2 and len(c.draw_pile) == 13 and c.energy == 3
    assert c.choice_log[-1][0] == "GAMBLING_CHIP" and len(c.choice_log[-1][1]) == 2
    c.end_turn(); assert not c.pending_choice  # turn 2: no prompt
    c = rc("GAMBLING_CHIP"); c.choose_done(); assert len(c.hand) == 5 and c.discard_pile == []  # 0 picks is allowed
    c = rc("GAMBLING_CHIP")
    for _ in range(5):
        r = c.choose_card(0)
    assert not c.pending_choice and len(c.hand) == 5 and len(c.discard_pile) == 5  # it ends at an empty hand
    c = rc("GAMBLING_CHIP", deck=["DEFEND_IRONCLAD"]); assert len(c.hand) == 1 and c.pending_choice
    c.choose_card(0); assert c.hand == ["DEFEND_IRONCLAD"] and c.draw_pile == [] and c.shuffles == 1  # discarded, reshuffled, redrawn


test_gambling_chip()


def test_toolbox():
    c = rc("TOOLBOX", deck=["BASH"] * 20)
    ch = c.pending_choice
    assert ch["kind"] == "generated" and ch["source"] == "TOOLBOX" and len(ch["options"]) == 3 and len(set(ch["options"])) == 3
    assert all(o in COLORLESS_GENERATED for o in ch["options"]) and c.hand == [] and c.is_play_phase  # before the hand draw
    assert c.play_card(0)["error"] == "choice_pending"
    pick = ch["options"][1]; r = c.choose_generated(1)
    assert not c.pending_choice and c.hand.count(pick) >= 1 and len(c.hand) == 6 and c.energy == 3
    assert c.choice_log[-1] == ("TOOLBOX", pick, tuple(ch["options"]))
    c.end_turn(); assert not c.pending_choice
    c = rc("TOOLBOX"); c.choose_skip(); assert len(c.hand) == 5  # skipping is allowed
    c = rc("TOOLBOX", "GAMBLING_CHIP"); c.choose_generated(0)  # Toolbox first, then the draw, then the Chip prompt
    assert c.pending_choice["source"] == "GAMBLING_CHIP" and len(c.hand) == 6
    c.choose_done(); assert not c.pending_choice and c.is_play_phase
    c = rc("TOOLBOX", "RADIANT_PEARL"); c.choose_generated(0); assert "LUMINESCE" in c.hand and len(c.hand) == 7


test_toolbox()


def test_turn_prompt_with_entropy():
    c = rc("GAMBLING_CHIP"); c.choose_done(); c.pw["EntropyPower"] = 1; c.end_turn()
    assert c.pending_choice["source"] == "ENTROPY"  # Entropy first, then the Chip's prompt only on turn 1
    c.choose_card(0); assert not c.pending_choice and c.is_play_phase


test_turn_prompt_with_entropy()
print("plan 2c task 2 checks ok")
# RegenPower.BeforeSideTurnEndEarly (2026-11-20): heals in Hook.BeforeSideTurnEnd (CombatManager.cs:1559),
# before DoTurnEnd's in-hand effects (Burn 2). Was AfterSideTurnEnd, after them.
c = solo(["BURN"]); c._run_enemy_turn = lambda: None
c.player_hp, c.player_block, c.pw["RegenPower"] = 2, 0, 3
c.end_turn()
assert c.in_combat and c.player_hp == 2 + 3 - 2 and c.pw["RegenPower"] == 2, (c.in_combat, c.player_hp, c.pw.get("RegenPower"))
# JugglingPower.BeforeCardPlayed (2026-11-20): the 3rd Attack's clone is in hand before the card resolves,
# so a third-Attack Fiend Fire exhausts its own clone.
c = big(solo(["STRIKE_IRONCLAD", "STRIKE_IRONCLAD", "FIEND_FIRE", "DEFEND_IRONCLAD"])); c.energy = 10; c.pw["JugglingPower"] = 1
c.play_card(0, 1); c.play_card(0, 1); c.play_card(0, 1)
assert c.hand == [] and "FIEND_FIRE" in c.exhaust_pile and c.exhaust_pile.count("DEFEND_IRONCLAD") == 1, (c.hand, c.exhaust_pile)
# ToughEgg.cs (2026-11-20): hatchlings roll NextInt(19, 22 + 1), 19-22 inclusive (the sim already did).
hatched = set()
for s_ in range(200):
    c = solo([], seed=s_); e = c.enemies[0]; c._move_effect(e, "hatch"); hatched.add(e.hp)
assert hatched == {19, 20, 21, 22}, hatched
# --- Enchantments (plan 2026-11-28-enchantments, Task 1): data and card copies ---
from .cards import ENCHANTMENTS, can_enchant, enchantment, enchanted, keywords, DeckCard  # noqa: E402
assert len(ENCHANTMENTS) == 16 and ENCHANTMENTS[0] == "SHARP" and ENCHANTMENTS[12] == "GLAM"  # + 3 Act 2 event ones
assert can_enchant("STRIKE_IRONCLAD", "SHARP") and not can_enchant("DEFEND_IRONCLAD", "SHARP")  # Attacks only
assert can_enchant("DEFEND_IRONCLAD", "GOOPY") and not can_enchant("SHRUG_IT_OFF", "GOOPY")  # Defend-tagged
assert can_enchant("SHRUG_IT_OFF", "NIMBLE") and not can_enchant("STRIKE_IRONCLAD", "NIMBLE")  # GainsBlock
assert can_enchant("SECOND_WIND", "NIMBLE")  # GainsBlock is the card's override, not the sim's block field
assert can_enchant("SHRUG_IT_OFF", "IMBUED") and not can_enchant("STRIKE_IRONCLAD", "IMBUED")  # Skills
assert not can_enchant("WOUND", "ADROIT") and not can_enchant("CLUMSY", "ADROIT")  # Status, Curse
assert not can_enchant("WHIRLWIND", "SLITHER")  # X-cost
s_ = enchanted("STRIKE_IRONCLAD", "SHARP", 3)
assert s_ == "STRIKE_IRONCLAD" and enchantment(s_) == ("SHARP", 3) and not can_enchant(s_, "MOMENTUM")  # one per card
assert enchantment(upgrade(s_)) == ("SHARP", 3) and upgrade(s_) == "STRIKE_IRONCLAD+"  # Smith keeps it
assert enchantment(DeckCard(s_)) == ("SHARP", 3)  # a combat copy keeps it
assert enchantment("STRIKE_IRONCLAD") is None
assert {"Innate", "Retain"} <= keywords(enchanted("SHRUG_IT_OFF", "ROYALLY_APPROVED", 1))
assert "Exhaust" in keywords(enchanted("DEFEND_IRONCLAD", "GOOPY", 1)) and "Eternal" in keywords(enchanted("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1))
c = solo([enchanted("STRIKE_IRONCLAD", "SHARP", 3)]); d_ = c.combat_dict()["player"]["hand"][0]
assert (d_["enchantment"], d_["enchantmentAmount"]) == ("SHARP", 3)
assert (c.combat_dict()["player"]["drawPile"][0]["enchantment"], c.combat_dict()["player"]["drawPile"][0]["enchantmentAmount"]) == (None, 0)
c = SimCombat(rng=random.Random(4)); c.fight("MAWLER_NORMAL", [enchanted("STRIKE_IRONCLAD", "SHARP", 3)] + ["DEFEND_IRONCLAD"] * 4)
assert [enchantment(x) for x in c.hand + c.draw_pile if x == "STRIKE_IRONCLAD"] == [("SHARP", 3)]  # fight() copies it
c = solo([enchanted("STRIKE_IRONCLAD", "SHARP", 3)]); c.hand[0] = c._free_this_turn(c.hand[0])
assert enchantment(c.hand[0]) == ("SHARP", 3) and c.cost(c.hand[0]) == 0  # a free-this-turn copy keeps it
print("enchantment data checks ok")
# --- Enchantments, Task 2: in combat (Models.Enchantments/<Name>.cs) ---
E = enchanted
dmg_ = lambda c: 500 - c.enemies[0].hp  # noqa: E731
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 3)])); c.play_card(0, 1); assert dmg_(c) == 6 + 3
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 3)])); c.enemies[0].vulnerable = 1; c.play_card(0, 1); assert dmg_(c) == (6 + 3) * 3 // 2
c = solo([E("STRIKE_IRONCLAD", "ADROIT", 3)]); c.play_card(0, 1); assert c.player_block == 3
c = big(solo([E("STRIKE_IRONCLAD", "MOMENTUM", 5), "DEFEND_IRONCLAD"])); c.energy = 9
c.play_card(0, 1); first = dmg_(c); c.hand.append(c.discard_pile.pop()); c.play_card(c.hand.index("STRIKE_IRONCLAD"), 1)
assert (first, dmg_(c) - first) == (6, 6 + 5), (first, dmg_(c))  # grows after each play
c = solo([E("DEFEND_IRONCLAD", "SWIFT", 1)]); c.draw_pile = ["STRIKE_IRONCLAD"] * 3; c.play_card(0)
assert len(c.hand) == 1; c.hand.append(c.discard_pile.pop()); c.play_card(c.hand.index("DEFEND_IRONCLAD")); assert len(c.hand) == 1  # once per combat
c = solo([E("DEFEND_IRONCLAD", "GOOPY", 1)]); c.play_card(0); assert c.player_block == 5 and "DEFEND_IRONCLAD" in c.exhaust_pile
c = solo([E("DEFEND_IRONCLAD", "GOOPY", 3)]); c.play_card(0); assert c.player_block == 5 + 2
c = solo([E("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1)]); assert c.cost(c.hand[0]) == 0
c = big(c); c.play_card(0, 1); assert dmg_(c) == 6 + 3
c = solo([E("DEFEND_IRONCLAD", "SOWN", 2)]); c.play_card(0); assert c.energy == 3 - 1 + 2
c = solo([E("SHRUG_IT_OFF", "NIMBLE", 2)]); c.play_card(0); assert c.player_block == 8 + 2
c = big(solo([E("STRIKE_IRONCLAD", "GLAM", 1)])); c.play_card(0, 1); assert dmg_(c) == 6 * 2  # one extra play, first play only
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 1)])); c.relics = {"MYSTIC_LIGHTER"}; c.play_card(0, 1); assert dmg_(c) == 6 + 1 + 9
c = big(solo(["STRIKE_IRONCLAD"])); c.relics = {"MYSTIC_LIGHTER"}; c.play_card(0, 1); assert dmg_(c) == 6  # not enchanted
# Unpowered: Omnislice's spread is what the target took, Unpowered, so no second Sharp / Mystic Lighter bonus on it.
c = big(solo([E("OMNISLICE", "SHARP", 3)], encounter="NIBBITS_NORMAL")); c.relics = {"MYSTIC_LIGHTER"}; c.play_card(0, 1)
lost = [500 - e.hp for e in c.enemies]; assert lost[0] == lost[1] == CARDS["OMNISLICE"].damage + 3 + 9, lost
# Imbued: bottom of the draw pile on turn 1, autoplayed when the turn-1 AutoPrePlay phase starts.
c = SimCombat(rng=random.Random(3)); c.fight("MAWLER_NORMAL", [E("SHRUG_IT_OFF", "IMBUED", 1)] + ["STRIKE_IRONCLAD"] * 9)
assert c.player_block == 8 and "SHRUG_IT_OFF" in c.discard_pile, (c.player_block, c.discard_pile)
# Slither: a cost 0-3 from the combat RNG each time it's drawn into hand.
costs = set()
for s_ in range(40):
    c = SimCombat(rng=random.Random(s_)); c.fight("MAWLER_NORMAL", [E("BASH", "SLITHER", 1)] + ["STRIKE_IRONCLAD"] * 4)
    costs |= {c.cost(x) for x in c.hand if x == "BASH"}
assert costs == {0, 1, 2, 3}, costs
# Royally Approved: Innate (opening hand) and Retain.
c = SimCombat(rng=random.Random(1)); c.fight("MAWLER_NORMAL", ["STRIKE_IRONCLAD"] * 20 + [E("SHRUG_IT_OFF", "ROYALLY_APPROVED", 1)])
assert "SHRUG_IT_OFF" in c.hand
c._run_enemy_turn = lambda: None; c.player_block = 99; c.end_turn(); assert "SHRUG_IT_OFF" in c.hand  # retained
# A SimCombat built without fight() (sim.validate's load) can play cards: the play tracking has defaults.
assert SimCombat()._playing == [] and SimCombat()._copies == {}
# Final review 1: an in-combat upgrade (Armaments+) keeps the copy's per-combat state: a fired Swift stays fired.
c = solo([E("DEFEND_IRONCLAD", "SWIFT", 1), "ARMAMENTS+"]); c.draw_pile = ["STRIKE_IRONCLAD"] * 5
c.play_card(0); c.hand.append(c.discard_pile.pop())  # Swift drew 1; the Defend comes back
c.play_card(c.hand.index("ARMAMENTS+")); c.play_card(c.hand.index("DEFEND_IRONCLAD+"))
assert len(c.hand) == 1 and len(c.draw_pile) == 4, (c.hand, c.draw_pile)
# Final review 3: Thieving Hopper's steal of an enchanted copy records its run-deck card (removed by identity later).
x = E("STRIKE_IRONCLAD", "SHARP", 3)
c = SimCombat(rng=random.Random(0)); c.fight("MAWLER_NORMAL", [x]); c.draw_pile, c.discard_pile = [c.hand.pop()], []
c._steal(c.enemies[0]); assert c.stolen and c.stolen[0] is x, c.stolen
print("enchantment combat checks ok")
# --- Act 1 events plan, Task 1: event cards, Toric Toughness's power, the teas ---
from .cards import CARDS as _C2, UPGRADABLE as _UP2  # noqa: E402
c = solo(["PECK"]); c.strength = 1; e = c.enemies[0]; e.vulnerable = 2; hp = e.hp
c.play_card(0, 1)
assert hp - e.hp == 3 * ((2 + 1) * 3 // 2), (hp, e.hp)  # 3 hits of (2 + Strength) x Vulnerable
assert _C2["PECK"].cost == 1 and _C2["PECK"].rarity == "Event" and "PECK" in _UP2 and _C2["PECK+"].hits == 4
c = solo(["TORIC_TOUGHNESS"]); c.draw_pile = ["DEFEND_IRONCLAD"] * 20
c.play_card(0); assert c.player_block == 5 and c.energy == 1, (c.player_block, c.energy)
seen = []
for _ in range(3):  # Block clears at each turn start, then the power's 5 again for 2 turns
    c.end_turn(); seen.append((c.player_block, len(c.toric)))
assert seen == [(5, 1), (5, 0), (0, 0)], seen
assert _C2["TORIC_TOUGHNESS+"].block == 7 and _C2["TORIC_TOUGHNESS"].cost == 2
c = solo(["SPORE_MIND", "POOR_SLEEP"])
assert c.can_play("SPORE_MIND") and not c.can_play("POOR_SLEEP")
c.play_card(0); assert c.exhaust_pile == ["SPORE_MIND"] and c.energy == 2
c.end_turn(); assert "POOR_SLEEP" in c.hand, c.hand  # Retain
# Bone Tea: the turn-1 hand is upgraded once; Ember Tea: +2 Strength for 5 fights; Tea of Discourtesy: 2 Dazed, first fight only.
st = {"bone_tea": 1, "ember_tea": 5, "tea_of_discourtesy": 1}
seen = []
for k in range(6):
    c = SimCombat(rng=random.Random(k)); c.relics = {"BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY"}; c.relic_state = st
    c.fight("MAWLER_NORMAL", ["STRIKE_IRONCLAD"] * 10)
    seen.append((all(x.endswith("+") for x in c.hand if x != "DAZED"), c.strength, (c.draw_pile + c.hand).count("DAZED")))
assert seen[0] == (True, 2, 2) and seen[1] == (False, 2, 0) and [s[1] for s in seen] == [2, 2, 2, 2, 2, 0], seen
assert st == {"bone_tea": 0, "ember_tea": 0, "tea_of_discourtesy": 0}, st
print("event cards and teas ok")
# --- Act 2 events plan, Task 1: event cards, enchantments, relics, Foul Potion, the Mysterious Knight ---
from .cards import CARDS as _C3, UPGRADABLE as _UP3, ENCHANTMENTS as _EN3, can_enchant as _ce3  # noqa: E402
from .engine import MONSTERS as _M3, encounter_roster as _roster3  # noqa: E402
from .potions import POTIONS as _P3, POTION_POOL as _PP3  # noqa: E402
from .relics import EVENT_RELICS as _ER3, RELIC_POOL as _RP3  # noqa: E402
c = solo(["SQUASH"]); e = c.enemies[0]; hp = e.hp
c.play_card(0, 1); assert hp - e.hp == 10 and e.vulnerable == 2 and c.energy == 2, (hp - e.hp, e.vulnerable)
c = solo(["SQUASH+"]); e = c.enemies[0]; hp = e.hp
c.play_card(0, 1); assert hp - e.hp == 12 and e.vulnerable == 3
c = solo(["EXTERMINATE"], encounter="NIBBITS_NORMAL"); hps = [x.hp for x in c.enemies]
c.play_card(0); assert [a - x.hp for a, x in zip(hps, c.enemies)] == [12, 12] and c.energy == 2
c = solo(["EXTERMINATE+"], encounter="NIBBITS_NORMAL"); hps = [x.hp for x in c.enemies]
c.play_card(0); assert [a - x.hp for a, x in zip(hps, c.enemies)] == [16, 16]
assert all(_C3[x].rarity == "Event" and x in _UP3 for x in ("SQUASH", "EXTERMINATE", "METAMORPHOSIS", "ENLIGHTENMENT"))
c = solo(["METAMORPHOSIS"]); n = len(c.draw_pile)
c.play_card(0); new = c.draw_pile[:n] and [x for x in c.draw_pile if base_id(x) != "DEFEND_IRONCLAD"]
assert c.energy == 1 and c.exhaust_pile == ["METAMORPHOSIS"] and len(c.draw_pile) == n + 3, c.draw_pile
assert all(_C3[base_id(x)].type == "Attack" and c.cost(x) == 0 for x in new), new
c = solo(["METAMORPHOSIS+"]); c.play_card(0); assert len(c.draw_pile) == 10
c = solo(["ENLIGHTENMENT", "BLUDGEON", "UPPERCUT", "STRIKE_IRONCLAD"])
c.play_card(0); assert c.exhaust_pile == ["ENLIGHTENMENT"] and c.energy == 3
assert [c.cost(x) for x in c.hand] == [1, 1, 1], [c.cost(x) for x in c.hand]
c.play_card(0, 1); assert c.energy == 2  # Bludgeon for 1, then it's played: the turn's cost is spent
c.player_hp = 999; c.draw_pile = list(c.hand) + ["STRIKE_IRONCLAD"] * 5; c.end_turn()
assert len(c.hand) == 5
assert all(c.cost(x) == _C3[base_id(x)].cost for x in c.hand), [(x, c.cost(x)) for x in c.hand]  # this turn only
c = solo(["ENLIGHTENMENT+", "BLUDGEON"]); c.play_card(0); c.player_hp = 999
c.end_turn(); b = [x for x in c.hand + c.draw_pile + c.discard_pile if base_id(x) == "BLUDGEON"]
assert b and c.cost(b[0]) == 1  # upgraded: the rest of combat
# Enchantments: Perfect Fit (top after a later reshuffle), Vigorous N (+N on its first play each combat), Corrupted (x1.5, 2 HP).
assert {"PERFECT_FIT", "VIGOROUS", "CORRUPTED"} <= set(_EN3)
assert _ce3("DEFEND_IRONCLAD", "PERFECT_FIT") and not _ce3("DEFEND_IRONCLAD", "VIGOROUS") and _ce3("STRIKE_IRONCLAD", "CORRUPTED")
pf = E("DEFEND_IRONCLAD", "PERFECT_FIT", 1)
c = solo(["STRIKE_IRONCLAD"]); c.draw_pile, c.discard_pile = [], ["STRIKE_IRONCLAD"] * 8 + [pf]
c._shuffle(); assert c.draw_pile[-1] is pf, c.draw_pile
for k in range(2):
    c = SimCombat(rng=random.Random(k)); c.fight("MAWLER_NORMAL", [E("STRIKE_IRONCLAD", "VIGOROUS", 8)] + ["DEFEND_IRONCLAD"] * 4)
    e = c.enemies[0]; i = next(j for j, x in enumerate(c.hand) if base_id(x) == "STRIKE_IRONCLAD"); hp = e.hp
    c.play_card(i, 1); assert hp - e.hp == 14, hp - e.hp  # 6 + 8, again in a new combat
    c.hand.append(c.discard_pile.pop()); hp = e.hp; c.play_card(len(c.hand) - 1, 1); assert hp - e.hp == 6
c = solo([E("STRIKE_IRONCLAD", "CORRUPTED", 1)]); e = c.enemies[0]; hp, php = e.hp, c.player_hp
c.play_card(0, 1); assert hp - e.hp == 9 and php - c.player_hp == 2, (hp - e.hp, php - c.player_hp)
# Relics (Event rarity: never in a pool).
new_r = {"POLLINOUS_CORE", "LOST_WISP", "DAUGHTER_OF_THE_WIND", "MR_STRUGGLES"}  # Bing Bong, the Mystery Ticket: run-level
from .relics import COMBAT_RELICS as _CR3  # noqa: E402
assert new_r <= _ER3 & _CR3 and not new_r & {r for ids in _RP3.values() for r in ids}
c = rc("POLLINOUS_CORE", deck=["DEFEND_IRONCLAD"] * 40, state={}); sizes = [len(c.hand)]
for _ in range(7):
    c.player_hp = 999; c.end_turn(); sizes.append(len(c.hand))
assert sizes == [5, 5, 5, 7, 5, 5, 5, 7], sizes
assert rc("POLLINOUS_CORE", state={"pollinous": 3}).hand.__len__() == 7  # the count carries across combats
c = rc("LOST_WISP", enc="NIBBITS_NORMAL"); c.hand = ["INFLAME"]; hps = [x.hp for x in c.enemies]
c.play_card(0); assert [a - x.hp for a, x in zip(hps, c.enemies)] == [8, 8]
c = rc("DAUGHTER_OF_THE_WIND"); c.hand, c.player_block = ["STRIKE_IRONCLAD", "DEFEND_IRONCLAD"], 0
c.play_card(0, 1); assert c.player_block == 1; c.play_card(0); assert c.player_block == 6
c = rc("MR_STRUGGLES", enc="NIBBITS_NORMAL", deck=["DEFEND_IRONCLAD"] * 20)
lost = [x.max_hp - x.hp for x in c.enemies]; assert lost == [1, 1], lost
c = rc("MR_STRUGGLES", enc="SHRINKER_BEETLE_WEAK", deck=["DEFEND_IRONCLAD"] * 20); e = c.enemies[0]
assert e.max_hp - e.hp == 1; c.player_hp = 999; hp = e.hp; c.end_turn(); assert hp - e.hp == 2, hp - e.hp  # no block moves
# Foul Potion: 12 to every enemy and to the player; Event rarity, never in a pool.
assert _P3["FOUL_POTION"] == "all" and not any("FOUL_POTION" in v for v in _PP3.values())
c = solo([], encounter="NIBBITS_NORMAL"); c.potions = ["FOUL_POTION", None, None]; hps = [x.hp for x in c.enemies]; php = c.player_hp
c.player_block = 5; assert c.use_potion(0)["ok"]
assert [a - x.hp for a, x in zip(hps, c.enemies)] == [12, 12] and php - c.player_hp == 7 and c.player_block == 0
# The Mysterious Knight: Flail Knight (101 HP; Ram 15 first; War Chant +3, Flail 9x2, Ram) with 6 Strength and 6 Plating.
assert _roster3("MYSTERIOUS_KNIGHT_EVENT", random.Random(0)) == ["MYSTERIOUS_KNIGHT"]
k = _M3["MYSTERIOUS_KNIGHT"]; assert k.hp == (101, 101) and k.first == "RAM_MOVE"
c = SimCombat(rng=random.Random(3)); c.fight("MYSTERIOUS_KNIGHT_EVENT", ["DEFEND_IRONCLAD"] * 20); e = c.enemies[0]
assert e.strength == 6 and e.pw.get("PlatingPower") == 6 and e.move == "RAM_MOVE", (e.strength, e.pw, e.move)
php = c.player_hp; c.player_block = 0; c.hand = []; c.end_turn(); assert php - c.player_hp == 21, php - c.player_hp
moves = set()
for k in range(30):
    c = SimCombat(rng=random.Random(k)); c.fight("MYSTERIOUS_KNIGHT_EVENT", ["DEFEND_IRONCLAD"] * 20)
    seen = []
    for _ in range(6):
        c.player_hp = 999; c.hand = []; c.end_turn(); seen.append(c.enemies[0].move)
    moves |= set(seen)
    assert all(not (a == b == "WAR_CHANT") for a, b in zip(seen, seen[1:])), seen
assert moves == {"WAR_CHANT", "FLAIL_MOVE", "RAM_MOVE"}, moves
print("act 2 event pieces ok")
print("sim self-check ok")
