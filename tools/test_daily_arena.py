from __future__ import annotations

import copy
import tempfile
from pathlib import Path

import daily_rules
import random

from daily_arena import (CLASSIC, CLASSIC_BATTLES, CLASSIC_WINS, LOST, PAUSE_CHOOSE, PAUSE_LOOK, PAUSE_RESULT,
                         REQUEST_ARENA_OPEN, REQUEST_ARENA_REFRESH, REQUEST_ARENA_START, REQUEST_ARENA_STATE,
                         REQUEST_ARENA_UI, TAG, TAG_BATTLES, UI_CONTINUE, UI_LIST, UI_REFRESH, WON, DailyArena, arena_ids,
                         arena_quests, choose_targets, stronger_targets)


def opponent(opponent_id, heroes, power, *, status=0, cooldown=False, multi=None):
    teams = heroes if isinstance(heroes, list) else [heroes]
    return {"id": opponent_id, "status": status, "teams": teams, "multi": multi or [], "power": power,
            "cooldown": cooldown}


RULE = daily_rules.default_arena()


def test_opponents_are_picked_fewest_champions_first_then_lowest_power() -> None:
    pool = [opponent(1, 4, 50_000), opponent(2, 3, 90_000), opponent(3, 3, 60_000), opponent(4, 2, 200_000)]
    assert [o["id"] for o in choose_targets(pool, RULE, {})] == [4, 3, 2, 1]
    power_first = {**RULE, "order": [{"key": "lowestPower", "on": True}, {"key": "fewestHeroes", "on": True}]}
    assert [o["id"] for o in choose_targets(pool, power_first, {})] == [1, 3, 2, 4]
    game_order = {**RULE, "order": [{"key": "fewestHeroes", "on": False}, {"key": "lowestPower", "on": False}]}
    assert [o["id"] for o in choose_targets(pool, game_order, {})] == [1, 2, 3, 4]


def test_beaten_lost_and_cooling_opponents_are_skipped() -> None:
    pool = [opponent(1, 1, 10, status=WON), opponent(2, 1, 20, status=LOST), opponent(3, 1, 30, cooldown=True),
            opponent(4, 2, 40), opponent(5, 2, 50)]
    assert [o["id"] for o in choose_targets(pool, RULE, {})] == [4, 5]
    assert [o["id"] for o in choose_targets(pool, RULE, {4: 1})] == [5]          # tried once: the next one
    two_tries = {**RULE, "tries": 2}
    assert [o["id"] for o in choose_targets(pool, two_tries, {})] == [2, 4, 5]  # one more try after a loss
    # Tag Team: three rounds; two lost rounds lose the battle.
    tag = [opponent(6, [3, 4, 4], 300, multi=[LOST, LOST]), opponent(7, [4, 4, 4], 400, multi=[WON, WON])]
    assert choose_targets(tag, RULE, {}) == []


def test_opponents_stronger_than_our_team_are_left_out() -> None:
    pool = [opponent(1, 2, 90_000), opponent(2, 3, 40_000), opponent(3, 4, 60_000), opponent(4, 1, 70_000, status=LOST)]
    assert [o["id"] for o in choose_targets(pool, RULE, {})] == [1, 2, 3]          # our power not known yet
    assert [o["id"] for o in choose_targets(pool, RULE, {}, 60_000)] == [2, 3]     # equal power is fought
    assert [o["id"] for o in stronger_targets(pool, RULE, {}, 60_000)] == [1]      # lost ones stay out
    off = {**RULE, "skipStronger": False}
    assert [o["id"] for o in choose_targets(pool, off, {}, 60_000)] == [1, 2, 3]
    assert stronger_targets(pool, off, {}, 60_000) == []


def test_opponent_ids_survive_the_request_encoding() -> None:
    for value in (1, 0x3FFFFFFF, 0x40000000, 123_456_789_012, (1 << 59) + 5):
        mode, low, high = arena_ids(CLASSIC, value)
        assert mode == CLASSIC and 0 < low <= 0x7FFFFFFF and 0 < high <= 0x7FFFFFFF
        assert (low - 1) | ((high - 1) << 30) == value  # the agent's arena_opponent_id


