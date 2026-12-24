"""Battle snapshots and run files shared by the strategy simulations."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from simulation_common import action_health, action_uses, battle_snapshot, read_run, rule_index_by_name, write_run


def test_snapshot_folds_stacks_and_keeps_what_the_turn_log_shows() -> None:
    state = {
        "heroes": [{"id": 0, "typeId": 100, "healthPct": 55.55, "dead": False, "currentFormIndex": 1,
                    "effects": [{"effectTypeId": 80, "turnsLeft": 2}, {"effectTypeId": 80, "turnsLeft": 3},
                                {"effectTypeId": 150, "turnsLeft": 1}, {"effectTypeId": 0}],
                    "skills": [{"typeId": 1001, "cooldown": 0}, {"typeId": 1002, "cooldown": 3}]},
                   {"id": 1, "typeId": 200, "healthPct": 0, "dead": True, "effects": []}],
        "bosses": [{"id": 8, "typeId": 26040, "healthPct": 80.0, "effects": [], "devouredHeroId": 1,
                    "isHydraNeck": True, "skills": [{"typeId": 9, "cooldown": 1}]}],
    }
    actors = battle_snapshot(state)["actors"]
    assert actors[0] == {"id": 0, "t": 100, "s": "a", "hp": 55.5 if round(55.55, 1) == 55.5 else 55.6,
                         "fx": [[80, 3, 2], [150, 1, 1]], "f": 1, "cd": [[1001, 0], [1002, 3]]}
    assert actors[1]["d"] == 1 and "cd" not in actors[1]
    assert actors[2] == {"id": 8, "t": 26040, "s": "e", "hp": 80.0, "fx": [], "dv": 1, "neck": 1}


def test_snapshot_keeps_what_is_left_of_absorbing_buffs() -> None:
    health = str(69680 * 2**32)
    state = {"heroes": [{"id": 0, "typeId": 100, "healthPct": 90.0,
                         "numericObservation": {"statsRaw": {"Health": health}},
                         "effects": [{"effectTypeId": 280, "turnsLeft": 2, "shieldValue": 30123, "shieldInitial": 37478},
                                     {"effectTypeId": 450, "turnsLeft": 3, "hitShieldHits": 2, "hitShieldInitial": 3},
                                     {"effectTypeId": 1050, "turnsLeft": 2, "goldenArmorValue": 9000, "goldenArmorInitial": 12000},
                                     {"effectTypeId": 600, "turnsLeft": 1, "cocoonValue": 5000},
                                     {"effectTypeId": 620, "turnsLeft": 2, "stoneSkinValue": 800, "stoneSkinInitial": 1000},
                                     {"effectTypeId": 150, "turnsLeft": 1}]},
                        {"id": 1, "typeId": 200, "healthPct": 50.0, "numericObservation": {"statsRaw": {"Health": health}},
                         "effects": [{"effectTypeId": 150, "turnsLeft": 1}]}]}
    actors = battle_snapshot(state)["actors"]
    assert actors[0]["fx"] == [[280, 2, 1, {"v": 30123, "i": 37478}], [450, 3, 1, {"n": 2, "i": 3}],
                               [1050, 2, 1, {"v": 9000, "i": 12000}], [600, 1, 1, {"v": 5000}],
                               [620, 2, 1, {"v": 800, "i": 1000}], [150, 1, 1]]
    # Max health only next to an absorbing buff.
    assert actors[0]["mh"] == 69680 and "mh" not in actors[1]


def test_run_files_are_compressed_and_older_reports_still_read() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        write_run(folder, 3, {"status": "complete", "text": "奇美拉"})
        assert (folder / "run-03.json.gz").is_file()
        assert read_run(folder, 3) == {"status": "complete", "text": "奇美拉"}
        (folder / "run-04.json").write_text(json.dumps({"status": "partial"}), encoding="utf-8")
        assert read_run(folder, 4) == {"status": "partial"} and read_run(folder, 5) is None


def test_rule_labels_resolve_to_the_rule_they_extend() -> None:
    strategy = {"rules": [{"name": "马里斯"}, {"name": "马里斯 · 默认技能顺序"}]}
    assert rule_index_by_name(strategy, "马里斯 · 默认技能顺序 · Ram形态首回合技能") == 2
    assert rule_index_by_name(strategy, "其他") is None


def test_action_uses_name_what_an_action_set_off() -> None:
    # An ally attack in the engine's compact form (src/offline_runtime/command_breakdown.hpp).
    raw = [[2, 95102, 8, "input", 10222.4], [5, 100501, 8, "team", 76838.7], [2, 0, -1, "other", 27662.0],
           [-1, 0, -1, "other", 3686.2], [3, 1, 2, "unknown", 5.0], "bad", [1, 2, 3]]
    assert action_uses(raw) == [
        {"actorId": 2, "skillTypeId": 95102, "targetId": 8, "trigger": "input", "damage": 10222},
        {"actorId": 5, "skillTypeId": 100501, "targetId": 8, "trigger": "team", "damage": 76839},
        {"actorId": 2, "skillTypeId": 0, "targetId": -1, "trigger": "other", "damage": 27662},
        {"actorId": -1, "skillTypeId": 0, "targetId": -1, "trigger": "other", "damage": 3686},
    ]
    assert action_uses(None) == [] and action_uses([]) == []
    # The Head of Mischief's steal names one hero and hits the one with the most buffs.
    assert action_uses([[11, 262001, 5, "input", 2346.0, [4]]]) == [
        {"actorId": 11, "skillTypeId": 262001, "targetId": 5, "trigger": "input", "damage": 2346, "hits": [4]}]
    # 1.1.6 engine: an area attack's damage to each actor it hit; amounts that do not pair up are dropped.
    assert action_uses([[5, 3266902, 1, "input", 30000.4, [1, 2, 3], [20000.2, 6000.1, 4000.1]],
                        [5, 3266903, 1, "input", 10.0, [1, 2], [10.0]]]) == [
        {"actorId": 5, "skillTypeId": 3266902, "targetId": 1, "trigger": "input", "damage": 30000,
         "hits": [1, 2, 3], "hitDamage": [20000, 6000, 4000]},
        {"actorId": 5, "skillTypeId": 3266903, "targetId": 1, "trigger": "input", "damage": 10, "hits": [1, 2]}]


def test_action_health_says_whose_health_an_action_changed() -> None:
    raw = [[1, 50000.0, 30000.4, 50000.0], [2, 0, 25000, 50000], [3, "x", 1, 2], [True, 1, 2, 3], "bad"]
    assert action_health(raw) == [{"actorId": 1, "before": 50000, "after": 30000, "max": 50000},
                                  {"actorId": 2, "before": 0, "after": 25000, "max": 50000}]
    assert action_health(None) == [] and action_health([]) == []


def test_an_engine_failure_is_repeated_once_with_the_engine_left_as_it_is() -> None:
    import os

    from simulation_common import KEEP_RESULT_SNAPSHOTS, engine_environment, repeats_engine_failure

    calls: list[dict] = []
    outcomes = [{"status": "unknown", "reason": "isolated_engine_failed"}, {"status": "complete", "reason": None}]

    @repeats_engine_failure
    def run(name, *, engine=None, keep_result_snapshots=False):
        calls.append({"name": name, "engine": engine, "keep": keep_result_snapshots})
        return dict(outcomes[len(calls) - 1])

    result = run("battle", engine="prestarted")
    assert result["status"] == "complete" and result["repeatedAfter"] == "isolated_engine_failed"
    assert calls == [{"name": "battle", "engine": "prestarted", "keep": False},
                     {"name": "battle", "engine": None, "keep": True}]
    # A battle that worked, or stopped for a reason of its own, runs once.
    for outcome in ({"status": "complete", "reason": None}, {"status": "stuck", "reason": "no_matching_rule"},
                    {"status": "unknown", "reason": "simulation_timeout"}):
        calls.clear()
        outcomes[0] = outcome
        assert run("battle") == outcome and len(calls) == 1
    # The engine fails again with its snapshots: that failure stands.
    calls.clear()
    outcomes[:] = [{"reason": "probe_report_missing:x"}, {"reason": "isolated_engine_failed"}]
    assert run("battle")["reason"] == "isolated_engine_failed" and len(calls) == 2
    assert engine_environment(False) is None
    assert engine_environment(True)[KEEP_RESULT_SNAPSHOTS] == "1" and len(engine_environment(True)) > 1
    assert KEEP_RESULT_SNAPSHOTS not in os.environ


def test_live_damage_agrees_with_the_simulation_or_is_one_action_behind() -> None:
    from simulation_common import damage_checked, damage_parity, decision_damage_parity

    assert damage_parity(3_527_200.0, 3_527_205, 3_485_599) == "equal"  # the counter shows six digits
    assert damage_parity(456_902, 481_515, 240_220) == "behind"
    assert damage_parity(240_220, 481_515, 240_220) == "behind"
    assert damage_parity(100_000, 481_515, 240_220) == "differs"  # more than one action behind
    assert damage_parity(713_700, 0, 0) == "differs"  # ahead of the simulation: never the same battle
    assert damage_parity(None, 5, 0) is None and damage_parity(5, None, 0) is None and damage_parity(True, 5, 0) is None
    decisions = [{"turn": 1, "damage": 0}, {"turn": 3, "damage": 500_000}, {"turn": 4, "damage": 900_000}]
    assert decision_damage_parity(decisions, 3, 500_010) == "equal"
    assert decision_damage_parity(decisions, 4, 600_000) == "behind"
    assert decision_damage_parity(decisions, 4, 100) == "differs"
    assert decision_damage_parity(decisions, 2, 100) is None  # a turn the simulation did not decide
    assert not damage_checked(decisions, {1: {"turn": 1, "damage": 0}, 4: {"turn": 4, "damage": 600_000}})
    assert damage_checked(decisions, {1: {"turn": 1, "damage": 0}, 3: {"turn": 3, "damage": 500_000}})
