"""The daily board's arena battles: today's Classic Arena and Tag Team Arena quests, by the user's rules.

Which opponent: from the game's own opponent list (agent request 10), by the arena rules the user
sets in the tool (daily_rules, config/daily-rules.json). By default the fewest champions first, then
the lowest power. Power is the team power the arena list shows. An opponent stronger than our team
(the power the team selection shows) is not fought (rule "skipStronger"): our power is known once a
team selection was opened, and the agent checks it again before each start. An opponent the account
already beat is skipped (the game allows no rematch until the list is refreshed); one it lost to is
not tried again (rule "tries", default one battle): the next opponent is. When none fits, the list is
refreshed with the game's free refresh only, waiting for it when it is not due yet (rule
"freeRefreshes"); when only stronger opponents are left after that, the arena stops or fights the
weakest of them (rule "fallback"). Gems are never spent, tokens are never bought.

How: one battle at a time, through the screens a player goes through, each given time to show:
the result screen's pages are read and continued with its own button, the arena list comes back, the
opponent's Start button on the list opens the team selection (request 11), and after a look at the team
its Start button starts the battle (request 12), on the dialog's auto battle, only when the account holds
the tokens. When the run starts elsewhere, the list is opened the way the arena map opens it (request 14).
After each battle the quests' progress (the game's quest tab) and the opponent's result are read again.
"""
from __future__ import annotations

import random
import time
from typing import Any, Callable

import daily_rules
import daily_ui

# Quest prototypes the board marks as arena (daily_quests.PLAN_ARENA).
CLASSIC_BATTLES = 110100     # battle N times in Classic Arena (any result)
CLASSIC_WINS = 110101        # win N Classic Arena battles
CLASSIC_MATERIALS = 5367003  # win 30 materials in Classic Arena battles (won battles)
TAG_BATTLES = 5362004        # take part in 5 Tag Team Arena battles (any result)

CLASSIC, TAG = 1, 2
MODE_OF = {CLASSIC_BATTLES: CLASSIC, CLASSIC_WINS: CLASSIC, CLASSIC_MATERIALS: CLASSIC, TAG_BATTLES: TAG}
MODE_KEY = {CLASSIC: "classic", TAG: "tag"}
ANY_RESULT = {CLASSIC_BATTLES, TAG_BATTLES}  # every battle counts; the others count won battles

# ArenaOpponentStatus as the game uses it: Won (2) the account beat the opponent (its Start is
# disabled), Defeated (1) the account lost.
WON, LOST = 2, 1

REQUEST_ARENA_STATE = 10
REQUEST_ARENA_OPEN = 11
REQUEST_ARENA_START = 12
REQUEST_ARENA_REFRESH = 13
REQUEST_ARENA_UI = 14
# Request 14 steps: the result screen's button, the arena list, the list's refresh button (free only).
UI_CONTINUE, UI_LIST, UI_REFRESH = 1, 2, 3
REFRESH_SHOW_WAIT = 15.0  # seconds for the refreshed list to show

# A player's pace, seconds (a random value in each range): a screen is looked at before the next click.
PAUSE_LOOK = (0.6, 1.4)      # the arena list came up
PAUSE_RESULT = (0.65, 1.15)    # one page of a result screen
PAUSE_CHOOSE = (0.45, 0.95)    # the team selection, before its Start
SCREEN_WAIT = 30.0           # longest wait for a screen to come up
RESULT_WAIT = 12.0           # longest wait for a battle's result on the list or its screen
RESULT_SCREEN_WAIT = 20.0    # longest wait for the result screen after a battle (quick battles too)

# Refusals that concern one opponent: the next one is tried.
OPPONENT_ONLY = {"opponent_gone", "already_won", "opponent_cooldown", "other_opponent"}
REFRESH_WAIT_LIMIT = 16 * 60   # the free refresh comes every 15 minutes
BATTLE_LIMIT = 30              # battles per arena and run, whatever happens
# How the tokens' line ends when it is not their last one played: skipped (no other pass for it).
TOKEN_ENDS = {"no_targets", "only_stronger", "battle_limit", "no_progress"}
IDLE_LIMIT = 2                 # battles in a row that should have counted and did not


