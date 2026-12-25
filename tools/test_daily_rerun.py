"""The daily run again after a pass that something cut short (daily_rerun)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import daily_rerun  # noqa: E402
import daily_rules  # noqa: E402

RULE = daily_rules.default_rerun()


class Stop:
    """A Stop button: waits only count (no real time passes); set() ends the next wait."""

    def __init__(self, press_at_wait: int | None = None) -> None:
        self.waits: list[float] = []
        self.pressed = False
        self.press_at_wait = press_at_wait

    def is_set(self) -> bool:
        return self.pressed

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(float(timeout or 0))
        if self.press_at_wait is not None and len(self.waits) >= self.press_at_wait:
            self.pressed = True
        return self.pressed


def run(passes: list[Any], rule: dict[str, Any] | None = None, stop: Stop | None = None) -> dict[str, Any]:
    """daily_rerun.run with these pass outcomes in turn (a list of steps, or an exception)."""
    calls = {"passes": 0}
    lines: list[dict[str, Any]] = []
    log: list[str] = []
    errors: list[str | None] = []
    stop = stop or Stop()

    def one_pass() -> list[dict[str, Any]]:
        outcome = passes[min(calls["passes"], len(passes) - 1)]
        calls["passes"] += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def put(step: dict[str, Any]) -> None:
        lines.append(dict(step))

    after = daily_rerun.run(one_pass, lambda: rule or RULE, stop, put, log.append, on_error=errors.append,
                            now=lambda: 0.0)
    return {"passes": calls["passes"], "after": after, "lines": lines, "log": log, "errors": errors,
            "waits": stop.waits}


DONE = [{"step": "battle", "prototypeId": 110201, "status": "done"}]
UNKNOWN_SCREEN = [{"step": "resource", "prototypeId": 5366003, "status": "failed", "reason": "unknown_screen"}]
NO_ENERGY = [{"step": "battle", "prototypeId": 110201, "status": "failed", "reason": "not_enough_energy"},
             {"step": "battle", "prototypeId": 110202, "status": "skipped", "reason": "not_enough_energy"}]


def test_a_finished_run_is_not_run_again() -> None:
    result = run([DONE])
    assert (result["passes"], result["after"], result["lines"], result["waits"]) == (1, 0, [], [])


def test_quests_the_rules_or_the_account_ended_bring_no_other_pass() -> None:
    for reason in ("lost_battles", "not_finished", "no_keys", "no_fortress_keys", "climb_failures", "locked_today",
                   "quest_off", "rule_off", "stopped", "gem_option_on", "too_many_runs"):
        result = run([[{"step": "battle", "status": "failed", "reason": reason}]])
        assert result["passes"] == 1, reason
    for reason in ("no_shards", "not_enough_silver", "only_stronger", "no_gold_keys", "boss_floor_first"):
        result = run([[{"step": "resource", "status": "skipped", "reason": reason}]])
        assert result["passes"] == 1, reason


def test_a_screen_that_did_not_answer_brings_another_pass_after_a_short_wait() -> None:
    result = run([UNKNOWN_SCREEN, DONE])
    assert result["passes"] == 2
    assert result["waits"] == [daily_rerun.SOON_SECONDS]
    assert [line["status"] for line in result["lines"]] == ["waiting", "running", "done"]
    assert result["lines"][0]["reason"] == daily_rerun.SOON and result["lines"][0]["at"]
    assert any("daily_rerun_wait round=1 why=soon" in line and "5366003" in line for line in result["log"])


def test_a_pass_that_broke_off_is_run_again() -> None:
    result = run([TimeoutError("agent did not answer"), DONE])
    assert result["passes"] == 2
    assert result["errors"] == ["agent did not answer", None]
    assert any(line.startswith("daily_run_failed TimeoutError") for line in result["log"])


def test_energy_waits_the_rules_minutes() -> None:
    rule = {**RULE, "energyMinutes": 30}
    result = run([NO_ENERGY, DONE], rule=rule)
    assert result["waits"] == [30 * 60]
    assert result["lines"][0]["reason"] == daily_rerun.ENERGY


def test_a_busy_background_slot_waits_for_its_run() -> None:
    busy = [{"step": "crypts", "status": "skipped", "reason": "background_busy"}]
    result = run([busy, DONE])
    assert result["waits"] == [daily_rerun.BACKGROUND_SECONDS]


def test_the_short_wait_doubles_up_to_the_energy_wait_and_the_rounds_end_it() -> None:
    rule = {**RULE, "rounds": 5, "energyMinutes": 10}
    result = run([UNKNOWN_SCREEN], rule=rule)
    assert result["passes"] == 6 and result["after"] == 5
    assert result["waits"] == [120, 240, 480, 600, 600]
    assert result["lines"][-1] == {"step": "rerun", "status": "failed", "round": 5, "rounds": 5, "reason": "rounds_used"}


def test_the_longest_wait_of_the_reasons_is_taken() -> None:
    result = run([UNKNOWN_SCREEN + NO_ENERGY, DONE])
    assert result["waits"] == [RULE["energyMinutes"] * 60]


def test_the_stop_button_ends_a_wait() -> None:
    result = run([UNKNOWN_SCREEN], stop=Stop(press_at_wait=1))
    assert result["passes"] == 1
    assert result["lines"][-1]["status"] == "skipped" and result["lines"][-1]["reason"] == "stopped"


def test_the_rule_switched_off_runs_once() -> None:
    result = run([UNKNOWN_SCREEN], rule={**RULE, "enabled": False})
    assert (result["passes"], result["lines"]) == (1, [])


def test_the_rerun_rule_is_kept_within_its_bounds() -> None:
    assert daily_rules.defaults()["rerun"] == {"enabled": True, "rounds": 5, "energyMinutes": 20}
    rules = daily_rules.normalize({"rerun": {"enabled": False, "rounds": 40, "energyMinutes": 1}})
    assert rules["rerun"] == {"enabled": False, "rounds": daily_rules.RERUN_ROUNDS[1],
                              "energyMinutes": daily_rules.RERUN_MINUTES[0]}
    assert daily_rules.normalize({"rerun": "x"})["rerun"] == daily_rules.default_rerun()


def test_wrong_crypt_window_defers_the_slot_to_background_retry():
    assert daily_rerun.why_again(dict(step="crypts", status="skipped", reason="other_stage")) == "background"


def test_the_daily_run_goes_through_the_passes() -> None:
    source = (Path(__file__).resolve().parent / "chimera_web.py").read_text(encoding="utf-8")
    body = source[source.index("    def daily_work(cls"):source.index("    def team_data(cls")]
    assert "daily_rerun.run(one_pass" in body
    # The lost climbs, crypt runs and fortress runs count over every pass.
    assert ('climb.failures, crypts.lost, fortress.lost = carried["climb"], carried["crypts"], carried["fortress"]'
            in body)
    # A later pass that found nothing left keeps the line of what an earlier one did.
    assert 'existing.get("status") in ("done", "submitted") and step.get("status") in ("skipped", "nothing")' in body


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
    print("ok")

def test_retry_phases_isolate_maps_tower_and_market():
    outcomes = [{"step": "battle", "prototypeId": 5368000, "status": "failed", "reason": "bad_item"},
                {"step": "battle", "prototypeId": 5368001, "status": "done"},
                {"step": "tower", "status": "done"},
                {"step": "towerClimb", "status": "skipped", "reason": "boss_defeat"},
                {"step": "battle", "prototypeId": 5369004, "status": "failed", "reason": "not_on_battleMenu"},
                {"step": "resource", "status": "failed", "reason": "not_a_silver_purchase"}]
    assert daily_rerun.retry_phases(outcomes) == {"city", "battles", "resources"}
