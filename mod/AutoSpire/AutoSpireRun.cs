using MegaCrit.Sts2.Core.Nodes.CommonUi;
using MegaCrit.Sts2.Core.Nodes.GodotExtensions;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Context;
using MegaCrit.Sts2.Core.Entities.CardRewardAlternatives;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.GameActions;
using MegaCrit.Sts2.Core.Helpers;
using MegaCrit.Sts2.Core.Map;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Powers;
using MegaCrit.Sts2.Core.Models.Relics;
using MegaCrit.Sts2.Core.Multiplayer.Game;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Nodes.Rewards;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MegaCrit.Sts2.Core.Nodes.Screens;
using MegaCrit.Sts2.Core.Nodes.Screens.CardSelection;
using MegaCrit.Sts2.Core.Nodes.Screens.GameOverScreen;
using MegaCrit.Sts2.Core.Nodes.Screens.Map;
using MegaCrit.Sts2.Core.Nodes.Screens.Overlays;
using MegaCrit.Sts2.Core.Rewards;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.TestSupport;

namespace AutoSpire;

/// Answers every card prompt (Headbutt, Brand, shop removal, event grids) over /exec, through the
/// game's own test hook: CardSelectCmd skips its selection screens when a selector is set.
internal sealed class AgentSelector : MegaCrit.Sts2.Core.TestSupport.ICardSelector
{
    internal sealed record Pending(List<CardModel> Options, int Min, int Max, TaskCompletionSource<IEnumerable<CardModel>> Done, string? Source = null)
    {
        // Out of combat, a relic's own deck prompt (Precise Scissors, Pomander, New Leaf, Dolly's Mirror, Pael's Tooth...): its
        // relic id, read off the stack. Answered one card at a time like Purity, so the sim's picks line up.
        // Purity's FromHand (0 to Cards): answered one card at a time, as in the sim. Picks so far are held out of
        // /combat's hand, as the sim's are; choose_done (or the last pick) ends it.
        internal bool Multi => Max > 1 && (Min < Max || Source != null);
        internal readonly List<CardModel> Picked = new();
    }

    internal static Pending? Current;
    // Smith's card, named with `rest SMITH <deck index>`: answers the next prompt that offers it.
    internal static CardModel? Next;
    // The game clears the selector stack when a run ends (CardSelectCmd.Reset), so check each time.
    internal static void Install()
    {
        Current = null;
        Next = null;
        RunBridge.PotionInUse = null;  // a use the old run never finished
        if (CardSelectCmd.Selector == null) CardSelectCmd.PushSelector(new AgentSelector());
    }

    public Task<IEnumerable<CardModel>> GetSelectedCards(IEnumerable<CardModel> options, int minSelect, int maxSelect)
    {
        var list = options.ToList();
        if (list.Count == 0) return Task.FromResult(Enumerable.Empty<CardModel>());
        if (Next != null && list.Contains(Next))
        {
            var next = Next;
            Next = null;
            return Task.FromResult<IEnumerable<CardModel>>(new[] { next });
        }
        var pending = new Pending(list, minSelect, maxSelect, new TaskCompletionSource<IEnumerable<CardModel>>(), RelicOnStack() ?? EventInRoom());
        Current = pending;
        // A relic's prompt after an await has no relic on the stack: it falls back to live.py's first-option answer. Shop removals and
        // event grids land here too, so this line is only a hint.
        if (pending.Source == null && !CombatManager.Instance.IsInProgress)
            Godot.GD.Print("[WARN] AutoSpire: out-of-combat deck prompt with null source (" + list.Count + " options)");
        return pending.Done.Task;
    }

    // The relic whose async method is asking (its AfterObtained runs synchronously up to the prompt). The game's ids are the
    // class names in upper snake case.
    private static string? RelicOnStack()
    {
        if (CombatManager.Instance.IsInProgress) return null;
        foreach (var frame in new System.Diagnostics.StackTrace().GetFrames())
            for (var t = frame.GetMethod()?.DeclaringType; t != null; t = t.DeclaringType)
                if (t != typeof(RelicModel) && typeof(RelicModel).IsAssignableFrom(t))
                    return System.Text.RegularExpressions.Regex.Replace(t.Name, "(?<!^)([A-Z])", "_$1").ToUpperInvariant();
        return null;
    }

