"""Cursed City and the Grim Forest: the advanced quests 5368000 ("clear 2 Cursed City stages") and
5368001 ("spend 10 Twisted Energy in the Grim Forest, any difficulty").

Both modes' screens are none of the screens the agent tracks: they are found by their view's class
(the generic probe's view list, request 17 [999]) and driven with their own commands (request 18), as
the steps went on a live account (test account B, 2026-12-15; the user's rule of 2026-12-12).

Cursed City (the user's choice, 2026-12-15: "先试试吧"). Its battles cost nothing and the game keeps
each stage's last team. A stage the account completed is played again with that team, the lowest
first (C1, C2 ...): a near certain win that touches no stage the player has not beaten. Two different
stages, as the quest may ask. Whether a replay counts is read on the board after the first win: when
it does not, the run stops and says so (it never builds a team for a stage the player has not
beaten). Live: the battle menu's CursedCity -> CursedCityHUDContext + CursedCityMapContext (its Items:
Id = district * 1000 + number, Type 0 common, State 2 completed) -> the item's OpenSelectionDialog ->
HeroesSelectionCursedCityDialogContext (MySquad shows the remembered team's power; none: no team) ->
StartBattle -> BattleFinishCursedCityDialogContext (BattleResultType 1 won, 2 lost) -> OnWorldPressed.

Grim Forest (the user's yes, 2026-12-15). 30 Twisted Energy a day, one per won battle (live: a lost
battle cost none and gave nothing). The decks are the player's choice for the whole rotation: without
them set the run does nothing. Battles only, on the normal enemies the map lets a player reach (state
opened, frame "SlotOpened"), the first zone first; chests, altars, bosses and skulls stay the
player's. Each battle: the team screen's own roll (free; the user: rolling is a required step of every
battle; the roll window's own roll button re-rolls for a coin and is never pressed), the window closed,
the five best rolled heroes as a player sees them (stars, level, rarity, ascension) added with the
list's keyboard moves (the list has three rows filled column by column), StartBattle ->
BattleFinishFoggyForestDialogContext -> OnWorldPressed. A level-up shows FoggyForestLevelUpOverlayContext
(closed), then three cards: the highest rarity is taken (the user's yes), a higher rank first, then the
first. Any other window stops the run (a choice the user has not made).
"""
from __future__ import annotations

import random
import re
import time
from typing import Any, Callable

import daily_rules
import daily_ui

CURSED_CITY = 5368000
GRIM_FOREST = 5368001
SUPPORTED = (CURSED_CITY, GRIM_FOREST)
VIEW_LIST = daily_ui.VIEW_LIST  # the generic probe's list of open views

CC_MAP = "CursedCityMapContext"
CC_HUD = "CursedCityHUDContext"
CC_SELECTION = "HeroesSelectionCursedCityDialogContext"
CC_RESULT = "BattleFinishCursedCityDialogContext"
FF_MAP = "FoggyForestMapContext"
FF_HUD = "FoggyForestHUDContext"
FF_SELECTION = "HeroesSelectionFoggyForestDialogContext"
FF_ROLL = "FoggyForestRollHeroesOverlayContext"
FF_RESULT = "BattleFinishFoggyForestDialogContext"
FF_LEVEL_UP = "FoggyForestLevelUpOverlayContext"
FF_CARDS = "FoggyForestLevelUpCardSelectionOverlayContext"
FF_DROPDOWN = "DifficultyDropdown"  # the HUD's FoggyForestDifficultyDropdownContext
AUTO_BOX = "AutoBattleCheckbox"     # a team screen's auto battle box (AutoBattleCheckboxContext.Selected)

WON = 1                      # BattleResultType: 1 victory, 2 defeat, 3 draw
CC_COMMON, CC_OPENED, CC_COMPLETED = 0, 1, 2
CC_MAIN_BOSS = 4             # the map item type of the main boss (never played: the user, 2026-12-18)
CC_NORMAL, CC_HARD = 1, 2    # the HUD's SelectedDifficulty (DifficultyId)
FF_NORMAL, FF_HARD = 1, 2    # the forest dropdown's SelectedDifficulty (DifficultyId)
CC_KEY_ICON = "CursedCity_Key"  # the day's keys in the HUD's resource list ("0/8")
FF_ENEMY = 1                 # FoggyForestMapElementType.SimpleEnemy
FF_EMPTY = 8                 # EmptyStage: no battle, one energy (live 2026-12-19)
FF_CHESTS = (9, 10, 11)      # SmallChest, MediumChest, BigChest: opened for one energy
# What else is played (the user, 2026-12-21: "普通的boss也算在里面的，只是那四个首领和最后的大首领不算，
# 还有宝箱怪可以跳过 ... 剩下的都可以试试"). Never: MainBoss 7 (纠缠者雷斯恩), Minion 13 (the game's "四名
# 强大的首领"), Mimic 17 (宝箱怪), Hidden 18. Battles: the same team screen (live test account B 2026-12-21: side
# boss E7 won, skull enemy H19 and mythical boss M2 lost, no energy). GoldenGoblin (3) stays
# reachable after a fight. Exclude it from both quest and energy runs, including later passes.
FF_OPENS = FF_CHESTS + (12, 14, 15, 16)    # CurioChest, CurioAltar, HeroAltar, RefreshAltar: no battle
FF_FIGHTS = (FF_ENEMY, 2, 4, 6, 5)         # SimpleEnemy, SideBoss, SkullEnemy, MythicalBoss, SkullBoss
# Windows that only tell (each closed): crowns acquired, the main boss unlocked, an altar's reward, a curio.
FF_INFO_WINDOWS = ("FoggyForestMainBossKeysAcquiredOverlayContext", "FoggyForestMainBossUnlockedOverlayContext",
                   "FoggyForestAltarRewardOverlayContext", "CuriosCongratulationsOverlayContext")
FF_OPENED = 3                # a slot's state: 1 hidden, 2 visible, 3 opened, 4 passed
FF_PASSED = 4
FF_REACHABLE = 5             # a slot's FrameColor: SlotOpened (the others are zone colours)
POOL_FREE = 0                # a rolled hero's AvatarState: 0 free, 1 in the team, 2 team full, 3 not rolled
POOL_IN_TEAM = 1
ROWS = 3                     # the hero list's rows (filled column by column)
POOL = ["PickingCollection", "MyHeroesCollections"]  # the team screen's hero list
CC_BATTLE_LIMIT = 8          # battles in one run, whatever happens
CC_SPEND_LIMIT = 24          # battles spending the day's keys (8 a day; a loss may cost none)
FF_BATTLE_LIMIT = 25
FF_SPEND_LIMIT = 45          # battles spending the day's energy (30 a day; a lost battle costs none)
BATTLE_WAIT = 1200.0         # the longest battle
LIST_READS = 5               # a list read again this often while the game rebuilds it
LIST_CHANGED = ("bad_item", "bad_path", "path_ends_at_list")
MAP_CHANGED = (*LIST_CHANGED, "map_changed", "no_view", f"no_{CC_MAP}", f"no_{FF_MAP}",
               f"no_Items_on_{CC_MAP}", f"no_Items_on_{FF_MAP}")
