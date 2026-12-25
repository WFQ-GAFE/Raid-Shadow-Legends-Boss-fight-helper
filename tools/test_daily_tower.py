"""Doom Tower's silver keys (daily_tower): a fake tower driven through daily_ui's probes, pokes and ticks,
as the steps went on a live account (test account A, 2026-12-12)."""
from __future__ import annotations

import random
from pathlib import Path

import daily_rules
from daily_tower import SILVER_KEYS, DailyClimb, DailyTower, boss_type, choose, tower_run
from daily_ui import (CLOSE, DIFFICULTY, HOME, REQUEST_UI_POKE, REQUEST_UI_PRESS, REQUEST_UI_PROBE, REQUEST_UI_SET,
                      REQUEST_UI_STATE, SCREEN_KIND, VILLAGE_BATTLE, Navigator, class_hash)

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}
# Rotation 1's bosses by floor (the live map, 2026-12-12).
BOSSES = {10: 22370, 20: 22350, 30: 22360, 40: 22380, 50: 22360, 60: 22350, 70: 22380, 80: 22370, 90: 22350,
          100: 22360, 110: 22370, 120: 22380}
NAMES = {22370: "熔岩巨龙", 22350: "幽冥蜘蛛", 22360: "圣甲虫王", 22380: "冰霜蜘蛛"}
BATTLE = 60.0  # seconds of the fake clock a background battle takes
CLASSES = {"battleMenu": "BattleModeSelectionDialogContext", "towerMap": "DoomTowerMapContext",
           "towerHud": "DoomTowerHUDContext", "towerSelection": "HeroesSelectionDoomTowerDialogContext",
           "autoBattle": "AutoBattleSettingsOverlayContext",
           "backgroundRewards": "BackgroundBattleRewardListOverlayContext", "messageBox": "MessageBoxContext",
           "backgroundStatus": "BackgroundBattleStatusOverlayContext"}


