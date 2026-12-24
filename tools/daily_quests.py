"""Daily and advanced daily quests: what the account has today, named and sorted by what the tool may do.

The quest states come from the running game (agent read request 5, read only): the periodic groups
(daily, weekly, monthly) and the advanced daily quests. Their names come from the game's own texts
in the copied static data (offline engine, ``static-data`` mode), cached per static-data file.
The plan for each quest follows docs/daily-quests-research.md and the user's decisions:
battles on ordinary stages are played, arena battles follow the user's arena rules, resource
quests follow the user's rules, live arena and the Hydra/Chimera key quests are never automated,
quests that need a choice (a team of one faction, a stronger opponent) stay manual.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(os.environ.get("CHIMERA_PROJECT_ROOT", Path(__file__).resolve().parent.parent)).resolve()
CATALOG_ROOT = PROJECT_ROOT / "cache" / "daily-quests"
CATALOG_SCHEMA = 3  # 3: Doom Tower boss names
# The game's DifficultyId names, as its texts key them.
DIFFICULTIES = {"Normal": 1, "Hard": 2, "Brutal": 3, "Insane": 4}

# PeriodicQuestGroupId and the game's quest states (SharedModel QuestStateId, PeriodicQuestStateId).
GROUPS = {1: "daily", 2: "weekly", 3: "monthly"}
QUEST_COMPLETED = 30
PERIODIC_CLOSED = 20

# What the tool does with each quest prototype (docs/daily-quests-research.md).
PLAN_BATTLE = "battle"        # an ordinary stage (campaign, dungeons): played with the game's auto battle
PLAN_ARENA = "arena"          # Classic or Tag Team Arena battles, opponents by the user's arena rules
PLAN_RULE = "rule"            # spends resources by the user's rules
AUTOMATED_RULES = {110000, 110200, 5366001, 110003, 110203, 110204, 5366002, 5366003, 110001, 110006,
                   5367000, 5367001, 5367004}  # rule quests the daily run plays so far (daily_resources.SUPPORTED)
PLAN_CLAIM = "claim"          # done by claiming the others
PLAN_LATER = "later"          # possible, not in this version (other battle screens, free shard)
PLAN_EXCLUDED = "excluded"    # never automated (live arena, Hydra and Chimera keys)
PLAN_MANUAL = "manual"        # needs a choice the tool does not make

DAILY_PLANS = {
    110102: PLAN_BATTLE, 110103: PLAN_BATTLE, 110104: PLAN_BATTLE, 110202: PLAN_BATTLE,
    110300: PLAN_CLAIM, 110301: PLAN_CLAIM,
    110201: PLAN_LATER,
    110100: PLAN_ARENA, 110101: PLAN_ARENA,
    110000: PLAN_RULE, 110001: PLAN_RULE, 110006: PLAN_RULE, 110003: PLAN_RULE, 110200: PLAN_RULE,
    110203: PLAN_RULE, 110204: PLAN_RULE,
    # Never seen as dailies by the user: skipped with a reason until a rule exists.
    110002: PLAN_MANUAL, 110004: PLAN_MANUAL,
}
ADVANCED_PLANS = {
    5362003: PLAN_BATTLE, 5369001: PLAN_BATTLE, 5369004: PLAN_BATTLE,
    5366001: PLAN_RULE,  # mix 1 affinity potion: the potion mixer (2026-12-09)
    5366002: PLAN_RULE, 5366003: PLAN_RULE,  # accessory upgrade attempts, sell artifacts (2026-12-09)
    5367000: PLAN_RULE, 5367001: PLAN_RULE, 5367004: PLAN_RULE,  # the forge: two sets, one booster (2026-12-10)
    5363004: PLAN_EXCLUDED, 5369000: PLAN_EXCLUDED, 5363005: PLAN_EXCLUDED, 5369003: PLAN_EXCLUDED,
    # Arena: Tag Team battles, Classic Arena materials (won battles); live arena never.
    5362004: PLAN_ARENA, 5367003: PLAN_ARENA, 5365008: PLAN_EXCLUDED, 5369002: PLAN_EXCLUDED,
    # A team of one faction or affinity, four affinities, a stronger opponent: the player's choice.
    **{prototype: PLAN_MANUAL for prototype in range(5365000, 5365008)},
    5362001: PLAN_LATER, 5363000: PLAN_LATER, 5363001: PLAN_LATER, 5363002: PLAN_LATER, 5363003: PLAN_LATER,
    # Faction Wars (2026-12-09): keys, flawless clears, bosses, materials; a team with a Rare champion: manual.
    5362002: PLAN_BATTLE, 5364000: PLAN_BATTLE, 5364001: PLAN_BATTLE, 5364002: PLAN_MANUAL, 5367002: PLAN_BATTLE,
    # Cursed City (2 stages) and the Grim Forest (10 Twisted Energy): daily_modes (2026-12-15).
    5362005: PLAN_BATTLE, 5368000: PLAN_BATTLE, 5368001: PLAN_BATTLE, 5369005: PLAN_BATTLE,
    5362000: PLAN_CLAIM,
}
# Advanced quest milestones (50, 100, 150, 250 quests ...): done by doing quests, then claimed.
MILESTONE_FIRST = 5361000
MILESTONE_LAST = 5361099


def plan(prototype_id: int) -> str:
    if prototype_id in DAILY_PLANS:
        return DAILY_PLANS[prototype_id]
    if prototype_id in ADVANCED_PLANS:
        return ADVANCED_PLANS[prototype_id]
    if MILESTONE_FIRST <= prototype_id <= MILESTONE_LAST:
        return PLAN_CLAIM
    return PLAN_MANUAL


def _texts_from_probe(bundle: Path, timeout: float = 180.0) -> dict[str, str]:
    """Quest names and descriptions from the copied static data, in the client's language."""
    return static_texts(bundle, "l10n:quest/name?,l10n:quest/description?,l10n:region/name?,l10n:difficulty/?,"
                        "l10n:stage-group/casual,l10n:doom-tower/boss-name/", timeout)


