"""The daily board's rules the user can change in the tool, kept in config/daily-rules.json.

Arena (Classic Arena and Tag Team Arena, each on its own):
- enabled: whether the daily run plays that arena's quests;
- order: how opponents are picked, criteria in order of importance, each on or off
  (fewestHeroes: fewest champions first; lowestPower: lowest team power first);
- skipStronger: opponents whose team power is above our team's are not fought (the powers
  the arena list and the team selection show);
- tries: battles against one opponent before the next one is picked (1: after one lost
  battle the next opponent is tried);
- freeRefreshes: how often the opponent list may be refreshed with the game's free refresh
  when no opponent fits (waiting for it when it is not due yet). Gems are never spent;
- fallback: when only stronger opponents are left after the refreshes: stop, or fight the
  weakest of them (weakest).
Defaults (the user's, 2026-12-08/09): fewest champions first, then lowest power, stronger
opponents skipped, one try, one free refresh, then stop.

Quests: which quests the daily run takes over, by quest prototype (the box next to each quest on
the board). Every quest is taken over unless switched off (the user's default, 2026-12-09).

Resources (the quests that spend resources; the user's rules of 2026-12-07, each can be turned off):
- summon: the shard types it may use, in order (default Mystery only: 1 Mystery, 3 Ancient, 6 Void,
  5 Sacred); none left: the quest is skipped with its reason;
- market: a Mystery Shard first (mysteryFirst), else the cheapest item. Silver only, never gems.
- mix: the potion mixer, one potion (default 143, Superior Arcane) at a time;
- levelUp: the tavern's Level Up with XP brews only, for the champion of the lowest rank and level
  (the user's rule of 2026-12-09); artifact: Power Up attempts on the cheapest piece no champion
  wears, silver only (the user's rule of 2026-12-09); accessory and artifactLevel the same for
  accessories, and for artifacts up to a quest's level;
- sell: junk only (never upgraded, at most 3 stars and Rare, worn by no champion, in no preset);
- ascend, fullAscend: the tavern's ascension of champions of at most Rare, potions and silver only.

Battles (campaign and dungeons): superRaid (off by default: the user's rule of 2026-12-08) and the
retries after a lost battle before the quest stops (-1: no limit). Stages are chosen only from what a
player sees (the stages beaten, the one played last): no win rates (the user's rule of 2026-12-09).
Faction Wars (2026-12-09): on by default; the last stage already beaten (a boss quest: the strongest
boss beaten), Super Raid on (max: the highest multiplier the keys allow), the difficulty (auto: Hard
when the crypt has beaten Hard stages), retries without limit by default (some stages are won only
now and then); allKeys (2026-12-14, on by default): every key of every crypt open today is spent
with the game's multi-battle in the background (the highest stage beaten, the keys left on the highest
stage they pay), other work going on meanwhile.
The Iron Twins' fortress (ironTwins, 2026-12-17: "每次日常里要把双子也囊括进去"): on by default; every
fortress key of the day on the highest stage beaten of the affinity open today, with the game's
multi-battle in the background (Super Raid max by default: the keys pay a won battle only), a lost
run played again as the retries allow, then the next stage down.
Doom Tower (2026-12-12): on by default; every silver key of the day is spent (they refill each day,
the user's wish) with the game's multi-battle in the background while the arena is played; the bosses
whose floors come first, in the player's order (bosses, 2026-12-17: the first of them with a beaten
floor on the map; none chosen or none of them beaten: the highest boss floor beaten), the difficulty
(auto: Hard when that boss has a beaten floor there), Super Raid (x2 by default: two keys a battle, double rewards; a
key left over goes at x1) and the runs after one with a lost battle (retries).
Doom Tower's gold keys (2026-12-12, the user's wish): on by default; every gold key of the day climbs
new floors with the game's background auto climb, early in the run (they refill each day); the
difficulties in order (hard first by default; each has 120 floors), the lost climbs at one floor
allowed (failures, 5 by default: "超过5次就跳过") and what follows (afterFailures: switch, the next
difficulty, by default since 2026-12-19 - the user: "当前难度的都已通关，或尝试后判定为失败，可以换难度继续"
- or stop, the keys kept; rules saved before schema 3 switch). A boss floor can use the team already
shown for that floor once. Without a team or after a defeat, the remaining keys are kept.
Settings tidy (2026-12-18, the user: "超级突袭一般只有两倍，只有阵营之战有三倍"; "选困难就默认这个操作"):
Super Raid is off or x2, x3 only in Faction Wars (a saved "max" is the highest offered, a saved x3
outside Faction Wars x2); a difficulty is hard or normal, that one first and the other when it has
nothing (a saved "auto" is hard); the climb order is hard or normal the same way.
Every account keeps its own rules (config/accounts/<userId>/daily-rules.json).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from strategy_storage import atomic_write_bytes

SCHEMA = 3  # 2: no win rates, Faction Wars retries without limit; 3: a lost climb switches difficulty
ARENA_MODES = ("classic", "tag")
CRITERIA = ("fewestHeroes", "lowestPower")
TRIES = (1, 5)
FREE_REFRESHES = (0, 3)
FALLBACKS = ("stop", "weakest")
SHARD_TYPES = (1, 3, 6, 5)  # ShardTypeId: Mystery, Ancient, Void, Sacred (the portal's order)
# Potions a mix makes (grades 2 and 3; a lesser potion is only an ingredient): Orb_MagicMid ..
POTIONS = tuple(base + grade for base in (100, 110, 120, 130, 140) for grade in (2, 3))
SUPERIOR_ARCANE = 143       # ResourceTypeId.Orb_ArcaneHigh
SIMPLE_RESOURCES = ("accessory", "artifactLevel", "sell", "ascend", "fullAscend", "forgeSet",
                    "forgeBooster")  # rules with an on/off only
SUPER_RAIDS = ("off", "x2")  # campaign, dungeons, the fortress, the tower: double at most
FW_SUPER_RAIDS = ("off", "x2", "x3")  # Faction Wars goes up to x3
RETRIES = (0, 5)
UNLIMITED = -1  # retries: no limit
DIFFICULTIES = ("hard", "normal")  # that difficulty first, the other when it has nothing
TOWER_SUPER_RAIDS = SUPER_RAIDS  # the tower's Super Raid doubles a battle, no more
# Doom Tower bosses by the type the map's portrait names, canonical (the first type of each name).
TOWER_BOSSES = (22370, 22350, 22360, 22380, 22390, 22400, 22590, 22600)
CLIMB_ORDERS = ("hard", "normal")  # the gold keys' difficulty first, then the other
OLD_CLIMB_ORDERS = {"hard_first": "hard", "normal_first": "normal"}  # saved before 2026-12-18
CLIMB_AFTER = ("stop", "switch")  # a floor lost more often than allowed: the climb stops, or the next difficulty
CLIMB_FAILURES = (0, 10)  # lost climbs at one floor before it is left for the next difficulty
RERUN_ROUNDS = (1, 10)    # passes after the first one when quests were cut short (daily_rerun)
RERUN_MINUTES = (5, 60)   # the wait before the next pass when energy ran out


def default_arena() -> dict[str, Any]:
    return {"enabled": True, "order": [{"key": key, "on": True} for key in CRITERIA], "skipStronger": True,
            "tries": 1, "freeRefreshes": 1, "fallback": "stop", "allTokens": True}


def default_resources() -> dict[str, Any]:
    return {"summon": {"enabled": True, "shards": [1]}, "market": {"enabled": True, "mysteryFirst": True},
            "mix": {"enabled": True, "potion": SUPERIOR_ARCANE}, "levelUp": {"enabled": True},
            "artifact": {"enabled": True}, **{kind: {"enabled": True} for kind in SIMPLE_RESOURCES}}


def default_battles() -> dict[str, Any]:
    return {"superRaid": "off", "retries": 1}


def default_faction_wars() -> dict[str, Any]:
    return {"enabled": True, "superRaid": "x3", "difficulty": "hard", "retries": UNLIMITED, "allKeys": True}


def default_iron_twins() -> dict[str, Any]:
    """Every fortress key of the day at the Iron Twins (the user's wish, 2026-12-17), in the background."""
    return {"enabled": True, "superRaid": "x2", "retries": 1}


def default_doom_tower() -> dict[str, Any]:
    # bosses: the bosses whose floors come first, in the player's order (none: any boss).
    return {"enabled": True, "bosses": [], "difficulty": "hard", "superRaid": "x2", "retries": 1}


def default_tower_climb() -> dict[str, Any]:
    return {"enabled": True, "order": "hard", "failures": 5, "afterFailures": "switch", "savedBossTeam": True}


CITY_LOSSES = (1, 5)  # Cursed City: losses on one stage before the next


def default_modes() -> dict[str, Any]:
    """Cursed City and the Grim Forest: what is left of their daily resources spent after (or without)
    their quests (the user, 2026-12-18: "也可以尝试把所有的资源都用掉，因为都是每天刷新的"). Cursed City's
    own keys (8 a day) go on stages not cleared yet; a stage lost cityLosses times is left for the next
    (the user: "失败一定次数就尝试下一个"). Its main boss is never played (auto can hardly win it)."""
    return {"forestEnergy": True, "cityKeys": True, "cityLosses": 2}


def default_rerun() -> dict[str, Any]:
    """Another pass of the run when quests were cut short (the user's wish, 2026-12-15)."""
    return {"enabled": True, "rounds": 5, "energyMinutes": 20}


def defaults() -> dict[str, Any]:
    return {"schema": SCHEMA, "arena": {mode: default_arena() for mode in ARENA_MODES}, "quests": {},
            "resources": default_resources(), "battles": default_battles(),
            "factionWars": default_faction_wars(), "ironTwins": default_iron_twins(), "doomTower": default_doom_tower(),
            "doomTowerClimb": default_tower_climb(), "modes": default_modes(), "rerun": default_rerun()}


def _rerun_rule(given: Any) -> dict[str, Any]:
    given = given if isinstance(given, dict) else {}
    rule = default_rerun()
    rule["enabled"] = given.get("enabled") is not False
    rule["rounds"] = _bounded(given.get("rounds"), RERUN_ROUNDS, rule["rounds"])
    rule["energyMinutes"] = _bounded(given.get("energyMinutes"), RERUN_MINUTES, rule["energyMinutes"])
    return rule


def _climb_rule(given: Any) -> dict[str, Any]:
    given = given if isinstance(given, dict) else {}
    rule = default_tower_climb()
    if isinstance(given.get("savedBossTeam"), bool):
        rule["savedBossTeam"] = given["savedBossTeam"]
    if isinstance(given.get("enabled"), bool):
        rule["enabled"] = given["enabled"]
    order = OLD_CLIMB_ORDERS.get(given.get("order"), given.get("order"))
    if order in CLIMB_ORDERS:
        rule["order"] = order
    if given.get("afterFailures") in CLIMB_AFTER:
        rule["afterFailures"] = given["afterFailures"]
    failures = given.get("failures")
    if isinstance(failures, int) and not isinstance(failures, bool):
        rule["failures"] = min(max(failures, CLIMB_FAILURES[0]), CLIMB_FAILURES[1])
    return rule


def _tower_rule(given: Any) -> dict[str, Any]:
    given = given if isinstance(given, dict) else {}
    rule = _battle_rule(given, default_doom_tower())
    if rule["superRaid"] not in TOWER_SUPER_RAIDS:
        rule["superRaid"] = "x2"
    if rule["retries"] == UNLIMITED:
        rule["retries"] = RETRIES[1]
    # The bosses in the player's order (2026-12-17: "要能选优先顺序，而不是某一个优先"); a rule saved
    # with one boss ("boss", before) keeps it as the only one.
    given_bosses = given.get("bosses") if isinstance(given.get("bosses"), list) else \
        [given.get("boss")] if "boss" in given else []
    bosses: list[int] = []
    for boss in given_bosses:
        if boss in TOWER_BOSSES and not isinstance(boss, bool) and boss not in bosses:
            bosses.append(boss)
    rule["bosses"] = bosses
    return rule


def _battle_rule(given: Any, base: dict[str, Any], raids: tuple[str, ...] = SUPER_RAIDS) -> dict[str, Any]:
    given = given if isinstance(given, dict) else {}
    rule = dict(base)
    raid = given.get("superRaid")
    if raid == "max":  # saved before 2026-12-18: the highest multiplier offered
        raid = raids[-1]
    elif raid == "x3" and raid not in raids:
        raid = "x2"
    if raid in raids:
        rule["superRaid"] = raid
    retries = given.get("retries")
    rule["retries"] = UNLIMITED if retries == UNLIMITED and not isinstance(retries, bool) \
        else _bounded(retries, RETRIES, base["retries"])
    if "enabled" in base:
        rule["enabled"] = given.get("enabled") is not False
    if "allKeys" in base:
        rule["allKeys"] = given.get("allKeys") is not False
    difficulty = "hard" if given.get("difficulty") == "auto" else given.get("difficulty")  # auto: before 2026-12-18
    if "difficulty" in base and difficulty in DIFFICULTIES:
        rule["difficulty"] = difficulty
    return rule


def quest_on(rules: dict[str, Any], prototype_id: Any) -> bool:
    """Whether the daily run takes this quest over (yes unless its box was unticked)."""
    return (rules.get("quests") or {}).get(str(prototype_id)) is not False


def _bounded(value: Any, bounds: tuple[int, int], fallback: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        return fallback
    return min(bounds[1], max(bounds[0], value))


def _order(value: Any) -> list[dict[str, Any]]:
    """Every criterion exactly once: the given ones in their order, then the missing ones (on)."""
    result: list[dict[str, Any]] = []
    for item in value if isinstance(value, list) else []:
        key = item.get("key") if isinstance(item, dict) else None
        if key in CRITERIA and all(existing["key"] != key for existing in result):
            result.append({"key": key, "on": item.get("on") is not False})
    result += [{"key": key, "on": True} for key in CRITERIA if all(existing["key"] != key for existing in result)]
    return result


def normalize(raw: Any) -> dict[str, Any]:
    rules = defaults()
    arena = raw.get("arena") if isinstance(raw, dict) else None
    for mode in ARENA_MODES:
        given = arena.get(mode) if isinstance(arena, dict) else None
        if not isinstance(given, dict):
            continue
        base = rules["arena"][mode]
        rules["arena"][mode] = {
            "enabled": given.get("enabled") is not False,
            "order": _order(given.get("order")),
            "skipStronger": given.get("skipStronger") is not False,
            "tries": _bounded(given.get("tries"), TRIES, base["tries"]),
            "freeRefreshes": _bounded(given.get("freeRefreshes"), FREE_REFRESHES, base["freeRefreshes"]),
            "fallback": given.get("fallback") if given.get("fallback") in FALLBACKS else base["fallback"],
            # Every token of the day played, quest or not (tokens refill with time; the user, 2026-12-18).
            "allTokens": given.get("allTokens") is not False,
        }
    resources = raw.get("resources") if isinstance(raw, dict) else None
    if isinstance(resources, dict):
        summon = resources.get("summon") if isinstance(resources.get("summon"), dict) else {}
        shards = summon.get("shards") if isinstance(summon.get("shards"), list) else [1]
        kept: list[int] = []
        for value in shards:
            if value in SHARD_TYPES and not isinstance(value, bool) and value not in kept:
                kept.append(value)
        market = resources.get("market") if isinstance(resources.get("market"), dict) else {}
        mix = resources.get("mix") if isinstance(resources.get("mix"), dict) else {}
        level_up = resources.get("levelUp") if isinstance(resources.get("levelUp"), dict) else {}
        artifact = resources.get("artifact") if isinstance(resources.get("artifact"), dict) else {}
        potion = mix.get("potion")
        rules["resources"] = {
            "summon": {"enabled": summon.get("enabled") is not False, "shards": kept},
            "market": {"enabled": market.get("enabled") is not False, "mysteryFirst": market.get("mysteryFirst") is not False},
            "mix": {"enabled": mix.get("enabled") is not False,
                    "potion": potion if potion in POTIONS and not isinstance(potion, bool) else SUPERIOR_ARCANE},
            "levelUp": {"enabled": level_up.get("enabled") is not False},
            "artifact": {"enabled": artifact.get("enabled") is not False},
        }
        for kind in SIMPLE_RESOURCES:
            saved = resources.get(kind) if isinstance(resources.get(kind), dict) else {}
            rules["resources"][kind] = {"enabled": saved.get("enabled") is not False}
    if isinstance(raw, dict):
        rules["battles"] = _battle_rule(raw.get("battles"), default_battles())
        rules["factionWars"] = _battle_rule(raw.get("factionWars"), default_faction_wars(), FW_SUPER_RAIDS)
        rules["ironTwins"] = _battle_rule(raw.get("ironTwins"), default_iron_twins())
        rules["doomTower"] = _tower_rule(raw.get("doomTower"))
        rules["doomTowerClimb"] = _climb_rule(raw.get("doomTowerClimb"))
        rules["rerun"] = _rerun_rule(raw.get("rerun"))
        modes = raw.get("modes")
        if isinstance(modes, dict):
            rules["modes"] = {"forestEnergy": modes.get("forestEnergy") is not False,
                              "cityKeys": modes.get("cityKeys") is not False,
                              "cityLosses": _bounded(modes.get("cityLosses"), CITY_LOSSES, 2)}
        saved = raw.get("schema") if isinstance(raw.get("schema"), int) else 0
        if saved < 2:  # saved before 2: its retries were the old default (1)
            rules["factionWars"]["retries"] = UNLIMITED
        if saved < 3:  # saved before 3: "stop" was the default; the user's wish of 2026-12-19 is switch
            rules["doomTowerClimb"]["afterFailures"] = "switch"
    quests = raw.get("quests") if isinstance(raw, dict) else None
    if isinstance(quests, dict):
        rules["quests"] = {str(key): value for key, value in quests.items()
                           if str(key).isdigit() and isinstance(value, bool)}
    return rules


def load(path: Path) -> dict[str, Any]:
    try:
        return normalize(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return defaults()


def save(path: Path, raw: Any) -> dict[str, Any]:
    rules = normalize(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, (json.dumps(rules, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return copy.deepcopy(rules)