    // Out of combat with no relic asking: the open event's own prompt (Aroma of Chaos' transform, Brain Leech's grid, ...), so
    // live.py answers it through the option it chose, one card at a time like a relic's.
    private static string? EventInRoom()
    {
        if (CombatManager.Instance.IsInProgress) return null;
        return RunManager.Instance.DebugOnlyGetState()?.CurrentRoom is EventRoom { LocalMutableEvent: { IsFinished: false } ev } ? ev.Id.Entry : null;
    }

    // Never reached: CardReward only asks this when it has no selection screen, and the local player always does.
    public CardRewardSelection GetSelectedCardReward(IReadOnlyList<CardCreationResult> options, IReadOnlyList<CardRewardAlternative> alternatives)
        => throw new InvalidOperationException("no card reward selector");
}

internal static class RunBridge
{
    private const BindingFlags Private = BindingFlags.NonPublic | BindingFlags.Instance;

    private static T? Field<T>(object owner, string name) where T : class =>
        owner.GetType().GetField(name, Private)?.GetValue(owner) as T;

    // --- state -----------------------------------------------------------------------------------

    internal static string Screen(RunState rs)
    {
        var top = NOverlayStack.Instance?.Peek();
        if (top is NGameOverScreen) return "gameOver";
        if (top is NCardRewardSelectionScreen) return "cardReward";
        if (AgentSelector.Current != null && !CombatManager.Instance.IsInProgress) return "choice";
        // An Ancient opens while the map is still up, at the start of an act. An event's own rewards (The Legends Were
        // True's potion) open over it before it finishes.
        if (rs.CurrentRoom is EventRoom room && !room.LocalMutableEvent.IsFinished && top is not NRewardsScreen) return "event";
        // The rewards screen stays on the overlay stack under an open map.
        if (NMapScreen.Instance?.IsOpen == true) return NMapScreen.Instance.IsTravelEnabled ? "map" : "busy";
        if (top is NRewardsScreen) return "rewards";
        if (CombatManager.Instance.IsInProgress) return "combat";
        return rs.CurrentRoom?.RoomType switch
        {
            RoomType.Event => "event",
            RoomType.RestSite => "rest",
            RoomType.Shop => "shop",
            RoomType.Treasure => "treasure",
            _ => "busy",
        };
    }

    internal static object? Details(string screen, RunState rs) => screen switch
    {
        "map" => MapState(rs),  // the rl-agent-sim branch's live.py still reads it from here
        "event" => EventState(rs),
        "rest" => new
        {
            options = (rs.CurrentRoom as RestSiteRoom)?.Options.Where(o => o.IsEnabled).Select(o => o.OptionId).ToList(),
            proceed = NRun.Instance?.RestSiteRoom?.ProceedButton.IsEnabled ?? false,
        },
        "shop" => ShopState(rs),
        "treasure" => TreasureState(),
        "cardReward" => CardRewardState(),
        _ => null,
    };

    internal static object MapState(RunState rs)
    {
        var map = rs.Map;
        var points = map.GetAllMapPoints().Concat(new[] { map.StartingMapPoint, map.BossMapPoint }).Distinct();
        var cur = rs.CurrentMapPoint ?? map.StartingMapPoint;
        return new
        {
            current = new { cur.coord.col, cur.coord.row },
            atStart = rs.CurrentMapPoint == null,  // a new act: the first move is onto its Ancient
            points = points.Select(p => new
            {
                p.coord.col,
                p.coord.row,
                type = p.PointType.ToString(),
                children = p.Children.Select(c => new { c.coord.col, c.coord.row }).ToList(),
            }).ToList(),
            boss = rs.Act.BossEncounter.Id.Entry,
        };
    }