class Tower:
    """A fake game with Doom Tower: two difficulties, their boss floors, the team selection, the
    multi-battle window and background runs that take the fake clock's time."""

    def __init__(self, *, keys=9, beaten=None, quest=(0, 5), super_raid=2, climb=True, buy_energy=False,
                 wins=lambda run, battle: True, background=True, question=False, tick_works=True):
        self.keys = keys
        self.beaten = beaten if beaten is not None else {2: 70, 1: 0}  # the highest beaten floor per difficulty
        self.quest = None if quest is None else {"questId": 9, "prototypeId": SILVER_KEYS, "name": "use keys",
                                                 "done": quest[0], "required": quest[1], "status": "open",
                                                 "plan": "battle"}
        self.multiplier, self.climb, self.buy_energy = super_raid, climb, buy_energy
        self.wins, self.background, self.question, self.tick_works = wins, background, question, tick_works
        self.difficulty = 2
        self.stack = ["village"]
        self.shown = {0: 0.0}
        self.now = 0.0
        self.selection = 0   # the stage of the open team selection
        self.count = 3       # the window's battle count
        self.runs = []       # [stage, difficulty, multiplier, total, started at, results or None]
        self.markers = {}    # stage -> [shown, running, current, total]
        self.pokes, self.ticks, self.started = [], [], []

    # -- the clock -----------------------------------------------------------------------------
    def sleep(self, seconds):
        self.now += seconds
        self.advance()

    def clock(self):
        return self.now

    def advance(self):
        for run in self.runs:
            stage, _, multiplier, total, started, results = run
            if results is not None:
                continue
            current = min(total, int((self.now - started) / BATTLE))
            if current < total:
                self.markers[stage] = [1, 1, current + 1, total]
                continue
            won = sum(1 for battle in range(total) if self.wins(len(self.started), battle))
            used = won * multiplier
            self.keys -= used
            if self.quest and self.quest["status"] == "open":
                self.quest["done"] = min(self.quest["required"], self.quest["done"] + used)
                if self.quest["done"] >= self.quest["required"]:
                    self.quest["status"] = "claimable"
            run[5] = {"started": total, "scheduled": total, "won": won, "silverKeys": used, "gems": 0, "energy": 0}
            self.markers[stage] = [1, 0, total, total]

    def read_board(self):
        return {"advanced": [dict(self.quest)] if self.quest else []}

    # -- screens -------------------------------------------------------------------------------
    def push(self, name):
        self.stack.append(name)
        self.shown[len(self.stack) - 1] = self.now

    def pop(self):
        self.stack.pop()

    def top(self):
        return self.stack[-1]

    def floors(self, difficulty):
        base = 7010000 + difficulty * 1000
        top = self.beaten.get(difficulty, 0)
        return [[base + floor, 2 if floor <= top else 0, 0, 0, f"HeroAvatars/{BOSSES[floor]}", 200 + floor,
                 self.markers.get(base + floor, [0, 0, 1, 1])] for floor in sorted(BOSSES)]

    def screens(self):
        names = {name: int((self.now - self.shown[index]) * 1000) for index, name in enumerate(self.stack)}
        if "village" in names:
            names["villageMain"] = names["village"]
        if "towerMap" in names:
            names["towerHud"] = names["towerMap"]
        return names

    def state(self):
        self.advance()
        screens = self.screens()
        answer = {"status": "captured", "battle": {"active": False}, "screens": screens}
        if "towerMap" in screens or "towerSelection" in screens or "autoBattle" in screens:
            answer["towerKeys"] = {"gold": 0, "silver": self.keys}
        if "towerMap" in screens:
            answer["towerMap"] = {"difficulty": self.difficulty, "hard": self.difficulty == 2,
                                  "bosses": self.floors(self.difficulty)}
        if "towerSelection" in screens:
            # The live game with the toggle on and one key left: x1 shown, no battle left (2026-12-12).
            shown = self.multiplier if self.keys >= 2 else 1
            answer["towerSelection"] = {"stage": self.selection, "passed": True, "multiplier": shown,
                                        "superRaid": {"active": True, "enabled": self.multiplier == 2, "locked": False},
                                        "autoBattle": {"enabled": True, "passed": True}}
        if "autoBattle" in screens:
            answer["autoBattle"] = {"stage": self.selection, "count": self.count, "min": 1, "max": self.most(),
                                    "buyEnergy": self.buy_energy, "buyKeys": False, "background": True,
                                    "backgroundUnlocked": self.background, "multiplier": self.multiplier}
        if "backgroundRewards" in screens:
            answer["backgroundRewards"] = self.last_results
        if "messageBox" in screens:
            answer["messageBox"] = {"buttons": 2}
        return answer

    def most(self):
        return self.keys // self.multiplier

    def context(self, screen, path):
        """What the agent's probe reports for a screen (and child path)."""
        if screen == "battleMenu":
            if not path:
                return {"class": CLASSES[screen], "commands": ["Close"], "values": {},
                        "children": [{"i": 7, "name": "Tower", "class": "TowerModeContext"}]}
            if path == [7]:
                return {"class": "TowerModeContext", "commands": ["OnClick"], "values": {}, "children": []}
        if screen == "towerMap":
            if not path:
                return {"class": CLASSES[screen], "commands": ["Close"], "values": {},
                        "children": [{"i": 0, "name": "Stages", "count": 108}, {"i": 1, "name": "BossStages", "count": 12},
                                     {"i": 2, "name": "SecretStages", "count": 12}]}
            if len(path) == 2 and path[0] == 1:
                floor = self.floors(self.difficulty)[path[1]]
                return {"class": "DoomTowerMapItemContext", "commands": ["OnClick"],
                        "values": {"Id": floor[0] % 1000, "Status": floor[1]}, "children": []}
        if screen == "towerHud" and not path:
            return {"class": CLASSES[screen], "commands": ["Close", "OnSectorPressed"], "values": {}, "children": []}
        if screen == "towerSelection":
            if not path:
                floor = self.selection % 1000
                return {"class": CLASSES[screen], "commands": ["Close", "StartBattle", "PrepareAutoBattle"],
                        "values": {"HeaderText": f"{floor}层: {NAMES[BOSSES[floor]]}", "IsBossStage": True},
                        "children": [{"i": 9, "name": "AutoBattle"}, {"i": 10, "name": "AutoClimbCheckbox"},
                                     {"i": 11, "name": "MultiRun"}]}
            if path == [10]:
                return {"class": "AutoClimbCheckboxContext", "commands": [],
                        "values": {"Enabled": True, "Selected": self.climb, "Text": "auto climb"}, "children": []}
            if path == [11]:
                return {"class": "MultiRunContext", "commands": ["OnInfoClick", "OnToggle"],
                        "values": {"Active": True, "Enabled": self.multiplier == 2}, "children": []}
        if screen == "autoBattle" and not path:
            return {"class": CLASSES[screen],
                    "commands": ["Close", "OnLockedAutoBuyFortressKeysClick", "OnStartBattleClick",
                                 "OnStartBackgroundBattleClick", "OnSelectHeroClick", "OnIncreaseTicketsClick",
                                 "OnDecreaseTicketsClick", "OnMaxTicketsCountClick"],
                    "values": {"TicketsCount": self.count, "AutoBuyEnergy": self.buy_energy,
                               "AutoBuyFortressKeys": False}, "children": []}
        if screen == "backgroundRewards" and not path:
            return {"class": CLASSES[screen], "commands": ["Close", "ShowTooltip"], "values": {}, "children": []}
        return None

    def act(self, screen, path, command):
        self.pokes.append((screen, tuple(path), command))
        if command == "Close":
            if screen == "towerHud":
                while self.top() != "battleMenu" and len(self.stack) > 1:
                    self.pop()
            else:
                self.pop()
        elif screen == "battleMenu" and command == "OnClick":
            self.push("towerMap")
        elif screen == "towerMap" and command == "OnClick":
            stage = self.floors(self.difficulty)[path[1]][0]
            marker = self.markers.get(stage)
            if marker and marker[0] and not marker[1]:  # finished: its results
                run = next(r for r in reversed(self.runs) if r[0] == stage)
                self.last_results = run[5]
                del self.markers[stage]
                self.push("backgroundRewards")
            else:
                self.selection = stage
                self.push("towerSelection")
        elif command == "OnToggle":
            self.multiplier = 1 if self.multiplier == 2 else 2
        elif command == "PrepareAutoBattle":
            if self.most() < 1:  # no battle left at this multiplier: the window does not open
                return
            self.count = min(3, self.most())
            self.push("autoBattle")
        elif command == "OnMaxTicketsCountClick":
            self.count = self.most()
        elif command == "OnStartBackgroundBattleClick":
            assert not self.buy_energy, "a start with a gem option on"
            if self.question:
                self.push("messageBox")
                return
            self.pop()
            self.pop()
            self.started.append((self.selection, self.difficulty, self.multiplier, self.count))
            self.runs.append([self.selection, self.difficulty, self.multiplier, self.count, self.now, None])
            self.markers[self.selection] = [1, 1, 1, self.count]
        else:
            raise AssertionError(f"unexpected {screen}.{command}")

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_UI_STATE:
            return self.state()
        if kind == REQUEST_UI_PRESS:
            action, argument = ids[0], ids[1] - 1
            if action == VILLAGE_BATTLE and self.top() == "village":
                self.push("battleMenu")
            elif action == DIFFICULTY and self.top() == "towerMap":
                self.difficulty = argument
            elif action == HOME:
                self.stack = ["village"]
            elif action == CLOSE and KIND_NAME[argument] == self.top():
                self.pop()
            elif action == VILLAGE_BATTLE:  # the agent's answer when the village is not in front
                return {"status": "rejected", "reason": "not_on_village"}
            else:
                return {"status": "rejected", "reason": "unexpected"}
            return {"status": "pressed"}
        screen = KIND_NAME[ids[0] - 1]
        if screen not in self.screens():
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
            path = [value - 1 for value in ids[2:-2]]
            context = self.context(screen, path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            name, on = list(context["values"])[ids[1] - 1], ids[-2] == 2
            self.ticks.append((screen, name, on))
            if self.tick_works:
                if name == "Selected":
                    self.climb = on
                elif name == "AutoBuyEnergy":
                    self.buy_energy = on
            return {"status": "set", "now": on if self.tick_works else not on}
        raise AssertionError(kind)


def run(game, rules=None, log=None, arena=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    claims = []
    tower = DailyTower(game.ask, game.read_board, rules, nav=nav, sleep=game.sleep, clock=game.clock,
                       log=(log.append if log is not None else lambda line: None),
                       on_done=lambda step: claims.append(step) or True,
                       difficulty_name=lambda value: {1: "普通", 2: "困难"}[value])
    steps = tower.start(game.read_board())
    if arena:
        arena()
    steps += tower.finish()
    return steps, claims


def test_every_silver_key_goes_on_the_highest_beaten_boss_floor_at_x2_and_an_odd_one_is_kept() -> None:
    game = Tower(keys=9)
    log = []
    steps, claims = run(game, log=log)
    # Floor 70 (Hard): 4 battles at x2 (8 keys); the quest is done, so the key left over is kept.
    assert game.started == [(7012070, 2, 2, 4)]
    assert game.keys == 1
    final = steps[-1]
    assert final["status"] == "done" and final["battles"] == 4 and final["won"] == 4 and final["keys"] == 8
    assert final["reason"] == "odd_key_kept"
    assert final["stageName"] == "困难 70层: 冰霜蜘蛛"
    assert (final["done"], final["required"]) == (5, 5) and len(claims) == 1
    # The background climb box unticked; each run's results opened from the floor and closed.
    assert ("towerSelection", "Selected", False) in game.ticks
    assert game.pokes.count(("backgroundRewards", (), "Close")) == 1
    assert any(line.startswith("daily_tower_results started=4 won=4") for line in log)
    assert any(line.startswith("daily_tower_key_kept") for line in log)


def test_the_odd_key_goes_at_x1_only_while_the_quest_still_needs_it() -> None:
    # 5 keys, the quest wants 5: two battles at x2 leave it at 4/5, so the last key is played at x1.
    game = Tower(keys=5, quest=(0, 5))
    steps, claims = run(game)
    assert game.started == [(7012070, 2, 2, 2), (7012070, 2, 1, 1)] and game.keys == 0
    assert steps[-1]["status"] == "done" and "reason" not in steps[-1] and len(claims) == 1
    # One key and the quest already done (or not on the board): nothing is started.
    for quest in ((5, 5), None):
        game = Tower(keys=1, quest=quest)
        if quest:
            game.quest["status"] = "claimable"
        steps, _ = run(game)
        assert not game.started and game.keys == 1
        assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "odd_key_kept")]
    # Super Raid off: every key at x1, the odd one too.
    game = Tower(keys=1, quest=None)
    run(game, rules={"doomTower": {"superRaid": "off"}})
    assert game.started == [(7012070, 2, 1, 1)] and game.keys == 0


