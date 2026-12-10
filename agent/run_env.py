"""Run policy env: one episode is one Act 1 run, one step is one out-of-combat decision.

A path step into a fight plays the whole fight with a frozen combat policy (or random legal
moves when combat_model is None, for tests). Spec: docs/superpowers/specs/2026-10-18-run-foundation-design.md
"""
from __future__ import annotations

import random
import traceback
from collections import Counter

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from env import CARD_IDS, OLD_CARD_IDS, OLD_ENCHANTMENTS, OLD_POTION_IDS, OLD_RELIC_IDS, STS2CombatEnv
from grow import insert_map
from picker import play_fight
from sim.act import ALL_BOSSES, SHOP_POTIONS, SHOP_RELICS, SHOP_COLORLESS, SHOP_SLOTS, Run
from sim.cards import CARDS, CHOICE_CARDS, ENCHANTMENTS, ETERNAL, NOT_BUYABLE, UPGRADABLE, base_id, enchantment, is_upgraded, keywords
from sim.engine import SimClient
from sim.events import ACT1_EVENTS, EVENT_OPTIONS, MODELED_EVENTS
from sim.map import BOSS_ROW, COLS, ROOM_TYPES
from sim.potions import MAX_POTION_SLOTS, POTION_CAP, POTION_IDS, POTION_SLOTS, USABLE
from sim.relics import RELIC_IDS, RELICS

DECISIONS = ("path", "pick", "shop", "remove", "potion", "rest", "ancient", "deck")
HEAD_DECISIONS = DECISIONS[:4]  # the original observation head; the others are flagged in their appended blocks
# Actions: [path: one per column][pick: 3 cards, skip][shop: one per slot, remove, leave]
# [remove: one per card id, then an unused cancel slot] -- then, appended for grow.py:
# [potion: put in slot 0-2, skip][shop: buy potion 0-2][path: drink an AnyTime potion in slot 0-2]
PATH = 0
PICK = PATH + COLS
SHOP = PICK + 4
SHOP_REMOVE, SHOP_LEAVE = SHOP + len(SHOP_SLOTS), SHOP + len(SHOP_SLOTS) + 1
REMOVE = SHOP_LEAVE + 1
POTION_TAKE = REMOVE + len(CARD_IDS) + 1
POTION_SKIP = POTION_TAKE + POTION_SLOTS
SHOP_POTION = POTION_SKIP + 1
DRINK = SHOP_POTION + SHOP_POTIONS
# then relics and the Potion Belt slots 3-4 (the numbering is split; use potion_take_action / drink_action):
# [shop: buy relic 0-2][potion: put in slot 3-4][path: drink an AnyTime potion in slot 3-4]
SHOP_RELIC = DRINK + POTION_SLOTS
POTION_TAKE_2 = SHOP_RELIC + SHOP_RELICS
DRINK_2 = POTION_TAKE_2 + MAX_POTION_SLOTS - POTION_SLOTS
EVENT = DRINK_2 + MAX_POTION_SLOTS - POTION_SLOTS  # [event: option 0-1]; the third option is EVENT_3, appended
REST_OPTIONS = ("HEAL", "LIFT", "DIG")  # [rest: one per option], then [rest: Smith one per card id]
REST = EVENT + 2
SMITH = REST + len(REST_OPTIONS)
SHOP_COLORLESS_ACTION = SMITH + len(CARD_IDS)  # appended: [shop: buy colorless slot 0-1]
# Appended for plan 2c (relics, Neow and Ancients); the "deck" decision reuses REMOVE + card id.
ANCIENT = SHOP_COLORLESS_ACTION + len(SHOP_COLORLESS)  # [ancient: option 0-2]
PICK_REROLL = ANCIENT + 3  # Driftwood
PICK_SACRIFICE = PICK_REROLL + 1  # Pael's Wing
PICK_4 = PICK_SACRIFICE + 1  # Lasting Candy's 4th card
REST_KINDLE = PICK_4 + 1  # Pumpkin Candle
POTION_TAKE_3 = REST_KINDLE + 1  # [potion: put in slot 5-9]
DRINK_3 = POTION_TAKE_3 + POTION_CAP - MAX_POTION_SLOTS  # [path: drink an AnyTime potion in slot 5-9]
REST_CLONE = DRINK_3 + POTION_CAP - MAX_POTION_SLOTS  # appended (enchantments): Pael's Growth's rest option
ENCHANT_DONE = REST_CLONE + 1  # [deck: close an enchant prompt that allows fewer picks (Gnarled Hammer, Kifuda); grid: stop picking]
EVENT_3 = ENCHANT_DONE + 1  # appended (Act 1 events): an event's third option. A "grid" decision picks with REMOVE + card id.
EVENT_4 = EVENT_3 + 1  # appended (Act 2 events): Welcome to Wongos' 4th option
SHOP_THROW = EVENT_4 + 1  # [shop: throw a Foul Potion at the merchant]
N_ACTIONS = SHOP_THROW + 1


def event_action(i: int) -> int:
    return EVENT + i if i < 2 else EVENT_3 if i == 2 else EVENT_4


def potion_take_action(slot: int) -> int:
    if slot >= MAX_POTION_SLOTS:
        return POTION_TAKE_3 + slot - MAX_POTION_SLOTS
    return POTION_TAKE + slot if slot < POTION_SLOTS else POTION_TAKE_2 + slot - POTION_SLOTS


