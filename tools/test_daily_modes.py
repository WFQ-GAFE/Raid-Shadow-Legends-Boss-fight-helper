"""Cursed City and the Grim Forest (daily_modes): a fake game driven through the generic view probes and
pokes, as the steps went on a live account (test account B, 2026-12-15)."""
from __future__ import annotations

import random

import daily_battles
import daily_rules
import daily_modes
from daily_modes import (CC_HUD, CC_MAP, CC_RESULT, CC_SELECTION, CURSED_CITY, FF_CARDS, FF_HUD, FF_LEVEL_UP,
                         FF_MAP, FF_RESULT, FF_ROLL, FF_SELECTION, GRIM_FOREST, DailyModes, card_rank, hero_rank,
                         moves)
from daily_ui import (HOME, REQUEST_UI_POKE, REQUEST_UI_PRESS, REQUEST_UI_PROBE, REQUEST_UI_STATE, SCREEN_KIND,
                      VILLAGE_BATTLE, Navigator, class_hash)

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}
BATTLE = 40.0  # seconds of the fake clock a battle takes


def hero(name, grade=6, level=60, rarity=4, ascend=6):
    return {"name": name, "grade": grade, "level": level, "rarity": rarity, "ascend": ascend}


class Game:
    """A fake client with Cursed City and the Grim Forest. `stages`: Cursed City items
    (id, type, state, label, team power or None); `slots`: forest items (type, state, frame, zone, label);
    `heroes`: the deck (40), of which `rolled` are rolled for each battle."""

    def __init__(self, *, quest=None, stages=None, slots=None, heroes=None, rolled=None, wins=lambda label: True,
                 replay_counts=True, deck=True, energy=30, level_every=1, cards=None, extra_window=None,
                 city_keys=3, boss_state=1, boss_team="300.75K", day_keys=0, loss_costs_key=False,
                 hard_stages=None, difficulty=1, hard_open=True, start_errors=0, rebuilds=0,
                 hard_slots=None, forest_difficulty=1, forest_hard_open=True, hard_deck=None,
                 auto_box=True, auto_box_locked=False, becomes=None, city_heroes=None, city_refuses=()):
        self.quest = quest
        # Cursed City's map per difficulty (1 Normal, 2 Hard), the HUD's SelectedDifficulty.
        self.maps = {1: [list(stage) for stage in stages or []], 2: [list(stage) for stage in hard_stages or []]}
        self.difficulty, self.hard_open, self.difficulties_set = difficulty, hard_open, []
        self.start_errors, self.pending_start = start_errors, None  # starts that fail (a network blip)
        self.rebuilds = rebuilds  # map item reads after a battle that find the list being rebuilt
        # The forest's map per difficulty (1 Normal, 2 Hard), its dropdown's SelectedDifficulty, the decks.
        self.forest = {1: [list(slot) for slot in slots or []], 2: [list(slot) for slot in hard_slots or []]}
        self.forest_difficulty, self.forest_hard_open, self.forest_set = forest_difficulty, forest_hard_open, []
        self.decks = {1: deck, 2: deck if hard_deck is None else hard_deck}
        # The team screens' auto battle box (ticked or not, a player may change it or not); each start's.
        self.auto_box, self.auto_box_locked, self.started_auto = auto_box, auto_box_locked, []
        self.opened = []  # the slots that are no battle, opened for one energy each
        self.becomes, self.changed = dict(becomes or {}), []  # empty slots that turn into something else
        self.deck = heroes or [hero(f"h{index}", level=50 + index % 11, rarity=3 + index % 3) for index in range(40)]
        self.rolled_set = rolled if rolled is not None else list(range(0, 40, 2))[:20]
        self.wins, self.replay_counts, self.deck_set = wins, replay_counts, deck
        self.energy, self.level_every = energy, level_every
        self.cards = cards or [(3, 1, "奥术守护"), (3, 1, "白鹿恩宠"), (2, 3, "暴力风暴")]
        self.extra_window = extra_window
        self.extra_closed = 0
        self.tracked = ["village"]
        self.views: list[str] = []
        self.now = 0.0
        self.battle_end = None
        self.pokes, self.battles, self.chosen, self.rolls = [], [], [], 0
        self.states: dict[int, int] = {}
        self.cursor = None
        self.selected_stage = None
        self.card_selected = None
        self.wins_count = 0
        # Cursed City's main boss (state 1 opened, 2 beaten; never played) and its eclipse keys; the
        # day's keys (8 a day): a new stage won takes one (a lost one as `loss_costs_key` says).
        self.city_keys, self.boss_state, self.boss_team = city_keys, boss_state, boss_team
        self.day_keys, self.loss_costs_key = day_keys, loss_costs_key
        # Cursed City's team screen list: only heroes the stage allows, strongest first (live test account A
        # 2026-12-20); names the team does not take (a slot's own condition); what went in, per screen.
        self.city_heroes = city_heroes or []
        self.city_refuses, self.city_added, self.city_teams = set(city_refuses), [], []

    @property
    def stages(self):
        return self.maps[self.difficulty]

    @property
    def slots(self):
        return self.forest[self.forest_difficulty]

    # -- clock and board -----------------------------------------------------------------------
    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def read_board(self):
        return {"advanced": [dict(self.quest)] if self.quest else []}

    def credit(self):
        if not self.quest or self.quest["status"] != "open":
            return
        self.quest["done"] = min(self.quest["required"], self.quest["done"] + 1)
        if self.quest["done"] >= self.quest["required"]:
            self.quest["status"] = "claimable"

    # -- views ---------------------------------------------------------------------------------
    def view_list(self):
        return ["UserResourceContext", "AllianceLogoSymbolContext", *self.views]

    def show(self, name):
        if name not in self.views:
            self.views.append(name)

    def hide(self, name):
        if name in self.views:
            self.views.remove(name)

    def screens(self):
        if any(name.startswith(("CursedCity", "FoggyForest", "HeroesSelection", "BattleFinish")) for name in self.views):
            return {}
        return {name: 5000 for name in self.tracked}

    def state(self):
        active = self.battle_end is not None and self.now < self.battle_end
        if self.battle_end is not None and not active:
            self.finish_battle()
        return {"status": "captured", "battle": {"active": active}, "screens": self.screens()}

    # -- contexts ------------------------------------------------------------------------------
    def auto_context(self):
        return {"class": "AutoBattleCheckboxContext", "commands": [],
                "values": {"Selected": self.auto_box, "Enabled": True, "Interactable": not self.auto_box_locked},
                "children": []}

    def pool_item(self, index):
        member = self.deck[index]
        state = self.states.get(index, 3)
        return {"class": "SelectableHeroAvatarContext", "commands": ["BeginDrag", "EndDrag"],
                "values": {"AvatarState": state, "LockType": 24 if state == 3 else -1,
                           "SelectedByKey": self.cursor == index},
                "children": [{"i": 0, "name": "Avatar", "context": {
                    "class": "HeroAvatarContext", "commands": ["OnClick"],
                    "values": {"Name": member["name"], "Level": member["level"], "Rarity": member["rarity"],
                               "Grade": member["grade"], "AscendGrade": member["ascend"]}}}]}

    def context(self, view, path):
        if view == "MessageBoxContext":
            if not path:
                return {"class": view, "commands": ["OutOfFrameClick", "CrossAction", "CopyErrorInfo"],
                        "values": {"TitleText": "连接错误", "ErrorData": "GameCmd [ CmdException t:CreateBattle ]"},
                        "children": [{"i": 0, "name": "CheckBox"}, {"i": 1, "name": "Buttons", "count": 2}]}
            return {"class": "MessageBoxButtonContext", "commands": ["OnClick"],
                    "values": {"Type": path[1], "Title": ["继续", "再次尝试"][path[1]]}, "children": []}
        if view == CC_HUD:
            if not path:
                return {"class": view, "commands": ["Close"], "values": {"SelectedDifficulty": self.difficulty},
                        "children": [{"i": 0, "name": "Resources"},
                                     {"i": 4, "name": "DifficultyDropdownItems", "count": 2 if self.hard_open else 1}]}
            if len(path) == 2 and path[0] == 4:
                return {"class": "MapDifficultyDropdownItemContext", "values": {"IsNewDifficultyLevel": False},
                        "children": []}
            if path == [0]:
                return {"class": "CursedCityUserResourcesContext", "values": {},
                        "children": [{"i": 0, "name": "CursedCityKeys"}, {"i": 1, "name": "List", "count": 1}]}
            if path == [0, 1, 0]:
                return {"class": "UserResourceContext", "values": {
                    "IconUrl": "UI/ResourceIcons/CursedCity_Key", "Value": f"{self.day_keys}/8", "CanAddResource": True},
                    "children": []}
            if path == [0, 0]:
                return {"class": "ResourceCounterContext", "commands": ["OnAddClick"],
                        "values": {"MaxValue": 3, "CurrentValue": self.city_keys, "Value": f"{self.city_keys}/3"}}
        if view == CC_MAP:
            if not path:
                return {"class": view, "commands": [], "values": {},
                        "children": [{"i": 0, "name": "MainBoss"}, {"i": 2, "name": "Items", "count": len(self.stages)}]}
            if path == [0]:  # the main boss
                return {"class": "CursedCityMapItemContext", "commands": ["OpenSelectionDialog"],
                        "values": {"Id": 1, "Type": 4, "State": self.boss_state, "Label": f"{self.city_keys}/3"},
                        "children": []}
            if len(path) == 2 and path[0] == 2:
                stage_id, kind, state, label = self.stages[path[1]][:4]
                return {"class": "CursedCityMapItemContext", "commands": ["OpenSelectionDialog"],
                        "values": {"Id": stage_id, "Type": kind, "State": state, "Label": label}, "children": []}
        if view == CC_SELECTION:
            if not path:
                return {"class": view, "commands": ["Close", "StartBattle"],
                        "values": {"BattleButtonEnabled": True, "HeaderText": "Amius" if self.selected_stage == "boss" else ""},
                        "children": [{"i": 2, "name": "PickingCollection"}, {"i": 7, "name": "MySquad"},
                                     {"i": 9, "name": "AutoBattleCheckbox"}]}
            if path == [9]:
                return self.auto_context()
            if path == [2]:
                return {"class": "PickingCollectionContext",
                        "commands": ["MoveHeroSelectionRight", "MoveHeroSelectionLeft", "MoveHeroSelectionBottom",
                                     "MoveHeroSelectionTop", "AddSelectedHero"], "values": {},
                        "children": [{"i": 0, "name": "MyHeroesCollections", "count": len(self.city_heroes)}]}
            if len(path) == 3 and path[:2] == [2, 0]:
                hero = self.city_heroes[path[2]]
                return {"class": "SelectableHeroAvatarContext", "commands": ["BeginDrag", "EndDrag"],
                        "values": {"AvatarState": 1 if path[2] in self.city_added else 0, "LockType": -1,
                                   "SelectedByKey": self.cursor == path[2]},
                        "children": [{"i": 0, "name": "Avatar", "context": {
                            "class": "HeroAvatarContext", "commands": ["OnClick"],
                            "values": {"Name": hero["name"], "InStorage": hero["storage"]}}}]}
            if path == [7]:
                power = self.boss_team if self.selected_stage == "boss" else self.stages[self.selected_stage][4]
                if not power and self.city_added:
                    power = f"{len(self.city_added) * 60}K"
                return {"class": "HeroesSquadContext`1", "commands": [], "values": {"SquadSize": 5, "TeamPower": power},
                        "children": [{"i": 3, "name": "Squad", "count": 5}]}
            if len(path) == 3 and path[:2] == [7, 3]:  # a slot: a kept team fills five (or the 6th field's count)
                return {"class": "HeroSlotContext", "commands": [], "values": {"Filled": path[2] < self.city_filled()},
                        "children": []}
        if view in (CC_RESULT, FF_RESULT) and not path:
            return {"class": view, "commands": ["Close", "OnWorldPressed", "OnRestartPressed"],
                    "values": {"BattleResultType": 1 if self.last_won else 2, "StageName": self.last_label},
                    "children": []}
        if view == FF_HUD:
            if not path:
                return {"class": view, "commands": ["Close", "TeamDecksClick"],
                        "values": {"DeckSetUpped": self.decks[self.forest_difficulty]},
                        "children": [{"i": 0, "name": "Resources"}, {"i": 1, "name": "DifficultyDropdown"},
                                     {"i": 2, "name": "Progress"}]}
            if path == [1]:
                return {"class": "FoggyForestDifficultyDropdownContext", "commands": [],
                        "values": {"HasIndicator": False, "SelectedDifficulty": self.forest_difficulty},
                        "children": [{"i": 0, "name": "Items", "count": 2 if self.forest_hard_open else 1}]}
            if len(path) == 3 and path[:2] == [1, 0]:
                return {"class": "MapDifficultyDropdownItemContext", "commands": [], "values": {}, "children": []}
            if path == [0]:
                return {"class": "FoggyForestUserResourcesContext", "values": {},
                        "children": [{"i": 0, "name": "Resources"}]}
            if path == [0, 0]:
                return {"class": "UserResourcesContext", "values": {}, "children": [{"i": 0, "name": "", "count": 2}]}
            if path == [0, 0, 0, 0]:
                return {"class": "UserResourceContext", "values": {"IconUrl": "UI/ResourceIcons/FoggyForest_Energy",
                                                                    "Value": f"{self.energy}/30"}}
            if path == [0, 0, 0, 1]:
                return {"class": "UserResourceContext", "values": {"IconUrl": "UI/ResourceIcons/FoggyForest_Hard_Gold",
                                                                    "Value": "1,370"}}
        if view == FF_MAP:
            if not path:
                return {"class": view, "commands": [], "values": {},
                        "children": [{"i": 0, "name": "MainBoss"}, {"i": 1, "name": "Items", "count": len(self.slots)}]}
            if len(path) == 2 and path[0] == 1:
                kind, state, frame, zone, label = self.slots[path[1]][:5]
                return {"class": "FoggyForestMapItemContext", "commands": ["OnClick"],
                        "values": {"Type": kind, "State": state, "FrameColor": frame, "Zone": zone, "Label": label,
                                   "IsSkull": False}, "children": []}
        if view == FF_SELECTION:
            if not path:
                return {"class": view, "commands": ["Close", "StartBattle", "TryRollHeroes", "OpenRollHeroes"],
                        "values": {"BattleButtonEnabled": True},
                        "children": [{"i": 2, "name": "PickingCollection"}, {"i": 7, "name": "MySquad"},
                                     {"i": 9, "name": "AutoBattleCheckbox"}]}
            if path == [9]:
                return self.auto_context()
            if path == [2]:
                return {"class": "PickingCollectionContext",
                        "commands": ["MoveHeroSelectionRight", "MoveHeroSelectionLeft", "MoveHeroSelectionBottom",
                                     "MoveHeroSelectionTop", "AddSelectedHero"], "values": {},
                        "children": [{"i": 0, "name": "MyHeroesCollections", "count": len(self.deck)}]}
            if len(path) == 3 and path[:2] == [2, 0]:
                return self.pool_item(path[2])
            if path == [7]:
                team = sum(1 for state in self.states.values() if state == 1)
                return {"class": "HeroesSquadContext`1", "values": {"SquadSize": 5,
                                                                     "TeamPower": f"{team * 50}K" if team else None}}
        if view == FF_ROLL and not path:
            return {"class": view, "commands": ["Close", "TryRollHeroes"], "values": {"RefreshCount": 3}}
        if view == FF_LEVEL_UP and not path:
            return {"class": view, "commands": ["Close"], "values": {"Level": 14}}
        if view == FF_CARDS:
            if not path:
                return {"class": view, "commands": ["Close", "Collect"], "values": {"CardSelected": self.card_selected is not None},
                        "children": [{"i": 0, "name": "Cards"}, {"i": 1, "name": "Stats"}]}
            if path == [0]:
                return {"class": "SelectableContextList`1", "values": {"ItemsCount": 3},
                        "children": [{"i": 0, "name": "List", "count": len(self.cards)}]}
            if len(path) == 3 and path[:2] == [0, 0]:
                rarity, rank, name = self.cards[path[2]]
                return {"class": "SimpleSelectableContextListItem`1", "commands": ["Click"], "values": {"Allowed": True},
                        "children": [{"i": 0, "name": "InnerContext", "context": {
                            "class": "FoggyForestLevelUpCardContext", "values": {},
                            "children": [{"i": 0, "name": "Avatar", "context": {
                                "class": "FoggyForestCardAvatarContext",
                                "values": {"Rarity": rarity, "Rank": rank, "Name": f"<color=#4FAEFD>x</color>\r\n{name}"}}}]}}]}
        if view == self.extra_window and not path:
            return {"class": view, "commands": ["Close", "Choose"], "values": {}}
        return None

    def city_kept(self):
        stage = None if self.selected_stage == "boss" else self.stages[self.selected_stage]
        return 0 if stage is None or not stage[4] else (stage[5] if len(stage) > 5 else 5)

    def city_filled(self):
        return self.city_kept() + len(self.city_added)

    # -- actions -------------------------------------------------------------------------------
    def act(self, view, path, command):
        self.pokes.append((view, tuple(path), command))
        if view == "battleMenu" and command == "OnClick":
            child = {8: "cc", 10: "ff"}[path[0]]
            self.views += [CC_HUD, CC_MAP] if child == "cc" else [FF_HUD, FF_MAP]
        elif view == CC_MAP and command == "OpenSelectionDialog":
            self.selected_stage = "boss" if path == [0] else path[1]
            self.cursor, self.city_added = None, []  # a team screen opens without the list's cursor
            self.show(CC_SELECTION)
        elif view == CC_SELECTION and command.startswith("MoveHeroSelection"):
            step = {"Right": 3, "Left": -3, "Bottom": 1, "Top": -1}[command[len("MoveHeroSelection"):]]
            self.cursor = 0 if self.cursor is None else min(len(self.city_heroes) - 1, max(0, self.cursor + step))
        elif view == CC_SELECTION and command == "AddSelectedHero":
            hero = self.city_heroes[self.cursor]
            if (self.cursor not in self.city_added and hero["name"] not in self.city_refuses
                    and self.city_filled() < 5):
                self.city_added.append(self.cursor)
        elif view in (CC_SELECTION, FF_SELECTION) and command == "Close":
            self.hide(view)
        elif view in (CC_SELECTION, FF_SELECTION) and command == "StartBattle" and self.start_errors:
            self.start_errors -= 1  # the server never got it: the connection error box instead
            self.pending_start = view
            self.show("MessageBoxContext")
        elif view == "MessageBoxContext":
            assert (path, command) == ([1, 1], "OnClick"), (path, command)  # 再次尝试 only
            self.hide(view)
            self.battle_end = self.now + BATTLE
            self.battle_view = self.pending_start
        elif view in (CC_SELECTION, FF_SELECTION) and command == "StartBattle":
            if view == CC_SELECTION:
                assert self.city_filled() == 5, "a Cursed City battle with a team short of five"
                self.city_teams.append([self.city_heroes[index]["name"] for index in self.city_added])
            self.battle_end = self.now + BATTLE
            self.battle_view = view
            self.started_auto.append(self.auto_box)
        elif view in (CC_RESULT, FF_RESULT) and command == "OnWorldPressed":
            self.hide(view)
            if view == FF_RESULT and self.last_won:
                if self.extra_window:
                    self.show(self.extra_window)
                elif self.level_every and self.wins_count % self.level_every == 0:
                    self.show(FF_LEVEL_UP)
        elif view == self.extra_window and command == "Close":
            self.hide(view)
            self.extra_closed += 1
        elif view in (CC_HUD, FF_HUD) and command == "Close":
            self.views = []
        elif view == FF_MAP and command == "OnClick" and self.slots[path[1]][0] not in (1, 2, 3, 4, 5, 6):
            # A slot that is no battle (live on test account C 2026-12-19): one energy, passed, counted.
            slot = self.slots[path[1]]
            if slot[4] in self.becomes and slot[1] == 3:
                # The game's notice "empty slot becomes a chest / an enemy": no energy, still open
                # (test account C: EE22 became a small chest, opened for one energy the next time).
                slot[0] = self.becomes.pop(slot[4])
                self.changed.append(slot[4])
            elif self.energy > 0 and slot[1] == 3:
                self.energy -= 1
                slot[1] = 4
                self.opened.append(slot[4])
                self.credit()
                if len(slot) > 5:  # the slot behind it, now in reach
                    behind = self.slots[slot[5]]
                    behind[1], behind[2] = 3, 5
        elif view == FF_MAP and command == "OnClick":
            self.selected_slot = path[1]
            self.states = {}
            self.cursor = None
            self.show(FF_SELECTION)
        elif view == FF_SELECTION and command == "TryRollHeroes":
            self.rolls += 1
            self.states = {index: 0 for index in self.rolled_set}
            self.show(FF_ROLL)
        elif view == FF_ROLL:
            assert command == "Close", "the roll window's own roll costs a coin"
            self.hide(FF_ROLL)
        elif view == FF_SELECTION and command.startswith("MoveHeroSelection"):
            step = {"Right": 3, "Left": -3, "Bottom": 1, "Top": -1}[command[len("MoveHeroSelection"):]]
            self.cursor = 0 if self.cursor is None else min(len(self.deck) - 1, max(0, self.cursor + step))
        elif view == FF_SELECTION and command == "AddSelectedHero":
            if self.states.get(self.cursor) == 0:
                self.states[self.cursor] = 1
                if sum(1 for state in self.states.values() if state == 1) == 5:
                    for index, state in self.states.items():
                        if state == 0:
                            self.states[index] = 2
        elif view == FF_LEVEL_UP and command == "Close":
            self.hide(FF_LEVEL_UP)
            self.show(FF_CARDS)
        elif view == FF_CARDS and command == "Click":
            self.card_selected = path[2]
        elif view == FF_CARDS and command == "Collect":
            assert self.card_selected is not None
            self.chosen.append(self.cards[self.card_selected][2])
            self.card_selected = None
            self.hide(FF_CARDS)
        else:
            raise AssertionError(f"unexpected {view}.{command}")

    def finish_battle(self):
        self.battle_end = None
        view = self.battle_view
        if view == CC_SELECTION:
            label = "BOSS" if self.selected_stage == "boss" else self.stages[self.selected_stage][3]
            won = self.wins(label)
            assert label != "BOSS", "the main boss is the player's"
            stage = self.stages[self.selected_stage]
            if self.city_added:  # the game keeps the team the stage was played with
                stage[4] = stage[4] or f"{len(self.city_added) * 60}K"
                if len(stage) > 5:
                    stage[5] = 5
            if stage[2] == 1:  # a new stage
                assert self.day_keys > 0, "a new stage played without a key"
                if won or self.loss_costs_key:
                    self.day_keys -= 1
                if won:
                    stage[2] = 2
                    self.credit()
            elif won and self.replay_counts:
                self.credit()
            self.hide(CC_SELECTION)
            self.show(CC_RESULT)
        else:
            slot = self.slots[self.selected_slot]
            label = slot[4]
            team = [index for index, state in self.states.items() if state == 1]
            won = self.wins(label)
            self.battles.append((label, sorted(team)))
            if won:
                self.energy -= 1
                self.wins_count += 1
                slot[1] = 4
                self.credit()
            self.hide(FF_SELECTION)
            self.show(FF_RESULT)
        self.last_won, self.last_label = won, label
        if view == CC_SELECTION:
            self.battles.append((label, won))

    # -- requests ------------------------------------------------------------------------------
    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_UI_STATE:
            return self.state()
        if kind == REQUEST_UI_PRESS:
            if ids[0] == VILLAGE_BATTLE and self.tracked[-1] == "village" and not self.views:
                self.tracked.append("battleMenu")
            elif ids[0] == HOME:
                self.tracked, self.views = ["village"], []
            else:
                return {"status": "rejected", "reason": "unexpected"}
            return {"status": "pressed"}
        if kind == REQUEST_UI_PROBE and ids[0] == daily_modes.VIEW_LIST:
            return {"status": "captured", "views": [{"n": n, "class": name} for n, name in enumerate(self.view_list())]}
        if ids[0] >= 1000:
            listed = self.view_list()
            if ids[0] - 1000 >= len(listed):
                return {"status": "rejected", "reason": "no_view"}
            view = listed[ids[0] - 1000]
        else:
            view = KIND_NAME[ids[0] - 1]
            if view not in self.screens():
                return {"status": "rejected", "reason": f"not_on_{view}"}
        if kind == REQUEST_UI_PROBE:
            path = [value - 1 for value in ids[2:]]
            if view == CC_MAP and len(path) == 2 and self.battles and self.rebuilds:
                self.rebuilds -= 1  # back from a battle: an item gone between the count and its probe
                return {"status": "rejected", "reason": "bad_item"}
            context = self.menu(path) if view == "battleMenu" else self.context(view, path)
            return {"status": "captured", "context": context} if context else {"status": "rejected", "reason": "bad_path"}
        if kind == REQUEST_UI_POKE:
            path = [value - 1 for value in ids[2:-1]]
            if view == CC_RESULT and getattr(self, "moves", 0):
                self.moves -= 1  # the battle's views still closing: the number names another view now
                return {"status": "rejected", "reason": "class_changed:BattleActorUIContext"}
            context = self.menu(path) if view == "battleMenu" else self.context(view, path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            self.act(view, path, context["commands"][ids[1] - 1])
            return {"status": "pressed"}
        if kind == daily_modes.daily_ui.REQUEST_UI_SET:
            path = [value - 1 for value in ids[2:-2]]
            context = self.context(view, path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            name = list(context["values"])[ids[1] - 1]
            if view in (CC_SELECTION, FF_SELECTION) and path == [9] and name == "Selected":  # the auto box
                assert not self.auto_box_locked, "a box the player cannot change"
                self.auto_box = ids[-2] == 2
                return {"status": "set", "now": self.auto_box}
            assert (view, name) in ((CC_HUD, "SelectedDifficulty"), (FF_HUD, "SelectedDifficulty")), (view, name)
            wanted = ids[-2] - 1
            if wanted not in (1, 2):
                return {"status": "rejected", "reason": "out_of_range"}
            if view == FF_HUD:
                assert path == [1], path  # the HUD's dropdown
                self.forest_difficulty = wanted
                self.forest_set.append(wanted)
                return {"status": "set", "now": wanted}
            self.difficulty = wanted
            self.difficulties_set.append(wanted)
            return {"status": "set", "now": wanted}
        raise AssertionError(kind)

    @staticmethod
    def menu(path):
        if not path:
            return {"class": "BattleModeSelectionDialogContext", "commands": ["Close"], "values": {},
                    "children": [{"i": 7, "name": "Tower"}, {"i": 8, "name": "CursedCity"}, {"i": 10, "name": "FoggyForest"}]}
        if path in ([8], [10]):
            return {"class": "CursedCityModeContext" if path == [8] else "FoggyForestModeContext",
                    "commands": ["OnClick"], "values": {}, "children": []}
        return None


def quest(prototype, done=0, required=2):
    return {"questId": 77, "prototypeId": prototype, "name": "quest", "done": done, "required": required,
            "status": "open", "plan": "battle"}


QUESTS_ONLY = {"modes": {"forestEnergy": False, "cityKeys": False}}


def run(game, enabled=lambda prototype: True, rules=None, steps=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(3))
    log, claims = [], []
    steps = [] if steps is None else steps
    modes = DailyModes(game.ask, game.read_board, QUESTS_ONLY if rules is None else rules, nav=nav,
                       report=steps.append, log=log.append,
                       enabled=enabled, on_done=lambda step: claims.append(step) or True, rng=random.Random(4))
    return modes.run(game.read_board()), log, claims


CC_STAGES = [(1001, 0, 2, "C1", "180.05K"), (1002, 0, 2, "C2", "333.31K"), (2004, 0, 1, "D4", None),
             (1003, 0, 1, "C3", "217.12K"), (3025, 1, 2, "P25", "500K"), (1022, 2, 2, "", "400K")]


def test_cursed_city_replays_completed_stages_with_their_kept_team_lowest_first() -> None:
    game = Game(quest=quest(CURSED_CITY), stages=CC_STAGES)
    results, log, claims = run(game)
    assert game.battles == [("C1", True), ("C2", True)]
    assert results[-1]["status"] == "done" and results[-1]["done"] == 2 and len(claims) == 1
    # Into the city through the battle menu, out with its HUD's Close.
    assert ("battleMenu", (8,), "OnClick") in game.pokes and game.pokes[-1] == (CC_HUD, (), "Close")
    assert not game.views


def test_cursed_city_passes_over_a_stage_without_a_kept_team_and_a_lost_replay() -> None:
    stages = [(1001, 0, 2, "C1", None), *CC_STAGES[1:], (1004, 0, 2, "C4", "200K")]
    game = Game(quest=quest(CURSED_CITY), stages=stages, wins=lambda label: label != "C2")
    results, log, _ = run(game)
    assert game.battles == [("C2", False), ("C4", True)]
    assert (CC_SELECTION, (), "Close") in game.pokes  # C1: no team kept, the screen closed unplayed
    assert results[-1]["status"] == "skipped" and results[-1]["reason"] == "stages_used"
    assert any(line.startswith("daily_mode_cc_no_team stage=C1") for line in log)


def test_cursed_city_stops_when_a_replay_does_not_count() -> None:
    game = Game(quest=quest(CURSED_CITY), stages=CC_STAGES, replay_counts=False)
    results, _, claims = run(game)
    assert game.battles == [("C1", True)]
    assert results[-1]["status"] == "skipped" and results[-1]["reason"] == "replay_not_counted" and not claims
    # Nothing completed at all: nothing played.
    game = Game(quest=quest(CURSED_CITY), stages=[(1003, 0, 1, "C3", "217K")])
    results, _, _ = run(game)
    assert results[-1]["reason"] == "no_replay_stage" and not game.battles


FOREST = [(8, 4, 1, 1, "E1"), (1, 3, 5, 2, "M6"), (1, 3, 5, 1, "E19"), (11, 2, 2, 2, "M7"), (1, 3, 2, 2, "M8"),
          (2, 3, 5, 2, "M9"), (9, 3, 5, 1, "E20"), (1, 3, 5, 3, "H21"), (1, 3, 5, 1, "EE35")]


def test_the_forest_fights_reachable_ordinary_enemies_first_zone_first_with_the_best_rolled_heroes() -> None:
    deck = [hero(f"h{index}", grade=5, level=50, rarity=4) for index in range(40)]
    for index, strong in ((4, hero("Ezio", 6, 60, 5)), (6, hero("Lachin", 6, 60, 5)), (9, hero("Alien", 6, 60, 5)),
                          (14, hero("Vistra", 6, 60, 5)), (18, hero("Kael", 6, 60, 3)), (2, hero("Dorothy", 6, 60, 5))):
        deck[index] = strong
    game = Game(quest=quest(GRIM_FOREST, required=3), slots=FOREST, heroes=deck, rolled=list(range(20)))
    results, log, claims = run(game)
    # The reachable chest first (one energy, counted), then the reachable ordinary enemies (type 1,
    # opened, frame 5): zone 1 first, then the others.
    assert game.opened == ["E20"] and [label for label, _ in game.battles] == ["E19", "EE35"]
    # Each battle: one free roll from the team screen, the five best by stars, level, rarity.
    assert game.rolls == 2 and all(team == [2, 4, 6, 9, 14] for _, team in game.battles)
    assert results[-1]["status"] == "done" and (results[-1]["done"], results[-1]["required"]) == (3, 3)
    assert game.energy == 27 and len(claims) == 1
    # A level-up after each win: the highest rarity card, the first of two equal ones.
    assert game.chosen == ["奥术守护"] * 2
    assert game.pokes[-1] == (FF_HUD, (), "Close") and not game.views


def test_a_lost_forest_battle_costs_nothing_and_the_next_enemy_follows() -> None:
    game = Game(quest=quest(GRIM_FOREST, required=2), slots=FOREST, wins=lambda label: label != "E19", level_every=0)
    results, _, _ = run(game)
    assert game.opened == ["E20"] and [label for label, _ in game.battles] == ["E19", "EE35"]
    assert game.energy == 28 and results[-1]["status"] == "done"


def test_the_forest_stops_without_decks_energy_or_reachable_enemies_and_at_an_unknown_window() -> None:
    game = Game(quest=quest(GRIM_FOREST), slots=FOREST, deck=False)
    results, _, _ = run(game)
    assert results[-1]["reason"] == "deck_not_set" and not game.battles and not game.rolls
    game = Game(quest=quest(GRIM_FOREST), slots=FOREST, energy=0)
    results, _, _ = run(game)
    assert results[-1]["reason"] == "no_forest_energy" and not game.battles
    game = Game(quest=quest(GRIM_FOREST, required=7), slots=FOREST, level_every=0)
    results, _, _ = run(game)
    # E19, EE35, M6, H21 (enemies), then M9 (a side boss)
    assert results[-1]["reason"] == "no_forest_enemy" and [label for label, _ in game.battles] == \
        ["E19", "EE35", "M6", "H21", "M9"]
    assert game.opened == ["E20"]  # the chest; E1 (an empty slot) was passed before
    game = Game(quest=quest(GRIM_FOREST, required=5), slots=FOREST,
                extra_window="FoggyForestCuriosChoosingOverlayContext")
    results, log, _ = run(game)
    assert results[-1]["reason"] == "forest_window_unknown" and len(game.battles) == 1
    assert not any(command == "Choose" for _, _, command in game.pokes)


def test_forest_skips_goblins_minions_main_boss_and_mimics() -> None:
    """The user, 2026-12-21: "普通的boss也算在里面的，只是那四个首领和最后的大首领不算，还有宝箱怪可以跳过
    ... 剩下的都可以试试". test account B's Hard map had nothing else in reach and the step played nothing.
    Order: chests and altars, then enemies, side bosses, skull enemies, mythical bosses, skull bosses,
    zone by zone within a kind. Skip the replayable golden goblin entirely."""
    slots = [(13, 3, 5, 1, "M4"), (7, 3, 5, 2, "M72"), (17, 3, 5, 1, "H11"),  # minion, Rethen, mimic
             (3, 3, 5, 1, "E10"), (5, 3, 5, 2, "M12"), (6, 3, 5, 2, "M2"), (4, 3, 5, 3, "H19"),
             (2, 3, 5, 3, "H2"), (2, 3, 5, 1, "E7"), (14, 3, 5, 2, "M48"), (12, 3, 5, 1, "E3")]
    game = Game(slots=slots, energy=30, level_every=0, wins=lambda label: label != "H19")
    results, log, _ = run(game, rules=FOREST_ENERGY)
    assert game.opened == ["E3", "M48"]  # the curio chest and the altar, zone 1 first
    assert [label for label, _ in game.battles] == ["E7", "H2", "H19", "M2", "M12"]
    assert [(r["status"], r["battles"], r["won"], r["reason"]) for r in results] == [("skipped", 5, 4, "no_forest_enemy")]


def test_forest_quest_skips_goblins_on_both_difficulties_and_after_map_changes():
    game = Game(quest=quest(GRIM_FOREST, required=1), slots=[(3, 3, 5, 1, "E10"), (8, 3, 5, 1, "E11")],
                becomes={"E11": 3}, hard_slots=[(3, 3, 5, 1, "H1"), (1, 3, 5, 1, "H2")], level_every=0)
    results, _, _ = run(game)
    assert game.changed == ["E11"] and game.forest_set == [2]
    assert [label for label, _ in game.battles] == ["H2"]
    assert results[-1]["status"] == "done"


def test_a_window_that_only_tells_is_closed_and_the_step_goes_on() -> None:
    game = Game(slots=[(6, 3, 5, 1, "M2"), (2, 3, 5, 1, "E7")], energy=30, level_every=0,
                extra_window="FoggyForestMainBossKeysAcquiredOverlayContext")
    results, log, _ = run(game, rules=FOREST_ENERGY)
    assert [label for label, _ in game.battles] == ["E7", "M2"] and game.extra_closed == 2
    assert results[-1]["won"] == 2 and results[-1]["reason"] == "no_forest_enemy"
    assert any(line.startswith("daily_mode_ff_window_closed FoggyForestMainBossKeysAcquired") for line in log)


def test_quests_off_or_absent_are_left_alone_and_the_battle_module_leaves_them_to_this_one() -> None:
    game = Game(quest=quest(GRIM_FOREST), slots=FOREST)
    results, _, _ = run(game, enabled=lambda prototype: False)
    assert results == [] and not game.pokes
    board = {"advanced": [quest(CURSED_CITY), quest(GRIM_FOREST), {**quest(5362005), "questId": 5}]}
    assert daily_battles.battle_quests(board) == []  # silver keys belong to DailyTower


def test_the_helpers() -> None:
    assert moves(0, 4) == ["Right", "Bottom"] and moves(6, 4) == ["Left", "Bottom"] and moves(10, 0) == ["Top"] + ["Left"] * 3
    assert moves(5, 6) == ["Top", "Top", "Right"]  # never through a cell a short last column lacks
    assert moves(5, 5) == []
    heroes = [{"index": 0, **hero("a", 6, 60, 4)}, {"index": 1, **hero("b", 6, 60, 5)}, {"index": 2, **hero("c", 5, 60, 5)}]
    assert [h["name"] for h in sorted(heroes, key=hero_rank)] == ["b", "a", "c"]
    cards = [{"index": 0, "rarity": 2, "rank": 3}, {"index": 1, "rarity": 3, "rank": 1}, {"index": 2, "rarity": 3, "rank": 2}]
    assert sorted(cards, key=card_rank)[0]["index"] == 2
    assert daily_modes.energy_value("29/30") == 29 and daily_modes.energy_value("") is None


FOREST_ENERGY = {"modes": {"forestEnergy": True, "cityKeys": False}}
CITY_KEYS = {"modes": {"forestEnergy": False, "cityKeys": True}}


def test_the_forest_spends_the_days_energy_after_its_quest_on_a_line_of_its_own() -> None:
    """The quest takes one battle (claimed at once); the energy left is spent too (the user,
    2026-12-18: resources refresh every day), its battles on their own line."""
    game = Game(quest=quest(GRIM_FOREST, required=1), slots=FOREST, energy=3, level_every=0)
    results, _, claims = run(game, rules=FOREST_ENERGY)
    assert game.opened == ["E20"] and [label for label, _ in game.battles] == ["E19", "EE35"] and game.energy == 0
    first, rest = results
    assert (first["questId"], first["status"]) == (77, "done") and len(claims) == 1
    assert (rest["questId"], rest["spend"], rest["status"], rest["battles"], rest["won"]) == \
        ("spend-forestEnergy", "forestEnergy", "done", 2, 2)


def test_forest_energy_is_spent_without_a_quest_and_nothing_left_shows_no_line() -> None:
    game = Game(slots=FOREST, energy=3, level_every=0, wins=lambda label: label != "EE35")
    results, _, claims = run(game, rules=FOREST_ENERGY)
    # The chest (one energy), then a lost battle costs nothing: EE35 lost, then M6 won.
    assert game.opened == ["E20"] and [label for label, _ in game.battles] == ["E19", "EE35", "M6"]
    assert game.energy == 0 and not claims
    assert [(r["status"], r["battles"], r["won"], r["opened"]) for r in results] == [("done", 3, 2, 1)]
    steps = []
    game = Game(slots=FOREST, energy=0)
    results, _, _ = run(game, rules=FOREST_ENERGY, steps=steps)
    assert results == [] and steps == [] and not game.battles


HARD_FOREST = [(1, 3, 5, 1, "X1"), (1, 4, 5, 1, "X0"), (1, 3, 5, 2, "X2")]
ENEMIES = [slot for slot in FOREST if slot[0] != 9]  # the forest without its chest


def test_with_no_enemy_in_reach_an_empty_slot_is_opened_and_the_map_read_again() -> None:
    # The user, 2026-12-19: slots that are no battle spend energy too. Live on test account C: no enemy left
    # in reach (the step had stopped with 30 energy unspent); EE13 took one energy, counted for the
    # quest, and opened the slots behind it. One empty slot at a time, then the enemy it opened first.
    paths = [(8, 3, 5, 1, "EE1", 2), (8, 3, 5, 1, "EE2"), (1, 2, 1, 1, "E3")]
    game = Game(quest=quest(GRIM_FOREST, required=2), slots=paths, level_every=0)
    results, log, _ = run(game)
    assert game.opened == ["EE1"] and [label for label, _ in game.battles] == ["E3"]
    assert game.energy == 28 and results[-1]["status"] == "done"
    assert any(line.startswith("daily_mode_ff_open slot=EE1 type=8 now=8 passed=True energy=30->29") for line in log)
    # Spending the energy: every empty slot in reach, then nothing left in reach (energy kept).
    game = Game(slots=[(8, 3, 5, 1, "EE1"), (8, 3, 5, 1, "EE2"), (8, 4, 1, 1, "EE3")], energy=30, level_every=0)
    results, _, _ = run(game, rules=FOREST_ENERGY)
    assert game.opened == ["EE1", "EE2"] and game.energy == 28 and not game.battles
    assert [(r["status"], r["opened"], r["reason"]) for r in results] == [("skipped", 2, "no_forest_enemy")]


def test_an_empty_slot_that_turns_into_an_enemy_or_a_chest_is_played_as_what_it_became() -> None:
    # The game's notices (FoggyForestMapActionNotificationTooltipContext): an empty slot may become a
    # chest or an enemy when clicked. test account C 2026-12-19: EE22 and EE4 cost nothing and stayed open;
    # the step had taken them as tried and stopped with energy left. EE22 then opened as a chest.
    game = Game(quest=quest(GRIM_FOREST, required=2), level_every=0,
                slots=[(8, 3, 5, 1, "EE1"), (8, 3, 5, 1, "EE2")], becomes={"EE1": 1, "EE2": 9})
    results, log, _ = run(game)
    # EE1 became an enemy: fought (one energy, won); EE2 became a chest: opened (one energy).
    assert game.changed == ["EE1", "EE2"] and [label for label, _ in game.battles] == ["EE1"]
    assert game.opened == ["EE2"] and game.energy == 28 and results[-1]["status"] == "done"
    assert any(line.startswith("daily_mode_ff_open slot=EE1 type=8 now=1 passed=False energy=30->30") for line in log)
    assert any(line.startswith("daily_mode_ff_open slot=EE2 type=9 now=9 passed=True energy=29->28") for line in log)
    # A chest that turns into a mimic (notice 4) is never fought nor clicked again (the user: mimics
    # are not played); the enemy after it is.
    game = Game(quest=quest(GRIM_FOREST, required=1), level_every=0,
                slots=[(9, 3, 5, 1, "C1"), (1, 3, 5, 2, "E2")], becomes={"C1": 17})
    results, _, _ = run(game)
    assert game.changed == ["C1"] and not game.opened and [label for label, _ in game.battles] == ["E2"]
    assert sum(1 for view, path, command in game.pokes if view == FF_MAP and path == (1, 0)) == 1
    assert results[-1]["status"] == "done"


def test_chests_and_empty_slots_queued_before_a_win_are_read_again() -> None:
    # test account C 2026-12-19: EE22, queued with the first map read, was clicked after four wins and the
    # game did nothing with it. After a win only the enemies queued stay; the rest is read again.
    game = Game(quest=quest(GRIM_FOREST, required=3), level_every=0,
                slots=[(1, 3, 5, 1, "E1"), (1, 3, 5, 1, "E2"), (8, 3, 5, 1, "EE1"), (9, 2, 1, 2, "C1")])
    original = game.finish_battle

    def finish():  # the first win puts the chest in reach and passes EE1 (the map changed)
        original()
        game.slots[3][1], game.slots[3][2] = 3, 5
        game.slots[2][1] = 4
    game.finish_battle = finish
    run(game)
    assert [label for label, _ in game.battles] == ["E1", "E2"] and game.opened == ["C1"]
    assert not any(view == FF_MAP and path == (1, 2) for view, path, _ in game.pokes)  # EE1: never clicked


def test_every_battle_starts_with_the_team_screens_auto_box_ticked() -> None:
    # test account A 2026-12-19: its Cursed City screen had the box unticked; the battle waited at turn 1 for
    # half an hour. The box is ticked before the start, in the city and in the forest.
    game = Game(quest=quest(GRIM_FOREST, required=3), slots=FOREST, level_every=0, auto_box=False)
    _, log, _ = run(game)
    assert game.started_auto == [True, True] and game.auto_box is True
    assert sum(line.startswith("daily_mode_auto_box_ticked") for line in log) == 1  # once: it stays ticked
    game = Game(stages=NEW_STAGES, day_keys=2, auto_box=False)
    run(game, rules=city_rules())
    assert game.started_auto and all(game.started_auto)
    # A box the game does not let a player change is left as it is (the battle screen's own button
    # is the navigator's to press).
    game = Game(quest=quest(GRIM_FOREST, required=2), slots=FOREST, level_every=0, auto_box=False,
                auto_box_locked=True)
    _, log, _ = run(game)
    assert game.started_auto == [False] and any(line.startswith("daily_mode_auto_box_locked") for line in log)


def test_the_forest_goes_on_in_the_other_difficulty_when_the_one_shown_has_nothing_left() -> None:
    # The user, 2026-12-19: "当前难度的都已通关，或尝试后判定为失败，可以换难度继续". Normal shown: its four
    # reachable enemies and its side boss M9 all lost, then Hard (the dropdown set as its control sets
    # it) wins two.
    game = Game(quest=quest(GRIM_FOREST, required=2), slots=ENEMIES, hard_slots=HARD_FOREST, level_every=0,
                wins=lambda label: label.startswith("X"))
    results, log, claims = run(game)
    assert [label for label, _ in game.battles] == ["E19", "EE35", "M6", "H21", "M9", "X1", "X2"]
    assert game.forest_set == [2] and game.energy == 28
    assert results[-1]["status"] == "done" and len(claims) == 1
    assert any(line.startswith("daily_mode_ff_difficulty_done difficulty=1 tried=5") for line in log)
    assert any(line.startswith("daily_mode_ff_difficulty to=2 now=2") for line in log)
    # Hard shown (the player's last choice) with every enemy passed: Normal next.
    game = Game(quest=quest(GRIM_FOREST, required=1), slots=ENEMIES, level_every=0, forest_difficulty=2,
                hard_slots=[(1, 4, 5, 1, "X0")])
    results, _, _ = run(game)
    assert [label for label, _ in game.battles] == ["E19"] and game.forest_set == [1]
    assert results[-1]["status"] == "done"
    # Spending the energy: on through both difficulties until it is gone.
    game = Game(slots=ENEMIES, hard_slots=HARD_FOREST, energy=6, level_every=0)
    results, _, _ = run(game, rules=FOREST_ENERGY)
    assert [label for label, _ in game.battles] == ["E19", "EE35", "M6", "H21", "M9", "X1"] and game.energy == 0
    assert [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 6, 6)]


def test_the_other_forest_difficulty_only_when_offered_and_with_its_decks_set() -> None:
    # Hard not open on this account: no switch, Normal's enemies only.
    game = Game(quest=quest(GRIM_FOREST, required=6), slots=ENEMIES, hard_slots=HARD_FOREST, level_every=0,
                forest_hard_open=False)
    results, _, _ = run(game)
    assert len(game.battles) == 5 and not game.forest_set and results[-1]["reason"] == "no_forest_enemy"
    # Hard without decks: looked at, nothing played there.
    game = Game(quest=quest(GRIM_FOREST, required=6), slots=ENEMIES, hard_slots=HARD_FOREST, level_every=0,
                hard_deck=False)
    results, log, _ = run(game)
    assert len(game.battles) == 5 and game.forest_set == [2] and results[-1]["reason"] == "no_forest_enemy"
    assert any(line.startswith("daily_mode_ff_no_deck difficulty=2") for line in log)
    # Normal without decks, Hard with them: Hard is played.
    game = Game(quest=quest(GRIM_FOREST, required=1), slots=ENEMIES, hard_slots=HARD_FOREST, level_every=0,
                deck=False, hard_deck=True)
    results, _, _ = run(game)
    assert [label for label, _ in game.battles] == ["X1"] and results[-1]["status"] == "done"


NEW_STAGES = [(1001, 0, 2, "C1", "180.05K"), (2004, 0, 1, "D4", None), (1004, 0, 1, "C4", "250K"),
              (1003, 0, 1, "C3", "217.12K"), (1022, 2, 1, "", "400K"), (1002, 0, 1, "C2", "78,855", 1)]


def city_rules(losses=2):
    return {"modes": {"forestEnergy": False, "cityKeys": True, "cityLosses": losses}}


def test_the_days_keys_go_on_new_stages_with_their_kept_team_never_on_the_main_boss() -> None:
    """Live 2026-12-18: a new stage costs one Cursed City key (8 a day), a replay none; the game keeps
    the team of a stage tried before. The main boss (beaten before, keys held) is never played. With no
    hero in the list for the stage's conditions D4 (never tried) and C2 (kept one) stay unplayed."""
    game = Game(stages=NEW_STAGES, day_keys=8, boss_state=2, city_keys=3)
    results, log, claims = run(game, rules=city_rules())
    assert game.battles == [("C3", True), ("C4", True), ("", True)] and game.day_keys == 5
    assert [(r["questId"], r["status"], r["battles"], r["won"]) for r in results] == \
        [("spend-cityKeys", "done", 3, 3)] and not claims
    assert any(line.startswith("daily_mode_cc_no_team stage=D4 difficulty=1 filled=0/5") for line in log)
    assert any(line.startswith("daily_mode_cc_no_team stage=C2 difficulty=1 filled=1/5") for line in log)
    assert not any(path == (0,) for view, path, _ in game.pokes if view == CC_MAP)
    assert game.pokes[-1] == (CC_HUD, (), "Close") and not game.views


CITY_HEROES = [{"name": name, "storage": False} for name in
               ("库罗莎", "菲约拉德", "卡纳格", "拉泽瓦格", "芬妮", "莫拉格", "佛德波", "鲍夫")]


def team_of(game, label):
    """The heroes added on a stage's team screens, in its battles' order."""
    labels = [name for name, _ in game.battles]
    return [team for name, team in zip(labels, game.city_teams) if name == label]


def test_an_untried_or_short_team_gets_the_strongest_heroes_the_stage_allows() -> None:
    """The user's choice, 2026-12-18 ("B + A"): a stage with a kept team plays it, a stage never tried
    or kept short of five gets the strongest heroes the stage allows. Live on test account A 2026-12-20: the team
    screen's list held only heroes that meet the stage's conditions, strongest first; C3 kept one
    hero, the list's first four went in (775.95K) and won; S19 took five Spirit Rare/Epic heroes."""
    game = Game(stages=NEW_STAGES, day_keys=8, city_heroes=CITY_HEROES)
    results, log, _ = run(game, rules=city_rules())
    assert game.battles == [("C2", True), ("C3", True), ("C4", True), ("", True), ("D4", True)]
    assert game.day_keys == 3 and [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 5, 5)]
    assert team_of(game, "C2") == [["库罗莎", "菲约拉德", "卡纳格", "拉泽瓦格"]]
    assert team_of(game, "D4") == [["库罗莎", "菲约拉德", "卡纳格", "拉泽瓦格", "芬妮"]]
    assert team_of(game, "C3") == [[]]  # its kept team as it is
    assert any(line.startswith("daily_mode_cc_team stage=D4 added=") for line in log)
    assert not any("daily_mode_cc_no_team" in line for line in log)