def test_rules_are_normalized_and_saved() -> None:
    assert daily_rules.load(Path(tempfile.gettempdir()) / "missing-daily-rules.json") == daily_rules.defaults()
    rules = daily_rules.normalize({"arena": {"classic": {"enabled": False, "tries": 9, "freeRefreshes": -1,
                                                         "order": [{"key": "lowestPower", "on": False}, {"key": "x"}]}}})
    classic = rules["arena"]["classic"]
    assert classic["enabled"] is False and classic["tries"] == 5 and classic["freeRefreshes"] == 0
    assert classic["order"] == [{"key": "lowestPower", "on": False}, {"key": "fewestHeroes", "on": True}]
    assert classic["skipStronger"] is True and classic["fallback"] == "stop"  # the defaults
    assert classic["allTokens"] is True  # every token of the day played (the user, 2026-12-18)
    assert daily_rules.normalize({"arena": {"tag": {"allTokens": False}}})["arena"]["tag"]["allTokens"] is False
    assert rules["arena"]["tag"] == daily_rules.default_arena()
    tag = daily_rules.normalize({"arena": {"tag": {"skipStronger": False, "fallback": "weakest"}}})["arena"]["tag"]
    assert tag["skipStronger"] is False and tag["fallback"] == "weakest"
    assert daily_rules.normalize({"arena": {"tag": {"fallback": "gems"}}})["arena"]["tag"]["fallback"] == "stop"
    # Every quest is taken over unless its box was unticked.
    quests = daily_rules.normalize({"quests": {"110100": False, "5362004": True, "x": False, "1": "no"}})
    assert quests["quests"] == {"110100": False, "5362004": True}
    assert not daily_rules.quest_on(quests, 110100) and daily_rules.quest_on(quests, 5362004)
    assert daily_rules.quest_on(quests, 110101) and daily_rules.quest_on(daily_rules.defaults(), 110100)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "config" / "daily-rules.json"
        assert daily_rules.save(path, rules) == rules and daily_rules.load(path) == rules


def row(quest_id, prototype, done, required, status="open", plan="arena"):
    return {"questId": quest_id, "prototypeId": prototype, "name": f"q{prototype}", "done": done,
            "required": required, "status": status, "plan": plan}