def drink_action(slot: int) -> int:
    if slot >= MAX_POTION_SLOTS:
        return DRINK_3 + slot - MAX_POTION_SLOTS
    return DRINK + slot if slot < POTION_SLOTS else DRINK_2 + slot - POTION_SLOTS


def potion_take_slot(a: int) -> int:
    if a >= POTION_TAKE_3:
        return a - POTION_TAKE_3 + MAX_POTION_SLOTS
    return a - POTION_TAKE if a < POTION_SKIP else a - POTION_TAKE_2 + POTION_SLOTS


def drink_slot(a: int) -> int:
    if a >= DRINK_3:
        return a - DRINK_3 + MAX_POTION_SLOTS
    return a - DRINK if a < SHOP_RELIC else a - DRINK_2 + POTION_SLOTS


CARD_INDEX = {c: i for i, c in enumerate(CARD_IDS)}
POTION_INDEX = {p: i for i, p in enumerate(POTION_IDS)}
FIGHTS = ("Monster", "Elite", "Boss")
LOOKAHEAD = 5  # map rows shown ahead of the current node
SLOT_FEATURES = len(CARD_IDS) + 2  # card one-hot, price / 100, affordable
CELL_FEATURES = len(ROOM_TYPES) + 1  # room type one-hot, reachable from here
SHOP_POTION_FEATURES = len(POTION_IDS) + 2  # potion one-hot, price / 100, buyable
RELIC_INDEX = {r: i for i, r in enumerate(RELIC_IDS)}
SHOP_RELIC_FEATURES = len(RELIC_IDS) + 2  # relic one-hot (zero if unmodeled), price / 100, buyable
# Appended: potion-decision flag, own slots, the offered potion, the shop's potions.
POTION_OBS = 1 + POTION_SLOTS * len(POTION_IDS) + len(POTION_IDS) + SHOP_POTIONS * SHOP_POTION_FEATURES
# Appended after that: Potion Belt slots 3-4, relics held, the shop's relics.
RELIC_OBS = (MAX_POTION_SLOTS - POTION_SLOTS) * len(POTION_IDS) + len(RELIC_IDS) + SHOP_RELICS * SHOP_RELIC_FEATURES
# Appended after that: event-decision flag, which of the first 5 modeled events, the first 2 options' HP loss / gold / max HP,
# Slippery Bridge's card. Filled for every event (the newer ones read 0 in the one-hot); Event2's block describes them fully.
OLD_EVENTS = MODELED_EVENTS[:5]
EVENT_OBS = 1 + len(OLD_EVENTS) + 2 * 3 + len(CARD_IDS)
# Appended after the act: rest-decision flag, which of Heal/Smith/Lift/Dig it offers, the deck's upgraded copies per card id,
# whether each offer / shop slot's card is upgraded.
UPGRADE_OBS = 1 + 4 + len(CARD_IDS) + len(SHOP_SLOTS)
# Appended last: the shop's colorless slots (card one-hot, price / 100, affordable) and whether each is upgraded (an Egg).
COLORLESS_OBS = len(SHOP_COLORLESS) * (SLOT_FEATURES + 1)
# Appended after that (plan 2c): ancient flag, which Ancient, each option's relic (zeros if inert), deck-prompt flag, its kind
# (transform+ reads as transform) and picks left / 5, the 4th offered card (id, upgraded), reroll and sacrifice availability,
# Kindle / 5, potion slots 5-9.
ANCIENTS = ("NEOW", "OROBAS", "PAEL", "TEZCATARA", "DARV")
DECK_KINDS = ("remove", "upgrade", "transform", "clone", "store")
ANCIENT_OBS = 1 + len(ANCIENTS) + 3 * len(RELIC_IDS) + 1 + len(DECK_KINDS) + 1 + len(CARD_IDS) + 1 + 2 + 1 \
    + (POTION_CAP - MAX_POTION_SLOTS) * len(POTION_IDS)
# Appended last (plan 2026-11-28-enchantments): the deck's copies per enchantment (0.5 each), enchant-prompt flag, its
# enchantment (one-hot) and amount / 5, Clone rest option offered, each offered reward card's enchantment (one-hot per slot).
ENCHANT_OBS = len(ENCHANTMENTS) + 1 + len(ENCHANTMENTS) + 1 + 1 + len(SHOP_SLOTS) * len(ENCHANTMENTS)
# Appended last (plan 2026-11-29-act1-events): which event (all modeled ones), and per option slot what it does (Option); Tablet
# of Truth's page / 5 and next cost / 80; the grid flag, its cards (count per id), picks left / 5 and picks still needed / 5.
EVENT_RELIC_SLOTS = ("BONE_TEA", "EMBER_TEA", "TEA_OF_DISCOURTESY", "CHOSEN_CHEESE", "BAG")
EVENT_PROMPTS = ("upgrade", "transform", "remove", "enchant", "random_upgrade", "upgrade_all")
REWARD_RARITIES, REWARD_TYPES = ("COMMON", "UNCOMMON", "RARE"), ("Attack", "Skill", "Power")
OPTION_FEATURES = (1 + 4 + len(EVENT_RELIC_SLOTS) + len(CARD_IDS) + len(EVENT_PROMPTS) + 1 + len(ENCHANTMENTS) + 1 + 2
                   + len(REWARD_RARITIES) + len(REWARD_TYPES) + 2 + 1 + POTION_CAP + 2)
