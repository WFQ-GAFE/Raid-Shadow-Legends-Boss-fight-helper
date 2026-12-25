"""Launch the signed local Plarium Play client. No credentials or login files are read."""
import os
import base64
import json
from pathlib import Path
import subprocess
import threading
import time

from raid_processes import raid_processes, raid_executable_problem
from strategy_storage import atomic_write_json
from ui_text import ui_text

_lock = threading.Lock()

# Fixed commands only. Resolve the launcher from the running game, launcher, or Start menu.
# Plarium Play uses a signed bootstrap executable and a versioned child directory.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$env:PSModulePath = Join-Path $PSHOME 'Modules'
Import-Module Microsoft.PowerShell.Security
Import-Module CimCmdlets
$session = (Get-Process -Id $PID).SessionId
$clients = @(Get-Process -Name PlariumPlay -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq $session })
$paths = @()
foreach ($game in @(Get-Process -Name Raid -ErrorAction SilentlyContinue)) {
    if ($game.SessionId -eq $session -and $game.Path -match '^(.+)\\StandAloneApps\\[^\\]+\\build\\Raid.exe$') {
        $paths += Join-Path $Matches[1] 'PlariumPlay.exe'
    }
}
foreach ($client in $clients) {
    if ($client.Path) {
        $folder = Split-Path -Parent $client.Path
        $paths += Join-Path (Split-Path -Parent $folder) 'PlariumPlay.exe'
        $paths += $client.Path
    }
}
foreach ($base in @('StartMenu','CommonStartMenu')) {
    $link = Join-Path ([Environment]::GetFolderPath($base)) 'Plarium Play.lnk'
    if (Test-Path -LiteralPath $link) {
        $paths += (New-Object -ComObject WScript.Shell).CreateShortcut($link).TargetPath
    }
}
$paths += Join-Path $env:LOCALAPPDATA 'PlariumPlay\PlariumPlay.exe'
function Test-PlariumBinary([string]$file) {
    if (!$file -or $file -notmatch '^[A-Z]:\\' -or (Split-Path -Leaf $file) -ne 'PlariumPlay.exe' -or
        !(Test-Path -LiteralPath $file -PathType Leaf)) { return $false }
    $signature = Get-AuthenticodeSignature -LiteralPath $file
    return $signature.Status -eq 'Valid' -and $signature.SignerCertificate.Subject -match '^CN=Plarium Global Ltd\.,'
}
$exe = $paths | Select-Object -Unique | Where-Object { Test-PlariumBinary $_ } | Select-Object -First 1
if (!$exe) { exit 2 }
if ($action -in @('restart','check') -and $clients.Count) {
    $ids = @($clients.Id)
    $roots = @(Get-CimInstance Win32_Process -Filter 'Name=''PlariumPlay.exe''' |
        Where-Object { $_.ProcessId -in $ids -and $_.ParentProcessId -notin $ids })
    if ($roots.Count -ne 1) { exit 3 }
    $main = $clients | Where-Object { $_.Id -eq $roots[0].ProcessId }
    $dir = Split-Path -Parent $main.Path
    $install = Split-Path -Parent $exe
    if (($dir -ne $install -and (Split-Path -Parent $dir) -ne $install) -or
        !(Test-PlariumBinary $main.Path) -or $main.HasExited) { exit 3 }
    if ($action -eq 'check') { Write-Output $exe; exit 0 }
    # Keep the handles for the launcher-owned NetHost. Never stop it or any game/service.
    $hosts = @(Get-CimInstance Win32_Process -Filter 'Name=''PlariumPlay.NetHost.exe''' |
        Where-Object { $_.ParentProcessId -eq $main.Id -and $_.SessionId -eq $session } |
        ForEach-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue })
    # Only the original process handle. No tree termination and no RAID or service processes.
    $main.Kill()
    if (!$main.WaitForExit(6000)) { exit 4 }
    foreach ($child in $hosts) {
        if (!$child.HasExited -and !$child.WaitForExit(15000)) { exit 8 }
    }
}
if ($action -eq 'check') { Write-Output $exe; exit 0 }
if ($action -eq 'raid') {
    Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe) -ArgumentList '-gameid=101','-tray-start'
} else {
    Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe)
}
"""


# Only the visible account selector. The sidebar's current-profile group contains
# an image and a nickname. The selector's other accounts are named UIA buttons.
# Keep the mailbox part of those accessible names inside this short-lived process.
_UI = r"""
$ProgressPreference = 'SilentlyContinue'
$env:PSModulePath = Join-Path $PSHOME 'Modules'
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Security
Import-Module CimCmdlets
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$req = [Console]::ReadLine() | ConvertFrom-Json
$session = (Get-Process -Id $PID).SessionId
$clients = @(Get-Process PlariumPlay -ErrorAction SilentlyContinue | Where-Object {
    $_.SessionId -eq $session -and $_.MainWindowHandle -and $_.MainWindowTitle -eq 'Plarium Play'
})
if ($clients.Count -ne 1) { exit 5 }
$client = $clients[0]
$signature = Get-AuthenticodeSignature -LiteralPath $client.Path
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '^CN=Plarium Global Ltd\.,') { exit 3 }
$root = [Windows.Automation.AutomationElement]::FromHandle($client.MainWindowHandle)
function Get-Nodes($parent) {
    $parent.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
}
function Get-Nickname($group) {
    $children = @(Get-Nodes $group)
    if ($children.Count -eq 2 -and $children[0].Current.ControlType -eq [Windows.Automation.ControlType]::Image -and
        $children[1].Current.ControlType -eq [Windows.Automation.ControlType]::Text) {
        $name = $children[1].Current.Name.Trim()
        if ($name -and $name -notmatch '[@\r\n]') { return $name }
    }
}
function Invoke-VerifiedControl($control) {
    if (!$control -or !$control.Current.IsEnabled -or $control.Current.IsOffscreen -or $client.HasExited) { exit 6 }
    $control.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}
