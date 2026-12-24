"""Faction Wars' keys: every key of every crypt open today, spent with the game's own multi-battle in
the background while the daily run does other things.

The user's wishes of 2026-12-14: "阵营之战也可以后台战斗，所以说也能同时干别的", "最好是把每天所有阵营之
战都打了，把所有钥匙都用完，每天不止开放一个阵营"; the stage: "优先打最高的，能打过就不错".

The steps, each tried on a live account first (test account B, 2026-12-14, the user's rule): the battle
menu's Faction Wars -> the crypt -> a stage: its team selection (HeroesSelectionFractionWarsDialog)
-> Super Raid as the rule says (MultiRun.OnToggle; its Enabled is the toggle, its Multiplier the
game's) -> the multi-battle window (OpenAutoBattle): its gem options off, as many battles as the keys
pay (the game's own count: "多次战斗【剩余4次】" with 18 keys at 4 a battle) -> started in the background
(OnStartBackgroundBattleClick). The game goes back to the crypt's stage list, where the stage shows
the run (its button state 3 while it runs, its BackgroundBattle progress: battle n of total).

A crypt stage costs 1 to 4 keys a battle by its number (the stage list's price: 1-3 one key, 4-9 two,
10-13 three, 14-21 four), paid for a won battle only. Which stage, from what a player sees only: the
crypt with the most keys, its highest stage beaten (Hard over Normal, then the number); the keys left
that it cannot pay go on the highest beaten stage they pay, so every key is spent. The boss quest,
while open and taken over, first on the strongest boss beaten (as many battles as it still needs). A
run stops at a lost battle (the window's "continue on defeat" stays as the player set it): the stage
is played again as the rule's retries allow, then the next stage down.
"""
from __future__ import annotations

import time
from typing import Any, Callable

import daily_battles
import daily_rules
import daily_tower
import daily_ui

RUN_POLL = 4.0          # seconds between looks at a background run
RUN_LIMIT = 3600.0       # the longest wait for one background run
RUN_LIMIT_COUNT = 12     # background runs in one daily run, whatever happens
# A stage's button on the crypt's list (StageContext): its background run's state.
RESULTS, RUNNING, LOADING = 2, 3, 4
SUPER_RAID_MOST = {"off": 1, "x2": 2, "x3": 3, "max": 3}


class CryptStop(Exception):
    """The crypts' run ends here (the reason says why); the other quests go on."""


class SlotFreed(Exception):
    """An earlier run's results were read on the way: the keys changed, the next run is chosen again."""


def cost(stage: dict[str, Any]) -> int:
    """The keys one battle on this stage takes (the agent reads the stage's price; at least one)."""
    return max(1, int(stage.get("keys") or 0))


def rank(stage: dict[str, Any], rule: dict[str, Any] | None = None) -> tuple[bool, int]:
    return daily_battles.fw_rank(stage, rule or {})


def choose_run(stages: list[dict[str, Any]], keys: dict[str, int], open_crypts: list[int] | None,
               rule: dict[str, Any], lost: dict[int, int], boss: bool = False) -> dict[str, Any] | None:
    """The stage of the next background run: among the crypts open today, the beaten stages the keys
    pay (and not lost more often than the rule's retries allow); a boss first while the boss quest
    needs one; else the crypt with the most keys, its highest stage."""
    retries = int(rule.get("retries") or 0)
    pool = [s for s in stages if s.get("region") in daily_battles.FACTION_WARS and daily_battles.beaten(s)]
    if open_crypts is not None:
        pool = [s for s in pool if s.get("region") in open_crypts]

    def held(stage: dict[str, Any]) -> int:
        return int(keys.get(str(stage.get("region"))) or 0)

    pool = [s for s in pool if held(s) >= cost(s)]
    if retries >= 0:
        pool = [s for s in pool if lost.get(int(s["id"]), 0) <= retries]
    if boss:
        bosses = [s for s in pool if s.get("boss")]
        if bosses:
            return max(bosses, key=lambda s: (*rank(s, rule), held(s)))
    if not pool:
        return None
    crypt = max(pool, key=lambda s: (held(s), *rank(s, rule)))["region"]
    return max((s for s in pool if s["region"] == crypt), key=lambda s: rank(s, rule))


