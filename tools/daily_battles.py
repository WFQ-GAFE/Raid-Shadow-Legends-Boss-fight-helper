"""The daily board's battles: today's battle quests played on stages the account already beats.

Which stage: only what a player sees (agent request 7; no win rates, the user's rule of 2026-12-09):
a stage the account has beaten, the one it played most recently, so the game's remembered team for
it is the team that beat it. Campaign quests use campaign stages (boss stages for the boss quest),
dungeon quests the dungeons, the two ascension dungeon quests their dungeon from stage 15. Faction
Wars: the strongest boss beaten for the boss quest, else the last stage beaten in the crypt with
the most keys.
The energy quest uses the dungeon stage, else the campaign stage, once the others are done.

How: one ordinary battle at a time. The game's own team selection for that stage is opened
(request 8) and one battle started with the team the game put in it (request 9): single, never
Super Raid, on the area's auto battle, only when the account can pay it, never buying anything.
The agent refuses when the artifact storage is full, the dungeon is closed today, auto climb is on
or the area's auto battle is off. After each battle the quest's progress is read again from the
game (the progress its quest tab shows) and the next battle starts only while the quest still
needs it. Before each quest the progress is read again too, so battles of earlier quests count.
A battle that brings no progress stops its quest (a lost battle); no energy stops everything.
"""
from __future__ import annotations

import math
import daily_modes
import daily_tower
import daily_rules
import daily_ui
import random
import time
from typing import Any, Callable

# Quest prototypes the board marks as battles (daily_quests.PLAN_BATTLE).
CLEAR_SCENARIO = 110102      # win N campaign battles
DEFEAT_STORY_BOSS = 110103   # defeat N campaign bosses
DEFEAT_DUNGEON_BOSS = 110104  # defeat N dungeon bosses
USE_ENERGY = 110202          # spend N energy
DUNGEON_GEAR = 5362003       # win 3 artifacts or accessories in dungeons
ASCEND_ARTIFACT_15 = 5369001  # Sand Devil's Necropolis, stage 15 or higher, 3 times
ASCEND_ACCESSORY_15 = 5369004  # Phantom Shogun's Grove, stage 15 or higher, 3 times
FW_KEYS = 5362002            # use 12 crypt keys in Faction Wars
FW_FLAWLESS = 5364000        # clear 3 Faction Wars stages without losing a champion
FW_BOSSES = 5364001          # defeat Faction Wars bosses
FW_MATERIALS = 5367002       # win 30 materials in Faction Wars battles
FW_QUESTS = (FW_KEYS, FW_FLAWLESS, FW_BOSSES, FW_MATERIALS)
FORTRESS_KEYS = 5369005      # use 6 fortress keys at the Iron Twins' fortress

# Order matters: Faction Wars first (keys, no energy: its rewards may pay for the energy battles,
# the user's rule of 2026-12-09); the energy quest goes last, it fills up from the others.
ORDER = [FW_BOSSES, FW_FLAWLESS, FW_MATERIALS, FW_KEYS, DEFEAT_STORY_BOSS, CLEAR_SCENARIO, DEFEAT_DUNGEON_BOSS,
         DUNGEON_GEAR, ASCEND_ARTIFACT_15, ASCEND_ACCESSORY_15, FORTRESS_KEYS, USE_ENERGY]

CAMPAIGN = range(101, 113)
DUNGEONS = [*range(201, 211), 216, 217]   # keeps, gear dungeons, Minotaur, the two ascension dungeons
GEAR_DUNGEONS = range(206, 210)            # Dragon, Ice Golem, Fire Knight, Spider
FACTION_WARS = range(501, 518)             # the faction crypts (a crypt's keys: the resource of its id)
ASCEND_REGIONS = {ASCEND_ARTIFACT_15: (216, 15), ASCEND_ACCESSORY_15: (217, 15)}
FORTRESS = range(211, 216)                 # the Iron Twins' fortress (its keys: resource 1101)
FORTRESS_KEY = "1101"

