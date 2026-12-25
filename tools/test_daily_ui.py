from __future__ import annotations

import random

from daily_ui import (ARENA_ENTRY, CAMPAIGN_REGION, CLOSE, DIFFICULTY, DUNGEON_REGION, FW_REGION, HOME, MENU_ARENA,
                      MENU_CAMPAIGN, MENU_DUNGEONS, MENU_FACTION_WARS, PAUSE_LOOK, PAUSE_RESULT, PVE_LOBBY,
                      PVE_RESTART, PVE_WORLD, REQUEST_ARENA_UI, REQUEST_UI_PRESS,
                      REQUEST_UI_STATE, SCREEN_KIND, STAGE, VILLAGE_BATTLE, Navigator, UiStop)
from daily_ui import ERROR_BOX, REQUEST_UI_POKE, REQUEST_UI_PROBE, VIEW_LIST, class_hash

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}


def stages_of(region: int, difficulty: int) -> list[int]:
    return [region * 10000 + difficulty * 1000 + number for number in range(1, 4)]


class Screens:
    """A fake game: a stack of screens; each button moves it as the game does."""

    def __init__(self, stack, *, campaign=1, dungeon=1, blocked=0, empty_reads=0, listed=None, home=True,
                 stays=()):
        self.now = 0.0
        self.home = home  # whether HOME works
        self.stays = stays  # screens the jump home leaves open (outside the routing)
        self.stack = [dict(screen) for screen in stack]  # {"name", plus "region" for stage lists}
        self.campaign, self.dungeon = campaign, dungeon
        self.fw = 1  # Faction Wars: Normal
        self.blocked = blocked  # reads while a result's buttons are still blocked
        self.shown = {id(screen): 0.0 for screen in self.stack}
        self.presses = []  # (time, button, argument, screen in front)
        self.empty_reads = empty_reads  # reads of a fresh stage list before the game fills it
        self.listed = listed  # the stages a list shows (default: its region's at its difficulty)
        self.unfilled = 0

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def top(self):
        return self.stack[-1]

    def push(self, *screens):
        for screen in screens:
            self.stack.append(dict(screen))
            self.shown[id(self.stack[-1])] = self.now
            if screen["name"].endswith("Stages"):
                self.unfilled = self.empty_reads

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), \
            f"the agent request rule (inject_probe): {ids}"
        if kind == REQUEST_UI_STATE:
            screens = {s["name"]: int((self.now - self.shown[id(s)]) * 1000) for s in self.stack}
            answer = {"status": "captured", "battle": {"active": False}, "screens": screens}
            top = self.top()
            if top["name"] == "fwStages":
                answer["stages"] = stages_of(top["region"], self.fw)
            if any(s["name"] == "fwHud" for s in self.stack):
                answer["fwDifficulty"] = self.fw
            if top["name"] in ("dungeonStages", "campaignStages"):
                answer["stages"] = [] if self.unfilled else self.listed if self.listed is not None else stages_of(
                    top["region"], self.dungeon if top["name"] == "dungeonStages" else self.campaign)
                self.unfilled = max(0, self.unfilled - 1)
                if top["name"] == "dungeonStages":
                    answer["dungeonDifficulty"] = self.dungeon
            if any(s["name"] == "campaignHud" for s in self.stack):
                answer["campaignDifficulty"] = self.campaign
            if top["name"].endswith("Result"):
                answer["pveResultBlocked"] = self.blocked > 0
                self.blocked = max(0, self.blocked - 1)
            return answer
        if kind == REQUEST_ARENA_UI:  # an arena result's own button: its next page, then the list
            top = self.top()
            self.presses.append((self.now, "arena", ids[1], top["name"]))
            if not top["name"].endswith("Result"):
                return {"status": "rejected", "reason": "no_result"}
            if top.get("pages", 1) > 1:
                top["pages"] -= 1  # the reward page: the same screen in front
            else:
                self.stack.pop()
                self.push({"name": "arenaList"})
            return {"status": "pressed"}
        assert kind == REQUEST_UI_PRESS
        button, argument = ids[0], ids[1] - 1  # sent plus one
        top = self.top()
        self.presses.append((self.now, button, argument, top["name"]))
        if button == VILLAGE_BATTLE and top["name"] == "village":
            self.push({"name": "battleMenu"})
        elif button == MENU_DUNGEONS and top["name"] == "battleMenu":
            self.stack.pop()
            self.push({"name": "dungeonMap"}, {"name": "dungeonHud"})
        elif button == MENU_CAMPAIGN and top["name"] == "battleMenu":
            self.stack.pop()
            self.push({"name": "campaignMap"}, {"name": "campaignHud"})
        elif button == MENU_FACTION_WARS and top["name"] == "battleMenu":
            self.stack.pop()
            self.push({"name": "fwHud"}, {"name": "fwMap"})
        elif button == FW_REGION and top["name"] == "fwMap":
            self.push({"name": "fwStages", "region": argument})
        elif button == DIFFICULTY and top["name"] in ("fwMap", "fwHud"):
            self.fw = argument
        elif button == MENU_ARENA and top["name"] == "battleMenu":
            self.stack.pop()
            self.push({"name": "arenaHud"}, {"name": "arenaMap"})
        elif button == ARENA_ENTRY and top["name"] == "arenaMap":
            self.push({"name": "tagDialog"}, {"name": "tagList"} if argument == 2 else {"name": "arenaList"})
        elif button == DUNGEON_REGION and top["name"] == "dungeonHud":
            self.push({"name": "dungeonStages", "region": argument})
        elif button == CAMPAIGN_REGION and top["name"] == "campaignHud":
            self.push({"name": "campaignStages", "region": argument})
        elif button == DIFFICULTY:
            if top["name"] == "dungeonStages":
                self.dungeon = argument
            else:
                self.campaign = argument
        elif button == STAGE and top["name"].endswith("Stages"):
            self.push({"name": "fwSelection" if top["name"] == "fwStages" else "pveSelection"})
        elif button in (PVE_RESTART, PVE_WORLD, PVE_LOBBY) and top["name"].endswith("Result"):
            if self.blocked:
                return {"status": "waiting", "reason": "result_buttons_blocked"}
            region = top.get("region", 0)
            self.stack = [s for s in self.stack if s["name"] == "village"] or [{"name": "village"}]
            if button == PVE_RESTART:
                self.push({"name": "pveSelection"})
            elif button == PVE_WORLD:
                self.push({"name": "dungeonMap"}, {"name": "dungeonHud"}, {"name": "dungeonStages", "region": region})
        elif button == HOME and self.home:
            kept = [s for s in self.stack if s["name"] in self.stays]
            village = [s for s in self.stack if s["name"] == "village"]
            self.stack = village
            self.push(*([] if village else [{"name": "village"}]), *kept)
        elif button == CLOSE:
            owner = KIND_NAME[argument]
            index = max(i for i, s in enumerate(self.stack) if s["name"] == owner)
            del self.stack[index:]
            if owner in ("dungeonHud", "campaignHud", "arenaHud") and self.stack and self.stack[-1]["name"].endswith("Map"):
                self.stack.pop()
                self.push({"name": "battleMenu"})
        else:
            return {"status": "rejected", "reason": f"not_on_{top['name']}"}
        return {"status": "pressed"}