class DailyCrypts:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 nav: daily_ui.Navigator, report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 enabled: Callable[[int], bool] | None = None,
                 on_done: Callable[[dict[str, Any]], bool] | None = None,
                 stage_name: Callable[[dict[str, Any]], str] = lambda stage: f"#{stage.get('id')}",
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 poll: float = RUN_POLL, run_limit: float = RUN_LIMIT):
        self.ask, self.read_board, self.nav = ask, read_board, nav
        self.report, self.log, self.stopped = report, log, stopped
        self.rules = daily_rules.normalize(rules or {})
        self.rule = self.rules["factionWars"]
        self.enabled = enabled or (lambda prototype: daily_rules.quest_on(self.rules, prototype))
        self.on_done = on_done
        self.stage_name = stage_name
        self.sleep, self.clock = sleep, clock
        self.poll, self.run_limit = poll, run_limit
        self.step: dict[str, Any] | None = None   # the crypts' line on the run's list
        self.stage: dict[str, Any] | None = None  # the stage of the run going
        self.lost: dict[int, int] = {}            # lost runs by stage
        self.runs = 0
        self.claimed: set[Any] = set()

    def wanted(self) -> bool:
        return bool(self.rule.get("enabled")) and bool(self.rule.get("allKeys"))

    def _put(self, **fields: Any) -> dict[str, Any]:
        assert self.step is not None
        self.step.update(fields)
        for key in ("reason", "current", "total") if fields.get("status") in ("done", "skipped", "failed") else ():
            if key not in fields:
                self.step.pop(key, None)
        self.report(dict(self.step))
        return dict(self.step)

    # -- what the account holds ----------------------------------------------------------------
    def read(self) -> tuple[list[dict[str, Any]], dict[str, int], list[int] | None]:
        answer = self.ask(daily_battles.REQUEST_PVE_STAGES, [1], 15.0)
        if answer.get("status") != "captured":
            raise CryptStop(answer.get("reason") or "stages_unavailable")
        stages = [s for s in answer.get("stages") or [] if isinstance(s, dict) and isinstance(s.get("id"), int)]
        keys = {str(key): int(value) for key, value in (answer.get("keys") or {}).items()
                if isinstance(value, (int, float)) and not isinstance(value, bool)}
        crypts = answer.get("openCrypts")
        open_crypts = [int(value) for value in crypts if isinstance(value, int)] if isinstance(crypts, list) else None
        return stages, keys, open_crypts

    def _boss_left(self) -> int:
        """The boss quest's battles still needed (0: not open, not taken over or not on the board)."""
        if not self.enabled(daily_battles.FW_BOSSES):
            return 0
        board = self.read_board()
        row = next((row for key in ("daily", "advanced") for row in board.get(key) or []
                    if isinstance(row, dict) and row.get("prototypeId") == daily_battles.FW_BOSSES), None)
        if not row or row.get("status") != "open":
            return 0
        return max(0, int(row.get("required") or 0) - int(row.get("done") or 0))

    # -- the crypt's stage list ----------------------------------------------------------------
    def _list(self, stage: dict[str, Any]) -> dict[str, Any]:
        state = self.nav.to_stage(stage, region_of={}, area="factionWars", list_only=True)
        if not state or daily_ui.front(state) != "fwStages":
            raise CryptStop("stage_not_listed")
        return state

    def _item(self, stage: dict[str, Any]) -> tuple[list[int], dict[str, Any]]:
        """The stage's item on the crypt's list (its path, its values, price and background run)."""
        guess = int(stage.get("number") or 0) - 1
        listed = next((entry for entry in self.nav.probe("fwStages").get("children") or []
                       if isinstance(entry, dict) and entry.get("name") == "Stages" and isinstance(entry.get("i"), int)), None)
        if listed is None:
            raise CryptStop("stage_not_listed")
        count = int(listed.get("count") or 0)
        order = [guess] + [index for index in range(count) if index != guess]
        for index in order:
            if index < 0 or index >= count:
                continue
            path = [listed["i"], index]
            item = self.nav.probe("fwStages", path, depth=1)
            values = item.get("values") or {}
            if values.get("Id") == stage["id"]:
                parts = {entry.get("name"): (entry.get("context") or {}).get("values") or {}
                         for entry in item.get("children") or [] if isinstance(entry, dict)}
                return path, {**values, "price": parts.get("Price") or {}, "run": parts.get("BackgroundBattle") or {}}
        raise CryptStop("stage_not_listed")

    def _open(self, state: dict[str, Any], stage: dict[str, Any], *, results_only=False) -> dict[str, Any]:
        """A click on the stage: its results when a run there finished, else its team selection.
        The background slot held by a run elsewhere: its results shown when it is over (the panel's
        own results button), a run still going left alone (never its end or stop buttons)."""
        path, item = self._item(stage)
        if results_only and item.get("ButtonState") != RESULTS:
            self.log(f"daily_crypts_result_changed stage={stage['id']} state={item.get('ButtonState')}")
            raise daily_ui.UiStop("background_busy")
        state = self.nav.poke(state, "fwStages", "OnClick", ["Stages", path[-1]])
        if daily_ui.front(state) != "backgroundStatus":
            return state
        status = daily_tower._part(state, "backgroundStatus")
        if status.get("results"):
            return self.nav.poke(state, "backgroundStatus", "ResultClick")
        self.nav.back(state, "backgroundStatus")
        raise CryptStop("background_busy")

    def results(self, state: dict[str, Any]) -> dict[str, Any]:
        rewards = daily_tower.read_results(self.nav, state, self.log, tag="daily_crypts")
        self.log(f"daily_crypts_keys crypt_keys={rewards.get('cryptKeys')}")
        return rewards

    # -- one background run ----------------------------------------------------------------------
    def launch(self, stage: dict[str, Any], keys: int, wanted: int | None = None) -> dict[str, Any]:
        """One background run on this stage started: its battle count and multiplier."""
        state = self._list(stage)
        _path, item = self._item(stage)
        if item.get("ButtonState") in (RUNNING, LOADING):  # already running there (started before)
            self.log(f"daily_crypts_already_running stage={stage['id']}")
            return {"battles": int(item["run"].get("TotalBackgroundBattles") or 0), "multiplier": 0}
        # One battle's keys: the stage's own price (FinishPrice, read by the agent). Never the list's:
        # it shows the Super Raid's price when the keys pay it, the single price when they do not (2026-12-15
        # live: test account A 18 keys at x3 listed 18; test account C 6 keys with x2 on listed 4, and its selection then
        # offered "剩余0次", the window not opening).
        per_battle = cost(stage)
        listed = int(item["price"].get("FactionWarsKeys") or 0)
        if keys < per_battle:
            raise CryptStop("no_keys")
        state = self._open(state, stage)
        if daily_ui.front(state) == "backgroundRewards":  # an earlier run's results: read, then the stage again
            self.results(state)
            state = self._list(stage)
            state = self._open(state, stage)
        if daily_ui.front(state) != "fwSelection":
            raise CryptStop("selection_not_open")
        values = self.nav.probe("fwSelection").get("values") or {}
        if values.get("RegionTypeId") not in (None, stage["region"]):
            self.nav.back(state, "fwSelection")
            raise CryptStop("other_stage")
        raid_path = self.nav.path_to("fwSelection", ["MultiRun"])
        raid = self.nav.probe("fwSelection", raid_path).get("values") or {}
        if "Enabled" not in raid:
            self.nav.back(state, "fwSelection")
            raise CryptStop("super_raid_unknown")
        game = max(1, int(raid.get("Multiplier") or 1))
        allowed = SUPER_RAID_MOST.get(self.rule.get("superRaid"), 1)
        want = game > 1 and game <= allowed and keys >= game * per_battle
        if bool(raid.get("Enabled")) != want and raid.get("Active") and not raid.get("Locked"):
            state = self.nav.poke(state, "fwSelection", "OnToggle", ["MultiRun"], changes=False)
            raid = self.nav.probe("fwSelection", raid_path).get("values") or {}
        have = game if raid.get("Enabled") and raid.get("Active") else 1
        if have > (game if want else 1):  # never more keys a battle than the rule says
            self.nav.back(state, "fwSelection")
            raise CryptStop("super_raid_unknown")
        state = self.nav.poke(state, "fwSelection", "OpenAutoBattle")
        if daily_ui.front(state) == "backgroundStatus":
            # A finished run elsewhere still holds the background slot (its results not opened, e.g.
            # a run of a start that was stopped): the multi-battle button opens the background panel
            # in place of the window (test account B, 2026-12-14). Its results read, the run chosen again.
            status = daily_tower._part(state, "backgroundStatus")
            if not status.get("results"):
                self.nav.back(state, "backgroundStatus")
                raise CryptStop("background_busy")
            state = self.nav.poke(state, "backgroundStatus", "ResultClick")
            if daily_ui.front(state) == "backgroundRewards":
                self.results(state)
            raise SlotFreed()
        if daily_ui.front(state) != "autoBattle":
            raise CryptStop("multi_battle_not_open")
        name = self.stage_name(stage)

        def note(count: int) -> None:
            self.log(f"daily_crypts_start stage={stage['id']} battles={count} multiplier={have} keys={keys} "
                     f"price={per_battle} listed={listed} boss={bool(stage.get('boss'))}")

        try:
            count = daily_tower.start_window(self.nav, state, int(stage["id"]), have, keys // per_battle, "no_keys",
                                             note, sleep=self.sleep, clock=self.clock, log=self.log,
                                             wanted=wanted)
        except daily_tower.TowerStop as stop:
            raise CryptStop(str(stop)) from stop
        self._put(stageName=name)
        return {"battles": count, "multiplier": have}

    def wait(self, stage: dict[str, Any]) -> dict[str, Any]:
        """Until the stage's background run is over: its results (empty when none were shown)."""
        deadline = self.clock() + self.run_limit
        state = self._list(stage)
        while True:
            _path, item = self._item(stage)
            if item.get("ButtonState") not in (RUNNING, LOADING):
                break
            run = item["run"]
            self._put(status="running", current=int(run.get("CurrentBattle") or 0),
                      total=int(run.get("TotalBackgroundBattles") or 0))
            if self.stopped():
                raise daily_ui.UiStop("stopped")
            if self.clock() > deadline:
                raise CryptStop("run_timeout")
            self.sleep(self.poll)
            state = self.nav.wait_on_screen(
                "crypts", lambda s: daily_ui.front(s) == "fwStages" and stage["id"] in (s.get("stages") or []),
                deadline, self.poll, self._put, lambda: self._list(stage))
        if item.get("ButtonState") != RESULTS:
            return {}
        state = self._open(state, stage, results_only=True)
        if daily_ui.front(state) != "backgroundRewards":
            self.log(f"daily_crypts_result_missing stage={stage['id']} front={daily_ui.front(state)}")
            if daily_ui.front(state) in ("fwSelection", *daily_ui.TOWER):
                self.nav.back(state, daily_ui.front(state))
            raise daily_ui.UiStop("background_busy")
        return self.results(state)

    def next_run(self) -> bool:
        """The next run started on what the keys still pay; False when nothing is left to play."""
        for _ in range(2):  # once more when an earlier run's results were read (its keys paid since)
            stages, keys, open_crypts = self.read()
            boss = self._boss_left()
            stage = choose_run(stages, keys, open_crypts, self.rule, self.lost, boss=boss > 0)
            if stage is None:
                return False
            if self.runs >= RUN_LIMIT_COUNT:
                raise CryptStop("too_many_runs")
            wanted = boss if boss > 0 and stage.get("boss") else None
            try:
                launched = self.launch(stage, int(keys.get(str(stage["region"])) or 0), wanted)
                break
            except SlotFreed:
                continue
        else:
            raise CryptStop("background_busy")
        self.stage = stage
        self.runs += 1
        self._put(status="running", current=0, total=launched["battles"])
        return True

    def claim(self) -> None:
        """The Faction Wars quests these runs finished: their rewards claimed (named on their line)."""
        if not self.on_done:
            return
        board = self.read_board()
        for row in (row for key in ("daily", "advanced") for row in board.get(key) or []):
            if isinstance(row, dict) and row.get("prototypeId") in daily_battles.FW_QUESTS \
                    and row.get("status") == "claimable" and row.get("questId") not in self.claimed:
                self.claimed.add(row.get("questId"))
                if self.on_done({**dict(self.step or {}), "questId": row.get("questId")}):
                    return  # one claim takes every reward ready

    # -- the day's keys ------------------------------------------------------------------------
    def start(self) -> list[dict[str, Any]]:
        """The first background run started (other work may go on while it runs)."""
        if not self.wanted():
            return []
        self.step = {"step": "crypts", "status": "running", "battles": 0, "won": 0, "keys": 0}
        try:
            if self.next_run():
                return [dict(self.step)]
            self.log("daily_crypts_skipped reason=no_keys")
            return [self._put(status="skipped", reason="no_keys")]
        except CryptStop as stop:
            self.log(f"daily_crypts_skipped reason={stop}")
            return [self._put(status="skipped", reason=str(stop))]
        except daily_ui.UiStop as stop:
            self.log(f"daily_crypts_failed reason={stop}")
            return [self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))]

    def running(self) -> bool:
        return self.stage is not None

    def finish(self) -> list[dict[str, Any]]:
        """The runs waited out and their results read; while keys are left, the next run."""
        if self.step is None or self.stage is None:
            return []
        try:
            while self.stage is not None:
                stage = self.stage
                rewards = self.wait(stage)
                started, won = int(rewards.get("started") or 0), int(rewards.get("won") or 0)
                self.step["battles"] += started
                self.step["won"] += won
                self.step["keys"] += max(0, int(rewards.get("cryptKeys") or 0))
                if started > won or not rewards:  # a lost battle, or no results to read
                    self.lost[int(stage["id"])] = self.lost.get(int(stage["id"]), 0) + 1
                self.stage = None
                self.claim()
                if self.stopped():
                    raise daily_ui.UiStop("stopped")
                self.next_run()
            result = self._put(status="done")
        except CryptStop as stop:
            self.log(f"daily_crypts_stop reason={stop}")
            status = "failed" if str(stop) in ("other_stage", "background_busy") else (
                "done" if self.step.get("battles") else "skipped")
            result = self._put(status=status, reason=str(stop))
        except daily_ui.UiStop as stop:
            self.log(f"daily_crypts_failed reason={stop}")
            result = self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))
        self.stage = None
        return [result]
