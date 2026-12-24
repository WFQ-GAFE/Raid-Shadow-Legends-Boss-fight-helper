"""Battle-start simulation for the live Chimera takeover.

When a takeover starts at a Chimera opening, the capture monitor saves this
battle's own setup (chimera_capture_live). This monitor then plays the whole
battle once in the isolated original engine with the captured seed and the
running strategy (chimera_simulation.run_simulation), in the background while
the live battle continues. Before the prediction is used, every live player
turn so far must match it (turn, actor, battle RNG words and the submitted
command). A predicted failure — mandatory trials not completed, damage below
the minimum, or rules that leave a hero without an action before the goals
are met — then triggers the configured free regroup at once instead of
playing the battle out. Any failure is reported and leaves the normal
per-turn checks in charge.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import json
from pathlib import Path
import shutil
import threading
import time
from typing import Any, Callable

import chimera_controller as controller
from damage_units import damage_text
from forecast_advice import advice as failure_note
from chimera_simulation import run_simulation, summarize_run
from chimera_simulation_service import (BATTLE_FORECAST_PREFIX, BATTLE_FORECAST_ROOT, aggregate,
                                        difficulty_for_stage)
from convert_hydra_replay_source import ConversionError, convert
from engine_prestart import EnginePrestarter
from hydra_forecast_live import (PRESTART_ROOT, ForecastSetupError, ensure_runtime_bundle, game_build_directory,
                                 newest_static_data, probe_source)
from simulation_common import DAMAGE_CHECK_WINDOWS, damage_checked, decision_damage_parity, write_run
from strategy_storage import atomic_write_json
from ui_text import ui_text


KEEP_RECORDS = 20
CAPTURE_WAIT_SECONDS = 30.0
SIMULATION_TIMEOUT_SECONDS = 120.0


def forecast_enabled(config: dict[str, Any]) -> bool:
    objectives = config.get("objectives")
    if not isinstance(objectives, dict) or objectives.get("battleForecast", True) is not True:
        return False
    mandatory = controller.configured_trial_ids(
        objectives.get("mandatoryTrials", objectives.get("mandatoryTrialIds", [])))
    minimum = objectives.get("minimumDamage", 0)
    return bool(mandatory) or (isinstance(minimum, (int, float)) and not isinstance(minimum, bool) and minimum > 0)


def waits_for_last_turn(config: dict[str, Any]) -> bool:
    """A rule waits for its hero's last action before the Boss (the engine then tries moves ahead)."""
    rules = config.get("rules")
    return isinstance(rules, list) and any(
        isinstance(rule, dict) and rule.get(controller.LAST_TURN_BEFORE_BOSS) is True for rule in rules)


# Why a simulated battle stopped (the stuck.<reason> messages).
STUCK_REASONS = {"no_matching_rule", "rule_command_not_legal", "no_progress", "engine_rejected_command"}


def _names_by_type(state: dict[str, Any]) -> dict[int, str]:
    return {hero.get("typeId"): str(hero.get("name") or f"英雄 {hero.get('typeId')}")
            for hero in state.get("heroes", []) if isinstance(hero, dict) and isinstance(hero.get("typeId"), int)}