def navigator(screens):
    return Navigator(screens.ask, sleep=screens.sleep, clock=screens.clock, rng=random.Random(3))


REGIONS = {stage: region for region in (105, 206, 216) for difficulty in (1, 2, 3, 4)
           for stage in stages_of(region, difficulty)}


def buttons(screens):
    return [(button, argument) for _, button, argument, _ in screens.presses]


def test_active_background_slot_does_not_loop_back_to_same_stage():
    game = Screens([{"name": "village"}, {"name": "fwStages", "region": 511}])
    nav = navigator(game)
    original = nav.press
    closed = []
    def press(*args, **kwargs):
        original(*args, **kwargs)
        return {"screens": {"backgroundStatus": 1}, "backgroundStatus": {"results": False}}
    nav.press = press
    nav.back = lambda state, top: closed.append(top)
    try:
        nav.to_stage({"region": 511, "id": stages_of(511, 1)[0]}, region_of={}, area="factionWars")
    except UiStop as stop:
        assert str(stop) == "background_busy"
    else:
        raise AssertionError("busy run ignored")
    assert closed == ["backgroundStatus"] and buttons(game) == [(STAGE, stages_of(511, 1)[0])]


def test_passive_wait_never_presses_on_other_screens_and_resumes():
    game = Screens([{"name": "village"}])
    nav = navigator(game)
    screens = iter(("market", "messageBox", "backgroundStatus", "fwStages"))
    def read(kind, ids, timeout):
        assert kind == REQUEST_UI_STATE
        return {"status": "captured", "screens": {next(screens): 1}}
    nav.ask = read
    reports = []
    state = nav.wait_on_screen("crypts", lambda s: "fwStages" in s["screens"], 30, 4, lambda **s: reports.append(s))
    assert "fwStages" in state["screens"] and game.now == 12
    assert [row["away"] for row in reports] == [True, False]