def test_a_hero_the_team_does_not_take_or_in_the_vault_is_passed_over() -> None:
    heroes = [dict(hero) for hero in CITY_HEROES]
    heroes[1]["storage"] = True  # in the vault: never pressed
    game = Game(stages=[(2004, 0, 1, "D4", None)], day_keys=8, city_heroes=heroes, city_refuses={"卡纳格"})
    results, log, _ = run(game, rules=city_rules())
    assert team_of(game, "D4") == [["库罗莎", "拉泽瓦格", "芬妮", "莫拉格", "佛德波"]]
    assert any("passed=['卡纳格']" in line for line in log)
    # Too few heroes for the slots: the screen closed, the stage the player's.
    game = Game(stages=[(2004, 0, 1, "D4", None)], day_keys=8, city_heroes=CITY_HEROES[:3])
    results, log, _ = run(game, rules=city_rules())
    assert not game.battles and [(r["status"], r["reason"]) for r in results] == [("skipped", "too_few_heroes")]
    assert (CC_SELECTION, (), "Close") in game.pokes


def test_a_filled_stage_lost_n_times_is_left_and_hard_gives_way_to_normal() -> None:
    """The user, 2026-12-20: with n = 1 the step lost Hard S18 once and stopped, the other stages had no
    team or a short one. Now each is filled and tried; n losses leave a stage; Hard then Normal."""
    game = Game(stages=NEW_STAGES, hard_stages=HARD_STAGES, day_keys=8, difficulty=1, city_heroes=CITY_HEROES,
                wins=lambda label: game.difficulty == 1)
    results, _, _ = run(game, rules=city_rules(1))
    assert game.difficulties_set == [2, 1]
    assert game.battles == [("C1", False), ("C2", False), ("C2", True), ("C3", True), ("C4", True), ("", True),
                            ("D4", True)]
    assert game.day_keys == 3


