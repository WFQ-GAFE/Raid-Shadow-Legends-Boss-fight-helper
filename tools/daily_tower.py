"""Doom Tower's silver keys: every key of the day spent on a boss floor the account has beaten, with
the game's own multi-battle in the background, while the daily run plays the arena meanwhile.

The user's wishes of 2026-12-12: silver keys refill each day, so all of them are spent (the advanced
quest "use N silver keys", 5362005, is done on the way); the boss whose floors come first is a rule;
the tower comes after the other battle quests (their rewards may bring keys) and its battles run in
the background so the arena is played at the same time.

The steps, each tried on a live account before it was written here (test account A, 2026-12-12, the user's
rule): the battle menu's Doom Tower (TowerModeContext.OnClick) -> the map in the difficulty wanted
(the HUD's dropdown) -> a boss floor (DoomTowerMapItemContext.OnClick) -> its team selection: the
background auto climb box unticked (AutoClimbCheckbox.Selected), Super Raid as the rule says
(MultiRun.OnToggle) -> the multi-battle window (PrepareAutoBattle): its gem options off (the agent
refuses a start otherwise), as many battles as the keys pay (OnMaxTicketsCountClick) -> started in
the background (OnStartBackgroundBattleClick). The game goes back to the map, where the floor shows
the run (battle n of total). When it is over the floor shows it finished; a click on the floor opens
the results (battles started and won, silver keys and gems used), closed with their Close.

Which floor, from what a player sees on the map only (the user's rule of 2026-12-09): the chosen
bosses in the player's order (2026-12-17), each one's highest beaten floor (status 2), on Hard before
Normal when the difficulty is auto; when none of them has one (or no boss is chosen), the highest
beaten boss floor. A won boss floor costs one silver key, a
lost battle none; Super Raid doubles a battle (two keys, double rewards). An odd key left over is
kept (the user's wish of 2026-12-14), unless the quest still needs it: then it goes at x1. A run
with a lost battle leaves keys: the rule's retries say how many more runs may follow on that
difficulty; after them the other difficulty is played (the user, 2026-12-19: "尝试后判定为失败，可以
换难度继续"), and the run stops once both were left.

Gold keys (DailyClimb, the user's wish of 2026-12-12): they refill each day too, so every one of them
climbs new floors early in the run, with the game's background auto climb ("开始后台自动爬塔", the
team selection's box, ticked by default): the next floor to beat (status 1), its box ticked, the team
screen's own start button (StartBattle) -> the climb runs in the background at once, no window, no
silver key; it counts the floors up to the next boss floor (live 2026-12-13, test account C: 3 gold keys,
no silver key, Hard 78 and 79 climbed, results: 2 started, 2 won, 2 gold keys, auto climb). The
multi-battle button is NOT the way: in the tower its count is the silver keys ("银钥匙不足" at 0, and
that press opens a box that never closed), and its window replays one floor. A won floor costs a gold
key; the climb stops at a lost battle (the game's text: "当所有关卡完成，当你能量用完，或当你的队伍被
击败时，战斗将停止"), then it starts again from that floor; more lost climbs at one floor than the rule
allows (5 by default) and the next difficulty is climbed (or, as the rule says, the climb stops,
the keys kept); a difficulty with all 120 floors beaten is passed too. A new boss floor can be tried once in the foreground with the team
shown by the game. With no team or after a defeat, keep the remaining keys on this difficulty.
"""
from __future__ import annotations

import random
import time
from typing import Any, Callable

import daily_rules
import daily_ui

SILVER_KEYS = 5362005        # advanced quest: use N silver keys in Doom Tower
NORMAL, HARD = 1, 2          # the map's difficulties (DifficultyId)
PASSED = 2                   # a floor's status: 0 not reached, 1 the next to beat, 2 beaten
# The rotations' other boss types of the same name, by the canonical type the rules keep
# (daily_rules.TOWER_BOSSES; the game's l10n:doom-tower/boss-name texts).
BOSS_TYPES = {22480: 22350, 22500: 22360, 22540: 22370, 22450: 22390}
# The rule's difficulty first, the other when it has nothing (2026-12-18; "auto" saved before = hard).
DIFFICULTY_ORDER = {"hard": (HARD, NORMAL), "normal": (NORMAL, HARD), "auto": (HARD, NORMAL)}
RUN_POLL = 4.0              # seconds between looks at a background run
RUN_LIMIT = 3600.0           # the longest wait for one background run
RUN_LIMIT_COUNT = 6          # background runs in one daily run, whatever happens
CLIMB_LIMIT_COUNT = 24       # background climbs in one daily run, whatever happens
CLIMB_SHOW_WAIT = 20.0       # seconds for a started climb to show on the map
PAUSE_RESULT = (0.65, 1.15)    # the results, read before their Close
CLIMB_ORDER = {"hard": (HARD, NORMAL), "normal": (NORMAL, HARD),
               "hard_first": (HARD, NORMAL), "normal_first": (NORMAL, HARD)}  # the last two: saved before 2026-12-18
LISTS = (("floors", "Stages"), ("bosses", "BossStages"))  # the map's floor lists: ui_state key, child name
RUNNING_STATES = (1, 2)      # a floor's background state (DoomTowerBackgroundBattleStatusContext): running, pending
FINISHED_STATES = (3, 4)     # completed, failed


def boss_type(entry: list[Any]) -> int:
    """A boss floor's boss as the map's portrait names it (HeroAvatars/<type>), canonical."""
    icon = entry[4] if len(entry) > 4 and isinstance(entry[4], str) else ""
    tail = icon.rsplit("/", 1)[-1]
    if not tail.isdigit():
        return 0
    return BOSS_TYPES.get(int(tail), int(tail))


def beaten(tower: dict[str, Any]) -> list[list[Any]]:
    """The boss floors of the map's difficulty the account has beaten (none on quarantine)."""
    return [entry for entry in tower.get("bosses") or []
            if isinstance(entry, list) and len(entry) > 2 and entry[1] == PASSED and not entry[2]]