def arena_ids(mode: int, opponent_id: int) -> list[int]:
    """Request ids: the arena, then the opponent's user id in 30-bit parts, each plus one."""
    return [mode, (opponent_id & 0x3FFFFFFF) + 1, (opponent_id >> 30) + 1]


def heroes(opponent: dict[str, Any]) -> int:
    return sum(int(count) for count in opponent.get("teams") or [] if isinstance(count, int))


def outcome(opponent: dict[str, Any] | None) -> int:
    """WON, LOST or 0 (not fought since the list came), Tag Team rounds included."""
    if not opponent:
        return 0
    status = int(opponent.get("status") or 0)
    if status in (WON, LOST):
        return status
    rounds = [value for value in opponent.get("multi") or [] if isinstance(value, int)]
    if rounds.count(WON) >= 2:
        return WON
    if rounds.count(LOST) >= 2:
        return LOST
    return 0


def power(opponent: dict[str, Any]) -> int:
    return int(opponent.get("power") or 0)


def stronger(opponent: dict[str, Any], our_power: int) -> bool:
    return our_power > 0 and power(opponent) > our_power


def _candidates(opponents: list[dict[str, Any]], rule: dict[str, Any], tried: dict[int, int]) -> list[tuple[int, dict[str, Any]]]:
    """The opponents that may be fought now (not beaten, not on cooldown, tries left), with their index."""
    pool = []
    for index, opponent in enumerate(opponents):
        opponent_id = opponent.get("id")
        if not isinstance(opponent_id, int) or opponent_id <= 0 or opponent.get("cooldown"):
            continue
        result = outcome(opponent)
        if result == WON:
            continue
        attempts = max(tried.get(opponent_id, 0), 1 if result == LOST else 0)
        if attempts >= int(rule.get("tries") or 1):
            continue
        pool.append((index, opponent))
    return pool


def choose_targets(opponents: list[dict[str, Any]], rule: dict[str, Any], tried: dict[int, int],
                   our_power: int = 0) -> list[dict[str, Any]]:
    """The opponents still to try, best first by the rule's criteria (then the game's order)."""
    pool = [(index, opponent) for index, opponent in _candidates(opponents, rule, tried)
            if not (rule.get("skipStronger") and stronger(opponent, our_power))]
    keys = [item["key"] for item in rule.get("order") or [] if item.get("on")]

    def rank(entry: tuple[int, dict[str, Any]]) -> tuple[int, ...]:
        index, opponent = entry
        values = []
        for key in keys:
            if key == "fewestHeroes":
                values.append(heroes(opponent))
            elif key == "lowestPower":
                values.append(power(opponent))
        return (*values, index)

    return [opponent for _, opponent in sorted(pool, key=rank)]


def stronger_targets(opponents: list[dict[str, Any]], rule: dict[str, Any], tried: dict[int, int],
                     our_power: int) -> list[dict[str, Any]]:
    """The opponents left out only for being stronger than our team, weakest first."""
    if not rule.get("skipStronger") or our_power <= 0:
        return []
    pool = [(index, opponent) for index, opponent in _candidates(opponents, rule, tried) if stronger(opponent, our_power)]
    return [opponent for _, opponent in sorted(pool, key=lambda entry: (power(entry[1]), entry[0]))]


def arena_quests(board: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for key in ("daily", "advanced") for row in board.get(key) or []
            if row.get("plan") == "arena" and row.get("status") == "open" and row.get("prototypeId") in MODE_OF
            and isinstance(row.get("required"), int) and row["required"] > 0]


def _row(board: dict[str, Any], quest_id: Any) -> dict[str, Any] | None:
    return next((row for key in ("daily", "advanced") for row in board.get(key) or [] if row.get("questId") == quest_id), None)