VIEW_MOVED_TRIES = 5         # a press the agent refused because the views moved is tried this often
PAUSE_CURSOR = (0.04, 0.1)   # the hero list's keyboard moves and adds (the user, 2026-12-20: adding was slow)
HERO_ITEM = "SelectableHeroAvatarContext"  # a hero in a team screen's list
CC_HERO_LOOK = 60            # heroes looked at from the top of the list to fill a Cursed City team
PAUSE_LOOK = daily_ui.PAUSE_LOOK
PAUSE_RESULT = (0.65, 1.15)


class ModeStop(Exception):
    """This quest's run ends here (the reason says why); the other quests go on."""


def energy_value(text: Any) -> int | None:
    """"29/30" -> 29."""
    match = re.match(r"\s*([\d,]+)", str(text or ""))
    return int(match.group(1).replace(",", "")) if match else None


def hero_rank(hero: dict[str, Any]) -> tuple[int, ...]:
    """Stars, level, rarity, ascension: the best first (what a player sees on the avatar)."""
    return (-int(hero.get("grade") or 0), -int(hero.get("level") or 0), -int(hero.get("rarity") or 0),
            -int(hero.get("ascend") or 0), int(hero.get("index") or 0))


def card_rank(card: dict[str, Any]) -> tuple[int, ...]:
    """The highest rarity, then a card the squad has (a higher rank), then the first."""
    return (-int(card.get("rarity") or 0), -int(card.get("rank") or 0), int(card.get("index") or 0))


def moves(position: int, target: int) -> list[str]:
    """Keyboard moves from one hero to another in a list of three rows filled column by column."""
    columns = target // ROWS - position // ROWS
    lines = target % ROWS - position % ROWS
    across = ["Right" if columns > 0 else "Left"] * abs(columns)
    down = ["Bottom" if lines > 0 else "Top"] * abs(lines)
    # Up first, across first otherwise: the way never crosses a cell the list's short last column lacks.
    return down + across if lines < 0 else across + down


class Panel:
    """One open view worked in a row (a team screen's hero list: cursor moves, adds and reads): looked
    up once, then each press or read is a single request with a short pause (the user, 2026-12-20:
    adding heroes was slow at three requests and up to half a second a press). When the game moved its
    views the agent refuses a press (nothing happens) and the view is looked up again."""

    def __init__(self, views: "Views", name: str):
        self.views, self.name = views, name
        self.root: int | None = None
        self.contexts: dict[tuple[int, ...], dict[str, Any]] = {}

    def _root(self) -> int:
        if self.root is None:
            root = self.views.roots().get(self.name)
            if root is None:
                raise daily_ui.UiStop(f"no_{self.name}")
            self.root, self.contexts = root, {}
        return self.root

    def probe(self, path: list[int] | tuple[int, ...], depth: int = 0, expect: str | None = None) -> dict[str, Any]:
        """A child read; one of another class (the views moved) is read again after a new look-up."""
        for attempt in range(VIEW_MOVED_TRIES):
            answer = self.views.nav.ask(daily_ui.REQUEST_UI_PROBE,
                                        [self._root(), depth + 1, *(value + 1 for value in path)], 10.0)
            context = answer.get("context")
            if answer.get("status") == "captured" and isinstance(context, dict) and (
                    expect is None or context.get("class") == expect):
                return context
            if attempt == VIEW_MOVED_TRIES - 1:
                raise daily_ui.UiStop(answer.get("reason") or f"class_changed:{(context or {}).get('class')}")
            self.root = None
            self.views.nav.sleep(0.5)
        raise AssertionError("unreachable")

    def press(self, command: str, path: list[int] | tuple[int, ...] = (), span: tuple[float, float] = PAUSE_CURSOR) -> None:
        nav = self.views.nav
        if nav.stopped():
            raise daily_ui.UiStop("stopped")
        nav.sleep(nav.rng.uniform(*span))
        key = tuple(path)
        for attempt in range(VIEW_MOVED_TRIES):
            root = self._root()
            context = self.contexts.get(key)
            if context is None:
                context = self.contexts[key] = self.probe(path)
            commands = context.get("commands") or []
            if command not in commands:
                raise daily_ui.UiStop(f"no_{command}_on_{self.name}")
            answer = nav.ask(daily_ui.REQUEST_UI_POKE, [root, commands.index(command) + 1, *(value + 1 for value in path),
                                                        daily_ui.class_hash(str(context.get("class")))], 10.0)
            if answer.get("status") == "pressed":
                return
            reason = str(answer.get("reason") or "press_failed")
            if not reason.startswith("class_changed") or attempt == VIEW_MOVED_TRIES - 1:
                raise daily_ui.UiStop(reason)
            nav.log(f"daily_mode_view_moved view={self.name} command={command} reason={reason}")
            self.root = None
            nav.sleep(0.5)


