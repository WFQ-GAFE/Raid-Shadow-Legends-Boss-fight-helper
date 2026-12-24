"""Repeat the selected PvE stage, optionally stopping at a score or battle count."""
from __future__ import annotations

import threading
import time

import daily_battles as pve
import daily_ui as ui

OPEN, INBOX, GEMS, CLOSE = 49, 50, 51, 52
OFFER = "ResourceMultiRefillOverlayContext"
PRICE = 40
REGIONS = {"Dragon": 206, "IceGolem": 207, "FireGolem": 208, "Spider": 209, "Mastery": 210, "SandDevil": 216}
NOT_PVE = {"ClanBoss", "ArenaPoints", "Arena3X3Points", "HeroAcquire", "HeroSoul", "EventDungeon"}


class Halt(Exception):
    pass


def number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise Halt("invalid")
    return value


def selected_event(board, event_id, solo, end, now):
    matches = [e for e in board["events"] if e["id"] == event_id and e["solo"] is solo]
    if len(matches) != 1:
        raise Halt("missing")
    row = matches[0]
    if (row["end"] != end or not end or now >= end or (row.get("start") or 0) > now
            or (row.get("claimEnd") and row["claimEnd"] <= now)):
        raise Halt("ended")
    if type(row["points"]) is not int or row["points"] < 0:
        raise Halt("missing")
    return row["points"]