    private static object? EventState(RunState rs)
    {
        if (rs.CurrentRoom is not EventRoom room) return null;
        var ev = room.LocalMutableEvent;
        var card = ev.GetType().GetProperty("RandomCardToLose", Private)?.GetValue(ev) as CardModel;
        return new
        {
            id = ev.Id.Entry,
            finished = ev.IsFinished,
            atRisk = card == null ? null : card.Id.Entry + (card.IsUpgraded ? "+" : ""),
            vars = ev.DynamicVars.ToDictionary(kv => kv.Key, kv => kv.Value.BaseValue),
            // The Future of Potions: each held potion's rolled card type (PotionToCardType), in Owner.Potions order.
            cardTypes = (ev.GetType().GetField("_cardTypes", Private)?.GetValue(ev) as Dictionary<PotionModel, CardType>)?
                .Select(kv => new { potion = kv.Key.Id.Entry, type = kv.Value.ToString() }).ToList(),
            // The event's own relic fields: Relic Trader's _ownedRelics / _newRelics, Wongos' _featuredItem.
            relicFields = ev.GetType().GetFields(Private).Where(f => typeof(RelicModel).IsAssignableFrom(f.FieldType)
                    || typeof(IEnumerable<RelicModel>).IsAssignableFrom(f.FieldType))
                .ToDictionary(f => f.Name, f => f.GetValue(ev) switch
                {
                    RelicModel r => new List<string> { r.Id.Entry },
                    IEnumerable<RelicModel> list => list.Select(r => r.Id.Entry).ToList(),
                    _ => new List<string>(),
                }),
            options = ev.CurrentOptions.Select(o => new
            {
                key = o.TextKey,
                locked = o.IsLocked,
                proceed = o.IsProceed,
                relic = o.Relic?.Id.Entry,
                // The relics and potions its hover tips show: Ranwid's potion and relic, Stone's potion, Doll Room's dolls.
                models = o.HoverTips.OfType<MegaCrit.Sts2.Core.HoverTips.HoverTip>().Select(t => t.CanonicalModel)
                    .Where(m => m is RelicModel or PotionModel).Select(m => m!.Id.Entry).ToList(),
                kills = o.WillKillPlayer?.Invoke(LocalContext.GetMe(rs)!) ?? false,
            }).ToList(),
        };
    }

    // The open card reward: its cards, then the extra buttons (Skip, REROLL, SACRIFICE); `pick <n>` takes card n, or button
    // n - cards.Count.
    private static object? CardRewardState()
    {
        if (NOverlayStack.Instance?.Peek() is not NCardRewardSelectionScreen screen) return null;
        var cards = Field<IReadOnlyList<CardCreationResult>>(screen, "_options");
        var alts = Field<IReadOnlyList<CardRewardAlternative>>(screen, "_extraOptions");
        if (cards == null || alts == null) return null;  // the private fields moved: live.py then falls through
        return new
        {
            cards = cards.Select(c => new { id = c.Card.Id.Entry, upgraded = c.Card.IsUpgraded,  // + Wing Charm's / Silken Tress's enchantment
                enchantment = c.Card.Enchantment?.Id.Entry, enchantmentAmount = c.Card.Enchantment?.Amount ?? 0 }).ToList(),
            alts = alts.Select(a => a.OptionId).ToList(),
        };
    }

    private static object? ShopState(RunState rs)
    {
        if (rs.CurrentRoom is not MerchantRoom room) return null;
        NRun.Instance?.MerchantRoom?.OpenInventory();  // so a watcher sees the purchases
        var inv = room.GetLocalInventory();
        var removal = inv.CardRemovalEntry;
        return new
        {
            cards = inv.CardEntries.Select(e => new  // the 5 character slots, then the 2 colorless ones, as the sim's Shop
            {
                id = e.IsStocked ? e.CreationResult?.Card.Id.Entry : null,
                upgraded = e.IsStocked && e.CreationResult?.Card.IsUpgraded == true,
                cost = e.Cost,
            }).ToList(),
            relics = inv.RelicEntries.Select(e => new { id = e.Model?.Id.Entry, cost = e.Cost }).ToList(),
            potions = inv.PotionEntries.Select(e => new { id = e.Model?.Id.Entry, cost = e.Cost }).ToList(),
            removal = removal == null ? null : new { used = removal.Used, cost = removal.Cost },
        };
    }

    private static object? TreasureState()
    {
        var room = NRun.Instance?.TreasureRoom;
        if (room == null) return null;
        return new
        {
            opened = (bool)room.GetType().GetField("_hasChestBeenOpened", Private)!.GetValue(room)!,
            relics = RunManager.Instance.TreasureRoomRelicSynchronizer.CurrentRelics?.Select(r => r.Id.Entry).ToList(),
            proceed = room.ProceedButton.IsEnabled,
        };
    }