def test_the_first_run_leaves_the_game_free_for_the_arena_until_finish() -> None:
    game = Tower(keys=4)
    seen = {}

    def arena():  # the arena is played while the battles run: the run is still going
        seen["running"] = game.markers.get(7012070)
        game.stack = ["village", "battleMenu"]  # the arena left the game elsewhere

    steps, _ = run(game, arena=arena)
    assert seen["running"][1] == 1
    assert steps[0]["status"] == "running" and steps[-1]["status"] == "done" and game.keys == 0


def test_a_background_wait_does_not_reopen_the_tower_per_poll():
    from unittest.mock import patch
    for game, worker in ((Tower(keys=4), DailyTower), (ClimbTower(gold=3), DailyClimb)):
        nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
        args = (game.ask, game.read_board) if worker is DailyTower else ()
        job = worker(*args, nav=nav, sleep=game.sleep, clock=game.clock)
        if worker is DailyTower:
            job.start(game.read_board())
        else:
            job.start()
        with patch.object(nav, "to_tower", wraps=nav.to_tower) as route:
            rewards = job.wait(*job.floor) if worker is DailyTower else job.wait()
            assert rewards["won"] > 0 and route.call_count == 1


def test_the_chosen_boss_comes_first_hard_before_normal_then_any_boss() -> None:
    game = Tower(keys=2)
    run(game, rules={"doomTower": {"bosses": [22350]}})
    assert game.started[0][:2] == (7012060, 2)  # the spider's highest beaten Hard floor
    # The chosen boss beaten on Normal only (Hard up to 10): Normal's floor of that boss.
    game = Tower(keys=2, beaten={2: 10, 1: 40})
    run(game, rules={"doomTower": {"bosses": [22380]}})
    assert game.started[0][:2] == (7011040, 1)
    # Not beaten anywhere (its floors are 40, 70, 120): the highest beaten boss floor, Hard first.
    game = Tower(keys=2, beaten={2: 30, 1: 30})
    log = []
    run(game, rules={"doomTower": {"bosses": [22380]}}, log=log)
    assert game.started[0][:2] == (7012030, 2)
    assert any(line.startswith("daily_tower_boss_not_beaten") for line in log)
    # A difficulty set by the rule: only there.
    game = Tower(keys=2, beaten={2: 70, 1: 50})
    run(game, rules={"doomTower": {"difficulty": "normal"}})
    assert game.started[0][:2] == (7011050, 1)


def test_super_raid_off_plays_every_key_at_x1() -> None:
    game = Tower(keys=5, super_raid=2)
    run(game, rules={"doomTower": {"superRaid": "off"}})
    assert game.started == [(7012070, 2, 1, 5)] and game.keys == 0
    assert ("towerSelection", (11,), "OnToggle") in game.pokes


def test_nothing_is_started_without_a_beaten_boss_floor_keys_or_background_battles() -> None:
    steps, _ = run(Tower(beaten={2: 0, 1: 0}))
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "no_boss_floor")]
    steps, _ = run(Tower(keys=0))
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "no_silver_keys")]
    game = Tower(background=False)
    steps, _ = run(game)
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "background_locked")]
    assert not game.started and game.stack[-1] == "towerSelection"  # the window closed again


def test_a_gem_option_is_switched_off_before_the_start_and_never_started_with_it_on() -> None:
    game = Tower(keys=2, buy_energy=True)
    run(game)
    assert ("autoBattle", "AutoBuyEnergy", False) in game.ticks and game.started
    game = Tower(keys=2, buy_energy=True, tick_works=False, climb=False)
    steps, _ = run(game)
    assert not game.started
    assert (steps[0]["status"], steps[0]["reason"]) == ("skipped", "gem_option_on")


def test_lost_battles_leave_keys_and_the_retries_say_how_many_more_runs() -> None:
    game = Tower(keys=4, wins=lambda run, battle: False)
    steps, claims = run(game, rules={"doomTower": {"retries": 1}})
    assert len(game.started) == 2 and game.keys == 4  # a lost battle costs no key
    assert (steps[-1]["status"], steps[-1]["reason"]) == ("done", "lost_battles") and not claims
    game = Tower(keys=4, wins=lambda run, battle: False)
    run(game, rules={"doomTower": {"retries": 0}})
    assert len(game.started) == 1


def test_a_difficulty_lost_past_the_retries_leaves_the_keys_to_the_other_one() -> None:
    # The user, 2026-12-19: "尝试后判定为失败，可以换难度继续". Hard 70 lost twice (one retry), then
    # Normal's highest beaten boss floor (50) takes the keys.
    game = Tower(keys=4, beaten={2: 70, 1: 50}, wins=lambda run, battle: run > 2)
    log = []
    steps, _ = run(game, rules={"doomTower": {"retries": 1}}, log=log)
    assert [start[:2] for start in game.started] == [(7012070, 2), (7012070, 2), (7011050, 1)]
    assert game.keys == 0 and any(line.startswith("daily_tower_difficulty_left difficulty=2 losses=2") for line in log)
    assert steps[-1]["status"] == "done" and "reason" not in steps[-1]
    # Normal lost the same way: the run stops, the keys kept.
    game = Tower(keys=4, beaten={2: 70, 1: 50}, wins=lambda run, battle: False)
    steps, _ = run(game, rules={"doomTower": {"retries": 1}})
    assert [start[1] for start in game.started] == [2, 2, 1, 1] and game.keys == 4
    assert (steps[-1]["status"], steps[-1]["reason"]) == ("done", "lost_battles")
    # Normal first by the rule: Hard after it.
    game = Tower(keys=4, beaten={2: 70, 1: 50}, wins=lambda run, battle: run > 1)
    run(game, rules={"doomTower": {"retries": 0, "difficulty": "normal"}})
    assert [start[:2] for start in game.started] == [(7011050, 1), (7012070, 2)]