def test_explicit_return_performs_only_one_navigation():
    game = Screens([{"name": "village"}])
    nav = navigator(game)
    navigations = []
    nav.resume_background = lambda: game.now == 8
    def reopen():
        navigations.append(game.now)
        return {"screens": {"battleMenu": 1}}
    nav.wait_on_screen("fortress", lambda s: "battleMenu" in s["screens"], 20, 4, lambda **kw: None, reopen)
    assert navigations == [8]


def test_a_dungeon_stage_is_reached_from_the_village_with_its_difficulty() -> None:
    screens = Screens([{"name": "village"}])
    stage = {"id": 2062002, "region": 206, "difficulty": 2}
    navigator(screens).to_stage(stage, campaign=False, region_of=REGIONS)
    assert buttons(screens) == [(VILLAGE_BATTLE, 0), (MENU_DUNGEONS, 0), (DUNGEON_REGION, 206), (DIFFICULTY, 2),
                                (STAGE, 2062002)]
    assert screens.top()["name"] == "pveSelection"
    # Every click after a look at its screen.
    times = [t for t, *_ in screens.presses]
    assert times[0] >= PAUSE_LOOK[0] and all(b - a >= PAUSE_LOOK[0] for a, b in zip(times, times[1:]))


def test_another_stage_after_a_result_goes_through_the_maps() -> None:
    screens = Screens([{"name": "village"}, {"name": "dungeonResult", "region": 206}], blocked=2)
    stage = {"id": 1053001, "region": 105, "difficulty": 3}
    navigator(screens).to_stage(stage, campaign=True, region_of=REGIONS, last_stage=2062002)
    assert buttons(screens) == [(PVE_WORLD, 0), (CLOSE, SCREEN_KIND["dungeonStages"]), (CLOSE, SCREEN_KIND["dungeonHud"]),
                                (MENU_CAMPAIGN, 0), (DIFFICULTY, 3), (CAMPAIGN_REGION, 105), (STAGE, 1053001)]
    assert screens.presses[0][0] >= PAUSE_RESULT[0]  # the result is read first


def test_the_same_stage_is_replayed_from_its_result() -> None:
    screens = Screens([{"name": "village"}, {"name": "campaignResult", "region": 105}], blocked=3)
    navigator(screens).to_stage({"id": 1053001, "region": 105, "difficulty": 3}, campaign=True, region_of=REGIONS,
                                last_stage=1053001)
    assert buttons(screens) == [(PVE_RESTART, 0)] and screens.top()["name"] == "pveSelection"


def test_the_arena_list_is_reached_from_a_pve_result() -> None:
    screens = Screens([{"name": "village"}, {"name": "dungeonResult", "region": 216}])
    navigator(screens).to_arena_list(2)
    assert buttons(screens) == [(PVE_LOBBY, 0), (VILLAGE_BATTLE, 0), (MENU_ARENA, 0), (ARENA_ENTRY, 2)]
    assert screens.top()["name"] == "tagList"


def test_screen_kinds_are_found_without_a_shared_table() -> None:
    """The shared OnEnabled targets run on several game threads: a std::unordered_map written
    there corrupted the heap and crashed the game (2026-12-09)."""
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    kind = source[source.index("int ui_kind_of(void* self) {"):]
    kind = kind[:kind.index("\n}\n")]
    assert "unordered_map" not in kind and "std::mutex" not in kind and "compare_exchange_strong" in kind


