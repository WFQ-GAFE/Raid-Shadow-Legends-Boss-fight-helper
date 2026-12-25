"""Moving through the game's screens one button at a time, as a player does.

The daily run never jumps into a battle: it goes village -> Battle -> the battle menu -> a map ->
a region's stage list -> the stage's team selection, or back from a result screen with its own buttons
(Replay for the same stage, Map or Village otherwise). Each screen is looked at for a moment before the
next click, and every click waits for the next screen to come up.

Agent requests (team_data slot): 15 ui_state (which tracked screens show and for how long, the stage
list that shows, the maps' difficulty, whether a PvE result's buttons are still blocked by its
animations), 16 ui_press (one button: the command its view is bound to, as a click runs it).
"""
from __future__ import annotations

import random
import time
from typing import Any, Callable

REQUEST_ARENA_UI = 14
REQUEST_UI_STATE = 15
REQUEST_UI_PRESS = 16
# A screen's own commands, values and children by their names (the steps a feature was first tried
# with on a live account, the user's rule of 2026-12-12): what it offers, one command as a click,
# one checkbox ticked or unticked. The agent checks the screen's class and refuses anything that buys.
REQUEST_UI_PROBE = 17
REQUEST_UI_POKE = 18
REQUEST_UI_SET = 19

(VILLAGE_BATTLE, MENU_CAMPAIGN, MENU_DUNGEONS, MENU_ARENA, ARENA_ENTRY, DUNGEON_REGION, CAMPAIGN_REGION,
 STAGE, DIFFICULTY, PVE_RESTART, PVE_LOBBY, PVE_WORLD, CLOSE, VILLAGE_BUILDING, SHARD, SUMMON_ONE, MARKET_BUY,
 CONFIRM_MARKET_BUY, MENU_FACTION_WARS, FW_REGION, SUMMON_LOCATION, VAULT_CONFIRM, MARKET_HERO_BUY,
 HOME, TAVERN_TAB, OPEN_MIXER, MIXER_RECIPE, MIX, TAVERN_HERO, TAVERN_BREW, LEVEL_UP, TAVERN_DESELECT, LEVEL_UP_DONE,
 ARTIFACT_OPEN, ARTIFACT_POWER_UP, ARTIFACT_SELL, CONFIRM_SELL, ASCEND_SLIDER, ASCEND, FORGE_SET, FORGE_RANK,
 FORGE_BOOSTER_SLOT, FORGE_BOOSTER, FORGE_BOOSTER_OFF, FORGE_CRAFT, FORGE_BOOSTERS_BACK, PRIZE_BUY,
 MIXER_ONE) = range(1, 49)
BUILDINGS = {"portal": 1, "market": 2, "tavern": 3, "forge": 4}  # village buildings (VillageContext)
PRESS_NAMES = {VILLAGE_BATTLE: "village_battle", MENU_CAMPAIGN: "menu_campaign", MENU_DUNGEONS: "menu_dungeons",
               MENU_ARENA: "menu_arena", ARENA_ENTRY: "arena_entry", DUNGEON_REGION: "dungeon_region",
               CAMPAIGN_REGION: "campaign_region", STAGE: "stage", DIFFICULTY: "difficulty",
               PVE_RESTART: "replay", PVE_LOBBY: "village", PVE_WORLD: "map", CLOSE: "back",
               VILLAGE_BUILDING: "building", SHARD: "shard", SUMMON_ONE: "summon", MARKET_BUY: "market_buy",
               CONFIRM_MARKET_BUY: "confirm_market_buy", MENU_FACTION_WARS: "menu_faction_wars",
               FW_REGION: "faction_region", SUMMON_LOCATION: "summon_to", VAULT_CONFIRM: "vault_continue",
               MARKET_HERO_BUY: "market_champion_buy", HOME: "home", TAVERN_TAB: "tavern_tab",
               OPEN_MIXER: "open_mixer", MIXER_RECIPE: "mixer_potion", MIX: "mix", TAVERN_HERO: "tavern_champion",
               TAVERN_BREW: "tavern_brew", LEVEL_UP: "level_up", TAVERN_DESELECT: "tavern_deselect",
               LEVEL_UP_DONE: "level_up_done", ARTIFACT_OPEN: "artifact_open", ARTIFACT_POWER_UP: "artifact_power_up",
               ARTIFACT_SELL: "artifact_sell", CONFIRM_SELL: "confirm_sell", ASCEND_SLIDER: "ascend_slider",
               ASCEND: "ascend", FORGE_SET: "forge_set", FORGE_RANK: "forge_rank",
               FORGE_BOOSTER_SLOT: "forge_booster_slot", FORGE_BOOSTER: "forge_booster",
               FORGE_BOOSTER_OFF: "forge_booster_off", FORGE_CRAFT: "forge_craft",
               FORGE_BOOSTERS_BACK: "forge_boosters_back", PRIZE_BUY: "prize_buy",
               MIXER_ONE: "mixer_one"}
# ARTIFACT_OPEN's piece kinds (its second value): any, artifacts, accessories, a junk piece to sell.
PIECES_ANY, PIECES_ARTIFACTS, PIECES_ACCESSORIES, PIECES_JUNK = 0, 1, 2, 3