def test_a_question_at_the_start_is_closed_never_answered() -> None:
    game = Tower(keys=2, question=True)
    steps, _ = run(game)
    assert (steps[0]["status"], steps[0]["reason"]) == ("skipped", "game_question")
    assert ("messageBox" not in game.stack) and not game.started


def test_a_run_already_going_on_the_floor_is_waited_out_not_started_again() -> None:
    game = Tower(keys=4)
    game.runs.append([7012070, 2, 2, 2, 0.0, None])
    game.markers[7012070] = [1, 1, 1, 2]
    steps, _ = run(game)
    assert game.started == [] and game.keys == 0 and steps[-1]["keys"] == 4


def test_the_rule_is_off_or_the_quest_unticked_nothing_runs() -> None:
    assert run(Tower(), rules={"doomTower": {"enabled": False}})[0] == []
    assert run(Tower(), rules={"quests": {str(SILVER_KEYS): False}})[0] == []
    # Not on today's board: the keys still go (they refill each day).
    game = Tower(keys=2, quest=None)
    run(game)
    assert game.started


def test_a_difficulty_dropdown_a_moment_late_is_looked_at_again() -> None:
    # test account B 2026-12-17 11:31: a tower screen closed, the HUD's dropdown not there yet ("no_difficulty").
    game = Tower(keys=2, beaten={2: 70, 1: 50})
    late = {"left": 2}
    plain = game.ask

    def ask(kind, ids, timeout):
        if kind == REQUEST_UI_PRESS and ids[0] == DIFFICULTY and late["left"] > 0:
            late["left"] -= 1
            return {"status": "rejected", "reason": "no_difficulty"}
        return plain(kind, ids, timeout)

    game.ask = ask
    steps, _ = run(game, rules={"doomTower": {"difficulty": "normal"}})
    assert late["left"] == 0 and game.started and game.started[0][:2] == (7011050, 1)
    assert steps[-1]["status"] == "done"


def test_the_bosses_go_in_the_players_order_each_hard_before_normal() -> None:
    # The first boss of the list with a beaten floor wins, Hard before Normal (auto).
    game = Tower(keys=2)
    run(game, rules={"doomTower": {"bosses": [22380, 22350]}})
    assert game.started[0][:2] == (7012070, 2)  # the ice spider's Hard 70, not the other spider's
    # The first boss beaten on Normal only still comes before the second one's Hard floor.
    game = Tower(keys=2, beaten={2: 30, 1: 50})
    run(game, rules={"doomTower": {"bosses": [22380, 22350]}})
    assert game.started[0][:2] == (7011040, 1)
    # The first boss not beaten anywhere: the next boss of the list.
    game = Tower(keys=2, beaten={2: 35, 1: 35})
    log = []
    run(game, rules={"doomTower": {"bosses": [22380, 22360]}}, log=log)
    assert game.started[0][:2] == (7012030, 2)
    assert not any(line.startswith("daily_tower_boss_not_beaten") for line in log)


def test_bosses_by_portrait_and_the_rules_defaults() -> None:
    assert boss_type([1, 2, 0, 0, "HeroAvatars/22540"]) == 22370 and boss_type([1, 2, 0, 0, ""]) == 0
    floors = [[7012010, 2, 0, 0, "HeroAvatars/22370"], [7012080, 2, 0, 0, "HeroAvatars/22370"],
              [7012020, 2, 0, 0, "HeroAvatars/22350"]]
    assert choose(floors, 22370)[0] == 7012080 and choose(floors, 22350)[0] == 7012020
    assert choose(floors, 22380) is None and choose(floors, 0)[0] == 7012080
    assert daily_rules.defaults()["doomTower"] == {"enabled": True, "bosses": [], "difficulty": "hard",
                                                    "superRaid": "x2", "retries": 1}
    rule = daily_rules.normalize({"doomTower": {"boss": 22480, "superRaid": "x3", "retries": -1}})["doomTower"]
    assert rule["bosses"] == [] and rule["superRaid"] == "x2" and rule["retries"] == 5
    # The order kept, unknown and repeated bosses dropped; one boss saved before stays the only one.
    rule = daily_rules.normalize({"doomTower": {"bosses": [22380, 1, 22350, 22380, True, 22600]}})["doomTower"]
    assert rule["bosses"] == [22380, 22350, 22600] and "boss" not in rule
    assert daily_rules.normalize({"doomTower": {"boss": 22360}})["doomTower"]["bosses"] == [22360]
    assert daily_rules.normalize({"doomTower": {"boss": 0}})["doomTower"]["bosses"] == []


def test_the_daily_run_climbs_first_and_plays_the_silver_keys_after_the_battles_with_the_arena_meanwhile() -> None:
    source = (Path(__file__).resolve().parent / "chimera_web.py").read_text(encoding="utf-8")
    body = source[source.index("    def daily_work(cls"):]
    body = body[:body.index("    def team_data(cls")]
    # The gold keys' climb first, then the fortress's keys and the crypts' keys (one background run at
    # a time; 2026-12-14/17), the arena and the resource quests while a run goes on (the arena may wait
    # for the silver keys' runs).
    assert "arena_played = climbing or any(work.running() for work in background) or not tower_today" in body
    assert "background = [fortress, crypts]" in body
    order = [body.index(text) for text in ("results = climb.start()", "results += background_start()",
                                           "results += play_arena(board)", "results += phase(\"climb\", climb.finish)",
                                           "results += background_next()",
                                           "resources.run(read_board())", "crypts.finish)",
                                           "battles.run(read_board())", "results += tower.start(read_board())",
                                           "results += play_arena(read_board())", "tower.finish)")]
    assert order == sorted(order)


