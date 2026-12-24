"""Controller lifecycle, cancellation, bounded logs and worker telemetry."""
from __future__ import annotations
import copy
import json
import locale
import os
import secrets
import re
import hashlib
import sys
from functools import lru_cache
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable
from agent_ipc import reload_block_reason
from boss_modes import MODE_SPECS, normalize_mode, mode_spec
from chimera_runtime import AGENT, PROJECT_ROOT, RESOURCE_ROOT as BUNDLE_ROOT, USER_STRATEGY, worker_command, require_expected_account
from controller_pause import ControllerPauseEvent, signal_controller_pause
from strategy_storage import atomic_write_json, revision
from decision_journal import DecisionJournal
from desktop_lifecycle import remove_session_file
from ui_text import render, ui_text

class LaunchCancelled(Exception):
    pass

def utf8_subprocess_environment() -> dict[str, str]:
    """Keep Python worker output decodable regardless of Windows code page."""
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONUTF8"] = "1"
    return environment


def decode_worker_output(value: bytes | str) -> str:
    """Decode packaged worker output without destroying legacy CP936 bytes."""
    if isinstance(value, str):
        return value
    encodings = ("utf-8-sig", locale.getpreferredencoding(False), "gb18030")
    attempted: set[str] = set()
    for encoding in encodings:
        normalized = encoding.lower()
        if normalized in attempted:
            continue
        attempted.add(normalized)
        try:
            return value.decode(encoding, errors="strict")
        except (LookupError, UnicodeDecodeError):
            continue
    return value.decode("utf-8", errors="replace")


def controller_exit_label(code: int, stop_requested: bool) -> str:
    if code == 6:
        return ui_text("manager.safeStop")
    if code == 7:
        return ui_text("manager.freeRegrouped")
    if code == 8:
        return ui_text("manager.pausedInGame")
    if code == 0 and stop_requested:
        return ui_text("manager.paused")
    if code == 0:
        return ui_text("manager.finished")
    return ui_text("manager.abnormalStop", code=code)


def diagnostic_console_text(line: str) -> str:
    # Keep user-facing explanations, excluding account binding and raw guard
    # dumps. Structured whitelisted records carry the decision inputs instead.
    # The journal keeps the Chinese text that message tokens stand for.
    line = render(line, "zh-CN")
    if "账户" in line or "玩家 ID" in line:
        return "[账户相关提示已省略]"
    line = line.split("；校验详情：", 1)[0]
    line = re.sub(r"0x[0-9a-fA-F]{6,}", "[address]", line)
    line = re.sub(r"(?i)(['\"]?(?:context|pointer|generator|modePtr|skillDataPtr|token|password|secret|authorization|cookie)['\"]?\s*[:=]\s*)(?:['\"][^'\"]*['\"]|[^,;\s}]+)", r"\1[redacted]", line)
    return line[:12000] + (" [truncated]" if len(line) > 12000 else "")


