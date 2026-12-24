"""Battle-start whole-battle simulation for the live Chimera takeover."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from chimera_forecast_live import ChimeraForecastMonitor, evaluate_forecast, forecast_enabled
from ui_text import render


ONE = 1 << 32
CONFIG = {"name": "测试", "executionMode": "list", "rules": [],
          "objectives": {"mandatoryTrialIds": [8000602], "minimumDamage": 1000}}


def result(*, completed=True, damage=2000.0, status="complete", words=(1, 2, 3, 4), skill=101):
    trial = {"id": 8000602, "started": True, "completed": completed, "currentRaw": ONE if completed else 0,
             "targetRaw": ONE, "selfTurnWhichCompleted": 3 if completed else -1}
    decisions = [{"turn": turn, "playerTurnCount": turn - 1, "activeHeroId": 1, "status": "command",
                  "skillTypeId": skill, "targetId": 5, "rule": "r", "ruleIndex": None,
                  "damage": damage / 3 * (turn - 1)} for turn in (1, 2, 3)]
    actions = [{"turn": turn, "bossTurns": 0, "form": 0, "actorId": 1, "actorTypeId": 7001, "source": "policy",
                "skillTypeId": skill, "targetId": 5, "damage": damage / 3, "trials": [], "deaths": [],
                "autoReason": "", "rng": list(words)} for turn in (1, 2, 3)]
    value = {"status": status, "reason": None, "decisions": decisions, "objectiveEvents": [],
             "elapsedSeconds": 1.0,
             "engine": {"seed": 7, "capturedSeed": 7, "bossTurns": 20, "damage": damage, "bossDamageTaken": damage,
                        "commands": 3, "trials": [trial], "actions": actions, "actors": []}}
    if status == "stuck":
        value["stuck"] = {"reason": "no_matching_rule", "turn": 3, "bossTurns": 2, "activeHeroTypeId": 7001}
    return value


def state(turn, *, generation=5, words=(1, 2, 3, 4), damage=None):
    return {"bossMode": "chimera", "battleGeneration": generation, "pid": 1, "activeHeroId": 1,
            "battle": {"turn": turn, "playerTurnCount": turn - 1, "currentDamage": damage},
            "battleRandom": {"available": True, "turn": turn, "words": list(words)},
            "heroes": [{"typeId": 7001, "name": "测试英雄"}]}


class Capture:
    def __init__(self, folder: Path, generation=5, status="saved"):
        self.generation, self.status, self.folder, self.reason = generation, status, folder, None
        self.opening = {"chimeraStartSelection": {"heroes": []}}
        self.static_payload = {"trialCatalog": []}


def monitor(root: Path, forecast: dict, messages: list[str]) -> ChimeraForecastMonitor:
    folder = root / "capture"
    (folder / "packed").mkdir(parents=True, exist_ok=True)
    (folder / "packed" / "conversion-report.json").write_text("{}", encoding="utf-8")
    (folder / "capture-provenance.json").write_text(json.dumps(
        {"stageId": 13049006, "seed": 7, "teamHeroTypeIds": [7001], "teamHeroIds": [1]}), encoding="utf-8")
    return ChimeraForecastMonitor(emit=messages.append, runner=lambda *args, **kwargs: forecast,
                                  converter=lambda folder, probe: {}, bundle_provider=lambda pid: root,
                                  work_root=root / "records")


def run(forecast: dict, live_words=(1, 2, 3, 4), command_skill=101, live_damage=None):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        messages: list[str] = []
        watcher = monitor(root, forecast, messages)
        capture = Capture(root / "capture")
        assert watcher.observe(CONFIG, state(1, words=live_words), capture=capture, capability_memory=None) is None
        watcher.observe_command(state(1), skill_type_id=command_skill, target_id=5)
        watcher.battle.job.thread.join()
        if live_damage is None:
            live_damage = forecast["decisions"][1].get("damage") if len(forecast.get("decisions") or []) > 1 else None
        retry = watcher.observe(CONFIG, state(2, words=live_words, damage=live_damage), capture=capture,
                                capability_memory=None)
        record = watcher.battle.job.record
        summary = json.loads((record / "summary.json").read_text("utf-8")) if record else None
        return retry, watcher, messages, summary


def test_enabled_by_default_only_with_goals() -> None:
    assert forecast_enabled(CONFIG)
    assert not forecast_enabled({**CONFIG, "objectives": {**CONFIG["objectives"], "battleForecast": False}})
    assert not forecast_enabled({**CONFIG, "objectives": {"mandatoryTrialIds": [], "minimumDamage": 0}})


def test_verdicts() -> None:
    assert evaluate_forecast(CONFIG, result())["verdict"] == "continue"
    missing = evaluate_forecast(CONFIG, result(completed=False))
    assert missing["verdict"] == "retry" and missing["cause"] == "mandatory" and missing["missingTrialIds"] == [8000602]
    low = evaluate_forecast(CONFIG, result(damage=10.0))
    assert low["verdict"] == "retry" and low["cause"] == "damage"
    stuck = evaluate_forecast(CONFIG, result(status="stuck", completed=False))
    assert stuck["verdict"] == "retry" and stuck["cause"] == "stuck"
    # Stuck after every goal was met: the goals are not at risk.
    assert evaluate_forecast(CONFIG, result(status="stuck"))["verdict"] == "continue"
    assert evaluate_forecast(CONFIG, result(status="partial"))["verdict"] == "unavailable"


def decided(trial_ids=(8000602,), boss_turn=51):
    value = result(completed=False, status="decided")
    value["decidedEarly"] = True
    value["objectiveEvents"] = ([{"event": "mandatory_trials_impossible", "bossTurn": boss_turn,
                                  "trialIds": list(trial_ids)}] if trial_ids else [])
    return value


def test_a_simulation_ended_at_an_impossible_trial_regroups_with_its_damage_so_far() -> None:
    evaluation = evaluate_forecast(CONFIG, decided())
    assert evaluation["verdict"] == "retry" and evaluation["cause"] == "mandatory"
    assert evaluation["impossibleTrialIds"] == [8000602] and evaluation["impossibleBossTurn"] == 51
    # No battle total; the damage up to the Boss turn it stopped on instead.
    assert evaluation["damage"] is None and evaluation["damageSoFar"] == 2000.0
    # Ended early without the event that justifies it: no verdict.
    assert evaluate_forecast(CONFIG, decided(trial_ids=()))["verdict"] == "unavailable"
    asked: dict = {}
    forecast = decided()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        messages: list[str] = []
        watcher = monitor(root, forecast, messages)
        watcher.runner = lambda *args, **kwargs: (asked.update(kwargs), forecast)[1]
        capture = Capture(root / "capture")
        assert watcher.observe(CONFIG, state(1), capture=capture, capability_memory=None) is None
        watcher.observe_command(state(1), skill_type_id=101, target_id=5)
        watcher.battle.job.thread.join()
        retry = watcher.observe(CONFIG, state(2), capture=capture, capability_memory=None)
        summary = json.loads((watcher.battle.job.record / "summary.json").read_text("utf-8"))
    assert asked.get("stop_when_decided") is True
    assert retry is not None and retry.cause == "mandatory"
    text = render(messages[-1], "zh-CN")
    assert "Boss 第 51 回合已无法完成：8000602" in text and "预计伤害" not in text and "执行免费重整" in text
    assert "截至 Boss 第 20 回合伤害 2.0K" in text
    assert watcher.telemetry()["damageSoFar"] == 2000.0
    run_summary = summary["runs"][0]
    assert run_summary["status"] == "decided" and run_summary["damage"] is None
    assert run_summary["bossDamageTaken"] is None and run_summary["damageSoFar"] == 2000.0
    assert summary["aggregate"]["finishedRuns"] == 1 and summary["aggregate"]["battleEndRuns"] == 0


def test_predicted_failure_asks_for_a_regroup_and_saves_a_report() -> None:
    retry, watcher, messages, summary = run(result(completed=False))
    assert retry is not None and retry.cause == "mandatory"
    assert retry.behavior == "free_regroup_and_retry_manual" and retry.record_id.startswith("battle-")
    assert watcher.telemetry()["verdict"] == "retry"
    assert summary["kind"] == "battle" and summary["verdict"]["reason"] == "retry"
    assert summary["runs"][0]["mandatory"][0]["completed"] is False
    assert "执行免费重整" in render(messages[-1], "zh-CN")


def test_live_damage_must_agree_with_the_simulation() -> None:
    # The game shows more damage than the simulation counted at the same turn: not this battle.
    retry, watcher, messages, _ = run(result(completed=False), live_damage=900_000.0)
    assert retry is None and watcher.battle.reason == "live_turn_differs"
    assert "实战伤害 900.0K，模拟为 667" in render(messages[-1], "zh-CN")
    # One action behind is the same battle.
    retry, _, _, _ = run(result(completed=False), live_damage=300.0)
    assert retry is not None and retry.cause == "mandatory"
    # A regroup for the damage goal alone waits for a live turn whose damage agrees.
    retry, watcher, _, _ = run(result(damage=10.0), live_damage=0.0)
    assert retry is None and watcher.battle.status == "running"
    retry, _, _, _ = run(result(damage=900.0))
    assert retry is not None and retry.cause == "damage"


def test_goals_met_continue() -> None:
    retry, watcher, messages, _ = run(result())
    assert retry is None and watcher.battle.reason == "continue" and "继续战斗" in render(messages[-1], "zh-CN")


def test_a_live_difference_disables_the_prediction() -> None:
    retry, watcher, messages, _ = run(result(completed=False), live_words=(9, 9, 9, 9))
    assert retry is None and watcher.battle.reason == "live_turn_differs" and "随机状态不同" in render(messages[-1], "zh-CN")
    retry, watcher, _, _ = run(result(completed=False), command_skill=999)
    assert retry is None and watcher.battle.reason == "live_turn_differs"


def test_mid_battle_takeover_and_missing_capture_are_skipped() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        messages: list[str] = []
        watcher = monitor(root, result(), messages)
        assert watcher.observe(CONFIG, state(40), capture=Capture(root), capability_memory=None) is None
        assert watcher.battle.status == "not_opening"
        watcher.observe(CONFIG, state(1, generation=6), capture=Capture(root, generation=6, status="unavailable"),
                        capability_memory=None)
        assert watcher.battle.status == "unavailable" and "无法进行" in render(messages[-1], "zh-CN")


def test_the_verdict_is_ready_as_soon_as_the_simulation_ends() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        messages: list[str] = []
        watcher = monitor(root, result(completed=False), messages)
        capture = Capture(root / "capture")
        assert not watcher.verdict_ready(state(1))
        watcher.observe(CONFIG, state(1), capture=capture, capability_memory=None)
        watcher.battle.job.thread.join()
        # Ready without a new hero turn; not for another battle.
        assert watcher.verdict_ready(state(1)) and not watcher.verdict_ready(state(1, generation=6))
        retry = watcher.observe(CONFIG, state(1), capture=capture, capability_memory=None)
        assert retry is not None and retry.cause == "mandatory"
        assert not watcher.verdict_ready(state(1))


def test_a_waiting_rule_follows_the_opening_simulation_while_the_battle_matches_it() -> None:
    from types import SimpleNamespace

    forecast = result()
    forecast["decisions"][1]["lastTurnChecks"] = [{"rule": "wait", "alternative": "other", "result": "again"}]
    retry, watcher, _, _ = run(forecast)
    assert retry is None and watcher.battle.status == "applied"
    wait, other = SimpleNamespace(rule="wait"), SimpleNamespace(rule="other")
    oracle = watcher.last_turn_oracle(state(2))
    assert oracle is not None and oracle(other, wait) == "again"
    assert oracle(SimpleNamespace(rule="third"), wait) is None  # never tried there
    assert watcher.last_turn_oracle(state(3))(other, wait) is None  # no check at that turn
    # The live battle differs here, or this is another battle: no answer, the rule fires at once.
    assert watcher.last_turn_oracle(state(2, words=(9, 9, 9, 9))) is None
    assert watcher.last_turn_oracle(state(2, generation=6)) is None
    watcher.battle.divergence_reported = True
    assert watcher.last_turn_oracle(state(2)) is None


def test_the_controller_regroups_between_hero_turns_when_the_verdict_is_ready() -> None:
    from unittest.mock import patch
    import chimera_controller as controller

    class Ipc:
        def __init__(self, decision):
            self.current = decision

        def decision(self):
            return self.current

        def lifecycle(self):
            return {"screen": "battle", "takeoverState": "active", "sessionId": 1}

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        watcher = monitor(root, result(completed=False), [])
        capture = Capture(root / "capture")
        live = {**state(1), "sequence": 7}
        config = {**CONFIG, "mode": "execute"}
        with patch.object(controller, "ACTIVE_BOSS_MODE", "chimera"), \
                patch.object(controller, "chimera_forecast_monitor", return_value=watcher), \
                patch.object(controller, "chimera_capture_monitor", return_value=capture), \
                patch.object(controller, "is_battle_decision_state", return_value=True), \
                patch.object(controller, "emit_telemetry"), \
                patch.object(controller, "request_chimera_regroup_retry") as regroup:
            poll = lambda: controller.poll_forecast_verdict(config, live, agent=Path("offline"), ipc=Ipc(live), session_id=1,
                                                            nonce=3, runtime_state={}, execute_requested=True,
                                                            capability_memory=None)
            assert poll() is False  # nothing started yet
            watcher.observe(CONFIG, live, capture=capture, capability_memory=None)
            watcher.battle.job.thread.join()
            assert poll() is True and regroup.call_count == 1
            assert poll() is False and regroup.call_count == 1  # the verdict is read once
