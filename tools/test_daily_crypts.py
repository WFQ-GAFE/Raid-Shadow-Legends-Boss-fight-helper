"""Faction Wars' crypt keys in the background (daily_crypts): which stage each run takes, as the steps
went on a live account (test account B, 2026-12-14)."""
from __future__ import annotations

import random

import daily_rules
from daily_battles import FW_BOSSES, REQUEST_PVE_STAGES
from daily_crypts import RESULTS, RUNNING, DailyCrypts, choose_run, cost
from daily_ui import (CLOSE, DIFFICULTY, FW_REGION, HOME, MENU_FACTION_WARS, REQUEST_UI_POKE, REQUEST_UI_PRESS,
                      REQUEST_UI_PROBE, REQUEST_UI_STATE, SCREEN_KIND, VILLAGE_BATTLE, Navigator, class_hash)


def fw(stage_id, region, number, *, hard=False, boss=False, passed=True, keys=0):
    """A crypt stage as the agent reads it (Normal crypt stages carry difficulty 9, Hard ones 2)."""
    return {"id": stage_id, "region": region, "difficulty": 2 if hard else 9, "number": number, "boss": boss,
            "passed": passed, "keys": keys}


def price(number):
    """The crypt list's price by stage number (live 2026-12-14): 1-3 one key, 4-9 two, 10-13 three, 14-21 four."""
    return 1 if number <= 3 else 2 if number <= 9 else 3 if number <= 13 else 4


def crypt(region, top, *, hard_top=0):
    stages = [fw(region * 10000 + 9000 + n, region, n, boss=n in (7, 14, 21), passed=n <= top, keys=price(n))
              for n in range(1, 22)]
    stages += [fw(region * 10000 + 2000 + n, region, n, hard=True, boss=n in (7, 14, 21), passed=n <= hard_top,
                  keys=price(n)) for n in range(1, 22)]
    return stages


RULE = daily_rules.default_faction_wars()


def test_the_highest_beaten_stage_of_the_crypt_with_most_keys() -> None:
    stages = crypt(513, 16) + crypt(501, 20)
    chosen = choose_run(stages, {"513": 18, "501": 6}, [501, 513], RULE, {})
    assert (chosen["region"], chosen["number"], cost(chosen)) == (513, 16, 4)
    # Hard over Normal (auto), then the number.
    stages = crypt(501, 21, hard_top=5)
    assert choose_run(stages, {"501": 18}, [501], RULE, {})["id"] == 5012005
    assert choose_run(stages, {"501": 18}, [501], {**RULE, "difficulty": "normal"}, {})["id"] == 5019021


def test_the_keys_left_go_on_the_highest_stage_they_pay() -> None:
    """Every key spent: 2 keys left in a crypt whose top stage takes 4 go on stage 9 (2 a battle), 1 on stage 3."""
    stages = crypt(513, 16)
    assert choose_run(stages, {"513": 2}, [513], RULE, {})["number"] == 9
    assert choose_run(stages, {"513": 1}, [513], RULE, {})["number"] == 3
    assert choose_run(stages, {"513": 0}, [513], RULE, {}) is None


def test_only_crypts_open_today_and_beaten_stages() -> None:
    stages = crypt(513, 16) + crypt(502, 21)
    assert choose_run(stages, {"513": 4, "502": 30}, [513], RULE, {})["region"] == 513
    assert choose_run(crypt(513, 0), {"513": 18}, [513], RULE, {}) is None


def test_a_lost_stage_is_played_again_as_the_retries_allow_then_the_next_one_down() -> None:
    stages = crypt(513, 16)
    rule = {**RULE, "retries": 1}
    assert choose_run(stages, {"513": 18}, [513], rule, {5139016: 1})["number"] == 16
    assert choose_run(stages, {"513": 18}, [513], rule, {5139016: 2})["number"] == 15
    # No limit (-1): the same stage again, until it is won or the run is stopped (the user,
    # 2026-12-15).
    assert choose_run(stages, {"513": 18}, [513], {**RULE, "retries": -1}, {5139016: 9})["number"] == 16