class ClimbTower(Tower):
    """The fake tower with its 120 floors (a boss every tenth), gold keys and the background auto
    climb, started by the team screen's start button with the box ticked (live 2026-12-13): the
    floors up to the next boss floor, a battle a floor, a won floor costs a gold key, a lost battle
    stops the climb. No silver key: the multi-battle button reads "0 left" and is never pressed."""

    def __init__(self, *, gold=5, top=None, wins=lambda floor, attempt: True, box=True, box_enabled=True,
                 box_takes=True, held=None, busy=False, shows_after=0.0, **rest):
        super().__init__(**rest)
        self.gold = gold
        self.shows_after = shows_after  # seconds before a started climb shows on the map
        # A finished run the map does not show (another difficulty's climb, results not looked at):
        # every floor opens the background status panel until they are (live 2026-12-13); busy: one
        # still running.
        self.held, self.busy = held, busy
        self.top_floor = top if top is not None else {2: 70, 1: 0}  # the highest beaten floor per difficulty
        self.beat = wins
        self.box, self.box_enabled = box, box_enabled
        self.box_takes = box_takes  # a tick of the box that does not take
        self.attempts = {}   # (difficulty, floor) -> lost or won battles so far
        self.climbs = []     # {"difficulty", "start", "total", "began", "fought", "won", "lost", "results"}
        self.climbed = []    # (start stage, difficulty, battles) of every climb started

    def stage(self, difficulty, floor):
        return 7010000 + difficulty * 1000 + floor

    def advance(self):
        for climb in self.climbs:
            if climb["results"] is not None:
                continue
            due = min(climb["total"], int((self.now - climb["began"]) / BATTLE))
            while climb["fought"] < due and not climb["lost"]:
                if self.gold <= 0:  # no gold key left: the climb ends
                    climb["total"] = climb["fought"]
                    break
                floor = self.top_floor[climb["difficulty"]] + 1
                key = (climb["difficulty"], floor)
                attempt = self.attempts.get(key, 0)
                self.attempts[key] = attempt + 1
                climb["fought"] += 1
                if self.beat(floor, attempt):
                    climb["won"] += 1
                    self.gold -= 1
                    self.top_floor[climb["difficulty"]] = floor
                else:
                    climb["lost"] = True
            if climb["fought"] >= climb["total"] or climb["lost"]:
                climb["results"] = {"started": climb["fought"], "scheduled": climb["total"], "won": climb["won"],
                                    "silverKeys": 0, "goldKeys": climb["won"], "autoClimb": True, "gems": 0,
                                    "energy": 0}

    def climb_marker(self, difficulty):
        """The climb's marker on its first floor: [stage, climb, state, counter, marker]."""
        for climb in self.climbs:
            if climb["difficulty"] != difficulty or climb.get("seen"):
                continue
            if self.now - climb["began"] < self.shows_after:  # the server's answer not in yet
                continue
            done = climb["results"] is not None
            mark = [1, 0 if done else 1, climb["fought"] if done else climb["fought"] + 1, climb["total"]]
            return [climb["start"], 1, 3 if done else 1, climb["won"], mark]
        return None

    def regular(self, difficulty):
        top = self.top_floor.get(difficulty, 0)
        return [[self.stage(difficulty, floor), 2 if floor <= top else 1 if floor == top + 1 else 0, 0, 0]
                for floor in range(1, 121) if floor % 10]

    def bosses(self, difficulty):
        top = self.top_floor.get(difficulty, 0)
        return [[self.stage(difficulty, floor), 2 if floor <= top else 1 if floor == top + 1 else 0, 0, 0,
                 f"HeroAvatars/{BOSSES[floor]}", 200 + floor, [0, 0, 1, 1]] for floor in sorted(BOSSES)]

    def state(self):
        self.advance()
        screens = self.screens()
        answer = {"status": "captured", "battle": {"active": False}, "screens": screens}
        if "towerMap" in screens or "towerSelection" in screens or "autoBattle" in screens:
            answer["towerKeys"] = {"gold": self.gold, "silver": 0}
        if "towerMap" in screens:
            mark = self.climb_marker(self.difficulty)
            answer["towerMap"] = {"difficulty": self.difficulty, "hard": self.difficulty == 2,
                                  "floors": self.regular(self.difficulty), "bosses": self.bosses(self.difficulty),
                                  "runs": [mark] if mark else []}
        if "towerSelection" in screens:
            answer["towerSelection"] = {"stage": self.selection, "passed": False, "multiplier": 1,
                                        "superRaid": {"active": True, "enabled": False, "locked": True},
                                        "autoBattle": {"enabled": False, "passed": False}}
        if "backgroundRewards" in screens:
            answer["backgroundRewards"] = self.last_results
        if "backgroundStatus" in screens:
            answer["backgroundStatus"] = {"stopped": False, "results": not self.busy, "current": 2, "total": 2}
        return answer

    def item(self, path):
        floors = self.regular(self.difficulty) if path[0] == 0 else self.bosses(self.difficulty)
        return floors[path[1]]

    def context(self, screen, path):
        if screen == "towerMap" and len(path) == 2 and path[0] in (0, 1):
            floor = self.item(path)
            return {"class": "DoomTowerMapItemContext", "commands": ["OnClick"],
                    "values": {"Id": floor[0] % 1000, "Status": floor[1]}, "children": []}
        if screen == "towerSelection":
            if not path:
                floor = self.selection % 1000
                header = f"{floor}层: {NAMES[BOSSES[floor]]}" if floor in BOSSES else f"{floor}层"
                return {"class": CLASSES[screen], "commands": ["Close", "StartBattle", "PrepareAutoBattle"],
                        "values": {"HeaderText": header, "IsBossStage": floor in BOSSES},
                        "children": [{"i": 9, "name": "AutoBattle"}, {"i": 10, "name": "AutoClimbCheckbox"},
                                     {"i": 11, "name": "MultiRun"}]}
            if path == [10]:
                return {"class": "AutoClimbCheckboxContext", "commands": [],
                        "values": {"Enabled": self.box_enabled, "Selected": self.box, "Text": "开始后台自动爬塔"},
                        "children": []}
        if screen == "backgroundStatus" and not path:
            return {"class": CLASSES[screen],
                    "commands": ["Close", "EndCurrentBattleClick", "StopBackgroundRunsClick", "ResultClick",
                                 "OnArtifactClick"],
                    "values": {"ResultsAvailable": not self.busy, "StageName": "末日之塔 (普通)"}, "children": []}
        if screen == "towerSelection":
            if path == [9]:
                return {"class": "AutoBattleButtonContext", "commands": [],
                        "values": {"IsEnabled": False, "StagePassed": False,
                                   "AvailableBattles": "多次战斗\r\n【剩余0次】"},
                        "children": []}
        return super().context(screen, path)

    def act(self, screen, path, command):
        if screen == "towerMap" and command == "OnClick" and (self.held or self.busy):
            self.pokes.append((screen, tuple(path), command))
            self.push("backgroundStatus")
        elif screen == "backgroundStatus" and command == "ResultClick":
            self.pokes.append((screen, tuple(path), command))
            assert self.held and not self.busy, "results asked for while none were shown"
            self.pop()
            self.last_results, self.held = self.held, None
            self.push("backgroundRewards")
        elif screen == "backgroundStatus" and command in ("EndCurrentBattleClick", "StopBackgroundRunsClick"):
            raise AssertionError(f"a running background battle was ended: {command}")
        elif screen == "towerMap" and command == "OnClick":
            self.pokes.append((screen, tuple(path), command))
            stage = self.item(path)[0]
            mark = self.climb_marker(self.difficulty)
            if mark and mark[0] == stage and not mark[4][1]:  # finished: its results
                climb = next(c for c in self.climbs if c["start"] == stage and not c.get("seen"))
                climb["seen"] = True
                self.last_results = climb["results"]
                self.push("backgroundRewards")
            else:
                self.selection = stage
                self.push("towerSelection")
        elif command == "PrepareAutoBattle":
            raise AssertionError("the multi-battle button pressed: no silver key, its box never closes")
        elif screen == "towerSelection" and command == "StartBattle":
            self.pokes.append((screen, tuple(path), command))
            floor = self.selection % 1000
            assert floor not in BOSSES, "a boss battle started"
            assert self.box, "a battle started in the foreground: the auto climb box off"
            self.pop()
            total = min(self.gold, (floor // 10 + 1) * 10 - floor)  # up to the next boss floor
            self.climbed.append((self.selection, self.difficulty, total))
            self.climbs.append({"difficulty": self.difficulty, "start": self.selection, "total": total,
                                "began": self.now, "fought": 0, "won": 0, "lost": False, "results": None})
        else:
            super().act(screen, path, command)

    def ask(self, kind, ids, timeout):
        if kind == REQUEST_UI_SET:
            screen = KIND_NAME[ids[0] - 1]
            path = [value - 1 for value in ids[2:-2]]
            context = self.context(screen, path)
            name, on = list(context["values"])[ids[1] - 1], ids[-2] == 2
            self.ticks.append((screen, name, on))
            if name == "Selected":
                self.box = on if self.box_takes else self.box
            elif name == "AutoBuyEnergy":
                self.buy_energy = on
            return {"status": "set", "now": on}
        return super().ask(kind, ids, timeout)


def climb_run(game, rules=None, log=None, arena=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    climb = DailyClimb(rules, nav=nav, sleep=game.sleep, clock=game.clock,
                       log=(log.append if log is not None else lambda line: None),
                       difficulty_name=lambda value: {1: "普通", 2: "困难"}[value])
    steps = climb.start()
    if arena:
        arena()
    steps += climb.finish()
    return steps


def test_every_gold_key_climbs_from_the_next_floor_in_the_background() -> None:
    game = ClimbTower(gold=5)
    log = []
    seen = {}

    def arena():  # the arena is played while the climb runs
        seen["climbing"] = game.climbs[0]["results"] is None
        game.stack = ["village", "battleMenu"]

    steps = climb_run(game, log=log, arena=arena)
    assert seen["climbing"] and game.climbed == [(7012071, 2, 5)]
    assert game.gold == 0 and game.top_floor[2] == 75
    final = steps[-1]
    assert (final["status"], final["battles"], final["won"], final["lost"], final["keys"]) == ("done", 5, 5, 0, 5)
    assert final["stageName"] == "困难 71层"
    assert steps[0]["status"] == "running"
    assert ("backgroundRewards", (), "Close") in game.pokes
    assert any(line.startswith("daily_climb_results started=5 won=5") and "gold_keys=5" in line for line in log)


def test_a_climb_the_map_shows_a_few_seconds_late_is_still_seen_as_started() -> None:
    # Live 2026-12-17, test account A: the map read 0.6 s after the start showed nothing yet; the run called it
    # "not started" while the climb held the background slot, and a Faction Wars boss could not start.
    game = ClimbTower(gold=5, shows_after=4.0)
    log = []
    steps = climb_run(game, log=log)
    assert game.climbed == [(7012071, 2, 5)]
    assert not any("climb_not_started" in line for line in log)
    assert any(line.startswith("daily_climb_start stage=7012071") for line in log)
    assert (steps[-1]["status"], steps[-1]["won"], steps[-1]["keys"]) == ("done", 5, 5)


def test_a_lost_floor_is_climbed_again_from_where_it_was_lost() -> None:
    game = ClimbTower(gold=5, wins=lambda floor, attempt: not (floor == 73 and attempt == 0))
    steps = climb_run(game)
    # 71 and 72 won, 73 lost: the next climb starts at 73 with the 3 keys left.
    assert game.climbed == [(7012071, 2, 5), (7012073, 2, 3)]
    assert game.gold == 0 and game.top_floor[2] == 75
    assert (steps[-1]["status"], steps[-1]["won"], steps[-1]["lost"], steps[-1]["keys"]) == ("done", 5, 1, 5)


def test_a_floor_lost_more_often_than_the_rule_allows_stops_the_climb_or_switches_as_set() -> None:
    # "Stop" (the user, 2026-12-13): 71, 72 won, then 73 lost three times (more than 2): the climb
    # stops there and the 4 keys left are kept.
    game = ClimbTower(gold=6, wins=lambda floor, attempt: floor != 73)
    log = []
    steps = climb_run(game, rules={"schema": daily_rules.SCHEMA,
                                   "doomTowerClimb": {"failures": 2, "afterFailures": "stop"}}, log=log)
    assert [start for start, _, _ in game.climbed] == [7012071, 7012073, 7012073]
    assert game.top_floor == {2: 72, 1: 0} and game.gold == 4
    assert any(line.startswith("daily_climb_floor_left stage=7012073 failures=3") for line in log)
    assert (steps[-1]["status"], steps[-1]["won"], steps[-1]["lost"], steps[-1]["reason"]) == (
        "done", 2, 3, "climb_failures")
    # "Switch", the default since 2026-12-19: Normal from floor 1 with the 4 keys left.
    game = ClimbTower(gold=6, wins=lambda floor, attempt: floor != 73)
    steps = climb_run(game, rules={"doomTowerClimb": {"failures": 2}})
    assert [start for start, _, _ in game.climbed] == [7012071, 7012073, 7012073, 7011001]
    assert game.top_floor == {2: 72, 1: 4} and game.gold == 0
    assert (steps[-1]["status"], steps[-1]["won"], steps[-1]["lost"]) == ("done", 6, 3)
    # (A "hard only" order was dropped 2026-12-18: hard is hard first, then normal.)


def test_a_climb_finished_before_this_round_counts_with_its_lost_floor() -> None:
    # test account B, 2026-12-17: climbs the run did not see start (or one of the round before) were read
    # as "earlier" results and dropped: the step showed no battles, the lost floor no loss. Now they
    # count: 71, 72 won and 73 lost before; 73 lost twice more here is more than 2 losses, a stop.
    game = ClimbTower(gold=6, wins=lambda floor, attempt: floor != 73)
    rules = {"schema": daily_rules.SCHEMA, "doomTowerClimb": {"failures": 2, "afterFailures": "stop"}}
    before = DailyClimb(rules, nav=Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5)),
                        sleep=game.sleep, clock=game.clock, difficulty_name=lambda value: {1: "普通", 2: "困难"}[value])
    before.start()  # the round ends before this climb is waited for
    game.stack = ["village"]
    game.sleep(3600)
    log = []
    steps = climb_run(game, rules=rules, log=log)
    assert [start for start, _, _ in game.climbed] == [7012071, 7012073, 7012073]
    assert any(line.startswith("daily_climb_earlier_results started=3 won=2") for line in log)
    assert any(line.startswith("daily_climb_floor_left stage=7012073 failures=3") for line in log)
    assert (steps[-1]["status"], steps[-1]["battles"], steps[-1]["won"], steps[-1]["lost"], steps[-1]["keys"],
            steps[-1]["reason"]) == ("done", 5, 2, 3, 2, "climb_failures")


def test_the_difficulties_follow_the_rule_and_a_finished_one_is_passed() -> None:
    game = ClimbTower(gold=3)
    climb_run(game, rules={"doomTowerClimb": {"order": "normal_first"}})
    assert game.climbed == [(7011001, 1, 3)]
    game = ClimbTower(gold=3, top={2: 120, 1: 40})  # Hard has all 120 floors beaten: Normal
    climb_run(game)
    assert game.climbed == [(7011041, 1, 3)]
    steps = climb_run(ClimbTower(gold=3, top={2: 120, 1: 120}))
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "tower_done")]