class Run:
    def __init__(self, options, request, board, log, clock=time.monotonic):
        self.user = number(options.get("user"), 1, 2**31 - 1)
        self.event = self.solo = self.end = self.target = None
        # Never turn an incomplete or stale score request into an unlimited run.
        if options.get("mode") == "normal":
            if any(options.get(k) is not None for k in ("id", "solo", "end", "target")):
                raise Halt("invalid")
        else:
            if options.get("mode", "score") != "score":
                raise Halt("invalid")
            self.event = number(options.get("id"), 1, 2**53 - 1)
            self.solo = options.get("solo")
            if type(self.solo) is not bool:
                raise Halt("invalid")
            self.end = number(options.get("end"), 1, 2**53 - 1)
            self.target = number(options.get("target"), 1, 10**9)
        self.limit = None if options.get("limit") is None else number(options["limit"], 1, 1000)
        self.gems = number(options.get("gems", 0), 0, 4000)
        self.inbox = number(options.get("inbox", 0), 0, 100)
        if self.gems % PRICE or ((self.gems or self.inbox) and options.get("confirmed") is not True):
            raise Halt("invalid")
        self.regen = options.get("regen") is True
        self.request, self.board, self.log, self.clock = request, board, log, clock
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.state = dict(running=True, mode="score" if self.event else "normal", id=self.event,
                          solo=self.solo, target=self.target, battles=0,
                          limit=self.limit, spent=0, bottles=0, status="checking", points=None)
        self.team = None
        self.kind = None
        self.stage = None
        self.cost = None
        self.auto = ui.Navigator(self.ask, stopped=self.stop.is_set, sleep=self.wait, log=log)

    def snapshot(self):
        with self.lock:
            return dict(self.state, stopping=self.stop.is_set() and self.state["running"])

    def report(self, status, **fields):
        with self.lock:
            self.state.update(status=status, **fields)
        self.log(f"score event={self.event} solo={self.solo} {self.state}")

    def check(self):
        if self.stop.is_set():
            raise Halt("stopped")
        if self.end is not None and time.time() * 1000 >= self.end:
            raise Halt("ended")

    def wait(self, seconds):
        self.stop.wait(seconds)
        self.check()

    def ask(self, kind, ids, timeout=10):
        self.check()
        return self.request(kind, ids, timeout)

    def score(self):
        self.check()
        if self.event is None:
            return None
        board = self.board()
        points = selected_event(board, self.event, self.solo, self.end, time.time() * 1000)
        kind = next((e.get("kind") or "" for e in board["events"]
                     if e["id"] == self.event and e["solo"] is self.solo), "").removesuffix("TurnAttack")
        if kind in NOT_PVE or (self.kind is not None and self.kind != kind):
            raise Halt("wrongStage")
        self.kind = kind
        last = self.state["points"]
        if last is not None and points < last:
            raise Halt("missing")
        with self.lock:
            self.state["points"] = points
        if points >= self.target:
            raise Halt("reached")
        return points

    def screen(self, brief=False):
        state = self.ask(ui.REQUEST_UI_STATE, [3 if brief else 2])
        if state.get("status") != "captured" or not isinstance(state.get("battle", {}).get("active"), bool):
            raise Halt("unavailable")
        if not brief and state.get("userId") != self.user:
            raise Halt("changed")
        return state

    def selection(self):
        state = self.screen()
        selected = state.get("selection") or {}
        heroes = selected.get("heroes")
        if (state["battle"]["active"] or ui.front(state) != "pveSelection" or not heroes
                or not selected.get("stage") or not selected.get("stamp")):
            raise Halt("prepare")
        if self.team is None:
            self.team = selected
            self.stage = selected["stage"]
            info = self.ask(pve.REQUEST_PVE_STAGES, [1], 15)
            stage = next((s for s in info.get("stages", []) if s.get("id") == self.stage), {})
            if (info.get("status") != "captured" or not stage.get("passed") or stage.get("keys")
                    or stage.get("lockedToday") or stage.get("autoClimb")
                    or stage.get("region") not in (*pve.CAMPAIGN, *pve.DUNGEONS)):
                raise Halt("prepare")
            if self.kind in REGIONS and stage["region"] != REGIONS[self.kind]:
                raise Halt("wrongStage")
            self.cost = number(stage.get("energy"), 1, 100)
            self.report("checking", stage=self.stage, cost=self.cost)
        elif selected != self.team:
            raise Halt("changed")
        if type(state.get("energy")) is not int or state["energy"] < 0:
            raise Halt("unavailable")
        return state

    def energy_action(self, action):
        self.log(f"score_energy event={self.event} stage={self.stage} action={action} "
                 f"remaining_gems={self.gems - self.state['spent']} remaining_inbox={self.inbox - self.state['bottles']}")
        result = self.ask(ui.REQUEST_UI_PRESS, [action, self.user, self.stage, self.team["stamp"],
                                                self.cost, PRICE + 1 if action == GEMS else 1])
        if result.get("status") != "pressed":
            self.log(f"score_energy_refused reason={result.get('reason')}")
            raise Halt("refillFailed")

    def offer(self):
        views = self.ask(ui.REQUEST_UI_PROBE, [ui.VIEW_LIST])
        if views.get("status") != "captured":
            raise Halt("unavailable")
        root = next((v["n"] + 1000 for v in views.get("views", [])
                     if v.get("enabled") and v.get("class") == OFFER), None)
        if root is None:
            return None
        context = self.ask(ui.REQUEST_UI_PROBE, [root, 1]).get("context") or {}
        values = context.get("values", {})
        if context.get("class") != OFFER or values.get("IconUrl") != "UI/Icons/Bmi/ResourceEnergyMax":
            raise Halt("refillFailed")
        return values

    def refill(self, before):
        can_claim = self.state["bottles"] < self.inbox
        can_buy = self.state["spent"] + PRICE <= self.gems and before.get("gems", -1) >= PRICE
        if not (can_claim or can_buy):
            return False
        self.score()
        self.energy_action(OPEN)
        for _ in range(10):
            self.wait(.4)
            offer = self.offer()
            if offer:
                break
        else:
            raise Halt("refillFailed")
        count = offer.get("InboxCount")
        if type(count) is not int or count < 0:
            raise Halt("refillFailed")
        if (count and not can_claim) or (not count and not can_buy):
            self.energy_action(CLOSE)
            return False
        self.score()
        self.energy_action(INBOX if count else GEMS)
        # Never repeat a charge on an ambiguous response, a confirmation dialog or balance lag.
        for _ in range(15):
            self.wait(1)
            after = self.screen()
            if after.get("energy", -1) < self.cost:
                continue
            if before.get("gems", -1) - after.get("gems", -1) != (0 if count else PRICE):
                raise Halt("refillFailed")
            self.report("checking", spent=self.state["spent"] + (0 if count else PRICE),
                        bottles=self.state["bottles"] + int(bool(count)))
            if self.offer() is not None:
                self.energy_action(CLOSE)
            return True
        raise Halt("refillFailed")

    def result(self):
        deadline = self.clock() + 600
        while self.clock() < deadline:
            self.wait(1.2)
            battle = self.screen(brief=True)["battle"]
            if battle["active"]:
                if battle.get("state") == ui.BATTLE_STARTED:
                    self.auto.keep_auto()
                continue
            state = self.screen()
            if ui.front(state) in ("campaignResult", "dungeonResult", "ascendResult"):
                return
        raise Halt("timeout")

    def next_selection(self):
        deadline = self.clock() + 25
        while self.clock() < deadline:
            state = self.screen()
            if ui.front(state) not in ("campaignResult", "dungeonResult", "ascendResult"):
                raise Halt("changed")
            if not state.get("pveResultBlocked"):
                break
            self.wait(.4)
        else:
            raise Halt("timeout")
        if self.ask(ui.REQUEST_UI_PRESS, [ui.PVE_RESTART, 1]).get("status") != "pressed":
            raise Halt("changed")
        for _ in range(40):
            self.wait(.4)
            if ui.front(self.screen()) == "pveSelection":
                return
        raise Halt("prepare")

    def play(self):
        self.score()
        while True:
            before = self.selection()
            if before["energy"] < self.cost:
                if not self.refill(before):
                    if not self.regen:
                        raise Halt("energy")
                    self.report("waiting")
                    while self.selection()["energy"] < self.cost:
                        self.wait(30)
                        self.score()
                continue
            old = self.score()
            answer = self.ask(pve.REQUEST_PVE_START, [self.stage, 1, 1, self.user, self.team["stamp"]])
            if answer.get("status") != "submitted":
                self.log(f"score_start_refused stage={self.stage} reason={answer.get('reason')}")
                raise Halt("changed" if answer.get("reason") in ("selection_changed", "other_stage") else "refused")
            self.report("fighting", battles=self.state["battles"] + 1)
            self.result()
            if self.event is not None:
                self.report("settling")
                for delay in (0, 1, 2, 3, 4, 5):
                    self.wait(delay)
                    if self.score() > old:
                        break
                else:
                    raise Halt("unchanged")
            if self.limit is not None and self.state["battles"] >= self.limit:
                raise Halt("limit")
            self.next_selection()

    def run(self):
        try:
            self.play()
        except Halt as error:
            self.report(str(error), running=False)
        except Exception as error:
            self.log(f"score_failed {type(error).__name__}: {error}")
            self.report("unavailable", running=False)
