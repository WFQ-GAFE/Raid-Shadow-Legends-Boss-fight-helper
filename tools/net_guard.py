"""Battle results that fail to reach the server (a network blip at the end of a battle), answered on every
game client while the tool is open, whoever drives the battles: the user, a takeover of this tool or
another program. Live 2026-12-19 on test account B (agent request kind 22, net_retry, build 2026121911):

  * the connection error box (连接错误, a failed command: its ErrorData is a CmdException) -> its
    再次尝试, the game's own retry, with growing pauses between tries. A daily run on that client
    answers this box itself (daily_ui.clear_error_box), so it is left to it for a minute.
  * a box without 再次尝试 while the battle's finish failed (NoResponseInCache: the server lost its
    answer, so the same request can never succeed) -> 继续, and the finish is sent again next pass
  * no box and the finish failed for two passes -> the battle view sends its finish again (a new
    request: the result screen came 6 s later and the battles went on)
  * any other box is left alone and logged once, e.g. AnotherUserSessionIsActive when the account
    signs in elsewhere

The game's relogin is never pressed (the user, 2026-12-19): it signs in with the Plarium client's
account, which may be another of the user's accounts.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

import daily_ui

NET_RETRY = 22               # agent request kind: ids [1] look, [3] the battle view sends its finish again
LOOK = 1
RESEND = 3
PASS_SECONDS = 10.0
RETRY_GAPS = (0, 15, 30, 60, 120, 300)   # seconds before the n-th press or resend in a row
RESEND_AFTER_PASSES = 2
DAILY_BOX_GRACE = 60.0       # a daily run's own box handling gets this long first
RECOVERED_SHOWN = 600.0      # the window shows a recovery this long (seconds)
NO_RESPONSE = "NoResponseInCache"  # the server lost the answer: the box offers only 继续/支持
QUICK_STUCK_PASSES = 3       # a quick battle's result window with no result and nothing sent: closed after this
QUICK_FINISH = ("QuickBattleFinish", "OverlayContext")  # its class: QuickBattleFinishArena3X3OverlayContext ...

# Button titles in the game's languages; the relogin titles are never pressed, whatever their colour.
RETRY_TITLES = frozenset({"再次尝试", "Try again", "Retry", "Tentar novamente", "Tentar de novo"})
CONTINUE_TITLES = frozenset({"继续", "Continue", "Continuar"})
RELOGIN_TITLES = daily_ui.RELOGIN_TITLES

Ask = Callable[[int, list[int], float], dict[str, Any]]


class ClientWatch:
    """One game client: what it showed and what was tried for its current trouble."""

    def __init__(self, pid: int, name: str, ask: Ask, clock: Callable[[], float]) -> None:
        self.pid = pid
        self.name = name
        self.ask = ask
        self.clock = clock
        self.nav = daily_ui.Navigator(ask, log=lambda line: None)
        self.failed_passes = 0
        self.tries = 0
        self.last_try = 0.0
        self.box_since: float | None = None
        self.other_box = ""
        self.quick_passes = 0

    def gap_passed(self) -> bool:
        gap = RETRY_GAPS[min(self.tries, len(RETRY_GAPS) - 1)]
        return self.clock() - self.last_try >= gap

    def tried(self) -> None:
        self.tries += 1
        self.last_try = self.clock()

    def buttons(self, root: int, box: dict[str, Any]) -> list[tuple[int, int, dict[str, Any]]]:
        """(list view index, button index, button view) of the box's buttons."""
        holder = next((child for child in box.get("children") or [] if isinstance(child, dict)
                       and child.get("name") == "Buttons" and isinstance(child.get("i"), int)), None)
        if holder is None:
            return []
        return [(holder["i"], index, self.nav._view_probe(root, (holder["i"], index)))
                for index in range(int(holder.get("count") or 0))]

    def press(self, root: int, button: tuple[int, int, dict[str, Any]]) -> bool:
        holder, index, view = button
        commands = view.get("commands") or []
        if "OnClick" not in commands:
            return False
        answer = self.ask(daily_ui.REQUEST_UI_POKE, [root, commands.index("OnClick") + 1, holder + 1, index + 1,
                                                     daily_ui.class_hash(str(view.get("class")))], 10.0)
        return answer.get("status") == "pressed"