def choose(floors: list[list[Any]], boss: int) -> list[Any] | None:
    """The boss's highest beaten floor (any boss: the highest beaten boss floor)."""
    pool = [entry for entry in floors if not boss or boss_type(entry) == boss]
    return max(pool, key=lambda entry: entry[0]) if pool else None


def marker(entry: list[Any] | None) -> tuple[bool, bool, int, int]:
    """A floor's background run marker: shown, running, battle n, of total (shown and not running:
    finished, its results not looked at yet)."""
    value = entry[6] if entry and len(entry) > 6 and isinstance(entry[6], list) else []
    if len(value) < 4:
        return False, False, 0, 0
    return bool(value[0]), bool(value[1]), int(value[2] or 0), int(value[3] or 0)


def _part(state: dict[str, Any], name: str) -> dict[str, Any]:
    value = state.get(name)
    return value if isinstance(value, dict) else {}


def on_map(state: dict[str, Any], difficulty: int) -> bool:
    return (daily_ui.front(state) in ("towerMap", "towerHud")
            and _part(state, "towerMap").get("difficulty") == difficulty)


def _keys(state: dict[str, Any], kind: str) -> int:
    value = _part(state, "towerKeys").get(kind)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def silver_keys(state: dict[str, Any]) -> int:
    return _keys(state, "silver")


def gold_keys(state: dict[str, Any]) -> int:
    return _keys(state, "gold")


def next_floor(tower: dict[str, Any]) -> tuple[str, int, list[Any]] | None:
    """The floor to beat next on the map's difficulty (status 1), a regular or a boss floor."""
    best: tuple[str, int, list[Any]] | None = None
    for key, _child in LISTS:
        for index, entry in enumerate(tower.get(key) or []):
            if isinstance(entry, list) and len(entry) > 2 and entry[1] == 1 and not entry[2]:
                if best is None or entry[0] < best[2][0]:
                    best = (key, index, entry)
    return best


def tower_run(tower: dict[str, Any]) -> dict[str, Any] | None:
    """The map's background run or climb, on whatever floor it shows (the agent's towerMap.runs:
    [stage, auto climb, state, climb counter, marker [shown, running, battle n, of total]]); a
    running one before a finished one (shown, not running: its results not looked at yet)."""
    found: list[dict[str, Any]] = []
    entries = [entry[:4] + [entry[4] if isinstance(entry[4], list) and len(entry[4]) >= 4 else [0, 0, 0, 0]]
               for entry in tower.get("runs") or [] if isinstance(entry, list) and len(entry) >= 5]
    # The run's own marker (on its first floor) says whether it still runs. The floors a climb did
    # not reach stay "pending" after it ended (live 2026-12-13: floor 1 failed with its marker
    # [shown, not running, 2 of 2], floor 2 still pending 17 minutes later): with a marker shown,
    # the floors' states are not looked at.
    marked = [entry for entry in entries if entry[4][0]]
    for entry in marked or entries:
        mark = entry[4]
        running = bool(mark[1]) if marked else entry[2] in RUNNING_STATES
        finished = not running and (bool(mark[0]) or entry[2] in FINISHED_STATES)
        if running or finished:
            found.append({"stage": entry[0], "climb": bool(entry[1]), "running": running, "finished": finished,
                          "current": int(mark[2] or 0), "total": int(mark[3] or 0), "counter": int(entry[3] or 0)})
    found.sort(key=lambda run: not run["running"])
    return found[0] if found else None


def open_stage(nav: daily_ui.Navigator, state: dict[str, Any], stage: int) -> dict[str, Any]:
    """A click on a floor of the map, regular or boss (the item's own number checked first: never
    another floor when the list moved): its results when a run there finished, else its selection."""
    tower = _part(state, "towerMap")
    for key, child in LISTS:
        for index, entry in enumerate(tower.get(key) or []):
            if isinstance(entry, list) and entry and entry[0] == stage:
                item = nav.probe("towerMap", nav.path_to("towerMap", [child, index]))
                if (item.get("values") or {}).get("Id") != stage % 1000:
                    raise TowerStop("floor_moved")
                state = nav.poke(state, "towerMap", "OnClick", [child, index])
                if daily_ui.front(state) != "backgroundStatus":
                    return state
                # The background slot still holds a run, maybe of the other difficulty (live
                # 2026-12-13: every floor opened this panel while a finished climb's results were not
                # looked at). Its results shown (the panel's own "results" button); a run still going
                # is left alone (never its end or stop buttons).
                status = _part(state, "backgroundStatus")
                if status.get("results"):
                    return nav.poke(state, "backgroundStatus", "ResultClick")
                nav.back(state, "backgroundStatus")
                raise TowerStop("background_busy")
    raise TowerStop("floor_not_on_map")


def read_results(nav: daily_ui.Navigator, state: dict[str, Any], log: Callable[[str], None],
                 tag: str = "daily_tower") -> dict[str, Any]:
    """A background run's results (already open), read and closed."""
    rewards = _part(state, "backgroundRewards")
    nav.look(state, PAUSE_RESULT)
    log(f"{tag}_results started={rewards.get('started')} won={rewards.get('won')} "
        f"scheduled={rewards.get('scheduled')} silver_keys={rewards.get('silverKeys')} "
        f"gold_keys={rewards.get('goldKeys')} climb={rewards.get('autoClimb')} "
        f"gems={rewards.get('gems')} energy={rewards.get('energy')}")
    if (rewards.get("gems") or 0) > 0:
        log(f"{tag}_gems_spent_unexpected")
    nav.back(state, "backgroundRewards")
    return rewards


MINUS_LIMIT = 40  # the window's minus pressed at most this often (an agent that cannot set the count)


