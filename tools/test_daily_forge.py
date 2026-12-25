"""The forge quests (daily_resources.forge): a fake forge driven through daily_ui's presses."""
from __future__ import annotations

import random
from pathlib import Path

from daily_resources import FORGE_BOOSTER, FORGE_PERCEPTION, FORGE_RESILIENCE, DailyResources
from daily_ui import (CLOSE, FORGE_BOOSTER as FORGE_BOOSTER_PRESS, FORGE_BOOSTER_OFF, FORGE_BOOSTER_SLOT,
                      FORGE_BOOSTERS_BACK, FORGE_CRAFT, FORGE_RANK, FORGE_SET, HOME, REQUEST_UI_PRESS,
                      REQUEST_UI_STATE, SCREEN_KIND, VILLAGE_BUILDING, Navigator)

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}
SETS = (37, 38, 1)
VARIATIONS = (10, 20, 30)


class Forge:
    """A fake game with a forge: sets, their star ranges (a recipe each), boosters and the Craft button."""

    def __init__(self, quests, *, held=None, allowed=None, boosters=None, chosen_booster=0, room=True,
                 warning=False, open_unseen=False):
        # open_unseen: the forge already open and its Craft button unseen (an agent loaded meanwhile).
        self.opens = 0
        self.open_unseen = open_unseen
        self.quests = {q["questId"]: dict(q) for q in quests}
        # Recipe id = set * 100 + variation; payable by default only from 20 up (10 lacks materials).
        self.held = held if held is not None else {(s, v): v >= 20 for s in SETS for v in VARIATIONS}
        self.allowed = allowed if allowed is not None else {(s, v): True for s in SETS for v in VARIATIONS}
        # Boosters [id, charm type, held, chosen, blocked]; listed once the boosters tab was opened.
        self.boosters = [list(entry) for entry in (boosters if boosters is not None else
                                                   [[1, 1, 2, 0, 0], [2, 2, 5, 0, 0], [3, 3, 9, 0, 1]])]
        for entry in self.boosters:
            entry[3] = 1 if entry[0] == chosen_booster else 0
        self.listed = bool(chosen_booster)
        self.room, self.warning = room, warning
        self.set, self.variation, self.tab, self.category = 0, 0, 0, 0
        self.stack = ["village", "forge"] if open_unseen else ["village"]
        self.shown = {0: 0.0, 1: 0.0}
        self.now = 0.0
        self.presses, self.crafted = [], []

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def push(self, name):
        self.stack.append(name)
        self.shown[len(self.stack) - 1] = self.now

    def bump(self, prototype):
        for quest in self.quests.values():
            if quest["prototypeId"] == prototype and quest["status"] == "open":
                quest["done"] += 1
                if quest["done"] >= quest["required"]:
                    quest["status"] = "claimable"

    def recipe(self):
        return self.set * 100 + self.variation if self.set and self.variation else 0

    def chosen(self):
        return sum(1 for entry in self.boosters if entry[3])

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_UI_STATE:
            screens = {name: int((self.now - self.shown[index]) * 1000) for index, name in enumerate(self.stack)}
            answer = {"status": "captured", "battle": {"active": False}, "screens": {**screens, "villageMain": 0}}
            if "forge" in self.stack:
                seen = not self.open_unseen or self.opens >= 1
                if seen:
                    answer["screens"]["forgeCraft"] = 0
                # A slot's count: how many of its chosen kind the account holds (the game, 2026-12-11).
                slots = [[kind, next((entry[2] for entry in self.boosters if entry[1] == kind and entry[3]), 0)]
                         for kind in (1, 2, 3)]
                answer["forge"] = {
                    "tab": self.tab, "category": self.category, "busy": False, "recipe": self.recipe(),
                    "sets": [[s, 1 if s == self.set else 0, 3] for s in SETS],
                    "ranks": [[v, 1 if v == self.variation else 0, 1] for v in VARIATIONS] if self.set else [],
                    "boosters": [list(entry) for entry in self.boosters] if self.listed else [],
                    "slots": slots, "chosenBoosters": self.chosen(),
                    "recipes": [[s * 100 + v, s, v, 1 if self.allowed[(s, v)] else 0, 1 if self.held[(s, v)] else 0]
                                for s in SETS for v in VARIATIONS],
                    "price": {"601": 10, "2": 1000} if self.recipe() else {}, "room": self.room}
                if seen:
                    answer["forge"]["craft"] = {"enough": True}
            if self.stack[-1] == "messageBox":
                answer["messageBox"] = {"marketBuy": False, "sell": False, "buttons": ["cancel", "continue"]}
            return answer
        assert kind == REQUEST_UI_PRESS
        button, argument = ids[0], ids[1] - 1
        top = self.stack[-1]
        self.presses.append((button, argument, top))
        if button == VILLAGE_BUILDING and top == "village" and argument == 4:
            self.push("forge")
            self.opens += 1
        elif button == HOME:
            self.stack = ["village"]
        elif button == CLOSE and KIND_NAME[argument] == top:
            self.stack.pop()
        elif button == FORGE_SET and top == "forge" and argument in SETS:
            self.set, self.variation = argument, 30  # the game keeps a star range chosen: the top one here
        elif button == FORGE_RANK and top == "forge" and self.set and argument in VARIATIONS:
            self.variation = argument
        elif button == FORGE_BOOSTER_SLOT and top == "forge":
            self.tab, self.listed, self.category = 1, True, argument
        elif button == FORGE_BOOSTERS_BACK and top == "forge" and self.tab == 1:
            self.tab = 0
        elif button == FORGE_BOOSTER_PRESS and top == "forge":
            entry = next(entry for entry in self.boosters if entry[0] == argument)
            if entry[3] or entry[4] or entry[2] <= 0 or self.chosen():
                return {"status": "rejected", "reason": "booster_refused"}
            entry[3] = 1
        elif button == FORGE_BOOSTER_OFF and top == "forge":
            entry = next(entry for entry in self.boosters if entry[0] == argument)
            if not entry[3]:
                return {"status": "rejected", "reason": "booster_not_chosen"}
            entry[3] = 0
        elif button == FORGE_CRAFT and top == "forge":
            boosters = ids[2] - 1
            key = (self.set, self.variation)
            if argument != self.recipe() or boosters != self.chosen() or not self.allowed[key] or not self.held[key]:
                return {"status": "rejected", "reason": "craft_refused"}
            if self.warning:
                self.push("messageBox")
                return {"status": "pressed"}
            used = [entry[0] for entry in self.boosters if entry[3]]
            for entry in self.boosters:
                if entry[3]:
                    entry[2] -= 1
                    entry[3] = 0
            self.crafted.append((argument, used))
            self.bump({37: FORGE_RESILIENCE, 38: FORGE_PERCEPTION}.get(self.set, 0))
            if used:
                self.bump(FORGE_BOOSTER)
            self.push("prizeInfo")
        else:
            return {"status": "rejected", "reason": f"not_on_{top}"}
        return {"status": "pressed"}

    def read_board(self):
        return {"status": "captured", "daily": [], "advanced": list(self.quests.values())}