class Views:
    """The game's open views by class: probed and poked as a player's click, where no tracked screen
    exists. A poke names the class of what it clicks; the agent refuses it when that changed."""

    def __init__(self, nav: daily_ui.Navigator):
        self.nav = nav

    def panel(self, name: str) -> Panel:
        return Panel(self, name)

    def roots(self) -> dict[str, int]:
        answer = self.nav.ask(daily_ui.REQUEST_UI_PROBE, [VIEW_LIST], 10.0)
        if answer.get("status") != "captured":
            raise daily_ui.UiStop(answer.get("reason") or "views_unavailable")
        found: dict[str, int] = {}
        for view in answer.get("views") or []:
            if isinstance(view, dict) and isinstance(view.get("n"), int):
                found.setdefault(str(view.get("class") or ""), 1000 + view["n"])
        return found

    def shown(self, name: str) -> bool:
        return name in self.roots()

    def probe(self, name: str, path: list[int] | tuple[int, ...] = (), depth: int = 0) -> dict[str, Any]:
        root = self.roots().get(name)
        if root is None:
            raise daily_ui.UiStop(f"no_{name}")
        answer = self.nav.ask(daily_ui.REQUEST_UI_PROBE, [root, depth + 1, *(value + 1 for value in path)], 10.0)
        if answer.get("status") != "captured" or not isinstance(answer.get("context"), dict):
            raise daily_ui.UiStop(answer.get("reason") or "probe_failed")
        return answer["context"]

    def child(self, name: str, names: list[Any]) -> list[int]:
        """A child's indexes from its children's names (a list's item: its index, a number)."""
        path: list[int] = []
        for part in names:
            if isinstance(part, int):
                path.append(part)
                continue
            children = self.probe(name, path).get("children") or []
            found = next((entry for entry in children if isinstance(entry, dict) and entry.get("name") == part), None)
            if found is None or not isinstance(found.get("i"), int):
                raise daily_ui.UiStop(f"no_{part}_on_{name}")
            path.append(found["i"])
        return path

    def values(self, name: str, path: list[int] | tuple[int, ...] = ()) -> dict[str, Any]:
        values = self.probe(name, path).get("values")
        return values if isinstance(values, dict) else {}

    def set_number(self, name: str, value: str, number: int, path: list[int] | tuple[int, ...] = ()) -> int | None:
        """A number the view binds both ways set as its control sets it (the agent sets only a few:
        Cursed City's difficulty, agent 2026121901): the number it now holds."""
        if self.nav.stopped():
            raise daily_ui.UiStop("stopped")
        self.nav.sleep(self.nav.rng.uniform(*PAUSE_LOOK))
        root = self.roots().get(name)
        if root is None:
            raise daily_ui.UiStop(f"no_{name}")
        context = self.probe(name, path)
        names = list((context.get("values") or {}).keys())
        if value not in names:
            raise daily_ui.UiStop(f"no_{value}_on_{name}")
        answer = self.nav.ask(daily_ui.REQUEST_UI_SET, [root, names.index(value) + 1, *(index + 1 for index in path),
                                                        number + 1, daily_ui.class_hash(str(context.get("class")))], 10.0)
        if answer.get("status") != "set":
            raise daily_ui.UiStop(answer.get("reason") or "set_failed")
        self.nav.log(f"daily_ui_set {name}.{value}={number} now={answer.get('now')}")
        return answer.get("now")

    def poke(self, name: str, command: str, path: list[int] | tuple[int, ...] = (), *,
             span: tuple[float, float] = PAUSE_LOOK, expected: dict[str, Any] | None = None) -> None:
        """One command of the view (or its child at `path`) as a click, after a look."""
        if self.nav.stopped():
            raise daily_ui.UiStop("stopped")
        self.nav.sleep(self.nav.rng.uniform(*span))
        for attempt in range(VIEW_MOVED_TRIES):
            root = self.roots().get(name)
            if root is None:
                raise daily_ui.UiStop(f"no_{name}")
            answer = self.nav.ask(daily_ui.REQUEST_UI_PROBE, [root, 1, *(value + 1 for value in path)], 10.0)
            context = answer.get("context") if isinstance(answer.get("context"), dict) else {}
            if expected is not None:
                # Check the item again after the pause, immediately before clicking it.
                if answer.get("status") != "captured" or not self.same_item(expected, context.get("values") or {}):
                    raise daily_ui.UiStop(answer.get("reason") or "map_changed")
            reason = ""
            if not path and context.get("class") not in (None, name):
                reason = f"class_changed:{context.get('class')}"
            else:
                commands = context.get("commands") or []
                if command not in commands:
                    raise daily_ui.UiStop(f"no_{command}_on_{name}")
                answer = self.nav.ask(daily_ui.REQUEST_UI_POKE, [root, commands.index(command) + 1,
                                                                 *(value + 1 for value in path),
                                                                 daily_ui.class_hash(str(context.get("class")))], 10.0)
                if answer.get("status") == "pressed":
                    self.nav.log(f"daily_ui_poke {name}{list(path) if path else ''}.{command}")
                    return
                reason = str(answer.get("reason") or "press_failed")
            # The open views move while the game opens or closes others (test account C 2026-12-20: a 14 s
            # Cursed City battle's views still closing when its result was pressed): the press was
            # refused, nothing happened, so the views are read again.
            if not reason.startswith("class_changed") or attempt == VIEW_MOVED_TRIES - 1:
                raise daily_ui.UiStop(reason)
            self.nav.log(f"daily_mode_view_moved view={name} command={command} reason={reason}")
            self.nav.sleep(1.0)

    def wait(self, names: tuple[str, ...], timeout: float = daily_ui.CHANGE_WAIT) -> str:
        """Until one of these views shows (after any battle): its class."""
        deadline = self.nav.clock() + timeout
        while True:
            self.nav.state()  # waits while a battle runs
            roots = self.roots()
            if daily_ui.ERROR_BOX in roots and self.nav.clear_error_box():
                continue  # a failed request (a network blip) went again
            for name in names:
                if name in roots:
                    return name
            if self.nav.stopped():
                raise daily_ui.UiStop("stopped")
            if self.nav.clock() > deadline:
                raise daily_ui.UiStop("no_change")
            self.nav.sleep(0.5)

    def gone(self, name: str, timeout: float = daily_ui.CHANGE_WAIT) -> None:
        deadline = self.nav.clock() + timeout
        while self.shown(name):
            if self.nav.clock() > deadline:
                raise daily_ui.UiStop("no_change")
            self.nav.sleep(0.5)

    @staticmethod
    def same_item(wanted, actual):
        return all(wanted.get(k) == actual.get(k) for k in
                   ("Id", "Type", "State", "Zone", "FrameColor", "Label"))

    def _recover(self, delay):
        self.nav.recovering(True)
        try:
            self.nav.sleep(delay)
        finally:
            self.nav.recovering(False)

    def map_click(self, name, item, command, check_difficulty):
        # Retry only a failed lookup or an explicitly rejected stale index. Never repeat
        # a successful click (an empty forest tile can spend energy).
        values, index = item["values"], item["index"]
        for attempt in range(3):
            if not check_difficulty():
                raise daily_ui.UiStop("map_difficulty_changed")
            try:
                if attempt:
                    items = self.list_items(name, ["Items"])
                    matches = [entry for entry in items if self.same_item(values, entry["values"])
                               and (entry["index"] == index or values.get("Id") or values.get("Label"))]
                    if len(matches) != 1:
                        raise daily_ui.UiStop("map_changed")
                    index = matches[0]["index"]
                    if not check_difficulty():
                        raise daily_ui.UiStop("map_difficulty_changed")
                path = self.child(name, ["Items", index])
                self.poke(name, command, path, expected=values)
                item["index"] = index
                return path
            except daily_ui.UiStop as stop:
                if str(stop) not in MAP_CHANGED or attempt == 2:
                    raise
                self.nav.log(f"daily_map_recover view={name} index={index} id={values.get('Id')} "
                             f"reason={stop} retry={attempt+1}")
                self._recover(0.5)

    def list_items(self, name: str, names: list[Any], depth: int = 0) -> list[dict[str, Any]]:
        """A list's items (the list named by `names`), each probed: [{"index", "values", "children"}].
        A list the game rebuilds while it is read (the map back from a battle: an item gone between the
        count and its probe, live 2026-12-18) is read again from the start."""
        for attempt in range(LIST_READS):
            try:
                entries = self._list_items(name, names, depth)
                if name in (CC_MAP, FF_MAP) and names == ["Items"] and not entries and attempt < LIST_READS - 1:
                    raise daily_ui.UiStop("map_changed")
                return entries
            except daily_ui.UiStop as stop:
                retry = MAP_CHANGED if name in (CC_MAP, FF_MAP) else LIST_CHANGED
                if str(stop) not in retry or attempt == LIST_READS - 1:
                    raise
                self.nav.log(f"daily_mode_list_changed view={name} list={names} reason={stop} retry={attempt+1}")
                self._recover(1.0)
        raise daily_ui.UiStop("list_unreadable")

    def _list_items(self, name: str, names: list[Any], depth: int) -> list[dict[str, Any]]:
        path = self.child(name, names)
        children = self.probe(name, path[:-1]).get("children") or []
        entry = next((item for item in children if isinstance(item, dict) and item.get("i") == path[-1]), {})
        if name in (CC_MAP, FF_MAP) and entry.get("name") != names[-1]:
            raise daily_ui.UiStop("map_changed")
        count = int(entry.get("count") or (entry.get("context") or {}).get("count") or 0)
        # The view looked up once for the whole list (the forest map has 400 items: a lookup per item
        # doubled the requests); a view list that changed meanwhile reads the list again.
        root = self.roots().get(name)
        if root is None:
            raise daily_ui.UiStop(f"no_{name}")
        items = []
        for index in range(count):
            answer = self.nav.ask(daily_ui.REQUEST_UI_PROBE, [root, depth + 1, *(value + 1 for value in [*path, index])],
                                  10.0)
            context = answer.get("context")
            if answer.get("status") != "captured" or not isinstance(context, dict):
                raise daily_ui.UiStop(answer.get("reason") or "probe_failed")
            items.append({"index": index, "values": context.get("values") or {},
                          "children": context.get("children") or []})
        if self.roots().get(name) != root:
            raise daily_ui.UiStop("bad_item")
        return items


