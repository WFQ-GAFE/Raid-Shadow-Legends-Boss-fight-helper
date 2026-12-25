"""Pieces shared by the Chimera and Hydra strategy simulations.

* which rule a decision came from (the rule trace, or the rule a derived
  decision label extends);
* the "stuck" report: where the live takeover would stall, with the active
  hero's skills and why each of its rules did not act;
* a compact battle snapshot per decision (health, buffs/debuffs, skill
  cooldowns) for the report's turn log;
* run files, gzip-compressed since the snapshots make them large.
"""
from __future__ import annotations

import functools
import gzip
import json
import os
from pathlib import Path
from typing import Any, Callable

import chimera_controller as controller
from strategy_storage import atomic_write_bytes


def selected_rule(trace: object) -> tuple[int | None, str | None]:
    for entry in trace if isinstance(trace, list) else []:
        if isinstance(entry, dict) and entry.get("outcome") == "selected":
            index = entry.get("index")
            return (index if isinstance(index, int) else None), entry.get("name")
    return None, None


def rule_index_by_name(strategy: dict[str, Any], decided: str | None) -> int | None:
    """1-based rule whose name the decision's label extends.

    First-turn skills, trial-automation fallbacks and mythic follow-ups are
    labelled "<rule name> · <detail>" without passing through the rule trace.
    """
    if not isinstance(decided, str):
        return None
    best: tuple[int, int] | None = None
    for index, rule in enumerate(strategy.get("rules") or [], 1):
        name = rule.get("name") if isinstance(rule, dict) else None
        if isinstance(name, str) and name and (decided == name or decided.startswith(name + " · ")):
            if best is None or len(name) > best[1]:
                best = (index, len(name))
    return best[0] if best else None


def decision_rule_index(strategy: dict[str, Any], state: dict[str, Any], rule: str | None) -> int | None:
    index, name = selected_rule(state.get("_decisionTrace"))
    return index if name == rule else rule_index_by_name(strategy, rule)


def stuck_report(strategy: dict[str, Any], state: dict[str, Any], reason: str,
                 detail: str | None, **extra: Any) -> dict[str, Any]:
    """Where the live takeover would stall: what the hero had and why no rule fired."""
    battle = state.get("battle") if isinstance(state.get("battle"), dict) else {}
    reserved = {value for value in state.get("_reservedStrictSkillTypeIds") or [] if isinstance(value, int)}
    try:
        reserved.update(controller.trial_rule_skill_owners(strategy.get("rules") or [], state))
    except Exception:
        pass
    skills = []
    for skill in state.get("skills", []):
        if not isinstance(skill, dict) or not isinstance(skill.get("typeId"), int):
            continue
        skills.append({"typeId": skill["typeId"], "slot": skill.get("slot"), "ready": skill.get("ready") is True,
                       "cooldown": skill.get("cooldown"), "defaultCooldown": skill.get("defaultCooldown"),
                       "validTargets": len(skill.get("validTargetIds") or []),
                       "reserved": skill["typeId"] in reserved})
    try:
        rules = controller.no_decision_report(strategy, state)
    except Exception:
        rules = []
    return {"reason": reason, "turn": battle.get("turn"),
            "activeHeroId": state.get("activeHeroId"), "activeHeroTypeId": state.get("activeHeroTypeId"),
            "activeHeroFormIndex": state.get("activeHeroFormIndex"), "skills": skills, "rules": rules[:40],
            "detail": detail, "snapshot": battle_snapshot(state), **extra}


# The engine normally runs without the copies of the battle state it attaches to every
# result (src/offline_runtime/result_snapshots.hpp). Engine code that read one would meet
# a null reference and fail the battle: such a battle is repeated once with the engine
# left as it is.
KEEP_RESULT_SNAPSHOTS = "RSL_RESULT_SNAPSHOTS"
ENGINE_FAILURES = ("isolated_engine_failed", "probe_report_missing", "lookahead_channel_failed")


def engine_creation_flags(background: bool) -> int:
    """No console window; a background battle (a strategy simulation, not the live opening
    forecast) below normal priority, which the engine's worker process inherits."""
    import subprocess

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return flags | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if background else flags


def engine_environment(keep_result_snapshots: bool) -> dict[str, str] | None:
    """The engine process's environment: inherited, or with the result snapshots kept."""
    return {**os.environ, KEEP_RESULT_SNAPSHOTS: "1"} if keep_result_snapshots else None