@lru_cache(maxsize=1)
def diagnostic_build_identity() -> dict:
    result = {}
    try:
        result['version'] = (BUNDLE_ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        result['agentSha256'] = hashlib.sha256(AGENT.read_bytes()).hexdigest()
        if getattr(sys, 'frozen', False):
            result['executableSha256'] = hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()
    except OSError:
        result['someBuildFieldsUnavailable'] = True
    return result


class ControllerManager:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.process: subprocess.Popen[Any] | None = None
        self.preparation_process: subprocess.Popen[Any] | None = None
        self.pid: int | None = None
        self.boss_mode = "chimera"
        self.status = ui_text("manager.stopped")
        self.error: str | None = None
        self.logs_by_mode: dict[str, deque[str]] = {
            mode: deque(maxlen=800) for mode in MODE_SPECS
        }
        self.stop_requested = False
        self.preparing = False
        self.closing = False
        self.pause_event: ControllerPauseEvent | None = None
        self.pause_token = ""
        self.worker_thread: threading.Thread | None = None
        self.config_path: Path | None = None
        self.running_revision: str | None = None
        self.strategy_id: str | None = None
        self.telemetry: dict[str, dict[str, Any]] = {mode: {} for mode in MODE_SPECS}
        self.log_session = secrets.token_hex(8)
        self.log_sequences = {mode: 0 for mode in MODE_SPECS}
        self.log_epochs = {mode: 0 for mode in MODE_SPECS}
        self.journal = DecisionJournal(PROJECT_ROOT / "logs")
        self.critical_journal = DecisionJournal(PROJECT_ROOT / "logs" / "critical", max_bytes=2 * 1024 * 1024, keep_files=16)
        self.diagnostic_run: str | None = None
        self.decision_numbers = {mode: 0 for mode in MODE_SPECS}

    def record_diagnostic(self, event: str, mode: str, **fields: Any) -> None:
        was_disabled = self.journal.disabled
        written = self.journal.write(event, bossMode=mode, run=self.diagnostic_run,
                                     strategyId=self.strategy_id, runningRevision=self.running_revision,
                                     decisionNumber=self.decision_numbers[mode], **fields)
        important_console = event == "console" and any(word in fields.get("message", "")
            for word in ("结算", "重整", "暂停", "停止", "失败", "退出", "异常"))
        if event in {"start", "stop", "lifecycle"} or important_console:
            critical_was_disabled = self.critical_journal.disabled
            critical_written = self.critical_journal.write(event, bossMode=mode, run=self.diagnostic_run,
                strategyId=self.strategy_id, runningRevision=self.running_revision,
                decisionNumber=self.decision_numbers[mode], **fields)
            if not critical_written and not critical_was_disabled and written:
                self.logs_by_mode[mode].append(ui_text("manager.criticalLogFailed"))
                self.log_sequences[mode] += 1
        if not written and not was_disabled:
            self.logs_by_mode[mode].append(ui_text("manager.diagnosticsFailed", error=self.journal.error))
            self.log_sequences[mode] += 1

    def append(self, line: str, boss_mode: str | None = None) -> None:
        line = str(line).rstrip()
        if not line:
            return
        with self.lock:
            mode = normalize_mode(boss_mode or self.boss_mode)
            if line.startswith("@@raid-telemetry "):
                try:
                    value = json.loads(line[len("@@raid-telemetry "):])
                    if isinstance(value, dict):
                        self.telemetry[mode].update(value)
                        if isinstance(value.get("decision"), dict):
                            self.decision_numbers[mode] += 1
                            self.record_diagnostic("decision", mode, decision=value["decision"])
                        if isinstance(value.get("command"), dict):
                            self.record_diagnostic("command", mode, command=value["command"])
                        if isinstance(value.get("lifecycle"), dict):
                            self.record_diagnostic("lifecycle", mode, lifecycle=value["lifecycle"])
                        return
                except ValueError:
                    pass
            self.logs_by_mode[mode].append(line)
            self.log_sequences[mode] += 1
            self.record_diagnostic("console", mode, message=diagnostic_console_text(line))

    def clear_logs(self, boss_mode: str) -> None:
        with self.lock:
            mode = normalize_mode(boss_mode)
            self.logs_by_mode[mode].clear()
            self.log_epochs[mode] += 1

    def snapshot(self, log_mode: str | None = None, after: str | None = None) -> dict[str, Any]:
        with self.lock:
            selected_log_mode = normalize_mode(log_mode or self.boss_mode)
            running = self.preparing or (
                self.process is not None and self.process.poll() is None
            )
            sequence = self.log_sequences[selected_log_mode]
            prefix = f"{self.log_session}:{selected_log_mode}:{self.log_epochs[selected_log_mode]}:"
            logs = list(self.logs_by_mode[selected_log_mode])
            reset = True
            if isinstance(after, str) and after.startswith(prefix):
                try:
                    previous = int(after[len(prefix):])
                    if sequence - len(logs) <= previous <= sequence:
                        logs = logs[len(logs) - (sequence - previous):] if sequence > previous else []
                        reset = False
                except ValueError:
                    pass
            return {
                "running": running,
                "status": self.status,
                "pid": self.pid,
                "bossMode": self.boss_mode,
                "logMode": selected_log_mode,
                "logs": logs,
                "logsReset": reset,
                "logCursor": prefix + str(sequence),
                "runningRevision": self.running_revision,
                "strategyId": self.strategy_id,
                "telemetry": copy.deepcopy(self.telemetry[selected_log_mode]),
                "error": self.error,
                "diagnosticPath": str(self.journal.path) if self.journal.path else None,
                "diagnosticError": self.journal.error,
                "criticalDiagnosticPath": str(self.critical_journal.path) if self.critical_journal.path else None,
                "criticalDiagnosticError": self.critical_journal.error,
            }

    def start(
        self, pid: int, account_name: str, user_id: int, boss_mode: str,
        *, config: dict[str, Any] | None = None, strategy_id: str | None = None,
    ) -> None:
        boss_mode = normalize_mode(boss_mode)
        with self.lock:
            if self.closing:
                raise RuntimeError(ui_text("manager.closing"))
            if self.preparing or (self.process is not None and self.process.poll() is None):
                raise RuntimeError(ui_text("manager.alreadyRunning"))
            self.pid = pid
            self.boss_mode = boss_mode
            self.status = ui_text("manager.preparingAgent")
            self.error = None
            self.stop_requested = False
            self.preparing = True
            self.pause_token = secrets.token_hex(16)
            self.pause_event = ControllerPauseEvent(pid, self.pause_token)
            try:
                self.pause_event.open()
                self.config_path = PROJECT_ROOT / "out" / "controller-sessions" / (self.pause_token + ".json") if config is not None else None
                if self.config_path is not None:
                    atomic_write_json(self.config_path, config)
                self.running_revision = revision(config) if config is not None else None
            except Exception:
                self.preparing = False
                self.pause_event.close()
                raise
            self.strategy_id = strategy_id
            self.diagnostic_run = secrets.token_hex(8)
            self.decision_numbers[boss_mode] = 0
            self.record_diagnostic("start", boss_mode, strategyName=config.get("name") if config else None,
                objectives=copy.deepcopy(config.get("objectives", {})) if config else {},
                strategy={key: copy.deepcopy(config[key]) for key in
                    ('name', 'mode', 'bossMode', 'scope', 'objectives', 'safety', 'rules', 'team', 'trialRecipes',
                     'executionMode', 'strategyFlow', 'strategyTree')
                    if config and key in config},
                build=diagnostic_build_identity(),
                logFormat=2)
            if self.journal.path is not None and not self.journal.disabled:
                self.append(ui_text("manager.diagnosticsFolder", directory=self.journal.directory), boss_mode)
            self.telemetry[boss_mode] = {}
            self.append(
                ui_text("manager.preparingTakeover", accountName=account_name, bossMode=mode_spec(boss_mode)['label'])
            )
        self.worker_thread = threading.Thread(
            target=self._prepare_and_run,
            args=(pid, account_name, user_id, boss_mode),
            daemon=True,
            name="chimera-controller-launch",
        )
        self.worker_thread.start()

    def _check_cancelled(self) -> None:
        with self.lock:
            if self.closing or self.stop_requested:
                raise LaunchCancelled()

    def _run_injector(self, arguments: list[str], timeout: int) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
        self._check_cancelled()
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        command = [*worker_command("injector"), "--pid", str(arguments[0]), "--agent", str(AGENT), *arguments[1:]]
        with self.lock:
            self._check_cancelled()
            process = subprocess.Popen(
                command, cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=creation_flags, env=utf8_subprocess_environment(),
            )
            self.preparation_process = process
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=.1)
                    break
                except subprocess.TimeoutExpired:
                    with self.lock:
                        cancelled = self.closing or self.stop_requested
                    # Read-only discovery may be terminated immediately. A
                    # dispatched native load/reload is allowed to finish its
                    # bounded operation before cancelling subsequent steps.
                    if cancelled and '--check-only' in arguments:
                        process.terminate()
                        process.communicate(timeout=3)
                        raise LaunchCancelled()
                    if time.monotonic() >= deadline:
                        process.kill()
                        process.communicate(timeout=3)
                        raise subprocess.TimeoutExpired(process.args, timeout)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=3)
            with self.lock:
                self.preparation_process = None
        self._check_cancelled()
        result = subprocess.CompletedProcess(
            process.args, process.returncode,
            decode_worker_output(stdout), decode_worker_output(stderr),
        )
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
        return result, payload if isinstance(payload, dict) else {}

    def _prepare_and_run(
        self, pid: int, account_name: str, user_id: int, boss_mode: str
    ) -> None:
        try:
            self._check_cancelled()
            require_expected_account(pid, account_name, user_id)
            check, check_payload = self._run_injector([str(pid), "--check-only"], 20)
            if check.returncode:
                raise RuntimeError(check_payload.get("reason") or check.stderr.strip() or ui_text("manager.agentCheckFailed"))

            if check_payload.get("agentLoaded"):
                if reload_block_reason(check_payload.get("agentStatus")) or not check_payload.get("agentCompatible"):
                    raise RuntimeError(ui_text("manager.staleAgent"))
                if not check_payload.get("agentReady"):
                    raise RuntimeError(ui_text("runtime.initializing"))

            if not check_payload.get("agentLoaded"):
                self.append(ui_text("manager.loadingAgent"), boss_mode)
                load_result, load_payload = self._run_injector([str(pid)], 35)
                if load_result.returncode:
                    raise RuntimeError(load_payload.get("reason") or load_result.stderr.strip() or ui_text("manager.agentLoadFailed"))
                require_expected_account(pid, account_name, user_id)

            require_expected_account(pid, account_name, user_id)
            self._check_cancelled()

            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            controller_arguments = [
                    *worker_command("controller"),
                    "--parent-pid",
                    str(os.getpid()),
                    "--pid",
                    str(pid),
                    "--account-name",
                    account_name,
                    "--account-user-id",
                    str(user_id),
                    "--config",
                    str(self.config_path or USER_STRATEGY),
                    "--boss-mode",
                    boss_mode,
                    "--agent",
                    str(AGENT),
                    "--capability-cache",
                    str(PROJECT_ROOT / "cache" / "chimera-skill-capabilities.json"),
                    "--capability-seed",
                    str(BUNDLE_ROOT / "data" / "chimera-skill-capabilities.json"),
                    "--bootstrap-current",
                    "--execute",
                ]
            controller_arguments.append("--auto-start")
            if self.pause_token:
                controller_arguments.extend(["--pause-token", self.pause_token])
            with self.lock:
                self._check_cancelled()
                process = subprocess.Popen(
                    controller_arguments,
                    cwd=PROJECT_ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                    creationflags=creation_flags,
                    env=utf8_subprocess_environment(),
                )
                self.process = process
                self.status = ui_text("manager.running", accountName=account_name)
            self.append(ui_text("manager.started"), boss_mode)
            assert process.stdout is not None
            for line in process.stdout:
                self.append(decode_worker_output(line), boss_mode)
            code = process.wait()
            with self.lock:
                self.status = controller_exit_label(code, self.stop_requested)
                self.record_diagnostic("lifecycle", boss_mode, lifecycle={"event": "controller_exit", "exitCode": code, "stopRequested": self.stop_requested, "closing": self.closing})
                self.append(ui_text("manager.statusLine", status=self.status) if code == 0 else ui_text("manager.exited", code=code), boss_mode)
        except LaunchCancelled:
            with self.lock:
                self.status = ui_text("manager.closed") if self.closing else ui_text("manager.paused")
        except Exception as error:
            with self.lock:
                if self.closing or self.stop_requested:
                    self.error = None
                    self.status = ui_text("manager.closed") if self.closing else ui_text("manager.paused")
                    self.record_diagnostic("lifecycle", boss_mode, lifecycle={"event": "preparation_cancelled", "interruptedErrorType": type(error).__name__})
                else:
                    self.error = str(error)
                    self.status = ui_text("manager.startFailed")
                    self.append(ui_text("manager.startFailedWith", error=error), boss_mode)
        finally:
            # Do not orphan a worker if decoding its output or another host
            # operation fails after Popen. Keep cancellation alive until exit.
            with self.lock:
                unfinished = self.process
                if unfinished is not None and unfinished.poll() is None and self.pause_event is not None:
                    self.pause_event.signal()
            if unfinished is not None and unfinished.poll() is None:
                try:
                    unfinished.wait(timeout=8.0)
                except subprocess.TimeoutExpired:
                    unfinished.terminate()
                    try:
                        unfinished.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        unfinished.kill()
                        unfinished.wait(timeout=2.0)
            with self.lock:
                self.record_diagnostic("stop", boss_mode, status=self.status)
                if self.pause_event is not None:
                    self.pause_event.close()
                    self.pause_event = None
                if self.config_path is not None:
                    if not remove_session_file(self.config_path):
                        self.record_diagnostic("lifecycle", boss_mode, lifecycle={"event": "temporary_config_cleanup_deferred"})
                    self.config_path = None
                self.process = None
                self.preparing = False
                self.stop_requested = False

    def stop(self, pid: int | None) -> None:
        with self.lock:
            self.stop_requested = True
            self.status = ui_text("manager.pausing")
            process = self.process
            actual_pid = self.pid
            if self.pause_event is not None:
                if not self.pause_event.signal():
                    raise RuntimeError(ui_text("manager.pauseFailedRetry"))
                return
        if process is not None and process.poll() is None:
            target = actual_pid
            if not isinstance(target, int) or not signal_controller_pause(target):
                with self.lock:
                    self.stop_requested = False
                    self.status = ui_text("manager.pauseFailed")
                raise RuntimeError(ui_text("manager.pauseFailedRunning"))
            self.append(ui_text("manager.pauseRequested"), self.boss_mode)
            return
        with self.lock:
            if not self.preparing:
                self.status = ui_text("manager.stopped")
                self.stop_requested = False

    def request_shutdown(self) -> None:
        """Signal cancellation from the window callback without blocking it."""
        with self.lock:
            self.closing = True
            self.stop_requested = True
            self.status = ui_text("manager.closingNow")
            if self.pause_event is not None:
                self.pause_event.signal()

    def shutdown(self, timeout: float = 8.0) -> None:
        self.request_shutdown()
        with self.lock:
            process = self.process
            target = self.pid
            owns_pause_event = self.pause_event is not None
            if self.pause_event is not None:
                self.pause_event.signal()

        if process is not None and process.poll() is None:
            if isinstance(target, int) and not owns_pause_event:
                signal_controller_pause(target)
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2.0)

        if self.worker_thread is not None and self.worker_thread is not threading.current_thread():
            # Initialization helpers have a 35-second hard operation limit.
            # Keep the extraction parent alive until they release its files.
            self.worker_thread.join(timeout=max(timeout, 40.0))
        with self.lock:
            self.status = ui_text("manager.closed")


