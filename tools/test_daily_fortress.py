"""The Iron Twins' fortress keys in the background (daily_fortress): which stage each run takes, the
refill-keys option kept off, the multi-battle button never pressed without a key, results read or
counted from the keys."""
from __future__ import annotations

import random

import daily_rules
from daily_battles import FORTRESS_KEY, FORTRESS_KEYS, REQUEST_PVE_OPEN, REQUEST_PVE_STAGES, VIEW_DUNGEONS
from daily_fortress import OPENER, DailyFortress, choose_run
from daily_ui import (CLOSE, HOME, REQUEST_UI_POKE, REQUEST_UI_PRESS, REQUEST_UI_PROBE, REQUEST_UI_SET,
                      REQUEST_UI_STATE, SCREEN_KIND, VILLAGE_BATTLE, Navigator, class_hash)

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}
BATTLE = 60.0  # seconds of the fake clock a background battle takes
TICKETS = 6379  # the multi-battle window's most: its tickets, not the keys (live 2026-12-18)
CLASSES = {"pveSelection": "HeroesSelectionPveDialogContext", "raid": "MultiRunContext",
           "autoBattle": "AutoBattleSettingsOverlayContext",
           "backgroundRewards": "BackgroundBattleRewardListOverlayContext",
           "backgroundStatus": "BackgroundBattleStatusOverlayContext", "messageBox": "MessageBoxContext"}
RULE = daily_rules.default_iron_twins()
ENERGY = 20  # a fortress battle's energy besides its key (live 2026-12-18)
OFFER = "ResourceMultiRefillOverlayContext"
VIEWS = 999


def fortress(open_region=212, top=15):
    """The fortress's stages as the agent reads them (2026-12-17: four regions of 15, one open today,
    a key a battle)."""
    return [{"id": region * 10000 + 9000 + n, "region": region, "difficulty": 9, "number": n, "boss": n % 5 == 0,
             "passed": n <= top, "keys": 1, "energy": ENERGY, "lockedToday": region != open_region}
            for region in (211, 212, 213, 214) for n in range(1, 16)]


def test_the_highest_beaten_stage_of_the_region_open_today() -> None:
    stages = fortress(212, 15)
    assert choose_run(stages, 6, RULE, {})["id"] == 2129015
    assert choose_run(fortress(213, 9), 6, RULE, {})["id"] == 2139009
    assert choose_run(stages, 0, RULE, {}) is None
    assert choose_run(fortress(212, 0), 6, RULE, {}) is None


def test_a_lost_stage_is_played_again_as_the_retries_allow_then_the_next_one_down() -> None:
    stages = fortress(212, 15)
    assert choose_run(stages, 6, RULE, {2129015: 1})["number"] == 15
    assert choose_run(stages, 6, RULE, {2129015: 2})["number"] == 14
    assert choose_run(stages, 6, {**RULE, "retries": -1}, {2129015: 9})["number"] == 15


def test_the_rule_is_on_by_default_with_super_raid_x2() -> None:
    rules = daily_rules.normalize({})
    assert rules["ironTwins"] == {"enabled": True, "superRaid": "x2", "retries": 1}
    assert daily_rules.normalize({"ironTwins": {"enabled": False}})["ironTwins"]["enabled"] is False