VIEW_STORY = 1006      # ViewKey.HeroesSelectionDialogToStory
VIEW_DUNGEONS = 1008   # ViewKey.HeroesSelectionDialogToDungeons
GEAR_MISSES = 3        # won gear-dungeon battles in a row that may drop no artifact or accessory
# Refusals that concern one stage or area: the next quest may still be played elsewhere.
QUEST_ONLY = {"no_team", "storage_full", "locked_today", "auto_climb_on", "auto_battle_off", "other_stage",
              "stage_not_passed", "stage_not_listed", "region_not_on_map", "no_keys", "no_fortress_keys"}
# Super Raid only as the rules say (off for campaign and dungeons by default, the user's rule of
# 2026-12-08; on for Faction Wars, 2026-12-09): the agent sets the dialog's multiplier for each start.

REQUEST_PVE_STAGES = 7
REQUEST_PVE_OPEN = 8
REQUEST_PVE_START = 9
# A player's pace, seconds (a random value in each range).
PAUSE_RESULT = (0.65, 1.15)    # the last battle's result screen
PAUSE_CHOOSE = (0.45, 0.95)    # the team selection, before its Start


def beaten(stage: dict[str, Any]) -> bool:
    """A stage the account has beaten (the game marks it passed)."""
    return bool(stage.get("passed"))


def area_of(stage: dict[str, Any]) -> str:
    region = stage.get("region")
    return "campaign" if region in CAMPAIGN else "factionWars" if region in FACTION_WARS else "dungeon"


def key_of(stage: dict[str, Any]) -> str | None:
    """The keys a stage takes, as the stage read lists them: a crypt's own (its region id), the
    fortress keys at the Iron Twins; None for energy."""
    region = stage.get("region")
    return str(region) if region in FACTION_WARS else FORTRESS_KEY if region in FORTRESS else None


def multiplier(super_raid: str, held: int, cost: int) -> int:
    """The Super Raid multiplier to start with: as the rule says, as far as the account can pay."""
    wanted = {"off": 1, "x2": 2, "x3": 3, "max": 3}.get(super_raid, 1)
    if cost <= 0:
        return wanted
    while wanted > 1 and held < wanted * cost:
        wanted -= 1
    return wanted


def fw_difficulty(stage: dict[str, Any]) -> int:
    """A Faction Wars stage's difficulty as its map's dropdown has it (1 Normal, 2 Hard): Normal
    crypt stages carry DifficultyId None (9), Hard ones Hard (2)."""
    return 2 if stage.get("difficulty") == 2 else 1


def fw_rank(stage: dict[str, Any], rule: dict[str, Any]) -> tuple[bool, int]:
    """A Faction Wars stage's place: the rule's difficulty first (2026-12-18: hard means Hard where
    beaten, Normal otherwise; normal the reverse), then the stage number."""
    preferred = 1 if rule.get("difficulty") == "normal" else 2
    return fw_difficulty(stage) == preferred, int(stage.get("number") or 0)


def choose_faction_stage(prototype: int, stages: list[dict[str, Any]], keys: dict[str, int],
                         rule: dict[str, Any], open_crypts: list[int] | None = None) -> tuple[dict[str, Any] | None, str]:
    """Faction Wars, among the crypts open today whose keys pay the stage. A boss quest: the
    strongest boss beaten (Hard over Normal, then the stage number; then the crypt with more keys),
    the user's rule of 2026-12-09. The others: the crypt with the most keys, its last beaten stage
    (a boss stage only when that is its last beaten one). The rule's difficulty first (hard: Hard
    where beaten, else Normal)."""
    pool = [s for s in stages if s.get("region") in FACTION_WARS and beaten(s)]
    if open_crypts is not None:
        pool = [s for s in pool if s.get("region") in open_crypts]
        if not pool:
            return None, "no_open_crypt"
    if prototype == FW_BOSSES:
        pool = [s for s in pool if s.get("boss")]
    if not pool:
        return None, "never_played"
    held = lambda s: int(keys.get(str(s.get("region"))) or 0)  # noqa: E731
    payable = [s for s in pool if held(s) >= max(1, int(s.get("keys") or 0))]
    if not payable:
        return None, "no_keys"
    if prototype == FW_BOSSES:
        return max(payable, key=lambda s: (*fw_rank(s, rule), held(s))), ""
    crypt = max(payable, key=lambda s: (held(s), *fw_rank(s, rule)))["region"]
    mine = [s for s in payable if s["region"] == crypt]
    return max(mine, key=lambda s: fw_rank(s, rule)), ""