# The agent's screen kinds (agent.cpp UiScreen), by the names ui_state reports.
SCREEN_KIND = {name: index for index, name in enumerate((
    "arenaList", "tagList", "arenaResult", "tagResult", "tagReward", "village", "battleMenu", "arenaMap",
    "dungeonMap", "dungeonStages", "campaignMap", "campaignHud", "campaignStages", "campaignResult",
    "dungeonResult", "ascendResult", "pveSelection", "dungeonHud", "tagDialog", "arenaHud",
    "villageMain", "portal", "market", "messageBox", "summonResult", "fwMap", "fwHud", "fwStages",
    "fwResult", "fwSelection", "shop", "tavern", "heroInfo", "vaultConfirm", "buySlots", "mixer",
    "artifactUpgrade", "forge", "forgeCraft", "prizeInfo", "towerMap", "towerHud", "towerSelection", "towerResult",
    "autoBattle", "backgroundStatus", "autoBattleRewards", "backgroundRewards"))}
# The screen in front: dialogs over maps over the village.
# (forgeCraft is the forge's Craft button, a part of the forge: never in front.)
PRIORITY = ("messageBox", "buySlots", "vaultConfirm", "heroInfo", "mixer", "artifactUpgrade", "prizeInfo",
            "backgroundRewards", "autoBattleRewards", "backgroundStatus", "autoBattle", "summonResult",
            "pveSelection", "fwSelection", "towerSelection", "campaignResult", "dungeonResult",
            "ascendResult", "fwResult", "towerResult", "arenaResult", "tagResult", "tagReward", "campaignStages",
            "dungeonStages", "fwStages", "arenaList", "tagList", "tagDialog", "arenaMap", "arenaHud", "dungeonMap",
            "dungeonHud", "campaignMap", "campaignHud", "fwMap", "fwHud", "towerMap", "towerHud", "portal", "market",
            "shop", "tavern", "forge", "battleMenu", "village", "villageMain")
# Doom Tower and the game's multi-battle: their screens close with their own Close command.
TOWER = ("backgroundRewards", "autoBattleRewards", "backgroundStatus", "autoBattle", "towerSelection",
         "towerMap", "towerHud")
SELECTIONS = ("pveSelection", "fwSelection")
STAGE_LISTS = ("campaignStages", "dungeonStages", "fwStages")
VILLAGE = ("village", "villageMain")
PVE_RESULTS = ("campaignResult", "dungeonResult", "ascendResult", "fwResult")
ARENA_RESULTS = {"arenaResult": 1, "tagResult": 2, "tagReward": 2}
# Screens left with their own back button (what the jump home leaves open).
BACKABLE = ("summonResult", "pveSelection", "fwSelection", "campaignStages", "dungeonStages", "fwStages",
            "arenaList", "tagList", "tagDialog", "arenaMap", "arenaHud", "dungeonMap", "dungeonHud", "campaignMap",
            "campaignHud", "fwMap", "fwHud", "portal", "battleMenu", "market", "shop", "tavern", "heroInfo",
            "buySlots", "vaultConfirm", "mixer", "artifactUpgrade", "forge", "prizeInfo", *TOWER)
# Pop-ups the jump home does not close (live 2026-12-13: HOME changed nothing on them, 20 s lost
# each time): closed first with their own close button.
HOME_KEEPS = ("artifactUpgrade", "heroInfo", "prizeInfo")
# The multi-battle overlays: never a jump home over them (Navigator.overlay).
OVERLAYS = ("backgroundRewards", "autoBattleRewards", "backgroundStatus", "autoBattle")
# On the way to a battle: screens of the arena and the buildings are left straight to the village.
ELSEWHERE = ("arenaList", "tagList", "tagDialog", "arenaMap", "arenaHud", "portal", "summonResult", "market",
             "shop", "tavern", "heroInfo", "buySlots", "vaultConfirm", "mixer", "artifactUpgrade", "forge",
             "prizeInfo", *TOWER)

PAUSE_LOOK = (0.3, 0.7)     # a screen came up: a look before the next click
PAUSE_RESULT = (0.65, 1.15)   # a result screen: read before its button
STEP_LIMIT = 16             # clicks to reach a screen, whatever happens
STALE_READS = 3             # a press refused for a screen no longer open: the screens read again this often
LIST_WAIT = 4.0            # a stage list fills a moment after it shows
CHANGE_WAIT = 20.0          # longest wait for the next screen after a click
VIEW_LIST = 999             # the generic probe's list of open views (any view by class, untracked ones too)
ERROR_BOX = "MessageBoxContext"
RETRY_BUTTON = 1            # the connection error box's 再次尝试 (its 继续 is 0); live 2026-12-18
# The game's relogin is never pressed (the user, 2026-12-19): it signs in with the Plarium client's account,
# which may be another of the user's accounts. Its titles in the game's languages.
RELOGIN_TITLES = frozenset({"重新登录", "Relogin", "Re-login", "Log in again", "Entrar novamente",
                            "Fazer login novamente"})
ERROR_RETRY_LIMIT = 6       # tries within ERROR_RETRY_WINDOW; then the step stops (connection_error)
ERROR_RETRY_WINDOW = 600.0
ERROR_RETRY_PAUSE = 3.0     # after a try: this times the tries so far (3 s, 6 s, ...), the request goes again
BOX_LOOK_EVERY = 3.0        # a message box open: whether it is an error box, read at most this often
BATTLE_STARTED = 5          # BattleProcessingState.Started: the battle is being fought
BATTLE_HUD = "BattleHUDContext"
AUTO_BUTTON = "OnChangeModeHit"  # the battle screen's auto button (live 2026-12-19, test account A: turned auto on)
AUTO_LOOK_EVERY = 15.0      # a running battle: whether it waits for the player, read at most this often