function Read-Page {
    $script:buttons = @()
    $script:profile = $null
    $script:current = ''
    $script:selector = $false
    $script:portal = $false
    $script:raid = $false
    $win = $root.Current.BoundingRectangle
    foreach ($item in (Get-Nodes $root)) {
        $data = $item.Current
        $name = $data.Name
        $rect = $data.BoundingRectangle
        if ($data.ControlType -eq [Windows.Automation.ControlType]::Document -and $name -eq 'Plarium Play') {
            $script:portal = $true
        } elseif ($data.ControlType -eq [Windows.Automation.ControlType]::Button) {
            $script:buttons += $item
        } elseif ($data.ControlType -eq [Windows.Automation.ControlType]::Text) {
            if ($name -match '^(Select Account|选择账[户号]|选择帐户|Selecionar conta)$') { $script:selector = $true }
            if ($name -eq 'Raid: Shadow Legends') { $script:raid = $true }
        } elseif ($data.ControlType -eq [Windows.Automation.ControlType]::Group -and
                  $rect.X -ge $win.X -and $rect.X -lt $win.X + $win.Width * .16 -and
                  $rect.Y -gt $win.Y + $win.Height * .78 -and $rect.Width -gt 100) {
            $nickname = Get-Nickname $item
            if ($nickname) {
                if ($script:profile) { exit 6 }
                $script:current = $nickname
                $script:profile = $item
            }
        }
    }
    if (!$script:portal) { exit 5 }
}
function Get-Manage {
    @($script:buttons | Where-Object { $_.Current.Name -match '^(Manage|管理|Gerenciar)$' })
}
function Write-Result($current,$other) {
    $owners = @(Get-CimInstance Win32_Process -Filter 'Name=''PlariumPlay.NetHost.exe''' |
        Where-Object { $_.ParentProcessId -eq $client.Id -and $_.SessionId -eq $session })
    $hostId = if ($owners.Count -eq 1) { [int]$owners[0].ProcessId } else { 0 }
    $running = @($script:buttons | Where-Object { $_.Current.Name -match '^(Running|正在运行|运行中|Em execução)$' })
    $play = @($script:buttons | Where-Object { $_.Current.Name -match '^(Play|开始游戏|开始|游玩|Jogar)$' -and $_.Current.IsEnabled })
    @{current=$current; others=@($other); launcherPid=$client.Id; hostPid=$hostId;
      running=($running.Count -eq 1 -and $script:raid);
      playable=($play.Count -eq 1 -and $script:raid)} | ConvertTo-Json -Compress
}
Read-Page
if (!$profile -and !$selector -and $raid -and $req.mode -in @('restore','list')) {
    # A fresh launcher can expose just the news pane until keyboard focus moves.
    # Only send a Tab when the signed Play window itself owns the foreground.
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class PlariumFocus {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
}
"@
    $handle = $client.MainWindowHandle
    if ([PlariumFocus]::GetForegroundWindow() -ne $handle) {
        try { $root.SetFocus() } catch { }
        [void][PlariumFocus]::SetForegroundWindow($handle)
        Start-Sleep -Milliseconds 450
    }
    if ($client.HasExited -or [PlariumFocus]::GetForegroundWindow() -ne $handle) { exit 7 }
    [Windows.Forms.SendKeys]::SendWait('{TAB}')
    Start-Sleep -Milliseconds 600
    Read-Page
}
if ($req.mode -in @('current','restore')) {
    if (!$current) { exit 5 }
    Write-Result $current @()
    exit 0
}
if ($req.mode -eq 'play') {
    if (!$current -or $current -cne $req.name -or $selector -or !$raid) { exit 6 }
    if ($client.Id -ne $req.launcherPid -or !$req.hostPid) { exit 8 }
    $owner = Get-CimInstance Win32_Process -Filter 'Name=''PlariumPlay.NetHost.exe''' |
        Where-Object { $_.ParentProcessId -eq $client.Id -and $_.SessionId -eq $session -and $_.ProcessId -eq $req.hostPid }
    if (!$owner) { exit 8 }
    $play = @($buttons | Where-Object { $_.Current.Name -match '^(Play|开始游戏|开始|游玩|Jogar)$' })
    if ($play.Count -ne 1) { exit 6 }
    Invoke-VerifiedControl $play[0]
    Write-Result $current @()
    exit 0
}
if ($req.mode -notin @('list','choose')) { exit 6 }
if (!$selector -and $raid -and @($buttons | Where-Object { $_.Current.Name -match '^(Running|正在运行|运行中|Em execução)$' }).Count) {
    if ($req.mode -eq 'list' -and $current) {
        Write-Result $current @()
        exit 0
    }
    exit 6
}
$active = $current
if (!$selector) {
    if (!$profile) { exit 5 }
    $manage = @(Get-Manage)
    if (!$manage.Count) {
        Invoke-VerifiedControl $profile
        Start-Sleep -Milliseconds 550
        Read-Page
        $manage = @(Get-Manage)
    }
    if ($manage.Count -ne 1) { exit 6 }
    Invoke-VerifiedControl $manage[0]
    Start-Sleep -Milliseconds 650
    Read-Page
}
if (!$selector) { exit 6 }
$names = @()
$rows = @()
$close = $null
foreach ($button in $buttons) {
    $label = $button.Current.Name
    if (!$label -and !$rows.Count) { $close = $button }
    if ($label -match '^(.+?)\s+[^\s@]+@[^\s@]+$') {
        $nickname = $Matches[1].Trim()
        if (!$nickname -or $nickname -match '[@\r\n]' -or $names -contains $nickname) { exit 6 }
        $names += $nickname
        $rows += $button
    }
}
if (!$rows.Count -or $rows.Count -gt 10) { exit 6 }
if ($req.mode -eq 'choose') {
    $index = -1
    for ($i = 0; $i -lt $names.Count; $i++) { if ($names[$i] -ceq $req.name) { $index = $i } }
    if ($index -lt 0 -or $rows[$index].Current.Name -notmatch '^(.+?)\s+[^\s@]+@[^\s@]+$' -or
        $Matches[1].Trim() -cne $req.name) { exit 6 }
    Invoke-VerifiedControl $rows[$index]
} else {
    if (!$close) { exit 6 }
    $rect = $close.Current.BoundingRectangle
    $row = $rows[0].Current.BoundingRectangle
    if ($rect.Y -ge $row.Y -or $rect.X -lt $row.X + .8 * $row.Width -or
        $rect.X -gt $row.Right + .12 * $row.Width -or $rect.Y -lt $row.Y - .35 * $row.Width) { exit 6 }
    Invoke-VerifiedControl $close
    Start-Sleep -Milliseconds 450
    Read-Page
    if (!$current -or $selector -or ($active -and $active -cne $current) -or $names -contains $current) { exit 6 }
    $active = $current
}
Write-Result $active $names
"""


def menu(mode, name="", *, session=None):
    if mode not in ("list", "current", "restore", "choose", "play"):
        raise ValueError(ui_text("launch.invalid"))
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    encoded = base64.b64encode(_UI.encode("utf-16le")).decode("ascii")
    data = {"mode": mode, "name": name}
    if session:
        data.update(launcherPid=session[0], hostPid=session[1])
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                            input=json.dumps(data).encode("ascii") + b"\n",
                            creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=22)
    if result.returncode:
        if result.returncode == 8:
            raise RuntimeError(ui_text("launch.hostChanged"))
        if result.returncode == 7:
            raise RuntimeError(ui_text("launch.focusPlay"))
        raise RuntimeError(ui_text("launch.noWindow" if result.returncode == 5 else "launch.menuFailed"))
    return json.loads(result.stdout)


def launch(action, confirmed=False):
    if action not in ("open", "raid", "restart", "check") or (action == "restart" and confirmed is not True):
        raise ValueError(ui_text("launch.invalid"))
    if not _lock.acquire(blocking=False):
        raise RuntimeError(ui_text("launch.busy"))
    try:
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                                 "$action = '" + action + "'\n" + _SCRIPT],
                                creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=35)
        if result.returncode == 8:
            raise RuntimeError(ui_text("launch.hostChanged"))
        if result.returncode:
            raise RuntimeError(ui_text("launch.missing" if result.returncode == 2 else "launch.failed"))
        return {"ok": True}
    finally:
        _lock.release()


class AccountQueue:
    """All choices come from the visible official selector. Never persist the queue."""
    def __init__(self, folder, accounts, log):
        self.path = folder / "launcher-accounts.json"
        self.cache = folder / "launcher-nicknames.json"
        self.accounts, self.log = accounts, log
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.state = {"running": False, "status": "", "completed": [], "skipped": []}
        self.choices = []
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.links = {k: v for k, v in saved.items() if isinstance(k, str) and type(v) is int}
        except (OSError, ValueError, AttributeError):
            self.links = {}

    def snapshot(self):
        with self.lock:
            return {**self.state, "stopping": self.stop.is_set() and self.state["running"]}

    def update(self, status, **fields):
        with self.lock:
            self.state.update(status=status, **fields)
            self.log(f"launcher_queue status={status} done={len(self.state['completed'])} "
                     f"skipped={len(self.state['skipped'])} pid={fields.get('pid')}")

    def online(self, name, clients):
        uid = self.links.get(name)
        return any((uid and item.get("userId") == uid) or (item.get("accountName") or "").casefold() == name.casefold()
                   for item in clients)

    def scan(self):
        with self.lock:
            if self.state["running"]:
                raise RuntimeError(ui_text("launch.busy"))
            try:
                result = menu("list")
            except RuntimeError as exc:
                if str(exc) != ui_text("launch.noWindow"):
                    raise
                launch("open")
                result = self.await_menu("list")
            active = result["current"]
            cached = result.get("running") is True and not result["others"]
            if cached:
                try:
                    stored = json.loads(self.cache.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    stored = []
                if not isinstance(stored, list) or active not in stored or not all(isinstance(n, str) for n in stored):
                    raise RuntimeError(ui_text("launch.firstScan"))
                names = [active, *(n for n in stored if n != active)]
            else:
                names = [active, *result["others"]]
            if len(set(n.casefold() for n in names)) != len(names) or any("@" in n or not n for n in names):
                raise RuntimeError(ui_text("launch.menuFailed"))
            if not cached:
                atomic_write_json(self.cache, names)
            self.choices = names
            clients = self.accounts()
            return {"names": names, "cached": cached,
                    "online": [n for n in names if self.online(n, clients) or (cached and n == active)]}

    def start(self, names, confirmed):
        with self.lock:
            if self.state["running"]:
                raise RuntimeError(ui_text("launch.busy"))
            if (confirmed is not True or not isinstance(names, list) or not names or len(names) > 10
                    or any(not isinstance(n, str) or n not in self.choices for n in names)
                    or len(set(names)) != len(names)):
                raise ValueError(ui_text("launch.invalid"))
            self.stop.clear()
            self.state = dict(running=True, status="checking", completed=[], skipped=[], total=len(names))
            threading.Thread(target=self.run, args=(list(names),), name="plarium-accounts", daemon=True).start()
            return self.snapshot()

    def check(self):
        if self.stop.is_set():
            raise RuntimeError(ui_text("launch.cancelled"))

    def await_menu(self, mode="current", expected=None, *, previous=None):
        for attempt in range(20):
            if self.state["running"]:
                self.check()
            try:
                result = menu("restore" if mode == "current" and attempt in (2, 5, 9, 14, 19) else mode)
                session = (result.get("launcherPid"), result.get("hostPid"))
                fresh = not previous or (all(session) and session[0] != previous[0] and session[1] != previous[1])
                if fresh and (not previous or result.get("playable")) and (
                        not expected or (result["current"] == expected and result.get("playable") and all(session))):
                    return result
            except RuntimeError as error:
                if str(error) == ui_text("launch.focusPlay") and self.state["running"]:
                    self.update("focusPlay")
                elif str(error) != ui_text("launch.noWindow"):
                    raise
                # Starting RAID can send the launcher to the tray. Restore it once,
                # without ending any process, so its account label can be checked.
                if attempt == 3 and self.state["running"] and str(error) == ui_text("launch.noWindow"):
                    self.check()
                    launch("open")
            if self.state["running"]:
                self.stop.wait(1)
            else:
                time.sleep(1)
        raise RuntimeError(ui_text("launch.hostChanged" if previous else "launch.menuFailed"))

    @staticmethod
    def pids():
        return {pid for pid, p in raid_processes().items()
                if p.get("path") and not raid_executable_problem(p["path"])}

    def wait_game(self, before):
        appeared, stable, identity = None, 0, None
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            self.check()
            live = self.pids()
            new = live - before
            if not before <= live or len(new) > 1 or (appeared and appeared not in new):
                raise RuntimeError(ui_text("launch.gameChanged"))
            if new:
                appeared = next(iter(new))
                entry = next((c for c in self.accounts() if c["pid"] == appeared), {})
                # Login and battle controls have independent states. An incomplete
                # component can still publish the authenticated account identity.
                identity_only = entry.get("error") == ui_text("runtime.incomplete")
                ready = entry.get("userId") and entry.get("accountName") and (not entry.get("error") or identity_only)
                if ready:
                    if identity and identity != entry["userId"]:
                        raise RuntimeError(ui_text("launch.gameChanged"))
                    identity = entry["userId"]
                    stable += 1
                    if stable >= 4:
                        return entry
                else:
                    stable = 0
            self.stop.wait(2)
        raise RuntimeError(ui_text("launch.gameTimeout"))

    def run(self, names):
        try:
            for name in names:
                self.check()
                self.update("checking", name=name)
                before = self.pids()
                clients = self.accounts()
                if before != {c["pid"] for c in clients if c.get("accountName") and c.get("userId")}:
                    raise RuntimeError(ui_text("launch.gameChanged"))
                if self.online(name, clients):
                    self.update("checking", skipped=[*self.state["skipped"], name])
                    continue
                page = self.await_menu()
                current = page["current"]
                if current == name and page.get("running"):
                    self.update("checking", skipped=[*self.state["skipped"], name])
                    continue
                previous = (page.get("launcherPid"), page.get("hostPid"))
                if current != name and before and page.get("running"):
                    self.check()
                    self.update("restarting")
                    self.log(f"launcher_restart previous={previous}")
                    launch("restart", True)
                    self.stop.wait(5)
                    page = self.await_menu(previous=previous)
                    current = page["current"]
                    self.log(f"launcher_restarted pid={page['launcherPid']} host={page['hostPid']}")
                if current != name:
                    self.check()
                    self.update("switching")
                    menu("choose", name)
                    self.stop.wait(4)
                self.check()
                first = self.await_menu(expected=name)
                session = (first["launcherPid"], first["hostPid"])
                self.stop.wait(2)
                self.check()
                final = self.await_menu(expected=name)
                if session != (final["launcherPid"], final["hostPid"]):
                    raise RuntimeError(ui_text("launch.hostChanged"))
                self.check()
                if before != self.pids():
                    raise RuntimeError(ui_text("launch.gameChanged"))
                self.update("starting")
                self.log(f"launcher_play pid={session[0]} host={session[1]} verified=True clients={len(before)}")
                menu("play", name, session=session)
                self.update("waiting")
                ready = self.wait_game(before)
                uid = ready["userId"]
                if (self.links.get(name, uid) != uid or any(c.get("userId") == uid for c in clients)):
                    raise RuntimeError(ui_text("launch.gameChanged"))
                self.links[name] = uid
                atomic_write_json(self.path, self.links)
                if ready.get("error"):
                    self.update("ready", limited=[*self.state.get("limited", []), name])
                self.update("ready", pid=ready["pid"], completed=[*self.state["completed"], name])
            self.update("finished", running=False, name="")
        except Exception as error:
            reason = str(error) if isinstance(error, RuntimeError) else ui_text("launch.failed")
            self.update("cancelled" if self.stop.is_set() else "failed", running=False, error=reason)
