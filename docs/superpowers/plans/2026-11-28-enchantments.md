# Enchantments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the game's enchantments to the sim, make the 10 inert enchantment relics (plus Silken Tress's Glam) work, show enchantments to both policies, report them from the mod, live-check them, and grow the models into the new layout.

**Architecture:** An enchantment is `(name, amount)` on the card's `str`-subclass object (as `DeckCard.deck` and `CardCopy.cost_override` already are), copied from the run deck into combat. `cards.py` holds the data and the per-copy helpers, `engine.py` the combat hooks, `act.py` the relic pickups, prompts and rewards. Observations and actions are appended; `grow.py` maps relics by name as in plan 2c.

**Tech Stack:** Python 3.13 (`.venv` symlinked), the repo's assert-based self-checks, the AutoSpire C# mod (`mod/build.sh`), Stable-Baselines3 MaskablePPO models.

**Spec:** `docs/superpowers/specs/2026-11-28-enchantments-design.md`

## Global Constraints

- Worktree `~/projects/sts2-rl-bot/auto-spire-enchant`, branch `enchant` (from `rl-agent-sim` f8832f8). `decompiled/` is the 2026-11-20 game; every rule cites its file (`Models.Enchantments/<Name>.cs`, `Models.Relics/<Name>.cs`, `EnchantmentModel.cs`).
- The sim is never easier than the game; an unmodeled detail is left out in the harder direction and marked `ponytail:`.
- New observation features and actions are appended after the existing ones; old indices don't move except the relic one-hots, which `grow.py` maps by name. `DECK_KINDS` stays as it is (it sits inside `ANCIENT_OBS`): the enchant prompt gets its own appended flag.
- Self-checks from `agent/` (`PY=../.venv/bin/python`): guarded `sim.test_engine` (`$PY -X faulthandler -c "import faulthandler,runpy,sys; faulthandler.dump_traceback_later(300, exit=True); sys.argv=['x']; runpy.run_module('sim.test_engine', run_name='__main__')"`), `$PY -m sim.test_act`, `$PY test_run_env.py`, `$PY test_grow.py`, `$PY test_choice_test.py`.
- Seeded tests that move because relics leave `INERT_RELICS` (relic pools and rolls change) are updated with the cause stated in the commit; hashes are re-pinned only when the change is explained.
- Never commit `.superpowers/`, `decompiled/`, `mod/AutoSpire/obj/*`; stage by name; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; never push.
- Live checks and evals run under `caffeinate -i` on AC.

## Review Focus