def _fewer(nav: daily_ui.Navigator, state: dict[str, Any], count: int, target: int,
           log: Callable[[str], None]) -> tuple[dict[str, Any], int]:
    """The window's battle count brought down to `target`: set at once (agent 2026121801), else the
    window's minus a few times; the state and the count it then shows."""
    try:
        now = nav.set_count("autoBattle", "TicketsCount", target)
    except daily_ui.UiStop as stop:
        if str(stop) == "stopped":
            raise
        now = None
    if now is not None:
        state = nav.state()
        shown = _part(state, "autoBattle").get("count")
        if shown == target:
            return state, target
        log(f"daily_window_count_not_shown wanted={target} now={now} shown={shown}")
    presses = 0
    while count > target:
        if presses >= MINUS_LIMIT:
            nav.back(state, "autoBattle")
            raise TowerStop("count_not_set")
        state = nav.poke(state, "autoBattle", "OnDecreaseTicketsClick")
        presses += 1
        fewer = _part(state, "autoBattle").get("count")
        fewer = fewer if isinstance(fewer, int) else 0
        if fewer >= count:
            nav.back(state, "autoBattle")
            raise TowerStop("count_not_set")
        count = fewer
    return state, count


def start_window(nav: daily_ui.Navigator, state: dict[str, Any], stage: int, multiplier: int, keys: int,
                 no_keys: str, note: Callable[[int], None], *, sleep: Callable[[float], None],
                 clock: Callable[[], float], log: Callable[[str], None], wanted: int | None = None) -> int:
    """The multi-battle window (open on this floor or stage) checked and started in the background:
    its gem options off (the agent refuses a start otherwise), as many battles as the keys pay (keys:
    the battles they pay at x1), or `wanted` when fewer; the battle count started."""
    window = _part(state, "autoBattle")
    # A newly opened panel can still carry the last stage's values while the
    # game populates the current one. Only observe during this short grace period.
    for _ in range(4):
        if window.get("stage") == stage or daily_ui.front(state) != "autoBattle":
            break
        sleep(0.4)
        state = nav.observe()
        window = _part(state, "autoBattle")
    if daily_ui.front(state) != "autoBattle":
        log(f"daily_window_left expected={stage} front={daily_ui.front(state)}")
        raise TowerStop("background_busy" if daily_ui.front(state) == "backgroundStatus" else "other_stage")
    if window.get("stage") != stage:
        log(f"daily_window_other_stage expected={stage} shown={window.get('stage')}")
        nav.back(state, "autoBattle")
        raise TowerStop("other_stage")
    if not window.get("backgroundUnlocked"):
        nav.back(state, "autoBattle")
        raise TowerStop("background_locked")
    for name, value in (("AutoBuyEnergy", "buyEnergy"), ("AutoBuyFortressKeys", "buyKeys")):
        if window.get(value) and not nav.tick("autoBattle", name, False):
            nav.back(state, "autoBattle")
            raise TowerStop("gem_option_on")
    if window.get("buyEnergy") or window.get("buyKeys"):
        state = nav.state()
        window = _part(state, "autoBattle")
        if window.get("buyEnergy") or window.get("buyKeys"):
            nav.back(state, "autoBattle")
            raise TowerStop("gem_option_on")
    if window.get("multiplier") != multiplier:
        nav.back(state, "autoBattle")
        raise TowerStop("super_raid_unknown")
    if window.get("count") != window.get("max"):
        state = nav.poke(state, "autoBattle", "OnMaxTicketsCountClick")
        window = _part(state, "autoBattle")
    count = window.get("count") if isinstance(window.get("count"), int) else 0
    # The window's most is its multi-battle tickets, not the keys (the fortress showed 6379 with 6
    # keys, 2026-12-18): as many battles as the keys pay at this multiplier, or `wanted` when fewer.
    target = keys // max(1, multiplier)
    if wanted is not None and wanted >= 1:
        target = min(target, wanted)
    if 1 <= target < count:
        state, count = _fewer(nav, state, count, target, log)
    if count < 1 or count * multiplier > keys or count > target:
        log(f"daily_window_refused stage={stage} count={count} max={window.get('max')} "
            f"window_multiplier={window.get('multiplier')} multiplier={multiplier} keys={keys} wanted={wanted}")
        nav.back(state, "autoBattle")
        raise TowerStop(no_keys)
    fresh = nav.observe()
    checked = _part(fresh, "autoBattle")
    if (daily_ui.front(fresh) != "autoBattle" or checked.get("stage") != stage
            or checked.get("count") != count or checked.get("multiplier") != multiplier
            or checked.get("buyEnergy") is not False or checked.get("buyKeys") is not False
            or not checked.get("backgroundUnlocked")):
        log(f"daily_window_changed expected={stage} count={count} multiplier={multiplier} shown={checked}")
        raise TowerStop("other_stage")
    state = fresh
    note(count)
    state = nav.poke(state, "autoBattle", "OnStartBackgroundBattleClick")
    deadline = clock() + daily_ui.CHANGE_WAIT
    while daily_ui.front(state) in ("autoBattle", "towerSelection", "fwSelection"):  # the window closes a moment later
        if clock() > deadline:
            raise TowerStop("start_not_confirmed")
        sleep(0.5)
        state = nav.state()
    if daily_ui.front(state) == "messageBox":  # the game asks first (a full vault): not answered
        box = _part(state, "messageBox")
        log(f"daily_tower_question buttons={box.get('buttons')}")
        nav.back(state, "messageBox")
        raise TowerStop("game_question")
    return count


class TowerStop(Exception):
    """The tower's run ends here (the reason says why); the other quests go on."""