def test_a_boss_floor_without_a_team_keeps_the_keys_for_the_player() -> None:
    # Hard floor 70 next (a boss floor not beaten): never started, and no other difficulty either -
    # the keys stay for the player's boss fight (the user, 2026-12-13).
    game = ClimbTower(gold=3, top={2: 69, 1: 10})
    log = []
    steps = climb_run(game, log=log)
    assert not game.climbed and game.gold == 3
    assert any(line.startswith("daily_climb_unavailable stage=7012070 difficulty=2 reason=boss_no_team")
               for line in log)
    assert (steps[-1]["status"], steps[-1]["reason"], steps[-1]["bossFloor"]) == ("skipped", "boss_no_team",
                                                                                 "困难 70层: 冰霜蜘蛛")
    assert game.stack[-1] == "towerMap"
    # Normal first by the rule: its boss floor is the stop, Hard is not climbed.
    game = ClimbTower(gold=3, top={2: 50, 1: 39})
    steps = climb_run(game, rules={"doomTowerClimb": {"order": "normal_first"}})
    assert not game.climbed and steps[-1]["bossFloor"] == "普通 40层: " + NAMES[BOSSES[40]]


def test_a_finished_climb_is_seen_though_the_floors_it_did_not_reach_stay_pending() -> None:
    # The live map of 2026-12-13 (client 23940), 17 minutes after a 2-battle climb from Normal 1 ended.
    over = {"runs": [[7011001, 0, 4, 1, [1, 0, 2, 2]], [7011002, 0, 2, 0, [0, 0, 2, 2]]]}
    run = tower_run(over)
    assert run is not None and (run["stage"], run["running"], run["finished"]) == (7011001, False, True)
    # Still climbing: its marker says so, whatever the other floors show.
    climbing = {"runs": [[7012071, 0, 3, 1, [1, 1, 2, 10]], [7012072, 0, 1, 0, [0, 0, 2, 10]],
                         [7012073, 0, 2, 0, [0, 0, 2, 10]]]}
    run = tower_run(climbing)
    assert run is not None and (run["stage"], run["running"]) == (7012071, True)
    between = {"runs": [[7012071, 0, 3, 1, [1, 1, 2, 10]], [7012072, 0, 2, 0, [0, 0, 2, 10]]]}
    assert tower_run(between)["running"] is True
    # No marker shown: the floors' states, as before.
    assert tower_run({"runs": [[7012070, 0, 1, 0, [0, 0, 0, 0]]]})["running"] is True
    assert tower_run({"runs": []}) is None


