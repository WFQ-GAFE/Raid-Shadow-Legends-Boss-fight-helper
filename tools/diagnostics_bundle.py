"""One zip file with what a problem report needs: the newest run logs, the desktop log and versions.

Built on request (the run log's "Export diagnostics" button) and handed to the interface as a
download. It holds the run logs, which carry the strategy that ran and every decision, the
desktop log (it names folders on this computer), the newest opening-forecast verdicts and a
facts file. Nothing is sent anywhere by the tool.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import platform
import sys
import time
from typing import Any
import zipfile

# Newest files taken from each place; a run log rotates at about 4 MB.
RUN_LOGS = 2
CRITICAL_LOGS = 2
VERDICTS = 5
MAX_FILE_BYTES = 12 * 1024 * 1024


def _newest(folder: Path, pattern: str, count: int) -> list[Path]:
    try:
        files = [path for path in folder.glob(pattern) if path.is_file()]
    except OSError:
        return []
    return sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)[:count]


def _members(project_root: Path) -> list[tuple[str, Path]]:
    logs = project_root / "logs"
    cache = project_root / "cache"
    members = [(f"logs/{path.name}", path) for path in _newest(logs, "decisions-*.jsonl", RUN_LOGS)]
    members += [(f"logs/critical/{path.name}", path) for path in _newest(logs / "critical", "decisions-*.jsonl", CRITICAL_LOGS)]
    members += [(f"logs/{path.name}", path) for path in _newest(logs, "desktop-lifecycle.log*", 2)]
    for folder in _newest_folders(cache / "hydra-forecast", VERDICTS):
        members += [(f"hydra-forecast/{folder.name}/{name}", folder / name) for name in ("verdict.json", "summary.json")]
    for folder in _newest_folders(cache / "chimera-battle-forecasts", VERDICTS):
        members.append((f"chimera-battle-forecasts/{folder.name}/summary.json", folder / "summary.json"))
    members.append(("config/app-update.json", project_root / "config" / "app-update.json"))
    return members


def _newest_folders(root: Path, count: int) -> list[Path]:
    try:
        folders = [path for path in root.iterdir() if path.is_dir()]
    except OSError:
        return []
    return sorted(folders, key=lambda path: path.stat().st_mtime, reverse=True)[:count]


def build(project_root: Path, facts: dict[str, Any]) -> tuple[str, bytes]:
    """The bundle's file name and bytes. ``facts``: versions and states the caller knows."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    included: list[dict[str, Any]] = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in _members(project_root):
            try:
                if not path.is_file():
                    continue
                size = path.stat().st_size
                data = path.read_bytes() if size <= MAX_FILE_BYTES else path.read_bytes()[-MAX_FILE_BYTES:]
            except OSError as error:
                included.append({"name": name, "error": type(error).__name__})
                continue
            archive.writestr(name, data)
            included.append({"name": name, "bytes": size, "truncated": size > MAX_FILE_BYTES})
        archive.writestr("facts.json", json.dumps({
            "schema": 1, "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "python": sys.version.split()[0], "windows": platform.platform(), "machine": platform.machine(),
            **facts, "files": included,
        }, ensure_ascii=False, indent=2, default=str))
    return f"RSL-Boss-helper-diagnostics-{stamp}.zip", buffer.getvalue()