def test_a_stage_lost_the_rules_times_is_left_for_the_next_and_the_keys_run_out() -> None:
    game = Game(stages=NEW_STAGES, day_keys=8, wins=lambda label: label != "C3")
    results, _, _ = run(game, rules=city_rules(2))
    assert game.battles == [("C3", False), ("C3", False), ("C4", True), ("", True)] and game.day_keys == 6
    assert [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 4, 2)]
    # One key: one new stage. A loss that costs a key ends the day as well.
    game = Game(stages=NEW_STAGES, day_keys=1)
    run(game, rules=city_rules())
    assert game.battles == [("C3", True)] and game.day_keys == 0
    game = Game(stages=NEW_STAGES, day_keys=2, wins=lambda label: False, loss_costs_key=True)
    run(game, rules=city_rules(3))
    assert game.battles == [("C3", False), ("C3", False)] and game.day_keys == 0


def test_a_stage_given_up_stays_given_up_in_the_runs_later_passes() -> None:
    """test account A 2026-12-19: the run broke off and its next pass played S18 twice more. The app hands every
    pass the same loss counts (as for the climb, crypts and fortress)."""
    game = Game(stages=NEW_STAGES, day_keys=8, wins=lambda label: label != "C3")
    lost: dict = {}
    for _ in range(2):
        nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(3))
        modes = DailyModes(game.ask, game.read_board, city_rules(2), nav=nav, rng=random.Random(4))
        modes.city_lost = lost
        modes.run(game.read_board())
    assert [label for label, won in game.battles if not won] == ["C3", "C3"] and lost == {(1, 1003): 2}