def test_screen_tracking_hooks_are_installed_after_every_other_hook() -> None:
    """The screen hooks share OnEnabled targets; installed before the result hooks they kept the
    Hydra and Chimera result screens unobserved and those runs stopped (2026-12-09)."""
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    ui = source.index("install_ui_screen_hooks(api);")
    assert source.index("install_result_ui_hooks({battle_finish_on_enabled") < ui
    assert source.index("install_web_cache_path_hooks(api);") < ui
    assert source.index("install_arena_selection_hook(\n") < ui and source.index("install_pve_selection_hook(find_method_by_name") < ui
    # Every detour on a target the screen hooks may share notes screens itself.
    for detour in ("void __fastcall hook_result_ui(", "void __fastcall hook_selection_base_on_enabled(",
                   "void __fastcall hook_arena3x3_selection_on_enabled(", "void __fastcall hook_pve_selection_on_enabled("):
        body = source[source.index(detour):]
        assert "note_ui_screen(self)" in body[:body.index("\n}\n")], detour


def test_screens_shown_before_the_agent_are_found_on_screen() -> None:
    """The village was open when the agent was hot reloaded: no OnEnabled, so the run read
    an unknown screen (2026-12-09). With nothing tracked, the views on screen are searched."""
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    state = source[source.index("void capture_ui_state(const BonusRequest& request) {"):]
    state = state[:state.index("\nvoid ", 10)]
    assert "discover_ui_screens(model, roots)" in state and state.index("discover_ui_screens") < state.index('"screens\\":{')
    discover = source[source.index("int discover_ui_screens("):]
    discover = discover[:discover.index("\n}\n")]
    assert '"FindObjectsOfType"' in discover and '"<Context>k__BackingField"' in discover


def test_from_the_arena_map_a_campaign_stage_is_reached_through_the_village() -> None:
    screens = Screens([{"name": "village"}, {"name": "arenaHud"}, {"name": "arenaMap"}])
    navigator(screens).to_stage({"id": 1051001, "region": 105, "difficulty": 1}, campaign=True, region_of=REGIONS)
    assert buttons(screens)[:2] == [(HOME, 0), (VILLAGE_BATTLE, 0)] and screens.top()["name"] == "pveSelection"


def test_a_difficulty_is_changed_through_its_property_only() -> None:
    """The maps listen to their difficulty property; neither registers a command for it
    (no_command_OnDifficultyChanged, 2026-12-09), and its setter is Set(value, sender)."""
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    case = source[source.index("case kUiPressDifficulty: {"):]
    case = case[:case.index("case kUiPressPveRestart:")]
    assert '"Set", 2' in case and '"set_Value"' not in case and 'press_command' not in case
    # The property holds the DifficultyId itself: set Hard as an index switched to Hard instead of
    # Brutal (2026-12-09).
    assert "int value = argument;" in case and "argument - 1" not in case
    state = source[source.index("void capture_ui_state(const BonusRequest& request) {"):]
    state = state[:state.index("\nvoid ", 10)]
    assert '"_selectedDifficulty") + 1' not in state


def test_a_stage_list_is_read_once_the_game_filled_it() -> None:
    screens = Screens([{"name": "village"}], empty_reads=3)
    navigator(screens).to_stage({"id": 1123003, "region": 112, "difficulty": 3}, campaign=True,
                                region_of={1123003: 112})
    assert buttons(screens)[-2:] == [(CAMPAIGN_REGION, 112), (STAGE, 1123003)]
    assert sum(1 for button, _ in buttons(screens) if button == CAMPAIGN_REGION) == 1  # no back and forth


def test_a_stage_missing_from_its_own_list_stops_without_going_back_and_forth() -> None:
    screens = Screens([{"name": "village"}], campaign=3, listed=[1124001, 1124002])
    try:
        navigator(screens).to_stage({"id": 1123007, "region": 112, "difficulty": 3}, campaign=True,
                                    region_of={1123007: 112})
    except UiStop as stop:
        assert str(stop) == "stage_not_listed"
    else:
        raise AssertionError("a missing stage must stop")
    assert sum(1 for button, _ in buttons(screens) if button == CAMPAIGN_REGION) == 1