def title_of(button: tuple[int, int, dict[str, Any]]) -> str:
    return str((button[2].get("values") or {}).get("Title") or "").strip()


def retry_button(buttons: list[tuple[int, int, dict[str, Any]]], error: str):
    """The box's 再次尝试: by its title, or for a failed command (CmdException) its gold button, the
    retry in the connection error box (live 2026-12-18), never a relogin."""
    for button in buttons:
        if title_of(button) in RETRY_TITLES:
            return button
    if "CmdException" in error:
        for button in buttons:
            if (button[2].get("values") or {}).get("Type") == daily_ui.RETRY_BUTTON and title_of(button) not in RELOGIN_TITLES:
                return button
    return None


def continue_button(buttons: list[tuple[int, int, dict[str, Any]]]):
    return next((button for button in buttons if title_of(button) in CONTINUE_TITLES), None)


class NetGuard:
    """Checks every client with this tool's agent each pass (see the module text)."""

    def __init__(self, clients: Callable[[], list[tuple[int, str]]], ask_for: Callable[[int], Ask],
                 daily_running: Callable[[int], bool], log: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> None:
        self.clients = clients
        self.ask_for = ask_for
        self.daily_running = daily_running
        self.log = log
        self.clock = clock
        self.wall = wall
        self.watches: dict[int, ClientWatch] = {}
        # What the window shows per client (snapshot): a network trouble being answered, or its recovery.
        self.states: dict[int, dict[str, Any]] = {}
        self.states_lock = threading.Lock()

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """Per client (its pid as text): {"state": "retrying", "tries", "since"} while a battle result
        or a request fails on the network, then {"state": "recovered", "tries", "at"} for a while."""
        now = self.wall()
        with self.states_lock:
            return {str(pid): dict(state) for pid, state in self.states.items()
                    if state["state"] == "retrying" or now - state["at"] < RECOVERED_SHOWN}

    def trouble(self, watch: ClientWatch) -> None:
        with self.states_lock:
            state = self.states.get(watch.pid)
            if state is None or state["state"] != "retrying":
                state = self.states[watch.pid] = {"state": "retrying", "since": round(self.wall())}
            state["tries"] = watch.tries

    def settled(self, watch: ClientWatch) -> None:
        with self.states_lock:
            state = self.states.get(watch.pid)
            if state is not None and state["state"] == "retrying":
                self.states[watch.pid] = {"state": "recovered", "tries": watch.tries, "at": round(self.wall())}

    def run(self, stop: threading.Event) -> None:
        self.log("net_guard_start")
        while not stop.is_set():
            started = self.clock()
            self.pass_once()
            stop.wait(max(1.0, PASS_SECONDS - (self.clock() - started)))

    def pass_once(self) -> None:
        try:
            found = self.clients()
        except Exception as error:  # noqa: BLE001 - the next pass tries again
            self.log(f"net_guard_clients_failed {type(error).__name__}: {error}")
            return
        seen = set()
        for pid, name in found:
            seen.add(pid)
            watch = self.watches.get(pid)
            if watch is None:
                watch = self.watches[pid] = ClientWatch(pid, name, self.ask_for(pid), self.clock)
            watch.name = name or watch.name
            try:
                self.check(watch)
            except Exception as error:  # noqa: BLE001 - keep watching the others
                self.log(f"net_guard_check_failed {watch.name}({pid}) {type(error).__name__}: {str(error)[:160]}")
        for pid in [pid for pid in self.watches if pid not in seen]:
            del self.watches[pid]
            with self.states_lock:
                self.states.pop(pid, None)

    def quick_stuck(self, watch: ClientWatch, who: str) -> bool:
        """A quick battle's result window waiting for a result that will not come: no battle view to send
        it again, nothing in the request queue (test account A 2026-12-21: after 继续 the 3v3 window showed three
        results not ready). Closed as a player closes it after QUICK_STUCK_PASSES passes; whether so."""
        answer = watch.ask(daily_ui.REQUEST_UI_PROBE, [daily_ui.VIEW_LIST], 10.0)
        views = answer.get("views") if answer.get("status") == "captured" else None
        root = next((1000 + view["n"] for view in views or [] if isinstance(view, dict)
                     and isinstance(view.get("n"), int) and str(view.get("class") or "").startswith(QUICK_FINISH[0])
                     and str(view.get("class") or "").endswith(QUICK_FINISH[1])), None)
        if root is None:
            watch.quick_passes = 0
            return False
        context = watch.ask(daily_ui.REQUEST_UI_PROBE, [root, 2], 10.0).get("context") or {}
        results = [child.get("context", {}).get("values") or {} for child in context.get("children") or []
                   if isinstance(child, dict) and "ResultIsReady" in ((child.get("context") or {}).get("values") or {})]
        if not results or any(result.get("ResultIsReady") for result in results):
            watch.quick_passes = 0
            return False
        watch.quick_passes += 1
        if watch.quick_passes < 2:
            return False  # a quick battle being played: its result comes in a moment
        self.trouble(watch)
        if watch.quick_passes < QUICK_STUCK_PASSES:
            return True
        commands = context.get("commands") or []
        ok = False
        if "Close" in commands:
            pressed = watch.ask(daily_ui.REQUEST_UI_POKE, [root, commands.index("Close") + 1,
                                                           daily_ui.class_hash(str(context.get("class")))], 10.0)
            ok = pressed.get("status") == "pressed"
        watch.tried()
        watch.quick_passes = 0
        self.log(f"net_guard_quick_closed {who} {context.get('class')} pressed={ok}")
        return True

    def check(self, watch: ClientWatch) -> None:
        state = watch.ask(NET_RETRY, [LOOK], 20.0)
        if state.get("status") not in (None, "captured"):
            return
        view = state.get("battleView") if isinstance(state.get("battleView"), dict) else {}
        failed = bool(view.get("failed"))
        who = f"{watch.name}({watch.pid})"
        found = watch.nav.error_box()
        if found is not None:
            root, box = found
            values = box.get("values") if isinstance(box.get("values"), dict) else {}
            error = (str(values.get("ErrorData") or "").strip().splitlines() or [""])[0][:160]
            if watch.box_since is None:
                watch.box_since = self.clock()
            buttons = watch.buttons(root, box)
            retry = retry_button(buttons, error)
            if retry is not None:
                self.trouble(watch)
                if self.daily_running(watch.pid) and self.clock() - watch.box_since < DAILY_BOX_GRACE:
                    return  # the daily run answers it as part of its step
                if watch.gap_passed():
                    ok = watch.press(root, retry)
                    watch.tried()
                    self.trouble(watch)
                    self.log(f"net_guard_retry {who} try={watch.tries} pressed={ok} | {error}")
                return
            # 继续 when a finish failed, and on the box a lost answer brings (NoResponseInCache: 继续 or
            # 支持 only). test account A 2026-12-21: a 3v3 arena quick battle's finish failed, 再次尝试 got
            # NoResponseInCache, and with no battle view the box stayed (the daily run stopped on it).
            if failed or NO_RESPONSE in error:
                button = continue_button(buttons)
                if button is not None:
                    self.trouble(watch)
                    ok = watch.press(root, button)
                    self.log(f"net_guard_continue {who} pressed={ok} | {error}")
                    if failed:
                        watch.failed_passes = RESEND_AFTER_PASSES  # the finish goes again next pass
                    else:
                        watch.tried()  # nothing to send again: a recovery once the box is gone
                    return
            note = f"{values.get('TitleText')} | {error} | {[title_of(button) for button in buttons]}"
            if note != watch.other_box:
                watch.other_box = note
                self.log(f"net_guard_box_left {who} {note}")
            return
        watch.box_since = None
        watch.other_box = ""
        if not failed and not state.get("current") and not state.get("pending") and self.quick_stuck(watch, who):
            return
        if failed:
            watch.failed_passes += 1
            self.trouble(watch)
            if watch.failed_passes >= RESEND_AFTER_PASSES and watch.gap_passed():
                answer = watch.ask(NET_RETRY, [RESEND], 20.0)
                watch.tried()
                self.trouble(watch)
                command = view.get("command") if isinstance(view.get("command"), dict) else {}
                self.log(f"net_guard_resend {who} try={watch.tries} status={view.get('cmdStatus')} "
                         f"state={view.get('cmdState')} request={command.get('RequestId')} -> {answer.get('retry')}")
            return
        if watch.tries or watch.failed_passes:
            self.log(f"net_guard_recovered {who} tries={watch.tries}")
        self.settled(watch)
        watch.failed_passes = 0
        watch.tries = 0