class DailyTower:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 nav: daily_ui.Navigator, report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 enabled: Callable[[int], bool] | None = None,
                 on_done: Callable[[dict[str, Any]], bool] | None = None,
                 difficulty_name: Callable[[int], str] = lambda difficulty: "",
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None, poll: float = RUN_POLL, run_limit: float = RUN_LIMIT):
        self.ask, self.read_board, self.nav = ask, read_board, nav
        self.report, self.log, self.stopped = report, log, stopped
        self.rules = daily_rules.normalize(rules or {})
        self.rule = self.rules["doomTower"]
        self.enabled = enabled or (lambda prototype: daily_rules.quest_on(self.rules, prototype))
        self.on_done = on_done
        self.difficulty_name = difficulty_name
        self.sleep, self.clock = sleep, clock
        self.rng = rng or random.Random()
        self.poll, self.run_limit = poll, run_limit
        self.step: dict[str, Any] | None = None   # the tower's line on the run's list
        self.floor: tuple[int, int] | None = None  # the running floor: (difficulty, stage id)
        self.runs = 0
        self.losses: dict[int, int] = {}  # failed runs by difficulty
        self.left: set[int] = set()       # difficulties left for their failed runs

    # -- the board ---------------------------------------------------------------------------
    @staticmethod
    def quest(board: dict[str, Any]) -> dict[str, Any] | None:
        return next((row for row in board.get("advanced") or []
                     if isinstance(row, dict) and row.get("prototypeId") == SILVER_KEYS), None)

    def wanted(self, board: dict[str, Any]) -> bool:
        """Whether the tower is played today: its rule on, and its quest (when on the board) taken over."""
        if not self.rule.get("enabled"):
            return False
        quest = self.quest(board)
        return quest is None or self.enabled(SILVER_KEYS)

    def _new_step(self, board: dict[str, Any]) -> dict[str, Any]:
        quest = self.quest(board) or {}
        return {"step": "tower", "status": "running", "questId": quest.get("questId"), "prototypeId": SILVER_KEYS,
                "name": quest.get("name") or "", "done": quest.get("done"), "required": quest.get("required"),
                "battles": 0, "won": 0, "keys": 0}

    def _put(self, **fields: Any) -> dict[str, Any]:
        assert self.step is not None
        self.step.update(fields)
        for key in ("reason", "current", "total") if fields.get("status") in ("done", "skipped", "failed") else ():
            if key not in fields:
                self.step.pop(key, None)
        self.report(dict(self.step))
        return dict(self.step)

    # -- the floor -----------------------------------------------------------------------------
    def pick(self) -> tuple[int, list[Any]]:
        """The difficulty and boss floor to play, from the map as a player sees it."""
        bosses = [int(boss) for boss in self.rule.get("bosses") or [] if boss]
        order = [difficulty for difficulty in DIFFICULTY_ORDER.get(self.rule.get("difficulty"), DIFFICULTY_ORDER["hard"])
                 if difficulty not in self.left]
        seen: dict[int, list[list[Any]]] = {}

        def floors(difficulty: int) -> list[list[Any]]:  # each difficulty's map looked at once
            if difficulty not in seen:
                seen[difficulty] = beaten(_part(self.nav.to_tower(difficulty), "towerMap"))
            return seen[difficulty]

        # The bosses in the player's order, the rule's difficulty first: the first one with a
        # beaten floor on the map (the rotation shows four bosses); a player switches only as needed.
        for boss in bosses:
            for difficulty in order:
                if hit := choose(floors(difficulty), boss):
                    return difficulty, hit
        for difficulty in order:  # any boss
            if hit := choose(floors(difficulty), 0):
                if bosses:
                    self.log(f"daily_tower_boss_not_beaten bosses={bosses} difficulty={self.rule.get('difficulty')}")
                return difficulty, hit
        raise TowerStop("lost_battles" if self.left else "no_boss_floor")

    def _entry(self, state: dict[str, Any], stage: int) -> tuple[int, list[Any]] | None:
        for index, entry in enumerate(_part(state, "towerMap").get("bosses") or []):
            if isinstance(entry, list) and entry and entry[0] == stage:
                return index, entry
        return None

    def _open_floor(self, state: dict[str, Any], stage: int) -> dict[str, Any]:
        """A click on the floor: its results when a run there finished, else its team selection."""
        if not self._entry(state, stage):
            raise TowerStop("floor_not_on_map")
        return open_stage(self.nav, state, stage)

    def results(self, state: dict[str, Any]) -> dict[str, Any]:
        """The background run's results (already open), read and closed."""
        return read_results(self.nav, state, self.log)

    # -- one background run ----------------------------------------------------------------------
    def launch(self, difficulty: int, stage: int) -> dict[str, Any]:
        """One background run on this floor started: its battle count and multiplier."""
        state = self.nav.to_tower(difficulty)
        found = self._entry(state, stage)
        if found and marker(found[1])[1]:  # already running there (started before this run)
            self.log(f"daily_tower_already_running stage={stage}")
            return {"battles": marker(found[1])[3], "multiplier": 0}
        keys = silver_keys(state)
        if keys <= 0:
            raise TowerStop("no_silver_keys")
        if keys == 1 and self.rule.get("superRaid") == "x2" and not self._quest_open():
            # Super Raid takes two keys a battle: an odd key left over is kept (the player's rule),
            # unless the quest still needs it.
            self.log(f"daily_tower_key_kept stage={stage} keys={keys}")
            raise TowerStop("odd_key_kept")
        state = self._open_floor(state, stage)
        if daily_ui.front(state) == "backgroundRewards":  # an earlier run's results: read, then the floor again
            self.results(state)
            state = self.nav.to_tower(difficulty)
            state = self._open_floor(state, stage)
        if daily_ui.front(state) != "towerSelection":
            raise TowerStop("selection_not_open")
        selection = _part(state, "towerSelection")
        if selection.get("stage") != stage:
            raise TowerStop("other_stage")
        header = (self.nav.probe("towerSelection").get("values") or {}).get("HeaderText")
        if isinstance(header, str) and header:
            name = self.difficulty_name(difficulty)
            self._put(stageName=f"{name} {header}".strip())
        climb = self.nav.probe("towerSelection", self.nav.path_to("towerSelection", ["AutoClimbCheckbox"]))
        if (climb.get("values") or {}).get("Selected") is True:  # a background climb, not this floor's runs
            if not self.nav.tick("towerSelection", "Selected", False, ["AutoClimbCheckbox"]):
                raise TowerStop("auto_climb_on")
        want = 2 if self.rule.get("superRaid") == "x2" and keys >= 2 else 1
        raid = selection.get("superRaid") if isinstance(selection.get("superRaid"), dict) else {}
        # The toggle itself, not the multiplier shown: with one key left and the toggle on, the game
        # shows x1 yet counts two keys a battle (no battle left: the window does not open; live 2026-12-12).
        if "enabled" not in raid:
            raise TowerStop("super_raid_unknown")
        if bool(raid.get("enabled")) != (want == 2) and raid.get("active") and not raid.get("locked"):
            state = self.nav.poke(state, "towerSelection", "OnToggle", ["MultiRun"])
            selection = _part(state, "towerSelection")
            raid = selection.get("superRaid") if isinstance(selection.get("superRaid"), dict) else {}
        have = 2 if raid.get("enabled") and raid.get("active") else 1
        if have > want:  # never more keys a battle than the rule says
            raise TowerStop("super_raid_unknown")
        state = self.nav.poke(state, "towerSelection", "PrepareAutoBattle")
        if daily_ui.front(state) != "autoBattle":
            raise TowerStop("multi_battle_not_open")

        def note(count: int) -> None:
            self.log(f"daily_tower_start stage={stage} difficulty={difficulty} battles={count} multiplier={have} "
                     f"keys={keys} boss={boss_type(found[1]) if found else 0}")

        count = start_window(self.nav, state, stage, have, keys, "no_silver_keys", note,
                             sleep=self.sleep, clock=self.clock, log=self.log)
        return {"battles": count, "multiplier": have}

    def wait(self, difficulty: int, stage: int) -> dict[str, Any]:
        """Until the floor's background run is over: its results (empty when none were shown)."""
        deadline = self.clock() + self.run_limit
        state = self.nav.to_tower(difficulty)
        while True:
            found = self._entry(state, stage)
            shown, running, current, total = marker(found[1] if found else None)
            if not running:
                break
            self._put(status="running", current=current, total=total)
            if self.stopped():
                raise daily_ui.UiStop("stopped")
            if self.clock() > deadline:
                raise TowerStop("run_timeout")
            self.sleep(self.poll)
            state = self.nav.wait_on_screen("tower", lambda s: on_map(s, difficulty) and self._entry(s, stage) is not None,
                                            deadline, self.poll, self._put, lambda: self.nav.to_tower(difficulty))
        if not shown:
            return {}
        state = self._open_floor(state, stage)
        if daily_ui.front(state) != "backgroundRewards":
            if daily_ui.front(state) in daily_ui.TOWER:
                self.nav.back(state, daily_ui.front(state))
            return {}
        return self.results(state)

    # -- the day's keys ------------------------------------------------------------------------
    def start(self, board: dict[str, Any]) -> list[dict[str, Any]]:
        """The first background run started (the arena may be played while it runs)."""
        if not self.wanted(board):
            return []
        self.step = self._new_step(board)
        try:
            difficulty, entry = self.pick()
            launched = self.launch(difficulty, entry[0])
            self.floor = (difficulty, entry[0])
            self.runs = 1
            return [self._put(status="running", current=0, total=launched["battles"])]
        except TowerStop as stop:
            self.log(f"daily_tower_skipped reason={stop}")
            return [self._put(status="skipped", reason=str(stop))]
        except daily_ui.UiStop as stop:
            self.log(f"daily_tower_failed reason={stop}")
            status = "skipped" if str(stop) == "stopped" else "failed"
            return [self._put(status=status, reason=str(stop))]

    def finish(self) -> list[dict[str, Any]]:
        """The runs waited out and their results read; while keys are left (and a lost battle
        allows it), the next run; the quest's reward claimed once it is done."""
        if self.step is None or self.floor is None:
            return []
        try:
            while True:
                difficulty, stage = self.floor
                rewards = self.wait(difficulty, stage)
                started, won = int(rewards.get("started") or 0), int(rewards.get("won") or 0)
                self.step["battles"] += started
                self.step["won"] += won
                self.step["keys"] += int(rewards.get("silverKeys") or 0)
                self._update_quest()
                if started > won or not rewards:  # a lost battle, or no results to read: a failed run
                    self.losses[difficulty] = self.losses.get(difficulty, 0) + 1
                    if self.losses[difficulty] > int(self.rule.get("retries") or 0):
                        # Tried and failed: the other difficulty goes on (the user, 2026-12-19).
                        self.left.add(difficulty)
                        self.log(f"daily_tower_difficulty_left difficulty={difficulty} "
                                 f"losses={self.losses[difficulty]}")
                state = self.nav.to_tower()
                if silver_keys(state) <= 0:
                    break
                if self.runs >= RUN_LIMIT_COUNT:
                    raise TowerStop("too_many_runs")
                difficulty, entry = self.pick()
                launched = self.launch(difficulty, entry[0])
                self.floor = (difficulty, entry[0])
                self.runs += 1
                self._put(status="running", current=0, total=launched["battles"])
            result = self._put(status="done")
        except TowerStop as stop:
            self.log(f"daily_tower_stop reason={stop}")
            result = self._put(status="skipped" if not self.step.get("battles") else "done", reason=str(stop))
        except daily_ui.UiStop as stop:
            self.log(f"daily_tower_failed reason={stop}")
            result = self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))
        self.floor = None
        quest = self.quest(self.read_board()) or {}
        if self.on_done and quest.get("status") == "claimable":
            self.on_done(result)
        return [result]

    def _update_quest(self) -> None:
        quest = self.quest(self.read_board())
        if quest:
            self.step.update(done=quest.get("done"), required=quest.get("required"))

    def _quest_open(self) -> bool:
        """Whether the silver key quest (taken over) still needs keys."""
        quest = self.quest(self.read_board())
        return bool(quest) and quest.get("status") == "open" and self.enabled(SILVER_KEYS)


