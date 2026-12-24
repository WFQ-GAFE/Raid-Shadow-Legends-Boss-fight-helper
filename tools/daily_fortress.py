"""The Iron Twins' fortress keys: every key of the day spent with the game's own multi-battle in the
background while the daily run does other things.

The user's wishes of 2026-12-17: "每次日常里要把双子也囊括进去"; "双子也有后台战斗和别的差不多，就是多一个
补充钥匙的选项，你别开那个就行".

The steps: from the village, the stage's team selection through the game's own jump (the fortress
quest's battles open it so, live since 2026-12-14) -> Super Raid as the rule says (MultiRun.OnToggle,
as in Faction Wars) -> the multi-battle window (the selection's OnStartAutoBattleClick): its gem
options off, the refill-keys one included (AutoBuyFortressKeys; the agent refuses a start with it
on) -> started in the background. The run shows on the battle menu's marker (battle n of total;
shown and no longer running: over, its results not opened yet); its results open from the panel the
selection's multi-battle button shows while the background slot holds them.

Which stage, from what a player sees only: among the fortress's regions open today, the highest stage
beaten; a lost run is played again as the rule's retries allow, then the next stage down. A key is
paid for a won battle only, so a run that spent every key won every battle: its results are counted
from the keys then, the multi-battle button never pressed without a key (the Doom Tower's button at
no key showed a box that would not close, 2026-12-13).

Live on test account B, 2026-12-18: the marker shows on the dungeon tile; the window opens at its
multi-battle tickets (6379), not the keys, so the count is set (agent 2026121801); a battle costs 20
energy besides its key (x2 at Super Raid): the run stopped after one battle when the energy ran
short, and the multi-battle button then showed the game's energy offer (closed, never bought). So
the energy is counted with the keys, and a run that energy does not pay ends "not_enough_energy"
(another pass once it refilled).
"""
from __future__ import annotations

import time
from typing import Any, Callable

import daily_battles
import daily_modes
import daily_rules
import daily_tower
import daily_ui
from daily_crypts import SUPER_RAID_MOST

RUN_POLL = 4.0          # seconds between looks at the background run
RUN_LIMIT = 3600.0       # the longest wait for one background run
MARKER_WAIT = 60.0       # a run just started shows on the battle menu within this
RUN_LIMIT_COUNT = 8      # background runs in one daily run, whatever happens
# An end that time takes away (energy refills): keys left, another pass comes.
AGAIN = {"not_enough_energy"}
REFILL_OFFER = "ResourceMultiRefillOverlayContext"  # the game's refill offer (energy, keys): only closed
OPENER = "OnStartAutoBattleClick"   # the PvE team selection's multi-battle button (HeroesSelectionPveDialogContext)


class FortressStop(Exception):
    """The fortress's run ends here (the reason says why); the other quests go on."""


class SlotFreed(Exception):
    """An earlier run's results were read on the way: the next run is chosen again."""


def cost(stage: dict[str, Any]) -> int:
    """The keys one battle takes (the stage's own price as the agent reads it; at least one)."""
    return max(1, int(stage.get("keys") or 0))


def energy_cost(stage: dict[str, Any]) -> int:
    """The energy one battle takes (Iron Twins: 20 a battle, live 2026-12-18)."""
    return max(0, int(stage.get("energy") or 0))