class Fortress:
    """A fake game: the fortress stage's team selection opened by the game's jump from the village,
    Super Raid (x2, the fortress's most, live 2026-12-18), the multi-battle window with its refill-keys option, background runs that take
    the fake clock's time (a run stops at a lost battle; a won battle costs a key times the multiplier)
    and the battle menu's marker for the run."""

    def __init__(self, keys, *, wins=lambda run, battle: True, raid=True, refill=True, quest=None, held=None,
                 energy=10_000, energy_read=0):
        self.keys, self.stages = keys, fortress()
        # energy_read: more than the game holds in the stage read (a read the game moved on from)
        self.energy, self.energy_read, self.offer = energy, energy_read, False
        self.wins, self.raid, self.refill = wins, raid, refill
        self.quest = None if quest is None else {"questId": 9, "prototypeId": FORTRESS_KEYS, "name": "keys",
                                                 "done": quest[0], "required": quest[1], "status": "open",
                                                 "plan": "battle"}
        self.stack, self.shown, self.now = ["village"], {0: 0.0}, 0.0
        self.selection, self.count = None, 1
        self.runs = []  # dicts: stage, multiplier, total, at, results (None while running), seen
        if held is not None:  # a run of another mode holding the slot (over: True, its results waiting)
            self.runs.append({"stage": {"id": 1, "number": 1}, "multiplier": 1, "total": 1, "at": -1000.0,
                              "results": {"started": 1, "won": 1, "scheduled": 1, "gems": 0} if held else None,
                              "seen": False, "other": True})
        self.started, self.pokes, self.ticks, self.claims = [], [], [], []
        self.last_results = None

    def held(self):
        return next((run for run in self.runs if not run["seen"]), None)

    def sleep(self, seconds):
        self.now += seconds
        self.advance()

    def clock(self):
        return self.now

    def advance(self):
        for run in self.runs:
            if run["results"] is not None or run.get("other"):
                continue
            total, played, won = min(run["total"], run["paid"]), 0, 0
            for battle in range(total):
                if self.now < run["at"] + (battle + 1) * BATTLE:
                    break
                played += 1
                if not self.wins(len(self.started) - 1, battle):
                    break
                won += 1
            run["current"] = min(total, played + 1)
            if played < total and (played == 0 or won == played):
                continue
            used = won * run["multiplier"]
            self.keys -= used
            self.energy -= played * ENERGY * run["multiplier"]
            if self.quest:
                self.quest["done"] = min(self.quest["required"], self.quest["done"] + used)
                if self.quest["done"] >= self.quest["required"]:
                    self.quest["status"] = "claimable"
            run["results"] = {"started": played, "scheduled": run["total"], "won": won, "fortressKeys": used,
                              "gems": 0, "energy": played * ENERGY * run["multiplier"], "silverKeys": 0, "goldKeys": 0, "cryptKeys": 0}

    def read_board(self):
        return {"status": "captured", "daily": [dict(self.quest)] if self.quest else [], "advanced": []}

    def push(self, name):
        self.stack.append(name)
        self.shown[len(self.stack) - 1] = self.now

    def top(self):
        return self.stack[-1]

    def multiplier(self):
        return 2 if self.raid else 1

    def most(self):
        return self.keys // self.multiplier()

    def marker(self):
        held = self.held()
        if held is None:
            return [0, 0, 0, 0]
        return [1, 1 if held["results"] is None else 0, held.get("current", 1), held["total"]]

    def state(self):
        self.advance()
        screens = {name: int((self.now - self.shown[index]) * 1000) for index, name in enumerate(self.stack)}
        if "village" in screens:
            screens["villageMain"] = screens["village"]
        answer = {"status": "captured", "screens": screens}
        if "battleMenu" in screens:
            answer["backgroundCounters"] = {"campaign": [0, 0, 0, 0], "dungeon": self.marker(),
                                            "factionWars": [0, 0, 0, 0], "tower": [0, 0, 0, 0]}
        if "autoBattle" in screens:
            answer["autoBattle"] = {"stage": self.selection["id"], "count": self.count, "min": 1, "max": TICKETS,
                                    "buyEnergy": False, "buyKeys": self.refill, "background": True,
                                    "backgroundUnlocked": True, "multiplier": self.multiplier()}
        if "backgroundRewards" in screens:
            answer["backgroundRewards"] = self.last_results
        if "backgroundStatus" in screens:
            held = self.held()
            answer["backgroundStatus"] = {"stopped": False, "results": bool(held and held["results"] is not None),
                                          "current": 1, "total": 1}
        return answer

    def context(self, screen, path):
        if screen == "pveSelection":
            if not path:
                return {"class": CLASSES[screen], "commands": ["Close", "StartBattle", OPENER],
                        "values": {"StageId": self.selection["id"]},
                        "children": [{"i": 9, "name": "AutoBattle"}, {"i": 10, "name": "MultiRun"}]}
            if path == [10]:
                return {"class": CLASSES["raid"], "commands": ["OnInfoClick", "OnToggle"],
                        "values": {"Active": True, "Enabled": self.raid, "Locked": False, "Multiplier": 2}}
        if screen == "autoBattle" and not path:
            return {"class": CLASSES[screen], "commands": ["Close", "OnStartBackgroundBattleClick", "OnIncreaseTicketsClick",
                                                           "OnDecreaseTicketsClick", "OnMaxTicketsCountClick"],
                    "values": {"TicketsCount": self.count, "MinTicketsCount": 1, "MaxTicketsCount": TICKETS,
                               "AutoBuyEnergy": False, "AutoBuyFortressKeys": self.refill}, "children": []}
        if screen in ("backgroundRewards", "messageBox") and not path:
            return {"class": CLASSES[screen], "commands": ["Close"], "values": {}, "children": []}
        if screen == "backgroundStatus" and not path:
            return {"class": CLASSES[screen],
                    "commands": ["Close", "EndCurrentBattleClick", "StopBackgroundRunsClick", "ResultClick"],
                    "values": {}, "children": []}
        return None

    def act(self, screen, path, command):
        self.pokes.append((screen, tuple(path), command))
        if command == "Close":
            self.stack.pop()
        elif command == "OnToggle":
            self.raid = not self.raid
        elif command == OPENER:
            # Without a key, held slot or not: what the game shows then is not known (the Doom Tower's
            # button at no key showed a box that would not close, 2026-12-13).
            assert self.keys >= 1, "the multi-battle button pressed without a key (its box may not close)"
            if self.held():  # the slot is held: the background panel in place of the window
                self.push("backgroundStatus")
                return
            if self.most() < 1:  # "剩余0次": the window does not open
                return
            if self.energy < ENERGY * self.multiplier():  # the game's energy offer, not a tracked screen
                self.offer = True
                return
            self.count = TICKETS  # the window opens at its most
            self.push("autoBattle")
        elif screen == "backgroundStatus" and command == "ResultClick":
            held = self.held()
            assert held and held["results"] is not None, "results asked for while none were shown"
            held["seen"] = True
            self.last_results = held["results"]
            self.stack.pop()
            self.push("backgroundRewards")
        elif screen == "backgroundStatus" and command in ("EndCurrentBattleClick", "StopBackgroundRunsClick"):
            raise AssertionError(f"a running background battle was ended: {command}")
        elif command == "OnMaxTicketsCountClick":
            self.count = TICKETS
        elif command == "OnDecreaseTicketsClick":
            self.count = max(1, self.count - 1)
        elif command == "OnStartBackgroundBattleClick":
            assert not self.refill, "started with the refill-keys option on"
            assert self.count * self.multiplier() <= self.keys, "started with more battles than the keys pay"
            self.stack.pop()
            self.stack.pop()
            self.started.append((self.selection["id"], self.multiplier(), self.count))
            self.runs.append({"stage": self.selection, "multiplier": self.multiplier(), "total": self.count,
                              "paid": self.energy // (ENERGY * self.multiplier()),
                              "at": self.now, "results": None, "seen": False})
        else:
            raise AssertionError(f"unexpected {screen}.{command}")

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_PVE_STAGES:
            self.advance()
            return {"status": "captured", "stages": [dict(s) for s in self.stages],
                    "keys": {FORTRESS_KEY: self.keys, "501": 4}, "energy": self.energy + self.energy_read}
        if kind == REQUEST_PVE_OPEN:
            assert ids[1] == VIEW_DUNGEONS
            if self.top() != "village":
                return {"status": "rejected", "reason": "not_in_village"}
            self.selection = next(s for s in self.stages if s["id"] == ids[0])
            assert not self.selection["lockedToday"], "a region closed today"
            self.push("pveSelection")
            return {"status": "opened"}
        if kind == REQUEST_UI_STATE:
            return self.state()
        if kind == REQUEST_UI_PRESS:
            action, argument = ids[0], ids[1] - 1
            if action == VILLAGE_BATTLE and self.top() == "village":
                self.push("battleMenu")
            elif action == HOME:
                assert not {"backgroundStatus", "backgroundRewards", "autoBattle"} & set(self.stack), \
                    f"a jump home over a multi-battle overlay: {self.stack}"
                self.stack = ["village"]
            elif action == CLOSE and KIND_NAME[argument] == self.top():
                self.stack.pop()
            else:
                return {"status": "rejected", "reason": "unexpected"}
            return {"status": "pressed"}
        if kind == REQUEST_UI_PROBE and ids == [VIEWS]:
            return {"status": "captured", "views": [{"n": 0, "class": OFFER}] if self.offer else []}
        if ids[0] >= 1000:  # a view found by its class: the offer
            assert self.offer and ids[0] == 1000, ids
            context = {"class": OFFER, "commands": ["Close", "OnInboxClick", "OnOfferClick"],
                       "values": {"Header": "能量"}, "children": []}
            if kind == REQUEST_UI_PROBE:
                return {"status": "captured", "context": context}
            assert kind == REQUEST_UI_POKE and context["commands"][ids[1] - 1] == "Close", "the offer taken"
            self.offer = False
            self.pokes.append((OFFER, (), "Close"))
            return {"status": "pressed"}
        screen = KIND_NAME[ids[0] - 1]
        if screen not in self.state()["screens"]:
            return {"status": "rejected", "reason": f"not_on_{screen}"}
        if kind == REQUEST_UI_PROBE:
            context = self.context(screen, [value - 1 for value in ids[2:]])
            return {"status": "captured", "context": context} if context else {"status": "rejected", "reason": "bad_path"}
        if kind == REQUEST_UI_POKE:
            path = [value - 1 for value in ids[2:-1]]
            context = self.context(screen, path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            self.act(screen, path, context["commands"][ids[1] - 1])
            return {"status": "pressed"}
        if kind == REQUEST_UI_SET:
            context = self.context(screen, [value - 1 for value in ids[2:-2]])
            assert ids[-1] == class_hash(context["class"]), "class hash"
            name, on = list(context["values"])[ids[1] - 1], ids[-2] == 2
            if name == "TicketsCount":  # agent 2026121801: the count plus one, within the window's bounds
                assert 1 <= ids[-2] - 1 <= TICKETS, ids
                self.count = ids[-2] - 1
                self.ticks.append((screen, name, self.count))
                return {"status": "set", "now": self.count}
            self.ticks.append((screen, name, on))
            if name == "AutoBuyFortressKeys":
                self.refill = on
            return {"status": "set", "now": on}
        raise AssertionError(kind)


def play(game, rules=None, meanwhile=None):
    lines = []
    nav = Navigator(game.ask, log=lines.append, sleep=game.sleep, clock=game.clock, rng=random.Random(5))

    def claim(step):
        game.claims.append(step.get("questId"))
        return True

    fortress_run = DailyFortress(game.ask, game.read_board, rules or {}, nav=nav, log=lines.append,
                                 on_done=claim, sleep=game.sleep, clock=game.clock)
    steps = fortress_run.start()
    if meanwhile:
        meanwhile(fortress_run)
    steps += fortress_run.finish()
    return steps, lines, fortress_run


def test_six_keys_at_super_raid_x2_three_battles_counted_from_the_keys() -> None:
    """Every key spent: no key left, so the multi-battle button is not pressed for the results (they
    are counted from the keys, every battle won); the refill-keys option is turned off first."""
    game = Fortress(6, quest=(0, 6))
    steps, lines, _ = play(game)
    assert game.started == [(2129015, 2, 3)]
    assert ("autoBattle", "AutoBuyFortressKeys", False) in game.ticks
    # The window opens at its tickets (6379), not the keys: the count is set, never thousands of minuses.
    assert ("autoBattle", "TicketsCount", 3) in game.ticks
    assert not any(command == "OnDecreaseTicketsClick" for _s, _p, command in game.pokes)
    assert game.keys == 0
    last = steps[-1]
    assert (last["step"], last["status"], last["battles"], last["won"], last["keys"]) == ("ironTwins", "done", 3, 3, 6)
    assert any(line.startswith("daily_fortress_results_counted used=6 battles=3") for line in lines)
    assert any(line.startswith("daily_fortress_marker tile=dungeon") for line in lines)
    assert game.claims == [9]


def test_a_key_left_after_the_super_raid_goes_on_a_single_battle() -> None:
    """7 keys at x2: 3 battles, then 1 key: the results read from the panel, Super Raid off, 1 more."""
    game = Fortress(7)
    steps, lines, _ = play(game)
    assert game.started == [(2129015, 2, 3), (2129015, 1, 1)]
    assert ("backgroundStatus", (), "ResultClick") in game.pokes
    last = steps[-1]
    assert (last["status"], last["battles"], last["won"], last["keys"]) == ("done", 4, 4, 7)
    assert game.keys == 0


def test_a_lost_battle_is_read_from_the_panel_and_the_stage_played_again() -> None:
    """The second battle lost: the run stops, its key kept; the results read, the stage once more."""
    game = Fortress(6, wins=lambda run, battle: not (run == 0 and battle == 1))
    steps, _lines, fortress_run = play(game)
    assert game.started[0] == (2129015, 2, 3)
    assert game.started[1] == (2129015, 2, 2)
    last = steps[-1]
    assert (last["status"], last["battles"], last["won"], last["keys"]) == ("done", 4, 3, 6)
    assert fortress_run.lost == {2129015: 1}


def test_super_raid_off_plays_every_key_one_by_one() -> None:
    game = Fortress(6)
    steps, _lines, _ = play(game, rules={"ironTwins": {"superRaid": "off"}})
    assert game.started == [(2129015, 1, 6)]
    assert steps[-1]["keys"] == 6 and steps[-1]["battles"] == 6


def test_no_key_and_the_rule_off_start_nothing() -> None:
    game = Fortress(0)
    steps, _lines, _ = play(game)
    assert (steps[0]["status"], steps[0]["reason"]) == ("skipped", "no_fortress_keys")
    assert game.started == [] and not any(command == OPENER for _s, _p, command in game.pokes)
    game = Fortress(6)
    steps, _lines, _ = play(game, rules={"ironTwins": {"enabled": False}})
    assert steps == [] and game.started == []


def test_an_earlier_runs_results_are_read_first_then_the_fortress_starts() -> None:
    """A finished run of another mode held the slot (its results not opened): the panel's own results
    button, then the fortress's run."""
    game = Fortress(6, held=True)
    steps, lines, _ = play(game)
    assert game.started == [(2129015, 2, 3)]
    assert steps[-1]["keys"] == 6
    assert any(line.startswith("daily_fortress_results started=1") for line in lines)


def test_a_run_still_going_elsewhere_is_left_alone() -> None:
    game = Fortress(6, held=False)
    steps, _lines, _ = play(game)
    assert (steps[0]["status"], steps[0]["reason"]) == ("skipped", "background_busy")
    assert game.started == []
    assert not any(command in ("EndCurrentBattleClick", "StopBackgroundRunsClick") for _s, _p, command in game.pokes)


def test_other_work_goes_on_while_the_run_is_going() -> None:
    """start() returns while the battles run in the background; finish() waits them out."""
    def meanwhile(fortress_run):
        assert fortress_run.running()
        assert game.held() is not None and game.held()["results"] is None

    game = Fortress(6)
    steps, _lines, fortress_run = play(game, meanwhile=meanwhile)
    assert steps[0]["status"] == "running" and steps[-1]["status"] == "done"
    assert not fortress_run.running()


def test_fortress_wait_enters_menu_once_and_does_not_pull_player_from_tavern():
    game = Fortress(6)
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    job = DailyFortress(game.ask, game.read_board, nav=nav, sleep=game.sleep, clock=game.clock)
    job.start()
    trace = []
    def read(kind, ids, timeout):
        if game.top() == "tavern":
            assert kind == REQUEST_UI_STATE
            trace.append(game.now)
            if len(trace) == 3:
                game.stack.pop()
        return game.ask(kind, ids, timeout)
    nav.ask = read
    def pause(seconds):
        game.sleep(seconds)
        if not trace:
            game.push("tavern")
    job.sleep = pause
    assert job.wait() and len(trace) == 3


def test_energy_short_of_one_battle_stops_before_the_button() -> None:
    """A battle costs 20 energy besides its key: without it the button is not pressed (the game would
    show its energy offer); the line says energy, and another pass comes once it refilled."""
    game = Fortress(6, energy=10)
    steps, lines, _ = play(game)
    assert game.started == [] and not any(command == OPENER for _s, _p, command in game.pokes)
    assert (steps[-1]["status"], steps[-1]["reason"]) == ("failed", "not_enough_energy")
    assert any(line.startswith("daily_fortress_energy_short") for line in lines)


def test_the_energy_pays_fewer_battles_than_the_keys() -> None:
    """30 energy, 6 keys: Super Raid x2 (40 energy) not paid, one battle at x1; then the energy is
    short and the run says so (live 2026-12-18: the game stopped a run when its energy ran out)."""
    game = Fortress(6, energy=30)
    steps, _lines, _ = play(game)
    assert game.started == [(2129015, 1, 1)]
    assert (game.keys, game.energy) == (5, 10)
    last = steps[-1]
    assert (last["status"], last["reason"], last["battles"], last["won"], last["keys"]) == \
        ("failed", "not_enough_energy", 1, 1, 1)


def test_the_games_energy_offer_is_closed_never_taken() -> None:
    """The read said enough energy, the game did not: its offer showed in place of the window, it is
    closed with its own Close and the run ends on energy."""
    game = Fortress(6, energy=10, energy_read=100)
    steps, lines, _ = play(game)
    assert game.started == [] and not game.offer
    assert (OFFER, (), "Close") in game.pokes
    assert (steps[-1]["status"], steps[-1]["reason"]) == ("failed", "not_enough_energy")
    assert any(line.startswith("daily_fortress_refill_offer header=能量") for line in lines)


def test_super_raid_is_x2_at_most_but_in_faction_wars_and_one_difficulty_choice() -> None:
    """The settings tidy of 2026-12-18 ("超级突袭一般只有两倍，只有阵营之战有三倍"; "选困难就默认这个操作"):
    rules saved before keep what they meant."""
    old = daily_rules.normalize({"battles": {"superRaid": "x3"}, "ironTwins": {"superRaid": "max"},
                                 "factionWars": {"superRaid": "max", "difficulty": "auto"},
                                 "doomTower": {"superRaid": "max", "difficulty": "auto"}})
    assert old["battles"]["superRaid"] == "x2" and old["ironTwins"]["superRaid"] == "x2"
    assert old["factionWars"]["superRaid"] == "x3" and old["doomTower"]["superRaid"] == "x2"
    assert old["factionWars"]["difficulty"] == "hard" and old["doomTower"]["difficulty"] == "hard"
    kept = daily_rules.normalize({"factionWars": {"superRaid": "x2", "difficulty": "normal"}, "battles": {"superRaid": "off"}})
    assert kept["factionWars"]["superRaid"] == "x2" and kept["factionWars"]["difficulty"] == "normal"
    assert kept["battles"]["superRaid"] == "off"
    assert daily_rules.defaults()["factionWars"]["superRaid"] == "x3"