    internal static object? Choice(Player? player)
    {
        var pending = AgentSelector.Current;
        if (pending == null || player == null) return null;
        var pcs = player.PlayerCombatState;
        var history = CombatManager.Instance.History;
        var source = history.CardPlaysStarted.LastOrDefault()?.CardPlay.Card.Id.Entry;
        bool In(CardPile? pile) => pile != null && pending.Options.All(pile.Cards.Contains);
        // FromChooseACardScreen's new cards are in no pile. Discovery asks on the player's side; Knowledge Demon's curse
        // (no skip) on the enemy's, and stays "deck".
        bool generated = CombatManager.Instance.DebugOnlyGetState()?.CurrentSide == CombatSide.Player && pending.Min == 0 && pending.Max == 1;
        string kind = In(pcs?.Hand) ? (pending.Multi ? "hand_multi" : "hand")
            : In(pcs?.DiscardPile) ? "discard" : In(pcs?.DrawPile) ? "draw" : pcs != null && generated ? "generated" : "deck";
        // The last card play started is this fight's, so it's the prompt's source only while it's still running.
        bool playing = history.CardPlaysStarted.Count() > history.CardPlaysFinished.Count();
        // A potion drunk through `potion <slot>` whose UsePotionAction is still running is the source, unless a card it
        // played asked (Distilled Chaos autoplays: that card is the source). Requiring the running action keeps a use
        // whose OnUse threw (no ExecutionFinished) from labelling later prompts.
        if (!playing && PotionInUse is { HasBeenRemovedFromState: true } potion
            && RunManager.Instance.ActionExecutor.CurrentlyRunningAction is UsePotionAction) source = potion.Id.Entry;
        // No card play in progress: a turn-start prompt, and Entropy is the only modeled one.
        else if (kind == "hand" && !playing && player.Creature.Powers.Any(p => p is EntropyPower)) source = "ENTROPY";
        // Toasty Mittens' turn-start exhaust (AfterPlayerTurnStart) is the only other turn-start hand prompt, after Entropy's.
        else if (kind == "hand" && !playing && player.Relics.Any(r => r is ToastyMittens)) source = "TOASTY_MITTENS";
        // ponytail: Armaments is the only modeled card asking FromHandForUpgrade; a Harmony tag on it if more do.
        else if (kind == "hand" && playing && source == "ARMAMENTS") kind = "upgrade";
        var hand = kind.StartsWith("hand") ? CombatHand(player) : null;
        return new
        {
            kind,
            source = pending.Source ?? source,
            options = Offered(pending).Select(c => c.Id.Entry).ToList(),
            upgraded = Offered(pending).Select(c => c.IsUpgraded).ToList(),  // per option: ids stay base ids for choose_discard
            // hand_multi: picks left, as the sim's. Gambler's Brew and Ashwater allow 999999999, which the sim reads as the
            // hand they were asked with (a hand never holds more than 10).
            left = pending.Multi ? (pending.Max > 10 ? pending.Options.Count : pending.Max) - pending.Picked.Count : (int?)null,
            // The hand slots on offer (Touch of Insanity offers only cards that cost energy), indices into /combat's hand.
            slots = hand?.Select((c, i) => (c, i)).Where(x => pending.Options.Contains(x.c)).Select(x => x.i).ToList(),
        };
    }

    // A relic's deck prompt hides the cards already picked (the sim's deck_choices leaves them out too).
    private static IEnumerable<CardModel> Offered(AgentSelector.Pending p) =>
        p.Source != null ? p.Options.Except(p.Picked) : p.Options;

    // The potion `potion <slot>` drank, until its OnUse finishes (ExecutionFinished); HasBeenRemovedFromState is set
    // once its use starts, so a queued or cancelled one is never a source. Choice() also needs its action running.
    internal static PotionModel? PotionInUse;

    internal static void Drinking(PotionModel potion)
    {
        PotionInUse = potion;
        potion.ExecutionFinished += _ => { if (PotionInUse == potion) PotionInUse = null; };
    }

    /// The reward buttons still on screen; `reward <index>` clicks one.
    internal static List<NRewardButton>? RewardButtons()
    {
        if (NOverlayStack.Instance?.Peek() is not NRewardsScreen screen) return null;
        return Field<List<Godot.Control>>(screen, "_rewardButtons")?.OfType<NRewardButton>().ToList();
    }

    // --- commands, all run on the main thread ------------------------------------------------------