def test_a_faction_wars_stage_is_reached_through_its_map_and_difficulty() -> None:
    screens = Screens([{"name": "village"}])
    target = stages_of(508, 2)[2]
    navigator(screens).to_stage({"id": target, "region": 508, "difficulty": 2}, area="factionWars",
                                region_of={target: 508})
    assert buttons(screens) == [(VILLAGE_BATTLE, 0), (MENU_FACTION_WARS, 0), (DIFFICULTY, 2), (FW_REGION, 508),
                                (STAGE, target)]
    assert screens.top()["name"] == "fwSelection"


def test_a_normal_crypt_stage_with_difficulty_none_keeps_the_map_on_normal() -> None:
    screens = Screens([{"name": "village"}])
    target = stages_of(516, 1)[1]
    navigator(screens).to_stage({"id": target, "region": 516, "difficulty": 9}, area="factionWars",
                                region_of={target: 516})
    assert (DIFFICULTY, 9) not in buttons(screens) and buttons(screens)[-1] == (STAGE, target)


def test_an_unknown_screen_is_left_straight_to_the_village() -> None:
    screens = Screens([{"name": "championCollection"}])  # a screen the run does not know
    navigator(screens).to_arena_list(1)
    assert buttons(screens)[0] == (HOME, 0) and screens.top()["name"] == "arenaList"


def test_an_unknown_screen_stops_the_run_when_the_way_home_is_refused() -> None:
    screens = Screens([{"name": "championCollection"}], home=False)  # a screen the run does not know
    try:
        navigator(screens).to_arena_list(1)
    except UiStop as stop:
        assert str(stop) == "unknown_screen"
    else:
        raise AssertionError("an unknown screen must stop")


def test_the_buildings_are_left_straight_to_the_village() -> None:
    """2026-12-09: a market champion's page was not known and the next quest stopped. The user:
    the jump to the village sends nothing to the server, so leave screens with it."""
    for stack in (["portal", "vaultConfirm"], ["shop", "market", "buySlots"]):
        screens = Screens([{"name": "village"}] + [{"name": name} for name in stack])
        navigator(screens).to_village()
        assert buttons(screens) == [(HOME, 0)] and screens.top()["name"] == "village"
    target = stages_of(206, 1)[0]
    screens = Screens([{"name": "village"}, {"name": "shop"}, {"name": "market"}])
    navigator(screens).to_stage({"id": target, "region": 206, "difficulty": 1}, area="dungeon", region_of=REGIONS)
    assert buttons(screens)[0] == (HOME, 0) and buttons(screens)[-1] == (STAGE, target)
    # A pop-up the jump leaves open (live 2026-12-13: the champion page, the item window, the
    # artifact upgrade): its own close button first, no 20 s lost on a jump that changes nothing.
    for name in ("heroInfo", "prizeInfo", "artifactUpgrade"):
        screens = Screens([{"name": "village"}, {"name": "shop"}, {"name": "market"}, {"name": name}],
                          stays=(name,))
        navigator(screens).to_village()
        assert buttons(screens) == [(CLOSE, SCREEN_KIND[name]), (HOME, 0)] and screens.top()["name"] == "village"


def test_the_market_and_the_tavern_are_left_with_their_own_back_buttons() -> None:
    # When the game refuses the jump home. The market is a tab of the shop dialog: the dialog's
    # back button closes both.
    screens = Screens([{"name": "village"}, {"name": "shop"}, {"name": "market"}], home=False)
    target = stages_of(206, 1)[0]
    navigator(screens).to_stage({"id": target, "region": 206, "difficulty": 1}, area="dungeon", region_of=REGIONS)
    assert buttons(screens)[:2] == [(HOME, 0), (CLOSE, SCREEN_KIND["shop"])] and buttons(screens)[-1] == (STAGE, target)
    screens = Screens([{"name": "village"}, {"name": "tavern"}], home=False)
    navigator(screens).to_village()
    assert buttons(screens) == [(HOME, 0), (CLOSE, SCREEN_KIND["tavern"])] and screens.top()["name"] == "village"
    screens = Screens([{"name": "village"}, {"name": "shop"}, {"name": "market"}], home=False)
    navigator(screens).to_arena_list(1)
    assert buttons(screens)[:2] == [(HOME, 0), (CLOSE, SCREEN_KIND["shop"])] and screens.top()["name"] == "arenaList"