def battles_paid(stage: dict[str, Any], keys: int, energy: int) -> int:
    """The battles at x1 the keys and the energy both pay."""
    paid = keys // cost(stage)
    price = energy_cost(stage)
    return min(paid, energy // price) if price else paid


def choose_run(stages: list[dict[str, Any]], keys: int, rule: dict[str, Any],
               lost: dict[int, int]) -> dict[str, Any] | None:
    """The stage of the next run: of the regions open today, the highest stage beaten that the keys
    pay and that was not lost more often than the rule's retries allow."""
    retries = int(rule.get("retries") or 0)
    pool = [s for s in stages if s.get("region") in daily_battles.FORTRESS and daily_battles.beaten(s)
            and not s.get("lockedToday") and keys >= cost(s)]
    if retries >= 0:
        pool = [s for s in pool if lost.get(int(s["id"]), 0) <= retries]
    if not pool:
        return None
    return max(pool, key=lambda s: (int(s.get("number") or 0), int(s["id"])))


class DailyFortress:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 nav: daily_ui.Navigator, report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 on_done: Callable[[dict[str, Any]], bool] | None = None,
                 stage_name: Callable[[dict[str, Any]], str] = lambda stage: f"#{stage.get('id')}",
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 poll: float = RUN_POLL, run_limit: float = RUN_LIMIT):
        self.ask, self.read_board, self.nav = ask, read_board, nav
        self.report, self.log, self.stopped = report, log, stopped
        self.rules = daily_rules.normalize(rules or {})
        self.rule = self.rules["ironTwins"]
        self.on_done = on_done
        self.stage_name = stage_name
        self.sleep, self.clock = sleep, clock
        self.poll, self.run_limit = poll, run_limit
        self.step: dict[str, Any] | None = None   # the fortress's line on the run's list
        self.stage: dict[str, Any] | None = None  # the stage of the run going
        self.launched: dict[str, Any] = {}        # that run: battles, multiplier, keys before
        self.lost: dict[int, int] = {}            # lost runs by stage
        self.runs = 0
        self.tile = ""                            # the battle menu tile that showed the run
        self.claimed: set[Any] = set()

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

    # -- what the account holds ----------------------------------------------------------------
    def read(self) -> tuple[list[dict[str, Any]], int, int]:
        answer = self.ask(daily_battles.REQUEST_PVE_STAGES, [1], 15.0)
        if answer.get("status") != "captured":
            raise FortressStop(answer.get("reason") or "stages_unavailable")
        stages = [s for s in answer.get("stages") or [] if isinstance(s, dict) and isinstance(s.get("id"), int)
                  and s.get("region") in daily_battles.FORTRESS]
        held = (answer.get("keys") or {}).get(daily_battles.FORTRESS_KEY)
        keys = int(held) if isinstance(held, (int, float)) and not isinstance(held, bool) else 0
        energy = answer.get("energy")
        energy = int(energy) if isinstance(energy, (int, float)) and not isinstance(energy, bool) else 0
        return stages, keys, energy

    # -- the screens ---------------------------------------------------------------------------
    def _selection(self, stage: dict[str, Any]) -> dict[str, Any]:
        """The stage's team selection, from the village through the game's own jump (or an earlier
        run's results or panel when the game shows them first)."""
        self.nav.to_village(self.nav.state())
        deadline = self.clock() + 60.0
        while True:  # a battle the player started may still be running
            opened = self.ask(daily_battles.REQUEST_PVE_OPEN, [int(stage["id"]), daily_battles.VIEW_DUNGEONS], 10.0)
            if opened.get("reason") != "in_battle" or self.clock() > deadline:
                break
            self.sleep(3.0)
        if opened.get("status") != "opened":
            raise FortressStop(opened.get("reason") or "selection_not_open")
        deadline = self.clock() + daily_ui.CHANGE_WAIT
        while True:
            self.sleep(0.5)
            state = self.nav.state()
            if daily_ui.front(state) in ("pveSelection", "backgroundRewards", "backgroundStatus"):
                return state
            if self.clock() > deadline:
                self.log(f"daily_fortress_selection_missing screens={sorted((state.get('screens') or {}))}")
                raise FortressStop("selection_not_open")

    def _battle_menu(self) -> dict[str, Any]:
        state = self.nav.state()
        for _ in range(daily_ui.STEP_LIMIT):
            top = daily_ui.front(state)
            if top == "battleMenu":
                return state
            if top in daily_ui.VILLAGE:
                state = self.nav.press(state, daily_ui.VILLAGE_BATTLE)
            else:
                state = self.nav.to_village(state)
        raise FortressStop("battle_menu_not_open")

    @staticmethod
    def _marker(state: dict[str, Any]) -> tuple[str, list[int]] | None:
        """The battle menu's background marker: [shown, running, n, total]."""
        counters = state.get("backgroundCounters") or {}
        for name, value in counters.items():
            if isinstance(value, list) and len(value) == 4 and value[0]:
                return str(name), [int(part or 0) for part in value]
        return None

    def results(self, state: dict[str, Any]) -> dict[str, Any]:
        rewards = daily_tower.read_results(self.nav, state, self.log, tag="daily_fortress")
        self.log(f"daily_fortress_keys fortress_keys={rewards.get('fortressKeys')}")
        return rewards

    def _panel(self, state: dict[str, Any]) -> dict[str, Any]:
        """The background panel the game showed: its results opened when the run is over (its own
        results button), a run still going left alone (never its end or stop buttons)."""
        status = daily_tower._part(state, "backgroundStatus")
        if not status.get("results"):
            self.nav.back(state, "backgroundStatus")
            raise FortressStop("background_busy")
        state = self.nav.poke(state, "backgroundStatus", "ResultClick")
        if daily_ui.front(state) != "backgroundRewards":
            raise FortressStop("results_not_open")
        return state

    def _offer_closed(self) -> bool:
        """The game's refill offer (energy short, live 2026-12-18: the button showed it in place of
        the window) closed with its own Close, never bought: whether it was there."""
        views = daily_modes.Views(self.nav)
        if not views.shown(REFILL_OFFER):
            return False
        header = views.values(REFILL_OFFER).get("Header")
        self.log(f"daily_fortress_refill_offer header={header}")
        views.poke(REFILL_OFFER, "Close")
        views.gone(REFILL_OFFER)
        return True

    # -- one background run --------------------------------------------------------------------
    def launch(self, stage: dict[str, Any], keys: int, energy: int) -> dict[str, Any]:
        """One background run on this stage started: its battle count and multiplier."""
        per_battle = cost(stage)
        if keys < per_battle:
            raise FortressStop("no_fortress_keys")
        if energy < energy_cost(stage):  # the button would show the game's energy offer
            self.log(f"daily_fortress_energy_short stage={stage['id']} energy={energy} "
                     f"price={energy_cost(stage)} keys={keys}")
            raise FortressStop("not_enough_energy")
        payable = battles_paid(stage, keys, energy)
        state = self._selection(stage)
        if daily_ui.front(state) == "backgroundRewards":  # an earlier run's results: read, then chosen again
            self.results(state)
            raise SlotFreed()
        if daily_ui.front(state) == "backgroundStatus":
            self.results(self._panel(state))
            raise SlotFreed()
        values = self.nav.probe("pveSelection").get("values") or {}
        self.log(f"daily_fortress_selection stage={stage['id']} values={values}")
        allowed = SUPER_RAID_MOST.get(self.rule.get("superRaid"), 1)
        have = 1
        try:
            raid_path = self.nav.path_to("pveSelection", ["MultiRun"])
            raid = self.nav.probe("pveSelection", raid_path).get("values") or {}
        except daily_ui.UiStop as stop:
            if str(stop) == "stopped":
                raise
            raid = {}
        self.log(f"daily_fortress_super_raid values={raid}")
        if "Enabled" in raid:
            game = max(1, int(raid.get("Multiplier") or 1))
            want = game > 1 and game <= allowed and payable >= game
            if bool(raid.get("Enabled")) != want and raid.get("Active") and not raid.get("Locked"):
                state = self.nav.poke(state, "pveSelection", "OnToggle", ["MultiRun"], changes=False)
                raid = self.nav.probe("pveSelection", raid_path).get("values") or {}
            have = game if raid.get("Enabled") and raid.get("Active") else 1
            if have > (game if want else 1):  # never more keys a battle than the rule says
                self.nav.back(state, "pveSelection")
                raise FortressStop("super_raid_unknown")
        try:
            state = self.nav.poke(state, "pveSelection", OPENER)
        except daily_ui.UiStop as stop:
            if str(stop) == "no_change" and self._offer_closed():
                raise FortressStop("not_enough_energy") from stop
            raise
        top = daily_ui.front(state)
        if top == "backgroundStatus":  # the slot held by a finished run elsewhere: read, chosen again
            self.results(self._panel(state))
            raise SlotFreed()
        if top == "messageBox":  # the game asks something (e.g. keys to buy): never answered
            box = daily_tower._part(state, "messageBox")
            self.log(f"daily_fortress_question buttons={box.get('buttons')}")
            self.nav.back(state, "messageBox")
            raise FortressStop("game_question")
        if top != "autoBattle":
            self.log(f"daily_fortress_window_missing screens={sorted((state.get('screens') or {}))}")
            raise FortressStop("multi_battle_not_open")
        name = self.stage_name(stage)

        def note(count: int) -> None:
            self.log(f"daily_fortress_start stage={stage['id']} battles={count} multiplier={have} keys={keys} "
                     f"price={per_battle} energy={energy} energy_price={energy_cost(stage)}")

        try:
            count = daily_tower.start_window(self.nav, state, int(stage["id"]), have, payable,
                                             "no_fortress_keys", note, sleep=self.sleep, clock=self.clock,
                                             log=self.log)
        except daily_tower.TowerStop as stop:
            raise FortressStop(str(stop)) from stop
        self._put(stageName=name)
        return {"battles": count, "multiplier": have, "keys": keys, "price": per_battle, "energy": energy}

    def wait(self) -> bool:
        """Until the background run is over: True when its results wait to be opened."""
        state = self._battle_menu()
        started, seen = self.clock(), False
        while True:
            shown = self._marker(state)
            if shown is not None:
                tile, (_shown, running, current, total) = shown
                if tile != self.tile:
                    self.tile = tile
                    self.log(f"daily_fortress_marker tile={tile} marker={shown[1]}")
                if not running:
                    return True
                seen = True
                self._put(status="running", current=current, total=total)
            elif seen:
                return False  # gone from the menu: its results opened elsewhere
            elif self.clock() - started > MARKER_WAIT:
                raise FortressStop("run_not_seen")
            if self.stopped():
                raise daily_ui.UiStop("stopped")
            if self.clock() - started > self.run_limit:
                raise FortressStop("run_timeout")
            self.sleep(self.poll)
            state = self.nav.wait_on_screen("fortress", lambda s: daily_ui.front(s) == "battleMenu",
                                            started + self.run_limit, self.poll, self._put, self._battle_menu)

    def collect(self, stage: dict[str, Any]) -> dict[str, Any]:
        """The run's results: from the game while a key is left (the multi-battle button then shows
        the slot's panel), else counted from the keys it spent (a key is paid for a won battle only)."""
        _stages, keys, energy = self.read()
        launched = self.launched
        if keys >= cost(stage) and energy >= energy_cost(stage):
            state = self._selection(stage)
            if daily_ui.front(state) == "pveSelection":
                state = self.nav.poke(state, "pveSelection", OPENER)
            top = daily_ui.front(state)
            if top == "backgroundStatus":
                state = self._panel(state)
                top = daily_ui.front(state)
            if top == "backgroundRewards":
                return self.results(state)
            if top in ("autoBattle", "pveSelection"):  # the slot is free: nothing to read
                self.nav.back(state, top)
                if top == "autoBattle":
                    self.nav.back(self.nav.state(), "pveSelection")
            self.log(f"daily_fortress_results_missing screens={sorted((self.nav.state().get('screens') or {}))}")
            return {}
        each = max(1, int(launched.get("price") or 1) * int(launched.get("multiplier") or 1))
        used = max(0, int(launched.get("keys") or 0) - keys)
        battles = used // each
        self.log(f"daily_fortress_results_counted used={used} battles={battles} keys_left={keys}")
        return {"started": battles, "won": battles, "fortressKeys": used, "counted": True}

    def next_run(self) -> bool:
        """The next run started on what the keys still pay; False when nothing is left to play."""
        for _ in range(2):  # once more when an earlier run's results were read on the way
            stages, keys, energy = self.read()
            stage = choose_run(stages, keys, self.rule, self.lost)
            if stage is None:
                return False
            if self.runs >= RUN_LIMIT_COUNT:
                raise FortressStop("too_many_runs")
            try:
                self.launched = self.launch(stage, keys, energy)
                break
            except SlotFreed:
                continue
        else:
            raise FortressStop("background_busy")
        self.stage = stage
        self.runs += 1
        self._put(status="running", current=0, total=self.launched["battles"])
        return True

    def claim(self) -> None:
        """The fortress quest these runs finished: its reward claimed (named on its line)."""
        if not self.on_done:
            return
        board = self.read_board()
        for row in (row for key in ("daily", "advanced") for row in board.get(key) or []):
            if isinstance(row, dict) and row.get("prototypeId") == daily_battles.FORTRESS_KEYS \
                    and row.get("status") == "claimable" and row.get("questId") not in self.claimed:
                self.claimed.add(row.get("questId"))
                if self.on_done({**dict(self.step or {}), "questId": row.get("questId")}):
                    return

    # -- the day's keys ------------------------------------------------------------------------
    def start(self) -> list[dict[str, Any]]:
        """The first background run started (other work may go on while it runs)."""
        if not self.wanted():
            return []
        self.step = {"step": "ironTwins", "status": "running", "battles": 0, "won": 0, "keys": 0}
        try:
            if self.next_run():
                return [dict(self.step)]
            self.log("daily_fortress_skipped reason=no_fortress_keys")
            return [self._put(status="skipped", reason="no_fortress_keys")]
        except FortressStop as stop:
            self.log(f"daily_fortress_skipped reason={stop}")
            return [self._put(status="failed" if str(stop) in AGAIN else "skipped", reason=str(stop))]
        except daily_ui.UiStop as stop:
            self.log(f"daily_fortress_failed reason={stop}")
            return [self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))]

    def started(self) -> bool:
        return self.step is not None

    def running(self) -> bool:
        return self.stage is not None

    def finish(self) -> list[dict[str, Any]]:
        """The runs waited out and their results read; while keys are left, the next run."""
        if self.step is None or self.stage is None:
            return []
        try:
            while self.stage is not None:
                stage = self.stage
                over = self.wait()
                rewards = self.collect(stage) if over else {}
                started, won = int(rewards.get("started") or 0), int(rewards.get("won") or 0)
                self.step["battles"] += started
                self.step["won"] += won
                self.step["keys"] += max(0, int(rewards.get("fortressKeys") or 0))
                if started > won or not rewards:  # a lost battle, or no results to read
                    self.lost[int(stage["id"])] = self.lost.get(int(stage["id"]), 0) + 1
                self.stage = None
                self.claim()
                if self.stopped():
                    raise daily_ui.UiStop("stopped")
                self.next_run()
            result = self._put(status="done")
        except FortressStop as stop:
            self.log(f"daily_fortress_stop reason={stop}")
            status = "failed" if str(stop) in AGAIN else "done" if self.step.get("battles") else "skipped"
            result = self._put(status=status, reason=str(stop))
        except daily_ui.UiStop as stop:
            self.log(f"daily_fortress_failed reason={stop}")
            result = self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))
        self.stage = None
        return [result]
