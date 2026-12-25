"""RAID's game executable is recognised by its own files, on any Plarium Play folder layout (1.1.5)."""
from __future__ import annotations

import tempfile
from pathlib import Path

from raid_processes import is_supported_raid_executable, raid_executable_problem


def game(root: Path, *parts: str, files=("Raid.exe", "GameAssembly.dll", "UnityPlayer.dll"), data=True) -> Path:
    folder = root.joinpath(*parts)
    folder.mkdir(parents=True)
    for name in files:
        (folder / name).write_bytes(b"")
    if data:
        (folder / "Raid_Data").mkdir()
    return folder / "Raid.exe"


def test_every_plarium_layout_is_accepted() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        # Current installs, old installs (a player's game was never detected in 1.1.4), another drive.
        for parts in (("PlariumPlay", "StandAloneApps", "raid-shadow-legends", "build"),
                      ("PlariumPlay", "StandAloneApps", "raid", "build"),
                      ("Games", "RAID")):
            executable = game(root, *parts)
            assert is_supported_raid_executable(executable) and raid_executable_problem(executable) is None


def test_anything_that_is_not_the_game_is_refused() -> None:
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        lone = game(root, "lone", files=("Raid.exe",), data=False)
        assert raid_executable_problem(lone) == "missing GameAssembly.dll, UnityPlayer.dll, Raid_Data"
        no_data = game(root, "no-data", data=False)
        assert raid_executable_problem(no_data) == "missing Raid_Data"
        other = game(root, "other", files=("Other.exe", "GameAssembly.dll", "UnityPlayer.dll"))
        assert raid_executable_problem(other.with_name("Other.exe")) == "not_raid_exe"
        assert not is_supported_raid_executable(root / "nowhere" / "Raid.exe")


def test_the_account_list_logs_each_game_process_once_with_its_verdict() -> None:
    import threading
    from unittest.mock import patch

    import chimera_web
    from chimera_web import ChimeraService

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        good = game(root, "PlariumPlay", "StandAloneApps", "raid", "build")
        found = {7: {"pid": 7, "path": str(good), "windows": []},
                 8: {"pid": 8, "path": str(root / "elsewhere" / "Raid.exe"), "windows": []},
                 9: {"pid": 9, "path": None, "windows": []}}
        service = object.__new__(ChimeraService)
        service.lock, service.processes, service.last_process_refresh = threading.Lock(), {}, 0.0
        service.logged_processes = set()
        service.reload_hero_catalog_if_changed = lambda: None
        logged: list[str] = []
        with patch.object(chimera_web, "raid_processes", side_effect=lambda: {k: dict(v) for k, v in found.items()}), \
                patch.object(chimera_web, "attach_windows"), \
                patch.object(service, "_begin_account_read"), \
                patch.object(chimera_web, "desktop_lifecycle_log", side_effect=logged.append):
            assert [item["pid"] for item in service.refresh_processes(force=True)] == [7]
            service.refresh_processes(force=True)
        assert len(logged) == 3  # not repeated on the next refresh
        assert logged[0] == f"raid_process pid=7 accepted path={good}"
        assert logged[1].startswith("raid_process pid=8 missing GameAssembly.dll")
        assert logged[2] == "raid_process pid=9 path_not_readable path=None"


def test_overlapping_forced_refresh_and_startup_guard_share_one_scan():
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    import chimera_web as web
    service = web.ChimeraService.__new__(web.ChimeraService)
    service.processes, service.last_process_refresh, service.lock = {}, 0, threading.Lock()
    first, second = threading.Event(), threading.Event()

    def scan():
        first.set()
        assert second.wait(2)
        service.processes = {123: {"pid": 123}}
        service.last_process_refresh = 21
        return list(service.processes.values())

    def clock():
        if first.is_set():
            second.set()
        return 20

    with patch.object(service, "_scan_processes", side_effect=scan) as scans, patch.object(web.time, "monotonic", clock):
        with ThreadPoolExecutor(max_workers=2) as pool:
            guard = pool.submit(service.refresh_processes)
            assert first.wait(2)
            ui = pool.submit(service.refresh_processes, True)
            assert guard.result() == ui.result() == [{"pid": 123}]
        assert scans.call_count == 1


def test_fresh_raid_waits_for_visible_window_and_warmup_even_on_forced_refresh():
    import threading
    from unittest.mock import patch
    import chimera_web as web
    service = web.ChimeraService.__new__(web.ChimeraService)
    service.processes, service.last_process_refresh, service.lock = {}, 0, threading.Lock()
    service.logged_processes = set()
    service.reload_hero_catalog_if_changed = lambda: None
    client = {"pid": 7, "path": "fake", "windows": [{"title": "Raid: Shadow Legends"}], "age": 6}
    with patch.object(web, "raid_processes", return_value={7: client}), patch.object(web, "attach_windows"), \
            patch.object(web, "raid_executable_problem", return_value=None), patch.object(web, "desktop_lifecycle_log"), \
            patch.object(web, "read_agent_status", return_value=None), patch.object(service, "_begin_account_read") as identify:
        assert service.refresh_processes(True)[0]["pid"] == 7
        client.update(age=40, windows=[])
        service.refresh_processes(True)
        identify.assert_not_called()
        client["windows"] = [{"title": "Raid: Shadow Legends"}]
        service.refresh_processes(True)
        assert identify.call_count == 1 and identify.call_args.args[0]["pid"] == 7


def test_delayed_client_does_not_block_refresh_and_pid_reuse_drops_its_result():
    import threading
    from unittest.mock import patch
    import chimera_web as web
    service = web.ChimeraService.__new__(web.ChimeraService)
    service.processes, service.last_process_refresh, service.lock = {}, 0, threading.Lock()
    service.stopping, service.logged_processes, service.account_reads = threading.Event(), set(), set()
    service.reload_hero_catalog_if_changed = lambda: None
    clients = {n: dict(pid=n, path="fake", age=50, windows=[{}], started=n) for n in (1, 2, 3)}
    ready = {"compatible": True, "ready": True, "readyState": 2, "hooksReady": True}
    statuses = {1: ready, 2: {**ready, "hooksReady": False, "ready": False}}
    entered, release = threading.Event(), threading.Event()
    workers = []

    def slow(pid):
        workers.append(threading.current_thread())
        entered.set()
        release.wait(4)
        return {"userId": 33, "accountName": "obsolete"}

    with patch.object(web, "raid_processes", return_value=clients), patch.object(web, "attach_windows"), \
            patch.object(web, "raid_executable_problem", return_value=None), patch.object(web, "desktop_lifecycle_log"), \
            patch.object(web, "process_started", side_effect=lambda pid: clients[pid]["started"]), \
            patch.object(web, "read_agent_status", side_effect=statuses.get), \
            patch.object(web, "latest_account_state", side_effect=lambda pid: dict(userId=pid, accountName=str(pid))), \
            patch.object(web, "identify_account", side_effect=slow) as identify:
        try:
            service.refresh_processes(True)
            assert entered.wait(1)
            service.refresh_processes(True)
            assert workers[0].is_alive()
            assert [c["accountName"] for c in service.known_accounts()] == ["1", "2", None]
            assert "runtime.incomplete" in service.known_accounts()[1]["error"]
            assert service.known_accounts()[0]["error"] is None
            identify.assert_called_once_with(3)
            clients[3]["started"] = 100
        finally:
            release.set()
            for worker in workers:
                worker.join(2)
        assert not service.account_reads and service.known_accounts()[2]["accountName"] is None