class ControllerHub:
    """One controller per game client: several accounts take over at once, each on its own.

    Every client (game process id) gets its own ControllerManager: its own controller process,
    pause event, status, logs and decision journal. A client without one reads as stopped.
    """

    def __init__(self, factory: Callable[[], ControllerManager] = ControllerManager) -> None:
        self.lock = threading.RLock()
        self.factory = factory
        self.managers: dict[int, ControllerManager] = {}
        self.idle = factory()  # what a client without a controller shows
        self.closing = False

    @staticmethod
    def _pid(pid: Any) -> int | None:
        return pid if isinstance(pid, int) and not isinstance(pid, bool) else None

    def manager(self, pid: Any) -> ControllerManager:
        """The client's controller, made on first use (the idle one for no client)."""
        key = self._pid(pid)
        if key is None:
            return self.idle
        with self.lock:
            manager = self.managers.get(key)
            if manager is None:
                manager = self.managers[key] = self.factory()
            return manager

    def existing(self, pid: Any) -> ControllerManager:
        key = self._pid(pid)
        with self.lock:
            return self.managers.get(key, self.idle) if key is not None else self.idle

    def start(self, pid: int, account_name: str, user_id: int, boss_mode: str, **options: Any) -> None:
        with self.lock:
            if self.closing:
                raise RuntimeError(ui_text("manager.closing"))
            manager = self.manager(pid)
        manager.start(pid, account_name, user_id, boss_mode, **options)

    def stop(self, pid: Any) -> None:
        manager = self.existing(pid)
        if manager is not self.idle:
            manager.stop(pid)

    def snapshot(self, pid: Any = None, log_mode: str | None = None, after: str | None = None) -> dict[str, Any]:
        return self.existing(pid).snapshot(log_mode, after)

    def clear_logs(self, pid: Any, boss_mode: str) -> None:
        self.existing(pid).clear_logs(boss_mode)

    def running(self, pid: Any) -> bool:
        manager = self.existing(pid)
        return manager is not self.idle and bool(manager.snapshot().get("running"))

    def activities(self) -> dict[int, str]:
        """The clients with a running controller and its boss mode."""
        with self.lock:
            managers = dict(self.managers)
        result: dict[int, str] = {}
        for pid, manager in managers.items():
            snapshot = manager.snapshot()
            if snapshot.get("running"):
                result[pid] = str(snapshot.get("bossMode") or "")
        return result

    def running_pids(self) -> list[int]:
        return sorted(self.activities())

    def any_running(self) -> bool:
        return bool(self.activities())

    def request_shutdown(self) -> None:
        with self.lock:
            self.closing = True
            managers = [self.idle, *self.managers.values()]
        for manager in managers:
            manager.request_shutdown()

    def shutdown(self, timeout: float = 8.0) -> None:
        """Every controller stops; they wind down side by side."""
        self.request_shutdown()
        with self.lock:
            managers = [self.idle, *self.managers.values()]
        threads = [threading.Thread(target=manager.shutdown, args=(timeout,), daemon=True,
                                    name="controller-shutdown") for manager in managers]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=max(timeout, 40.0) + 5.0)