class ArenaGame:
    """A fake game: the arena lists, one battle per start, results in the given order, and the
    screens a player moves through (elsewhere, list, selection, battle, the result pages)."""

    def __init__(self, rows, opponents, *, results, tokens=10, refresh_at=0.0, new_list=None, refusals=None,
                 our_power=1_000_000, quick=False, quick_battle=False, screen_delay=0.0, shows_battle=True):
        self.now = 0.0
        self.rows = {r["questId"]: dict(r) for r in rows}
        self.lists = {CLASSIC: copy.deepcopy(opponents), TAG: copy.deepcopy(opponents)}
        self.results = list(results)
        self.tokens = tokens
        self.refresh_at = refresh_at
        self.new_list = new_list
        self.refusals = refusals or {}
        self.calls = []
        self.pending = None
        self.waits = 1
        self.our_power = our_power
        self.ui = "elsewhere"
        self.quick = quick  # a quick battle: the list never shows the result, only the result screen
        self.quick_battle = quick_battle  # no battle screen: the list stays in front while it runs
        self.shows_battle = shows_battle  # live 2026-12-18: a quick battle never reads as a battle
        self.screen_delay = screen_delay  # the result screen comes this long after the progress
        self.delayed = None
        self.last_result = 0
        self.screens = []  # (time, screen) as they came up

    def sleep(self, seconds):
        self.now += seconds
        if self.delayed and self.now >= self.delayed[0]:
            self.show(self.delayed[1])
            self.delayed = None
        if self.pending and self.now >= self.pending[3]:
            mode, opponent_id, result, _ = self.pending
            self.last_result = result
            for item in self.lists[mode]:
                if item["id"] == opponent_id and not self.quick:
                    item["status"] = result
            for quest in self.rows.values():
                counts = quest["prototypeId"] in (CLASSIC_BATTLES, TAG_BATTLES) or result == WON
                same_arena = (quest["prototypeId"] == TAG_BATTLES) == (mode == TAG)
                if counts and same_arena and quest["status"] == "open":
                    quest["done"] = min(quest["required"], quest["done"] + 1)
                    if quest["done"] >= quest["required"]:
                        quest["status"] = "claimable"
            self.pending = None
            result_screen = "result0" if mode == CLASSIC else "tagresult"
            if self.screen_delay:
                self.delayed = (self.now + self.screen_delay, result_screen)
            else:
                self.show(result_screen)

    def show(self, screen):
        self.ui = screen
        self.screens.append((self.now, screen))

    def screen(self):
        return {"list": self.ui == "list", "listLoading": False, "listMs": 0,
                "result": self.ui in ("result0", "result1", "tagresult"), "resultMs": 0,
                "resultPage": 1 if self.ui == "result1" else 0,
                "reward": self.ui == "tagreward", "rewardMs": 0, "selection": self.ui == "selection",
                "resultWon": (1 if self.last_result == WON else 0)
                if self.ui in ("result0", "result1", "tagresult", "tagreward") else -1}

    def clock(self):
        return self.now

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), \
            f"the agent request rule (inject_probe): {ids}"
        self.calls.append((kind, list(ids)))
        mode = ids[0]
        if kind == REQUEST_ARENA_STATE:
            return {"status": "captured", "mode": mode, "tokens": self.tokens,
                    "freeRefreshSeconds": max(0, int(self.refresh_at - self.now)),
                    "battle": {"active": self.pending is not None and self.shows_battle}, "screen": self.screen(),
                    "opponents": copy.deepcopy(self.lists[mode])}
        if kind == REQUEST_ARENA_UI:
            if ids[1] == UI_LIST:
                self.show("list")
                return {"status": "opened"}
            if ids[1] == UI_REFRESH:  # the list's own button, free only
                if self.ui != "list":
                    return {"status": "rejected", "reason": "list_not_open"}
                if self.now < self.refresh_at:
                    return {"status": "rejected", "reason": "not_free"}
                if self.new_list is not None:
                    self.lists[mode] = copy.deepcopy(self.new_list)
                return {"status": "pressed"}
            following = {"result0": "result1", "result1": "list", "tagresult": "tagreward", "tagreward": "list"}
            if self.ui not in following:
                return {"status": "rejected", "reason": "no_result"}
            self.show(following[self.ui])
            return {"status": "pressed"}
        opponent_id = (ids[1] - 1) | ((ids[2] - 1) << 30) if len(ids) >= 3 else None
        if kind == REQUEST_ARENA_OPEN:
            if self.ui != "list":
                return {"status": "rejected", "reason": "list_not_open"}
            self.show("selection")
            return {"status": "opened"}
        if kind == REQUEST_ARENA_START:
            if self.waits:
                self.waits -= 1
                return {"status": "waiting", "reason": "selection_not_open"}
            if opponent_id in self.refusals:
                return {"status": "rejected", "reason": self.refusals[opponent_id]}
            theirs = next(item["power"] for item in self.lists[mode] if item["id"] == opponent_id)
            powers = {"ourPower": self.our_power, "opponentPower": theirs}
            if ids[3] == 2 and theirs > self.our_power:
                self.show("list")  # the agent closes the team selection
                return {"status": "rejected", "reason": "opponent_stronger", **powers}
            if self.tokens <= 0:
                return {"status": "rejected", "reason": "not_enough_tokens"}
            self.tokens -= 1
            self.pending = (mode, opponent_id, self.results.pop(0), self.now + (3 if self.quick_battle else 20))
            self.show("list" if self.quick_battle else "battle")
            return {"status": "submitted", "heroIds": [1, 2, 3, 4], **powers}
        if kind == REQUEST_ARENA_REFRESH:
            if self.now < self.refresh_at:
                return {"status": "rejected", "reason": "not_free"}
            self.lists[mode] = copy.deepcopy(self.new_list or [])
            return {"status": "submitted"}
        raise AssertionError(kind)

    def read_board(self):
        return {"status": "captured", "daily": [r for r in self.rows.values() if r["prototypeId"] < 5000000],
                "advanced": [r for r in self.rows.values() if r["prototypeId"] >= 5000000],
                "battle": {"active": self.pending is not None and self.shows_battle}}

    def started_against(self):
        return [(ids[1] - 1) | ((ids[2] - 1) << 30) for kind, ids in self.calls if kind == REQUEST_ARENA_OPEN]