HARD_STAGES = [(1001, 0, 1, "C1", "300K"), (1002, 0, 1, "C2", None), (1003, 0, 2, "C3", "310K")]


def test_hard_first_then_normal_when_hard_has_nothing_left_to_play() -> None:
    """The user, 2026-12-18: "困难都打不过可以跳转到普通继续". The map opened on Normal: Hard is set
    first; C1 lost twice there (the rule), C2 has no team: Normal next, its new stages with the keys left."""
    game = Game(stages=NEW_STAGES, hard_stages=HARD_STAGES, day_keys=8, difficulty=1,
                wins=lambda label: not (label == "C1" and game.difficulty == 2))
    results, log, _ = run(game, rules=city_rules(2))
    assert game.difficulties_set == [2, 1]
    assert game.battles == [("C1", False), ("C1", False), ("C3", True), ("C4", True), ("", True)]
    assert game.day_keys == 5 and [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 5, 3)]
    assert any(line.startswith("daily_mode_cc_no_team stage=C2 difficulty=2") for line in log)
    # Hard not open on the account: Normal only, nothing set.
    game = Game(stages=NEW_STAGES, day_keys=8, difficulty=1, hard_open=False)
    run(game, rules=city_rules())
    assert game.difficulties_set == [] and [label for label, _ in game.battles] == ["C3", "C4", ""]