def evaluate_forecast(config: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Whether the predicted battle meets the strategy's goals."""
    summary = summarize_run(result, config)
    objectives = config.get("objectives") if isinstance(config.get("objectives"), dict) else {}
    minimum = objectives.get("minimumDamage", 0)
    minimum = float(minimum) if isinstance(minimum, (int, float)) and not isinstance(minimum, bool) else 0.0
    damage = float(summary.get("damage") or 0.0)
    missing = [item["trialId"] for item in summary.get("mandatory", []) if not item.get("completed")]
    goals_met = not missing and damage >= minimum
    status = result.get("status")
    if status == "decided":
        # Ended once a required trial was past its last window: the damage is not final.
        event = next((item for item in result.get("objectiveEvents") or []
                      if isinstance(item, dict) and item.get("event") == "mandatory_trials_impossible"), None)
        impossible = [int(item) for item in (event or {}).get("trialIds") or []]
        verdict = "retry" if impossible else "unavailable"
        return {"verdict": verdict, "cause": "mandatory" if impossible else None, "goalsMet": False,
                "missingTrialIds": missing, "impossibleTrialIds": impossible,
                "impossibleBossTurn": (event or {}).get("bossTurn"), "damage": None, "minimumDamage": minimum,
                "damageSoFar": summary.get("damageSoFar"),
                "bossTurns": summary.get("bossTurns"), "stuck": None, "summary": summary}
    if status == "stuck":
        verdict = "continue" if goals_met else "retry"
        cause = "stuck"
    elif status == "complete":
        verdict = "continue" if goals_met else "retry"
        cause = None if goals_met else ("mandatory" if missing else "damage")
    else:
        verdict, cause = "unavailable", None
    return {"verdict": verdict, "cause": cause, "goalsMet": goals_met, "missingTrialIds": missing,
            "damage": damage, "minimumDamage": minimum, "bossTurns": summary.get("bossTurns"),
            "stuck": summary.get("stuck"), "summary": summary}


def live_window(state: dict[str, Any]) -> dict[str, Any] | None:
    battle = state.get("battle")
    if not isinstance(battle, dict) or not isinstance(battle.get("turn"), int):
        return None
    rng = state.get("battleRandom")
    words = (list(rng["words"]) if isinstance(rng, dict) and rng.get("available") is True
             and isinstance(rng.get("words"), list) and rng.get("turn") == battle.get("turn") else None)
    return {"turn": battle["turn"], "playerTurnCount": battle.get("playerTurnCount"),
            "activeHeroId": state.get("activeHeroId"), "words": words, "damage": battle.get("currentDamage")}


def window_difference(result: dict[str, Any], window: dict[str, Any], command: dict[str, Any] | None) -> str | None:
    turn = window["turn"]
    decision = next((item for item in result.get("decisions", []) if item.get("turn") == turn), None)
    if decision is None:
        return ui_text("chimeraForecast.turnNotSimulated", turn=turn)
    if decision.get("playerTurnCount") != window["playerTurnCount"]:
        return ui_text("chimeraForecast.turnActionCountDiffers", turn=turn)
    if decision.get("activeHeroId") != window["activeHeroId"]:
        return ui_text("chimeraForecast.turnHeroDiffers", turn=turn)
    if window["words"] is not None:
        action = next((item for item in (result.get("engine") or {}).get("actions", [])
                       if item.get("turn") == turn and item.get("source") != "enemy"), None)
        if action is not None and list(action.get("rng") or []) != window["words"]:
            return ui_text("chimeraForecast.turnRandomDiffers", turn=turn)
    if command is not None and decision.get("status") == "command" and (
            decision.get("skillTypeId") != command["skillTypeId"] or decision.get("targetId") != command["targetId"]):
        return ui_text("chimeraForecast.turnCommandDiffers", turn=turn)
    # Same turn order and random state, yet another damage: the simulation counts damage
    # differently from the game, so its total is not the game's.
    if decision_damage_parity(result.get("decisions") or [], turn, window.get("damage")) == "differs":
        return ui_text("chimeraForecast.turnDamageDiffers", turn=turn, live=damage_text(window["damage"]),
                       forecast=damage_text(decision.get("damage")))
    return None


@dataclass(frozen=True)
class ChimeraForecastRetry:
    cause: str
    behavior: str
    message: str
    record_id: str | None


@dataclass
class _Job:
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    record: Path | None = None


@dataclass
class _Battle:
    generation: int
    status: str = "waiting_capture"
    started_at: float = field(default_factory=time.monotonic)
    strategy: dict[str, Any] | None = None
    memory: Any = None
    job: _Job | None = None
    windows: dict[int, dict[str, Any]] = field(default_factory=dict)
    commands: dict[int, dict[str, Any]] = field(default_factory=dict)
    # Live turns seen when a damage-only verdict was put off for want of a damage to check.
    awaiting_windows: int | None = None
    result: dict[str, Any] | None = None
    evaluation: dict[str, Any] | None = None
    divergence_reported: bool = False
    reason: str | None = None
    conclusion: str | None = None
    finished_at: str | None = None
    advice: dict[str, str] | None = None


def _prune(root: Path) -> None:
    try:
        entries = sorted((item for item in root.iterdir() if item.is_dir()), key=lambda item: item.stat().st_mtime)
    except OSError:
        return
    for stale in entries[:-KEEP_RECORDS]:
        shutil.rmtree(stale, ignore_errors=True)


class ChimeraForecastMonitor:
    """One battle-start simulation per Chimera battle; consulted on every live decision."""

    def __init__(self, emit: Callable[[str], None] | None = None,
                 runner: Callable[..., dict[str, Any]] = run_simulation,
                 converter: Callable[[Path, Path], dict[str, Any]] = convert,
                 bundle_provider: Callable[[int], Path] | None = None,
                 work_root: Path = BATTLE_FORECAST_ROOT,
                 clock: Callable[[], float] = time.monotonic,
                 prestarter: EnginePrestarter | None = None):
        self.emit = emit or (lambda text: print(text, flush=True))
        self.runner = runner
        self.converter = converter
        self.bundle_provider = bundle_provider or (lambda pid: ensure_runtime_bundle(
            probe_source(), game_build_directory(pid), newest_static_data()))
        self.work_root = work_root
        self.clock = clock
        self.battle: _Battle | None = None
        # The next battle's engine, started during the regroup (engine_prestart).
        self.prestarter = prestarter or EnginePrestarter("chimera-forecast", "captured", PRESTART_ROOT / "chimera")

    def cancel(self) -> None:
        if self.battle and self.battle.job:
            self.battle.job.cancel.set()

    def prestart(self, config: dict[str, Any], pid: int) -> None:
        """Start the next battle's engine now, while the game loads that battle."""
        if forecast_enabled(config):
            self.prestarter.prestart(lambda: self.bundle_provider(int(pid)) / "raid_offline_probe.exe",
                                     **({"fork": True} if waits_for_last_turn(config) else {}))

    def verdict_ready(self, state: dict[str, Any]) -> bool:
        """This battle's simulation has finished and its verdict is not read yet: the
        controller reads it at once instead of at the next hero turn."""
        current = self.battle
        job = current.job if current else None
        return (current is not None and current.generation == state.get("battleGeneration")
                and current.status == "running" and job is not None and job.thread is not None
                and not job.thread.is_alive()
                and (current.awaiting_windows is None or len(current.windows) > current.awaiting_windows))

    def observe(self, config: dict[str, Any], state: dict[str, Any], *, capture: Any,
                capability_memory: Any) -> ChimeraForecastRetry | None:
        generation = state.get("battleGeneration")
        if type(generation) is not int or generation <= 0 or not forecast_enabled(config):
            return None
        if self.battle is None or self.battle.generation != generation:
            self.cancel()
            self.battle = _Battle(generation=generation)
            battle = state.get("battle") if isinstance(state.get("battle"), dict) else {}
            if battle.get("playerTurnCount") not in (0, 1):
                self._conclude("not_opening", ui_text("chimeraForecast.notOpening"), "not_opening")
                return None
            # What the controller decides with from the opening on.
            self.battle.strategy = copy.deepcopy(config)
            self.battle.memory = copy.deepcopy(capability_memory)
        current = self.battle
        window = live_window(state)
        if window is not None and current.status in ("waiting_capture", "running", "applied"):
            current.windows.setdefault(window["turn"], window)
        if current.status == "waiting_capture":
            self._start(state, capture)
            return None
        if current.status == "running":
            job = current.job
            if job is None or job.thread is None or job.thread.is_alive():
                return None
            return self._apply(state)
        if current.status == "applied" and current.result and window is not None \
                and not current.divergence_reported:
            difference = window_difference(current.result, window, current.commands.get(window["turn"]))
            if difference:
                current.divergence_reported = True
                self.emit(ui_text("chimeraForecast.deviated", difference=difference))
        return None

    def last_turn_oracle(self, state: dict[str, Any]) -> Callable[[Any, Any], str | None] | None:
        """For a rule that waits for its hero's last action before the Boss: the opening
        simulation tried that move on a copy of this very battle. While the live battle
        still matches the simulation here (turn, hero, battle random), its answer is
        this battle's; otherwise None and the rule fires at once."""
        current = self.battle
        if (current is None or current.status != "applied" or not current.result or current.divergence_reported
                or current.generation != state.get("battleGeneration")):
            return None
        window = live_window(state)
        if window is None or window_difference(current.result, window, None):
            return None
        planned = next((item for item in current.result.get("decisions", []) if item.get("turn") == window["turn"]), None)
        if not isinstance(planned, dict):
            return None
        checks = [check for check in planned.get("lastTurnChecks") or [] if isinstance(check, dict)]

        def oracle(alternative: Any, decision: Any) -> str | None:
            return next((check.get("result") for check in checks
                         if check.get("rule") == getattr(decision, "rule", None)
                         and check.get("alternative") == getattr(alternative, "rule", None)), None)
        return oracle

    def observe_command(self, state: dict[str, Any], *, skill_type_id: Any, target_id: Any) -> None:
        current = self.battle
        battle = state.get("battle") if isinstance(state.get("battle"), dict) else {}
        if current is None or current.generation != state.get("battleGeneration") \
                or not isinstance(battle.get("turn"), int):
            return
        command = {"skillTypeId": skill_type_id, "targetId": target_id}
        current.commands.setdefault(battle["turn"], command)
        if current.status == "applied" and current.result and not current.divergence_reported:
            window = current.windows.get(battle["turn"])
            difference = window_difference(current.result, window, command) if window else None
            if difference:
                current.divergence_reported = True
                self.emit(ui_text("chimeraForecast.deviated", difference=difference))

    def _conclude(self, status: str, conclusion: str, reason: str | None = None,
                  detail: str | None = None) -> None:
        assert self.battle is not None
        current = self.battle
        current.status = status
        current.reason = reason
        current.conclusion = conclusion
        # Why it could not conclude and what to do (shown next to the conclusion).
        current.advice = failure_note("chimera", reason, detail) if status in ("unavailable", "not_opening") else None
        current.finished_at = time.strftime("%H:%M:%S")
        self.emit(conclusion)
        record = current.job.record if current.job else None
        if record is not None and record.is_dir():
            try:
                summary = json.loads((record / "summary.json").read_text(encoding="utf-8"))
                summary["verdict"] = {"status": status, "reason": reason, "conclusion": conclusion,
                                      **({"advice": current.advice} if current.advice else {}),
                                      "checkedTurns": len(current.windows), "finishedAt": current.finished_at,
                                      **{key: value for key, value in (current.evaluation or {}).items()
                                         if key != "summary"}}
                atomic_write_json(record / "summary.json", summary)
            except (OSError, json.JSONDecodeError):
                pass

    def _give_up(self, reason: str, code: str, detail: str | None = None) -> None:
        self._conclude("unavailable", ui_text("chimeraForecast.cannotRun", reason=reason), code, detail)

    def _start(self, state: dict[str, Any], capture: Any) -> None:
        assert self.battle is not None
        current = self.battle
        folder = getattr(capture, "folder", None)
        capture_status = getattr(capture, "status", None)
        if getattr(capture, "generation", None) != current.generation or capture_status == "waiting":
            if self.clock() - current.started_at > CAPTURE_WAIT_SECONDS:
                self._give_up(ui_text("chimeraForecast.openingNotSaved"), "capture_timeout")
            return
        if capture_status != "saved" or not isinstance(folder, Path):
            missing = str(getattr(capture, "reason", None) or capture_status)
            self._give_up(ui_text("chimeraForecast.openingNotSavedReason", missing=missing), "capture_unavailable", missing)
            return
        opening = getattr(capture, "opening", None) or {}
        static_state = dict(getattr(capture, "static_payload", None) or {})
        if isinstance(opening.get("rotationIdentity"), dict):
            static_state["rotationIdentity"] = opening["rotationIdentity"]
        start_selection = opening.get("chimeraStartSelection")
        strategy = current.strategy or {}
        memory = current.memory
        pid = state.get("pid")
        job = _Job()
        engine = self.prestarter.take()

        def work() -> None:
            try:
                provenance = json.loads((folder / "capture-provenance.json").read_text(encoding="utf-8"))
                bundle = self.bundle_provider(int(pid))
                probe = bundle / "raid_offline_probe.exe"
                if not (folder / "packed" / "conversion-report.json").is_file():
                    shutil.rmtree(folder / "packed", ignore_errors=True)
                    self.converter(folder, probe)
                team = {"heroTypeIds": provenance.get("teamHeroTypeIds") or [],
                        "heroIds": provenance.get("teamHeroIds") or []}
                result = self.runner(probe, folder / "packed", strategy, capability_memory=memory,
                                     static_state=static_state, team_selection=team,
                                     start_selection=start_selection if isinstance(start_selection, dict) else None,
                                     timeout_seconds=SIMULATION_TIMEOUT_SECONDS, cancel=job.cancel, engine=engine,
                                     stop_when_decided=True)
                job.result = result
                job.record = self._save(strategy, provenance, folder.name, result)
            except (ForecastSetupError, ConversionError, OSError, ValueError) as error:
                job.error = str(error)
            except Exception as error:  # Never let the forecast thread take down control.
                job.error = f"{type(error).__name__}: {error}"

        job.thread = threading.Thread(target=work, daemon=True, name="chimera-forecast")
        current.job = job
        current.status = "running"
        self.emit(ui_text("chimeraForecast.started"))
        job.thread.start()

    def _save(self, strategy: dict[str, Any], provenance: dict[str, Any], capture_id: str,
              result: dict[str, Any]) -> Path | None:
        """Saved like a strategy simulation, so the report view can open it."""
        record_id = BATTLE_FORECAST_PREFIX + time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
        folder = self.work_root / record_id
        try:
            folder.mkdir(parents=True, exist_ok=False)
            run = summarize_run(result, strategy)
            run["index"] = 1
            atomic_write_json(folder / "strategy.json", strategy)
            write_run(folder, 1, result)
            atomic_write_json(folder / "summary.json", {
                "schema": 1, "id": record_id, "kind": "battle", "createdAt": time.strftime("%Y-%m-%d %H:%M:%S"),
                "status": "complete",
                "strategy": {"id": strategy.get("id"), "name": strategy.get("name"),
                             "rules": len(strategy.get("rules") or [])},
                "capture": {"id": capture_id, "stageId": provenance.get("stageId"), "seed": provenance.get("seed"),
                            "teamHeroTypeIds": provenance.get("teamHeroTypeIds"),
                            "bossHeroTypeId": provenance.get("bossHeroTypeId"),
                            "difficulty": difficulty_for_stage(provenance.get("stageId"))},
                "runs": [run], "aggregate": aggregate([run], strategy)})
        except OSError:
            return None
        finally:
            _prune(self.work_root)
        return folder

    def _apply(self, state: dict[str, Any]) -> ChimeraForecastRetry | None:
        assert self.battle is not None and self.battle.job is not None
        current = self.battle
        job = current.job
        if job.error or not job.result:
            self._give_up(job.error or ui_text("forecast.noResult"), "setup_failed" if job.error else "no_result", job.error)
            return None
        result = job.result
        strategy = current.strategy or {}
        evaluation = evaluate_forecast(strategy, result)
        if (evaluation["verdict"] == "retry" and evaluation["cause"] == "damage" and current.windows
                and not any(window_difference(result, current.windows[turn], current.commands.get(turn))
                            for turn in current.windows)
                and not damage_checked(result.get("decisions") or [], current.windows)):
            # The regroup would rest on the simulated damage alone, and no live turn has
            # confirmed yet that the simulation counts damage as the game does.
            if len(current.windows) < DAMAGE_CHECK_WINDOWS:
                current.awaiting_windows = len(current.windows)
                return None
            self._give_up(ui_text("chimeraForecast.noLiveTurns"), "no_live_windows")
            return None
        current.evaluation = evaluation
        if evaluation["verdict"] == "unavailable":
            self._give_up(ui_text("chimeraForecast.unfinished", reason=str(result.get("reason"))), str(result.get("reason") or "no_result"))
            return None
        if not current.windows:
            self._give_up(ui_text("chimeraForecast.noLiveTurns"), "no_live_windows")
            return None
        for turn in sorted(current.windows):
            difference = window_difference(result, current.windows[turn], current.commands.get(turn))
            if difference:
                self._conclude("unavailable", ui_text("chimeraForecast.differs", difference=difference),
                               "live_turn_differs", difference)
                return None
        current.result = result
        record_id = job.record.name if job.record else None
        checked = len(current.windows)
        missing = evaluation["missingTrialIds"]
        impossible = evaluation.get("impossibleTrialIds")
        damage_note = None if evaluation["damage"] is None else ui_text(
            "chimeraForecast.damage", damage=damage_text(evaluation["damage"]),
            hasMinimum=evaluation["minimumDamage"] > 0, minimum=damage_text(evaluation["minimumDamage"]))
        so_far = evaluation.get("damageSoFar")
        if damage_note is None and isinstance(so_far, (int, float)) and not isinstance(so_far, bool):
            # Ended once the regroup was certain: the damage up to that Boss turn, not the battle's.
            damage_note = ui_text("chimeraForecast.damageSoFar", bossTurn=evaluation.get("bossTurns"),
                                  damage=damage_text(so_far))
        trial_note = (ui_text("chimeraForecast.trialsImpossible", bossTurn=evaluation.get("impossibleBossTurn"),
                              trials=", ".join(map(str, impossible))) if impossible
                      else ui_text("chimeraForecast.trialsDone") if not missing
                      else ui_text("chimeraForecast.trialsMissing", trials=", ".join(map(str, missing))))
        stuck = evaluation.get("stuck") if isinstance(evaluation.get("stuck"), dict) else None
        stuck_note = None
        if stuck:
            type_id = stuck.get("activeHeroTypeId")
            hero = _names_by_type(state).get(type_id, f"英雄 {type_id}")
            reason = stuck.get("reason")
            stuck_note = ui_text("chimeraForecast.stuck", bossTurn=stuck.get("bossTurns"), hero=hero,
                                 reason=ui_text(f"stuck.{reason}") if reason in STUCK_REASONS else str(reason))
        details = ui_text("forecast.separator").join(part for part in (stuck_note, trial_note, damage_note) if part)
        summary = {"seconds": result.get("elapsedSeconds"), "checked": checked, "details": details}
        if evaluation["verdict"] == "continue":
            self._conclude("applied", ui_text("chimeraForecast.continue", **summary), "continue")
            return None
        objectives = strategy.get("objectives") if isinstance(strategy.get("objectives"), dict) else {}
        behavior = objectives.get("onMandatoryTrialImpossible", "free_regroup_and_retry_manual")
        message = ui_text("chimeraForecast.retry", **summary)
        self._conclude("applied", message, "retry")
        return ChimeraForecastRetry(cause=evaluation["cause"] or "goals", behavior=str(behavior),
                                    message=message, record_id=record_id)

    def telemetry(self) -> dict[str, Any] | None:
        current = self.battle
        if current is None:
            return None
        payload: dict[str, Any] = {"status": current.status, "reason": current.reason,
                                   "conclusion": current.conclusion, "finishedAt": current.finished_at,
                                   "checkedTurns": len(current.windows), "battleGeneration": current.generation}
        if current.advice:
            payload["advice"] = current.advice
        if current.job and current.job.record:
            payload["recordId"] = current.job.record.name
        evaluation = current.evaluation
        if evaluation:
            payload.update({key: evaluation.get(key) for key in
                            ("verdict", "cause", "goalsMet", "missingTrialIds", "damage", "minimumDamage", "bossTurns",
                             "damageSoFar")})
            stuck = evaluation.get("stuck")
            if isinstance(stuck, dict):
                payload["stuck"] = {key: stuck.get(key) for key in
                                    ("reason", "turn", "bossTurns", "form", "activeHeroTypeId")}
        return payload