class DailyClimb:
    """Doom Tower's gold keys: every key of the day climbs new floors with the background auto climb."""

    def __init__(self, rules: dict[str, Any] | None = None, *, nav: daily_ui.Navigator,
                 report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 difficulty_name: Callable[[int], str] = lambda difficulty: "",
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 poll: float = RUN_POLL, run_limit: float = RUN_LIMIT):
        self.nav, self.report, self.log, self.stopped = nav, report, log, stopped
        self.rule = daily_rules.normalize(rules or {})["doomTowerClimb"]
        self.difficulty_name = difficulty_name
        self.sleep, self.clock = sleep, clock
        self.poll, self.run_limit = poll, run_limit
        self.order = list(CLIMB_ORDER.get(self.rule.get("order"), CLIMB_ORDER["hard"]))
        self.step: dict[str, Any] | None = None
        self.difficulty: int | None = None  # the climbing difficulty
        self.runs = 0
        self.failures: dict[int, int] = {}  # lost climbs by floor (stage id)
        self.boss_attempts: dict[int, int] = {}
        self.checkpoint: Callable[[], None] = lambda: None
        self.left = False                   # a difficulty left for its lost climbs
        self.unavailable = ""               # why a difficulty's map could not be reached
        self.box_problem = ""               # why the auto climb box could not be ticked

    def wanted(self) -> bool:
        return bool(self.rule.get("enabled"))

    def _put(self, **fields: Any) -> dict[str, Any]:
        assert self.step is not None
        self.step.update(fields)
        for key in ("reason", "current", "total") if fields.get("status") in ("done", "skipped", "failed") else ():
            if key not in fields:
                self.step.pop(key, None)
        self.report(dict(self.step))
        return dict(self.step)

    # -- one climb -------------------------------------------------------------------------------
    def launch(self) -> dict[str, Any]:
        """A climb started from the next floor of the first difficulty (in the rule's order) that
        has one, or the climb already going adopted: its battle count."""
        while self.order:
            difficulty = self.order[0]
            try:
                state = self.nav.to_tower(difficulty)
            except daily_ui.UiStop as stop:
                if str(stop) == "stopped":
                    raise
                self.log(f"daily_climb_difficulty_unavailable difficulty={difficulty} reason={stop}")
                self.unavailable = str(stop)
                self.order.pop(0)
                continue
            tower = _part(state, "towerMap")
            run = tower_run(tower)
            if run and run["running"]:  # started before (another run of the tool, or the player)
                self.log(f"daily_climb_already_running stage={run['stage']} climb={run['climb']}")
                self.difficulty = difficulty
                return {"battles": run["total"]}
            earlier: dict[str, Any] = {}
            if run and run["finished"]:  # an earlier run's results, read first
                state = open_stage(self.nav, state, run["stage"])
                if daily_ui.front(state) == "backgroundRewards":
                    earlier = read_results(self.nav, state, self.log, "daily_climb_earlier")
                elif daily_ui.front(state) in daily_ui.TOWER:
                    self.nav.back(state, daily_ui.front(state))
                state = self.nav.to_tower(difficulty)
                tower = _part(state, "towerMap")
            found = next_floor(tower)
            if earlier and self._earlier(earlier, difficulty, found[2][0] if found else 0):
                continue
            keys = gold_keys(state)
            if keys <= 0:
                raise TowerStop("no_gold_keys")
            if not found:  # all 120 floors beaten
                self.log(f"daily_climb_difficulty_done difficulty={difficulty}")
                self.order.pop(0)
                continue
            stage = found[2][0]
            state = open_stage(self.nav, state, stage)
            if daily_ui.front(state) == "backgroundRewards":  # a run the map did not show: read, then the floor
                earlier = read_results(self.nav, state, self.log, "daily_climb_earlier")
                if self._earlier(earlier, difficulty, stage):
                    continue
                state = open_stage(self.nav, self.nav.to_tower(difficulty), stage)
            if daily_ui.front(state) != "towerSelection":
                if daily_ui.front(state) in daily_ui.TOWER:
                    self.nav.back(state, daily_ui.front(state))
                raise TowerStop("selection_not_open")
            selection = _part(state, "towerSelection")
            if selection.get("stage") != stage:
                raise TowerStop("other_stage")
            header = (self.nav.probe("towerSelection").get("values") or {}).get("HeaderText")
            if isinstance(header, str) and header:
                self._put(stageName=f"{self.difficulty_name(difficulty)} {header}".strip())
            if found[0] == "bosses":
                try:
                    if not self.rule["savedBossTeam"]:
                        raise TowerStop("boss_floor_first")
                    self._boss_once(stage, difficulty, keys)
                except TowerStop as stop:
                    self.log(f"daily_climb_unavailable stage={stage} difficulty={difficulty} reason={stop}")
                    state = self.nav.state()
                    if (daily_ui.front(state) == "towerSelection"
                            and _part(state, "towerSelection").get("stage") == stage):
                        self.nav.back(state, "towerSelection")
                    if self.step and self.step.get("stageName"):
                        self.step["bossFloor"] = self.step["stageName"]
                    raise
                if keys == 1:
                    return {"battles": 0, "complete": True}
                continue
            if not self._box_ticked():
                self.nav.back(self.nav.state(), "towerSelection")
                raise TowerStop(self.box_problem)
            raid = selection.get("superRaid") if isinstance(selection.get("superRaid"), dict) else {}
            if raid.get("enabled") and raid.get("active"):  # a new floor plays at x1
                if raid.get("locked"):
                    self.nav.back(state, "towerSelection")
                    raise TowerStop("super_raid_unknown")
                self.nav.poke(state, "towerSelection", "OnToggle", ["MultiRun"])
            # The team screen's own start button, with the box ticked, starts the background climb at
            # once: no window, no silver key (live 2026-12-13, test account C: 3 gold keys, no silver key,
            # Hard 78 and 79 climbed; a climb counts the floors up to the next boss floor). Never the
            # multi-battle button: its count follows the silver keys, and its window replays one
            # floor (23940 the same day: two battles per floor).
            state = self.nav.state()
            try:
                state = self.nav.poke(state, "towerSelection", "StartBattle")
            except daily_ui.UiStop as stop:
                if str(stop) != "no_change":
                    raise
                state = self.nav.state()
            deadline = self.clock() + daily_ui.CHANGE_WAIT
            while daily_ui.front(state) == "towerSelection":  # the screen closes a moment later
                if self.clock() > deadline:
                    self.nav.back(state, "towerSelection")
                    raise TowerStop("climb_not_started")
                self.sleep(0.5)
                state = self.nav.state()
            if daily_ui.front(state) == "messageBox":  # the game asks first (a full vault): not answered
                question = _part(state, "messageBox")
                self.log(f"daily_tower_question buttons={question.get('buttons')}")
                self.nav.back(state, "messageBox")
                raise TowerStop("game_question")
            # The map shows the climb only once the server answered: right after the screen closed it
            # may still show nothing (live 2026-12-17, test account A: read 0.6 s after the start, nothing yet,
            # the climb ran all the same and held the background slot for the rest of the round).
            state = self.nav.to_tower(difficulty)
            run = tower_run(_part(state, "towerMap"))
            deadline = self.clock() + CLIMB_SHOW_WAIT
            while (not run or not run["running"]) and self.clock() <= deadline:
                self.sleep(1.0)
                state = self.nav.wait_on_screen("climb", lambda s: on_map(s, difficulty), deadline, self.poll,
                                                self._put, lambda: self.nav.to_tower(difficulty))
                run = tower_run(_part(state, "towerMap"))
            if not run or not run["running"]:
                raise TowerStop("climb_not_started")
            self.log(f"daily_climb_start stage={stage} difficulty={difficulty} battles={run['total']} keys={keys}")
            self.difficulty = difficulty
            return {"battles": run["total"]}
        # "tower_done" only when the floors are all beaten: a map not reached says why (test account A 2026-12-19
        # showed "tower_done" for a press the game refused).
        raise TowerStop("climb_failures" if self.left else (self.unavailable or "tower_done"))

    def _count(self, rewards: dict[str, Any], difficulty: int, stage: int) -> None:
        """A climb's results in the step; a lost battle (or none to read) counted on the floor the
        climb stopped at (the map's next floor). A floor lost more often than the rule allows ("超过5次
        就跳过"): the climb stops there (TowerStop, the keys kept), or leaves this difficulty."""
        started, won = int(rewards.get("started") or 0), int(rewards.get("won") or 0)
        self.step["battles"] += started
        self.step["won"] += won
        self.step["keys"] += int(rewards.get("goldKeys") or 0)
        if rewards and started <= won:
            return
        self.step["lost"] += max(started - won, 1)
        self.failures[stage] = self.failures.get(stage, 0) + 1
        if self.failures[stage] <= int(self.rule.get("failures") or 0):
            return
        self.log(f"daily_climb_floor_left stage={stage} failures={self.failures[stage]}")
        if self.rule.get("afterFailures") != "switch":
            raise TowerStop("climb_failures")
        if self.order and self.order[0] == difficulty:
            self.order.pop(0)
        self.left = True

    def _earlier(self, rewards: dict[str, Any], difficulty: int, stage: int) -> bool:
        """A climb of today whose results were not read yet (the round before, or a start this run
        did not see), counted as the climbs this run waited for, its lost floor included (test account B
        2026-12-17: Hard 94 lost three times, the step showed none of it). Whether this difficulty
        was left for that floor's losses."""
        if not rewards.get("autoClimb"):
            return False
        self._count(rewards, difficulty, stage)
        return not self.order or self.order[0] != difficulty

    def _boss_once(self, stage: int, difficulty: int, keys: int) -> None:
        """One foreground battle on an unbeaten boss, with the lineup the game restored."""
        if stage in self.boss_attempts:
            raise TowerStop("boss_attempted")
        screen = "towerSelection"
        team = None
        for attempt in range(4):
            if attempt:
                self.sleep(0.5)
            state = self.nav.state()
            selection = _part(state, screen)
            if daily_ui.front(state) != screen or selection.get("stage") != stage:
                raise TowerStop("other_stage")
            page = self.nav.probe(screen)
            team = None
            values = page.get("values") or {}
            if selection.get("passed") is not False or values.get("IsBossStage") is False:
                raise TowerStop("other_stage")
            squad = next((c for c in page.get("children") or [] if c.get("name") == "MySquad"), None)
            if squad:
                data = self.nav.probe(screen, [squad["i"]])
                power = (data.get("values") or {}).get("TeamPower")
                slots = next((c for c in data.get("children") or [] if c.get("name") == "Squad"), {})
                count = slots.get("count") or (slots.get("context") or {}).get("count") or 0
                if isinstance(count, int) and 1 <= count <= 5:
                    filled = sum((self.nav.probe(screen, [squad["i"], slots["i"], i]).get("values") or {})
                                 .get("Filled") is True for i in range(count))
                    if filled and power and any(ch in "123456789" for ch in str(power)):
                        team = (filled, count, power)
                        if values.get("BattleButtonEnabled") is True:
                            break
                    else:
                        team = None
        self.log(f"daily_climb_boss_team stage={stage} team={team} enabled={values.get('BattleButtonEnabled')} "
                 f"hasSquad={bool(squad)} slots={count if squad else 0}")
        if not team:
            raise TowerStop("boss_no_team")
        if values.get("BattleButtonEnabled") is not True:
            raise TowerStop("start_disabled")
        path = self.nav.path_to(screen, ["AutoClimbCheckbox"])
        box = self.nav.probe(screen, path).get("values") or {}
        if box.get("Selected") is True and box.get("Enabled") is True:
            self.nav.tick(screen, "Selected", False, ["AutoClimbCheckbox"])
        if (self.nav.probe(screen, path).get("values") or {}).get("Selected") is not False:
            raise TowerStop("auto_climb_on")
        state = self.nav.state()
        selection = _part(state, screen)
        if (daily_ui.front(state) != screen or selection.get("stage") != stage
                or selection.get("passed") is not False or gold_keys(state) != keys):
            raise TowerStop("other_stage")
        multi = _part(selection, "superRaid")
        if selection.get("multiplier") != 1 or (multi.get("enabled") and multi.get("active")):
            raise TowerStop("super_raid_unknown")
        # A stop, timeout, or another pass must never turn an ambiguous start into a second click.
        self.boss_attempts[stage] = 1
        self._put(status="running", bossActive=True, current=1, total=1)
        self.checkpoint()
        self.log(f"daily_climb_boss_start stage={stage} difficulty={difficulty} keys={keys}")
        try:
            state = self.nav.poke(state, screen, "StartBattle")
            deadline = self.clock() + CLIMB_SHOW_WAIT
            while daily_ui.front(state) != "towerResult":
                if daily_ui.front(state) == "messageBox":
                    raise TowerStop("game_question")
                if self.clock() >= deadline:
                    raise daily_ui.UiStop("boss_result_unknown")
                self.sleep(0.5)
                state = self.nav.state()
            for attempt in range(6):
                result = self.nav.probe("towerResult")
                outcome = (result.get("values") or {}).get("BattleResultType")
                if outcome in (1, 2, 3):
                    break
                self.sleep(0.4)
            self.log(f"daily_climb_boss_result stage={stage} outcome={outcome}")
            if "OnWorldPressed" in (result.get("commands") or []):
                self.nav.poke(state, "towerResult", "OnWorldPressed")
            else:
                self.nav.to_village(state)
            if outcome not in (1, 2, 3):
                raise daily_ui.UiStop("boss_result_unknown")
            self.step["battles"] += 1
            if outcome != 1:
                self.step["lost"] += 1
                raise TowerStop("boss_defeat")
            self.step["won"] += 1
            self.step["keys"] += 1
            for attempt in range(6):
                state = self.nav.to_tower(difficulty)
                tower = _part(state, "towerMap")
                if (on_map(state, difficulty) and _part(state, "towerKeys").get("gold") == keys - 1
                        and any(e[0] == stage and e[1] == 2 for e in tower.get("bosses") or [] if len(e) >= 2)):
                    return
                self.sleep(0.6)
            raise daily_ui.UiStop("boss_result_unknown")
        finally:
            self.step.pop("bossActive", None)

    def _box_ticked(self) -> bool:
        """The team screen's "background auto climb" box ticked (the game's default), read again
        after a tick: the start button starts a battle in the foreground without it."""
        path = self.nav.path_to("towerSelection", ["AutoClimbCheckbox"])
        box = self.nav.probe("towerSelection", path).get("values") or {}
        if box.get("Enabled") is not True:
            self.box_problem = "auto_climb_locked"
            return False
        if box.get("Selected") is not True:
            self.nav.tick("towerSelection", "Selected", True, ["AutoClimbCheckbox"])
            box = self.nav.probe("towerSelection", path).get("values") or {}
        self.box_problem = "" if box.get("Selected") is True else "auto_climb_off"
        return not self.box_problem

    def wait(self) -> dict[str, Any]:
        """Until the climb is over: its results (empty when none were shown)."""
        assert self.difficulty is not None
        deadline = self.clock() + self.run_limit
        state = self.nav.to_tower(self.difficulty)
        while True:
            run = tower_run(_part(state, "towerMap"))
            if not run or not run["running"]:
                break
            self._put(status="running", current=run["current"], total=run["total"])
            if self.stopped():
                raise daily_ui.UiStop("stopped")
            if self.clock() > deadline:
                raise TowerStop("run_timeout")
            self.sleep(self.poll)
            state = self.nav.wait_on_screen("climb", lambda s: on_map(s, self.difficulty), deadline, self.poll,
                                            self._put, lambda: self.nav.to_tower(self.difficulty))
        if not run or not run["finished"]:
            return {}
        state = open_stage(self.nav, state, run["stage"])
        if daily_ui.front(state) != "backgroundRewards":
            if daily_ui.front(state) in daily_ui.TOWER:
                self.nav.back(state, daily_ui.front(state))
            return {}
        return read_results(self.nav, state, self.log, "daily_climb")

    # -- the day's keys ------------------------------------------------------------------------
    def start(self) -> list[dict[str, Any]]:
        """The first climb started (the arena may be played while it runs)."""
        if not self.wanted():
            return []
        self.step = {"step": "towerClimb", "status": "running", "name": "", "battles": 0, "won": 0, "lost": 0,
                     "keys": 0}
        try:
            launched = self.launch()
            if launched.get("complete"):
                return [self._put(status="done")]
            self.runs = 1
            return [self._put(status="running", current=0, total=launched["battles"])]
        except TowerStop as stop:  # earlier results read before it may have counted won floors
            self.log(f"daily_climb_skipped reason={stop}")
            return [self._put(status="done" if self.step.get("won") else "skipped", reason=str(stop))]
        except daily_ui.UiStop as stop:
            self.log(f"daily_climb_failed reason={stop}")
            return [self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))]

    def finish(self) -> list[dict[str, Any]]:
        """The climbs waited out and their results read; after a lost battle the climb starts again
        from that floor, until the keys are spent or the floor was lost more often than the rule
        allows (then the next difficulty)."""
        if self.step is None or self.difficulty is None:
            return []
        try:
            while True:
                rewards = self.wait()
                state = self.nav.to_tower(self.difficulty)
                found = next_floor(_part(state, "towerMap"))
                self._count(rewards, self.difficulty, found[2][0] if found else 0)
                if gold_keys(state) <= 0:
                    break
                if self.runs >= CLIMB_LIMIT_COUNT:
                    raise TowerStop("too_many_runs")
                launched = self.launch()
                if launched.get("complete"):
                    break
                self.runs += 1
                self._put(status="running", current=0, total=launched["battles"])
            result = self._put(status="done")
        except TowerStop as stop:
            self.log(f"daily_climb_stop reason={stop}")
            result = self._put(status="done" if self.step.get("won") else "skipped", reason=str(stop))
        except daily_ui.UiStop as stop:
            self.log(f"daily_climb_failed reason={stop}")
            result = self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))
        self.difficulty = None
        return [result]