def test_a_start_lost_to_a_network_blip_is_retried_from_the_error_box() -> None:
    """Live on test account C 2026-12-18: StartBattle on C6 ended in the connection error box (CreateBattle,
    SecureChannelFailure) and the step waited; its 再次尝试 started the battle."""
    game = Game(stages=NEW_STAGES, day_keys=8, start_errors=1)
    results, _, _ = run(game, rules=city_rules())
    assert game.battles == [("C3", True), ("C4", True), ("", True)] and game.day_keys == 5
    assert [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 3, 3)]
    assert sum(1 for view, path, command in game.pokes if view == "MessageBoxContext") == 1


def test_a_map_rebuilt_while_read_after_a_battle_is_read_again() -> None:
    """Live on test account C 2026-12-18: back on the map after a lost battle an item probe answered bad_item
    and the step failed; the list is read again from the start."""
    game = Game(stages=NEW_STAGES, day_keys=8, rebuilds=2)
    results, _, _ = run(game, rules=city_rules())
    assert game.battles == [("C3", True), ("C4", True), ("", True)] and game.rebuilds == 0
    assert [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 3, 3)]


def test_a_result_pressed_while_the_battles_views_close_is_pressed_again() -> None:
    """Live on test account C 2026-12-20: P3 won in 14 s, and its result's OnWorldPressed was refused
    (class_changed:BattleActorUIContext): the battle's views were still closing. Read again, pressed."""
    game = Game(stages=NEW_STAGES, day_keys=8)
    game.moves = 2
    results, _, _ = run(game, rules=city_rules())
    assert game.battles == [("C3", True), ("C4", True), ("", True)] and game.moves == 0
    assert [(r["status"], r["battles"], r["won"]) for r in results] == [("done", 3, 3)]