EVENT2_OBS = len(ACT1_EVENTS) + 3 * OPTION_FEATURES + 2 + 1 + len(CARD_IDS) + 2  # frozen: the Act 1 events, 3 slots
# Appended last (plan 2026-12-10-act2-events): which of the 16 Act 2 events; the 4th slot's Option fields (as above); per slot
# (all 4, every event) the relic gained (by id, or "BAG"), the relic lost, relic_n / 2, downgrade, the potion offered; Colossal
# Flower's page / 2.
NEW_EVENTS = MODELED_EVENTS[len(ACT1_EVENTS):]
EXT_FEATURES = len(RELIC_IDS) + 1 + len(RELIC_IDS) + 2 + len(POTION_IDS)
EVENT3_OBS = len(NEW_EVENTS) + OPTION_FEATURES + EVENT_OPTIONS * EXT_FEATURES + 1
OBS_DIM = (len(HEAD_DECISIONS) + 5 + len(CARD_IDS) + len(ALL_BOSSES) + len(SHOP_SLOTS) * SLOT_FEATURES + 2
           + LOOKAHEAD * COLS * CELL_FEATURES + POTION_OBS + RELIC_OBS + EVENT_OBS + 1 + UPGRADE_OBS + COLORLESS_OBS + ANCIENT_OBS
           + ENCHANT_OBS + EVENT2_OBS + EVENT3_OBS)  # + 1: which act
FLOOR_REWARD, CLEAR_REWARD = 0.1, 1.0
MAX_DECISIONS = 500  # a run is ~40 decisions; this only stops a broken env


def take_fight_results(run, combat) -> None:
    """What a finished fight leaves in the run: HP, potions, the Lava Lamp flag, stolen cards, Hand of Greed's gold."""
    run.fight_hit = combat.lamp_hit
    run.hp, run.max_hp, run.potions = combat.player_hp, combat.player_max_hp, list(combat.potions)
    for card in combat.stolen:  # Thieving Hopper escaped with it: that deck card (by identity), else a plain copy of the id first
        i = next((i for i, d in enumerate(run.deck) if d is card), None)
        if i is None:
            same = [i for i, d in enumerate(run.deck) if d == card]
            i = next((i for i in same if not enchantment(run.deck[i])), same[0])
        del run.deck[i]
    run.gold += combat.gold_gained
    # Guilty.AfterCombatEnd: leaves the deck after 5 combats. ponytail: one count for all copies (a second Guilty
    # taken later shares it); per-copy counts when a run can hold two.
    if "GUILTY" in run.deck:
        run.relic_state["guilty"] = run.relic_state.get("guilty", 0) + 1
        if run.relic_state["guilty"] >= 5:
            run.deck.remove("GUILTY")
            run.relic_state["guilty"] = 0


class RandomCombat:
    """Stands in for a combat model in tests: a random legal action."""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng

    def predict(self, obs, action_masks, deterministic=True):
        return self.rng.choice(np.flatnonzero(action_masks)), None


class RunPolicyEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, combat_model: str | None = None, event_practice: bool = False):
        super().__init__()
        self.event_practice = event_practice  # training only: real runs rarely meet an event at low HP
        self.action_space = spaces.Discrete(N_ACTIONS)
        self.observation_space = spaces.Box(low=-1.0, high=10.0, shape=(OBS_DIM,), dtype=np.float32)
        if combat_model:
            import torch
            from sb3_contrib import MaskablePPO
            torch.set_num_threads(1)  # n_envs of these share the CPU
            self.combat = MaskablePPO.load(combat_model, device="cpu")
        else:
            self.combat = RandomCombat(np.random.default_rng(0))
        self.fight_env = STS2CombatEnv(client=SimClient(), heal=False, episodes_per_restart=10**9)
        self.fight_env._episode_count = 1  # never full_restart: HP is synced from the run
        self.run: Run | None = None
        self.defer_fights = False  # run.py's run-mode combat env plays an event's fight as its own episode
        self.event_fight: str | None = None  # ... the encounter it waits on

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.run = Run(random.Random(int(self.np_random.integers(2**31))))
        self.fight_env.client = SimClient(seed=self.run.rng.randrange(2**31))
        self.decision, self.offered, self.room, self.back = "ancient", [], "Ancient", "path"
        self.rerollable, self.reroll_kw = False, {}  # Driftwood: the combat card reward, once
        self.done, self.cleared, self.steps, self.acts_cleared = False, False, 0, 0
        self.used: Counter = Counter()  # potion uses this run, by id
        self.choice_log: list = []  # (source, picked, options) of every card prompt in this run's fights
        return self._obs(), {}

    # --- the pieces MapRunModeEnv (run.py) reuses ------------------------------------------------

    def enter(self, col: int) -> str | None:
        """Path action: move to the child in that column. The encounter if it's a fight, else None."""
        node = next(n for n in self.run.choices() if n.col == col)
        self.room = self.run.enter(node)
        self.run.elites_fought += self.room == "Elite"
        if self.room in FIGHTS:
            return self.run.encounter(self.room)
        self.back = "shop" if self.room == "Shop" else "path"
        if self.room == "RestSite" and self.run.rest_options():
            self.decision = "rest"  # Tiny Mailbox's potions come after the choice
            return None
        if self.run.event:
            self.decision = "event"
            if self.event_practice and self.run.rng.random() < 0.5:
                old, allowed = (self.run.hp, self.run.gold), self.run.event_allowed[self.run.event]
                for _ in range(20):  # redraw until the event's IsAllowed holds (Legends HP >= 10, Tea Master gold...)
                    self.run.hp, self.run.gold = self.run.rng.randint(1, self.run.max_hp), self.run.rng.randint(0, 400)
                    if allowed(self.run):
                        break
                else:
                    self.run.hp, self.run.gold = old  # the real values were allowed: the event was picked with them
                self.run.start_event(self.run.event)  # the options follow the new HP and gold (prices, "all your gold", heals)
            return None
        self._advance()  # Treasure and Rest can queue rewards (Tiny Mailbox)
        return None

    def _advance(self) -> None:
        """The next queued reward is the decision, else back to where the rewards started."""
        self.rerollable = False  # only the first card reward of a fight can be rerolled
        reward = self.run.next_reward()
        if self.run.hp <= 0:  # a prompt that closed unopened still hurts (Spirit Grafter's Rejection, Precarious Shears)
            self.done = True
        elif reward is None:
            self.decision = self.back
        elif reward[0] == "cards":
            self.offered, self.decision = reward[1], "pick"
        elif reward[0] == "potion":
            self.decision = "potion"
        elif reward[0] == "deck":
            self.decision = "deck"
        elif reward[0] == "grid":
            self.decision = "grid"
        elif reward[0] == "fight":  # an event's fight (Dense Vegetation): a Monster room's fight and rewards, then the path
            if self.defer_fights:
                self.event_fight = reward[1]
            else:
                self.after_fight(self.play(reward[1]))

    def after_fight(self, won: bool) -> tuple[float, bool]:
        """Reward and done after a fight; on a win, the card offer becomes the next decision."""
        if not won:
            self.done = True
            return 0.0, True
        # An event's fight (EnterCombatWithoutExitingEvent) is a Monster room: its encounter keeps ShouldGiveRewards, so the
        # normal gold, potion roll and card offer follow (the event's extra rewards are none).
        room = "Monster" if self.room == "Event" else self.room
        offered = self.run.win(room)
        if room != self.room and self.run.event_card_reward:  # The Lantern Key's SpecialCardReward, after the room's own
            self.run.pending.append(("cards", [self.run.event_card_reward]))
            self.run.event_card_reward = None
        reward = FLOOR_REWARD
        if room == "Boss":
            reward += CLEAR_REWARD
            if self.run.act == 1:  # Act 2's boss: the end of the sim's run
                self.done = self.cleared = True
                return reward, True
            self.acts_cleared += 1
            self.run.next_act()
        self.offered, self.decision, self.back = offered, "pick", "ancient" if self.run.ancient else "path"
        self.rerollable, self.reroll_kw = True, {"elite": room == "Elite", "boss": room == "Boss"}
        return reward, False

    def play(self, encounter: str) -> bool:
        """One fight with HP, max HP, deck and potions carried in and out. A sim error ends it as a loss."""
        run, env = self.run, self.fight_env
        combat = env.client._combat
        combat.player_hp, combat.player_max_hp, combat.gold = run.hp, run.max_hp, run.gold
        env.encounters, env.deck, env.potions = [encounter], list(run.deck), list(run.potions)
        env.relics, env.relic_state = run.relics, run.relic_state
        before = Counter(p for p in run.potions if p)
        try:
            won = play_fight(self.combat, env, seed=run.rng.randrange(2**31))[0]
        except Exception:  # noqa: BLE001 - one bad sim state must not kill a 6-env training run
            traceback.print_exc()
            return False
        combat = env.client._combat
        self.choice_log += combat.choice_log
        take_fight_results(run, combat)
        self.used += before - Counter(p for p in run.potions if p)
        return won

    # --- gym API ---------------------------------------------------------------------------------

    def step(self, action: int):
        a = int(action)
        assert self.action_masks()[a], f"illegal action {a} for {self.decision}"
        self.steps += 1
        reward = 0.0
        if self.decision == "path" and a >= DRINK:
            slot = drink_slot(a)
            self.used[self.run.potions[slot]] += 1
            self.run.drink(slot)
        elif self.decision == "path":
            encounter = self.enter(a - PATH)
            if encounter is None:
                reward = FLOOR_REWARD
            else:
                reward, _ = self.after_fight(self.play(encounter))
        elif self.decision == "ancient":
            self.run.choose_ancient(a - ANCIENT)
            self.back = "path"
            self._advance()
        elif self.decision == "grid":
            if a == ENCHANT_DONE:
                self.run.grid_done()
            else:
                self.run.grid_pick(next(c for c in self.run.grid if base_id(c) == CARD_IDS[a - REMOVE]))
            if self.run.grid is None:
                self._advance()
        elif self.decision == "deck" and a == ENCHANT_DONE:
            self.run.deck_done()
            self._advance()
        elif self.decision == "deck":
            self.run.deck_pick(CARD_IDS[a - REMOVE])
            if self.run.hp <= 0:  # Precarious Shears lands when its prompt closes
                self.done = True
            elif self.run.deck_prompt is None:
                self._advance()
        elif self.decision == "pick" and a == PICK_REROLL:
            self.offered, self.rerollable = self.run.reroll(**self.reroll_kw), False
        elif self.decision == "pick":
            if a == PICK_SACRIFICE:
                self.run.sacrifice()
            elif a == PICK_4:
                self.run.add_card(self.offered[3])
            elif a - PICK < 3:
                self.run.add_card(self.offered[a - PICK])
            self._advance()
        elif self.decision == "potion":
            if a == POTION_SKIP:
                self.run.potion_drop = None
            else:
                self.run.take_potion(potion_take_slot(a))
            self._advance()
        elif self.decision == "rest":
            if a == REST_KINDLE:
                self.run.rest("KINDLE")
            elif a == REST_CLONE:
                self.run.rest("CLONE")
            elif a >= SMITH:
                self.run.rest("SMITH", CARD_IDS[a - SMITH])
            else:
                self.run.rest(REST_OPTIONS[a - REST])
            self._advance()  # Dig's relic and Tiny Mailbox can queue rewards
        elif self.decision == "event":
            self.run.choose_event({EVENT_3: 2, EVENT_4: 3}.get(a, a - EVENT))
            if self.run.hp <= 0:
                self.done = True
            elif not self.run.event:
                self._advance()  # prompts, grids, rewards and an event's fight queue here
        elif self.decision == "shop":
            if a == SHOP_LEAVE:
                self.decision = self.back = "path"
            elif a == SHOP_THROW:
                self.run.throw_foul()
            elif a == SHOP_REMOVE:
                self.decision = "remove"
            elif a >= SHOP_COLORLESS_ACTION:
                self.run.buy(len(SHOP_SLOTS) + a - SHOP_COLORLESS_ACTION)
            elif a >= SHOP_RELIC:
                self.run.buy_relic(a - SHOP_RELIC)
                self._advance()  # Orrery and Cauldron queue rewards
            elif a >= SHOP_POTION:
                self.run.buy_potion(a - SHOP_POTION)
            else:
                self.run.buy(a - SHOP)
        else:  # remove
            if a - REMOVE < len(CARD_IDS):
                self.run.remove(CARD_IDS[a - REMOVE])
            self.decision = "shop"
        truncated = not self.done and self.steps >= MAX_DECISIONS
        info = {"act": self.run.act, "acts_cleared": self.acts_cleared + self.cleared, "floor": self.run.node.row, "cleared": self.cleared, "gold": self.run.gold, "spent": self.run.spent,
                "died_at": f"A{self.run.act + 1}:{self.room}" if self.done and not self.cleared else None, "deck": list(self.run.deck),
                "potions_used": sum(self.used.values()), "potions_held": sum(p is not None for p in self.run.potions),
                "used": dict(self.used), "relic_log": list(self.run.relic_log),
                "relics_held": sorted(self.run.relics), "elites_fought": self.run.elites_fought,
                "events_seen": list(self.run.events_seen), "event_log": list(self.run.event_log),
                "choice_log": list(self.choice_log)}
        return self._obs(), reward, self.done, truncated, info

    def action_masks(self) -> np.ndarray:
        m = np.zeros(N_ACTIONS, dtype=bool)
        run = self.run
        if self.done:
            m[PATH + run.node.col] = True  # never consulted; keeps the mask non-empty after the end
        elif self.decision == "path":
            for n in run.choices():
                m[PATH + n.col] = True
            for i, p in enumerate(run.potions):
                # Blood Potion only when hurt; Entropic Brew only with another open slot (else it just rerolls itself)
                m[drink_action(i)] = (p == "BLOOD_POTION" and run.hp < run.max_hp) or p == "FRUIT_JUICE" or (
                    p == "ENTROPIC_BREW" and None in run.potions[:i] + run.potions[i + 1:])
        elif self.decision == "pick":
            for i, c in enumerate(self.offered[:3]):
                m[PICK + i] = c in CARDS
            m[PICK_4] = len(self.offered) > 3 and self.offered[3] in CARDS
            m[PICK + 3] = True
            m[PICK_REROLL], m[PICK_SACRIFICE] = self._can_reroll(), "PAELS_WING" in run.relics
        elif self.decision == "shop":
            s = run.shop
            for i, (c, p) in enumerate(zip(s.cards, s.prices)):
                a = SHOP + i if i < len(SHOP_SLOTS) else SHOP_COLORLESS_ACTION + i - len(SHOP_SLOTS)
                m[a] = c in CARDS and base_id(c) not in NOT_BUYABLE and run.gold >= run.price(p)
            m[SHOP_REMOVE] = not s.removal_used and run.gold >= run.price(s.removal_price)
            for k, (p, price) in enumerate(zip(s.potions, s.potion_prices)):
                m[SHOP_POTION + k] = p in USABLE and run.gold >= run.price(price) and None in run.potions and "SOZU" not in run.relics
            for k, (r, price) in enumerate(zip(s.relics, s.relic_prices)):
                m[SHOP_RELIC + k] = r in RELICS and run.gold >= run.price(price)
            m[SHOP_LEAVE] = True
            m[SHOP_THROW] = "FOUL_POTION" in run.potions
        elif self.decision == "potion":
            for i in range(len(run.potions)):
                m[potion_take_action(i)] = "SOZU" not in run.relics
            m[POTION_SKIP] = True
        elif self.decision == "ancient":
            m[ANCIENT:ANCIENT + 3] = True
        elif self.decision == "deck":  # never empty: a prompt with nothing eligible doesn't open
            for c in run.deck_choices():
                m[REMOVE + CARD_INDEX[c]] = True
            m[ENCHANT_DONE] = run.deck_prompt[0] == "enchant" and run._enchant_picks >= run.enchant_min
        elif self.decision == "event":
            for i, o in enumerate(run.event_opts):
                m[event_action(i)] = o.available
        elif self.decision == "grid":
            for c in run.grid:
                m[REMOVE + CARD_INDEX[base_id(c)]] = True
            m[ENCHANT_DONE] = run.grid_min <= 0
        elif self.decision == "rest":
            options = run.rest_options()
            for k, o in enumerate(REST_OPTIONS):
                m[REST + k] = o in options
            m[REST_KINDLE] = "KINDLE" in options
            m[REST_CLONE] = "CLONE" in options
            if "SMITH" in options:
                for c in set(run.deck) & UPGRADABLE:  # base ids with an un-upgraded copy
                    m[SMITH + CARD_INDEX[c]] = True
        else:
            for c in {base_id(c) for c in run.deck if base_id(c) not in ETERNAL and "Eternal" not in keywords(c)}:  # Eternal can't be removed; no cancel: shop -> remove -> cancel would let a deterministic policy loop
                m[REMOVE + CARD_INDEX[base_id(c)]] = True
        return m

    def _can_reroll(self) -> bool:
        return self.decision == "pick" and self.rerollable and "DRIFTWOOD" in self.run.relics

    def _enchant_obs(self) -> list[float]:
        run = self.run
        counts = [0.5 * sum((enchantment(c) or ("",))[0] == name for c in run.deck) for name in ENCHANTMENTS]
        offer = getattr(run, "enchant_offer", None) if self.decision == "deck" else None  # a pre-enchantment Run has none
        prompt = [float(offer is not None)] + [float(offer is not None and offer[0] == n) for n in ENCHANTMENTS]
        prompt.append(offer[1] / 5 if offer else 0.0)
        clone = [float(self.decision == "rest" and "CLONE" in run.rest_options())]
        offered = np.zeros((len(SHOP_SLOTS), len(ENCHANTMENTS)))
        if self.decision == "pick":
            for i, c in enumerate(self.offered[:len(SHOP_SLOTS)]):
                if enchantment(c):
                    offered[i, ENCHANTMENTS.index(enchantment(c)[0])] = 1
        return [min(x, 10) for x in counts] + prompt + clone + list(offered.ravel())

    def _ancient_obs(self) -> list[float]:
        run, ancient, deck = self.run, self.decision == "ancient", self.decision == "deck"
        opts = np.zeros((3, len(RELIC_IDS)))
        if ancient:
            for i, r in enumerate(run.ancient_opts):
                if r in RELIC_INDEX:  # an inert relic reads as zeros
                    opts[i, RELIC_INDEX[r]] = 1
        kind, left = run.deck_prompt if deck else ("", 0)
        kind = "transform" if kind == "transform+" else kind
        fourth = np.zeros(len(CARD_IDS) + 1)
        if self.decision == "pick" and len(self.offered) > 3 and self.offered[3] in CARDS:
            fourth[CARD_INDEX[base_id(self.offered[3])]], fourth[-1] = 1, is_upgraded(self.offered[3])
        return ([float(ancient)] + [float(ancient and run.ancient == a) for a in ANCIENTS] + list(opts.ravel())
                + [float(deck)] + [float(kind == k) for k in DECK_KINDS] + [min(left / 5, 1.0)] + list(fourth)
                + [float(self._can_reroll()), float(self.decision == "pick" and "PAELS_WING" in run.relics),
                   run.relic_state.get("kindle", 0) / 5]
                + [float(p == pid) for p in run.potions[MAX_POTION_SLOTS:] for pid in POTION_IDS]
                + [0.0] * ((POTION_CAP - max(len(run.potions), MAX_POTION_SLOTS)) * len(POTION_IDS)))

    def _obs(self) -> np.ndarray:
        run = self.run
        head = [float(d == self.decision) for d in HEAD_DECISIONS]
        head += [run.hp / 80, run.max_hp / 80, min(run.gold / 100, 10), run.node.row / BOSS_ROW, run.removals / 5]
        deck = np.zeros(len(CARD_IDS))
        for c in run.deck:
            deck[CARD_INDEX[base_id(c)]] += 0.5
        boss = [float(b == run.boss) for b in ALL_BOSSES]
        slots = np.zeros((len(SHOP_SLOTS), SLOT_FEATURES))
        cless = np.zeros((len(SHOP_COLORLESS), SLOT_FEATURES + 1))
        removal = [0.0, 0.0]
        slot_up = np.zeros(len(SHOP_SLOTS))  # the offered id itself: Eggs, Lava Lamp and Act 2's roll upgrade offers
        if self.decision == "pick":
            for i, c in enumerate(self.offered):
                if c in CARDS:
                    slots[i, CARD_INDEX[base_id(c)]], slot_up[i] = 1, is_upgraded(c)
        elif self.decision in ("shop", "remove"):
            s = run.shop
            for i, (c, p) in enumerate(zip(s.cards, s.prices)):
                if c in CARDS and i >= len(SHOP_SLOTS):
                    cless[i - len(SHOP_SLOTS), CARD_INDEX[base_id(c)]] = 1
                    cless[i - len(SHOP_SLOTS), -3], cless[i - len(SHOP_SLOTS), -2] = run.price(p) / 100, run.gold >= run.price(p)
                    cless[i - len(SHOP_SLOTS), -1] = is_upgraded(c)
                elif c in CARDS:
                    slots[i, CARD_INDEX[base_id(c)]], slots[i, -2], slots[i, -1] = 1, run.price(p) / 100, run.gold >= run.price(p)
                    slot_up[i] = is_upgraded(c)
            removal = [run.price(s.removal_price) / 100, float(not s.removal_used and run.gold >= run.price(s.removal_price))]
        grid = np.zeros((LOOKAHEAD, COLS, CELL_FEATURES))
        reach, todo = set(), list(run.node.children)
        while todo:
            n = todo.pop()
            if id(n) not in reach and n.row <= run.node.row + LOOKAHEAD:
                reach.add(id(n))
                todo += n.children
        for n in list(run.map.grid.values()) + [run.map.boss]:
            k = n.row - run.node.row - 1
            if 0 <= k < LOOKAHEAD:
                grid[k, n.col, ROOM_TYPES.index(n.type)] = 1
                grid[k, n.col, -1] = id(n) in reach
        own = [float(p == pid) for p in run.potions[:POTION_SLOTS] for pid in POTION_IDS]
        drop = [float(self.decision == "potion" and run.potion_drop == pid) for pid in POTION_IDS]
        shop_p = np.zeros((SHOP_POTIONS, SHOP_POTION_FEATURES))
        if self.decision in ("shop", "remove"):
            for k, (p, price) in enumerate(zip(run.shop.potions, run.shop.potion_prices)):
                if p in USABLE:  # an id the sim doesn't know (live) reads as zeros
                    shop_p[k, POTION_INDEX[p]], shop_p[k, -2] = 1, run.price(price) / 100
                    shop_p[k, -1] = run.gold >= run.price(price) and None in run.potions
        potion_obs = [float(self.decision == "potion")] + own + drop + list(shop_p.ravel())
        belt = [float(p == pid) for p in run.potions[POTION_SLOTS:MAX_POTION_SLOTS] for pid in POTION_IDS]
        belt += [0.0] * ((MAX_POTION_SLOTS - len(run.potions)) * len(POTION_IDS))
        held = [float(r in run.relics) for r in RELIC_IDS]
        shop_r = np.zeros((SHOP_RELICS, SHOP_RELIC_FEATURES))
        if self.decision in ("shop", "remove"):
            for k, (r, price) in enumerate(zip(run.shop.relics, run.shop.relic_prices)):
                if r:  # unmodeled: zero one-hot, but the price shows the slot is taken
                    if r in RELIC_INDEX:
                        shop_r[k, RELIC_INDEX[r]] = 1
                    shop_r[k, -2], shop_r[k, -1] = run.price(price) / 100, r in RELICS and run.gold >= run.price(price)
        event_obs = np.zeros(EVENT_OBS)
        if run.event:
            event_obs[0] = 1
            if run.event in OLD_EVENTS:
                event_obs[1 + OLD_EVENTS.index(run.event)] = 1
            k = 1 + len(OLD_EVENTS)
            for i, o in enumerate(run.event_opts[:2]):
                event_obs[k + 3 * i:k + 3 * i + 3] = o.hp_loss / 80, o.gold / 100, o.max_hp / 80
            if run.event == "SLIPPERY_BRIDGE":
                event_obs[k + 3 * 2 + CARD_INDEX[base_id(run.deck[run.bridge_card])]] = 1
        rest = [float(self.decision == "rest")]
        rest += [float(self.decision == "rest" and o in run.rest_options()) for o in ("HEAL", "SMITH", "LIFT", "DIG")]
        upgraded = np.zeros(len(CARD_IDS))
        for c in run.deck:
            if is_upgraded(c):
                upgraded[CARD_INDEX[base_id(c)]] += 0.5
        return np.concatenate([head, np.minimum(deck, 10), boss, slots.ravel(), removal, grid.ravel(),
                               potion_obs, belt, held, shop_r.ravel(), event_obs, [float(getattr(run, "act", 0))],
                               rest, np.minimum(upgraded, 10), slot_up, cless.ravel(), self._ancient_obs(),
                               self._enchant_obs(), self._event2_obs(), self._event3_obs()]).clip(-1, 10).astype(np.float32)

    def _event2_obs(self) -> np.ndarray:
        """Which event, and what each option does (the Option fields); Tablet of Truth's page and cost; an open card grid."""
        run, out = self.run, np.zeros(EVENT2_OBS)
        if run.grid is not None:
            g = EVENT2_OBS - 2 - len(CARD_IDS) - 1
            out[g] = 1
            for c in run.grid:
                out[g + 1 + CARD_INDEX[base_id(c)]] += 1
            out[-2:] = run.grid_picks / 5, max(run.grid_min, 0) / 5
        if not run.event:
            return out
        if run.event in ACT1_EVENTS:  # an Act 2 event reads 0 here; its option slots are filled all the same
            out[ACT1_EVENTS.index(run.event)] = 1
        for i, o in enumerate(run.event_opts[:3]):
            k = len(ACT1_EVENTS) + i * OPTION_FEATURES
            out[k:k + OPTION_FEATURES] = self._option_features(o)
        if run.event == "TABLET_OF_TRUTH":
            t = len(ACT1_EVENTS) + 3 * OPTION_FEATURES
            out[t:t + 2] = run.tablet_page / 5, run.tablet_cost / 80
        return out

    def _event3_obs(self) -> np.ndarray:
        """Which Act 2 event, the 4th option's Option fields, and every option's relic gained / lost, relic count, downgrade
        and potion offered; Colossal Flower's page."""
        run, out = self.run, np.zeros(EVENT3_OBS)
        if not run.event:
            return out
        if run.event in NEW_EVENTS:
            out[NEW_EVENTS.index(run.event)] = 1
        k = len(NEW_EVENTS)
        if len(run.event_opts) > 3:
            out[k:k + OPTION_FEATURES] = self._option_features(run.event_opts[3])
        k += OPTION_FEATURES
        for i, o in enumerate(run.event_opts):
            e = np.zeros(EXT_FEATURES)
            if o.relic == "BAG":
                e[len(RELIC_IDS)] = 1
            elif o.relic in RELIC_INDEX:
                e[RELIC_INDEX[o.relic]] = 1
            if o.relic_lost in RELIC_INDEX:
                e[len(RELIC_IDS) + 1 + RELIC_INDEX[o.relic_lost]] = 1
            j = 2 * len(RELIC_IDS) + 1
            e[j:j + 2] = (o.relic_n if o.relic else 0) / 2, o.downgrade
            if o.potion in POTION_INDEX:
                e[j + 2 + POTION_INDEX[o.potion]] = 1
            out[k + i * EXT_FEATURES:k + (i + 1) * EXT_FEATURES] = e
        if run.event == "COLOSSAL_FLOWER":
            out[-1] = run.flower_digs / 2
        return out

    @staticmethod
    def _option_features(o) -> list[float]:
        """An Option's Act 1 fields (OPTION_FEATURES)."""
        f = [float(o.available), o.hp_loss / 80, o.gold / 200, o.max_hp / 80, o.heal / 80]
        f += [float(o.relic == r) for r in EVENT_RELIC_SLOTS]
        card = np.zeros(len(CARD_IDS))
        if o.card:
            card[CARD_INDEX[base_id(o.card)]] = 1
        f += list(card) + [float(o.prompt == p) for p in EVENT_PROMPTS] + [o.prompt_n / 5]
        f += [float(o.enchant == e) for e in ENCHANTMENTS] + [o.enchant_amount / 5, o.reward_cards / 10, o.reward_picks / 5]
        f += [float(o.reward_rarity == r) for r in REWARD_RARITIES] + [float(o.reward_type == t) for t in REWARD_TYPES]
        f += [float(o.colorless), float(o.upgraded), o.potions / 3] + [float(o.trade_slot == j) for j in range(POTION_CAP)]
        return f + [float(o.fight), float(o.kills)]