    internal static object Exec(string verb, string[] parts)
    {
        int Arg(int i) => int.Parse(parts[i]);
        var rs = RunManager.Instance.DebugOnlyGetState() ?? throw new InvalidOperationException("not_in_run");
        var me = LocalContext.GetMe(rs) ?? throw new InvalidOperationException("no_player");
        switch (verb)
        {
            case "map":
            {
                var point = rs.Map.GetPoint(Arg(1), Arg(2)) ?? throw new InvalidOperationException("no_such_point");
                var vote = new MapVote { coord = point.coord, mapGenerationCount = RunManager.Instance.MapSelectionSynchronizer.MapGenerationCount };
                RunManager.Instance.ActionQueueSynchronizer.RequestEnqueue(
                    new VoteForMapCoordAction(me, new MapLocation(rs.CurrentMapCoord, rs.CurrentActIndex), vote));
                break;
            }
            case "reward":
                (RewardButtons() ?? throw new InvalidOperationException("no_rewards"))[Arg(1)].ForceClick();
                break;
            case "pick":
            {
                if (NOverlayStack.Instance?.Peek() is not NCardRewardSelectionScreen screen)
                    throw new InvalidOperationException("no_card_reward");
                Field<TaskCompletionSource<int?>>(screen, "_completionSource")!.SetResult(Arg(1));
                break;
            }
            case "close_map": // for live_check: the debug `event` and `room` commands leave the map open
                NMapScreen.Instance?.Close();
                break;
            case "proceed":
                Proceed();
                break;
            case "option": // an event option; `event <ID>` stays the dev console's
            {
                var ev = ((EventRoom)rs.CurrentRoom!).LocalMutableEvent;
                if (ev.IsFinished && ev.CurrentOptions.Count == 0) TaskHelper.RunSafely(NEventRoom.Proceed());
                else NEventRoom.Instance!.OptionButtonClicked(ev.CurrentOptions[Arg(1)], Arg(1));
                break;
            }
            case "rest": // rest <OPTION> [deck index]: SMITH's card answers its prompt (FromDeckForUpgrade)
            {
                var option = RunManager.Instance.RestSiteSynchronizer.GetLocalOptions()
                    .FirstOrDefault(o => o.OptionId == parts[1] && o.IsEnabled) ?? throw new InvalidOperationException("no_such_option");
                CardModel? card = null;
                if (parts.Length > 2)
                {
                    card = me.Deck.Cards[Arg(2)];
                    if (!card.IsUpgradable) throw new InvalidOperationException("not_upgradable");
                }
                AgentSelector.Next = card;
                TaskHelper.RunSafely(Rest(option));
                break;
            }
            case "chest":
            {
                var chest = Field<NButton>(NRun.Instance!.TreasureRoom!, "_chestButton");
                chest!.ForceClick();
                break;
            }
            case "chest_relic":
                RunManager.Instance.TreasureRoomRelicSynchronizer.PickRelicLocally(Arg(1));
                break;
            case "buy":
                Buy(rs, parts[1], parts.Length > 2 ? Arg(2) : 0);
                break;
            case "drop_potion":
            {
                var potion = me.PotionSlots[Arg(1)] ?? throw new InvalidOperationException("empty_slot");
                if (PotionInUse == potion) PotionInUse = null;  // a use that was cancelled: Discard also sets HasBeenRemovedFromState
                TaskHelper.RunSafely(PotionCmd.Discard(potion));
                break;
            }
            case "choose": // hand index, as in the sim (a multi-pick's hand leaves out the picks so far)
            {
                var pending = AgentSelector.Current ?? throw new InvalidOperationException("no_prompt");
                var hand = CombatHand(me);
                var left = pending.Options.Except(pending.Picked).ToList();
                int i = Arg(1);
                // A hand slot the prompt doesn't offer takes its first option; the env's mask opens only `slots`.
                var card = i < hand.Count && left.Contains(hand[i]) ? hand[i] : left[0];
                if (!pending.Multi)
                {
                    Resolve(card);
                    break;
                }
                pending.Picked.Add(card);
                if (pending.Picked.Count >= pending.Max || left.Count == 1)
                    Finish(pending.Picked);  // as the sim: it ends at its max, or once the hand is empty
                break;
            }
            case "choose_discard": // card id, as in the sim: a plain copy first, else an upgraded one
            {
                var copies = AgentSelector.Current!.Options.Where(c => c.Id.Entry == parts[1]).ToList();
                Resolve(copies.FirstOrDefault(c => !c.IsUpgraded) ?? copies.First());
                break;
            }
            case "choose_draw": // the same, but the bottom-most copy, as the sim (FromCombatPile keeps the pile's top-first order per id)
            {
                var copies = AgentSelector.Current!.Options.Where(c => c.Id.Entry == parts[1]).ToList();
                Resolve(copies.LastOrDefault(c => !c.IsUpgraded) ?? copies.Last());
                break;
            }
            case "choose_option":
            case "choose_generated":
                Resolve(AgentSelector.Current!.Options[Arg(1)]);
                break;
            case "choose_deck": // a relic's deck prompt: Choice's option index, one pick at a time; ends at its max or when none are left
            {
                var pending = AgentSelector.Current ?? throw new InvalidOperationException("no_prompt");
                var left = Offered(pending).ToList();
                pending.Picked.Add(left[Arg(1)]);
                if (pending.Picked.Count >= pending.Max || left.Count == 1) Finish(pending.Picked);
                break;
            }
            case "choose_done": // ends a multi-pick with the picks so far
            {
                var pending = AgentSelector.Current ?? throw new InvalidOperationException("no_prompt");
                if (!pending.Multi) throw new InvalidOperationException("not_multi");
                Finish(pending.Picked);
                break;
            }
            case "choose_skip": // a prompt that allows no pick (Discovery's canSkip)
            {
                var pending = AgentSelector.Current ?? throw new InvalidOperationException("no_prompt");
                if (pending.Min > 0) throw new InvalidOperationException("not_skippable");
                Finish(new List<CardModel>());
                break;
            }
            case "upgrade_deck": // a deck card by id, as Smith does; the dev console's `upgrade` takes hand cards only
            {
                var card = me.Deck.Cards.FirstOrDefault(c => c.Id.Entry == parts[1] && c.IsUpgradable)
                    ?? throw new InvalidOperationException("no_upgradable_card");
                CardCmd.Upgrade(card, CardPreviewStyle.None);
                break;
            }
            default:
                throw new InvalidOperationException("unknown_command");
        }
        return new { ok = true };
    }