def test_the_boss_quest_goes_first_on_the_strongest_boss_beaten() -> None:
    stages = crypt(513, 16) + crypt(501, 20, hard_top=7)
    chosen = choose_run(stages, {"513": 18, "501": 6}, [501, 513], RULE, {}, boss=True)
    assert (chosen["region"], chosen["id"], chosen["boss"]) == (501, 5012007, True)  # Hard before Normal
    # The same boss in two crypts: the one with more keys.
    chosen = choose_run(crypt(513, 16) + crypt(501, 20), {"513": 18, "501": 6}, [501, 513], RULE, {}, boss=True)
    assert (chosen["region"], chosen["number"]) == (513, 14)
    # No boss the keys pay: the usual stage.
    assert choose_run(crypt(513, 6), {"513": 18}, [513], RULE, {}, boss=True)["number"] == 6


def test_the_rule_keeps_all_keys_on_by_default() -> None:
    assert daily_rules.normalize({})["factionWars"]["allKeys"] is True
    assert daily_rules.normalize({"factionWars": {"allKeys": False}})["factionWars"]["allKeys"] is False


KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}
BATTLE = 60.0  # seconds of the fake clock a background battle takes
CLASSES = {"fwStages": "FractionWarsDialogContext", "fwSelection": "HeroesSelectionFractionWarsDialogContext",
           "autoBattle": "AutoBattleSettingsOverlayContext", "backgroundRewards": "BackgroundBattleRewardListOverlayContext",
           "item": "FactionWarsStageContext", "raid": "MultiRunContext",
           "backgroundStatus": "BackgroundBattleStatusOverlayContext"}