def test_results_held_by_the_background_panel_are_read_before_the_climb() -> None:
    # The live case of 2026-12-13 (client 23940): a finished Normal climb's results not looked at;
    # every Hard floor opened the background status panel. Its results button, then the climb.
    held = {"started": 2, "scheduled": 2, "won": 2, "silverKeys": 0, "goldKeys": 1, "autoClimb": False,
            "gems": 0, "energy": 0}
    game = ClimbTower(gold=3, top={2: 71, 1: 2}, held=held)
    log = []
    steps = climb_run(game, log=log)
    assert ("backgroundStatus", (), "ResultClick") in game.pokes
    assert any(line.startswith("daily_climb_earlier_results started=2 won=2") for line in log)
    assert game.climbed and game.climbed[0][:2] == (7012072, 2) and game.gold == 0
    assert steps[-1]["status"] == "done"
    # A run still going there: left alone (never ended), nothing climbed, the reason said.
    game = ClimbTower(gold=3, top={2: 71, 1: 2}, busy=True)
    steps = climb_run(game)
    assert not game.climbed and (steps[-1]["status"], steps[-1]["reason"]) == ("skipped", "background_busy")
    assert game.stack[-1] == "towerMap"


def test_the_climb_needs_no_silver_key_and_stops_before_a_boss_floor() -> None:
    # The live case of 2026-12-13 (test account C): 3 gold keys, no silver key, Hard 78 next. The team
    # screen's start button with the box ticked climbs 78 and 79; 80 is a boss floor: the climb stops
    # there and the last key stays for it. The multi-battle button ("0 left") is never pressed.
    game = ClimbTower(gold=3, top={2: 77, 1: 0})
    log = []
    steps = climb_run(game, log=log)
    assert game.climbed == [(7012078, 2, 2)] and game.gold == 1 and game.top_floor == {2: 79, 1: 0}
    assert ("towerSelection", (), "StartBattle") in game.pokes
    assert not any(command == "PrepareAutoBattle" for _, _, command in game.pokes)
    assert any(line.startswith("daily_climb_start stage=7012078 difficulty=2 battles=2 keys=3") for line in log)
    assert any(line.startswith("daily_climb_unavailable stage=7012080 difficulty=2 reason=boss_no_team")
               for line in log)
    final = steps[-1]
    assert (final["status"], final["battles"], final["won"], final["keys"], final["reason"]) == (
        "done", 2, 2, 2, "boss_no_team")
    assert final["bossFloor"].startswith("困难 80层")


def test_no_gold_key_the_rule_off_or_the_box_locked_starts_nothing() -> None:
    steps = climb_run(ClimbTower(gold=0))
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "no_gold_keys")]
    assert climb_run(ClimbTower(), rules={"doomTowerClimb": {"enabled": False}}) == []
    game = ClimbTower(box_enabled=False)
    steps = climb_run(game)
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "auto_climb_locked")]
    assert not game.climbed and game.stack[-1] == "towerMap"


def test_the_auto_climb_box_is_ticked_when_off_and_read_again_before_the_start() -> None:
    game = ClimbTower(gold=2, box=False)
    climb_run(game)
    assert ("towerSelection", "Selected", True) in game.ticks
    assert game.climbed == [(7012071, 2, 2)]
    # A tick that does not take: the start button would start a battle in the foreground; not pressed.
    game = ClimbTower(gold=2, box=False, box_takes=False)
    steps = climb_run(game)
    assert not game.climbed and ("towerSelection", (), "StartBattle") not in game.pokes
    assert [(s["status"], s.get("reason")) for s in steps] == [("skipped", "auto_climb_off")]
    assert game.stack[-1] == "towerMap"


def test_a_climb_already_going_is_waited_out_then_the_keys_left_climb_on() -> None:
    game = ClimbTower(gold=4)
    game.climbs.append({"difficulty": 2, "start": 7012071, "total": 2, "began": 0.0, "fought": 0, "won": 0,
                        "lost": False, "results": None})
    steps = climb_run(game)
    assert game.climbed == [(7012073, 2, 2)] and game.gold == 0
    assert steps[-1]["keys"] == 4 and steps[-1]["won"] == 4