def test_an_arena_result_with_a_reward_page_is_paged_through_on_the_way_home() -> None:
    # The result page's button opens the reward page, the same screen in front: no wait for a change
    # (it ran out on test account C 2026-12-14 and the run took the tower's Hard difficulty for unavailable).
    screens = Screens([{"name": "village"}, {"name": "arenaHud"}, {"name": "arenaMap"},
                       {"name": "arenaResult", "pages": 2}])
    state = navigator(screens).to_village()
    assert [press for press in screens.presses if press[1] == "arena"] == [
        (press[0], "arena", 1, "arenaResult") for press in screens.presses if press[1] == "arena"]
    assert sum(1 for press in screens.presses if press[1] == "arena") == 2
    assert screens.top()["name"] == "village" and "village" in state["screens"]
    assert screens.now < 30  # no 20-second wait for a change that does not come


class BoxGame:
    """The village with a message box over it, read and pressed as the game's open views (the
    connection error box as it showed on test account C, 2026-12-18)."""

    def __init__(self, error="GameCmd [ CmdException t:CreateBattle ] [ WebException w:SecureChannelFailure ]",
                 fails=0):
        self.now = 0.0
        self.box, self.error, self.fails = True, error, fails  # fails: tries that fail again
        self.pressed, self.lists = [], 0

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def context(self, path):
        if not path:
            return {"class": ERROR_BOX, "commands": ["OutOfFrameClick", "CrossAction", "CopyErrorInfo"],
                    "values": {"TitleText": "连接错误", "ErrorData": self.error},
                    "children": [{"i": 0, "name": "CheckBox"}, {"i": 1, "name": "Buttons", "count": 2}]}
        assert path[0] == 1 and path[1] in (0, 1), path
        return {"class": "MessageBoxButtonContext", "commands": ["OnClick"],
                "values": {"Type": path[1], "Title": ["继续", "再次尝试"][path[1]]}, "children": []}

    def ask(self, kind, ids, timeout):
        if kind == REQUEST_UI_STATE:
            return {"status": "captured", "battle": {"active": False},
                    "screens": {"villageMain": 9000, **({"messageBox": 500} if self.box else {})}}
        if kind == REQUEST_UI_PROBE and ids == [VIEW_LIST]:
            self.lists += 1
            return {"status": "captured", "views": [{"n": 0, "class": "UserResourceContext"},
                                                    *([{"n": 1, "class": ERROR_BOX}] if self.box else [])]}
        assert ids[0] == 1001 and self.box, ids
        if kind == REQUEST_UI_PROBE:
            return {"status": "captured", "context": self.context([value - 1 for value in ids[2:]])}
        if kind == REQUEST_UI_POKE:
            path = [value - 1 for value in ids[2:-1]]
            context = self.context(path)
            assert ids[-1] == class_hash(context["class"]), "class hash"
            self.pressed.append((tuple(path), context["commands"][ids[1] - 1]))
            if self.fails:
                self.fails -= 1  # it failed again: the box is back
            else:
                self.box = False
            return {"status": "pressed"}
        raise AssertionError(kind)


def box_nav(game, log):
    return Navigator(game.ask, log=log.append, sleep=game.sleep, clock=game.clock, rng=random.Random(1))


def test_the_connection_error_box_is_answered_with_retry_and_the_screens_go_on() -> None:
    game, log = BoxGame(fails=1), []
    state = box_nav(game, log).state()
    assert "messageBox" not in state["screens"]
    assert game.pressed == [((1, 1), "OnClick"), ((1, 1), "OnClick")]  # 再次尝试, twice; never 继续
    assert [line.split(" error=")[0] for line in log] == ["daily_ui_connection_retry try=1",
                                                          "daily_ui_connection_retry try=2"]
    assert log[0].endswith("error=GameCmd [ CmdException t:CreateBattle ] [ WebException w:SecureChannelFailure ]")


