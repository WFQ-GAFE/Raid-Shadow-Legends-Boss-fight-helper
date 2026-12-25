"""Offline tests for the Hydra battle-start devour-order forecast.

No game files or engine are needed: the isolated engine, JSON conversion and
agent input validation are replaced by fakes where the logic under test is
the forecast bookkeeping itself.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
from typing import Any

import chimera_controller as controller
from hydra_forecast import (
    ForecastError,
    damage_ambiguous_turn,
    damage_thresholds,
    evaluate_conditions,
    mark_stream,
    strategy_forecast_issue,
)
from hydra_forecast_live import HydraForecastMonitor, window_difference
from ui_text import render


WORDS = [[11, 12, 13, 14], [21, 22, 23, 24], [31, 32, 33, 34]]
# The damage counter at each of the three decisions, live and simulated.
DAMAGE = [0, 500_000, 1_200_000]


def forecast_result(marks: list[tuple[int, int, int]], status: str = "complete") -> dict[str, Any]:
    return {
        "status": status, "reason": None if status == "complete" else "policy_stopped",
        "horizon": "turn_limit", "turn": 1000, "elapsedSeconds": 1.0,
        "battleSetupId": "ab" * 16, "seed": 7,
        "decisions": [
            {"turn": turn, "playerTurnCount": index, "activeHeroId": index,
             "activeHeroTypeId": 100 + index, "rngBefore": WORDS[index], "status": "command",
             "damage": DAMAGE[index]}
            for index, turn in enumerate((1, 2, 3))
        ],
        "marks": [{"markIndex": index, "applyTurn": turn, "actorId": actor, "heroTypeId": hero}
                  for index, (turn, actor, hero) in enumerate(marks, 1)],
    }


def live_state(index: int, *, turn: int | None = None, words: list[int] | None = None,
               marked_actor: int | None = 0, damage: float | None = None) -> dict[str, Any]:
    turn = (1, 2, 3)[index] if turn is None else turn
    heroes = []
    for actor in range(3):
        effects = ([{"id": 9, "effectTypeId": 680, "effectKindId": 9020, "applyTurn": 0}]
                   if actor == marked_actor else [])
        heroes.append({"id": actor, "typeId": 100 + actor, "name": f"英雄{actor}",
                       "dead": False, "battlePosition": actor + 1, "effects": effects})
    return {
        "type": "decision_state", "bossMode": "hydra", "pid": 1234, "battleGeneration": 3,
        "battle": {"turn": turn, "playerTurnCount": index, "waitingForManualCommand": True,
                   "currentDamage": DAMAGE[index] if damage is None else damage},
        "activeHeroId": index, "activeHeroTypeId": 100 + index,
        "battleRandom": {"available": True, "turn": turn, "words": words or WORDS[index],
                         "battleSetupId": "ab" * 16, "seed": 7},
        "heroes": heroes, "bosses": [],
    }


class FakeIpc:
    def replay_input(self) -> dict[str, Any]:
        return {"status": "captured", "battleGeneration": 3}

    def account(self) -> dict[str, Any]:
        return {"type": "account_state", "accountName": "tester", "userId": 5}

    def lifecycle(self) -> dict[str, Any]:
        return {"screen": "battle", "battle": {"heroTypeIds": [100, 101, 102, 103, 104, 105],
                                               "heroIds": [1, 2, 3, 4, 5, 6]}}


def config(conditions: list[dict[str, Any]], enabled: bool = True) -> dict[str, Any]:
    return {"bossMode": "hydra", "rules": [{"name": "r", "action": {"type": "cast"}}],
            "objectives": {"devourOrderForecast": enabled,
                           "devourOrderRetryConditions": conditions}}


def monitor_with(result: dict[str, Any], messages: list[str], work: Path) -> HydraForecastMonitor:
    provenance = {"battleSetupId": "ab" * 16, "teamHeroIds": [1, 2, 3, 4, 5, 6],
                  "teamHeroTypeIds": [100, 101, 102, 103, 104, 105]}
    return HydraForecastMonitor(
        emit=messages.append,
        runner=lambda *args, **kwargs: copy.deepcopy(result),
        converter=lambda folder, probe: {},
        bundle_provider=lambda pid: work,
        work_root=work / "jobs",
        validator=lambda *args: (provenance, b"[{}]", b"{}"),
    )


def drive(monitor: HydraForecastMonitor, cfg: dict[str, Any], states: list[dict[str, Any]]):
    outcome = None
    for position, state in enumerate(states):
        outcome = monitor.observe(cfg, state, ipc=FakeIpc(), capability_memory=None,
                                  marked_target=controller.hydra_marked_target,
                                  tracker_armed=True)
        if position == 0 and monitor.battle and monitor.battle.job:
            monitor.battle.job.thread.join(timeout=10)
        if outcome is not None:
            return outcome
    return outcome


def test_conditions_use_application_events_and_never_retry_on_unknown():
    result = forecast_result([(0, 0, 100), (50, 1, 101), (90, 0, 100)])
    verdict = evaluate_conditions([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}], result)
    assert verdict["verdict"] == "retry"
    assert verdict["violations"][0]["actualHeroTypeId"] == 101
    verdict = evaluate_conditions([{"markIndex": 3, "relation": "isAnyOf", "heroTypeIds": [100]},
                                   {"markIndex": 9, "relation": "isNoneOf", "heroTypeIds": [100]}], result)
    assert verdict["verdict"] == "continue"
    assert verdict["unresolved"][0]["markIndex"] == 9
    incomplete = forecast_result([(0, 0, 101)], status="unknown")
    verdict = evaluate_conditions([{"markIndex": 1, "relation": "isNoneOf", "heroTypeIds": [101]}], incomplete)
    assert verdict["verdict"] == "unknown"


def test_mark_stream_deduplicates_and_requires_both_event_sources():
    report = {
        "playerActors": [{"actorId": 5, "heroTypeId": 10056, "inventoryHeroId": 9}],
        "resultHungerEvents": [
            {"commandIndex": -1, "actorId": 5, "effectId": 9, "applyTurn": 0},
            {"commandIndex": -1, "actorId": 5, "effectId": 9, "applyTurn": 0},
            {"commandIndex": 3, "actorId": 5, "effectId": 40, "applyTurn": 7},
        ],
        "hungerEvents": [{"actorId": 5, "appliedEffectId": 9, "applyTurn": 0},
                         {"actorId": 5, "appliedEffectId": 40, "applyTurn": 7}],
    }
    marks = mark_stream(report)
    assert [(mark["markIndex"], mark["applyTurn"]) for mark in marks] == [(1, 0), (2, 7)]
    assert all(mark["seenAfterCommand"] for mark in marks)
    # A mark applied in the battle's final command is gone before the scan.
    report["hungerEvents"].pop()
    marks = mark_stream(report)
    assert len(marks) == 2 and marks[1]["seenAfterCommand"] is False
    # A scanned mark the processor results never reported is refused.
    report["hungerEvents"].append({"actorId": 5, "appliedEffectId": 77, "applyTurn": 9})
    try:
        mark_stream(report)
    except ForecastError as error:
        assert render(str(error), "zh-CN") == "mark_event_streams_disagree"
    else:
        raise AssertionError("a scanned mark missing from the result stream must be refused")


def test_strategies_depending_on_unreproduced_inputs_are_refused():
    assert strategy_forecast_issue({"bossMode": "hydra", "rules": [
        {"action": {"type": "executeTrialRecipe"}}]}) == "action_not_forecastable:executeTrialRecipe"
    assert strategy_forecast_issue({"bossMode": "hydra", "rules": [{"action": {"type": "cast"}}]}) is None


def test_current_damage_conditions_are_forecast_with_a_rounding_margin():
    strategy = {"bossMode": "hydra", "rules": [
        {"when": {"currentDamageAtLeast": 5_000_000}, "action": {"type": "cast"}},
        {"when": {"conditionTree": {"children": [{"currentDamageBelow": 20_000_000}]}}, "action": {"type": "cast"}},
        {"when": {"currentDamageAtLeast": True}, "action": {"type": "cast"}}]}
    assert strategy_forecast_issue(strategy) is None
    assert damage_thresholds(strategy) == [5_000_000.0, 20_000_000.0]
    # The live counter rounds each head's damage: within 2e-4 of the total (at least 50) it could go either way.
    far = [{"turn": 1, "damage": 0}, {"turn": 5, "damage": 4_990_000}, {"turn": 9, "damage": 5_010_000}]
    assert damage_ambiguous_turn(strategy, far) is None
    near = far + [{"turn": 12, "damage": 19_997_000}, {"turn": 15, "damage": 21_000_000}]
    assert damage_ambiguous_turn(strategy, near) == 12
    assert damage_ambiguous_turn(strategy, [{"turn": 3, "damage": 4_999_960}]) == 3
    assert damage_ambiguous_turn({"rules": [{"when": {"round": 1}}]}, near) is None


def test_window_difference_reports_rng_and_actor_divergence():
    result = forecast_result([(0, 0, 100)])
    window = {"turn": 2, "playerTurnCount": 1, "activeHeroId": 1, "activeHeroTypeId": 101,
              "words": WORDS[1]}
    assert window_difference(result, window) is None
    assert "随机状态" in render(window_difference(result, {**window, "words": [1, 2, 3, 4]}), "zh-CN")
    assert "行动英雄" in render(window_difference(result, {**window, "activeHeroId": 2}), "zh-CN")
    assert "不在推演" in render(window_difference(result, {**window, "turn": 99}), "zh-CN")


def test_monitor_regroups_only_after_live_windows_match():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        monitor = monitor_with(result, messages, Path(folder))
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        trigger = drive(monitor, cfg, [live_state(0), live_state(1)])
        assert trigger is not None and trigger.mark_index == 2 and trigger.actual_hero_type_id == 101
        assert any("逐项核对一致" in text for text in (render(item, "zh-CN") for item in messages))
        telemetry = monitor.telemetry()
        assert telemetry["verdict"] == "retry" and "执行免费重整" in render(telemetry["conclusion"], "zh-CN")
        work = monitor.battle.job.work
        assert (work / "strategy.json").is_file()
        verdict = json.loads((work / "verdict.json").read_text(encoding="utf-8"))
        assert verdict["reason"] == "retry" and verdict["evaluation"]["verdict"] == "retry"


def test_monitor_refuses_forecast_that_differs_from_the_live_battle():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        monitor = monitor_with(result, messages, Path(folder))
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        trigger = drive(monitor, cfg, [live_state(0), live_state(1, words=[9, 9, 9, 9])])
        assert trigger is None
        assert monitor.battle.status == "unavailable"
        assert any("不一致" in text for text in (render(item, "zh-CN") for item in messages))
        assert monitor.telemetry()["reason"] == "live_window_differs"
        advice = monitor.telemetry()["advice"]
        assert advice["code"] == "live_window_differs" and "手动操作" in render(advice["action"], "zh-CN")
        assert "by hand" in render(advice["action"], "en")


def test_monitor_refuses_forecast_with_a_different_opening_mark():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 2, 102), (40, 1, 101)])
        monitor = monitor_with(result, messages, Path(folder))
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        assert drive(monitor, cfg, [live_state(0), live_state(1)]) is None
        assert any("开局标记不一致" in text for text in (render(item, "zh-CN") for item in messages))


def stuck_forecast() -> dict[str, Any]:
    """A forecast whose rules left hero 101 without an action on turn 2."""
    result = forecast_result([(0, 0, 100)], status="unknown")
    result["reason"] = "policy_stopped:policy_returned_no_skill_command"
    snapshot = {"actors": [{"id": 0, "t": 100, "s": "a", "hp": 100.0, "fx": []}]}
    result["decisions"][0].update(ruleIndex=1, rule="r", command={"skillTypeId": 1001, "targetId": 8},
                                  hydraTurns=1, snapshot=snapshot)
    result["decisions"][1].update(status="unknown", reason="policy_returned_no_skill_command", stuck={
        "reason": "no_matching_rule", "turn": 2, "hydraTurns": 1, "activeHeroId": 1, "activeHeroTypeId": 101,
        "skills": [{"typeId": 1011, "slot": 1, "ready": False}], "rules": [], "snapshot": snapshot})
    del result["decisions"][2]
    result.update(stopReason="policy_stopped", hydraDamage=500, commands=1, engineTurns=[
        {"turnBefore": 1, "actorId": 0, "actorTypeId": 100, "playerAction": True, "skillTypeId": 1001,
         "targetId": 8, "damageAfter": 500, "deaths": []}],
        actors=[{"actorId": 0, "heroTypeId": 100, "player": True}, {"actorId": 1, "heroTypeId": 101, "player": True}])
    return result


def test_a_forecast_stopped_by_the_rules_names_the_hero_and_saves_a_report():
    from hydra_forecast_live import recent_forecasts
    from hydra_simulation_service import HydraSimulationService

    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        monitor = monitor_with(stuck_forecast(), messages, Path(folder))
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        assert drive(monitor, cfg, [live_state(0), live_state(1)]) is None
        telemetry = monitor.telemetry()
        work = monitor.battle.job.work
        assert telemetry["status"] == "unavailable" and telemetry["recordId"] == "battle-" + work.name
        assert telemetry["stuck"] == {"reason": "no_matching_rule", "turn": 2, "hydraTurns": 1, "activeHeroTypeId": 101}
        conclusion = render(telemetry["conclusion"], "zh-CN")
        assert "第 2 回合卡住" in conclusion and "英雄1" in conclusion and "没有匹配且可执行的规则" in conclusion
        assert "查看这场的模拟报告" in render(telemetry["advice"]["action"], "zh-CN")
        # The report opens like a strategy simulation's, with the live conclusion.
        service = HydraSimulationService(capture_roots={"capture": Path(folder) / "capture", "forecast": work.parent},
                                         simulation_root=Path(folder) / "sims", runner=lambda *args, **kwargs: {})
        summary = service.load(telemetry["recordId"])
        assert summary["kind"] == "battle" and summary["capture"]["id"] == "forecast:" + work.name
        assert summary["verdict"]["conclusion"] == telemetry["conclusion"]
        run = summary["runs"][0]
        assert run["status"] == "stuck" and run["stuck"]["activeHeroTypeId"] == 101
        assert [item["activeHeroTypeId"] for item in summary["aggregate"]["stuckRuns"]] == [101]
        detail = service.load_run(telemetry["recordId"], 1)
        assert detail["stuck"]["reason"] == "no_matching_rule"
        assert [row["skillTypeId"] for row in detail["timeline"]] == [1001] and detail["timeline"][0]["state"]
        for bad in ("battle-", "battle-../capture", "battle-missing"):
            try:
                service.load(bad)
            except FileNotFoundError:
                continue
            raise AssertionError(bad)
        # The history lists it with the report; forecast.json leaves the snapshots to the report.
        history = recent_forecasts(root=work.parent)
        assert history[0]["recordId"] == telemetry["recordId"] and history[0]["stuck"]["activeHeroTypeId"] == 101
        saved = json.loads((work / "forecast.json").read_text(encoding="utf-8"))
        assert all("snapshot" not in decision for decision in saved["decisions"])


def test_monitor_is_inert_when_disabled_or_attached_mid_battle():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        monitor = monitor_with(result, messages, Path(folder))
        disabled = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}], enabled=False)
        assert drive(monitor, disabled, [live_state(0), live_state(1)]) is None
        assert monitor.battle is None and not messages
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        late = live_state(2)
        outcome = monitor.observe(cfg, late, ipc=FakeIpc(), capability_memory=None,
                                  marked_target=controller.hydra_marked_target,
                                  tracker_armed=False)
        assert outcome is None and monitor.battle.status == "not_opening"


def test_strategy_validation_accepts_only_boolean_forecast_flag():
    strategy = {
        "name": "t", "mode": "execute", "bossMode": "hydra",
        "objectives": {"devourOrderForecast": True,
                       "devourOrderRetryConditions": [
                           {"markIndex": 1, "relation": "isNoneOf", "heroTypeIds": [100]}]},
        "safety": {}, "rules": [{"name": "r", "when": {"activeHeroTypeId": [100]},
                                 "action": {"type": "cast", "skillSlot": 1,
                                            "target": {"type": "boss"}}}],
    }
    controller.validate_strategy_config(copy.deepcopy(strategy), boss_mode="hydra")
    strategy["objectives"]["devourOrderForecast"] = "yes"
    try:
        controller.validate_strategy_config(strategy, boss_mode="hydra")
    except ValueError as error:
        assert "devourOrderForecast" in render(str(error), "zh-CN")
    else:
        raise AssertionError("non-boolean forecast flag must be rejected")


def test_never_marked_condition_in_forecast():
    result = forecast_result([(0, 0, 100), (50, 1, 101), (90, 2, 102)])
    result["effectiveMaxTurnsInBattle"] = 1000
    never = {"relation": "neverMarked", "heroTypeIds": [102]}
    verdict = evaluate_conditions([never], result)
    assert verdict["verdict"] == "retry"
    assert verdict["violations"][0]["markIndex"] == 3
    assert verdict["violations"][0]["relation"] == "neverMarked"
    assert verdict["violations"][0]["markLimit"] is None
    verdict = evaluate_conditions([{**never, "markLimit": 2}], result)
    assert verdict["verdict"] == "continue" and not verdict["unresolved"]
    verdict = evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [105]}], result)
    assert verdict["verdict"] == "continue" and not verdict["unresolved"]
    shortened = {**result, "turn": 400}
    verdict = evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [105]}], shortened)
    assert verdict["verdict"] == "continue"
    assert verdict["unresolved"][0]["reason"] == "forecast_shorter_than_battle"


def test_never_devoured_condition_triggers_live_only_on_an_actual_swallow():
    config = {"objectives": {"devourOrderRetryConditions": [
        {"relation": "neverMarked", "heroTypeIds": [102], "markLimit": 3}]}}

    def step(runtime, marked, turn, swallowed=(), dead=()):
        state = live_state(0, turn=turn, marked_actor=marked)
        state["battle"]["playerTurnCount"] = turn
        state["hydra"] = {"turnCount": turn}
        state["pointers"] = {"context": 7}
        for hero in state["heroes"]:
            if hero["id"] in swallowed:
                hero["effects"].append({"effectKind": "Devoured", "effectKindId": 9024, "producerId": 50})
            if hero["id"] in dead:
                hero["dead"] = True
        return controller.evaluate_hydra_devour_retry_trigger(config, state, runtime)

    runtime: dict[str, Any] = {}
    names = []
    for marked, turn, swallowed in ((0, 1, ()), (1, 20, (0,)), (2, 40, (1,))):
        trigger, new_mark, armed = step(runtime, marked, turn, swallowed)
        names.append(new_mark and new_mark["heroTypeId"])
        # Hero 102 (actor 2) is marked third: being marked alone never regroups.
        assert trigger is None
    assert armed is True and names == [100, 101, 102]
    # The next mark lands and the head swallows actor 2: now it counts.
    trigger, _, _ = step(runtime, 0, 60, (2,))
    assert trigger is not None and trigger.relation == "neverMarked" and trigger.swallowed
    assert trigger.mark_index == 3 and trigger.mark_limit == 3 and trigger.actual_hero_type_id == 102
    text = controller.hydra_devour_requirement_text(trigger.relation, "英雄2", trigger.mark_limit)
    assert "前 3 个标记内不能被吞噬" in render(text, "zh-CN")
    assert "整场战斗中不能被吞噬" in render(controller.hydra_devour_requirement_text("neverMarked", "英雄2"), "zh-CN")
    # Marked, then dead before the swallow: that is a death, not a devour.
    runtime = {}
    for marked, turn, swallowed, dead in ((0, 1, (), ()), (1, 20, (0,), ()), (2, 40, (1,), ()), (None, 60, (), (2,))):
        trigger, _, _ = step(runtime, marked, turn, swallowed, dead)
        assert trigger is None
    # A swallow caused by a mark beyond the limit does not regroup.
    runtime = {}
    config = {"objectives": {"devourOrderRetryConditions": [
        {"relation": "neverMarked", "heroTypeIds": [102], "markLimit": 2}]}}
    for marked, turn, swallowed in ((0, 1, ()), (1, 20, (0,)), (2, 40, (1,)), (0, 60, (2,))):
        trigger, _, _ = step(runtime, marked, turn, swallowed)
        assert trigger is None


def test_never_devoured_condition_uses_forecast_swallows():
    marks = [{"markIndex": 1, "heroTypeId": 100, "actorId": 0, "applyTurn": 0},
             {"markIndex": 2, "heroTypeId": 102, "actorId": 2, "applyTurn": 100},
             {"markIndex": 3, "heroTypeId": 101, "actorId": 1, "applyTurn": 200},
             {"markIndex": 4, "heroTypeId": 105, "actorId": 5, "applyTurn": 300}]
    forecast = {"status": "complete", "marks": marks, "horizon": "battle_finished",
                "swallows": [{"swallowIndex": 1, "turn": 100, "actorId": 0, "heroTypeId": 100, "markIndex": 1},
                             {"swallowIndex": 2, "turn": 300, "actorId": 1, "heroTypeId": 101, "markIndex": 3}]}
    # Hero 102 was marked (second) but died before its swallow; hero 105 was
    # marked last and the battle ended first: neither was devoured.
    for hero in (102, 105):
        assert evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [hero]}], forecast)["verdict"] == "continue"
    verdict = evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [101]}], forecast)
    violation = verdict["violations"][0]
    assert verdict["verdict"] == "retry" and violation["swallowed"] and violation["markIndex"] == 3
    assert violation["applyTurn"] == 300
    # Within the first two marks hero 101 is not devoured (its swallow comes from mark 3).
    assert evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [101], "markLimit": 2}],
                               forecast)["verdict"] == "continue"
    # Records without swallow data keep the mark-based reading.
    legacy = {key: value for key, value in forecast.items() if key != "swallows"}
    assert evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [102]}], legacy)["verdict"] == "retry"


def test_swallow_stream_ties_each_swallow_to_its_mark():
    from hydra_forecast import swallow_stream

    report = {"playerActors": [{"actorId": 0, "heroTypeId": 100}, {"actorId": 1, "heroTypeId": 101}],
              "resultSwallowEvents": [{"actorId": 0, "effectId": 7, "applyTurn": 104, "turn": 104},
                                      {"actorId": 0, "effectId": 7, "applyTurn": 104, "turn": 104},
                                      {"actorId": 9, "effectId": 8, "applyTurn": 110, "turn": 110},
                                      {"actorId": 1, "effectId": 9, "applyTurn": 207, "turn": 207}]}
    marks = [{"markIndex": 1, "actorId": 0, "applyTurn": 0}, {"markIndex": 2, "actorId": 1, "applyTurn": 104},
             {"markIndex": 3, "actorId": 0, "applyTurn": 207}]
    assert swallow_stream(report, marks) == [
        {"swallowIndex": 1, "turn": 104, "actorId": 0, "heroTypeId": 100, "markIndex": 1},
        {"swallowIndex": 2, "turn": 207, "actorId": 1, "heroTypeId": 101, "markIndex": 2}]
    assert swallow_stream({"playerActors": []}, marks) is None


def test_never_marked_condition_validation_and_web_normalization():
    import chimera_web as web

    base = web.default_strategy("hydra")
    strategy = web.normalized_strategy({**base, "objectives": {**base["objectives"],
        "devourOrderRetryConditions": [
            {"relation": "neverMarked", "heroTypeIds": [9906, 9906, 10056], "markIndex": 4},
            {"relation": "neverMarked", "heroTypeIds": [9516], "markLimit": 3},
            {"markIndex": 2, "relation": "isAnyOf", "heroTypeIds": [8896]},
        ]}}, base, "hydra")
    assert strategy["objectives"]["devourOrderRetryConditions"] == [
        {"relation": "neverMarked", "heroTypeIds": [9906, 10056]},
        {"relation": "neverMarked", "heroTypeIds": [9516], "markLimit": 3},
        {"markIndex": 2, "relation": "isAnyOf", "heroTypeIds": [8896]},
    ]
    invalid = copy.deepcopy(strategy)
    invalid["objectives"]["devourOrderRetryConditions"][1]["markLimit"] = 0
    try:
        controller.validate_strategy_config(invalid, boss_mode="hydra")
    except ValueError as error:
        assert "markLimit" in render(str(error), "zh-CN")
    else:
        raise AssertionError("markLimit outside 1..100 must be rejected")


def test_predicted_damage_below_minimum_regroups():
    result = forecast_result([(0, 0, 100), (50, 1, 101)])
    result["hydraDamage"] = 2_980_510_080
    verdict = evaluate_conditions([], result, 10_000_000_000)
    assert verdict["verdict"] == "retry"
    assert verdict["violations"][0]["cause"] == "damage"
    assert verdict["damage"] == {"predicted": 2_980_510_080, "minimum": 10_000_000_000, "met": False}
    verdict = evaluate_conditions([], result, 2_000_000_000)
    assert verdict["verdict"] == "continue" and verdict["damage"]["met"] is True
    assert evaluate_conditions([], result, 0)["damage"] is None
    missing = forecast_result([(0, 0, 100)])
    verdict = evaluate_conditions([], missing, 10_000_000_000)
    assert verdict["verdict"] == "continue"
    assert verdict["unresolved"][0]["reason"] == "predicted_damage_unavailable"


def test_monitor_regroups_on_damage_without_devour_conditions():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        result["hydraDamage"] = 5_000_000_000
        monitor = monitor_with(result, messages, Path(folder))
        cfg = config([])
        cfg["objectives"]["minimumDamage"] = 10_000_000_000
        trigger = drive(monitor, cfg, [live_state(0), live_state(1)])
        assert trigger is not None and trigger.cause == "damage"
        assert trigger.predicted_damage == 5_000_000_000
        assert any("预计整场伤害 5.00B" in text and "未达到" in text for text in (render(item, "zh-CN") for item in messages))
        telemetry = monitor.telemetry()
        assert telemetry["predictedDamage"] == 5_000_000_000
        assert telemetry["minimumDamage"] == 10_000_000_000
        # Enough damage: continue and say so.
        messages.clear()
        result["hydraDamage"] = 12_000_000_000
        monitor = monitor_with(result, messages, Path(folder))
        assert drive(monitor, cfg, [live_state(0), live_state(1)]) is None
        assert any("已达到" in text and "继续战斗" in text for text in (render(item, "zh-CN") for item in messages))


def test_monitor_regroups_only_on_violations_before_a_damage_threshold_is_close():
    cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
    for ambiguous_turn, regroups in ((50, True), (40, False), (30, False)):
        with tempfile.TemporaryDirectory() as folder:
            messages: list[str] = []
            result = forecast_result([(0, 0, 100), (40, 1, 101)])  # the violating mark lands on turn 40
            result["damageAmbiguousTurn"] = ambiguous_turn
            monitor = monitor_with(result, messages, Path(folder))
            trigger = drive(monitor, cfg, [live_state(0), live_state(1)])
            assert (trigger is not None) is regroups, ambiguous_turn
            if not regroups:
                assert monitor.telemetry()["reason"] == "damage_threshold_too_close"
                assert monitor.telemetry()["advice"]["code"] == "damage_threshold_too_close"
                assert any("伤害阈值" in text for text in (render(item, "zh-CN") for item in messages))
            else:
                assert "advice" not in monitor.telemetry()
    # A damage verdict is decided at the end of the battle: any close threshold defers to the live battle.
    with tempfile.TemporaryDirectory() as folder:
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        result.update(hydraDamage=5_000_000_000, damageAmbiguousTurn=900)
        monitor = monitor_with(result, [], Path(folder))
        damage_config = config([])
        damage_config["objectives"]["minimumDamage"] = 10_000_000_000
        assert drive(monitor, damage_config, [live_state(0), live_state(1)]) is None
        assert monitor.telemetry()["reason"] == "damage_threshold_too_close"


def test_forecast_launches_never_open_a_console_window():
    import subprocess
    from unittest import mock

    import convert_hydra_replay_source as conversion
    import hydra_forecast

    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)
        (source / "battle-setup.json").write_bytes(b"[{}]")
        (source / "battle-settings.json").write_bytes(b"{}")
        probe = source / "probe.exe"
        probe.write_bytes(b"")
        provenance = {"schema": 1, "type": "verified_hydra_replay_source"}
        with mock.patch.object(conversion, "_read_json", return_value=provenance), \
                mock.patch.object(conversion, "_original_file", return_value=b""), \
                mock.patch.object(conversion.subprocess, "run",
                                  return_value=mock.Mock(returncode=1, stderr="", stdout="")) as run:
            try:
                conversion.convert(source, probe)
            except conversion.ConversionError:
                pass
        assert run.call_args.kwargs.get("creationflags") == hidden
        (source / "battle-setup.msgpack").write_bytes(b"x")
        (source / "battle-settings.msgpack").write_bytes(b"x")
        strategy = {"bossMode": "hydra", "rules": [{"action": {"type": "cast"}}]}
        with mock.patch.object(hydra_forecast.subprocess, "Popen", side_effect=OSError("stop")) as popen:
            try:
                hydra_forecast.run_forecast(probe, source, strategy)
            except OSError:
                pass
        assert popen.call_args.kwargs.get("creationflags") == hidden


def test_a_broken_devour_condition_is_certain_before_the_battle_ends():
    from hydra_forecast import partial_forecast, retry_is_certain

    state = {"battle": {"turn": 120}, "heroes": [{"id": 0, "typeId": 100}, {"id": 1, "typeId": 101}]}
    marks = [{"actorId": 0, "effectId": 5, "applyTurn": 0, "commandIndex": -1},
             {"actorId": 1, "effectId": 6, "applyTurn": 100, "commandIndex": 90}]
    never = retry_is_certain([{"relation": "neverMarked", "heroTypeIds": [100]}])
    # Marked but not swallowed: the hero may still die first, or the battle end.
    assert not never(partial_forecast(state, marks[:1], []))
    assert not never(partial_forecast(state, marks, []))
    swallow = [{"actorId": 0, "effectId": 9, "applyTurn": 100, "commandIndex": 90, "turn": 100}]
    partial = partial_forecast(state, marks, swallow)
    assert never(partial) and partial["horizon"] == "decided" and partial["turn"] == 120
    # A mark-order condition is settled as soon as that mark exists.
    order = retry_is_certain([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
    assert not order(partial_forecast(state, marks[:1], [])) and order(partial_forecast(state, marks, []))
    assert retry_is_certain([]) is None and retry_is_certain(None) is None
    # An event the state cannot name is no ground to stop.
    assert partial_forecast({"battle": {}, "heroes": []}, marks, []) is None
    # A forecast ended early has no final damage: the damage goal is not judged on it,
    # and without a broken condition it decides nothing.
    decided = {**partial, "hydraDamage": 5}
    verdict = evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [100]}], decided, 1000)
    assert verdict["verdict"] == "retry" and verdict["damage"] is None and len(verdict["violations"]) == 1
    nothing = evaluate_conditions([{"relation": "neverMarked", "heroTypeIds": [105]}], decided, 1000)
    assert nothing["verdict"] == "unknown" and nothing["reason"] == "early_stop_not_confirmed"


def test_monitor_regroups_on_a_forecast_that_ended_early():
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        result.update(horizon="decided", turn=41, decidedEarly=True, hydraDamage=123)
        asked: dict[str, Any] = {}
        monitor = monitor_with(result, messages, Path(folder))
        runner = monitor.runner
        monitor.runner = lambda *args, **kwargs: (asked.update(kwargs), runner(*args, **kwargs))[1]
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
        cfg["objectives"]["minimumDamage"] = 10 ** 9
        trigger = drive(monitor, cfg, [live_state(0), live_state(1)])
        assert callable(asked.get("early_retry"))
        assert trigger is not None and trigger.mark_index == 2 and trigger.predicted_damage is None
        telemetry = monitor.telemetry()
        assert telemetry["verdict"] == "retry" and telemetry["horizon"] == "decided"
        # No battle total; the damage up to the turn it stopped on instead.
        assert telemetry["predictedDamage"] is None and telemetry["damageSoFar"] == 123
        text = " ".join(render(item, "zh-CN") for item in messages)
        assert "第 41 回合，已能判定" in text and "预计整场伤害" not in text
        assert "截至第 41 回合伤害 123" in text
    with tempfile.TemporaryDirectory() as folder:
        # Ended early, yet the full evaluation finds no broken condition: no regroup.
        messages = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        result.update(horizon="decided", turn=41, decidedEarly=True)
        monitor = monitor_with(result, messages, Path(folder))
        cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [105]}])
        assert drive(monitor, cfg, [live_state(0), live_state(1)]) is None
        assert monitor.telemetry()["status"] == "unavailable"


def test_run_forecast_stops_the_engine_when_the_regroup_is_certain():
    import subprocess
    import sys
    from unittest import mock

    import hydra_forecast
    from hydra_forecast import retry_is_certain, run_forecast
    from hydra_simulation import battle_report

    engine = r"""