class UiStop(Exception):
    """The screens could not be moved through (the reason names where)."""


def class_hash(name: str) -> int:
    """A screen's class name as the agent checks it before a poke (FNV-1a, 31 bits, odd)."""
    value = 2166136261
    for byte in name.encode("utf-8"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return (value & 0x7FFFFFFF) | 1


def front(state: dict[str, Any]) -> str:
    screens = state.get("screens") if isinstance(state.get("screens"), dict) else {}
    return next((name for name in PRIORITY if name in screens), "")


def _view(state: dict[str, Any]) -> tuple[Any, ...]:
    """What a click can change: the screen in front, the listed stages, the difficulties, the portal's
    selected shard, its lock while a summon plays (a summon keeps the portal in front) and where it
    summons to, a market champion's page while it buys, the tavern's tab, its champion chosen to level,
    the materials and a level-up running or shown, its Ascend tab (the champion's ascension, the step
    slider, whether it can ascend), the potion mixer, an artifact's Power Up screen (its piece, level,
    failed attempts, an attempt running), the forge (its tab, the recipe chosen and its set and star
    range, the boosters put in, a craft running) and which question a message box asks."""
    portal = state.get("portal") if isinstance(state.get("portal"), dict) else {}
    info = state.get("heroInfo") if isinstance(state.get("heroInfo"), dict) else {}
    tavern = state.get("tavern") if isinstance(state.get("tavern"), dict) else {}
    main = tavern.get("main") if isinstance(tavern.get("main"), dict) else {}
    mixer = state.get("mixer") if isinstance(state.get("mixer"), dict) else {}
    artifact = state.get("artifactUpgrade") if isinstance(state.get("artifactUpgrade"), dict) else {}
    box = state.get("messageBox") if isinstance(state.get("messageBox"), dict) else {}
    forge = state.get("forge") if isinstance(state.get("forge"), dict) else {}
    chosen_set = next((entry[0] for entry in forge.get("sets") or [] if isinstance(entry, list) and len(entry) > 1
                       and entry[1]), None)
    chosen_rank = next((entry[0] for entry in forge.get("ranks") or [] if isinstance(entry, list) and len(entry) > 1
                        and entry[1]), None)
    brews = tuple(entry[2] for entry in tavern.get("brews") or [] if isinstance(entry, list) and len(entry) > 2)
    tower = state.get("towerMap") if isinstance(state.get("towerMap"), dict) else {}
    selection = state.get("towerSelection") if isinstance(state.get("towerSelection"), dict) else {}
    window = state.get("autoBattle") if isinstance(state.get("autoBattle"), dict) else {}
    raid = selection.get("superRaid") if isinstance(selection.get("superRaid"), dict) else {}
    return (front(state), tower.get("difficulty"), selection.get("stage"), selection.get("multiplier"), raid.get("enabled"),
            window.get("count"), window.get("max"), window.get("multiplier"), forge.get("tab"), forge.get("category"), forge.get("recipe"), forge.get("chosenBoosters"),
            forge.get("busy"), brews,
            chosen_set, chosen_rank, main.get("ascension"), tuple(tavern.get("slider") or ()), tavern.get("can"),
            box.get("sell"), box.get("marketBuy"), tuple(state.get("stages") or ()), state.get("campaignDifficulty"),
            state.get("dungeonDifficulty"), state.get("fwDifficulty"), portal.get("blocked"), portal.get("selected"),
            portal.get("location"), info.get("busy"), info.get("buy"), tavern.get("tab"), main.get("id"),
            main.get("level"), tavern.get("used"), tavern.get("busy"), tavern.get("done"), mixer.get("selected"),
            mixer.get("count"), mixer.get("mixes"), mixer.get("enough"), artifact.get("id"), artifact.get("level"), artifact.get("failed"),
            artifact.get("busy"))


class Navigator:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]], *,
                 log: Callable[[str], None] = lambda line: None, stopped: Callable[[], bool] = lambda: False,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None, poll: float = 1.2):
        self.ask, self.log, self.stopped = ask, log, stopped
        self.sleep, self.clock = sleep, clock
        self.rng = rng or random.Random()
        self.poll = poll
        self.changed_at: float | None = None  # when the last click's change was seen
        self.error_retries: list[float] = []  # when the connection error box was answered
        self.box_looked_at: float | None = None
        self.auto_looked_at: float | None = None  # when a running battle's auto button was looked at
        self.resume_background: Callable[[], bool] = lambda: False
        self.recovering: Callable[[bool], None] = lambda active: None

    def observe(self) -> dict[str, Any]:
        """Read once without pressing buttons, clearing overlays or enabling Auto."""
        if self.stopped():
            raise UiStop("stopped")
        answer = self.ask(REQUEST_UI_STATE, [1], 10.0)
        if answer.get("status") != "captured":
            raise UiStop(answer.get("reason") or "screens_unavailable")
        return answer

    def wait_on_screen(self, owner: str, matches: Callable[[dict[str, Any]], bool],
                       deadline: float, poll: float, report: Callable[..., Any],
                       reopen: Callable[[], dict[str, Any]] | None = None) -> dict[str, Any]:
        """Once a background run is being observed, yield the screen to the player.

        A missing map is not evidence of a finished or lost battle. Wait for
        its return without opening it, and never act on a different stage.
        """
        away = False
        while True:
            if self.clock() >= deadline:
                raise UiStop("run_timeout")
            state = self.observe()
            if away and reopen and self.resume_background() and not matches(state):
                if not (state.get("battle") or {}).get("active") and front(state) != "messageBox":
                    self.log(f"daily_background_return_requested owner={owner} front={front(state)}")
                    state = reopen()
            if not (state.get("battle") or {}).get("active") and matches(state):
                if away:
                    self.log(f"daily_background_resume owner={owner} front={front(state)}")
                    report(status="running", away=False)
                return state
            if not away:
                self.log(f"daily_background_yield owner={owner} front={front(state)}")
                report(status="running", away=True)
                away = True
            self.sleep(poll)

    def state(self) -> dict[str, Any]:
        """The screens now, after any battle that runs."""
        while True:
            answer = self.observe()
            if "messageBox" in (answer.get("screens") or {}) and self.clear_error_box(throttle=True):
                continue  # the failed request went again: the screens once more
            battle = answer.get("battle") if isinstance(answer.get("battle"), dict) else {}
            if not battle.get("active"):
                self.auto_looked_at = None
                return answer
            if self.stopped():
                raise UiStop("stopped")
            if battle.get("state") == BATTLE_STARTED:
                self.keep_auto()
            self.sleep(self.poll)

    def keep_auto(self) -> None:
        """A battle the run waits for never waits for the player: with auto off (test account A 2026-12-19: a
        Cursed City team screen without its auto box ticked, the battle at turn 1 for half an hour),
        the battle screen's auto button is pressed once, as a player does. Looked at every few seconds."""
        now = self.clock()
        if self.auto_looked_at is not None and now - self.auto_looked_at < AUTO_LOOK_EVERY:
            return
        self.auto_looked_at = now
        try:
            answer = self.ask(REQUEST_UI_PROBE, [VIEW_LIST], 10.0)
            views = answer.get("views") if answer.get("status") == "captured" else None
            view = next((view for view in views or [] if isinstance(view, dict)
                         and view.get("class") == BATTLE_HUD and isinstance(view.get("n"), int)), None)
            if view is None:
                return
            root = 1000 + view["n"]
            hud = self._view_probe(root)
            values = hud.get("values") if isinstance(hud.get("values"), dict) else {}
            if values.get("IsAutoEnabled") is not False or values.get("IsAutoModeInteractable") is not True:
                return
            commands = hud.get("commands") or []
            if AUTO_BUTTON not in commands:
                return
            pressed = self.ask(REQUEST_UI_POKE, [root, commands.index(AUTO_BUTTON) + 1,
                                                 class_hash(str(hud.get("class")))], 10.0)
            self.log(f"daily_ui_battle_auto_on status={pressed.get('status')} reason={pressed.get('reason')}")
        except Exception as error:  # a look that failed changes nothing: the wait goes on
            self.log(f"daily_ui_battle_auto_read_failed {type(error).__name__}: {error}")

    def _view_probe(self, root: int, path: list[int] | tuple[int, ...] = ()) -> dict[str, Any]:
        answer = self.ask(REQUEST_UI_PROBE, [root, 1, *(value + 1 for value in path)], 10.0)
        context = answer.get("context")
        return context if answer.get("status") == "captured" and isinstance(context, dict) else {}

    def error_box(self) -> tuple[int, dict[str, Any]] | None:
        """The game's connection error box when open (a request that failed: it carries the server's
        error, ErrorData): its view and what it shows. A box without it (a purchase, a sale, a full
        vault) is none."""
        try:
            answer = self.ask(REQUEST_UI_PROBE, [VIEW_LIST], 10.0)
            views = answer.get("views") if answer.get("status") == "captured" else None
            for view in views or []:
                if not isinstance(view, dict) or view.get("class") != ERROR_BOX or not isinstance(view.get("n"), int):
                    continue
                box = self._view_probe(1000 + view["n"])
                values = box.get("values") if isinstance(box.get("values"), dict) else {}
                if str(values.get("ErrorData") or "").strip():
                    return 1000 + view["n"], box
        except Exception as error:  # a read that failed is no box: the steps go on as they would
            self.log(f"daily_ui_error_box_read_failed {type(error).__name__}: {error}")
        return None

    def clear_error_box(self, throttle: bool = False) -> bool:
        """The connection error box (the user, 2026-12-17: a network blip leaves it over the screens)
        answered as a player does, with its 再次尝试: the request goes again (live on test account C
        2026-12-18: the box closed and the battle began). Whether it was open; when it keeps coming
        back, the step stops (connection_error) and a later pass tries again."""
        if throttle:
            now = self.clock()
            if self.box_looked_at is not None and now - self.box_looked_at < BOX_LOOK_EVERY:
                return False
            self.box_looked_at = now
        found = self.error_box()
        if found is None:
            return False
        root, box = found
        values = box.get("values") if isinstance(box.get("values"), dict) else {}
        error = (str(values.get("ErrorData") or "").strip().splitlines() or [""])[0][:160]
        buttons = next((child for child in box.get("children") or [] if isinstance(child, dict)
                        and child.get("name") == "Buttons" and isinstance(child.get("i"), int)), None)
        retry = None
        for index in range(int((buttons or {}).get("count") or 0)):
            button = self._view_probe(root, (buttons["i"], index))
            values = button.get("values") or {}
            if (values.get("Type") == RETRY_BUTTON and str(values.get("Title") or "").strip() not in RELOGIN_TITLES
                    and "OnClick" in (button.get("commands") or [])):
                retry = (index, button)
                break
        recent = [moment for moment in self.error_retries if self.clock() - moment < ERROR_RETRY_WINDOW]
        if retry is None or len(recent) >= ERROR_RETRY_LIMIT:
            self.log(f"daily_ui_connection_lost tries={len(recent)} retry={retry is not None} error={error}")
            raise UiStop("connection_error")
        index, button = retry
        self.sleep(self.rng.uniform(*PAUSE_LOOK))
        answer = self.ask(REQUEST_UI_POKE, [root, button["commands"].index("OnClick") + 1, buttons["i"] + 1, index + 1,
                                            class_hash(str(button.get("class")))], 10.0)
        if answer.get("status") != "pressed":
            self.log(f"daily_ui_connection_lost press={answer.get('reason')} error={error}")
            raise UiStop("connection_error")
        self.error_retries = [*recent, self.clock()]
        self.log(f"daily_ui_connection_retry try={len(self.error_retries)} error={error}")
        self.sleep(ERROR_RETRY_PAUSE * len(self.error_retries))
        self.box_looked_at = None
        return True

    def look(self, state: dict[str, Any], span: tuple[float, float] = PAUSE_LOOK) -> None:
        """A look at the screen in front, counted from when it (or the last click's change) came up."""
        shown = float((state.get("screens") or {}).get(front(state)) or 0) / 1000
        if self.changed_at is not None:
            shown = min(shown, self.clock() - self.changed_at)
        wait = self.rng.uniform(*span) - shown
        if wait > 0:
            self.sleep(wait)

    def press(self, state: dict[str, Any], action: int, argument: int = 0, *, request: int = REQUEST_UI_PRESS,
              span: tuple[float, float] = PAUSE_LOOK, extra: tuple[int, ...] = (),
              changes: bool = True) -> dict[str, Any]:
        """One click after a look at the screen; the screens once the click changed them (without
        `changes`: a click whose effect the screens do not show, the screens a moment later)."""
        if self.stopped():
            raise UiStop("stopped")
        self.look(state, span)
        before = _view(state)
        # Request ids must be positive: a button's argument travels plus one (0 = none).
        ids = [action, argument + 1, *(value + 1 for value in extra)] if request == REQUEST_UI_PRESS \
            else [action, argument]
        for _ in range(20):  # a PvE result's buttons wait for its animations
            answer = self.ask(request, ids, 10.0)
            if answer.get("status") != "waiting":
                break
            self.sleep(1.0)
        if answer.get("status") != "pressed":
            self.log(f"daily_ui_rejected action={PRESS_NAMES.get(action, action)} front={before[0]} "
                     f"reason={answer.get('reason')}")
            raise UiStop(answer.get("reason") or "press_failed")
        name = PRESS_NAMES.get(action, str(action)) if request == REQUEST_UI_PRESS else "arena_continue"
        self.log(f"daily_ui_press {name} {argument} on={before[0]}")
        return self._after(before, name, changes)

    def _after(self, before: tuple[Any, ...], name: str, changes: bool) -> dict[str, Any]:
        """The screens once a click changed them (without `changes`: a moment later)."""
        if not changes:
            self.sleep(1.0)
            self.changed_at = self.clock()
            return self.state()
        deadline = self.clock() + CHANGE_WAIT
        while True:
            self.sleep(0.30)
            now = self.state()
            if _view(now) != before:
                self.changed_at = self.clock()
                return now
            if self.clock() > deadline:
                self.log(f"daily_ui_no_change {name} on={before[0]}")
                raise UiStop("no_change")

    def probe(self, screen: str, path: list[int] | tuple[int, ...] = (), depth: int = 0) -> dict[str, Any]:
        """What a screen (or one of its children, by indexes) offers: its class, commands, values
        and children (each with its index and name; `depth` levels of them with their own)."""
        answer = self.ask(REQUEST_UI_PROBE, [SCREEN_KIND[screen] + 1, depth + 1, *(value + 1 for value in path)], 10.0)
        if answer.get("status") != "captured" or not isinstance(answer.get("context"), dict):
            raise UiStop(answer.get("reason") or "probe_failed")
        return answer["context"]

    def path_to(self, screen: str, names: list[Any] | tuple[Any, ...]) -> list[int]:
        """A child's indexes from its children's names (a list's item: its index, a number)."""
        path: list[int] = []
        for name in names:
            if isinstance(name, int):
                path.append(name)
                continue
            children = self.probe(screen, path).get("children") or []
            child = next((entry for entry in children if isinstance(entry, dict) and entry.get("name") == name), None)
            if child is None or not isinstance(child.get("i"), int):
                raise UiStop(f"no_{name}_on_{screen}")
            path.append(child["i"])
        return path

    def poke(self, state: dict[str, Any], screen: str, command: str, names: list[Any] | tuple[Any, ...] = (), *,
             span: tuple[float, float] = PAUSE_LOOK, changes: bool = True) -> dict[str, Any]:
        """One of a screen's own commands (found by name, on the child named by `names`) as a click,
        after a look; the screens once it changed them."""
        if self.stopped():
            raise UiStop("stopped")
        self.look(state, span)
        before = _view(state)
        path = self.path_to(screen, names)
        context = self.probe(screen, path)
        commands = context.get("commands") or []
        if command not in commands:
            raise UiStop(f"no_{command}_on_{screen}")
        answer = self.ask(REQUEST_UI_POKE, [SCREEN_KIND[screen] + 1, commands.index(command) + 1,
                                            *(value + 1 for value in path), class_hash(str(context.get("class")))], 10.0)
        if answer.get("status") != "pressed":
            raise UiStop(answer.get("reason") or "press_failed")
        name = ".".join([screen, *(str(value) for value in names), command])
        self.log(f"daily_ui_poke {name} on={before[0]}")
        return self._after(before, name, changes)

    def tick(self, screen: str, value: str, on: bool, names: list[Any] | tuple[Any, ...] = ()) -> bool:
        """A checkbox (a Boolean value of the child named by `names`) ticked or unticked as a click
        sets it; whether it now is as asked. The agent switches nothing that buys on."""
        if self.stopped():
            raise UiStop("stopped")
        path = self.path_to(screen, names)
        context = self.probe(screen, path)
        values = list((context.get("values") or {}).keys())
        if value not in values:
            raise UiStop(f"no_{value}_on_{screen}")
        answer = self.ask(REQUEST_UI_SET, [SCREEN_KIND[screen] + 1, values.index(value) + 1,
                                           *(index + 1 for index in path), 2 if on else 1,
                                           class_hash(str(context.get("class")))], 10.0)
        if answer.get("status") != "set":
            raise UiStop(answer.get("reason") or "set_failed")
        self.log(f"daily_ui_tick {screen}.{value}={on}")
        self.sleep(self.rng.uniform(*PAUSE_LOOK))
        return answer.get("now") is on

    def set_count(self, screen: str, value: str, count: int, names: list[Any] | tuple[Any, ...] = ()) -> int | None:
        """The multi-battle window's battle count set within its own bounds (the agent sets nothing
        else numeric; agent 2026121801): the count it now holds, None when refused."""
        if self.stopped():
            raise UiStop("stopped")
        path = self.path_to(screen, names)
        context = self.probe(screen, path)
        values = list((context.get("values") or {}).keys())
        if value not in values:
            raise UiStop(f"no_{value}_on_{screen}")
        answer = self.ask(REQUEST_UI_SET, [SCREEN_KIND[screen] + 1, values.index(value) + 1,
                                           *(index + 1 for index in path), count + 1,
                                           class_hash(str(context.get("class")))], 10.0)
        self.log(f"daily_ui_set_count {screen}.{value}={count} status={answer.get('status')} "
                 f"reason={answer.get('reason')} now={answer.get('now')}")
        if answer.get("status") != "set":
            return None
        self.sleep(self.rng.uniform(*PAUSE_LOOK))
        return answer.get("now") if isinstance(answer.get("now"), int) else None

    def filled(self, state: dict[str, Any], target: int) -> dict[str, Any]:
        """A stage list once the game filled it: it shows first and gets its stages a moment
        later (read too early, the run went back and forth between map and list, 2026-12-09)."""
        top = front(state)
        deadline = self.clock() + LIST_WAIT
        previous: tuple[int, ...] | None = None
        while True:
            stages = tuple(value for value in state.get("stages") or [] if isinstance(value, int))
            if target in stages or (stages and stages == previous) or self.clock() > deadline:
                return state
            previous = stages
            self.sleep(0.4)
            state = self.state()
            if front(state) != top:
                return state

    def overlay(self, state: dict[str, Any], top: str) -> dict[str, Any]:
        """The game's multi-battle overlays, closed one by one before any jump home: after a HOME over
        the background panel, neither the panel's buttons nor a shop offer that came up did anything
        (test account B, 2026-12-14; the client had to restart). A finished run's panel shows its results
        (read by the caller before, else only logged here), the others their own Close."""
        if top == "backgroundStatus" and (state.get("backgroundStatus") or {}).get("results"):
            return self.poke(state, "backgroundStatus", "ResultClick")
        if top in ("backgroundRewards", "autoBattleRewards"):
            self.log(f"daily_ui_results_closed {top} {state.get(top)}")
        return self.back(state, top)

    def arena_page(self, state: dict[str, Any], top: str) -> dict[str, Any]:
        """An arena result's own button, the screens a moment later: a result's page leads to its
        reward page, the same screen in front (a wait for a change ran out there and the run took the
        tower's Hard difficulty for unavailable, test account C 2026-12-14); the caller's loop looks again."""
        return self.press(state, ARENA_RESULTS[top], 1, request=REQUEST_ARENA_UI, span=PAUSE_RESULT, changes=False)

    def unblocked(self, state: dict[str, Any]) -> dict[str, Any]:
        """A PvE result screen once its buttons can be pressed."""
        deadline = self.clock() + CHANGE_WAIT
        while state.get("pveResultBlocked") and front(state) in PVE_RESULTS:
            if self.clock() > deadline:
                raise UiStop("result_buttons_blocked")
            self.sleep(0.35)
            state = self.state()
        return state

    def back(self, state: dict[str, Any], top: str) -> dict[str, Any]:
        """The back button of the screen in front (a map's back button is on its HUD)."""
        owner = {"tagList": "tagDialog", "dungeonMap": "dungeonHud", "campaignMap": "campaignHud",
                 "arenaMap": "arenaHud", "fwMap": "fwHud", "market": "shop"}.get(top, top)
        if owner not in (state.get("screens") or {}):
            raise UiStop(f"no_back_on_{top}")
        if owner in TOWER:  # the tower's screens and the multi-battle window: their own Close
            try:
                return self.poke(state, "towerHud" if owner == "towerMap" else owner, "Close")
            except UiStop as stop:
                if not str(stop).startswith("not_on_"):
                    raise
                self.log(f"daily_ui_already_closed {owner}")  # it closed by itself meanwhile
                self.sleep(0.5)
                return self.state()
        return self.press(state, CLOSE, SCREEN_KIND[owner])

    def to_stage(self, stage: dict[str, Any], *, region_of: dict[int, int], last_stage: int = 0,
                 area: str | None = None, campaign: bool | None = None, list_only: bool = False) -> dict[str, Any] | None:
        # Retry only a rejected navigation command. No StartBattle, purchase or accepted
        # click is replayed here, even when a response times out.
        for attempt in range(STALE_READS + 1):
            try:
                return self._navigate_stage(stage, region_of=region_of, last_stage=last_stage, area=area,
                                            campaign=campaign, list_only=list_only)
            except UiStop as stop:
                if not str(stop).startswith("not_on_") or attempt == STALE_READS:
                    raise
                self.log(f"daily_ui_stage_recover stage={stage['id']} reason={stop} retry={attempt + 1}")
                self.recovering(True)
                try:
                    self.sleep(0.5 * (attempt + 1))
                finally:
                    self.recovering(False)

    def _navigate_stage(self, stage, *, region_of, last_stage, area, campaign, list_only):
        """On the team selection of this stage, reached through the screens. The stage's area:
        campaign, dungeon or factionWars (each with its battle menu entry, map and stage list).
        list_only: on the stage list that shows it (its screens returned), the stage not clicked."""
        area = area or ("campaign" if campaign else "dungeon")
        target, region = int(stage["id"]), int(stage["region"])
        difficulty = int(stage.get("difficulty") or 1)
        if area == "factionWars":  # its dropdown: 1 Normal, 2 Hard (Normal crypt stages carry DifficultyId None, 9)
            difficulty = 2 if difficulty == 2 else 1
        own_list = {"campaign": "campaignStages", "dungeon": "dungeonStages", "factionWars": "fwStages"}[area]
        state = self.state()
        opened = False
        entered = False  # this run opened the target region's stage list itself
        for _ in range(STEP_LIMIT):
            top = front(state)
            if top == "backgroundStatus" and not (state.get("backgroundStatus") or {}).get("results"):
                # A busy slot can replace the selection after clicking a stage.
                # Do not walk home and click the same stage over and over.
                self.log(f"daily_stage_background_busy stage={target} panel={state.get('backgroundStatus')}")
                self.back(state, top)
                raise UiStop("background_busy")
            if top in SELECTIONS:
                if opened:
                    return
                state = self.back(state, top)  # a team selection left open: not ours
            elif top in PVE_RESULTS:
                state = self.unblocked(state)
                replay = last_stage == target
                state = self.press(state, PVE_RESTART if replay else PVE_WORLD, span=PAUSE_RESULT)
                opened = replay
            elif top in ARENA_RESULTS:
                state = self.arena_page(state, top)
            elif top in STAGE_LISTS:
                state = self.filled(state, target)
                if front(state) != top:
                    continue
                listed = [value for value in state.get("stages") or [] if isinstance(value, int)]
                same_region = (area == "dungeon" and top == "dungeonStages"
                               and any(region_of.get(value) == region for value in listed))
                if target in listed and list_only:
                    return state
                if target in listed:
                    state = self.press(state, STAGE, target)
                    opened = True
                elif same_region and state.get("dungeonDifficulty") != difficulty:
                    state = self.press(state, DIFFICULTY, difficulty)  # a dungeon's difficulty is on its list
                elif same_region or (entered and top == own_list):
                    # The list this run opened for the stage does not have it: never back and forth.
                    self.log(f"daily_ui_stage_missing target={target} on={top} listed={listed[:12]} "
                             f"campaign={state.get('campaignDifficulty')} dungeon={state.get('dungeonDifficulty')} "
                             f"factionWars={state.get('fwDifficulty')}")
                    raise UiStop("stage_not_listed")
                else:
                    state = self.back(state, top)  # another region, or the difficulty (on its map)
            elif top in ELSEWHERE:
                state = self.to_village(state)  # the arena, a building: straight to the village
            elif top in ("dungeonMap", "dungeonHud"):
                if area != "dungeon":
                    state = self.back(state, "dungeonMap")
                else:
                    state = self.press(state, DUNGEON_REGION, region)
                    entered = True
            elif top in ("campaignMap", "campaignHud"):
                if area != "campaign":
                    state = self.back(state, "campaignMap")
                elif state.get("campaignDifficulty") != difficulty:
                    state = self.press(state, DIFFICULTY, difficulty)
                else:
                    state = self.press(state, CAMPAIGN_REGION, region)
                    entered = True
            elif top in ("fwMap", "fwHud"):
                if area != "factionWars":
                    state = self.back(state, "fwMap")
                elif state.get("fwDifficulty") != difficulty:
                    state = self.press(state, DIFFICULTY, difficulty)  # Faction Wars: its map HUD's dropdown
                else:
                    state = self.press(state, FW_REGION, region)
                    entered = True
            elif top == "battleMenu":
                state = self.press(state, {"campaign": MENU_CAMPAIGN, "dungeon": MENU_DUNGEONS,
                                           "factionWars": MENU_FACTION_WARS}[area])
            elif top in VILLAGE:
                state = self.press(state, VILLAGE_BATTLE)
            else:
                state = self.to_village(state)  # unknown here: straight to the village
        raise UiStop("too_many_steps")

    def to_village(self, state: dict[str, Any] | None = None) -> dict[str, Any]:
        """In the village: a result's own Village button, else straight there as the game's own ways
        home do (HOME: the routing opens the village in place of the dialogs, nothing is sent; the
        user's wish, 2026-12-09); what that leaves open is closed with its own back button."""
        state = state or self.state()
        jumped = False
        for _ in range(STEP_LIMIT):
            top = front(state)
            if top in VILLAGE:
                return state
            if top in PVE_RESULTS:
                state = self.press(self.unblocked(state), PVE_LOBBY, span=PAUSE_RESULT)
            elif top in ARENA_RESULTS:
                state = self.arena_page(state, top)
            elif top in HOME_KEEPS and top in (state.get("screens") or {}):
                state = self.back(state, top)  # the jump home leaves these open: their own close
            elif top in OVERLAYS:
                state = self.overlay(state, top)
            elif not jumped:
                jumped = True
                state = self.home(state)
            elif top in BACKABLE:
                state = self.back(state, {"arenaHud": "arenaMap", "fwHud": "fwMap"}.get(top, top))
            else:
                self.log(f"daily_ui_unknown screens={sorted((state.get('screens') or {}))} "
                         f"discovered={state.get('discovered')}")
                raise UiStop("unknown_screen")
        raise UiStop("too_many_steps")

    def home(self, state: dict[str, Any]) -> dict[str, Any]:
        """HOME; when the game refuses it, the screens as they are (their back buttons go on)."""
        try:
            return self.press(state, HOME)
        except UiStop as stop:
            if str(stop) == "stopped":
                raise
            self.log(f"daily_ui_home_failed reason={stop}")
            return self.state()

    def to_building(self, name: str) -> dict[str, Any]:
        """In a village building's screen (portal, market), through the village."""
        state = self.state()
        if name in (state.get("screens") or {}) and front(state) == name:
            return state
        state = self.to_village(state)
        state = self.press(state, VILLAGE_BUILDING, BUILDINGS[name])
        deadline = self.clock() + CHANGE_WAIT
        while front(state) != name:  # the building's screen opens after its camera move
            if self.clock() > deadline:
                raise UiStop(f"{name}_not_open")
            self.sleep(0.5)
            state = self.state()
        return state

    def to_arena_list(self, mode: int) -> None:
        """On the arena's opponent list (1 Classic, 2 Tag Team), reached through the screens; from
        anywhere else than the arena, through the village."""
        want = "arenaList" if mode == 1 else "tagList"
        state = self.state()
        for _ in range(STEP_LIMIT):
            top = front(state)
            if top == want:
                return
            if top in ARENA_RESULTS:
                state = self.arena_page(state, top)
            elif top in PVE_RESULTS:
                state = self.press(self.unblocked(state), PVE_LOBBY, span=PAUSE_RESULT)
            elif top in ("arenaMap", "arenaHud"):
                state = self.press(state, ARENA_ENTRY, mode)
            elif top in ("arenaList", "tagList", "tagDialog"):
                state = self.back(state, top)
            elif top == "battleMenu":
                state = self.press(state, MENU_ARENA)
            elif top in VILLAGE:
                state = self.press(state, VILLAGE_BATTLE)
            else:
                state = self.to_village(state)  # a battle area, a building, unknown: straight to the village
        raise UiStop("too_many_steps")

    def to_tower(self, difficulty: int | None = None) -> dict[str, Any]:
        """On the Doom Tower map (in this difficulty: 1 Normal, 2 Hard), reached as a player does:
        the battle menu's Doom Tower; a tower screen over the map is closed with its Close."""
        state = self.state()
        stale = 0
        for _ in range(STEP_LIMIT):
            top = front(state)
            if top in ("towerMap", "towerHud"):
                tower = state.get("towerMap") if isinstance(state.get("towerMap"), dict) else {}
                if difficulty is None or tower.get("difficulty") == difficulty:
                    return state
            try:
                state = self._tower_step(state, top, difficulty)
            except UiStop as stop:
                # The screens read a moment before the game showed what is really open (test account A
                # 2026-12-19, the first look of the day: the village read while the dungeon stage
                # list was still open, the press refused "not_on_village"): looked at again.
                if not str(stop).startswith("not_on_") or stale >= STALE_READS:
                    raise
                stale += 1
                self.log(f"daily_ui_stale_screen front={top} reason={stop}")
                self.sleep(1.0)
                state = self.state()
        raise UiStop("too_many_steps")

    def _tower_step(self, state: dict[str, Any], top: str, difficulty: int | None) -> dict[str, Any]:
        if top in ("towerMap", "towerHud"):
            try:
                return self.press(state, DIFFICULTY, difficulty)  # the map HUD's dropdown
            except UiStop as stop:
                # The HUD a moment late after a tower screen closed (test account B 2026-12-17 11:31: a
                # team selection closed, then the dropdown not there yet): looked at again.
                if str(stop) != "no_difficulty":
                    raise
                self.sleep(1.0)
                return self.state()
        if top in TOWER:
            return self.back(state, top)
        if top in PVE_RESULTS:
            return self.press(self.unblocked(state), PVE_LOBBY, span=PAUSE_RESULT)
        if top in ARENA_RESULTS:
            return self.arena_page(state, top)
        if top == "battleMenu":
            return self.poke(state, "battleMenu", "OnClick", ["Tower"])
        if top in VILLAGE:
            return self.press(state, VILLAGE_BATTLE)
        return self.to_village(state)