class Crypts:
    """A fake game with Faction Wars as it went live (test account B, 2026-12-14): the crypt's stage list
    with each stage's price and background run, the team selection with Super Raid, the multi-battle
    window and background runs that take the fake clock's time (a run stops at a lost battle; a won
    battle costs its price times the multiplier)."""

    def __init__(self, crypts, *, open_crypts=None, wins=lambda run, battle: True, raid=False, boss_quest=None):
        self.keys = {str(region): keys for region, (keys, _top) in crypts.items()}
        self.stages = [s for region, (_keys, top) in crypts.items() for s in crypt(region, top)]
        self.open = open_crypts if open_crypts is not None else list(crypts)
        self.wins, self.raid = wins, raid
        self.boss_quest = None if boss_quest is None else {"questId": 7, "prototypeId": FW_BOSSES, "name": "bosses",
                                                           "done": boss_quest[0], "required": boss_quest[1],
                                                           "status": "open", "plan": "battle"}
        self.stack, self.shown, self.now = ["village"], {0: 0.0}, 0.0
        self.region, self.difficulty, self.selection, self.count = 0, 1, None, 1
        self.runs = []  # dicts: stage, multiplier, total, started at, results (None while running), seen
        self.started, self.pokes = [], []

    def earlier(self, region, number, battles):
        """A run started before (e.g. by a start that was stopped), its results not opened yet."""
        stage = next(s for s in self.stages if s["region"] == region and s["number"] == number and s["difficulty"] == 9)
        self.runs.append({"stage": stage, "multiplier": 1, "total": battles, "at": self.now - 1000 * BATTLE,
                          "results": None, "seen": False})

    def held(self):
        """The run holding the background slot (running, or over with its results not opened)."""
        return next((run for run in self.runs if not run["seen"]), None)

    def sleep(self, seconds):
        self.now += seconds
        self.advance()

    def clock(self):
        return self.now

    def advance(self):
        for run in self.runs:
            if run["results"] is not None:
                continue
            stage, total = run["stage"], run["total"]
            played = won = 0
            for battle in range(total):
                if self.now < run["at"] + (battle + 1) * BATTLE:
                    break
                played += 1
                if not self.wins(len(self.started), battle):
                    break
                won += 1
            run["current"] = min(total, played + 1)
            if played < total and (played == 0 or won == played):
                continue
            used = won * price(stage["number"]) * run["multiplier"]
            self.keys[str(stage["region"])] -= used
            if self.boss_quest and stage["boss"]:
                self.boss_quest["done"] = min(self.boss_quest["required"], self.boss_quest["done"] + won)
            run["results"] = {"started": played, "scheduled": total, "won": won, "cryptKeys": used, "gems": 0,
                              "energy": 0, "silverKeys": 0, "goldKeys": 0}

    def read_board(self):
        return {"status": "captured", "daily": [], "advanced": [dict(self.boss_quest)] if self.boss_quest else []}

    def push(self, name):
        self.stack.append(name)
        self.shown[len(self.stack) - 1] = self.now

    def top(self):
        return self.stack[-1]

    def listed(self):
        diff = 2 if self.difficulty == 2 else 9
        return [s for s in self.stages if s["region"] == self.region and s["difficulty"] == diff]

    def run_of(self, stage_id):
        return next((run for run in reversed(self.runs) if run["stage"]["id"] == stage_id and not run["seen"]), None)

    def state(self):
        self.advance()
        screens = {name: int((self.now - self.shown[index]) * 1000) for index, name in enumerate(self.stack)}
        if "village" in screens:
            screens["villageMain"] = screens["village"]
        if "fwMap" in screens:
            screens["fwHud"] = screens["fwMap"]
        answer = {"status": "captured", "screens": screens, "fwDifficulty": self.difficulty}
        if self.top() == "fwStages":
            answer["stages"] = [s["id"] for s in self.listed()]
        if "autoBattle" in screens:
            answer["autoBattle"] = {"stage": self.selection["id"], "count": self.count, "min": 1, "max": self.most(),
                                    "buyEnergy": False, "buyKeys": False, "background": True,
                                    "backgroundUnlocked": True, "multiplier": self.multiplier()}
        if "backgroundRewards" in screens:
            answer["backgroundRewards"] = self.last_results
        if "backgroundStatus" in screens:
            held = self.held()
            answer["backgroundStatus"] = {"stopped": False, "results": bool(held and held["results"] is not None),
                                          "current": 1, "total": 1}
        return answer

    def multiplier(self):
        return 2 if self.raid else 1

    def most(self):
        return self.keys[str(self.selection["region"])] // (price(self.selection["number"]) * self.multiplier())

    def item(self, stage):
        run = self.run_of(stage["id"])
        button = 0 if run is None else RUNNING if run["results"] is None else RESULTS
        return {"class": CLASSES["item"], "commands": ["OnClick"],
                "values": {"Id": stage["id"], "ButtonState": button},
                # As the game (2026-12-15 live): the Super Raid's price when the keys pay it, else
                # the single price (test account A 18 keys at x3 listed 18; test account C 6 keys at x2 listed 4).
                "children": [{"i": 0, "name": "Price", "context": {"values": {"FactionWarsKeys": (
                                 price(stage["number"]) * self.multiplier()
                                 if self.keys[str(stage["region"])] >= price(stage["number"]) * self.multiplier()
                                 else price(stage["number"]))}}},
                             {"i": 5, "name": "BackgroundBattle", "context": {"values": {
                                 "CurrentBattle": run.get("current", 1) if run else 1,
                                 "TotalBackgroundBattles": run["total"] if run else 0}}}]}

    def context(self, screen, path):
        if screen == "fwStages":
            if not path:
                return {"class": CLASSES[screen], "commands": ["Close"], "values": {},
                        "children": [{"i": 3, "name": "Stages", "count": len(self.listed())}]}
            if len(path) == 2 and path[0] == 3 and path[1] < len(self.listed()):
                return self.item(self.listed()[path[1]])
        if screen == "fwSelection":
            if not path:
                return {"class": CLASSES[screen], "commands": ["Close", "StartBattle", "OpenAutoBattle"],
                        "values": {"RegionTypeId": self.selection["region"]},
                        "children": [{"i": 9, "name": "AutoBattle"}, {"i": 10, "name": "MultiRun"}]}
            if path == [10]:
                return {"class": CLASSES["raid"], "commands": ["OnInfoClick", "OnToggle"],
                        "values": {"Active": True, "Enabled": self.raid, "Locked": False, "Multiplier": 2}}
        if screen == "autoBattle" and not path:
            return {"class": CLASSES[screen], "commands": ["Close", "OnStartBackgroundBattleClick", "OnIncreaseTicketsClick",
                                                           "OnDecreaseTicketsClick", "OnMaxTicketsCountClick"],
                    "values": {}, "children": []}
        if screen == "backgroundRewards" and not path:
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
        elif screen == "fwStages" and command == "OnClick":
            stage = self.listed()[path[1]]
            run = self.run_of(stage["id"])
            if run is not None and run["results"] is not None:  # finished: its results
                run["seen"] = True
                self.last_results = run["results"]
                self.push("backgroundRewards")
            else:
                assert run is None, "a click on a running stage"
                self.selection = stage
                self.push("fwSelection")
        elif command == "OnToggle":
            self.raid = not self.raid
        elif command == "OpenAutoBattle":
            if self.held():  # the slot is held: the background panel in place of the window (live)
                self.push("backgroundStatus")
                return
            if self.most() < 1:  # "多次战斗【剩余0次】": the window does not open (live)
                return
            self.count = min(1, self.most())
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
            self.count = self.most()
        elif command == "OnDecreaseTicketsClick":
            self.count = max(1, self.count - 1)
        elif command == "OnStartBackgroundBattleClick":
            self.stack.pop()
            self.stack.pop()
            self.started.append((self.selection["id"], self.multiplier(), self.count))
            self.runs.append({"stage": self.selection, "multiplier": self.multiplier(), "total": self.count,
                              "at": self.now, "results": None, "seen": False})
        else:
            raise AssertionError(f"unexpected {screen}.{command}")

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_PVE_STAGES:
            self.advance()  # a finished run's keys are paid when it ends
            return {"status": "captured", "stages": [dict(s) for s in self.stages], "keys": dict(self.keys),
                    "openCrypts": list(self.open)}
        if kind == REQUEST_UI_STATE:
            return self.state()
        if kind == REQUEST_UI_PRESS:
            action, argument = ids[0], ids[1] - 1
            if action == VILLAGE_BATTLE and self.top() == "village":
                self.push("battleMenu")
            elif action == MENU_FACTION_WARS and self.top() == "battleMenu":
                self.push("fwMap")
            elif action == DIFFICULTY and self.top() == "fwMap":
                self.difficulty = argument
            elif action == FW_REGION and self.top() == "fwMap":
                self.region = argument
                self.push("fwStages")
            elif action == HOME:
                assert not {"backgroundStatus", "backgroundRewards", "autoBattle"} & set(self.stack), \
                    f"a jump home over a multi-battle overlay: {self.stack}"
                self.stack = ["village"]
            elif action == CLOSE and KIND_NAME[argument] in (self.top(), "fwHud"):
                self.stack.pop()
            else:
                return {"status": "rejected", "reason": "unexpected"}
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
        raise AssertionError(kind)


