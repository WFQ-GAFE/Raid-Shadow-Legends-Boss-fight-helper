from __future__ import annotations

import random

import daily_ui
import net_guard
from daily_ui import ERROR_BOX, REQUEST_UI_POKE, REQUEST_UI_PROBE, VIEW_LIST, Navigator, UiStop, class_hash
from net_guard import LOOK, NET_RETRY, RESEND, NetGuard

CONNECTION = 'GameCmd [ CmdException "t":FinishBattle "l":1835 "c":ReadResponse "s":Error "a":False ]'
NO_RESPONSE = 'GameCmd [ ClientLogicException "l":NoResponseInCache "f":True ]'
QUICK = "QuickBattleFinishArena3X3OverlayContext"
OTHER_SESSION = 'AutoRefreshCmd [ ClientLogicException "l":AnotherUserSessionIsActive "f":True ]'


class Client:
    """A game client whose battle finish failed (test account B, 2026-12-19): the connection error box, its
    再次尝试 answered with NoResponseInCache, then 继续 and a new finish request."""

    def __init__(self, box=None, failed=True, retry_works=False, resend_works=True, quick=None):
        self.now = 0.0
        self.quick = quick  # a quick battle's result window: whether its results are ready (None: none open)
        self.quick_closed = 0
        self.box = box  # (error, [(title, type), ...]) or None
        self.failed = failed
        self.retry_works, self.resend_works = retry_works, resend_works
        self.pressed: list[str] = []
        self.resends = 0

    def clock(self):
        return self.now

    def context(self, path):
        error, buttons = self.box
        if not path:
            return {"class": ERROR_BOX, "commands": ["OutOfFrameClick", "CrossAction", "CopyErrorInfo"],
                    "values": {"TitleText": "连接错误", "ErrorData": error},
                    "children": [{"i": 0, "name": "CheckBox"}, {"i": 1, "name": "Buttons", "count": len(buttons)}]}
        title, kind = buttons[path[1]]
        return {"class": "MessageBoxButtonContext", "commands": ["OnClick"],
                "values": {"Type": kind, "Title": title}, "children": []}

    def ask(self, kind, ids, timeout):
        if kind == NET_RETRY:
            if ids == [RESEND]:
                self.resends += 1
                if self.resend_works:
                    self.failed = False
                return {"retry": "resent"}
            assert ids == [LOOK], ids
            return {"battleView": {"failed": self.failed, "cmdStatus": 10, "cmdState": 13,
                                   "command": {"RequestId": 94}}}
        if kind == REQUEST_UI_PROBE and ids == [VIEW_LIST]:
            return {"status": "captured", "views": [{"n": 0, "class": "UserResourceContext"},
                                                    *([{"n": 1, "class": ERROR_BOX}] if self.box else []),
                                                    *([{"n": 2, "class": QUICK}] if self.quick is not None else [])]}
        if ids[0] == 1002:
            assert self.quick is not None, ids
            if kind == REQUEST_UI_PROBE:
                assert ids[1] == 2, "the results are read one level down"
                return {"status": "captured", "context": {
                    "class": QUICK, "commands": ["Close", "PlayQuickBattle"], "values": {},
                    "children": [{"i": index, "name": f"Battle{index + 1}", "context": {
                        "class": "QuickBattleArena3x3ResultContext",
                        "values": {"ResultIsReady": self.quick, "BattleNumber": index + 1}}} for index in range(3)]}}
            assert kind == REQUEST_UI_POKE and ids[1] == 1 and ids[-1] == class_hash(QUICK), ids
            self.quick, self.quick_closed = None, self.quick_closed + 1
            return {"status": "pressed"}
        assert ids[0] == 1001 and self.box, ids
        if kind == REQUEST_UI_PROBE:
            return {"status": "captured", "context": self.context([value - 1 for value in ids[2:]])}
        if kind == REQUEST_UI_POKE:
            path = [value - 1 for value in ids[2:-1]]
            context = self.context(path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            title = context["values"]["Title"]
            self.pressed.append(title)
            if title == "再次尝试":
                # The server lost its answer: the same request can never succeed.
                self.box = None if self.retry_works else (NO_RESPONSE, [("继续", 1), ("支持", 0)])
                if self.retry_works:
                    self.failed = False
            else:
                self.box = None
            return {"status": "pressed"}
        raise AssertionError(kind)


def guard_for(clients: dict[int, Client], log: list[str], daily=()):
    game = next(iter(clients.values()))
    return NetGuard(lambda: [(pid, f"acc{pid}") for pid in clients], lambda pid: clients[pid].ask,
                    lambda pid: pid in daily, log.append, clock=game.clock, wall=lambda: 1_000_000 + game.now)


def passes(guard: NetGuard, game: Client, count: int, seconds: float = 10.0) -> None:
    for _ in range(count):
        guard.pass_once()
        game.now += seconds


def connection_box():
    return (CONNECTION, [("重新登录", 0), ("再次尝试", 1)])


def test_a_lost_battle_result_goes_retry_continue_resend_and_recovers() -> None:
    game, log = Client(box=connection_box()), []
    passes(guard_for({7: game}, log), game, 4)
    assert game.pressed == ["再次尝试", "继续"] and game.resends == 1 and not game.failed
    assert [line.split(" ")[0] for line in log] == ["net_guard_retry", "net_guard_continue", "net_guard_resend",
                                                    "net_guard_recovered"]
    assert log[0].endswith("| " + CONNECTION) and "acc7(7)" in log[0]


def test_a_retry_that_works_needs_no_resend() -> None:
    game, log = Client(box=connection_box(), retry_works=True), []
    passes(guard_for({7: game}, log), game, 3)
    assert game.pressed == ["再次尝试"] and game.resends == 0
    assert [line.split(" ")[0] for line in log] == ["net_guard_retry", "net_guard_recovered"]


def test_a_finish_that_failed_without_a_box_is_sent_again_after_two_passes() -> None:
    game, log = Client(), []
    guard = guard_for({7: game}, log)
    passes(guard, game, 1)
    assert game.resends == 0
    passes(guard, game, 2)
    assert game.resends == 1 and log[-1].startswith("net_guard_recovered")


def test_resends_wait_longer_each_time_while_the_network_is_down() -> None:
    game, log = Client(resend_works=False), []
    guard = guard_for({7: game}, log)
    passes(guard, game, 2, seconds=1.0)  # pass 2: the first resend, at once
    assert game.resends == 1
    passes(guard, game, 14, seconds=1.0)  # the second waits 15 s
    assert game.resends == 1
    passes(guard, game, 1, seconds=1.0)
    assert game.resends == 2


def test_a_healthy_client_is_only_looked_at() -> None:
    game, log = Client(failed=False), []
    passes(guard_for({7: game}, log), game, 5)
    assert game.pressed == [] and game.resends == 0 and log == []


def test_relogin_is_never_pressed_and_other_boxes_are_logged_once() -> None:
    # Signed in elsewhere (test account C, 2026-12-20 03:26): 重新登录 / 支持, whatever the gold one is.
    game, log = Client(box=(OTHER_SESSION, [("重新登录", 1), ("支持", 0)]), failed=True), []
    passes(guard_for({7: game}, log), game, 6)
    assert game.pressed == [] and game.resends == 0
    assert len(log) == 1 and log[0].startswith("net_guard_box_left acc7(7)") and "AnotherUserSessionIsActive" in log[0]


def test_a_gold_relogin_in_the_connection_box_is_not_taken_for_retry() -> None:
    game, log = Client(box=(CONNECTION, [("重新登录", 1), ("支持", 0)])), []
    passes(guard_for({7: game}, log), game, 3)
    assert game.pressed == []


def test_an_english_client_is_answered_by_the_buttons_colour() -> None:
    game, log = Client(box=(CONNECTION, [("Log in", 0), ("Reconnect", 1)]), retry_works=True), []
    passes(guard_for({7: game}, log), game, 2)
    assert game.pressed == ["Reconnect"]


def test_a_daily_run_answers_its_box_first() -> None:
    game, log = Client(box=connection_box()), []
    guard = guard_for({7: game}, log, daily={7})
    passes(guard, game, 6)  # 50 s: the daily run's turn
    assert game.pressed == []
    passes(guard, game, 2)
    assert game.pressed[:1] == ["再次尝试"]


def test_a_client_that_fails_to_answer_does_not_stop_the_others() -> None:
    broken, game, log = Client(), Client(), []

    def fails(kind, ids, timeout):
        raise RuntimeError("timeout")

    broken.ask = fails
    clients = {1: broken, 2: game}
    guard = NetGuard(lambda: [(1, "a"), (2, "b")], lambda pid: clients[pid].ask, lambda pid: False, log.append,
                     clock=game.clock)
    passes(guard, game, 3)
    assert game.resends == 1 and any(line.startswith("net_guard_check_failed a(1)") for line in log)
    clients.pop(1)
    guard.clients = lambda: [(2, "b")]
    guard.pass_once()
    assert list(guard.watches) == [2]


def test_the_daily_box_answer_never_presses_a_gold_relogin() -> None:
    game, log = Client(box=(OTHER_SESSION, [("重新登录", daily_ui.RETRY_BUTTON), ("支持", 0)])), []
    nav = Navigator(game.ask, log=log.append, sleep=lambda seconds: None, clock=game.clock, rng=random.Random(1))
    try:
        nav.clear_error_box()
    except UiStop as stop:
        assert str(stop) == "connection_error"
    else:
        raise AssertionError("no stop")
    assert game.pressed == []


def test_module_titles_stay_shared() -> None:
    assert net_guard.RELOGIN_TITLES is daily_ui.RELOGIN_TITLES and "重新登录" in net_guard.RELOGIN_TITLES


def test_the_window_sees_the_retries_then_the_recovery_for_ten_minutes() -> None:
    game, log = Client(box=connection_box()), []
    guard = guard_for({7: game}, log)
    assert guard.snapshot() == {}
    passes(guard, game, 1)  # 再次尝试 pressed
    assert guard.snapshot() == {"7": {"state": "retrying", "since": 1_000_000, "tries": 1}}
    passes(guard, game, 2)  # 继续, then the resend
    assert guard.snapshot()["7"] == {"state": "retrying", "since": 1_000_000, "tries": 2}
    passes(guard, game, 1)  # recovered at 1_000_030
    assert guard.snapshot() == {"7": {"state": "recovered", "tries": 2, "at": 1_000_030}}
    game.now += net_guard.RECOVERED_SHOWN
    assert guard.snapshot() == {}


def test_a_box_the_daily_run_answered_shows_as_recovered_and_a_gone_client_as_nothing() -> None:
    game, log = Client(box=connection_box(), retry_works=True), []
    guard = guard_for({7: game}, log, daily={7})
    passes(guard, game, 1)
    assert guard.snapshot()["7"]["state"] == "retrying" and game.pressed == []
    game.box, game.failed = None, False  # the daily run pressed 再次尝试 and it went through
    passes(guard, game, 1)
    assert guard.snapshot()["7"]["state"] == "recovered" and guard.snapshot()["7"]["tries"] == 0
    guard.clients = lambda: []
    guard.pass_once()
    assert guard.snapshot() == {}


def test_a_healthy_client_and_an_other_box_show_nothing() -> None:
    game, log = Client(failed=False), []
    guard = guard_for({7: game}, log)
    passes(guard, game, 3)
    other = Client(box=(OTHER_SESSION, [("重新登录", 1), ("支持", 0)]), failed=False)
    guard2 = guard_for({8: other}, log)
    passes(guard2, other, 3)
    assert guard.snapshot() == {} and guard2.snapshot() == {}


def test_a_lost_answer_box_without_a_battle_view_is_continued() -> None:
    """test account A 2026-12-21: a 3v3 arena quick battle's finish failed; 再次尝试 got NoResponseInCache and
    the box (继续/支持) stayed: there is no battle view. Its 继续 is pressed, never 支持."""
    game, log = Client(box=(NO_RESPONSE, [("继续", 1), ("支持", 0)]), failed=False), []
    passes(guard_for({7: game}, log), game, 2)
    assert game.pressed == ["继续"] and game.resends == 0
    assert [line.split(" ")[0] for line in log] == ["net_guard_continue", "net_guard_recovered"]


def test_a_quick_battle_window_without_its_result_is_closed_after_three_passes() -> None:
    """After 继续 the 3v3 quick battle window waited for three results that never came, with nothing in
    the request queue: closed as a player closes it, so the daily run goes on."""
    game, log = Client(failed=False, quick=False), []
    guard = guard_for({7: game}, log)
    passes(guard, game, 2)
    assert game.quick_closed == 0
    assert guard.snapshot()["7"]["state"] == "retrying"  # shown from the second pass
    passes(guard, game, 2)
    assert game.quick_closed == 1 and log[0].startswith("net_guard_quick_closed acc7(7) " + QUICK + " pressed=True")
    assert log[-1].startswith("net_guard_recovered")
    # A quick battle being played: its result came; and one whose result is ready: left alone.
    for quick in (True,):
        game, log = Client(failed=False, quick=quick), []
        passes(guard_for({7: game}, log), game, 5)
        assert game.quick_closed == 0 and not log
    game, log = Client(failed=False, quick=False), []
    guard = guard_for({7: game}, log)
    passes(guard, game, 1)
    game.quick = True
    passes(guard, game, 4)
    assert game.quick_closed == 0 and not log
