from __future__ import annotations

from pathlib import Path

from controller_manager import ControllerHub


class FakeManager:
    """A controller without a game: start, stop and a snapshot."""

    def __init__(self) -> None:
        self.running, self.mode, self.stops, self.closed = False, "chimera", 0, False
        self.logs = ["line"]

    def start(self, pid, account_name, user_id, boss_mode, **options) -> None:
        if self.running:
            raise RuntimeError("already running")
        self.running, self.mode = True, boss_mode

    def stop(self, pid) -> None:
        self.stops += 1
        self.running = False

    def snapshot(self, log_mode=None, after=None):
        return {"running": self.running, "bossMode": self.mode, "logs": list(self.logs)}

    def clear_logs(self, boss_mode) -> None:
        self.logs.clear()

    def request_shutdown(self) -> None:
        self.closed = True

    def shutdown(self, timeout=8.0) -> None:
        self.closed, self.running = True, False


def test_each_game_client_takes_over_on_its_own() -> None:
    hub = ControllerHub(FakeManager)
    hub.start(101, "A", 1, "hydra", config={})
    hub.start(202, "B", 2, "chimera", config={})
    assert hub.activities() == {101: "hydra", 202: "chimera"} and hub.running_pids() == [101, 202]
    assert hub.running(101) and hub.running(202) and not hub.running(303) and not hub.running(None)
    try:
        hub.start(101, "A", 1, "chimera")
    except RuntimeError:
        pass
    else:
        raise AssertionError("one takeover per game client")
    hub.stop(101)
    assert hub.activities() == {202: "chimera"}
    assert hub.manager(101).stops == 1 and hub.manager(202).stops == 0
    hub.stop(303)  # a client without a controller: nothing to stop
    assert hub.snapshot(303)["running"] is False and 303 not in hub.managers
    hub.clear_logs(202, "chimera")
    assert hub.snapshot(202)["logs"] == [] and hub.snapshot(101)["logs"] == ["line"]


def test_closing_stops_every_controller_and_refuses_new_ones() -> None:
    hub = ControllerHub(FakeManager)
    hub.start(1, "A", 1, "hydra")
    hub.start(2, "B", 2, "chimera")
    hub.shutdown(0.1)
    assert not hub.any_running() and all(manager.closed for manager in hub.managers.values()) and hub.idle.closed
    try:
        hub.start(3, "C", 3, "hydra")
    except RuntimeError:
        pass
    else:
        raise AssertionError("no takeover starts while the tool closes")


def test_a_game_client_runs_one_activity_at_a_time() -> None:
    """A takeover and the daily run drive the same game window: one refuses while the other runs."""
    source = (Path(__file__).resolve().parent / "chimera_web.py").read_text(encoding="utf-8")
    start = source[source.index("    def start(self, pid: int, boss_mode: str = \"chimera\")"):]
    start = start[:start.index("\n    def ", 10)]
    assert "self.daily_running(pid)" in start and "web.dailyRunning" in start
    route = source[source.index("if self.path == \"/api/daily-quests/run\":"):]
    route = route[:route.index("return\n")]
    assert "controller.running(pid)" in route and "web.takeoverRunning" in route