def _child_values(item: dict[str, Any], name: str) -> dict[str, Any]:
    for child in item.get("children") or []:
        if isinstance(child, dict) and child.get("name") == name:
            context = child.get("context") if isinstance(child.get("context"), dict) else {}
            return context.get("values") or {}
    return {}


def recover_screen(nav: daily_ui.Navigator):
    """On resume, leave an interrupted city/forest result or selection using its own button."""
    views = Views(nav)
    roots = views.roots()
    for result, selection, map_name in ((CC_RESULT, CC_SELECTION, CC_MAP), (FF_RESULT, FF_SELECTION, FF_MAP)):
        if result in roots:
            views.poke(result, "OnWorldPressed", span=PAUSE_RESULT)
            views.wait((map_name,))
            return
        if selection in roots:
            views.poke(selection, "Close")
            views.gone(selection)
            return


class DailyModes:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 nav: daily_ui.Navigator, report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 enabled: Callable[[int], bool] | None = None,
                 on_done: Callable[[dict[str, Any]], bool] | None = None,
                 rng: random.Random | None = None):
        self.ask, self.read_board, self.nav = ask, read_board, nav
        self.report, self.log, self.stopped = report, log, stopped
        self.rules = daily_rules.normalize(rules or {})
        self.enabled = enabled or (lambda prototype: daily_rules.quest_on(self.rules, prototype))
        self.on_done = on_done
        self.rng = rng or random.Random()
        self.views = Views(nav)
        self.step: dict[str, Any] = {}
        self.city_lost: dict[tuple[int, int], int] = {}  # (difficulty, stage id): Cursed City losses today
        self.forest_lost = {}

    # -- the board -------------------------------------------------------------------------------
    @staticmethod
    def quest(board: dict[str, Any], prototype: int) -> dict[str, Any] | None:
        return next((row for row in board.get("advanced") or []
                     if isinstance(row, dict) and row.get("prototypeId") == prototype), None)

    def _put(self, **fields: Any) -> dict[str, Any]:
        self.step.update(fields)
        if fields.get("status") in ("done", "skipped", "failed") and "reason" not in fields:
            self.step.pop("reason", None)
        self.report(dict(self.step))
        return dict(self.step)

    def _progress(self, prototype: int) -> dict[str, Any]:
        quest = self.quest(self.read_board(), prototype) or {}
        self.step.update(done=quest.get("done"), required=quest.get("required"))
        return quest

    def run(self, board: dict[str, Any], *, only: int | None = None) -> list[dict[str, Any]]:
        results = []
        spend = self.rules.get("modes") or daily_rules.default_modes()
        for prototype, play, rest, spend_rest in (
                (CURSED_CITY, self.cursed_city, "cityKeys" if spend.get("cityKeys") else None, self.city_keys),
                (GRIM_FOREST, self.grim_forest, "forestEnergy" if spend.get("forestEnergy") else None,
                 lambda: self.grim_forest(quest_only=False))):
            if only is not None and only != prototype:
                continue
            quest = self.quest(board, prototype)
            if quest and quest.get("status") == "open" and self.enabled(prototype):
                self.step = {"step": "battle", "questId": quest.get("questId"), "prototypeId": prototype,
                             "name": quest.get("name") or "", "done": quest.get("done"),
                             "required": quest.get("required"), "status": "running"}
                result = self._play(prototype, play)
                results.append(result)
                self._leave()
                if result.get("status") == "done" and self.on_done:
                    self.on_done(result)
            if rest and not self.stopped():
                # What is left of the day's resource after the quest (or without one): its own line,
                # shown once a battle starts (nothing left: no line).
                self.step = {"step": "battle", "questId": f"spend-{rest}", "spend": rest, "prototypeId": prototype,
                             "name": "", "battles": 0, "won": 0, "status": "running"}
                result = self._play(prototype, spend_rest, shown=False)
                if result.get("battles") or result.get("status") != "done":
                    results.append(result)
                self._leave()
            if self.stopped():
                break
        return results

    def _leave(self) -> None:
        try:
            self.leave()
        except daily_ui.UiStop as stop:
            self.log(f"daily_mode_leave_failed reason={stop}")

    def _play(self, prototype: int, play: Callable[[], dict[str, Any]], shown: bool = True) -> dict[str, Any]:
        if shown:
            self._put()
        try:
            return play()
        except ModeStop as stop:
            self.log(f"daily_mode_stop quest={prototype} spend={self.step.get('spend')} reason={stop}")
            return self._put(status="skipped", reason=str(stop))
        except daily_ui.UiStop as stop:
            self.log(f"daily_mode_failed quest={prototype} spend={self.step.get('spend')} reason={stop}")
            return self._put(status="skipped" if str(stop) == "stopped" else "failed", reason=str(stop))

    # -- getting there -----------------------------------------------------------------------------
    def enter(self, child: str, map_view: str) -> None:
        """On the mode's map, as a player gets there: the village's Battle, the battle menu's mode."""
        state = self.nav.state()
        for _ in range(daily_ui.STEP_LIMIT):
            if self.views.shown(map_view):
                return
            top = daily_ui.front(state)
            if top == "battleMenu":
                self.nav.poke(state, "battleMenu", "OnClick", [child])
                self.views.wait((map_view,))
                return
            if top in daily_ui.VILLAGE:
                state = self.nav.press(state, daily_ui.VILLAGE_BATTLE)
            else:
                state = self.nav.to_village(state)
        raise daily_ui.UiStop("too_many_steps")

    def leave(self) -> None:
        """The mode's map closed with its HUD's own Close (back on the battle menu). Back from a
        result, the map shows a moment before its HUD (live, 2026-12-15)."""
        for map_view, hud in ((CC_MAP, CC_HUD), (FF_MAP, FF_HUD)):
            roots = self.views.roots()
            if map_view not in roots and hud not in roots:
                continue
            if hud not in roots:
                self.views.wait((hud,), 10.0)
            self.views.poke(hud, "Close")
            self.views.gone(hud)

    def auto_on(self, selection: str) -> None:
        """The team screen's auto battle box ticked before the start, as a player ticks it (test account A
        2026-12-19: unticked on its Cursed City screen, the battle waited at turn 1 for half an hour).
        A screen without the box, or a box the game does not let a player change, is left as it is."""
        try:
            path = self.views.child(selection, [AUTO_BOX])
            values = self.views.values(selection, path)
        except daily_ui.UiStop as error:
            if str(error) == "stopped":
                raise
            self.log(f"daily_mode_auto_box_unread view={selection} reason={error}")
            return
        if values.get("Selected") is not False:
            return
        if values.get("Interactable") is False or values.get("Enabled") is False:
            self.log(f"daily_mode_auto_box_locked view={selection} values={values}")
            return
        now = self.views.set_number(selection, "Selected", 1, path)  # 1: ticked
        self.log(f"daily_mode_auto_box_ticked view={selection} now={now}")

    def battle(self, selection: str, result: str, back_to: str) -> bool:
        """StartBattle on the team screen, the battle waited out, its result read and left with the
        result's map button: whether it was won."""
        values = self.views.values(selection)
        if values.get("BattleButtonEnabled") is False:
            raise ModeStop("start_disabled")
        self.auto_on(selection)
        self.views.poke(selection, "StartBattle")
        self.views.wait((result,), BATTLE_WAIT)
        values = self.views.values(result)
        won = values.get("BattleResultType") == WON
        self.log(f"daily_mode_battle_result won={won} stage={values.get('StageName')} "
                 f"turns={values.get('CurrentTurns')} time={values.get('CurrentTime')}")
        self.views.poke(result, "OnWorldPressed", span=PAUSE_RESULT)
        self.views.wait((back_to,))
        return won

    # -- Cursed City -----------------------------------------------------------------------------
    def cursed_city(self) -> dict[str, Any]:
        self.enter("CursedCity", CC_MAP)
        difficulty = self.city_difficulty()
        if difficulty is None:
            raise daily_ui.UiStop("map_difficulty_changed")
        items = self.views.list_items(CC_MAP, ["Items"])
        stages = sorted((item for item in items if item["values"].get("Type") == CC_COMMON
                         and item["values"].get("State") == CC_COMPLETED),
                        key=lambda item: int(item["values"].get("Id") or 0))
        if not stages:
            raise ModeStop("no_replay_stage")
        battles = wins = 0
        counted = None
        for item in stages:
            if battles >= CC_BATTLE_LIMIT:
                raise ModeStop("too_many_battles")
            quest = self._progress(CURSED_CITY)
            if quest.get("status") != "open":
                break
            label = str(item["values"].get("Label") or item["values"].get("Id"))
            self.views.map_click(CC_MAP, item, "OpenSelectionDialog", lambda: self.city_difficulty() == difficulty)
            self.views.wait((CC_SELECTION,))
            squad = self.views.values(CC_SELECTION, self.views.child(CC_SELECTION, ["MySquad"]))
            if not squad.get("TeamPower"):  # no team kept for this stage: the player's to set up
                self.log(f"daily_mode_cc_no_team stage={label}")
                self.views.poke(CC_SELECTION, "Close")
                self.views.gone(CC_SELECTION)
                continue
            self._put(status="running", stageName=label)
            before = int(quest.get("done") or 0)
            self.log(f"daily_mode_cc_start stage={label} power={squad.get('TeamPower')}")
            won = self.battle(CC_SELECTION, CC_RESULT, CC_MAP)
            battles += 1
            if not won:
                continue
            wins += 1
            quest = self._progress(CURSED_CITY)
            if counted is None:
                counted = int(quest.get("done") or 0) > before or quest.get("status") != "open"
                if not counted:  # a replay is not a cleared stage for the quest: the player's
                    raise ModeStop("replay_not_counted")
            if quest.get("status") != "open":
                break
        quest = self._progress(CURSED_CITY)
        if quest.get("status") == "open":
            raise ModeStop("no_replay_stage" if not wins else "stages_used")
        return self._put(status="done")

    def city_key_count(self) -> int:
        """The day's Cursed City keys (8 a day; a new stage costs one, a replay none): the HUD's resource
        list shows "x/8" (live 2026-12-18). Its other counter, CursedCityKeys, is the main boss's eclipse
        keys (collected on the map, not daily). Back from a result the HUD comes a moment after the map."""
        self.views.wait((CC_HUD,), 10.0)
        for item in self.views.list_items(CC_HUD, ["Resources", "List"]):
            values = item["values"]
            if CC_KEY_ICON in str(values.get("IconUrl") or ""):
                match = re.match(r"\s*(\d+)\s*/", str(values.get("Value") or ""))
                if match:
                    return int(match.group(1))
        raise daily_ui.UiStop("no_city_keys_read")

    def city_difficulty(self) -> int | None:
        value = self.views.values(CC_HUD).get("SelectedDifficulty")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def to_city_difficulty(self, difficulty: int) -> bool:
        """The map in `difficulty` (its HUD dropdown's value), when the dropdown offers it."""
        if self.city_difficulty() == difficulty:
            return True
        offered = self.views.list_items(CC_HUD, ["DifficultyDropdownItems"])
        if len(offered) < difficulty:  # Hard not open yet on this account
            return False
        try:
            self.views.set_number(CC_HUD, "SelectedDifficulty", difficulty)
        except daily_ui.UiStop as error:
            self.log(f"daily_mode_cc_difficulty_refused to={difficulty} reason={error}")
            return False
        for _ in range(10):  # the map redraws for the new difficulty
            self.nav.sleep(1.0)
            if self.city_difficulty() == difficulty and self.views.shown(CC_MAP):
                break
        self.log(f"daily_mode_cc_difficulty to={difficulty} now={self.city_difficulty()}")
        return self.city_difficulty() == difficulty

    def city_keys(self) -> dict[str, Any]:
        """The day's keys on stages not cleared yet (the user, 2026-12-18), Hard first, then Normal once
        Hard has nothing left to play ("困难都打不过可以跳转到普通继续"); each stage with the team the game
        keeps for it, its empty slots (all of them on a stage never tried) filled with the strongest
        heroes the stage allows (fill_city_team). A stage lost the rule's times is left for the next one;
        the main boss is never played."""
        self.enter("CursedCity", CC_MAP)
        rule = self.rules.get("modes") or daily_rules.default_modes()
        limit = int(rule.get("cityLosses") or 2)
        losses = self.city_lost  # carried over the run's later passes: a stage given up stays given up
        no_team: set[tuple[int, int]] = set()
        battles = wins = 0
        keys = self.city_key_count()
        for difficulty in (CC_HARD, CC_NORMAL):
            if keys <= 0:
                break
            if not self.to_city_difficulty(difficulty):
                continue
            while keys > 0:
                items = self.views.list_items(CC_MAP, ["Items"])
                stages = sorted((item for item in items if item["values"].get("State") == CC_OPENED
                                 and item["values"].get("Type") != CC_MAIN_BOSS
                                 and (difficulty, int(item["values"].get("Id") or 0)) not in no_team
                                 and losses.get((difficulty, int(item["values"].get("Id") or 0)), 0) < limit),
                                key=lambda item: int(item["values"].get("Id") or 0))
                if not stages:
                    break
                if battles >= CC_SPEND_LIMIT:
                    raise ModeStop("too_many_battles")
                item = stages[0]
                stage = (difficulty, int(item["values"].get("Id") or 0))
                label = str(item["values"].get("Label") or stage[1])
                self.views.map_click(CC_MAP, item, "OpenSelectionDialog", lambda: self.city_difficulty() == difficulty)
                self.views.wait((CC_SELECTION,))
                squad = self.views.values(CC_SELECTION, self.views.child(CC_SELECTION, ["MySquad"]))
                slots = self.views.list_items(CC_SELECTION, ["MySquad", "Squad"])
                filled = sum(1 for slot in slots if slot["values"].get("Filled"))
                power = squad.get("TeamPower")
                # Never tried (no team), or a team kept short of five (test account C 2026-12-18: C3 kept 2,
                # C12 kept 1): the empty slots get the strongest heroes the stage allows.
                if not power or not slots or filled < len(slots):
                    power = self.fill_city_team(label, slots) if slots else None
                    if power is None:
                        self.log(f"daily_mode_cc_no_team stage={label} difficulty={difficulty} filled={filled}/{len(slots)}")
                        no_team.add(stage)
                        self.views.poke(CC_SELECTION, "Close")
                        self.views.gone(CC_SELECTION)
                        continue
                self._put(status="running", stageName=label)
                self.log(f"daily_mode_cc_key_start stage={label} difficulty={difficulty} keys={keys} "
                         f"power={power}")
                won = self.battle(CC_SELECTION, CC_RESULT, CC_MAP)
                battles += 1
                if won:
                    wins += 1
                else:
                    losses[stage] = losses.get(stage, 0) + 1
                self.step.update(battles=battles, won=wins)
                keys = self.city_key_count()
        if not battles:
            if no_team and keys > 0:  # keys left, only stages without enough heroes for their conditions
                raise ModeStop("too_few_heroes")
            return {**self.step, "status": "done"}  # nothing to play: no line
        return self._put(status="done")

    def fill_city_team(self, label: str, slots: list[dict[str, Any]]) -> str | None:
        """A team kept short of five, or none (a stage never tried), filled with the strongest heroes the
        stage allows (the user's choice for untried stages, 2026-12-18). The team screen's list shows only
        heroes that meet the stage's conditions, strongest first in the game's own order (stars, level,
        rarity): live on test account A 2026-12-20, C3 kept 1 hero, filled to 775.95K and won; Hard S19 asked for
        Spirit and Rare/Epic, and the list held only those. Each empty slot gets the next free hero; one
        the team does not take is passed over, one in the vault too. The team's power, or None when not
        every slot could be filled."""
        empty = sum(1 for slot in slots if not slot["values"].get("Filled"))
        picking = self.views.child(CC_SELECTION, ["PickingCollection"])
        heroes = self.views.child(CC_SELECTION, POOL)
        listed = next((int(entry.get("count") or 0) for entry in self.views.probe(CC_SELECTION, picking).get("children") or []
                       if isinstance(entry, dict) and entry.get("name") == POOL[-1]), 0)
        panel = self.views.panel(CC_SELECTION)
        look = min(listed, CC_HERO_LOOK)
        position: int | None = None  # the team screen opens without the list's cursor (live)
        added: list[str] = []
        passed: list[str] = []
        for index in range(look):
            if empty <= 0:
                break
            item = panel.probe([*heroes, index], 1, expect=HERO_ITEM)
            values = item.get("values") or {}
            avatar = _child_values(item, "Avatar")
            if values.get("SelectedByKey") is True:
                position = index
            if values.get("AvatarState") != POOL_FREE or values.get("LockType") != -1 or avatar.get("InStorage"):
                continue
            position, taken = self.add_hero(panel, picking, heroes, position, index, look)
            name = str(avatar.get("Name") or index)
            if taken:
                empty -= 1
                added.append(name)
            else:
                passed.append(name)
        power = self.views.values(CC_SELECTION, self.views.child(CC_SELECTION, ["MySquad"])).get("TeamPower")
        self.log(f"daily_mode_cc_team stage={label} added={added} passed={passed} empty={empty} power={power}")
        return str(power) if empty <= 0 and power else None

    # -- Grim Forest -------------------------------------------------------------------------------
    def energy(self) -> int:
        for item in self.views.list_items(FF_HUD, ["Resources", "Resources", 0]):
            values = item["values"]
            if "FoggyForest_Energy" in str(values.get("IconUrl") or ""):
                value = energy_value(values.get("Value"))
                if value is not None:
                    return value
        raise daily_ui.UiStop("no_forest_energy_read")

    def reachable(self, tried: set[tuple[int, Any]]) -> list[dict[str, Any]]:
        """What a player can play now, in the order played: the chests and altars (each opened for one
        energy, a reward), the battles (enemies, bosses, skulls), then one empty
        slot (the user, 2026-12-19: a slot that is no battle spends energy too; live on test account C: an
        empty slot took one energy, counted for the quest, and opened the slots behind it), the map read
        again after it. The first zone first. A slot tried is left out as what it was then (an empty slot
        turned into an enemy is played). The four bosses, the main boss and mimics never."""
        items = self.views.list_items(FF_MAP, ["Items"])

        def kind(types: tuple[int, ...]) -> list[dict[str, Any]]:
            found = [item for item in items if item["values"].get("Type") in types
                     and item["values"].get("State") == FF_OPENED and item["values"].get("FrameColor") == FF_REACHABLE
                     and (item["index"], item["values"].get("Type")) not in tried]
            return sorted(found, key=lambda item: (FF_FIGHTS.index(item["values"].get("Type"))
                                                   if item["values"].get("Type") in FF_FIGHTS else 0,
                                                   int(item["values"].get("Zone") or 0), item["index"]))

        return kind(FF_OPENS) + kind(FF_FIGHTS) + kind((FF_EMPTY,))[:1]

    def open_slot(self, item: dict[str, Any], difficulty: int) -> tuple[bool, bool]:
        """A slot that is no battle clicked as a player clicks it: whether it was passed (one energy),
        and whether it turned into something else (the game's notices: an empty slot may become a chest
        or an enemy, a chest a mimic; test account C 2026-12-19: EE22 and EE4 cost nothing and stayed open,
        changed). The windows it brings are handled as after a win (an unknown one stops the step)."""
        label = str(item["values"].get("Label") or item["index"])
        kind = item["values"].get("Type")
        before = self.energy()
        self._put(status="running", stageName=label)
        path = self.views.map_click(FF_MAP, item, "OnClick", lambda: not difficulty or self.forest_difficulty() == difficulty)
        passed = changed = False
        now = kind
        for _ in range(8):
            self.nav.sleep(1.0)
            try:
                values = self.views.values(FF_MAP, path)
            except daily_ui.UiStop as stop:
                if str(stop) not in LIST_CHANGED:
                    raise
                continue
            now = values.get("Type")
            passed, changed = values.get("State") == FF_PASSED, now != kind
            if passed or changed:
                break
        self.after_win()
        after = self.energy()
        self.log(f"daily_mode_ff_open slot={label} type={kind} now={now} passed={passed} energy={before}->{after}")
        return passed, changed

    def forest_dropdown(self) -> list[int]:
        """The path of the HUD's difficulty dropdown (FoggyForestDifficultyDropdownContext)."""
        return self.views.child(FF_HUD, [FF_DROPDOWN])

    def forest_difficulty(self) -> int | None:
        value = self.views.values(FF_HUD, self.forest_dropdown()).get("SelectedDifficulty")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def forest_order(self) -> list[int]:
        """The difficulty the forest shows first (the player's last choice), then the other one the
        dropdown offers (the user, 2026-12-19: "当前难度的都已通关，或尝试后判定为失败，可以换难度继续").
        A dropdown not read: the difficulty shown only (0)."""
        try:
            shown = self.forest_difficulty()
            offered = len(self.views.list_items(FF_HUD, [FF_DROPDOWN, "Items"]))
        except daily_ui.UiStop as error:
            if str(error) == "stopped":
                raise
            self.log(f"daily_mode_ff_difficulty_unread reason={error}")
            return [0]
        if shown is None:
            return [0]
        return [shown] + [difficulty for difficulty in (FF_HARD, FF_NORMAL)
                          if difficulty != shown and difficulty <= offered]

    def to_forest_difficulty(self, difficulty: int) -> bool:
        """The map in `difficulty` (the HUD dropdown's value, set as its control sets it: agent
        2026121902); 0: as shown."""
        if not difficulty or self.forest_difficulty() == difficulty:
            return True
        try:
            self.views.set_number(FF_HUD, "SelectedDifficulty", difficulty, self.forest_dropdown())
        except daily_ui.UiStop as error:
            if str(error) == "stopped":
                raise
            self.log(f"daily_mode_ff_difficulty_refused to={difficulty} reason={error}")
            return False
        for _ in range(10):  # the map redraws for the new difficulty
            self.nav.sleep(1.0)
            if self.forest_difficulty() == difficulty and self.views.shown(FF_MAP):
                break
        self.log(f"daily_mode_ff_difficulty to={difficulty} now={self.forest_difficulty()}")
        return self.forest_difficulty() == difficulty

    def grim_forest(self, quest_only: bool = True) -> dict[str, Any]:
        """The forest's battles and slots: until the quest is done, or (quest_only off) until the day's
        energy is spent (a won battle costs one, a chest or an empty slot one). The difficulty shown
        first; when it has nothing left to play (all passed, or each enemy tried and lost), the other."""
        self.enter("FoggyForest", FF_MAP)
        battles = 0
        decks = False
        for difficulty in self.forest_order():
            if not self.to_forest_difficulty(difficulty):
                continue
            if self.views.values(FF_HUD).get("DeckSetUpped") is not True:
                self.log(f"daily_mode_ff_no_deck difficulty={difficulty}")
                continue
            decks = True
            finished, battles = self._forest_battles(difficulty, quest_only, battles)
            if finished:
                break
        else:
            raise ModeStop("no_forest_enemy" if decks else "deck_not_set")
        if not quest_only and not battles:  # nothing left to spend: no line
            return {**self.step, "status": "done"}
        return self._put(status="done")

    def _forest_battles(self, difficulty: int, quest_only: bool, battles: int) -> tuple[bool, int]:
        """One difficulty's battles: whether the run is over (the quest done, the energy spent), and
        the battles so far; not over when this difficulty has no enemy left to reach."""
        tried = {(index, kind) for level, index, kind in self.forest_lost if level == difficulty}
        queue: list[dict[str, Any]] = []
        scanned = False  # the map read since the last win (a won slot may open new ones)
        while True:
            if quest_only:
                quest = self._progress(GRIM_FOREST)
                if quest.get("status") != "open":
                    return True, battles
            energy = self.energy()
            if not quest_only and not battles:
                self.log(f"daily_mode_ff_spend energy={energy}")
            if energy <= 0:
                if not quest_only:
                    return True, battles  # every point of the day spent
                raise ModeStop("no_forest_energy")
            if battles >= (FF_BATTLE_LIMIT if quest_only else FF_SPEND_LIMIT):
                raise ModeStop("too_many_battles")
            if not queue and not scanned:
                queue = self.reachable(tried)
                scanned = True
            if not queue:
                self.log(f"daily_mode_ff_difficulty_done difficulty={difficulty} tried={len(tried)}")
                return False, battles
            item = queue.pop(0)
            tried.add((item["index"], item["values"].get("Type")))
            if item["values"].get("Type") not in FF_FIGHTS:
                passed, changed = self.open_slot(item, difficulty)
                battles += 1  # an action that spends energy, as a battle does
                if not quest_only:
                    self.step.update(opened=int(self.step.get("opened") or 0) + (1 if passed else 0))
                if passed or changed:  # the map changed: what is in reach read again
                    queue, scanned = [], False
                continue
            label = str(item["values"].get("Label") or item["index"])
            self.views.map_click(FF_MAP, item, "OnClick", lambda: not difficulty or self.forest_difficulty() == difficulty)
            self.views.wait((FF_SELECTION,))
            self._put(status="running", stageName=label)
            self.roll()
            power = self.pick_team()
            self.log(f"daily_mode_ff_start stage={label} zone={item['values'].get('Zone')} power={power}")
            won = self.battle(FF_SELECTION, FF_RESULT, FF_MAP)
            if not won:
                self.forest_lost[(difficulty, item["index"], item["values"].get("Type"))] = 1
            battles += 1
            if not quest_only:
                self.step.update(battles=int(self.step.get("battles") or 0) + 1,
                                 won=int(self.step.get("won") or 0) + (1 if won else 0))
            if won:
                scanned = False
                # A win changes the map: the chests and empty slots queued before are read again
                # (test account C 2026-12-19: EE22 queued before four wins took a click and nothing else).
                queue = [entry for entry in queue if entry["values"].get("Type") in FF_FIGHTS]
                self.after_win()

    def roll(self) -> None:
        """The team screen's own roll (free) when nothing is rolled yet; its window closed unpressed."""
        pool = self.pool()
        if any(hero["state"] in (POOL_FREE, POOL_IN_TEAM) for hero in pool):
            self.log("daily_mode_ff_already_rolled")
            return
        self.views.poke(FF_SELECTION, "TryRollHeroes")
        self.views.wait((FF_ROLL,))
        self.log(f"daily_mode_ff_rolled coins={self.views.values(FF_ROLL).get('RefreshCount')}")
        self.views.poke(FF_ROLL, "Close")  # never its own roll button: a re-roll costs a coin
        self.views.gone(FF_ROLL)

    def pool(self) -> list[dict[str, Any]]:
        heroes = []
        for item in self.views.list_items(FF_SELECTION, POOL, depth=1):
            avatar = _child_values(item, "Avatar")
            heroes.append({"index": item["index"], "name": avatar.get("Name"), "level": avatar.get("Level"),
                           "rarity": avatar.get("Rarity"), "grade": avatar.get("Grade"),
                           "ascend": avatar.get("AscendGrade"), "state": item["values"].get("AvatarState"),
                           "cursor": item["values"].get("SelectedByKey") is True})
        return heroes

    def pick_team(self) -> str:
        """The best rolled heroes in the team, added with the list's keyboard moves: the team's power."""
        squad_path = self.views.child(FF_SELECTION, ["MySquad"])
        size = int(self.views.values(FF_SELECTION, squad_path).get("SquadSize") or 5)
        pool = self.pool()
        have = sum(1 for hero in pool if hero["state"] == POOL_IN_TEAM)
        free = sorted((hero for hero in pool if hero["state"] == POOL_FREE), key=hero_rank)
        if have + len(free) < size:
            raise ModeStop("too_few_rolled")
        picking = self.views.child(FF_SELECTION, ["PickingCollection"])
        heroes = self.views.child(FF_SELECTION, POOL)
        panel = self.views.panel(FF_SELECTION)
        cursor = next((hero["index"] for hero in pool if hero["cursor"]), None)
        for hero in free[:size - have]:
            cursor, _ = self.add_hero(panel, picking, heroes, cursor, hero["index"], len(pool))
        pool = self.pool()
        if sum(1 for hero in pool if hero["state"] == POOL_IN_TEAM) < size:
            raise ModeStop("team_not_set")
        names = [hero["name"] for hero in pool if hero["state"] == POOL_IN_TEAM]
        power = str(self.views.values(FF_SELECTION, squad_path).get("TeamPower") or "")
        self.log(f"daily_mode_ff_team heroes={names} power={power}")
        return power

    def add_hero(self, panel: Panel, picking: list[int], heroes: list[int], position: int | None, target: int,
                 looked: int) -> tuple[int, bool]:
        """The list's keyboard cursor moved onto this hero (from where it is; checked before the add, so
        no other hero goes in) and 添加 pressed: where the cursor is, whether the hero is in the team now
        (a hero the stage does not take stays out). `looked`: list items searched for a lost cursor."""
        for _ in range(3):
            if position is None:  # the first move puts the cursor on the first hero
                panel.press("MoveHeroSelectionRight", picking)
                position = 0
            for move in moves(position, target):
                panel.press("MoveHeroSelection" + move, picking)
            if (panel.probe([*heroes, target], expect=HERO_ITEM).get("values") or {}).get("SelectedByKey") is True:
                panel.press("AddSelectedHero", picking)
                for _ in range(4):  # the team takes the hero a moment later
                    self.nav.sleep(0.15)
                    if (panel.probe([*heroes, target], expect=HERO_ITEM).get("values") or {}).get("AvatarState") == POOL_IN_TEAM:
                        return target, True
                return target, False
            position = next((index for index in range(looked) if (panel.probe([*heroes, index], expect=HERO_ITEM)
                                                                  .get("values") or {}).get("SelectedByKey") is True), None)
            self.log(f"daily_mode_cursor_elsewhere at={position} wanted={target}")
        raise ModeStop("hero_not_selected")

    def after_win(self) -> None:
        """The windows a won battle (or an opened slot) brings on the map: the level-up shown and closed,
        its card chosen, a window that only tells closed; any other stops the step (a choice is the
        player's, e.g. the curio choice)."""
        for _ in range(6):
            self.nav.sleep(1.5)
            roots = self.views.roots()
            if FF_LEVEL_UP in roots:
                self.log(f"daily_mode_ff_level_up level={self.views.values(FF_LEVEL_UP).get('Level')}")
                self.views.poke(FF_LEVEL_UP, "Close")
                self.views.gone(FF_LEVEL_UP)
                continue
            if FF_CARDS in roots:
                self.choose_card()
                continue
            told = next((name for name in FF_INFO_WINDOWS if name in roots), None)
            if told:
                self.log(f"daily_mode_ff_window_closed {told}")
                self.views.poke(told, "Close")
                self.views.gone(told)
                continue
            other = sorted(name for name in roots if name.startswith(("FoggyForest", "Curios"))
                           and name.endswith("OverlayContext"))
            if other:
                self.log(f"daily_mode_ff_unknown_window {other}")
                raise ModeStop("forest_window_unknown")
            return

    def choose_card(self) -> None:
        cards = []
        for item in self.views.list_items(FF_CARDS, ["Cards", "List"], depth=2):
            inner = next((child.get("context") or {} for child in item["children"]
                          if isinstance(child, dict) and child.get("name") == "InnerContext"), {})
            avatar = next(((child.get("context") or {}).get("values") or {} for child in inner.get("children") or []
                           if isinstance(child, dict) and child.get("name") == "Avatar"), {})
            name = re.sub(r"<[^>]*>", "", str(avatar.get("Name") or "")).replace("\r", "").replace("\n", " ").strip()
            cards.append({"index": item["index"], "rarity": avatar.get("Rarity"), "rank": avatar.get("Rank"),
                          "name": name})
        if not cards:
            raise ModeStop("forest_window_unknown")
        card = sorted(cards, key=card_rank)[0]
        self.log(f"daily_mode_ff_card chosen={card} of={cards}")
        self.views.poke(FF_CARDS, "Click", self.views.child(FF_CARDS, ["Cards", "List", card["index"]]))
        self.nav.sleep(0.8)
        if self.views.values(FF_CARDS).get("CardSelected") is not True:
            raise ModeStop("card_not_selected")
        self.views.poke(FF_CARDS, "Collect")
        self.views.gone(FF_CARDS)