import json, sys
state = {"battle": {"turn": 77}, "heroes": [{"id": 0, "typeId": 100}, {"id": 1, "typeId": 101}]}
marks = [{"commandIndex": -1, "turn": 0, "actorId": 0, "effectId": 5, "applyTurn": 0},
         {"commandIndex": 60, "turn": 76, "actorId": 1, "effectId": 6, "applyTurn": 76}]
print(json.dumps({"type": "decision_request", "sequence": 1, "events": {"marks": marks, "swallows": []},
                  "state": state}), flush=True)
reply = sys.stdin.readline().rstrip("\n").split("\t")
report = {"appContainer": True, "capabilityCount": 0, "parentMemoryAccessDenied": True,
          "phase": "policy_forecast_executed", "policyDriven": True, "turn": 77, "battleFinished": False,
          "stopReason": "policy_stopped" if reply[0] == "stop" else "unexpected:" + reply[0],
          "policyStop": {"reason": "policy_stopped", "detail": reply[-1]}, "commands": 61, "hydraDamage": 4242,
          "effectiveMaxTurnsInBattle": 1000, "seed": 7, "stageId": 8039003,
          "playerActors": [{"actorId": 0, "heroTypeId": 100, "inventoryHeroId": 1},
                           {"actorId": 1, "heroTypeId": 101, "inventoryHeroId": 2}],
          "actors": [], "resultHungerEvents": marks, "resultSwallowEvents": [],
          "hungerEvents": [{"actorId": 0, "appliedEffectId": 5, "applyTurn": 0},
                           {"actorId": 1, "appliedEffectId": 6, "applyTurn": 76}], "turns": []}