1. **An enchanted card that changes form.** Upgrading (Smith, Armaments, Lesson Learned), a combat copy, a free-this-turn copy and Pael's Growth's clone keep the enchantment; a transform, which makes a new card, drops it. Pinned in Task 1.
2. **Per-combat vs. permanent state.** Swift, Sown and Glam fire once per combat and fire again next fight; Momentum's growth resets each fight; Goopy's growth is permanent (it reaches the run's deck card). Pinned in Tasks 2 and 3.
3. **Enchant prompts with nothing eligible.** A deck with no Attack for Punch Dagger, or Pael's Growth with every card enchanted: the prompt doesn't open and the relic is still obtained. Pinned in Task 3.
4. **Damage modifiers only on powered attack hits.** Sharp, Momentum, Tezcatara's Ember and Mystic Lighter add nothing to Unpowered damage (Fiend Fire's hits are powered; a Thorns-style hit isn't). Pinned in Task 2.
5. **Slither's random cost and the RNG.** Each draw into hand rolls 0-3 from the combat RNG; a Slither card drawn twice rolls twice. Pinned in Task 2.

---

### Task 1: Enchantment data and card copies

**Files:**
- Modify: `agent/sim/cards.py` (new `ENCHANTMENTS`, helpers; `DeckCard`, `upgrade`, `card_to_dict`)
- Modify: `agent/sim/engine.py` (`CardCopy` keeps the enchantment; `fight` copies it)
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Produces, in `sim/cards.py`:
  - `ENCHANTMENTS: tuple[str, ...]` = `("SHARP", "ADROIT", "MOMENTUM", "ROYALLY_APPROVED", "SWIFT", "GOOPY", "CLONE", "IMBUED", "TEZCATARAS_EMBER", "SOWN", "SLITHER", "NIMBLE", "GLAM")` (this order is the observation order).
  - `can_enchant(card: str, name: str) -> bool`: `EnchantmentModel.CanEnchant` + the enchantment's own rule (spec table); False if the card already has an enchantment.
  - `enchantment(card: str) -> tuple[str, int] | None`
  - `enchanted(card: str, name: str, amount: int) -> DeckCard`: the same card id carrying `ench`/`ench_amount`, keeping `deck`.
  - `keywords(card: str) -> frozenset[str]`: the card's own keywords plus the enchantment's (Royally Approved: Innate, Retain; Goopy: Exhaust; Tezcatara's Ember: Eternal).
  - `card_to_dict(...)` gains `"enchantment": name or None, "enchantmentAmount": amount (0 if none)`.

- [ ] **Step 1: Write the failing tests**

```python
from .cards import ENCHANTMENTS, can_enchant, enchantment, enchanted, keywords, upgrade, DeckCard  # noqa: E402
assert len(ENCHANTMENTS) == 13 and ENCHANTMENTS[0] == "SHARP" and ENCHANTMENTS[-1] == "GLAM"
assert can_enchant("STRIKE_IRONCLAD", "SHARP") and not can_enchant("DEFEND_IRONCLAD", "SHARP")         # Attacks only
assert can_enchant("DEFEND_IRONCLAD", "GOOPY") and not can_enchant("SHRUG_IT_OFF", "GOOPY")             # Defend-tagged
assert can_enchant("SHRUG_IT_OFF", "NIMBLE") and not can_enchant("STRIKE_IRONCLAD", "NIMBLE")           # GainsBlock
assert can_enchant("SHRUG_IT_OFF", "IMBUED") and not can_enchant("STRIKE_IRONCLAD", "IMBUED")           # Skills
assert not can_enchant("WOUND", "ADROIT") and not can_enchant("CLUMSY", "ADROIT")                       # Status, Curse
assert not can_enchant("WHIRLWIND", "SLITHER")                                                          # X-cost
s = enchanted("STRIKE_IRONCLAD", "SHARP", 3)
assert s == "STRIKE_IRONCLAD" and enchantment(s) == ("SHARP", 3) and not can_enchant(s, "MOMENTUM")      # one per card
assert enchantment(upgrade(s)) == ("SHARP", 3) and upgrade(s) == "STRIKE_IRONCLAD+"                      # Smith keeps it
assert enchantment(DeckCard(s)) == ("SHARP", 3)                                                         # combat copy keeps it
assert {"Innate", "Retain"} <= keywords(enchanted("SHRUG_IT_OFF", "ROYALLY_APPROVED", 1))
assert "Exhaust" in keywords(enchanted("DEFEND_IRONCLAD", "GOOPY", 1)) and "Eternal" in keywords(enchanted("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1))
c = solo([enchanted("STRIKE_IRONCLAD", "SHARP", 3)]); d = c.combat_dict()["player"]["hand"][0]
assert (d["enchantment"], d["enchantmentAmount"]) == ("SHARP", 3)
c = solo([]); c.fight("MAWLER_NORMAL", [enchanted("STRIKE_IRONCLAD", "SHARP", 3)] + ["DEFEND_IRONCLAD"] * 4)
assert [enchantment(x) for x in c.hand + c.draw_pile if x == "STRIKE_IRONCLAD"] == [("SHARP", 3)]      # fight() copies it
```

(Use the hand key `combat_dict()` actually exposes if it isn't `player.hand`.)

- [ ] **Step 2: Run the guarded `sim.test_engine`.** Expected: FAIL (ImportError on `ENCHANTMENTS`).

- [ ] **Step 3: Implement** the names above in `cards.py`; `DeckCard.__new__` and `upgrade` copy `ench`/`ench_amount` from their argument; `CardCopy` (engine) keeps them; `fight()` keeps them through `DeckCard(c)`. `can_enchant` reads the card's type, `strike`/Defend tag, `x_cost`, Unplayable and whether it gains Block (`block` > 0 or a Block special card) from `CARDS`. Tezcatara's Ember's cost 0 is applied by the engine's `cost()` in Task 2.

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok`.

- [ ] **Step 5: Commit** `agent/sim/cards.py agent/sim/engine.py agent/sim/test_engine.py` — "Sim: enchantment data on card copies".

### Task 2: Enchantments in combat

**Files:**
- Modify: `agent/sim/engine.py` (damage/Block additions, on-play, on-draw, turn-1 autoplay, starting position, keywords, cost, Glam's extra play; Mystic Lighter)
- Test: `agent/sim/test_engine.py`

**Interfaces:**
- Consumes: Task 1's `enchantment`, `keywords`, `enchanted`.
- Produces: no new names; `SimCombat` honours enchantments.

- [ ] **Step 1: Write the failing tests** (one line per rule; `big`, `solo`, `dmg` are the file's helpers; Mawler at 72 HP, 3 energy)

```python
E = enchanted  # noqa: E731
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 3)])); c.play_card(0, 1); assert dmg(c) == 6 + 3
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 3)])); c.enemies[0].vulnerable = 1; c.play_card(0, 1); assert dmg(c) == (6 + 3) * 3 // 2
c = solo([E("STRIKE_IRONCLAD", "ADROIT", 3)]); c.play_card(0, 1); assert c.player_block == 3
c = big(solo([E("STRIKE_IRONCLAD", "MOMENTUM", 5)] + ["DEFEND_IRONCLAD"])); c.energy = 9
c.play_card(0, 1); first = dmg(c); c.hand.append(c.discard_pile.pop()); c.play_card(c.hand.index("STRIKE_IRONCLAD"), 1)
assert (first, dmg(c) - first) == (6, 6 + 5)                                                           # grows after each play
c = solo([E("DEFEND_IRONCLAD", "SWIFT", 1)]); c.draw_pile = ["STRIKE_IRONCLAD"] * 3; c.play_card(0)
assert len(c.hand) == 1; c.hand.append(c.discard_pile.pop()); c.play_card(c.hand.index("DEFEND_IRONCLAD")); assert len(c.hand) == 1  # once per combat
c = solo([E("DEFEND_IRONCLAD", "GOOPY", 1)]); c.play_card(0); assert c.player_block == 5 and "DEFEND_IRONCLAD" in c.exhaust_pile
c = solo([E("DEFEND_IRONCLAD", "GOOPY", 3)]); c.play_card(0); assert c.player_block == 5 + 2
c = solo([E("STRIKE_IRONCLAD", "TEZCATARAS_EMBER", 1)]); assert c.cost(c.hand[0]) == 0
c = big(c); c.play_card(0, 1); assert dmg(c) == 6 + 3
c = solo([E("DEFEND_IRONCLAD", "SOWN", 2)]); c.play_card(0); assert c.energy == 3 - 1 + 2
c = solo([E("SHRUG_IT_OFF", "NIMBLE", 2)]); c.play_card(0); assert c.player_block == 8 + 2
c = big(solo([E("STRIKE_IRONCLAD", "GLAM", 1)])); c.play_card(0, 1); assert dmg(c) == 6 * 2                # one extra play, first play only
c = big(solo([E("STRIKE_IRONCLAD", "SHARP", 1)])); c.relics = {"MYSTIC_LIGHTER"}; c.play_card(0, 1); assert dmg(c) == 6 + 1 + 9
c = big(solo(["STRIKE_IRONCLAD"])); c.relics = {"MYSTIC_LIGHTER"}; c.play_card(0, 1); assert dmg(c) == 6  # not enchanted
# Imbued: bottom of the draw pile at the start, autoplayed in the turn-1 AutoPrePlay phase.
c = SimCombat(rng=random.Random(3)); c.fight("MAWLER_NORMAL", [E("SHRUG_IT_OFF", "IMBUED", 1)] + ["STRIKE_IRONCLAD"] * 9)
assert c.player_block == 8 and "SHRUG_IT_OFF" in c.discard_pile                                         # played before turn 1
# Slither: a cost 0-3 rolled from the combat RNG each time it's drawn into hand.
costs = set()
for s_ in range(40):
    c = SimCombat(rng=random.Random(s_)); c.fight("MAWLER_NORMAL", [E("BASH", "SLITHER", 1)] + ["STRIKE_IRONCLAD"] * 4)
    costs |= {c.cost(x) for x in c.hand if x == "BASH"}