def choose_stage(prototype: int, stages: list[dict[str, Any]], rules: dict[str, Any] | None = None,
                 keys: dict[str, int] | None = None, open_crypts: list[int] | None = None
                 ) -> tuple[dict[str, Any] | None, str]:
    """The stage for a battle quest, or None and why."""
    rules = rules or daily_rules.defaults()
    if prototype in FW_QUESTS:
        return choose_faction_stage(prototype, stages, keys or {}, rules["factionWars"], open_crypts)
    if prototype in (CLEAR_SCENARIO, DEFEAT_STORY_BOSS):
        pool = [s for s in stages if s.get("region") in CAMPAIGN and (prototype == CLEAR_SCENARIO or s.get("boss"))]
    elif prototype == DEFEAT_DUNGEON_BOSS:
        pool = [s for s in stages if s.get("region") in DUNGEONS]
    elif prototype == DUNGEON_GEAR:
        pool = [s for s in stages if s.get("region") in GEAR_DUNGEONS]
    elif prototype in ASCEND_REGIONS:
        region, lowest = ASCEND_REGIONS[prototype]
        pool = [s for s in stages if s.get("region") == region and int(s.get("number") or 0) >= lowest]
    elif prototype == FORTRESS_KEYS:
        # The Iron Twins: the stage the account beat and played last, while it holds a key.
        pool = [s for s in stages if s.get("region") in FORTRESS]
        if pool and int((keys or {}).get(FORTRESS_KEY) or 0) < 1:
            return None, "no_fortress_keys"
    elif prototype == USE_ENERGY:
        stage, _ = choose_stage(DEFEAT_DUNGEON_BOSS, stages, rules)
        if stage is None:
            stage, _ = choose_stage(CLEAR_SCENARIO, stages, rules)
        return (stage, "") if stage else (None, "no_stage")
    else:
        return None, "not_a_battle"
    pool = [s for s in pool if beaten(s)]
    if not pool:
        return None, "never_played"
    # Open today only: the keeps and the Iron Twins' fortress open by the day (its affinity changes
    # daily; live 2026-12-14 the fortress quest picked the affinity played last, closed that day).
    pool = [s for s in pool if not s.get("lockedToday")]
    if not pool:
        return None, "locked_today"
    usable = [s for s in pool if not s.get("autoClimb")]
    if not usable:
        return None, "auto_climb_on"
    return max(usable, key=lambda s: (int(s.get("last") or 0), int(s.get("id") or 0))), ""


def battles_left(prototype: int, done: int, required: int, stage: dict[str, Any], times: int = 1) -> int:
    """The battles the quest still needs if every one counts (a Super Raid battle counts `times`)."""
    remaining = max(0, required - done)
    # Keys: at least one a battle (a price the agent could not read is 0; live 2026-12-14 the fortress
    # quest stopped "not finished" after two battles that each counted one key).
    per_battle = int(stage.get("energy") or 0) if prototype == USE_ENERGY else \
        max(1, int(stage.get("keys") or 0)) if prototype in (FW_KEYS, FORTRESS_KEYS) else 1
    return math.ceil(remaining / (per_battle * max(1, times))) if per_battle > 0 else 0


def view_for(stage: dict[str, Any]) -> int:
    return VIEW_STORY if stage.get("region") in CAMPAIGN else VIEW_DUNGEONS


def battle_quests(board: dict[str, Any]) -> list[dict[str, Any]]:
    """Today's open battle quests in the order they are played (Cursed City and the Grim Forest are
    daily_modes')."""
    rows = [row for key in ("daily", "advanced") for row in board.get(key) or []
            if row.get("plan") == "battle" and row.get("status") == "open"
            and row.get("prototypeId") not in daily_modes.SUPPORTED
            and row.get("prototypeId") != daily_tower.SILVER_KEYS
            and isinstance(row.get("required"), int) and row["required"] > 0]
    return sorted(rows, key=lambda row: ORDER.index(row["prototypeId"]) if row["prototypeId"] in ORDER else len(ORDER))