def repeats_engine_failure(run: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """For a battle runner with a keep_result_snapshots keyword: after an engine failure it
    runs once more with the snapshots kept (cold, not on a prestarted engine)."""
    @functools.wraps(run)
    def runner(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = run(*args, **kwargs)
        reason = str(result.get("reason") or "")
        if (not reason.startswith(ENGINE_FAILURES) or kwargs.get("keep_result_snapshots")
                or os.environ.get(KEEP_RESULT_SNAPSHOTS) == "1"):
            return result
        again = {**kwargs, "keep_result_snapshots": True}
        if "engine" in again:
            again["engine"] = None
        repeated = run(*args, **again)
        repeated["repeatedAfter"] = reason
        return repeated
    return runner


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# The live damage counter against the simulated damage at the same decision. On real
# battles they agree to about six digits; now and then (about 1 decision in 250) the live
# counter has not caught up with the action before the decision. It is never ahead.
DAMAGE_PARITY_RATIO = 2e-4
DAMAGE_PARITY_MINIMUM = 50.0
# A regroup for the damage goal alone waits for a live turn whose damage agrees; after
# this many live turns without one the forecast is not used.
DAMAGE_CHECK_WINDOWS = 12


def damage_parity(live: Any, simulated: Any, simulated_before: Any) -> str | None:
    """"equal"; "behind" when the live counter is between the previous decision's simulated
    damage and this one's; "differs"; None when a value is missing."""
    if not _number(live) or not _number(simulated):
        return None
    margin = max(DAMAGE_PARITY_MINIMUM, DAMAGE_PARITY_RATIO * max(abs(live), abs(simulated)))
    if abs(live - simulated) <= margin:
        return "equal"
    floor = simulated_before if _number(simulated_before) else 0.0
    return "behind" if floor - margin <= live < simulated else "differs"


def decision_damage_parity(decisions: list[dict[str, Any]], turn: Any, live: Any) -> str | None:
    """damage_parity of a live turn against the simulated decisions (None when not comparable)."""
    index = next((position for position, item in enumerate(decisions) if item.get("turn") == turn), None)
    if index is None:
        return None
    before = decisions[index - 1].get("damage") if index else 0.0
    return damage_parity(live, decisions[index].get("damage"), before)


def damage_checked(decisions: list[dict[str, Any]], windows: dict[int, dict[str, Any]]) -> bool:
    """Whether some live turn showed damage and agreed with the simulation."""
    return any(_number(window.get("damage")) and window["damage"] > 0
               and decision_damage_parity(decisions, window.get("turn"), window["damage"]) == "equal"
               for window in windows.values())


# What is left of an absorbing buff (engine policy state, 1.1.3): the value now and
# the initial one. Shield and magma shield, golden armor, stone skin, life barrier.
ABSORB_FIELDS = (("shieldValue", "shieldInitial"), ("goldenArmorValue", "goldenArmorInitial"),
                 ("stoneSkinValue", "stoneSkinInitial"), ("cocoonValue", None))


def _absorb(effect: dict[str, Any]) -> dict[str, int] | None:
    """{"v": value left, "i": initial} or, for a hit counter shield, {"n": hits left, "i": initial hits}."""
    if _number(effect.get("hitShieldHits")):
        return {"n": int(effect["hitShieldHits"]),
                **({"i": int(effect["hitShieldInitial"])} if _number(effect.get("hitShieldInitial")) else {})}
    for value_key, initial_key in ABSORB_FIELDS:
        if _number(effect.get(value_key)):
            initial = effect.get(initial_key) if initial_key else None
            return {"v": round(effect[value_key]), **({"i": round(initial)} if _number(initial) else {})}
    return None


def _effects(entity: dict[str, Any]) -> list[list[Any]]:
    """[effectTypeId, turnsLeft, count(, absorb)] per effect type, stacks folded together."""
    folded: dict[int, list[Any]] = {}
    for effect in entity.get("effects") or []:
        if not isinstance(effect, dict):
            continue
        type_id = effect.get("effectTypeId")
        if not isinstance(type_id, int) or isinstance(type_id, bool) or type_id <= 0:
            continue
        turns = effect.get("turnsLeft")
        turns = turns if isinstance(turns, int) and not isinstance(turns, bool) else -1
        entry = folded.setdefault(type_id, [type_id, turns, 0])
        entry[1] = max(entry[1], turns)
        entry[2] += 1
        absorb = _absorb(effect)
        if absorb:
            if len(entry) == 3:
                entry.append({key: 0 for key in absorb})
            for key, value in absorb.items():
                entry[3][key] = entry[3].get(key, 0) + value
    return list(folded.values())


def _actor(entity: dict[str, Any], side: str) -> dict[str, Any] | None:
    identity, type_id = entity.get("id"), entity.get("typeId")
    if not isinstance(identity, int) or not isinstance(type_id, int):
        return None
    health = entity.get("healthPct")
    row: dict[str, Any] = {
        "id": identity, "t": type_id, "s": side,
        "hp": round(float(health), 1) if isinstance(health, (int, float)) and not isinstance(health, bool) else None,
        "fx": _effects(entity),
    }
    if entity.get("dead") is True:
        row["d"] = 1
    if any(len(effect) > 3 for effect in row["fx"]):
        # Max health (buffs included), to set a shield against.
        raw = ((entity.get("numericObservation") or {}).get("statsRaw") or {}).get("Health")
        try:
            row["mh"] = round(int(raw) / 2**32)
        except (TypeError, ValueError):
            pass
    form = entity.get("currentFormIndex")
    if isinstance(form, int) and form > 0:
        row["f"] = form
    if side == "a":
        cooldowns = [[skill["typeId"], skill.get("cooldown") if isinstance(skill.get("cooldown"), int) else -1]
                     for skill in entity.get("skills") or []
                     if isinstance(skill, dict) and isinstance(skill.get("typeId"), int)]
        if cooldowns:
            row["cd"] = cooldowns
    devoured = entity.get("devouredHeroId")
    if isinstance(devoured, int) and devoured >= 0:
        row["dv"] = devoured
    if entity.get("isHydraNeck") is True or entity.get("headState") == "exposed_neck":
        row["neck"] = 1
    return row


def battle_snapshot(state: dict[str, Any]) -> dict[str, Any]:
    """Health, buffs/debuffs and skill cooldowns of every actor at one decision."""
    actors = []
    for key, side in (("heroes", "a"), ("bosses", "e")):
        for entity in state.get(key) or []:
            if isinstance(entity, dict):
                row = _actor(entity, side)
                if row is not None:
                    actors.append(row)
    return {"actors": actors}


# Battle stats in the agent's numericObservation order = the team view's StatKindId 1..8.
STAT_NAMES = ("Health", "Attack", "Defence", "Speed", "Resistance", "Accuracy", "CriticalChance", "CriticalDamage")


def opening_stats(state: dict[str, Any]) -> dict[str, list[float | None]]:
    """Each hero's battle stats at a decision (every bonus included), by hero type id."""
    result: dict[str, list[float | None]] = {}
    for hero in state.get("heroes") or []:
        if not isinstance(hero, dict) or not isinstance(hero.get("typeId"), int):
            continue
        observation = hero.get("numericObservation") if isinstance(hero.get("numericObservation"), dict) else {}
        raw = observation.get("statsRaw") if isinstance(observation.get("statsRaw"), dict) else {}
        values: list[float | None] = []
        for name in STAT_NAMES:
            try:
                values.append(round(int(raw[name]) / 2**32, 4))
            except (KeyError, TypeError, ValueError):
                values.append(None)
        if any(value is not None for value in values):
            result[str(hero["typeId"])] = values
    return result


USE_TRIGGERS = frozenset({"input", "team", "counter", "provoke", "activate", "effect", "passive", "other"})


def action_uses(raw: Any) -> list[dict[str, Any]]:
    """What one engine command set off (src/offline_runtime/command_breakdown.hpp), for the action log.

    Each skill use (the command's own, ally attacks, counterattacks, provoked
    attacks, activated skills, damaging passives) with the damage its user dealt
    to the other team; "other" is damage no skill use accounts for (damage over
    time, effects placed earlier), per dealer. Runs from before 1.1.1 have none.
    """
    uses = []
    for entry in raw if isinstance(raw, list) else ():
        # A sixth item (1.1.3 engine): the actors the use's damage hit (a skill may
        # pick its own target, like the Head of Mischief's steal); a seventh (1.1.6
        # engine): its damage to each of them, in the same order.
        if not isinstance(entry, list) or len(entry) not in (5, 6, 7):
            continue
        actor_id, skill_type_id, target_id, trigger, damage = entry[:5]
        if trigger not in USE_TRIGGERS or not isinstance(actor_id, int) or not isinstance(damage, (int, float)):
            continue
        use = {"actorId": actor_id, "skillTypeId": skill_type_id if isinstance(skill_type_id, int) else 0,
               "targetId": target_id if isinstance(target_id, int) else -1, "trigger": trigger,
               "damage": round(float(damage))}
        hits = entry[5] if len(entry) >= 6 and isinstance(entry[5], list) else []
        if hits and all(isinstance(hit, int) and not isinstance(hit, bool) for hit in hits):
            use["hits"] = hits
            amounts = entry[6] if len(entry) == 7 and isinstance(entry[6], list) else []
            if len(amounts) == len(hits) and all(isinstance(amount, (int, float)) and not isinstance(amount, bool)
                                                 for amount in amounts):
                use["hitDamage"] = [round(float(amount)) for amount in amounts]
        uses.append(use)
    return uses


def effects_snapshot(raw: Any, actors: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    """The state before a boss command (1.1.6 engine) in battle_snapshot's shape, for the log and the trial checks.

    [[actorId, healthPercent, [[effectTypeId, turnsLeft], ...]], ...] from command_breakdown.hpp
    (living actors only); `actors` gives each one's type and side (the engine's actor list).
    """
    if not isinstance(raw, list) or not raw:
        return None
    rows = []
    for entry in raw:
        if not isinstance(entry, list) or len(entry) != 3 or not isinstance(entry[0], int) or not isinstance(entry[2], list):
            continue
        actor = actors.get(entry[0])
        if not isinstance(actor, dict) or not isinstance(actor.get("heroTypeId"), int):
            continue
        folded: dict[int, list[Any]] = {}
        for effect in entry[2]:
            if isinstance(effect, list) and len(effect) == 2 and isinstance(effect[0], int) and effect[0] > 0:
                turns = effect[1] if isinstance(effect[1], int) and not isinstance(effect[1], bool) else -1
                item = folded.setdefault(effect[0], [effect[0], turns, 0])
                item[1] = max(item[1], turns)
                item[2] += 1
        health = entry[1]
        rows.append({"id": entry[0], "t": actor["heroTypeId"], "s": "a" if actor.get("player") else "e",
                     "hp": round(float(health), 1) if isinstance(health, (int, float)) and not isinstance(health, bool) else None,
                     "fx": list(folded.values())})
    return {"actors": rows} if rows else None


def action_health(raw: Any) -> list[dict[str, Any]]:
    """Whose health one engine command changed, in HP (1.1.6 engine; none before).

    [[actorId, before, after, max], ...] from command_breakdown.hpp: what a hit
    really took once shields, Unkillable and the like had their say, and heals.
    """
    changes = []
    for entry in raw if isinstance(raw, list) else ():
        if not isinstance(entry, list) or len(entry) != 4 or not isinstance(entry[0], int) or isinstance(entry[0], bool) \
                or not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in entry[1:]):
            continue
        actor_id, before, after, maximum = entry
        changes.append({"actorId": actor_id, "before": round(float(before)), "after": round(float(after)),
                        "max": round(float(maximum))})
    return changes


MISS_FIELDS = ("heroTypeId", "skillTypeId", "target", "position", "reach")


def target_misses(decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per rule: the decisions where its skill was ready but its target could not be chosen, with one example."""
    by_rule: dict[Any, dict[str, Any]] = {}
    for decision in decisions:
        seen: set[Any] = set()
        for miss in decision.get("targetMisses") or []:
            key = miss.get("ruleIndex") or miss.get("rule")
            if key in seen:
                continue
            seen.add(key)
            entry = by_rule.setdefault(key, {"ruleIndex": miss.get("ruleIndex"), "rule": miss.get("rule"), "count": 0,
                                             **{name: miss[name] for name in MISS_FIELDS if name in miss}})
            entry["count"] += 1
    return list(by_rule.values())


def attach_target_misses(rules: list[dict[str, Any]], summaries: list[dict[str, Any]]) -> None:
    """Each rule's target misses across runs: per run on average, how many runs, and an example."""
    count = max(len(summaries), 1)
    totals: dict[int, dict[str, Any]] = {}
    for summary in summaries:
        for miss in summary.get("targetMisses") or []:
            if not isinstance(miss.get("ruleIndex"), int):
                continue
            entry = totals.setdefault(miss["ruleIndex"], {"total": 0, "runs": 0, "example": miss})
            entry["total"] += miss.get("count", 0)
            entry["runs"] += 1
    for rule in rules:
        entry = totals.get(rule.get("ruleIndex"))
        if entry:
            rule["targetMisses"] = round(entry["total"] / count, 2)
            rule["targetMissRuns"] = entry["runs"]
            rule["targetMiss"] = {name: entry["example"][name] for name in MISS_FIELDS if name in entry["example"]}


def run_path(folder: Path, index: int) -> Path:
    return folder / f"run-{int(index):02d}.json.gz"


def write_run(folder: Path, index: int, result: dict[str, Any]) -> None:
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    atomic_write_bytes(run_path(folder, index), gzip.compress(payload, compresslevel=6))


def read_run(folder: Path, index: int) -> dict[str, Any] | None:
    """A run file, compressed (1.1.1) or plain JSON (earlier reports)."""
    try:
        compressed = run_path(folder, index)
        if compressed.is_file():
            value = json.loads(gzip.decompress(compressed.read_bytes()).decode("utf-8"))
        else:
            value = json.loads((folder / f"run-{int(index):02d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, EOFError):
        return None
    return value if isinstance(value, dict) else None