def quests_only(rules=None):
    """The rules with the tokens left after the quests not played (the quests alone)."""
    rules = copy.deepcopy(rules or {})
    arena = rules.setdefault("arena", {})
    for mode in ("classic", "tag"):
        arena[mode] = {**arena.get(mode, {}), "allTokens": False}
    return rules


def runner(game, rules=None, steps=None):
    return DailyArena(game.ask, game.read_board, quests_only(rules),
                      report=(steps.append if steps is not None else lambda s: None),
                      sleep=game.sleep, clock=game.clock, rng=random.Random(7))


def test_every_battle_goes_through_the_screens_at_a_players_pace() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 2)]
    game = ArenaGame(rows, [opponent(1, 4, 10), opponent(2, 4, 20)], results=[WON, LOST])
    runner(game).run(game.read_board())
    order = [screen for _, screen in game.screens]
    # Opened from elsewhere once; then each battle's two result pages, continued with their button.
    assert order == ["list", "selection", "battle", "result0", "result1", "list", "selection", "battle",
                     "result0", "result1", "list"]
    times = dict(enumerate(t for t, _ in game.screens))
    for index, screen in enumerate(order[:-1]):
        stay = times[index + 1] - times[index]
        if screen == "list":
            assert stay >= PAUSE_LOOK[0]
        elif screen == "selection":
            assert stay >= PAUSE_CHOOSE[0]
        elif screen.startswith("result"):
            assert stay >= PAUSE_RESULT[0]
    assert sum(1 for kind, ids in game.calls if kind == REQUEST_ARENA_UI and ids[1] == UI_LIST) == 1
    assert sum(1 for kind, ids in game.calls if kind == REQUEST_ARENA_UI and ids[1] == UI_CONTINUE) == 4


def test_a_quick_battle_is_counted_from_its_result_screen() -> None:
    rows = [row(1, TAG_BATTLES, 0, 2)]
    game = ArenaGame(rows, [opponent(1, [4, 4, 4], 10), opponent(2, [4, 4, 4], 20)], results=[WON, LOST], quick=True)
    results = runner(game).run(game.read_board())
    assert (results[0]["status"], results[0]["wins"], results[0]["losses"]) == ("done", 1, 1)


def test_a_quick_battle_waits_for_its_result_screen_before_the_next() -> None:
    rows = [row(1, TAG_BATTLES, 0, 2)]
    game = ArenaGame(rows, [opponent(1, [4, 4, 4], 10), opponent(2, [4, 4, 4], 20)], results=[WON, WON],
                     quick_battle=True, screen_delay=4.0)
    runner(game).run(game.read_board())
    assert [screen for _, screen in game.screens] == [
        "list", "selection", "list", "tagresult", "tagreward", "list",
        "selection", "list", "tagresult", "tagreward", "list"]


def test_tag_team_results_close_the_result_then_the_reward_screen() -> None:
    rows = [row(1, TAG_BATTLES, 0, 1)]
    game = ArenaGame(rows, [opponent(1, [4, 4, 4], 10)], results=[WON])
    runner(game).run(game.read_board())
    assert [screen for _, screen in game.screens][-3:] == ["tagresult", "tagreward", "list"]


def test_a_lost_opponent_is_not_tried_again_the_next_one_is() -> None:
    rows = [row(1, CLASSIC_WINS, 0, 2)]
    pool = [opponent(10, 4, 50_000), opponent(11, 2, 90_000), opponent(12, 3, 40_000)]
    game = ArenaGame(rows, pool, results=[LOST, WON, WON])
    steps = []
    results = runner(game, steps=steps).run(game.read_board())
    assert game.started_against() == [11, 12, 10]  # 11 lost once: then 12, then 10
    assert (results[0]["status"], results[0]["done"], results[0]["wins"], results[0]["losses"]) == ("done", 2, 2, 1)
    assert any(step["status"] == "running" and step["target"] == {"heroes": 2, "power": 90_000, "ours": 0}
               for step in steps)