assert costs == {0, 1, 2, 3}
# Royally Approved: Innate (in the opening hand) and Retain.
c = SimCombat(rng=random.Random(1)); c.fight("MAWLER_NORMAL", ["STRIKE_IRONCLAD"] * 20 + [E("SHRUG_IT_OFF", "ROYALLY_APPROVED", 1)])
assert "SHRUG_IT_OFF" in c.hand
```

Add Unpowered checks for Review Focus 4: Sharp adds nothing to a Thorns-style Unpowered hit (find one the engine deals from a card, e.g. a self-damage or `_damage_all` path, and assert it's unchanged with Sharp and Mystic Lighter).

- [ ] **Step 2: Run the guarded `sim.test_engine`.** Expected: FAIL on the first Sharp line.

- [ ] **Step 3: Implement** each hook at the point the game's hook runs: Sharp / Momentum / Tezcatara's Ember / Mystic Lighter as additive damage on powered hits from that card (before Strength/Vulnerable, as `EnchantDamageAdditive` and `ModifyDamageAdditive`); Nimble and Goopy (amount − 1) as additive card Block before Dexterity/Frail; Adroit Block, Swift draw, Sown energy on play (`OnPlay`, after the card's own effect); Momentum's growth on play (per combat); Goopy's +1 after play, also on the run's deck card (the combat copy holds a reference to the deck object it came from); Glam via the play count (`EnchantPlayCount`, first play per combat); Imbued at the bottom of the draw pile when the fight starts and autoplayed when the turn-1 AutoPrePlay phase starts; Slither's cost on draw into hand (`CombatEnergyCosts.NextInt(4)`, i.e. `self.rng.randrange(4)`, as this combat's cost); keywords through `keywords()` wherever the engine reads `CARDS[c].innate/retain/exhaust`; Tezcatara's Ember cost 0 in `cost()`. Each with its C# file cited.

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok` (re-pin the no-relic trace hash only if a seeded deck now holds an enchanted card; it shouldn't).

- [ ] **Step 5: Commit** — "Sim: enchantments in combat, Mystic Lighter".

### Task 3: Relics, prompts, rewards and the Clone rest option

**Files:**
- Modify: `agent/sim/act.py` (relic pickups, enchant deck prompt, Wing Charm / Silken Tress rewards, CLONE rest option), `agent/sim/relics.py` (`INERT_RELICS` loses the 10; the comment at ~67), `agent/sim/engine.py` (Goopy deck write-back if it lands there)
- Test: `agent/sim/test_act.py`

**Interfaces:**
- Consumes: Task 1-2.
- Produces on `Run`: `deck_prompt` kind `"enchant"` with `self.enchant_offer: tuple[str, int] | None` = (name, amount) while it's open, and `self.enchant_min: int` (0 for Gnarled Hammer and Kifuda, else 1); `deck_choices()` offers base ids of un-enchanted copies `can_enchant` allows; `deck_pick` enchants a plain copy first; `deck_done()` closes a min-0 prompt early (add it if the deck prompt has none). `rest_options()` includes `"CLONE"` with Pael's Growth; `rest("CLONE")` appends a copy of every Clone deck card (enchantment included).

- [ ] **Step 1: Write the failing tests** (in `sim/test_act.py`, after the 2c relic tests; `fresh_run()` stands for however that file builds a Run with a known deck)

```python
from sim.cards import enchantment  # noqa: E402
from sim.relics import INERT_RELICS  # noqa: E402
NEW = {"GNARLED_HAMMER", "KIFUDA", "PUNCH_DAGGER", "ROYAL_STAMP", "WING_CHARM", "MYSTIC_LIGHTER", "PAELS_CLAW",
       "PAELS_GROWTH", "ELECTRIC_SHRYMP", "NUTRITIOUS_SOUP"}
assert not NEW & INERT_RELICS and len(INERT_RELICS) == 10
r = fresh_run(); r.obtain("GNARLED_HAMMER", "shop")
assert r.deck_prompt[0] == "enchant" and r.enchant_offer == ("SHARP", 3) and r.enchant_min == 0 and set(r.deck_choices()) == {"STRIKE_IRONCLAD", "BASH"}
r.deck_pick("BASH"); r.deck_done(); assert r.deck_prompt is None and [enchantment(c) for c in r.deck if c == "BASH"] == [("SHARP", 3)]
r = fresh_run(); r.obtain("PAELS_CLAW", "ancient"); assert all(enchantment(c) == ("GOOPY", 1) for c in r.deck if c == "DEFEND_IRONCLAD")
r = fresh_run(); r.obtain("NUTRITIOUS_SOUP", "ancient"); assert all(enchantment(c) == ("TEZCATARAS_EMBER", 1) for c in r.deck if c == "STRIKE_IRONCLAD")
r = fresh_run(); r.obtain("PAELS_GROWTH", "ancient"); r.deck_pick("BASH"); assert "CLONE" in r.rest_options()
n = len(r.deck); r.rest("CLONE"); assert len(r.deck) == n + 1 and sum(enchantment(c) == ("CLONE", 4) for c in r.deck) == 2
r = fresh_run(); r.deck = [c for c in r.deck if c != "BASH" and c != "STRIKE_IRONCLAD"]; r.obtain("PUNCH_DAGGER", "shop")
assert r.deck_prompt is None and "PUNCH_DAGGER" in r.relics                                             # nothing eligible: no prompt
r = fresh_run(); r.relics.add("WING_CHARM"); offers = r.offer()
assert sum(enchantment(c) == ("SWIFT", 1) for c in offers) == 1
r = fresh_run(); r.obtain("SILKEN_TRESS", "ancient"); offers = r.offer()
assert all(enchantment(c) == ("GLAM", 1) for c in offers) and all(enchantment(c) is None for c in r.offer())  # first reward only
```

And the Goopy write-back (Review Focus 2): a Run fight (through `SimClient` with the run's deck, as `run_env` does) where a Goopy Defend is played twice; afterwards the run's deck card has `("GOOPY", 3)`.

- [ ] **Step 2: Run `$PY -m sim.test_act`.** Expected: FAIL on the `INERT_RELICS` assertion.

- [ ] **Step 3: Implement** the pickups per the spec's relic table (Royal Stamp shuffles the eligible cards with the run RNG before the prompt, as `UnstableShuffle`; Wing Charm uses `Rng.Niche`'s pick, i.e. the run RNG the sim already uses for Niche draws), the enchant prompt, `deck_done`, the CLONE rest option, Silken Tress's one-time Glam, and drop the 10 from `INERT_RELICS`.

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok`. Update seeded expectations the newly live relics move (relic rolls, shop stock), stating the cause.

- [ ] **Step 5: Commit** — "Sim: enchantment relics, the enchant prompt and the Clone rest option".

### Task 4: Policies see enchantments; grow the models

**Files:**
- Modify: `agent/env.py` (per-hand-slot enchantment block, appended), `agent/run_env.py` (deck enchantment counts, prompt flag + offered enchantment, reward-option enchantments, `REST_CLONE` action, the enchant prompt's `done` action, all appended), `agent/grow.py` (maps for the new layout), `agent/test_data/record_grow_fixture.py` if the fixture needs re-recording (as in plan 2c Task 7)
- Test: `agent/test_run_env.py`, `agent/test_grow.py`

**Interfaces:**
- Produces: `env.ENCHANT_FEATURES = MAX_HAND * (len(ENCHANTMENTS) + 1)` (one-hot + amount/5 per slot) appended last in `OBS_DIM`; `run_env.ENCHANT_OBS` = `len(ENCHANTMENTS)` deck counts + 1 enchant-prompt flag + `len(ENCHANTMENTS)` offered-enchantment one-hot + `MAX_OFFER * len(ENCHANTMENTS)` reward-option one-hots, appended last; actions `REST_CLONE` and `ENCHANT_DONE` appended last in the run env.
- Models: `models/ppo_sts2_sim_r2c_b_final.zip` → `models/ppo_sts2_sim_ench_g5.zip` (combat), `models/ppo_sts2_sim_r2c_run_final.zip` → `models/ppo_sts2_sim_ench_run_g5.zip` (run).

- [ ] **Step 1: Write the failing tests.** In `test_run_env.py`: the new `COMBAT_OBS` / run obs / action counts as formulas over the names above (the file's style); an observation of a hand holding `enchanted("STRIKE_IRONCLAD", "SHARP", 3)` sets that slot's SHARP bit and amount 3/5; a run with Gnarled Hammer open shows the prompt flag and SHARP offered, masks only the eligible card ids plus `ENCHANT_DONE`; a run with Pael's Growth at a rest site unmasks `REST_CLONE`. In `test_grow.py`: point the grow test at the r2c pair → g5 and keep its check (same actions on the recorded states).

- [ ] **Step 2: Run them.** Expected: FAIL on the size assertions.

- [ ] **Step 3: Implement** the appended blocks and actions; `grow.py` maps relic one-hots by name (10 ids inserted) and zero-initialises the new blocks; run `grow.py` for both models (commands as in plan 2c's results: `grow.py <old> <new> --env combat` and `--env run`, with `--insert-cards` only if the card layout moved, which it shouldn't).

- [ ] **Step 4: Run all five self-checks.** Expected: all `ok`; the grow commands print their self-check lines.

- [ ] **Step 5: Commit** (models stay out of git) — "Policies: enchantment observations and actions; grown g5 pair".

### Task 5: Mod, live play and live checks

**Files:**
- Modify: `mod/AutoSpire/AutoSpireMod.cs` (`SerializeCard`: `enchantment` = `card.Enchantment?.Id.Entry`, `enchantmentAmount`), `mod/AutoSpire/AutoSpireRun.cs` (the enchant deck prompt reports kind `enchant`, its enchantment and amount, like the other relic deck prompts), `agent/live.py` (enchant prompt → the run policy's deck decision; `REST_CLONE`; reward options' enchantments), `agent/live_check.py` (new checks), `agent/sim/validate.py` (stage enchanted hand cards), `docs/modding-approach.md`

**Interfaces:**
- Consumes: Tasks 1-4. Game console: `enchant <ID> [amount] [hand-index]` (`EnchantConsoleCmd.cs`).

- [ ] **Step 1: Write the live checks** in `live_check.py`, one per relic: obtain it with the console `relic` command (as the 2c checks do), answer its prompt, and compare the deck's enchantments (from `/state`) with the sim's after the same picks; Wing Charm and Silken Tress compare the next reward's enchantments; Pael's Growth also takes CLONE at a rest site; Mystic Lighter checks one enchanted Strike's damage in a fight.

- [ ] **Step 2: Build the mod** (`mod/build.sh`), start the modded game, run the new checks: `live_check.py --model models/ppo_sts2_sim_ench_g5.zip --run-model models/ppo_sts2_sim_ench_run_g5.zip --only "<new check names>"`. Expected: all FAIL before the mod/live.py changes (no `enchantment` field), then implement Step 3.

- [ ] **Step 3: Implement** the mod fields and prompt kind, `live.py`'s handling, and `validate.py`'s staging (after `fight`, `enchant <ID> <amount> <i>` for staged hand cards, the sim copy enchanted the same way).

- [ ] **Step 4: Run** the new checks (expected all PASS), the whole `live_check.py` (expected the 63 old checks pass, the potion-slot leak aside — run its 3 checks alone if they fail), and `sim.validate` with enchanted decks covering all 13 enchantments (expected 0 mismatches from enchantments; random picks such as Slither's cost are skipped or loaded like Snecko Eye's).

- [ ] **Step 5: Commit** the mod sources (not `obj/`), `live.py`, `live_check.py`, `validate.py`, `docs/modding-approach.md` — "Live: enchantments in /state, the enchant prompt, live checks".

### Task 6: Eval and docs

**Files:**
- Modify: `docs/superpowers/specs/2026-11-28-enchantments-design.md` (Results), `docs/game-architecture.md` (an "Enchantments" section; the relic tables lose the 10), `README.md` (simulator coverage line)

- [ ] **Step 1: Eval** the g5 pair: `caffeinate -i $PY -u run.py --model models/ppo_sts2_sim_ench_g5.zip --maps generated --run-model models/ppo_sts2_sim_ench_run_g5.zip --runs 500 --n 16 > ../../auto-spire/.superpowers/enchant/eval500.log`. Expected: exit 0, `stuck=0`, Act 1 ≥ 89.2%.

- [ ] **Step 2: Results** in the spec: the eval row next to the re-synced r2c row (Act 1 91.2%, Act 2 38.6%, boss 52%), how often runs now hold the 10 relics, and a note that the models haven't trained on enchantments yet.

- [ ] **Step 3: Docs:** `game-architecture.md` gets the enchantment rules (moved from the spec's table, cited) and the relic tables updated; README's coverage line names enchantments.

- [ ] **Step 4: Commit** — "Docs: enchantments results and rules".