def play(game, rules=None, meanwhile=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    log, claims = [], []
    crypts = DailyCrypts(game.ask, game.read_board, rules, nav=nav, sleep=game.sleep, clock=game.clock,
                         log=log.append, on_done=lambda step: claims.append(step) or True)
    steps = crypts.start()
    if meanwhile:
        meanwhile()
    steps += crypts.finish()
    return steps, log, claims


def test_every_key_of_every_open_crypt_goes_in_the_background() -> None:
    """513: 18 keys on stage 16 (4 a battle) at x2: 2 battles (16 keys); 501: 6 keys on stage 20, x1 (8
    would be needed at x2); then the 2 keys left in each go on stage 9 (2 a battle). The closed crypt's
    keys stay."""
    game = Crypts({513: (18, 16), 501: (6, 20), 502: (30, 21)}, open_crypts=[513, 501])
    steps, log, _ = play(game)
    assert game.started[:2] == [(5139016, 2, 2), (5019020, 1, 1)]
    assert sorted(game.started[2:]) == [(5019009, 1, 1), (5139009, 1, 1)]
    assert game.keys == {"513": 0, "501": 0, "502": 30}
    final = steps[-1]
    assert (final["status"], final["battles"], final["won"], final["keys"]) == ("done", 5, 5, 24)
    assert steps[0]["status"] == "running" and "reason" not in final
    # Each run's results opened from its stage and closed.
    assert game.pokes.count(("backgroundRewards", (), "Close")) == 4
    assert any(line.startswith("daily_crypts_start stage=5139016 battles=2 multiplier=2 keys=18 price=4")
               for line in log)


def test_the_first_run_leaves_the_game_free_until_finish() -> None:
    game = Crypts({513: (8, 16)})
    seen = {}

    def meanwhile():  # other work while the battles run: the run is still going
        seen["running"] = game.runs[0]["results"] is None
        game.stack = ["village", "battleMenu"]

    steps, _, _ = play(game, meanwhile=meanwhile)
    assert seen["running"] and game.keys == {"513": 0} and steps[-1]["status"] == "done"


def test_crypt_polling_leaves_market_alone_and_collects_after_return():
    game = Crypts({506: (18, 13)})
    log, reports = [], []
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5), log=log.append)
    crypts = DailyCrypts(game.ask, game.read_board, nav=nav, report=reports.append,
                         sleep=game.sleep, clock=game.clock)
    crypts.start()
    original = list(game.stack)
    trace = []
    def read(kind, ids, timeout):
        if game.top() == "market":
            assert kind == REQUEST_UI_STATE, "navigated away from player's market"
            trace.append(game.now)
            if len(trace) == 4:
                game.stack = original
        return game.ask(kind, ids, timeout)
    nav.ask = read
    def leave_once(seconds):
        game.sleep(seconds)
        if not trace:
            game.push("market")
    crypts.sleep = leave_once
    final = crypts.finish()[-1]
    assert len(trace) == 4 and any(r.get("away") for r in reports)
    assert any("daily_background_resume" in line for line in log)
    assert final["won"] == 3 and game.keys == {"506": 0}