def test_a_stronger_opponent_is_not_fought_and_our_power_is_kept() -> None:
    rows = [row(1, CLASSIC_WINS, 0, 2)]
    pool = [opponent(10, 2, 90_000), opponent(11, 3, 40_000), opponent(12, 4, 55_000), opponent(13, 1, 70_000)]
    game = ArenaGame(rows, pool, results=[WON, WON], our_power=60_000)
    steps = []
    results = runner(game, steps=steps).run(game.read_board())
    # 13 (one champion) is picked first while our power is unknown: refused, then the list is
    # chosen by our power and 10 (90 000) is never opened.
    assert game.started_against() == [13, 11, 12]
    assert (results[0]["status"], results[0]["done"]) == ("done", 2)
    assert any(step.get("target") == {"heroes": 3, "power": 40_000, "ours": 60_000} for step in steps)


def test_only_stronger_opponents_left_stop_or_the_weakest_is_fought() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 1)]
    pool = [opponent(1, 4, 50_000, status=LOST), opponent(2, 4, 95_000), opponent(3, 4, 80_000)]
    no_refresh = {"arena": {"classic": {**RULE, "freeRefreshes": 0}}}
    game = ArenaGame(rows, pool, results=[], our_power=60_000)
    assert [(r["status"], r["reason"]) for r in runner(game, no_refresh).run(game.read_board())] == [
        ("failed", "only_stronger")]
    weakest = {"arena": {"classic": {**RULE, "freeRefreshes": 0, "fallback": "weakest"}}}
    game = ArenaGame(rows, pool, results=[LOST], our_power=60_000)
    results = runner(game, weakest).run(game.read_board())
    assert results[0]["status"] == "done"
    started = [ids for kind, ids in game.calls if kind == REQUEST_ARENA_START]
    # Unknown power first: 3 (the lowest power) is refused as stronger; then only stronger ones
    # are left and the weakest of them, 3 again, is fought without the power check.
    assert game.started_against() == [3, 3] and [ids[3] for ids in started][-1] == 1 and started[0][3] == 2
    # The rule off: no power check at all.
    off = {"arena": {"classic": {**RULE, "skipStronger": False}}}
    game = ArenaGame(rows, pool, results=[WON], our_power=60_000)
    runner(game, off).run(game.read_board())
    assert game.started_against() == [3] and all(ids[3] == 1 for kind, ids in game.calls if kind == REQUEST_ARENA_START)


def test_battles_count_any_result_and_wins_only_wins() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 3), row(2, CLASSIC_WINS, 1, 2)]
    pool = [opponent(i, 4, 1000 * i) for i in range(1, 6)]
    game = ArenaGame(rows, pool, results=[LOST, WON, LOST])
    results = runner(game).run(game.read_board())
    assert {r["questId"]: (r["status"], r["done"]) for r in results} == {1: ("done", 3), 2: ("done", 2)}


def test_the_free_refresh_is_awaited_when_no_opponent_is_left() -> None:
    rows = [row(1, CLASSIC_WINS, 0, 1)]
    game = ArenaGame(rows, [opponent(1, 4, 100, status=LOST)], results=[WON], refresh_at=300.0,
                     new_list=[opponent(2, 4, 100)])
    steps = []
    results = runner(game, steps=steps).run(game.read_board())
    assert results[0]["status"] == "done" and game.started_against() == [2]
    assert any(step["status"] == "waiting" and step["reason"] == "free_refresh" for step in steps)
    assert game.now >= 300
    # No free refresh allowed: the quest stops with the reason.
    rules = {"arena": {"classic": {**RULE, "freeRefreshes": 0}}}
    game = ArenaGame(rows, [opponent(1, 4, 100, status=LOST)], results=[], refresh_at=300.0)
    assert [(r["status"], r["reason"]) for r in runner(game, rules).run(game.read_board())] == [("failed", "no_targets")]
    assert not any(kind == REQUEST_ARENA_UI and ids[1] == UI_REFRESH for kind, ids in game.calls)
    assert not any(kind == REQUEST_ARENA_REFRESH for kind, _ in game.calls)  # never the model command


def test_refusals_end_the_arena_or_only_skip_an_opponent() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 1)]
    game = ArenaGame(rows, [opponent(1, 1, 10), opponent(2, 4, 10)], results=[WON], refusals={1: "opponent_cooldown"})
    results = runner(game).run(game.read_board())
    assert results[0]["status"] == "done" and game.started_against() == [1, 2]
    game = ArenaGame(rows, [opponent(1, 1, 10)], results=[], refusals={1: "auto_battle_off"})
    assert [(r["status"], r["reason"]) for r in runner(game).run(game.read_board())] == [("failed", "auto_battle_off")]
    game = ArenaGame(rows, [opponent(1, 1, 10)], results=[], tokens=0)
    assert [(r["status"], r["reason"]) for r in runner(game).run(game.read_board())] == [("failed", "not_enough_tokens")]