def run_maps() -> tuple[list[int], list[int]]:
    """(obs_map, act_map) for grow.py: where a g6 run policy (ppo_sts2_sim_r3_run_final; rl-agent-sim 69a011d) keeps its inputs and
    actions. Card, relic, potion and enchantment one-hots grew by name (the deck, offers, shop slots, potion slots, held and
    offered relics, the event options' cards and enchantments ...), as did the remove / Smith actions; the Act 2 events block,
    EVENT_4 and SHOP_THROW are appended. ponytail: only that layout (see env.combat_maps)."""
    rel, pot, ench = (OLD_RELIC_IDS, RELIC_IDS), (OLD_POTION_IDS, POTION_IDS), (OLD_ENCHANTMENTS, ENCHANTMENTS)
    obs = [len(HEAD_DECISIONS) + 5, "cards", len(ALL_BOSSES)] + ["cards", 2] * len(SHOP_SLOTS)
    obs += [2 + LOOKAHEAD * COLS * CELL_FEATURES + 1] + [pot] * POTION_SLOTS + [pot] + [pot, 2] * SHOP_POTIONS  # potion block
    obs += [pot] * (MAX_POTION_SLOTS - POTION_SLOTS) + [rel] + [rel, 2] * SHOP_RELICS
    obs += [1 + len(OLD_EVENTS) + 2 * 3, "cards", 1 + 5, "cards", len(SHOP_SLOTS)]  # the event block, the act, the rest flags
    obs += ["cards", 3] * len(SHOP_COLORLESS)  # the shop's colorless slots: price, affordable, upgraded
    obs += [1 + len(ANCIENTS)] + [rel] * 3 + [1 + len(DECK_KINDS) + 1, "cards", 1 + 2 + 1]
    obs += [pot] * (POTION_CAP - MAX_POTION_SLOTS)
    obs += [ench, 1, ench, 2] + [ench] * len(SHOP_SLOTS)  # the enchantment block
    option = [5 + len(EVENT_RELIC_SLOTS), "cards", len(EVENT_PROMPTS) + 1, ench,
              1 + 2 + len(REWARD_RARITIES) + len(REWARD_TYPES) + 2 + 1 + POTION_CAP + 2]
    obs += [len(ACT1_EVENTS)] + option * 3 + [2 + 1, "cards", 2]  # the Act 1 events block
    act = [REMOVE, "cards", SMITH - REMOVE - len(CARD_IDS), "cards", EVENT_4 - SMITH - len(CARD_IDS)]
    return insert_map(obs, OLD_CARD_IDS, CARD_IDS), insert_map(act, OLD_CARD_IDS, CARD_IDS)