def _row(board: dict[str, Any], quest_id: Any) -> dict[str, Any] | None:
    return next((row for key in ("daily", "advanced") for row in board.get(key) or [] if row.get("questId") == quest_id), None)


class BattleStop(Exception):
    """Ends the battle step: the account cannot pay or the game cannot be driven."""


class DailyBattles:
    """Plays today's battle quests. ask(kind, ids, timeout) sends an agent request and returns its
    answer; read_board() reads the quests again (with the game's battle state)."""

    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], *,
                 report: Callable[[dict[str, Any]], None] = lambda step: None,
                 stage_name: Callable[[dict[str, Any]], str] = lambda stage: f"#{stage.get('id')}",
                 log: Callable[[str], None] = lambda line: None,
                 stopped: Callable[[], bool] = lambda: False,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 poll: float = 1.2, settle: float = 9.0, start_wait: float = 90.0, battle_limit: float = 420.0,
                 rng: random.Random | None = None, nav: daily_ui.Navigator | None = None,
                 enabled: Callable[[int], bool] = lambda prototype: True, rules: dict[str, Any] | None = None,
                 on_done: Callable[[dict[str, Any]], bool] = lambda step: False):
        self.ask, self.read_board, self.report, self.log, self.stopped = ask, read_board, report, log, stopped
        self.on_done = on_done  # claims a finished quest's reward; whether anything was claimed
        self.stage_name = stage_name
        self.rng = rng or random.Random()
        self.fought = False  # a battle of this run ended: its result screen is read before the next
        self.misses = {}
        self.nav = nav  # the screens from the village on; without it the team selection opens directly
        self.enabled = enabled  # whether a quest is taken over (its box on the board), asked per quest
        self.rules = daily_rules.normalize(rules or {})
        self.energy = 0  # what the account holds, kept up to date as battles spend it
        self.keys: dict[str, int] = {}
        self.open_crypts: list[int] | None = None
        self.region_of: dict[int, int] = {}
        self.last_stage = 0
        self.sleep, self.clock = sleep, clock
        self.poll, self.settle, self.start_wait, self.battle_limit = poll, settle, start_wait, battle_limit

    def run(self, board: dict[str, Any]) -> list[dict[str, Any]]:
        quests = battle_quests(board)
        if not quests:
            return self.done([{"step": "battle", "status": "nothing"}])
        answer = self.ask(REQUEST_PVE_STAGES, [1], 15.0)
        if answer.get("status") != "captured":
            return self.done([{"step": "battle", "status": "unavailable",
                               "reason": answer.get("reason") or "stages_unavailable"}])
        stages = [s for s in answer.get("stages") or [] if isinstance(s, dict)]
        self.wallet(answer)
        # The crypts open today (FactionRegionAccess.Opened); unknown when the agent could not tell.
        crypts = answer.get("openCrypts")
        self.open_crypts = [int(value) for value in crypts if isinstance(value, int)] if isinstance(crypts, list) else None
        self.region_of = {int(s["id"]): int(s["region"]) for s in stages
                          if isinstance(s.get("id"), int) and isinstance(s.get("region"), int)}
        results: list[dict[str, Any]] = []
        stop_reason = ""
        for quest in quests:
            # Aligned with the game first: the progress as it is now, battles of earlier quests included.
            current = self.current(quest["questId"]) or quest
            step = {"step": "battle", "questId": quest["questId"], "prototypeId": quest["prototypeId"],
                    "name": quest["name"], "done": int(current.get("done") or 0), "required": quest["required"]}
            if current.get("status") not in (None, "open"):
                results.append(self.reported({**step, "status": "done", "done": step["required"]}))
                if current.get("status") == "claimable":
                    self.claim(results[-1])
                continue
            if not self.enabled(quest["prototypeId"]):
                results.append(self.reported({**step, "status": "skipped", "reason": "quest_off"}))
                continue
            if stop_reason or self.stopped():
                results.append(self.reported({**step, "status": "skipped", "reason": stop_reason or "stopped"}))
                continue
            if quest["prototypeId"] in FW_QUESTS and not self.rules["factionWars"]["enabled"]:
                results.append(self.reported({**step, "status": "skipped", "reason": "rule_off"}))
                continue
            stage, why = choose_stage(quest["prototypeId"], stages, self.rules, self.keys, self.open_crypts)
            if stage is None:
                results.append(self.reported({**step, "status": "skipped", "reason": why}))
                self.log(f"daily_battle_skip quest={quest['prototypeId']} reason={why}")
                continue
            for _ in range(len(FACTION_WARS) + 1):
                step["stage"] = {key: stage.get(key) for key in ("id", "region", "difficulty", "number")}
                step["stageName"] = self.stage_name(stage)
                try:
                    outcome = self.play(step, stage)
                except BattleStop as stop:
                    reason = str(stop)
                    if reason not in QUEST_ONLY and not reason.startswith("not_on_"):
                        stop_reason = reason
                    outcome = {**step, "status": "failed", "reason": reason, "done": step.get("done", 0)}
                    self.log(f"daily_battle_refused quest={quest['prototypeId']} stage={stage['id']} "
                             f"done={outcome['done']}/{step['required']} reason={reason}")
                # A crypt out of keys: the quest goes on in another open crypt, if one pays.
                if outcome.get("reason") != "no_keys" or quest["prototypeId"] not in FW_QUESTS or self.stopped():
                    break
                following, _ = choose_stage(quest["prototypeId"], stages, self.rules, self.keys, self.open_crypts)
                if following is None:
                    break
                self.log(f"daily_battle_next_crypt quest={quest['prototypeId']} from={stage['region']} to={following['region']}")
                step = {**step, "done": outcome.get("done", step["done"])}
                stage = following
            results.append(self.reported(outcome))
            if outcome["status"] == "done":
                self.claim(outcome)
        return results

    def wallet(self, answer: dict[str, Any]) -> None:
        """The energy and crypt keys the account holds, as the stage read says."""
        self.energy = int(answer.get("energy") or 0)
        self.keys = {str(key): int(value) for key, value in (answer.get("keys") or {}).items()}

    def claim(self, step: dict[str, Any]) -> None:
        """A finished quest's reward, claimed before the next quest: it may pay for the next one
        (energy, keys; the user's rule of 2026-12-09). The account's energy and keys read again."""
        try:
            if not self.on_done(step):
                return
            answer = self.ask(REQUEST_PVE_STAGES, [1], 15.0)
        except Exception as error:  # the next quest goes on with what was known
            self.log(f"daily_battle_claim_failed {type(error).__name__}: {error}")
            return
        if answer.get("status") == "captured":
            self.wallet(answer)

    def reported(self, step: dict[str, Any]) -> dict[str, Any]:
        self.report(step)
        return step

    def done(self, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for step in steps:
            self.report(step)
        return steps

    def current(self, quest_id: Any) -> dict[str, Any] | None:
        try:
            board = self.read_board()
        except Exception as error:  # the progress the board was read with stands
            self.log(f"daily_battle_read_failed {type(error).__name__}: {error}")
            return None
        return _row(board, quest_id) if board.get("status") == "captured" else None

    def play(self, step: dict[str, Any], stage: dict[str, Any]) -> dict[str, Any]:
        prototype, stage_id = step["prototypeId"], int(stage["id"])
        done, required = step["done"], step["required"]
        misses = self.misses.get(prototype, 0)
        battles = 0
        rule = self.rules["factionWars" if area_of(stage) == "factionWars" else "battles"]
        retries = int(rule.get("retries") or 0)
        unlimited = retries < 0  # the rule's "no limit": until the quest is done or nothing pays
        # Every battle should count; the gear quest may also see won battles without a drop.
        budget = math.inf if unlimited else \
            battles_left(prototype, done, required, stage) + retries + (GEAR_MISSES if prototype == DUNGEON_GEAR else 1)
        fw = area_of(stage) == "factionWars"
        key = key_of(stage)  # a crypt's keys or the fortress keys; None: energy
        while done < required:
            if self.stopped():
                return {**step, "status": "skipped", "reason": "stopped", "done": done}
            if battles >= budget:
                return {**step, "status": "failed", "reason": "not_finished", "done": done}
            if key and int(self.keys.get(key) or 0) < max(1, int(stage.get("keys") or 0)):
                return {**step, "status": "failed", "reason": "no_keys" if fw else "no_fortress_keys", "done": done}
            self.report({**step, "status": "running", "done": done})
            times = self.times(stage, rule)
            try:
                started = self.start(stage_id, view_for(stage), stage, times)
            except BattleStop as stop:
                if key and str(stop) == "not_enough_energy":  # the game's price check: these keys
                    if not fw and int(self.keys.get(key) or 0) >= max(1, int(stage.get("keys") or 0)):
                        # A fortress battle costs energy too (live 2026-12-18): the keys are there,
                        # the energy ran short (a rerun comes after the energy wait).
                        return {**step, "status": "failed", "reason": "not_enough_energy", "done": done}
                    self.keys[key] = 0
                    return {**step, "status": "failed", "reason": "no_keys" if fw else "no_fortress_keys", "done": done}
                raise
            battles += 1
            if not key:  # energy is paid at the start; keys are read again after the battle
                self.spend(stage, times)
            self.log(f"daily_battle_start quest={prototype} stage={stage_id} battle={battles} "
                     f"heroes={started.get('heroIds')} super_raid={times} account_super_raid={started.get('superRaid')}")
            reached = self.wait(step, done)
            gained = reached - done
            done = reached
            step["done"] = done
            if key:
                self.keys_after_battle(stage, times, gained)
            self.log(f"daily_battle_result quest={prototype} stage={stage_id} done={done}/{required} gained={gained}")
            if gained > 0:
                misses = 0
                self.misses.pop(prototype, None)
                continue
            misses += 1
            self.misses[prototype] = misses
            if unlimited or misses <= retries or (prototype == DUNGEON_GEAR and misses < GEAR_MISSES + retries):
                continue  # the rule's retries (the gear quest may also see wins without a drop)
            reason = "no_progress" if prototype in (DUNGEON_GEAR, USE_ENERGY) else "lost_battles"
            return {**step, "status": "failed", "reason": reason, "done": done}
        return {**step, "status": "done", "done": done}

    def times(self, stage: dict[str, Any], rule: dict[str, Any]) -> int:
        """The Super Raid multiplier for the next battle on this stage."""
        if area_of(stage) == "factionWars":
            return multiplier(rule["superRaid"], int(self.keys.get(str(stage["region"])) or 0), int(stage.get("keys") or 0))
        if key_of(stage):
            return 1  # the fortress: single battles
        return multiplier(rule["superRaid"], self.energy, int(stage.get("energy") or 0))

    def keys_after_battle(self, stage: dict[str, Any], times: int, gained: int) -> None:
        """The crypt keys the account holds after a Faction Wars battle, as the game counts them: a
        lost battle costs none (the user, 2026-12-09), a won one its price. Read again from the game;
        when the read fails, a battle that brought progress counts as won."""
        try:
            answer = self.ask(REQUEST_PVE_STAGES, [1], 15.0)
        except Exception as error:  # the estimate below stands in
            self.log(f"daily_battle_keys_read_failed {type(error).__name__}: {error}")
            answer = {}
        if answer.get("status") == "captured":
            self.wallet(answer)
        elif gained > 0:
            self.spend(stage, times)

    def spend(self, stage: dict[str, Any], times: int) -> None:
        if key_of(stage):
            key = key_of(stage)
            self.keys[key] = max(0, int(self.keys.get(key) or 0) - int(stage.get("keys") or 0) * times)
        else:
            self.energy = max(0, self.energy - int(stage.get("energy") or 0) * times)

    def start(self, stage_id: int, view: int, stage: dict[str, Any] | None = None, times: int = 1) -> dict[str, Any]:
        if self.nav is not None and stage is not None and stage.get("region") in FORTRESS:
            # The fortress has its own screen: from the village, its team selection opens directly
            # (a routing jump on the client, as the fortress's stage button does).
            try:
                self.nav.to_village(self.nav.state())
            except daily_ui.UiStop as stop:
                raise BattleStop(str(stop)) from stop
        elif self.nav is not None and stage is not None:
            # Through the screens: the result's Replay for the same stage, else the maps.
            try:
                self.nav.to_stage(stage, area=area_of(stage), region_of=self.region_of, last_stage=self.last_stage)
            except daily_ui.UiStop as stop:
                raise BattleStop(str(stop)) from stop
            self.sleep(self.rng.uniform(*PAUSE_CHOOSE))
            return self.press_start(stage_id, times)
        # A player's pace: the last result screen is read, the team selection looked at.
        if self.fought:
            self.sleep(self.rng.uniform(*PAUSE_RESULT))
        deadline = self.clock() + 60.0
        while True:  # a battle the player started may still be running
            opened = self.ask(REQUEST_PVE_OPEN, [stage_id, view], 10.0)
            if opened.get("reason") != "in_battle" or self.clock() > deadline:
                break
            self.sleep(self.poll)
        if opened.get("status") != "opened":
            raise BattleStop(opened.get("reason") or "open_failed")
        self.sleep(1.0 + self.rng.uniform(*PAUSE_CHOOSE))
        return self.press_start(stage_id, times)

    def press_start(self, stage_id: int, times: int = 1) -> dict[str, Any]:
        """The team selection's Start, once the game shows it (Super Raid `times`: 1 none, 2, 3)."""
        deadline = self.clock() + 15.0
        while True:
            started = self.ask(REQUEST_PVE_START, [stage_id, 1, max(1, min(3, times))], 10.0)
            if started.get("status") != "waiting" or self.clock() > deadline:
                break
            self.sleep(0.7)
        if started.get("status") != "submitted":
            raise BattleStop(started.get("reason") or "start_failed")
        self.fought = True
        self.last_stage = stage_id
        return started

    def _background_panel(self) -> None:
        """A background run holds the slot: the game shows its panel in place of the battle (live
        2026-12-17, test account A: a Faction Wars boss 90 s on that panel, then "battle not started", while
        the climb ran). Its own buttons close it (a finished run's results opened and closed), and
        the quest waits for the run."""
        state = self.nav.state()
        if daily_ui.front(state) != "backgroundStatus":
            return
        self.log(f"daily_battle_background_busy panel={state.get('backgroundStatus')}")
        try:
            for _ in range(3):
                top = daily_ui.front(state)
                if top not in daily_ui.OVERLAYS:
                    break
                state = self.nav.overlay(state, top)
        except daily_ui.UiStop as stop:
            self.log(f"daily_battle_background_panel_left reason={stop}")
        raise BattleStop("background_busy")

    def wait(self, step: dict[str, Any], done: int) -> int:
        """Until the battle is over and its progress is in: the quest's progress then."""
        began = self.clock()
        first = done
        seen_battle = False
        ended_at: float | None = None
        failures = 0
        while True:
            self.sleep(self.poll)
            try:
                board = self.read_board()
                failures = 0
            except Exception as error:  # the game may be busy loading; a few misses are fine
                failures += 1
                self.log(f"daily_battle_read_failed {type(error).__name__}: {error}")
                if failures >= 8:
                    raise BattleStop("read_failed") from error
                continue
            row = _row(board, step["questId"]) if board.get("status") == "captured" else None
            if row is not None:
                done = max(done, int(row.get("done") or 0))
                if row.get("status") != "open":
                    done = max(done, step["required"])
            battle = board.get("battle") if isinstance(board.get("battle"), dict) else {}
            now = self.clock()
            if battle.get("active"):
                seen_battle, ended_at = True, None
            elif seen_battle or done > first:  # over (a short battle may end between two reads)
                seen_battle = True
                ended_at = now if ended_at is None else ended_at
            step["done"] = done
            self.report({**step, "status": "running", "done": done})
            # Over, and its progress arrived (or had time to).
            if ended_at is not None and (done > first or now - ended_at >= self.settle):
                return done
            if not seen_battle and self.nav is not None:
                self._background_panel()
            if not seen_battle and now - began > self.start_wait:
                if self.nav is not None and self.nav.clear_error_box():
                    began = now  # the start failed (a network blip) and went again
                    continue
                raise BattleStop("battle_not_started")
            if now - began > self.battle_limit:
                raise BattleStop("battle_timeout")
