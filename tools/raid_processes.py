#!/usr/bin/env python3
"""List running Raid.exe instances and their top-level windows."""

from __future__ import annotations

import ctypes
import json
import time
from ctypes import wintypes
from pathlib import Path


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL


# Next to RAID's Raid.exe (a Unity IL2CPP build). The folders around it depend on when
# and where the game was installed: "raid-shadow-legends", or "raid" on old installs, any drive.
GAME_FILES = ("GameAssembly.dll", "UnityPlayer.dll")
GAME_FOLDERS = ("Raid_Data",)


def raid_executable_problem(value: str | Path) -> str | None:
    """Why this is not RAID's game executable (None when it is).

    The game is recognised by its own files, not by folder names: a player's
    install was `StandAloneApps\\raid\\build` and was never detected (1.1.4).
    Requiring Raid.exe beside RAID's IL2CPP files keeps the injection boundary
    narrow on any installation path."""
    try:
        path = Path(value).resolve()
    except (OSError, TypeError, ValueError):
        return "unreadable_path"
    if path.name.casefold() != "raid.exe":
        return "not_raid_exe"
    folder = path.parent
    try:
        missing = [name for name in GAME_FILES if not (folder / name).is_file()]
        missing += [name for name in GAME_FOLDERS if not (folder / name).is_dir()]
    except OSError:
        return "unreadable_folder"
    return f"missing {', '.join(missing)}" if missing else None


def is_supported_raid_executable(value: str | Path) -> bool:
    """RAID's game executable on any drive and Plarium Play folder layout."""
    return raid_executable_problem(value) is None


def process_path(pid: int) -> str | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def process_started(pid: int) -> int | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    finally:
        kernel32.CloseHandle(handle)


def process_age(pid: int) -> float | None:
    ticks = process_started(pid)
    return None if ticks is None else max(0.0, time.time() - (ticks - 116444736000000000) / 10_000_000)


def raid_processes() -> dict[int, dict[str, object]]:
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    found: dict[int, dict[str, object]] = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.casefold() == "raid.exe":
                pid = int(entry.th32ProcessID)
                ticks = process_started(pid)
                found[pid] = {
                    "pid": pid,
                    "parentPid": int(entry.th32ParentProcessID),
                    "started": ticks,
                    "age": None if ticks is None else max(0.0, time.time() - (ticks - 116444736000000000) / 10_000_000),
                    "path": process_path(pid),
                    "windows": [],
                }
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def attach_windows(processes: dict[int, dict[str, object]]) -> None:
    @WNDENUMPROC
    def callback(hwnd: int, _: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) not in processes or not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title_buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
        processes[int(pid.value)]["windows"].append(
            {"handle": int(hwnd), "title": title_buffer.value}
        )
        return True

    if not user32.EnumWindows(callback, 0):
        raise ctypes.WinError(ctypes.get_last_error())


def focus_game(pid: int) -> bool:
    """Bring the chosen game's own visible window forward, including a minimized window."""
    if type(pid) is not int or pid < 1:
        return False
    game = raid_processes().get(pid)
    if not game or not is_supported_raid_executable(game.get("path")):
        return False
    attach_windows({pid: game})
    windows = [w for w in game["windows"] if w.get("title")]
    if len(windows) != 1:
        return False
    hwnd = wintypes.HWND(windows[0]["handle"])
    owner = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    if owner.value != pid:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
    return bool(user32.SetForegroundWindow(hwnd))


def main() -> int:
    processes = raid_processes()
    attach_windows(processes)
    result = list(processes.values())
    for item in result:
        path = item.get("path")
        item["buildDirectory"] = str(Path(path).parent) if isinstance(path, str) else None
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
