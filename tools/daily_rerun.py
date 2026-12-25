"""The daily run again after a pass that something cut short (the user's wish of 2026-12-15).

A pass is the whole daily run (claims, climb, crypts, arena, resources, battles, silver keys); quests
already done are passed over by the next one. Another pass follows when a quest did not finish for a
reason that may go away with time: the game's screens did not answer or showed something else (a
network hiccup, the player or another tool using the client), energy ran out (it refills), a
background run still held the game's one background slot, or the pass itself broke off. Outcomes that
the player's rules or the account decided (lost battles past the rule's retries, no keys, a quest or
rule switched off, the player's Stop) never bring another pass.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Protocol

SOON = "soon"              # the screens, the network, another user of the client: a short wait
ENERGY = "energy"          # energy refills with time: the rule's wait
BACKGROUND = "background"  # a background run holds the slot: until it is over

SOON_SECONDS = 120         # the first wait after a cut-short pass; it doubles each pass, up to the energy wait
BACKGROUND_SECONDS = 180

ENERGY_REASONS = {"not_enough_energy"}
BACKGROUND_REASONS = {"background_busy", "background_locked"}
# Failed outcomes the rules or the account decided: another pass would change nothing, or would play
# past the rule's own limits.
FINAL = {
    "stopped", "quest_off", "rule_off", "arena_off",
    "lost_battles", "not_finished", "no_progress", "too_many_runs", "too_many_steps", "climb_failures",
    "no_keys", "no_fortress_keys", "no_gold_keys", "no_silver_keys", "odd_key_kept",
    "locked_today", "stage_not_passed", "no_team", "too_few_heroes", "storage_full", "roster_full",
    "boss_result_unknown", "boss_attempted", "boss_no_team", "boss_defeat",
    "gem_option_on", "auto_climb_on", "auto_battle_off", "boss_floor_first", "no_boss_floor",
}


def why_again(step: dict[str, Any]) -> str | None:
    """Why this outcome may finish on another pass (None: it may not)."""
    status, reason = step.get("status"), str(step.get("reason") or "")
    if step.get("step") == "crypts" and reason == "other_stage" and status in ("failed", "skipped"):
        return BACKGROUND
    if status not in ("failed", "skipped", "unavailable"):
        return None
    if reason in ENERGY_REASONS:
        return ENERGY
    if reason in BACKGROUND_REASONS:
        return BACKGROUND
    if status == "skipped" or reason in FINAL:
        return None
    return SOON


def plan(results: list[dict[str, Any]], broke_off: bool, rule: dict[str, Any],
         passes_after: int) -> tuple[str, int] | None:
    """The next pass after this one, or None: (why, seconds to wait). passes_after: the passes that
    already followed the first one."""
    if not rule.get("enabled") or passes_after >= int(rule.get("rounds") or 0):
        return None
    reasons = {why_again(step) for step in results} - {None}
    if broke_off:
        reasons.add(SOON)
    if not reasons:
        return None
    energy_wait = 60 * int(rule.get("energyMinutes") or 0)
    waits = {SOON: min(SOON_SECONDS * 2 ** passes_after, max(energy_wait, SOON_SECONDS)),
             BACKGROUND: BACKGROUND_SECONDS, ENERGY: energy_wait}
    why = max(reasons, key=lambda reason: waits[reason])
    return why, waits[why]


def open_quests(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The outcomes another pass is for (the log names them)."""
    return [step for step in results if why_again(step)]


class Stop(Protocol):
    def is_set(self) -> bool: ...
    def wait(self, timeout: float | None = None) -> bool: ...


def retry_phases(results: list[dict[str, Any]]) -> set[str]:
    """Reopen just the affected phases. Unreached phases are already pending."""
    phases = set()
    for step in open_quests(results):
        kind = step.get("step")
        if kind == "battle":
            phase = {5368000: "city", 5368001: "forest"}.get(step.get("prototypeId"), "battles")
        elif kind == "arena":
            phase = step.get("mode")
        else:
            phase = {"resource": "resources", "tower": "silver", "towerClimb": "climb",
                     "crypts": "crypts", "ironTwins": "fortress", "claim": "first"}.get(kind)
        if phase:
            phases.add(phase)
    return phases


def run(one_pass: Callable[[], list[dict[str, Any]]], rule: Callable[[], dict[str, Any]], stop: Stop,
        put: Callable[[dict[str, Any]], None], log: Callable[[str], None],
        on_error: Callable[[str | None], None] = lambda error: None,
        now: Callable[[], float] = time.time, initial_round: int = 0,
        prepare_retry: Callable[[list], None] = lambda results: None) -> int:
    """Passes until nothing cut short is left, the rule's passes are used, or the player stops (the
    Stop button also ends a wait). The run's list gets one "rerun" line: waiting (why, until when),
    running, and how the passes after the first ended. Returns the passes after the first one."""
    passes_after = initial_round
    while True:
        results: list[dict[str, Any]] = []
        broke_off = False
        try:
            results = one_pass()
            on_error(None)
        except Exception as error:  # the pass ends; the board says what was done
            if stop.is_set():
                return passes_after
            log(f"daily_run_failed {type(error).__name__}: {error}")
            broke_off = True
            on_error(str(error))
        if stop.is_set():
            return passes_after
        current = rule()
        rounds = int(current.get("rounds") or 0)
        following = plan(results, broke_off, current, passes_after)
        open_now = open_quests(results)
        if following is None:
            if passes_after:  # how the passes after the first one ended
                left = bool(open_now or broke_off)
                put({"step": "rerun", "status": "failed" if left else "done", "round": passes_after,
                     "rounds": rounds, **({"reason": "rounds_used"} if left else {})})
            return passes_after
        prepare_retry(results)
        why, seconds = following
        passes_after += 1
        at = time.strftime("%H:%M", time.localtime(now() + seconds))
        log(f"daily_rerun_wait round={passes_after} why={why} seconds={seconds} at={at} broke_off={broke_off} "
            f"open={[(step.get('step'), step.get('prototypeId'), step.get('reason')) for step in open_now]}")
        put({"step": "rerun", "status": "waiting", "round": passes_after, "rounds": rounds, "reason": why, "at": at})
        if stop.wait(seconds):
            put({"step": "rerun", "status": "skipped", "round": passes_after, "rounds": rounds, "reason": "stopped"})
            return passes_after
        put({"step": "rerun", "status": "running", "round": passes_after, "rounds": rounds})
        log(f"daily_rerun_start round={passes_after}")