def test_each_arena_follows_its_own_switch() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 1), row(2, TAG_BATTLES, 0, 1)]
    game = ArenaGame(rows, [opponent(1, [4, 4, 4], 10)], results=[WON])
    results = runner(game, {"arena": {"tag": {**RULE, "enabled": False}}}).run(game.read_board())
    assert {r["questId"]: (r["status"], r.get("reason")) for r in results} == {1: ("done", None),
                                                                              2: ("skipped", "arena_off")}
    assert arena_quests({"daily": [row(3, CLASSIC_WINS, 1, 1, status="claimable"), row(4, 110102, 0, 1, plan="battle")]}) == []
    assert runner(ArenaGame([], [], results=[])).run({"status": "captured", "daily": []}) == [
        {"step": "arena", "status": "nothing"}]


def test_a_quest_switched_off_on_the_board_is_not_played() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 1), row(2, CLASSIC_WINS, 0, 1)]
    game = ArenaGame(rows, [opponent(1, 4, 10)], results=[WON])
    results = runner(game, {"quests": {str(CLASSIC_WINS): False}}).run(game.read_board())
    assert {r["questId"]: (r["status"], r.get("reason")) for r in results} == {1: ("done", None),
                                                                              2: ("skipped", "quest_off")}


def test_the_agent_never_buys_tokens_or_refreshes_with_gems() -> None:
    """Arena starts use the dialog's StartBattle after the agent's own checks, never the Start
    button's refill offer; the list refresh is only the free one."""
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    start = source[source.index("void start_arena_battle(const BonusRequest& request) {"):]
    start = start[:start.index("\nvoid ", 10)]
    assert 'return finish("rejected", "price_needs_gems")' in start and "kResourceGem" in start
    assert 'return finish("rejected", "not_enough_tokens")' in start
    assert 'return finish("rejected", "auto_battle_off")' in start
    pressed = start.index('press_command(model, context, "StartBattle")')
    assert start.index('"not_enough_tokens"') < pressed and start.index('"opponent_stronger"') < pressed
    assert start.index('"BattleButtonEnabled"') < pressed
    # The team selection is opened only by the opponent's Start button on the list the player sees.
    opening = source[source.index("void open_arena_selection(const BonusRequest& request) {"):]
    opening = opening[:opening.index("\nvoid ", 10)]
    assert '"list_not_open"' in opening and '"OnStartClick"' in opening and "kViewHeroesSelectionArena" not in opening
    # Opponent power is the team power the arena list shows, not the account's TotalPower.
    power = source[source.index("long long arena_opponent_power("):]
    power = power[:power.index("\n}\n")]
    assert '"CombatPower"' in power and '"TotalPower"' not in source
    assert "TryOpenRefillResourcesPopup" not in source and "StartBattleClick" not in start
    refresh = source[source.index("void refresh_arena_opponents(const BonusRequest& request) {"):]
    refresh = refresh[:refresh.index("\nvoid ", 10)]
    assert '"FreeRefreshArenaOpponentsCmd"' in refresh and '"FreeRefreshArena3x3OpponentsCmd"' in refresh
    assert '"IsFree", 1' in refresh and refresh.index('"IsFree", 1') < refresh.index('"Execute"')
    # The list's refresh button (what the daily run uses): pressed only when it is free.
    ui = source[source.index("void arena_ui_step(const BonusRequest& request) {"):]
    ui = ui[:ui.index("\nvoid ", 10)]
    button = ui.index('const char* handler = mode == kArenaClassic ? "OnRefreshClick" : "RefreshClick";')
    assert ui.index('"_freeRefreshAvailable"') < button and ui.index('"IsFree", 1') < button
    assert '"RefreshArenaOpponentsCmd"' not in source and '"RefreshArena3x3OpponentsCmd"' not in source