def quest(quest_id, prototype, done=0, required=1):
    return {"questId": quest_id, "prototypeId": prototype, "name": f"q{prototype}", "done": done, "required": required,
            "status": "open", "plan": "rule"}


def run(game, log=None, rules=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(3))
    resources = DailyResources(game.ask, game.read_board, rules, nav=nav, sleep=game.sleep, clock=game.clock,
                               log=(log.append if log is not None else lambda line: None))
    return resources.run(game.read_board())


def test_a_set_quest_crafts_one_piece_of_its_set_at_the_lowest_payable_star_range_without_boosters() -> None:
    game = Forge([quest(1, FORGE_RESILIENCE)], chosen_booster=2)
    log = []
    results = run(game, log)
    assert [r["status"] for r in results] == ["done"]
    assert game.crafted == [(3720, [])]  # set 37, 20 (10 is not payable), no booster
    assert (FORGE_BOOSTER_OFF, 2, "forge") in game.presses  # a booster put in before is taken out
    assert game.stack == ["village", "forge"]  # the crafted piece's overlay was closed
    assert [line for line in log if line.startswith("daily_resource_spend kind=forge")] == [
        "daily_resource_spend kind=forge set=37 recipe=3720 variation=20 boosters=0 price={601: 10, 2: 1000}"]