def static_texts(bundle: Path, prefixes: str, timeout: float) -> dict[str, str]:
    probe = bundle / "raid_offline_probe.exe"
    process = subprocess.run([str(probe), "static-data", str(bundle), prefixes],
                             capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = process.stdout
    start = text.rfind('{"childExitCode"')
    if start < 0:
        raise RuntimeError("static texts unavailable")
    # The reflective writer leaves an empty slot for a null dictionary value.
    wrapper = json.loads(re.sub(r",(\s*\])", r",null\1", text[start:]))
    observation = wrapper.get("observation") if isinstance(wrapper, dict) else None
    texts = observation.get("texts") if isinstance(observation, dict) else None
    if not isinstance(texts, dict):
        raise RuntimeError("static texts unavailable")
    return {key: value for key, value in texts.items() if isinstance(value, str)}


class QuestCatalog:
    """Quest names by prototype id, and the region and difficulty names that name a stage,
    read once per static-data file."""

    def __init__(self, root: Path = CATALOG_ROOT, runner=_texts_from_probe):
        self.root = root
        self.runner = runner
        self.lock = threading.Lock()
        self.names: dict[int, str] = {}
        self.regions: dict[int, str] = {}
        self.difficulties: dict[int, str] = {}
        self.stage_label = ""
        self.tower_bosses: dict[int, str] = {}  # Doom Tower boss names by boss type
        self.key: str | None = None

    def stage_name(self, stage: dict[str, Any]) -> str:
        """A stage as the game writes it: region, difficulty, "Stage N"."""
        number = stage.get("number")
        label = self.stage_label.replace("[STAGE_ID]", str(number)) if self.stage_label else f"#{number}"
        parts = [self.regions.get(stage.get("region")) or f"#{stage.get('region')}",
                 self.difficulties.get(stage.get("difficulty")) or "", label]
        return " ".join(part for part in parts if part)

    def _keep(self, stored: dict[str, Any]) -> dict[int, str]:
        self.names = {int(key): value for key, value in stored["names"].items()}
        self.regions = {int(key): value for key, value in (stored.get("regions") or {}).items()}
        self.difficulties = {int(key): value for key, value in (stored.get("difficulties") or {}).items()}
        self.stage_label = stored.get("stageLabel") or ""
        self.tower_bosses = {int(key): value for key, value in (stored.get("towerBosses") or {}).items()}
        return self.names

    def load(self, bundle: Path, static_key: str) -> dict[int, str]:
        with self.lock:
            if self.key == static_key:
                return self.names
            path = self.root / f"names-{static_key}.json"
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
                if stored.get("schema") == CATALOG_SCHEMA:
                    self.key = static_key
                    return self._keep(stored)
            except (OSError, ValueError, KeyError):
                pass
            texts = self.runner(bundle)
            stored: dict[str, Any] = {"schema": CATALOG_SCHEMA, "names": {}, "regions": {}, "difficulties": {},
                                      "towerBosses": {},
                                      "stageLabel": texts.get("l10n:stage-group/casual#static") or ""}
            for key, value in texts.items():
                if not value:
                    continue
                if match := re.match(r"l10n:quest/name\?id=(\d+)#", key):
                    stored["names"][int(match.group(1))] = value
                elif match := re.match(r"l10n:region/name\?id=(\d+)#", key):
                    stored["regions"][int(match.group(1))] = value
                elif (match := re.match(r"l10n:difficulty/\?id=(\w+)#", key)) and match.group(1) in DIFFICULTIES:
                    stored["difficulties"][DIFFICULTIES[match.group(1)]] = value
                elif match := re.match(r"l10n:doom-tower/boss-name/id=(\d+)#", key):
                    stored["towerBosses"][int(match.group(1))] = value
            self.root.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
            self.key = static_key
            return self._keep(json.loads(json.dumps(stored)))


def _progress(state: dict[str, Any]) -> tuple[int | None, int | None]:
    """(done, required) over the quest's conditions; periodic points count as progress."""
    done = required = None
    for completion in state.get("completions") or []:
        if not isinstance(completion, dict):
            continue
        # Periodic quests count points toward their target; the others count items collected.
        reached = completion.get("points") if isinstance(completion.get("points"), int) else completion.get("collected")
        if isinstance(completion.get("required"), int):
            required = (required or 0) + completion["required"]
            done = (done or 0) + min(int(reached or 0), completion["required"])
        elif isinstance(reached, int):
            done = (done or 0) + reached
    return done, required


def _title(template: str | None, required: int | None, prototype_id: int, level: int | None = None) -> str:
    if not template:
        return f"#{prototype_id}"
    return template.replace("{0}", str(required) if required is not None else "?").replace(
        "{1}", str(level) if level is not None else "?")


def _milestone(prototype: int, names: dict[int, str], steps: list[int], completed: Any) -> tuple[str | None, int | None, int | None]:
    """A milestone's name, progress and target: the game names only some of them ("50个高级任务"),
    so the others reuse the first name with their own number from the account's milestone steps."""
    index = prototype - MILESTONE_FIRST
    target = steps[index] if 0 <= index < len(steps) and isinstance(steps[index], int) else None
    name = names.get(prototype)
    first = names.get(MILESTONE_FIRST)
    if first and target is not None and re.search(r"\d+", first):
        # The account's own step: the game's names are fixed at 50/100/150/250, steps differ per milestone set.
        name = re.sub(r"\d+", str(target), first, count=1)
    done = min(int(completed), target) if isinstance(completed, int) and completed >= 0 and target else None
    return name, done, target


def quest_row(state: dict[str, Any], names: dict[int, str], steps: list[int] | None = None,
              completed: Any = None) -> dict[str, Any]:
    prototype = int(state.get("prototypeId") or 0)
    done, required = _progress(state)
    template = names.get(prototype)
    if MILESTONE_FIRST <= prototype <= MILESTONE_LAST:
        template, milestone_done, milestone_target = _milestone(prototype, names, steps or [], completed)
        if required is None and milestone_target is not None:
            done, required = milestone_done, milestone_target
    level = next((c.get("level") for c in state.get("completions") or []
                  if isinstance(c, dict) and isinstance(c.get("level"), int)), None)
    completed = state.get("stateId") == QUEST_COMPLETED or bool(
        state.get("completions") and all(isinstance(c, dict) and c.get("stateId") == 9 for c in state["completions"]))
    claimed = bool(state.get("prizeGiven")) or bool(state.get("bonusReceived")) \
        or state.get("periodicStateId") == PERIODIC_CLOSED
    return {"questId": state.get("questId"), "prototypeId": prototype,
            "name": _title(template, required, prototype, level),
            "done": done, "required": required, "level": level,
            "status": "claimed" if claimed else "claimable" if completed else "open",
            "plan": plan(prototype),
            "auto": plan(prototype) in (PLAN_BATTLE, PLAN_ARENA) or prototype in AUTOMATED_RULES,
            "kinds": sorted({c.get("kind") for c in state.get("completions") or [] if isinstance(c, dict) and c.get("kind")})}


def decode(raw: dict[str, Any], names: dict[int, str]) -> dict[str, Any]:
    """The agent's quest read as the board shows it."""
    if not isinstance(raw, dict) or raw.get("status") != "captured":
        return {"status": "unavailable", "reason": (raw or {}).get("reason") if isinstance(raw, dict) else "no_answer"}
    groups = {}
    deadline = None
    for group in raw.get("periodic") or []:
        if not isinstance(group, dict):
            continue
        name = GROUPS.get(group.get("group"), f"group-{group.get('group')}")
        if name in groups:
            continue  # like the game's GetGroupData (List.Find): the first group of an id is the one shown
        if name == "daily":
            deadline = group.get("deadlineTicks")
        groups[name] = [quest_row(state, names) for state in group.get("quests") or [] if isinstance(state, dict)]
    advanced = raw.get("advanced") if isinstance(raw.get("advanced"), dict) else {}
    return {"status": "captured", "daily": groups.get("daily", []), "weekly": groups.get("weekly", []),
            "monthly": groups.get("monthly", []),
            "advanced": [quest_row(state, names, advanced.get("milestoneSteps") or [], advanced.get("completedThisPeriod"))
                         for state in advanced.get("quests") or [] if isinstance(state, dict)],
            "advancedCompleted": advanced.get("completedThisPeriod"), "deadlineTicks": deadline,
            **({"battle": raw["battle"]} if isinstance(raw.get("battle"), dict) else {}),
            **({"partial": raw["partial"]} if raw.get("partial") else {})}