def test_the_climb_rules_defaults() -> None:
    assert daily_rules.defaults()["doomTowerClimb"] == {"enabled": True, "order": "hard", "failures": 5,
                                                        "afterFailures": "switch", "savedBossTeam": True}
    rule = daily_rules.normalize({"schema": daily_rules.SCHEMA, "doomTowerClimb": {
        "order": "up", "failures": 99, "enabled": False, "afterFailures": "jump"}})["doomTowerClimb"]
    assert rule == {"enabled": False, "order": "hard", "failures": 10, "afterFailures": "switch", "savedBossTeam": True}
    # Saved before 2026-12-18: the first difficulty kept.
    assert daily_rules.normalize({"doomTowerClimb": {"order": "normal_first"}})["doomTowerClimb"]["order"] == "normal"
    assert daily_rules.normalize({"doomTowerClimb": {"order": "hard_first"}})["doomTowerClimb"]["order"] == "hard"
    # "Stop" saved with this schema is kept; saved before schema 3 (stop was the default then) it
    # becomes switch (the user, 2026-12-19: "尝试后判定为失败，可以换难度继续").
    rule = daily_rules.normalize({"schema": daily_rules.SCHEMA, "doomTowerClimb": {"afterFailures": "stop"}})
    assert rule["doomTowerClimb"]["afterFailures"] == "stop" and rule["schema"] == 3
    rule = daily_rules.normalize({"schema": 2, "factionWars": {"retries": 3},
                                  "doomTowerClimb": {"afterFailures": "stop"}})
    assert rule["doomTowerClimb"]["afterFailures"] == "switch" and rule["factionWars"]["retries"] == 3


def test_a_press_refused_for_screens_read_a_moment_early_is_looked_at_again() -> None:
    # test account A 2026-12-19, the first look of the day: only the village read while the dungeon stage
    # list was still open; its battle button refused "not_on_village" for both difficulties and the
    # step said "tower_done". Now the screens are read again and the climb goes on.
    class Stale(ClimbTower):
        early = 1

        def state(self):
            answer = super().state()
            if self.early:
                self.early -= 1
                answer["screens"] = {name: age for name, age in answer["screens"].items() if name != "dungeonStages"}
            return answer

    game = Stale(gold=3)
    game.stack = ["village", "dungeonStages"]
    game.shown[1] = 0.0
    log = []
    nav = Navigator(game.ask, log=log.append, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    climb = DailyClimb({}, nav=nav, sleep=game.sleep, clock=game.clock, log=log.append)
    steps = climb.start() + climb.finish()
    assert game.climbed == [(7012071, 2, 3)] and steps[-1]["status"] == "done"
    assert any(line.startswith("daily_ui_stale_screen front=village reason=not_on_village") for line in log)
    # Refused every time: the step says why, never "tower_done".
    game = Stale(gold=3)
    game.early = 99
    game.stack = ["village", "dungeonStages"]
    game.shown[1] = 0.0
    steps = climb_run(game)
    assert (steps[-1]["status"], steps[-1]["reason"]) == ("skipped", "not_on_village") and not game.climbed


def test_the_agent_starts_a_multi_battle_only_with_its_gem_options_off() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    body = source[source.index("void probe_ui(const BonusRequest& request, int mode) {"):]
    body = body[:body.index("\nvoid press_ui(")]
    guard = body.index('return finish("rejected", "gem_option_on");')
    assert body.index('name.rfind("OnStart", 0) == 0') < guard < body.index("model.invoke(invoke, command);")
    assert '"_autoBuyEnergy"' in body and '"_autoBuyFortressKeys"' in body
    # A poke never runs anything that buys; a tick never switches a buying option on.
    assert '"Buy", "buy", "Purchase", "Gem", "Refill", "Pay", "Offer", "Sell", "Delete", "Remove"' in body
    assert 'return finish("rejected", "refused_value");' in body

class SavedBoss(ClimbTower):
    outcome = 1
    attempts_boss = 0
    filled = True

    def context(self, screen, path):
        if screen == "towerSelection":
            if path == [12]:
                return {"values": {"TeamPower": "200K"}, "children": [{"i": 2, "name": "Squad", "count": 5}]}
            if path[:2] == [12, 2]:
                return {"values": {"Filled": self.filled}}
            if not path:
                page = super().context(screen, path)
                page["children"].append({"i": 12, "name": "MySquad"})
                page["values"]["BattleButtonEnabled"] = True
                return page
        if screen == "towerResult":
            return {"class": "BattleFinishDoomTowerDialogContext", "commands": ["OnWorldPressed"],
                    "values": {"BattleResultType": self.outcome}}
        return super().context(screen, path)

    def act(self, screen, path, command):
        if screen == "towerSelection" and command == "StartBattle" and self.selection % 1000 in BOSSES:
            assert not self.box and self.gold and self.filled
            self.attempts_boss += 1
            self.pop()
            if self.outcome == 1:
                self.gold -= 1
                self.top_floor[self.difficulty] += 1
            self.push("towerResult")
        elif screen == "towerResult" and command == "OnWorldPressed":
            self.pop()
        else:
            super().act(screen, path, command)


def test_saved_boss_team_single_foreground_then_climb_on():
    game = SavedBoss(gold=3, top={2: 69})
    final = climb_run(game)[-1]
    assert game.attempts_boss == 1 and game.climbed == [(7012071, 2, 2)]
    assert final["won"] == final["keys"] == 3 and game.gold == 0
    game = SavedBoss(gold=2, top={2: 68})
    final = climb_run(game)[-1]
    assert game.attempts_boss == 1 and game.gold == 0 and final["won"] == 2


def test_lost_boss_is_not_retried_on_resume_or_a_later_pass():
    game = SavedBoss(gold=3, top={2: 69})
    game.outcome = 2
    attempts = {}
    for reason in ("boss_defeat", "boss_attempted"):
        nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock)
        climb = DailyClimb({}, nav=nav, sleep=game.sleep, clock=game.clock)
        climb.boss_attempts = attempts
        assert climb.start()[-1]["reason"] == reason
    assert game.gold == 3 and not game.climbed and game.attempts_boss == 1


def test_boss_never_starts_disabled_empty_or_with_locked_climb():
    for enabled, filled, locked, reason in [(False, True, False, "boss_floor_first"),
                                            (True, False, False, "boss_no_team"),
                                            (True, True, True, "auto_climb_on")]:
        game = SavedBoss(gold=3, top={2: 69}, box_enabled=not locked)
        game.filled = filled
        assert climb_run(game, {"doomTowerClimb": {"savedBossTeam": enabled}})[-1]["reason"] == reason
        assert game.attempts_boss == 0 and game.gold == 3 and not game.climbed