def test_wrong_stage_on_first_window_frame_is_rechecked_before_starting():
    class LoadingWindow(Crypts):
        def state(self):
            state = super().state()
            if "autoBattle" in state and not getattr(self, "observed", False):
                self.observed = True
                state["autoBattle"]["stage"] = 5112021
            return state
    game = LoadingWindow({506: (18, 13)})
    assert play(game)[0][-1]["won"] == 3
    assert game.observed and game.started == [(5069013, 2, 3)]


def test_wrong_stage_that_never_matches_is_not_started():
    class OtherWindow(Crypts):
        def state(self):
            state = super().state()
            if "autoBattle" in state:
                state["autoBattle"]["stage"] = 5112021
            return state
    game = OtherWindow({506: (18, 13)})
    steps, log, _ = play(game)
    assert steps[-1]["reason"] == "other_stage" and not game.started
    assert any("expected=5069013 shown=5112021" in line for line in log)


def test_a_lost_run_is_played_again_as_the_retries_allow_then_the_next_stage_down() -> None:
    # Every battle on the first two runs lost (no key spent), then won (runs count from 1).
    game = Crypts({513: (8, 16)}, wins=lambda run, battle: run >= 3)
    steps, _, _ = play(game, rules={"schema": daily_rules.SCHEMA, "factionWars": {"retries": 1, "superRaid": "off"}})
    assert [start[0] for start in game.started] == [5139016, 5139016, 5139015]
    assert game.keys == {"513": 0} and steps[-1]["won"] == 2
    # No limit (the rule's -1): the same stage again until it is won.
    game = Crypts({513: (8, 16)}, wins=lambda run, battle: run >= 3)
    play(game, rules={"schema": daily_rules.SCHEMA, "factionWars": {"retries": -1, "superRaid": "off"}})
    assert [start[0] for start in game.started] == [5139016] * 3 and game.keys == {"513": 0}


def test_the_boss_quest_plays_as_many_boss_battles_as_it_needs_first() -> None:
    game = Crypts({513: (18, 16)}, boss_quest=(1, 3))
    steps, _, _ = play(game, rules={"factionWars": {"superRaid": "off"}})
    assert game.started[0] == (5139014, 1, 2)   # stage 14, the boss: the 2 battles still needed
    assert game.started[1][0] == 5139016        # then the highest stage
    assert game.boss_quest["done"] == 3 and game.keys == {"513": 0}