class ArenaStop(Exception):
    """Ends one arena's battles: the game refused or cannot be driven."""

    def __init__(self, reason: str, answer: dict[str, Any] | None = None):
        super().__init__(reason)
        self.answer = answer or {}


class DailyArena:
    """Plays today's arena quests. ask(kind, ids, timeout) sends an agent request and returns its
    answer; read_board() reads the quests again (with the game's battle state)."""

    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None,
                 stopped: Callable[[], bool] = lambda: False,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 poll: float = 1.2, settle: float = 9.0, start_wait: float = 90.0, battle_limit: float = 420.0,
                 rng: random.Random | None = None, nav: daily_ui.Navigator | None = None,
                 enabled: Callable[[int], bool] | None = None,
                 on_done: Callable[[dict[str, Any]], bool] = lambda step: False):
        self.ask, self.read_board, self.report, self.log, self.stopped = ask, read_board, report, log, stopped
        self.on_done = on_done  # claims a finished quest's reward before the next one
        self.nav = nav  # the screens from the village on; without it the list opens as the arena map does
        # Whether a quest is taken over (its box on the board); asked again for every arena.
        self.enabled = enabled or (lambda prototype: daily_rules.quest_on(self.rules, prototype))
        self.rules = daily_rules.normalize(rules or {})
        self.sleep, self.clock = sleep, clock
        self.poll, self.settle, self.start_wait, self.battle_limit = poll, settle, start_wait, battle_limit
        self.our_power: dict[int, int] = {}  # per arena: our team's power as the team selection showed it
        self.attempts = {CLASSIC: {}, TAG: {}}
        self.rng = rng or random.Random()

    def run(self, board: dict[str, Any], *, only: int | None = None) -> list[dict[str, Any]]:
        quests = arena_quests(board)
        results: list[dict[str, Any]] = []
        for mode in (CLASSIC, TAG):
            if only is not None and mode != only:
                continue
            mine = [quest for quest in quests if MODE_OF[quest["prototypeId"]] == mode]
            off = [quest for quest in mine if not self.enabled(quest["prototypeId"])]
            results += [self.reported({**self.step(quest, mode), "status": "skipped", "reason": "quest_off"})
                        for quest in off]
            mine = [quest for quest in mine if quest not in off]
            rule = self.rules["arena"][MODE_KEY[mode]]
            steps = [self.step(quest, mode) for quest in mine]
            if not rule["enabled"]:
                results += [self.reported({**step, "status": "skipped", "reason": "arena_off"}) for step in steps]
                continue
            if rule.get("allTokens"):  # the tokens left after the quests (or without one) played too
                steps.append(self.token_step(mode))
            if steps:
                results += self.play(mode, steps, rule)
        if only is None and not quests and not results:
            return [self.reported({"step": "arena", "status": "nothing"})]
        return results

    @staticmethod
    def token_step(mode: int) -> dict[str, Any]:
        """Every token of this arena played: a line of its own, its battles in done (no quest)."""
        return {"step": "arena", "mode": MODE_KEY[mode], "questId": f"tokens-{MODE_KEY[mode]}", "tokens": True,
                "prototypeId": 0, "name": "", "done": 0, "wins": 0, "losses": 0}

    @staticmethod
    def step(quest: dict[str, Any], mode: int) -> dict[str, Any]:
        return {"step": "arena", "mode": MODE_KEY[mode], "questId": quest["questId"],
                "prototypeId": quest["prototypeId"], "name": quest["name"], "done": int(quest.get("done") or 0),
                "required": quest["required"], "wins": 0, "losses": 0}

    def reported(self, step: dict[str, Any]) -> dict[str, Any]:
        self.report(step)
        return step

    def board_now(self) -> dict[str, Any] | None:
        try:
            board = self.read_board()
        except Exception as error:  # the progress read before stands
            self.log(f"daily_arena_read_failed {type(error).__name__}: {error}")
            return None
        return board if board.get("status") == "captured" else None

    @staticmethod
    def align(steps: list[dict[str, Any]], board: dict[str, Any] | None) -> bool:
        """The quests' progress as the game shows it now; whether any moved forward."""
        moved = False
        for step in steps:
            row = _row(board, step["questId"]) if board else None
            if row is None:
                continue
            done = step["required"] if row.get("status") != "open" else int(row.get("done") or 0)
            if done > step["done"]:
                moved = True
            step["done"] = max(step["done"], min(step["required"], done))
        return moved

    def play(self, mode: int, steps: list[dict[str, Any]], rule: dict[str, Any]) -> list[dict[str, Any]]:
        self.align(steps, self.board_now())
        tried = self.attempts[mode]
        refreshes = battles = idle = 0
        finished: set[Any] = set()
        results: list[dict[str, Any]] = []

        def finish(step: dict[str, Any], status: str, reason: str = "") -> None:
            finished.add(step["questId"])
            if step.get("tokens"):
                if status == "done" and not step["done"]:  # no token left and none played: no line
                    return
                # Only the opponents left or the run's own limit: the player's call, no other pass.
                if status == "failed" and reason in TOKEN_ENDS:
                    status = "skipped"
                results.append(self.reported({**step, "status": status, **({"reason": reason} if reason else {})}))
                return
            results.append(self.reported({**step, "status": status, **({"reason": reason} if reason else {})}))
            if status == "done":
                try:
                    self.on_done(results[-1])
                except Exception as error:  # the next battle goes on
                    self.log(f"daily_arena_claim_failed {type(error).__name__}: {error}")

        def close(status: str, reason: str = "") -> None:
            for step in [s for s in steps if s["questId"] not in finished]:
                finish(step, status, reason)

        while True:
            for step in [s for s in steps if s["questId"] not in finished and not s.get("tokens")
                         and s["done"] >= s["required"]]:
                finish(step, "done")
            open_steps = [s for s in steps if s["questId"] not in finished]
            if not open_steps:
                break
            if self.stopped():
                close("skipped", "stopped")
                break
            if battles >= BATTLE_LIMIT:
                close("failed", "battle_limit")
                break
            try:
                state = self.to_list(mode)
            except ArenaStop as stop:
                close("skipped" if str(stop) == "stopped" else "failed", str(stop))
                break
            if state.get("refusal"):
                close("failed", str(state["refusal"]))
                break
            if state.get("tokens") == 0:
                for step in [s for s in open_steps if s.get("tokens")]:
                    finish(step, "done")  # every token played
                close("failed", "not_enough_tokens")
                break
            opponents = [o for o in state.get("opponents") or [] if isinstance(o, dict)]
            our_power = self.our_power.get(mode, 0)
            targets = choose_targets(opponents, rule, tried, our_power)
            check = bool(rule["skipStronger"])
            if not targets:
                left = stronger_targets(opponents, rule, tried, our_power)
                reason = self.refresh(mode, rule, refreshes, int(state.get("freeRefreshSeconds") or 0), open_steps,
                                      opponents)
                if not reason:
                    refreshes += 1
                    tried.clear()  # a new list
                    continue
                if reason == "no_targets" and left and rule["fallback"] == "weakest":
                    targets, check = left, False
                    self.log(f"daily_arena_fallback mode={MODE_KEY[mode]} our_power={our_power} "
                             f"opponent_power={power(left[0])}")
                else:
                    close("failed", "only_stronger" if reason == "no_targets" and left else reason)
                    break
            target = targets[0]
            facts = {"target": {"heroes": heroes(target), "power": power(target), "ours": our_power}}
            for step in open_steps:
                step.update(facts)
                self.report({**step, "status": "running"})
            target_id = int(target["id"])
            try:
                started = self.start(mode, target_id, check)
            except ArenaStop as stop:
                reason = str(stop)
                self.learn_power(mode, stop.answer)
                self.log(f"daily_arena_refused mode={MODE_KEY[mode]} reason={reason} "
                         f"our_power={stop.answer.get('ourPower')} opponent_power={stop.answer.get('opponentPower')}")
                if reason == "opponent_stronger":
                    # Our power is known now and the list is chosen by it; should the two
                    # powers disagree, this opponent is left out all the same.
                    if not stronger(target, self.our_power.get(mode, 0)):
                        tried[target_id] = int(rule["tries"])
                    continue
                if reason in OPPONENT_ONLY:
                    tried[target_id] = int(rule["tries"])
                    continue
                close("failed", reason)
                break
            battles += 1
            tried[target_id] = tried.get(target_id, 0) + 1
            self.learn_power(mode, started)
            self.log(f"daily_arena_start mode={MODE_KEY[mode]} battle={battles} opponent_heroes={heroes(target)} "
                     f"opponent_power={target.get('power')} our_power={started.get('ourPower')} "
                     f"checked={check} attempt={tried[target_id]} heroes={started.get('heroIds')}")
            try:
                moved = self.wait(open_steps, mode)
            except ArenaStop as stop:
                close("failed", str(stop))
                break
            self.await_result_screen(mode)
            result = self.battle_result(mode, target_id)
            for step in open_steps:
                if result == WON:
                    step["wins"] += 1
                elif result == LOST:
                    step["losses"] += 1
                if step.get("tokens"):
                    step["done"] += 1
            self.log(f"daily_arena_result mode={MODE_KEY[mode]} result={'won' if result == WON else 'lost' if result == LOST else 'unknown'} "
                     f"progress={[(s['prototypeId'], s['done'], s.get('required')) for s in open_steps]}")
            # A battle every quest counts (any result, or a win) that brought no progress: something is off.
            quests_open = [s for s in open_steps if not s.get("tokens")]
            counted = bool(quests_open) and (result == WON or any(s["prototypeId"] in ANY_RESULT for s in quests_open))
            idle = 0 if moved or not counted else idle + 1
            if idle >= IDLE_LIMIT:
                close("failed", "no_progress")
                break
        if battles:
            try:  # the last result screen is continued too, back to the list
                self.to_list(mode)
            except ArenaStop:
                pass
        return results

    def pause(self, span: tuple[float, float], shown: float = 0.0) -> None:
        """A player's look at a screen shown for `shown` seconds already."""
        wait = self.rng.uniform(*span) - shown
        if wait > 0:
            self.sleep(wait)

    def to_list(self, mode: int) -> dict[str, Any]:
        """Back on the arena list as a player gets there; the arena state read there."""
        deadline = self.clock() + SCREEN_WAIT
        opened = False
        while True:
            if self.stopped():
                raise ArenaStop("stopped")
            state = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            if state.get("status") != "captured":
                raise ArenaStop(state.get("reason") or "arena_unavailable")
            screen = state.get("screen") if isinstance(state.get("screen"), dict) else {}
            battle = state.get("battle") if isinstance(state.get("battle"), dict) else {}
            if battle.get("active"):
                deadline = self.clock() + SCREEN_WAIT
                self.sleep(self.poll)
                continue
            page = "reward" if screen.get("reward") else "result" if screen.get("result") else ""
            if page:
                # A result page: read it, then its own button (the next page or the list).
                self.pause(PAUSE_RESULT, float(screen.get(f"{page}Ms") or 0) / 1000)
                answer = self.ask(REQUEST_ARENA_UI, [mode, UI_CONTINUE], 10.0)
                if answer.get("status") != "pressed":
                    raise ArenaStop(answer.get("reason") or "continue_failed")
                self.log(f"daily_arena_continue mode={MODE_KEY[mode]} page={page}{screen.get('resultPage') or ''}")
                deadline = self.clock() + SCREEN_WAIT
                self.sleep(0.6)
                continue
            if screen.get("list") and not screen.get("listLoading"):
                shown = float(screen.get("listMs") or 0) / 1000
                self.pause(PAUSE_LOOK, shown)
                return state if shown >= PAUSE_LOOK[1] else self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            if self.clock() > deadline:
                raise ArenaStop("list_not_open")
            if not screen.get("list") and not opened:
                if self.nav is not None:  # village, Battle, Arena, the arena: as a player goes
                    try:
                        self.nav.to_arena_list(mode)
                    except daily_ui.UiStop as stop:
                        raise ArenaStop(str(stop)) from stop
                else:
                    answer = self.ask(REQUEST_ARENA_UI, [mode, UI_LIST], 10.0)
                    if answer.get("status") != "opened":
                        raise ArenaStop(answer.get("reason") or "list_not_open")
                self.log(f"daily_arena_list_open mode={MODE_KEY[mode]}")
                opened = True
            self.sleep(1.0)

    def refresh(self, mode: int, rule: dict[str, Any], refreshes: int, wait: int,
                open_steps: list[dict[str, Any]], opponents: list[dict[str, Any]] | None = None) -> str:
        """The list's own free refresh button ("" once the new list shows), waiting for it if due soon."""
        if refreshes >= int(rule["freeRefreshes"]) or wait > REFRESH_WAIT_LIMIT:
            return "no_targets"
        if wait > 0:
            until = self.clock() + wait
            while self.clock() < until:
                if self.stopped():
                    return "stopped"
                left = int(until - self.clock())
                for step in open_steps:
                    self.report({**step, "status": "waiting", "reason": "free_refresh", "seconds": left})
                self.sleep(min(15.0, max(1.0, until - self.clock())))
        before = sorted(int(o["id"]) for o in opponents or [] if isinstance(o.get("id"), int))
        for attempt in range(4):  # the game's clock may be a moment behind
            # The button a player taps (2026-12-09: the model command alone left the list as it was).
            answer = self.ask(REQUEST_ARENA_UI, [mode, UI_REFRESH], 10.0)
            if answer.get("status") == "pressed":
                self.log(f"daily_arena_free_refresh mode={MODE_KEY[mode]}")
                return self.new_list_shown(mode, before)
            if answer.get("reason") != "not_free" or attempt == 3:
                return answer.get("reason") or "refresh_failed"
            self.sleep(5.0)
        return "refresh_failed"

    def new_list_shown(self, mode: int, before: list[int]) -> str:
        """Until the refreshed list shows other opponents (""), or "refresh_not_shown"."""
        deadline = self.clock() + REFRESH_SHOW_WAIT
        while self.clock() <= deadline:
            self.sleep(1.0)
            state = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            screen = state.get("screen") if isinstance(state.get("screen"), dict) else {}
            now = sorted(int(o["id"]) for o in state.get("opponents") or []
                         if isinstance(o, dict) and isinstance(o.get("id"), int))
            if now and now != before and not screen.get("listLoading"):
                return ""
        self.log(f"daily_arena_refresh_not_shown mode={MODE_KEY[mode]} opponents={before}")
        return "refresh_not_shown"

    def await_result_screen(self, mode: int) -> None:
        """Until the battle's result screen shows. A quick battle (Tag Team Arena's default) brings
        its progress and the list's result before its result screen: without this wait the next
        battle started under a result still to come (2026-12-09)."""
        deadline = self.clock() + RESULT_SCREEN_WAIT
        while self.clock() <= deadline:
            state = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            screen = state.get("screen") if isinstance(state.get("screen"), dict) else {}
            if screen.get("result") or screen.get("reward"):
                return
            self.sleep(0.5)
        self.log(f"daily_arena_no_result_screen mode={MODE_KEY[mode]}")

    def battle_result(self, mode: int, opponent_id: int) -> int:
        """WON, LOST or 0: the opponent's result on the list, else the result screen's. A quick
        battle (Tag Team Arena's default) shows its result before the list has it."""
        deadline = self.clock() + RESULT_WAIT
        while True:
            after = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            result = outcome(next((o for o in after.get("opponents") or []
                                   if isinstance(o, dict) and o.get("id") == opponent_id), None))
            screen = after.get("screen") if isinstance(after.get("screen"), dict) else {}
            if not result and (screen.get("result") or screen.get("reward")) and screen.get("resultWon") in (0, 1):
                result = WON if screen["resultWon"] == 1 else LOST
            if result or self.clock() > deadline:
                return result
            self.sleep(1.0)

    def learn_power(self, mode: int, answer: dict[str, Any]) -> None:
        value = answer.get("ourPower")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            self.our_power[mode] = value

    def start(self, mode: int, opponent_id: int, check: bool = True) -> dict[str, Any]:
        ids = arena_ids(mode, opponent_id)
        deadline = self.clock() + 60.0
        while True:  # a battle the player started may still be running
            opened = self.ask(REQUEST_ARENA_OPEN, ids, 10.0)
            if opened.get("reason") != "in_battle" or self.clock() > deadline:
                break
            self.sleep(self.poll)
        if opened.get("status") != "opened":
            raise ArenaStop(opened.get("reason") or "open_failed", opened)
        shown_at = None
        deadline = self.clock() + SCREEN_WAIT
        while shown_at is None:  # the team selection comes up
            state = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
            screen = state.get("screen") if isinstance(state.get("screen"), dict) else {}
            if screen.get("selection"):
                shown_at = self.clock()
            elif self.clock() > deadline:
                raise ArenaStop("selection_not_open", state)
            else:
                self.sleep(0.7)
        self.pause(PAUSE_CHOOSE)
        deadline = self.clock() + 15.0
        start_ids = ids + [2 if check else 1]  # 2: not against an opponent stronger than our team
        while True:
            started = self.ask(REQUEST_ARENA_START, start_ids, 10.0)
            if started.get("status") != "waiting" or self.clock() > deadline:
                break
            self.sleep(0.7)
        if started.get("status") == "waiting" and started.get("reason") == "power_pending":
            raise ArenaStop("power_unknown", started)
        if started.get("status") != "submitted":
            raise ArenaStop(started.get("reason") or "start_failed", started)
        return started

    def result_shown(self, mode: int) -> bool:
        try:
            state = self.ask(REQUEST_ARENA_STATE, [mode], 10.0)
        except Exception as error:  # the board read above decides; this only adds a quick battle's end
            self.log(f"daily_arena_read_failed {type(error).__name__}: {error}")
            return False
        screen = state.get("screen") if isinstance(state.get("screen"), dict) else {}
        return bool(screen.get("result") or screen.get("reward"))

    def wait(self, steps: list[dict[str, Any]], mode: int | None = None) -> bool:
        """Until the battle is over and its progress is in (or had time to arrive): whether it moved."""
        began = self.clock()
        before = [step["done"] for step in steps]
        seen_battle = False
        ended_at: float | None = None
        failures = 0
        while True:
            self.sleep(self.poll)
            try:
                board = self.read_board()
                failures = 0
            except Exception as error:  # the game may be busy loading; a few misses are fine
                failures += 1
                self.log(f"daily_arena_read_failed {type(error).__name__}: {error}")
                if failures >= 8:
                    raise ArenaStop("read_failed") from error
                continue
            self.align(steps, board if board.get("status") == "captured" else None)
            moved = any(step["done"] > done for step, done in zip(steps, before))
            battle = board.get("battle") if isinstance(board.get("battle"), dict) else {}
            now = self.clock()
            if battle.get("active"):
                seen_battle, ended_at = True, None
            elif seen_battle or moved:  # over (a short battle may end between two reads)
                seen_battle = True
                ended_at = now if ended_at is None else ended_at
            elif mode is not None and self.result_shown(mode):
                # A quick battle (Tag Team Arena's default) never shows as a battle: its result screen
                # says it is over (live 2026-12-18: the tokens' line, with no quest to move, waited
                # 90 s and ended "battle_not_started" under the result).
                seen_battle, ended_at = True, now
            for step in steps:
                self.report({**step, "status": "running"})
            if ended_at is not None and (moved or now - ended_at >= self.settle):
                return moved
            if not seen_battle and now - began > self.start_wait:
                if self.nav is not None and self.nav.clear_error_box():
                    began = now  # the start failed (a network blip) and went again
                    continue
                raise ArenaStop("battle_not_started")
            if now - began > self.battle_limit:
                raise ArenaStop("battle_timeout")
