"""Battle-start devour-order forecast for the live Hydra controller.

At the opening player window the agent has already published this battle's
original BattleSetup/BattleSettings JSON. A background thread converts them
with the isolated original runtime, simulates the battle with the running
strategy (``hydra_forecast.run_forecast``) and hands back the predicted mark
order. The live battle keeps running meanwhile; before the forecast is used,
every player window that already happened must match it exactly (turn,
actor, all four RNG words, opening mark). Only then may a predicted
violation of ``devourOrderRetryConditions`` trigger the normal free regroup.
Any failure is reported and leaves the reactive per-mark check in charge.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time
from typing import Any, Callable

from convert_hydra_replay_source import ConversionError, convert
from damage_units import damage_text
from forecast_advice import advice as failure_note
from engine_prestart import EnginePrestarter
from hydra_forecast import DECIDED_HORIZON, MAX_GAME_TURN, evaluate_conditions, retry_is_certain, run_forecast
from hydra_replay_source import ReplaySourceError, validate_replay_source
from hydra_simulation import HydraSimulationSession, battle_report, forecast_run
from raid_processes import is_supported_raid_executable, process_path
from simulation_common import (DAMAGE_CHECK_WINDOWS, battle_snapshot, damage_checked, decision_damage_parity,
                               write_run)
from strategy_storage import atomic_write_bytes, atomic_write_json
from ui_text import ui_text


PROJECT_ROOT = Path(
    os.environ.get("CHIMERA_PROJECT_ROOT", Path(__file__).resolve().parent.parent)
).resolve()
RESOURCE_ROOT = Path(
    os.environ.get("CHIMERA_RESOURCE_ROOT", getattr(sys, "_MEIPASS", PROJECT_ROOT))
).resolve()
PROBE_CANDIDATES = (
    RESOURCE_ROOT / "offline" / "raid_offline_probe.exe",
    PROJECT_ROOT / "build" / "offline-runtime" / "Release" / "raid_offline_probe.exe",
)
STATIC_DATA_ROOT = (Path(os.environ.get("USERPROFILE", str(Path.home())))
                    / "AppData" / "LocalLow" / "Plarium" / "Raid_ Shadow Legends" / "static-data")
WORK_ROOT = PROJECT_ROOT / "cache" / "hydra-forecast"
RUNTIME_ROOT = PROJECT_ROOT / "runtime" / "hydra-forecast"
# Engines started ahead of their battle wait here for its files (engine_prestart).
PRESTART_ROOT = PROJECT_ROOT / "cache" / "engine-prestart"
KEEP_WORK_DIRECTORIES = 12
INPUT_WAIT_SECONDS = 20.0
# A forecast's report is opened as a Hydra simulation report with this prefix
# before its folder name (hydra_simulation_service; the Chimera battle reports use it too).
REPORT_PREFIX = "battle-"
STUCK_REASONS = {"no_matching_rule", "rule_command_not_legal", "no_progress", "engine_rejected_command"}


class ForecastSetupError(RuntimeError):
    """A stable, user-facing reason why no forecast can run."""


def minimum_damage(config: dict[str, Any]) -> float:
    objectives = config.get("objectives")
    value = objectives.get("minimumDamage", 0) if isinstance(objectives, dict) else 0
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def forecast_enabled(config: dict[str, Any]) -> bool:
    objectives = config.get("objectives")
    return (isinstance(objectives, dict)
            and objectives.get("devourOrderForecast") is True
            and (bool(objectives.get("devourOrderRetryConditions")) or minimum_damage(config) > 0))


def probe_source() -> Path:
    for candidate in PROBE_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise ForecastSetupError(ui_text("hydraForecast.probeMissing"))


def game_build_directory(pid: int) -> Path:
    path = process_path(pid)
    if not path or not is_supported_raid_executable(path):
        raise ForecastSetupError(ui_text("hydraForecast.gameFolderUnknown"))
    return Path(path).resolve().parent


def newest_static_data() -> Path:
    candidates = [item for item in STATIC_DATA_ROOT.glob("*/*") if item.is_file()]
    if not candidates:
        raise ForecastSetupError(ui_text("hydraForecast.staticDataMissing"))
    return max(candidates, key=lambda item: item.stat().st_mtime_ns)


_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def _file_sha256(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _HASH_CACHE:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        _HASH_CACHE[key] = digest.hexdigest()
    return _HASH_CACHE[key]


def ensure_runtime_bundle(probe: Path, build: Path, static_data: Path,
                          root: Path = RUNTIME_ROOT) -> Path:
    """Content-addressed private copy of the engine files beside the probe.

    The probe grants its AppContainer read access to its own directory only,
    so the game files are copied there; the game installation is untouched.
    """
    files = {
        "raid_offline_probe.exe": probe,
        "GameAssembly.dll": build / "GameAssembly.dll",
        "baselib.dll": build / "baselib.dll",
        "il2cpp_data/Metadata/global-metadata.dat":
            build / "Raid_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat",
        "static-data.msgpack": static_data,
    }
    for source in files.values():
        if not source.is_file():
            raise ForecastSetupError(ui_text("hydraForecast.engineFileMissing", sourceName=source.name))
    hashes = {name: _file_sha256(source) for name, source in files.items()}
    key = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode("ascii")).hexdigest()[:24]
    target = root / key

    def complete() -> bool:
        try:
            recorded = json.loads((target / "bundle.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return (isinstance(recorded, dict) and recorded.get("files") == hashes
                and all((target / name).is_file() for name in files))

    if complete():
        return target
    staging = root / f".{key}.{os.getpid()}.{int(time.time() * 1000)}"
    (staging / "il2cpp_data" / "Metadata").mkdir(parents=True, exist_ok=True)
    (staging / "il2cpp_data" / "etc").mkdir(parents=True, exist_ok=True)
    try:
        for name, source in files.items():
            shutil.copyfile(source, staging / name)
            if _file_sha256(staging / name) != hashes[name]:
                raise ForecastSetupError(ui_text("hydraForecast.engineFileCopyInvalid", name=name))
        atomic_write_json(staging / "bundle.json", {
            "schema": 1, "files": hashes,
            "sources": {name: str(source) for name, source in files.items()},
            "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        # Another controller may have finished the same content meanwhile;
        # never remove a complete bundle that a running probe could be using.
        if not complete():
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            os.replace(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    for stale in root.iterdir():
        if stale.is_dir() and stale.name != key and not stale.name.startswith("."):
            shutil.rmtree(stale, ignore_errors=True)
    return target


def _prune_work(root: Path) -> None:
    try:
        entries = sorted((item for item in root.iterdir() if item.is_dir()),
                         key=lambda item: item.stat().st_mtime)
    except OSError:
        return
    for stale in entries[:-KEEP_WORK_DIRECTORIES]:
        shutil.rmtree(stale, ignore_errors=True)


def recent_forecasts(limit: int = 5, root: Path | None = None) -> list[dict[str, Any]]:
    """Newest-first summaries of saved battle forecasts for the interface.

    Reads only each battle's small verdict.json; a directory without one is a
    forecast still running (or interrupted before its conclusion).
    """
    root = root or WORK_ROOT
    try:
        folders = [item for item in root.iterdir() if item.is_dir()]
    except OSError:
        return []

    def started(folder: Path) -> int:
        suffix = folder.name.rsplit("-", 1)[-1]
        return int(suffix) if suffix.isdigit() else 0

    summaries: list[dict[str, Any]] = []
    for folder in sorted(folders, key=started, reverse=True)[:limit]:
        summary: dict[str, Any] = {
            "id": folder.name, "battleSetupId": folder.name.rsplit("-", 1)[0],
            "startedAt": time.strftime("%H:%M:%S", time.localtime(started(folder) / 1000)),
            "status": "running",
        }
        try:
            verdict = json.loads((folder / "verdict.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            verdict = None
        if isinstance(verdict, dict):
            for key in ("status", "verdict", "reason", "conclusion", "finishedAt", "checkedWindows",
                        "marks", "horizon", "turn", "elapsedSeconds", "predictedDamage", "minimumDamage", "advice",
                        "stuck"):
                if key in verdict:
                    summary[key] = verdict[key]
            # Records from before 1.1.1 get their explanation on reading.
            if summary.get("status") in ("unavailable", "not_opening") and not summary.get("advice"):
                summary["advice"] = failure_note("hydra", summary.get("reason"))
        elif (folder / "forecast.json").is_file() or time.time() - started(folder) / 1000 > 600:
            # Finished without a recorded conclusion (older build or the
            # controller stopped first); never show it as still running.
            summary["status"] = "unrecorded"
        if (folder / "summary.json").is_file():
            summary["recordId"] = REPORT_PREFIX + folder.name
        summaries.append(summary)
    return summaries


def save_report(folder: Path, strategy: dict[str, Any], provenance: dict[str, Any],
                forecast: dict[str, Any]) -> str | None:
    """The forecast as a one-run simulation report in its own folder; its id, or None."""
    record_id = REPORT_PREFIX + folder.name
    try:
        report = battle_report(record_id, strategy, provenance, f"forecast:{folder.name}", forecast)
        if report is None:
            return None
        summary, run = report
        write_run(folder, 1, run)
        atomic_write_json(folder / "summary.json", summary)
    except Exception:  # The forecast itself stands without its report.
        return None
    return record_id


def stuck_detail(forecast: dict[str, Any]) -> dict[str, Any] | None:
    """Where the rules left a hero without an action, when that ended the forecast."""
    run = forecast_run(forecast) if forecast.get("status") != "complete" else None
    stuck = run.get("stuck") if run else None
    return {key: stuck.get(key) for key in ("reason", "turn", "hydraTurns", "activeHeroTypeId")} \
        if isinstance(stuck, dict) else None


def _keep_snapshot(state: dict[str, Any], record: dict[str, Any]) -> None:
    # Health, effects and cooldowns before each action, for the report's log.
    record["snapshot"] = battle_snapshot(state)


def live_window(state: dict[str, Any]) -> dict[str, Any] | None:
    """The fields of one live player window compared with the forecast."""
    battle = state.get("battle")
    rng = state.get("battleRandom")
    if (not isinstance(battle, dict) or battle.get("waitingForManualCommand") is not True
            or not isinstance(rng, dict) or rng.get("available") is not True
            or not isinstance(rng.get("words"), list) or rng.get("turn") != battle.get("turn")):
        return None
    return {"turn": battle.get("turn"), "playerTurnCount": battle.get("playerTurnCount"),
            "activeHeroId": state.get("activeHeroId"),
            "activeHeroTypeId": state.get("activeHeroTypeId"),
            "words": list(rng["words"]), "damage": battle.get("currentDamage")}


def damage_so_far(forecast: dict[str, Any]) -> float | None:
    """A forecast ended once the regroup was certain: the Hydra damage up to the turn it stopped."""
    damage = forecast.get("hydraDamage")
    return (damage if forecast.get("horizon") == DECIDED_HORIZON and isinstance(damage, (int, float))
            and not isinstance(damage, bool) else None)


def window_difference(forecast: dict[str, Any], window: dict[str, Any]) -> str | None:
    entry = next((item for item in forecast.get("decisions", [])
                  if item.get("turn") == window["turn"]), None)
    if entry is None:
        return ui_text("hydraForecast.turnNotForecast", turn=window["turn"])
    for key, message in (("playerTurnCount", "hydraForecast.turnActionCountDiffers"), ("activeHeroId", "hydraForecast.turnHeroDiffers"),
                         ("activeHeroTypeId", "hydraForecast.turnHeroTypeDiffers")):
        if entry.get(key) != window[key]:
            return ui_text(message, turn=window["turn"])
    if entry.get("rngBefore") != window["words"]:
        return ui_text("hydraForecast.turnRandomDiffers", turn=window["turn"])
    # Same turn order and random state, yet another damage: the simulation counts damage
    # differently from the game (a game update changed it once), so its total is not the game's.
    if decision_damage_parity(forecast.get("decisions") or [], window["turn"], window.get("damage")) == "differs":
        return ui_text("hydraForecast.turnDamageDiffers", turn=window["turn"],
                       live=damage_text(window["damage"]), forecast=damage_text(entry.get("damage")))
    return None


@dataclass
class ForecastJob:
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    work: Path | None = None
    record: str | None = None  # the report's id (save_report)


@dataclass
class BattleForecast:
    key: tuple[Any, Any]
    status: str = "waiting_input"
    started_at: float = field(default_factory=time.monotonic)
    job: ForecastJob | None = None
    windows: dict[int, dict[str, Any]] = field(default_factory=dict)
    opening_marked_actor: int | None = None
    result: dict[str, Any] | None = None
    evaluation: dict[str, Any] | None = None
    divergence_reported: bool = False
    reason: str | None = None
    conclusion: str | None = None
    finished_at: str | None = None
    advice: dict[str, str] | None = None
    stuck: dict[str, Any] | None = None
    # Live turns seen when a damage-only verdict was put off for want of a damage to check.
    awaiting_windows: int | None = None


@dataclass(frozen=True)
class ForecastRetry:
    condition_index: int
    mark_index: int
    relation: str
    expected_hero_type_ids: tuple[int, ...]
    actual_hero_type_id: int
    predicted_sequence: tuple[str, ...]
    apply_turn: int
    mark_limit: int | None = None
    cause: str = "marked"
    predicted_damage: int | None = None
    minimum_damage: float | None = None
    swallowed: bool = False  # the violation is an actual swallow (1.1.1 "never devoured")


# Reason codes with a readable name (hydraForecast.reason.<code>).
REASON_LABELS = {"isolated_engine_failed", "forecast_timeout", "isolated_engine_not_policy_driven", "mark_event_streams_disagree",
                 "policy_stopped", "policy_command_rejected", "decision_state_unavailable", "enemy_ai_command_unavailable",
                 "probe_report_missing"}


def reason_label(reason: str | None) -> str:
    if not reason:
        return ui_text("hydraForecast.unknownReason")
    text = str(reason)
    head = text.split(":", 1)[0]
    return ui_text("hydraForecast.reasonLabel", label=ui_text(f"hydraForecast.reason.{head}"), code=text) if head in REASON_LABELS else text


def _names_by_type(state: dict[str, Any]) -> dict[int, str]:
    return {hero.get("typeId"): str(hero.get("name") or f"英雄 {hero.get('typeId')}")
            for hero in state.get("heroes", []) if isinstance(hero, dict)
            and isinstance(hero.get("typeId"), int)}


class HydraForecastMonitor:
    """One forecast per Hydra battle; consulted on every live decision."""

    def __init__(self, emit: Callable[[str], None] | None = None,
                 runner: Callable[..., dict[str, Any]] = run_forecast,
                 converter: Callable[[Path, Path], dict[str, Any]] = convert,
                 bundle_provider: Callable[[int], Path] | None = None,
                 work_root: Path = WORK_ROOT,
                 validator: Callable[..., tuple[dict[str, Any], bytes, bytes]] = validate_replay_source,
                 prestarter: EnginePrestarter | None = None):
        self.emit = emit or (lambda text: print(text, flush=True))
        self.runner = runner
        self.converter = converter
        self.validator = validator
        self.bundle_provider = bundle_provider or (lambda pid: ensure_runtime_bundle(
            probe_source(), game_build_directory(pid), newest_static_data()))
        self.work_root = work_root
        self.battle: BattleForecast | None = None
        # The next battle's engine, started during the regroup (engine_prestart).
        self.prestarter = prestarter or EnginePrestarter("forecast", str(MAX_GAME_TURN), PRESTART_ROOT / "hydra")

    def cancel(self) -> None:
        if self.battle and self.battle.job:
            self.battle.job.cancel.set()

    def prestart(self, config: dict[str, Any], pid: int) -> None:
        """Start the next battle's engine now, while the game loads that battle."""
        if forecast_enabled(config):
            self.prestarter.prestart(lambda: self.bundle_provider(int(pid)) / "raid_offline_probe.exe")

    def verdict_ready(self, state: dict[str, Any]) -> bool:
        """This battle's forecast has finished and its verdict is not read yet: the
        controller reads it at once instead of at the next hero turn."""
        current = self.battle
        rng = state.get("battleRandom")
        job = current.job if current else None
        return (current is not None and isinstance(rng, dict)
                and current.key == (state.get("battleGeneration"), rng.get("battleSetupId"))
                and current.status == "running" and job is not None and job.thread is not None
                and not job.thread.is_alive()
                and (current.awaiting_windows is None or len(current.windows) > current.awaiting_windows))

    def observe(self, config: dict[str, Any], state: dict[str, Any], *, ipc: Any,
                capability_memory: Any, marked_target: Callable[[dict[str, Any]], Any],
                tracker_armed: bool) -> ForecastRetry | None:
        if not forecast_enabled(config):
            return None
        rng = state.get("battleRandom")
        battle = state.get("battle", {})
        if not isinstance(rng, dict) or not isinstance(battle, dict):
            return None
        key = (state.get("battleGeneration"), rng.get("battleSetupId"))
        if self.battle is None or self.battle.key != key:
            self.cancel()
            self.battle = BattleForecast(key=key)
            opening = battle.get("playerTurnCount") in (0, 1) and tracker_armed
            if not opening:
                self._conclude("not_opening", ui_text("hydraForecast.notOpening"), "not_opening")
                return None
            marked = marked_target(state)
            self.battle.opening_marked_actor = marked.get("id") if isinstance(marked, dict) else None
        current = self.battle
        window = live_window(state)
        if window is not None and current.status in ("waiting_input", "running", "applied"):
            current.windows.setdefault(window["turn"], window)
        if current.status == "waiting_input":
            self._start(config, state, ipc, capability_memory)
            return None
        if current.status == "running":
            job = current.job
            if job is None or job.thread is None or job.thread.is_alive():
                return None
            return self._apply(config, state)
        if current.status == "applied" and current.result and window is not None \
                and not current.divergence_reported:
            difference = window_difference(current.result, window)
            if difference:
                current.divergence_reported = True
                self.emit(ui_text("hydraForecast.deviated", difference=difference))
        return None

    def _conclude(self, status: str, conclusion: str, reason: str | None = None,
                  detail: str | None = None) -> None:
        """Record, print and persist the battle's final forecast outcome."""
        assert self.battle is not None
        current = self.battle
        current.status = status
        current.reason = reason
        current.conclusion = conclusion
        record = current.job.record if current.job else None
        # Why it could not conclude and what to do (shown next to the conclusion).
        current.advice = (failure_note("hydra", reason, detail, report=record is not None)
                          if status in ("unavailable", "not_opening") else None)
        current.finished_at = time.strftime("%H:%M:%S")
        self.emit(conclusion)
        work = current.job.work if current.job else None
        if work is not None and work.is_dir():
            try:
                atomic_write_json(work / "verdict.json", {
                    "schema": 1, "status": status, "reason": reason,
                    "conclusion": conclusion, "checkedWindows": len(current.windows),
                    "evaluation": current.evaluation,
                    "recordedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    **(self.telemetry() or {}),
                })
                if record is not None:
                    # The report shows the live conclusion above its findings.
                    summary = json.loads((work / "summary.json").read_text(encoding="utf-8"))
                    summary["verdict"] = {"status": status, "reason": reason, "conclusion": conclusion,
                                          "verdict": (current.evaluation or {}).get("verdict"),
                                          "finishedAt": current.finished_at}
                    atomic_write_json(work / "summary.json", summary)
            except (OSError, json.JSONDecodeError):
                pass

    def _give_up(self, reason: str, code: str, detail: str | None = None) -> None:
        self._conclude("unavailable", ui_text("hydraForecast.cannotRun", reason=reason), code, detail)

    def _start(self, config: dict[str, Any], state: dict[str, Any], ipc: Any,
               capability_memory: Any) -> None:
        assert self.battle is not None
        current = self.battle
        source = ipc.replay_input()
        if not isinstance(source, dict) or source.get("battleGeneration") != state.get("battleGeneration"):
            if time.monotonic() - current.started_at > INPUT_WAIT_SECONDS:
                self._give_up(ui_text("hydraForecast.agentNoOpening"), "capture_timeout")
            return
        if source.get("status") != "captured":
            missing = str(source.get("reason") or source.get("status"))
            self._give_up(ui_text("hydraForecast.agentOpeningFailed", missing=missing), "capture_unavailable", missing)
            return
        battle = state.get("battle", {})
        if battle.get("playerTurnCount") not in (0, 1):
            self._give_up(ui_text("hydraForecast.openingWindowPassed"), "opening_window_passed")
            return
        account = ipc.account()
        account_name = account.get("accountName") if isinstance(account, dict) else None
        try:
            provenance, setups, settings = self.validator(
                source, state, account, account_name if isinstance(account_name, str) else "")
        except ReplaySourceError as error:
            if str(error).startswith("opening_") and time.monotonic() - current.started_at <= INPUT_WAIT_SECONDS:
                return  # The opening snapshot may still lack hero models.
            self._give_up(ui_text("hydraForecast.openingInvalid", error=error), "opening_validation_failed", str(error))
            return
        lifecycle = ipc.lifecycle() or {}
        section = lifecycle.get("battle") if isinstance(lifecycle, dict) else None
        team = ({"heroTypeIds": list(section["heroTypeIds"]),
                 "heroIds": list(section.get("heroIds") or provenance["teamHeroIds"])}
                if isinstance(section, dict) and isinstance(section.get("heroTypeIds"), list)
                and len(section["heroTypeIds"]) == 6
                else {"heroTypeIds": provenance["teamHeroTypeIds"],
                      "heroIds": provenance["teamHeroIds"]})
        strategy = copy.deepcopy(config)
        memory = copy.deepcopy(capability_memory)
        pid = state.get("pid")
        job = ForecastJob()
        engine = self.prestarter.take()

        def work() -> None:
            try:
                bundle = self.bundle_provider(int(pid))
                folder = self.work_root / f"{provenance['battleSetupId']}-{int(time.time() * 1000)}"
                folder.mkdir(parents=True, exist_ok=False)
                job.work = folder
                atomic_write_bytes(folder / "battle-setup.json", setups)
                atomic_write_bytes(folder / "battle-settings.json", settings)
                atomic_write_json(folder / "capture-provenance.json", provenance)
                atomic_write_json(folder / "strategy.json", strategy)
                self.converter(folder, bundle / "raid_offline_probe.exe")
                objectives = strategy.get("objectives") if isinstance(strategy.get("objectives"), dict) else {}
                result = self.runner(bundle / "raid_offline_probe.exe", folder / "packed", strategy,
                                     team_selection=team, capability_memory=memory,
                                     cancel=job.cancel, session_factory=HydraSimulationSession,
                                     on_decision=_keep_snapshot, engine=engine,
                                     early_retry=retry_is_certain(objectives.get("devourOrderRetryConditions")))
                result["bundle"] = bundle.name
                # The snapshots and engine rows are in the report's run file.
                compact = {key: value for key, value in result.items() if key != "engineTurns"}
                compact["decisions"] = [{key: value for key, value in decision.items() if key != "snapshot"}
                                        for decision in result.get("decisions") or [] if isinstance(decision, dict)]
                atomic_write_json(folder / "forecast.json", compact)
                job.record = save_report(folder, strategy, {**provenance, "teamHeroTypeIds": team["heroTypeIds"]},
                                         result)
                job.result = result
            except (ForecastSetupError, ConversionError) as error:
                job.error = str(error)
            except Exception as error:  # Never let the forecast thread take down control.
                job.error = f"{type(error).__name__}: {error}"
            finally:
                _prune_work(self.work_root)

        job.thread = threading.Thread(target=work, daemon=True, name="hydra-forecast")
        current.job = job
        current.status = "running"
        self.emit(ui_text("hydraForecast.started"))
        job.thread.start()

    def _apply(self, config: dict[str, Any], state: dict[str, Any]) -> ForecastRetry | None:
        assert self.battle is not None and self.battle.job is not None
        current = self.battle
        job = current.job
        if job.error or not job.result:
            reason = job.error or ui_text("forecast.noResult")
            self._conclude("unavailable", ui_text("hydraForecast.cannotJudge", reason=reason),
                           "setup_failed" if job.error else "no_result", job.error)
            return None
        result = job.result
        if result.get("status") != "complete":
            reason = str(result.get("reason"))
            stuck = stuck_detail(result)
            current.stuck = stuck
            label = reason_label(reason)
            if stuck:
                type_id = stuck.get("activeHeroTypeId")
                code = stuck.get("reason")
                label = ui_text("hydraForecast.stuck", turn=stuck.get("turn"),
                                hero=_names_by_type(state).get(type_id, f"英雄 {type_id}"),
                                reason=ui_text(f"stuck.{code}") if code in STUCK_REASONS else str(code))
            self._conclude("unavailable", ui_text("hydraForecast.cannotJudge", reason=label), reason)
            return None
        marks = result.get("marks", [])
        if (marks and marks[0].get("applyTurn") == 0
                and current.opening_marked_actor != marks[0].get("actorId")):
            self._conclude("unavailable", ui_text("hydraForecast.openingMarkDiffers"), "opening_mark_differs")
            return None
        if not current.windows:
            self._conclude("unavailable", ui_text("hydraForecast.noLiveTurns"), "no_live_windows")
            return None
        for turn in sorted(current.windows):
            difference = window_difference(result, current.windows[turn])
            if difference:
                self._conclude("unavailable", ui_text("hydraForecast.differs", difference=difference),
                               "live_window_differs", difference)
                return None
        objectives = config.get("objectives", {})
        conditions = objectives.get("devourOrderRetryConditions", []) if isinstance(objectives, dict) else []
        evaluation = evaluate_conditions(conditions, result, minimum_damage(config))
        violations = evaluation.get("violations") or []
        if (evaluation["verdict"] == "retry" and all(item.get("cause") == "damage" for item in violations)
                and not damage_checked(result.get("decisions") or [], current.windows)):
            # The regroup would rest on the simulated damage alone, and no live turn has
            # confirmed yet that the simulation counts damage as the game does.
            if len(current.windows) < DAMAGE_CHECK_WINDOWS:
                current.awaiting_windows = len(current.windows)
                return None
            self._conclude("unavailable", ui_text("hydraForecast.noLiveTurns"), "no_live_windows")
            return None
        current.result = result
        current.evaluation = evaluation
        if evaluation["verdict"] not in ("retry", "continue"):
            reason = str(evaluation.get("reason"))
            self._conclude("unavailable", ui_text("hydraForecast.cannotJudge", reason=reason_label(reason)), reason)
            return None
        names = _names_by_type(state)
        sequence = tuple(names.get(mark["heroTypeId"], f"英雄 {mark['heroTypeId']}") for mark in marks)
        horizon = (ui_text("hydraForecast.battleEnd") if result.get("horizon") == "battle_finished"
                   else ui_text("hydraForecast.decidedTurn", turn=result.get("turn"))
                   if result.get("horizon") == DECIDED_HORIZON
                   else ui_text("hydraForecast.turnLimit", turn=result.get("turn")))
        checked = len(current.windows)
        order = " → ".join(f"{index}.{name}" for index, name in enumerate(sequence, 1)) or ui_text("hydraForecast.noMarks")
        self.emit(ui_text("hydraForecast.done", seconds=result.get("elapsedSeconds"), horizon=horizon, checked=checked, order=order))
        damage = evaluation.get("damage")
        damage_note = (ui_text("hydraForecast.damage", predicted=damage_text(damage["predicted"]), minimum=damage_text(damage["minimum"]))
                       if damage else None)
        ambiguous_turn = result.get("damageAmbiguousTurn")
        if evaluation["verdict"] == "retry":
            mark_violations = [item for item in evaluation["violations"] if item.get("cause") != "damage"]
            damage_violation = next((item for item in evaluation["violations"] if item.get("cause") == "damage"), None)
            # A current-damage condition too close to its threshold may decide differently live
            # from that turn on: only a violation decided before it justifies a regroup.
            decided_turn = mark_violations[0]["applyTurn"] if mark_violations else result.get("turn")
            if isinstance(ambiguous_turn, int) and (not isinstance(decided_turn, int) or ambiguous_turn <= decided_turn):
                self._conclude("unavailable", ui_text("hydraForecast.damageThreshold", turn=ambiguous_turn),
                               "damage_threshold_too_close")
                return None
            reasons = []
            if mark_violations:
                violation = mark_violations[0]
                name = names.get(violation["actualHeroTypeId"], f"英雄 {violation['actualHeroTypeId']}")
                reasons.append(ui_text("hydraForecast.swallowViolation" if violation.get("swallowed") else "hydraForecast.markViolation",
                                       mark=violation["markIndex"], name=name, turn=violation["applyTurn"],
                                       condition=violation["conditionIndex"] + 1))
            if damage_violation:
                reasons.append(ui_text("hydraForecast.damageMissed", damage=damage_note))
            so_far = damage_so_far(result)
            if so_far is not None:
                reasons.append(ui_text("hydraForecast.damageSoFar", turn=result.get("turn"), damage=damage_text(so_far)))
            self._conclude("applied", ui_text("hydraForecast.retry", reasons=ui_text("forecast.separator").join(reasons)), "retry")
            if not mark_violations:
                return ForecastRetry(
                    condition_index=-1, mark_index=0, relation="damage", expected_hero_type_ids=(),
                    actual_hero_type_id=0, predicted_sequence=sequence,
                    apply_turn=int(result.get("turn") or 0), cause="damage",
                    predicted_damage=damage_violation["predictedDamage"],
                    minimum_damage=damage_violation["minimumDamage"])
            violation = mark_violations[0]
            return ForecastRetry(
                condition_index=violation["conditionIndex"],
                mark_index=violation["markIndex"],
                relation=violation["relation"],
                expected_hero_type_ids=tuple(violation["expectedHeroTypeIds"]),
                actual_hero_type_id=violation["actualHeroTypeId"],
                predicted_sequence=sequence,
                apply_turn=violation["applyTurn"],
                mark_limit=violation.get("markLimit"),
                swallowed=bool(violation.get("swallowed")),
                predicted_damage=damage["predicted"] if damage else None,
                minimum_damage=damage["minimum"] if damage else None,
            )
        unresolved = evaluation.get("unresolved") or []
        parts = []
        if conditions:
            parts.append(ui_text("hydraForecast.conditionsMet", unresolved=len(unresolved)))
        if damage_note:
            parts.append(ui_text("hydraForecast.damageReached", damage=damage_note))
        self._conclude("applied", ui_text("hydraForecast.continue", parts=ui_text("forecast.separator").join(parts)), "continue")
        return None

    def telemetry(self) -> dict[str, Any] | None:
        current = self.battle
        if current is None:
            return None
        payload: dict[str, Any] = {"status": current.status, "checkedWindows": len(current.windows),
                                   "reason": current.reason, "conclusion": current.conclusion,
                                   "finishedAt": current.finished_at,
                                   "battleSetupId": current.key[1]}
        if current.advice:
            payload["advice"] = current.advice
        if current.job and current.job.record:
            payload["recordId"] = current.job.record
        if current.stuck:
            payload["stuck"] = current.stuck
        if current.result:
            payload["marks"] = [{"markIndex": mark["markIndex"], "heroTypeId": mark["heroTypeId"],
                                 "applyTurn": mark["applyTurn"]}
                                for mark in current.result.get("marks", [])]
            payload["horizon"] = current.result.get("horizon")
            # A forecast ended once the regroup was certain has no whole-battle damage, only
            # the damage up to the turn it stopped.
            payload["predictedDamage"] = (None if current.result.get("horizon") == DECIDED_HORIZON
                                          else current.result.get("hydraDamage"))
            payload["damageSoFar"] = damage_so_far(current.result)
            payload["turn"] = current.result.get("turn")
            payload["elapsedSeconds"] = current.result.get("elapsedSeconds")
        if current.evaluation:
            payload["verdict"] = current.evaluation.get("verdict")
            damage = current.evaluation.get("damage")
            if damage:
                payload["minimumDamage"] = damage["minimum"]
        return payload