print(json.dumps({"childExitCode": 0, "timedOut": False, "elapsedMs": 5, "nativeFault": None,
                  "observation": report}), flush=True)
"""
    real_popen = subprocess.Popen
    strategy = {"bossMode": "hydra", "rules": [{"action": {"type": "cast"}}]}
    conditions = [{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}]
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder)
        (source / "battle-setup.msgpack").write_bytes(b"x")
        (source / "battle-settings.msgpack").write_bytes(b"x")
        (source / "engine.py").write_text(engine, encoding="utf-8")
        launch = lambda command, **kwargs: real_popen([sys.executable, str(source / "engine.py")], **kwargs)
        with mock.patch.object(hydra_forecast.subprocess, "Popen", side_effect=launch):
            result = run_forecast(source / "probe.exe", source, strategy, early_retry=retry_is_certain(conditions))
    assert result["status"] == "complete" and result["horizon"] == "decided" and result["decidedEarly"] is True
    assert result["policyStop"]["detail"] == "forecast_decided" and result["decisions"] == []
    assert [mark["heroTypeId"] for mark in result["marks"]] == [100, 101]
    verdict = evaluate_conditions(conditions, result, 10 ** 9)
    assert verdict["verdict"] == "retry" and verdict["violations"][0]["applyTurn"] == 76 and verdict["damage"] is None
    # Its report: a run that ended once the regroup was certain, without a whole-battle damage.
    summary, run = battle_report("battle-x", {**strategy, "objectives": {"devourOrderRetryConditions": conditions,
                                                                        "minimumDamage": 10 ** 9}},
                                 {"stageId": 8039003, "seed": 7, "teamHeroTypeIds": [100, 101]}, "forecast:x", result)
    assert run["status"] == "decided" and summary["runs"][0]["status"] == "decided"
    assert summary["runs"][0]["damage"] is None and summary["runs"][0]["verdict"]["verdict"] == "retry"
    assert summary["runs"][0]["damageSoFar"] == 4242
    assert summary["aggregate"]["finishedRuns"] == 1 and summary["aggregate"]["battleEndRuns"] == 0


def test_live_damage_must_agree_with_the_forecast():
    cfg = config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}])
    # A simulation that counts no damage while the game shows some (game 11.90 changed the
    # damage method's return type): same turns and random state, yet not this battle.
    with tempfile.TemporaryDirectory() as folder:
        messages: list[str] = []
        result = forecast_result([(0, 0, 100), (40, 1, 101)])
        for decision in result["decisions"]:
            decision["damage"] = 0
        monitor = monitor_with(result, messages, Path(folder))
        assert drive(monitor, cfg, [live_state(0), live_state(1, damage=713_700)]) is None
        telemetry = monitor.telemetry()
        assert telemetry["status"] == "unavailable" and telemetry["reason"] == "live_window_differs"
        assert any("实战伤害 713.7K，推演为 0" in render(item, "zh-CN") for item in messages)
    # The live counter one action behind is the same battle; further behind is not.
    for live, regroups in ((320_000, True), (0, True), (499_990, True), (700_000, False)):
        with tempfile.TemporaryDirectory() as folder:
            monitor = monitor_with(forecast_result([(0, 0, 100), (40, 1, 101)]), [], Path(folder))
            trigger = drive(monitor, cfg, [live_state(0), live_state(1, damage=live)])
            assert (trigger is not None) is regroups, live
    with tempfile.TemporaryDirectory() as folder:
        monitor = monitor_with(forecast_result([(0, 0, 100), (40, 1, 101)]), [], Path(folder))
        states = [live_state(0), live_state(1), live_state(2, damage=400_000)]  # below the previous decision
        assert drive(monitor, cfg, states[:1] + states[2:]) is None
        assert monitor.telemetry()["reason"] == "live_window_differs"


def test_a_damage_only_regroup_waits_for_a_live_turn_with_damage():
    cfg = config([])
    cfg["objectives"]["minimumDamage"] = 10_000_000_000
    with tempfile.TemporaryDirectory() as folder:
        result = forecast_result([(0, 0, 100)])
        result["hydraDamage"] = 5_000_000_000
        monitor = monitor_with(result, [], Path(folder))
        # Nothing has dealt damage live yet (the counter may also be an action behind).
        assert drive(monitor, cfg, [live_state(0), live_state(1, damage=0)]) is None
        assert monitor.battle.status == "running" and monitor.telemetry().get("verdict") is None
        assert not monitor.verdict_ready(live_state(1, damage=0))
        trigger = drive(monitor, cfg, [live_state(2)])
        assert trigger is not None and trigger.cause == "damage"
    with tempfile.TemporaryDirectory() as folder:
        from simulation_common import DAMAGE_CHECK_WINDOWS

        result = forecast_result([(0, 0, 100)])
        result["hydraDamage"] = 5_000_000_000
        turns = list(range(1, DAMAGE_CHECK_WINDOWS + 1))
        result["decisions"] = [{"turn": turn, "playerTurnCount": 0, "activeHeroId": 0, "activeHeroTypeId": 100,
                                "rngBefore": WORDS[0], "status": "command", "damage": 0} for turn in turns]
        monitor = monitor_with(result, [], Path(folder))
        assert drive(monitor, cfg, [live_state(0, turn=turn, damage=0) for turn in turns]) is None
        assert monitor.telemetry()["status"] == "unavailable" and monitor.telemetry()["reason"] == "no_live_windows"


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_") and callable(function):
            function()
            print("PASS", name)


def test_the_verdict_is_read_between_hero_turns_once_the_forecast_ends():
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as folder:
        monitor = monitor_with(forecast_result([(0, 0, 100), (40, 1, 101)]), [], Path(folder))
        cfg = {**config([{"markIndex": 2, "relation": "isNoneOf", "heroTypeIds": [101]}]), "mode": "execute"}
        first = live_state(0)
        assert not monitor.verdict_ready(first)
        monitor.observe(cfg, first, ipc=FakeIpc(), capability_memory=None,
                        marked_target=controller.hydra_marked_target, tracker_armed=True)
        monitor.battle.job.thread.join(timeout=10)
        # Ready without a new hero turn; not for another battle.
        assert monitor.verdict_ready(first) and not monitor.verdict_ready({**first, "battleGeneration": 4})
        with (patch.object(controller, "ACTIVE_BOSS_MODE", "hydra"),
              patch.object(controller, "hydra_forecast_monitor", return_value=monitor),
              patch.object(controller, "is_battle_decision_state", return_value=True),
              patch.object(controller, "emit_telemetry"),
              patch.object(controller, "request_chimera_regroup_retry") as regroup):
            def poll():
                return controller.poll_forecast_verdict(cfg, first, agent=Path("offline"), ipc=FakeIpc(), session_id=1,
                                                        nonce=3, runtime_state={}, execute_requested=True,
                                                        capability_memory=None)
            assert poll() is True and regroup.call_count == 1
            assert regroup.call_args.kwargs["boss_mode"] == "hydra"
            assert poll() is False and regroup.call_count == 1  # the verdict is read once