def test_the_booster_quest_crafts_an_open_set_quests_set_with_exactly_one_booster_once_for_both() -> None:
    game = Forge([quest(1, FORGE_PERCEPTION), quest(2, FORGE_BOOSTER)])
    results = run(game)
    assert {r["kind"]: r["status"] for r in results} == {"forgeBooster": "done", "forgeSet": "done"}
    # One craft: set 38 with the booster held most that is not blocked (id 2: 5 held; id 3 is blocked).
    assert game.crafted == [(3820, [2])]
    slot = game.presses.index((FORGE_BOOSTER_SLOT, 2, "forge"))
    use = game.presses.index((FORGE_BOOSTER_PRESS, 2, "forge"))
    back = game.presses.index((FORGE_BOOSTERS_BACK, 0, "forge"))
    craft = game.presses.index((FORGE_CRAFT, 3820, "forge"))
    assert slot < use < back < craft


def test_without_payable_materials_or_boosters_nothing_is_crafted() -> None:
    unpaid = Forge([quest(1, FORGE_RESILIENCE)], held={(s, v): False for s in SETS for v in VARIATIONS})
    assert [(r["status"], r["reason"]) for r in run(unpaid)] == [("skipped", "not_enough_materials")]
    gems = Forge([quest(1, FORGE_RESILIENCE)], allowed={(s, v): False for s in SETS for v in VARIATIONS})
    assert [(r["status"], r["reason"]) for r in run(gems)] == [("failed", "not_forge_materials")]
    none = Forge([quest(1, FORGE_BOOSTER)], boosters=[[3, 3, 9, 0, 1], [4, 1, 0, 0, 0]])
    assert [(r["status"], r["reason"]) for r in run(none)] == [("skipped", "no_boosters")]
    full = Forge([quest(1, FORGE_RESILIENCE)], room=False)
    assert [(r["status"], r["reason"]) for r in run(full)] == [("skipped", "storage_full")]
    for game in (unpaid, gems, none, full):
        assert not game.crafted and all(press[0] != FORGE_CRAFT for press in game.presses)


def test_a_craft_button_never_seen_is_found_by_opening_the_forge_again_once() -> None:
    # 2026-12-11 live: the forge open while the agent loaded showed no Craft button until reopened.
    game = Forge([quest(1, FORGE_RESILIENCE)], open_unseen=True)
    assert [r["status"] for r in run(game)] == ["done"] and game.crafted == [(3720, [])]
    presses = [(button, argument) for button, argument, _ in game.presses]
    assert presses.index((HOME, 0)) < presses.index((VILLAGE_BUILDING, 4)) < presses.index((FORGE_CRAFT, 3720))
    # Still none after opening again: stopped, nothing crafted.
    game = Forge([quest(1, FORGE_RESILIENCE)], open_unseen=True)
    game.opens = -5  # never seen
    assert [(r["status"], r["reason"]) for r in run(game)] == [("failed", "no_craft_button")]
    assert not game.crafted


def test_a_question_after_craft_is_closed_never_answered() -> None:
    game = Forge([quest(1, FORGE_RESILIENCE)], warning=True)
    results = run(game)
    assert [(r["status"], r["reason"]) for r in results] == [("failed", "forge_question")]
    assert (CLOSE, SCREEN_KIND["messageBox"], "messageBox") in game.presses and not game.crafted


def test_the_agent_crafts_one_piece_with_forge_materials_and_silver_only() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    body = source[source.index("        case kUiPressForgeSet:"):]
    body = body[:body.index("        case kUiPressAscendSlider:")]
    craft = body.index('press_command(model, button, "TryCraft")')
    for guard in ('"craft_running"', '"other_recipe"', '"booster_missing"', '"not_forge_materials"',
                  '"not_enough_materials"', '"storage_full"'):
        assert body.index(guard) < craft, guard
    # One booster at most, only one held that is not blocked; never the multiple or quick craft.
    assert '"boosters_chosen"' in body and '"booster_blocked"' in body and '"no_boosters"' in body
    assert "MultipleCraft" not in body and "QuickCraft" not in body
    price = source[source.index("ForgePrice forge_price("):]
    price = price[:price.index("\n}\n")]
    assert "type != kResourceSilver && !forge_material(type)" in price
    assert "return (type >= 601 && type <= 699) || (type >= 6900 && type <= 6999);" in source