def test_a_message_box_without_a_server_error_is_never_pressed_and_read_sparingly() -> None:
    game, log = BoxGame(error=None), []
    nav = box_nav(game, log)
    assert "messageBox" in nav.state()["screens"] and nav.state() and game.pressed == [] and game.lists == 1
    game.sleep(3.0)
    nav.state()
    assert game.lists == 2 and game.pressed == [] and not log


def test_a_box_that_keeps_coming_back_stops_the_step() -> None:
    game, log = BoxGame(fails=99), []
    try:
        box_nav(game, log).state()
    except UiStop as stop:
        assert str(stop) == "connection_error"
    else:
        raise AssertionError("no stop")
    assert len(game.pressed) == 6 and log[-1].startswith("daily_ui_connection_lost tries=6")


class BattleGame:
    """A battle the run waits for, its battle screen read as the game's open views (test account A, 2026-12-19:
    a Cursed City battle with auto off waited at turn 1)."""

    def __init__(self, auto=False, interactable=True, length=60.0):
        self.now, self.auto, self.interactable = 0.0, auto, interactable
        self.turn_at = None if not auto else 0.0  # when the turns began (auto on)
        self.length, self.pressed, self.lists = length, [], 0

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def active(self):
        return self.turn_at is None or self.now - self.turn_at < self.length

    def hud(self):
        return {"class": "BattleHUDContext", "commands": ["Close", "AccumulatedTime", "OnChangeModeHit", "OnPauseClick"],
                "values": {"IsAutoEnabled": self.auto, "IsAutoModeInteractable": self.interactable}, "children": []}

    def ask(self, kind, ids, timeout):
        assert self.now < 3600, "the battle never ended"
        if kind == REQUEST_UI_STATE:
            active = self.active()
            return {"status": "captured", "battle": {"active": active, "scene": active, "state": 5 if active else 6},
                    "screens": {} if active else {"villageMain": 9000}}
        if kind == REQUEST_UI_PROBE and ids == [VIEW_LIST]:
            self.lists += 1
            return {"status": "captured", "views": [{"n": 0, "class": "SkillContext"}, {"n": 14, "class": "BattleHUDContext"}]}
        assert ids[0] == 1014, ids
        if kind == REQUEST_UI_PROBE:
            return {"status": "captured", "context": self.hud()}
        if kind == REQUEST_UI_POKE:
            assert ids[-1] == class_hash("BattleHUDContext"), "class hash"
            command = self.hud()["commands"][ids[1] - 1]
            self.pressed.append(command)
            if command == "OnChangeModeHit":
                self.auto = not self.auto
                self.turn_at = self.now if self.auto else None
            return {"status": "pressed"}
        raise AssertionError(kind)


def test_a_battle_waiting_for_the_player_gets_its_auto_button_pressed_once() -> None:
    game, log = BattleGame(auto=False), []
    state = box_nav(game, log).state()
    assert "villageMain" in state["screens"] and game.pressed == ["OnChangeModeHit"]
    assert log == ["daily_ui_battle_auto_on status=pressed reason=None"]
    # Auto already on: looked at now and then, never pressed (it would turn auto off).
    game, log = BattleGame(auto=True, length=100.0), []
    box_nav(game, log).state()
    assert game.pressed == [] and 3 <= game.lists <= 8 and not log
    # A battle whose mode a player cannot change (the game's own): left alone.
    game, log = BattleGame(auto=False, interactable=False), []
    game.turn_at = 0.0
    box_nav(game, log).state()
    assert game.pressed == []

def test_a_stale_battle_menu_is_read_again_before_navigating():
    screens = Screens([{"name": "village"}])
    nav = navigator(screens)
    original = nav.ask
    refused = []
    def ask(kind, ids, timeout):
        if kind == REQUEST_UI_PRESS and ids[0] == MENU_DUNGEONS and not refused:
            refused.append(True)
            screens.stack.pop()
            return {"status": "rejected", "reason": "not_on_battleMenu"}
        return original(kind, ids, timeout)
    nav.ask = ask
    nav.to_stage({"id": 2062002, "region": 206, "difficulty": 2}, region_of=REGIONS)
    assert refused and screens.top()["name"] == "pveSelection"
    assert buttons(screens).count((STAGE, 2062002)) == 1