    // What NRestSiteButton.SelectOption does, minus its button states.
    private static async Task Rest(MegaCrit.Sts2.Core.Entities.RestSite.RestSiteOption option)
    {
        var sync = RunManager.Instance.RestSiteSynchronizer;
        try
        {
            if (await sync.ChooseLocalOption(sync.GetLocalOptions().ToList().IndexOf(option)))
                NRestSiteRoom.Instance?.AfterSelectingOption(option);
        }
        finally
        {
            AgentSelector.Next = null;  // unused (LIFT/DIG given an index, or a failed Smith): never answer a later prompt
        }
    }

    private static void Resolve(CardModel card)
    {
        var pending = AgentSelector.Current!;
        var picked = new List<CardModel> { card };
        picked.AddRange(pending.Options.Where(c => c != card).Take(Math.Max(0, pending.Min - 1)));
        Finish(picked);
    }

    private static void Finish(List<CardModel> picked)
    {
        var pending = AgentSelector.Current!;
        AgentSelector.Current = null;
        pending.Done.SetResult(picked);
    }

    /// The hand as /combat shows it: a multi-pick's picks so far are out of it, as in the sim.
    internal static List<CardModel> CombatHand(Player player) =>
        player.PlayerCombatState!.Hand.Cards.Except(AgentSelector.Current?.Picked ?? new List<CardModel>()).ToList();

    private static void Proceed()
    {
        if (NOverlayStack.Instance?.Peek() is NRewardsScreen screen)
        {
            Field<NProceedButton>(screen, "_proceedButton")!.ForceClick();
            return;
        }
        if (NRun.Instance?.TreasureRoom is { } treasure)
        {
            treasure.ProceedButton.ForceClick();
            return;
        }
        NMapScreen.Instance!.Open();  // what the rest site and shop buttons do, minus the shop's first-visit tutorial
    }

    private static void Buy(RunState rs, string what, int i)
    {
        var inv = ((MerchantRoom)rs.CurrentRoom!).GetLocalInventory();
        Task<bool> task = what switch
        {
            "card" => inv.CardEntries.ElementAt(i).OnTryPurchaseWrapper(inv),  // 0-4 character, 5-6 colorless
            "relic" => inv.RelicEntries[i].OnTryPurchaseWrapper(inv),
            "potion" => inv.PotionEntries[i].OnTryPurchaseWrapper(inv),
            "removal" => inv.CardRemovalEntry!.OnTryPurchaseWrapper(inv),
            _ => throw new InvalidOperationException("usage: buy card|relic|potion|removal [index]"),
        };
        TaskHelper.RunSafely(task);
    }
}