def test_no_keys_no_line_and_a_stage_without_heroes_for_its_conditions_is_left() -> None:
    steps = []
    game = Game(stages=NEW_STAGES, day_keys=0)
    results, _, _ = run(game, rules=city_rules(), steps=steps)
    assert results == [] and steps == [] and not game.battles
    game = Game(stages=[(1001, 0, 2, "C1", "180.05K"), (2004, 0, 1, "D4", None)], day_keys=8)
    results, _, _ = run(game, rules=city_rules())
    assert not game.battles and [(r["status"], r["reason"]) for r in results] == [("skipped", "too_few_heroes")]


def test_the_spend_rules_are_on_by_default() -> None:
    assert daily_rules.normalize({})["modes"] == {"forestEnergy": True, "cityKeys": True, "cityLosses": 2}
    assert daily_rules.normalize({"modes": {"cityKeys": False, "cityLosses": 9}})["modes"] == \
        {"forestEnergy": True, "cityKeys": False, "cityLosses": 5}

def test_map_child_late_after_a_win_and_slot_moved_at_click():
    class Loading(Game):
        late = moved = False

        def context(self, view, path):
            if self.battles and view == CC_MAP and not path and not self.late:
                self.late = True
                return {"class": view, "children": []}
            return super().context(view, path)

        def ask(self, kind, ids, timeout):
            if kind == REQUEST_UI_POKE and self.late and not self.moved and ids[0] >= 1000 and len(ids) == 5:
                self.moved = True
                self.stages[0], self.stages[1] = self.stages[1], self.stages[0]
                return {"status": "rejected", "reason": "bad_item"}
            return super().ask(kind, ids, timeout)

    game = Loading(stages=list(NEW_STAGES), day_keys=8)
    results, _, _ = run(game, rules=city_rules())
    assert game.moved and game.late and results[0]["won"] == 3
    assert game.battles == [("C3", True), ("C4", True), ("", True)]