def test_a_finished_arena_quest_is_claimed_at_once() -> None:
    rows = [row(1, CLASSIC_BATTLES, 0, 1)]
    game = ArenaGame(rows, [opponent(1, 4, 10), opponent(2, 4, 20)], results=[WON])
    claimed = []
    DailyArena(game.ask, game.read_board, quests_only(), sleep=game.sleep, clock=game.clock, rng=random.Random(7),
               on_done=lambda step: claimed.append(step["questId"]) or True).run(game.read_board())
    assert claimed == [1]


def test_a_free_refresh_that_leaves_the_list_as_it_was_is_reported() -> None:
    rows = [row(1, CLASSIC_WINS, 0, 1)]
    game = ArenaGame(rows, [opponent(1, 4, 100, status=LOST)], results=[], new_list=None)
    results = runner(game).run(game.read_board())
    assert [(r["status"], r["reason"]) for r in results] == [("failed", "refresh_not_shown")]


def every_token(rules=None):
    """The rules with every token played (the default): only the classic arena, for a fake game
    whose two arenas share one token count."""
    rules = copy.deepcopy(rules or {})
    rules.setdefault("arena", {}).setdefault("tag", {"enabled": False})
    return rules


def test_every_token_is_played_after_the_quests() -> None:
    """The quest needs two battles; the four tokens are all played, the quest claimed at its end and
    the tokens on a line of their own (the user, 2026-12-18: tokens refill with time)."""
    rows = [row(1, CLASSIC_BATTLES, 0, 2)]
    game = ArenaGame(rows, [opponent(n, 4, 10 * n) for n in range(1, 7)], results=[WON, LOST, WON, WON], tokens=4)
    claimed = []
    results = DailyArena(game.ask, game.read_board, every_token(), sleep=game.sleep, clock=game.clock,
                         rng=random.Random(7), on_done=lambda step: claimed.append(step["questId"]) or True
                         ).run(game.read_board())
    assert game.tokens == 0 and game.results == []
    quest, tokens = results
    assert (quest["questId"], quest["status"], quest["done"]) == (1, "done", 2)
    assert (tokens["questId"], tokens["status"], tokens["done"], tokens["wins"], tokens["losses"]) == \
        ("tokens-classic", "done", 4, 3, 1)
    assert claimed == [1]  # the tokens' line claims nothing


def test_tokens_are_played_without_an_arena_quest() -> None:
    game = ArenaGame([], [opponent(n, 4, 10 * n) for n in range(1, 4)], results=[WON, WON], tokens=2)
    results = runner_all(game)
    assert [(r["questId"], r["status"], r["done"]) for r in results] == [("tokens-classic", "done", 2)]


def test_no_token_and_no_quest_is_nothing_to_do() -> None:
    game = ArenaGame([], [opponent(1, 4, 10)], results=[], tokens=0)
    assert [r["status"] for r in runner_all(game)] == ["nothing"]


def test_tokens_left_with_only_stronger_opponents_end_skipped() -> None:
    """Only stronger opponents left (the rule skips them): the tokens' line ends skipped, so no other
    pass comes for it."""
    game = ArenaGame([], [opponent(1, 4, 10), opponent(2, 4, 5_000_000)], results=[WON], tokens=5,
                     our_power=1_000)
    results = runner_all(game, {"arena": {"classic": {"freeRefreshes": 0}}})
    assert game.tokens == 4
    assert [(r["status"], r["reason"], r["done"]) for r in results] == [("skipped", "only_stronger", 1)]


def test_quick_token_battles_end_at_their_result_screen() -> None:
    """Live 2026-12-18 (test account B, Tag Team Arena): a quick battle never reads as a battle and the
    tokens' line moves no quest, so the wait ended "battle_not_started" under the result screen.
    The result screen says the battle is over."""
    game = ArenaGame([], [opponent(n, 4, 10 * n) for n in range(1, 4)], results=[WON, LOST], tokens=2,
                     quick_battle=True, shows_battle=False)
    results = runner_all(game)
    assert game.tokens == 0
    assert [(r["status"], r["done"], r["wins"], r["losses"]) for r in results] == [("done", 2, 1, 1)]


def runner_all(game, rules=None):
    return DailyArena(game.ask, game.read_board, every_token(rules), sleep=game.sleep, clock=game.clock,
                      rng=random.Random(7)).run(game.read_board())