def test_nothing_starts_without_keys_or_with_the_rule_off() -> None:
    game = Crypts({513: (0, 16)})
    steps, _, _ = play(game)
    assert not game.started and [(s["status"], s.get("reason")) for s in steps] == [("skipped", "no_keys")]
    game = Crypts({513: (18, 16)})
    steps, _, _ = play(game, rules={"factionWars": {"allKeys": False}})
    assert not game.started and steps == []


def test_an_earlier_runs_unopened_results_are_read_before_the_next_run() -> None:
    """A run of a start that was stopped (501 stage 20, over, results not opened) holds the slot: the
    multi-battle button opens the background panel (test account B 2026-12-14). Its results are read and the
    run chosen again from the keys left; the earlier run is not counted in this step."""
    game = Crypts({513: (2, 16), 501: (6, 20)})
    game.earlier(501, 20, 1)
    steps, log, _ = play(game)
    assert ("backgroundStatus", (), "ResultClick") in game.pokes
    assert sorted(game.started) == [(5019009, 1, 1), (5139009, 1, 1)]
    assert game.keys == {"513": 0, "501": 0}
    final = steps[-1]
    assert (final["status"], final["battles"], final["won"], final["keys"]) == ("done", 2, 2, 4)
    assert "reason" not in final


def test_a_run_still_going_elsewhere_is_left_alone() -> None:
    game = Crypts({513: (8, 16), 501: (6, 20)})
    game.earlier(501, 20, 1)
    game.runs[0]["at"] = game.now  # still in its battle
    steps, _, _ = play(game)
    assert not game.started and steps[-1]["reason"] == "background_busy"
    assert ("backgroundStatus", (), "Close") in game.pokes or "backgroundStatus" not in game.stack


def test_a_background_panel_left_open_is_cleared_with_its_own_buttons_never_a_jump_home() -> None:
    """The panel of a finished run left open over a team selection (as test account B stood, 2026-12-14): its
    results button, the results closed, then the runs; no HOME while an overlay shows."""
    game = Crypts({513: (2, 16), 501: (6, 20)})
    game.earlier(501, 20, 1)
    game.region = 513
    game.selection = next(s for s in game.stages if s["id"] == 5139009)
    for name in ("battleMenu", "fwMap", "fwStages", "fwSelection", "backgroundStatus"):
        game.push(name)
    steps, log, _ = play(game)
    assert ("backgroundStatus", (), "ResultClick") in game.pokes
    assert sorted(game.started) == [(5019009, 1, 1), (5139009, 1, 1)]
    assert game.keys == {"513": 0, "501": 0} and steps[-1]["status"] == "done"


def test_the_listed_price_counts_the_super_raid_left_on() -> None:
    """2026-12-15 live: the stage list prices a battle at the Super Raid as left on the stage (x2 here);
    test account C's window offered 2 battles at x1 where the tool counted 1 and stopped with no_keys. 8 keys
    on stage 16 (4 a battle): x2 is paid (8), so one battle at x2."""
    game = Crypts({513: (8, 16)}, raid=True)
    steps, log, _ = play(game)
    assert game.started[0] == (5139016, 2, 1) and game.keys == {"513": 0}  # stage, multiplier, battles
    assert any(line.startswith("daily_crypts_start stage=5139016 battles=1 multiplier=2 keys=8 price=4")
               for line in log)
    # 6 keys, the Super Raid left on: x1, the window's 1 battle (4 keys), not a refusal.
    game = Crypts({513: (6, 16)}, raid=True)
    steps, log, _ = play(game, rules={"factionWars": {"superRaid": "off"}})
    assert game.started[0] == (5139016, 1, 1)
    assert not any("daily_window_refused" in line for line in log)
    # test account C (10:32 live): 6 keys on stage 21 (4 a battle), the Super Raid left on at x2 (8, not paid):
    # the list shows 4, the button 0 left; the Super Raid is switched off, one battle at x1.
    game = Crypts({513: (6, 21)}, raid=True)
    steps, log, _ = play(game)
    assert game.started[0] == (5139021, 1, 1)
    assert ('fwSelection', (10,), 'OnToggle') in game.pokes or any('OnToggle' in str(p) for p in game.pokes)
