"""Simulate a captured Chimera battle with the player's current strategy.

The isolated original engine (raid_offline_probe.exe chimera-forecast) plays
the battle that the controller captured at a Chimera opening: same team, gear
and Chimera, either with the captured seed (that exact battle) or with other
seeds (the same team facing different luck). Every player turn is decided by
the unchanged controller strategy code on a decision state built from the
engine. The rules are followed strictly: a turn where they produce no legal
action (the live takeover would stall there) ends that run and is recorded
as "stuck" with the hero, its skills and every rule checked. Nothing here
opens the game or sends a command to it.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable

import chimera_controller as controller
from engine_prestart import PrestartedEngine, popen_with
from simulation_common import (battle_snapshot, decision_rule_index, engine_creation_flags, engine_environment, opening_stats,
                               repeats_engine_failure, rule_index_by_name, stuck_report, target_misses)


SCHEMA = 1
MAX_REQUEST_BYTES = 4 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 330.0
FIXED_ONE = 4294967296.0
# One engine action row (see src/offline_runtime/chimera_forecast.hpp).
ACTION_FIELDS = ("turn", "bossTurns", "form", "actorId", "actorTypeId", "source", "skillTypeId",
                 "targetId", "damage", "trials", "deaths", "autoReason", "rng", "uses", "health", "effects")
FORM_INTERVAL = 5
# Decisions for the same actor on the same battle turn before a run counts as
# not progressing (e.g. rules switching a mythic form back and forth).
MAX_SAME_TURN_DECISIONS = 6


# The reason the engine reports when a forecast was ended once its regroup was certain.
EARLY_STOP_REASON = "forecast_decided"


class SimulationError(RuntimeError):
    """A stable reason why a simulation could not produce a result."""


def _integer(value: object, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


# Kept for callers of the earlier name.
_rule_index_by_name = rule_index_by_name


class ChimeraOfflinePolicySession:
    """Runs the live controller's per-turn steps on offline decision states.

    Mirrors process_state: team slots, capability learning, the trial planner
    runtime, the form first-turn marker, a pending mythic follow-up, then the
    list rules; after each command the post-turn bookkeeping on the next state.
    """

    def __init__(self, strategy: dict[str, Any], *,
                 capability_memory: controller.SkillCapabilityMemory | None = None,
                 static_state: dict[str, Any] | None = None,
                 team_selection: dict[str, Any] | None = None,
                 start_selection: dict[str, Any] | None = None,
                 owns_states: bool = False):
        if not isinstance(strategy, dict):
            raise ValueError("A Chimera strategy snapshot is required")
        controller.require_list_execution(strategy)
        self.strategy = copy.deepcopy(strategy)
        self.capability_memory = capability_memory or controller.SkillCapabilityMemory()
        self.static_state = copy.deepcopy(static_state or {})
        self.team_selection = copy.deepcopy(team_selection) if team_selection else None
        self.start_selection = copy.deepcopy(start_selection) if start_selection else None
        # A runner hands over each state it parsed: the session then works on it in
        # place and shares the static data (read-only) instead of copying both at
        # every decision.
        self.owns_states = owns_states
        self.runtime_state: dict[str, Any] = {}
        self.previous: tuple[dict[str, Any], controller.Decision] | None = None
        self.objective_events: list[dict[str, Any]] = []
        self._objective_seen: set[str] = set()
        self._turn_marker: tuple[Any, Any] | None = None
        self._same_turn_decisions = 0
        # Set by run_simulation: (actor, skill type, target) -> what a copy of the
        # battle shows ("again", "boss", "end", "unknown"); see wait_for_last_turn.
        self.lookahead: Callable[[int, int, int], str] | None = None

    def shadow(self) -> "ChimeraOfflinePolicySession":
        """A throwaway twin for the decisions on a copy of the battle: same rules
        and static data, its own learning and runtime state, no lookahead."""
        twin = copy.copy(self)
        twin.capability_memory = copy.deepcopy(self.capability_memory)
        twin.runtime_state = copy.deepcopy(self.runtime_state)
        twin.previous = None
        twin.objective_events = []
        twin._objective_seen = set(self._objective_seen)
        twin._turn_marker = None
        twin._same_turn_decisions = 0
        twin.lookahead = None
        return twin

    def _prepare(self, supplied: dict[str, Any]) -> dict[str, Any]:
        if self.owns_states:
            state = supplied
            for key, value in self.static_state.items():
                state.setdefault(key, value)
            if self.start_selection is not None:
                state.setdefault("chimeraStartSelection", dict(self.start_selection))
            return state
        state = copy.deepcopy(supplied)
        for key, value in self.static_state.items():
            state.setdefault(key, copy.deepcopy(value))
        if self.start_selection is not None:
            state.setdefault("chimeraStartSelection", copy.deepcopy(self.start_selection))
        return state

    def _after_previous_command(self, advanced: dict[str, Any]) -> None:
        """Bookkeeping process_state does once the submitted turn has advanced."""
        if self.previous is None:
            return
        before, decision = self.previous
        self.previous = None
        skill_type_id = decision.skill.get("typeId")
        if isinstance(decision.trial_id, int) and decision.trial_id > 0:
            before_trial = controller.trial_status_by_id(before).get(decision.trial_id, {})
            after_trial = controller.trial_status_by_id(advanced).get(decision.trial_id, {})
            before_current, _ = controller.trial_progress_values(before_trial)
            after_current, _ = controller.trial_progress_values(after_trial)
            progressed = bool(before_current is not None and after_current is not None
                              and after_current > before_current) or bool(
                before_trial.get("completed") is not True and after_trial.get("completed") is True)
            if progressed and isinstance(skill_type_id, int):
                controller.remember_trial_contributor(self.runtime_state, decision.trial_id, skill_type_id)
        self.capability_memory.observe_state(advanced)
        if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool):
            self.capability_memory.observe_action_damage(skill_type_id, before, advanced,
                                                         trial_id=decision.trial_id)

    def _record_objectives(self, state: dict[str, Any]) -> None:
        """Moments where the live controller would regroup instead of playing on."""
        chimera = state.get("chimera") if isinstance(state.get("chimera"), dict) else {}
        boss_turn = chimera.get("turnCount")
        report = controller.evaluate_objectives(self.strategy, state)
        if report.mandatory_impossible and "impossible" not in self._objective_seen:
            self._objective_seen.add("impossible")
            self.objective_events.append({"event": "mandatory_trials_impossible", "bossTurn": boss_turn,
                                          "trialIds": list(report.impossible_trial_ids)})

    def mandatory_trials_impossible(self, state: dict[str, Any]) -> bool:
        """Whether a required trial is past its last window in this state (recorded like decide does)."""
        if not isinstance(state, dict) or state.get("bossMode") != "chimera":
            return False
        previous_mode = controller.ACTIVE_BOSS_MODE
        try:
            controller.ACTIVE_BOSS_MODE = "chimera"
            self._record_objectives(state)
        except Exception:
            return False
        finally:
            controller.ACTIVE_BOSS_MODE = previous_mode
        return "impossible" in self._objective_seen

    def _stuck(self, state: dict[str, Any], reason: str, detail: str | None) -> dict[str, Any]:
        """Where the live takeover would stall: what the hero had and why no rule fired."""
        chimera = state.get("chimera") if isinstance(state.get("chimera"), dict) else {}
        return {"status": "stuck", "reason": reason, "detail": detail, "stuck": stuck_report(
            self.strategy, state, reason, detail, bossTurns=chimera.get("turnCount"),
            form=controller.canonical_chimera_form(chimera.get("currentForm")))}

    def decide(self, supplied: object) -> dict[str, Any]:
        if not isinstance(supplied, dict) or supplied.get("bossMode") != "chimera":
            return {"status": "unknown", "reason": "not_a_chimera_decision_state"}
        state = self._prepare(supplied)
        battle = state.get("battle") if isinstance(state.get("battle"), dict) else {}
        marker = (battle.get("turn"), state.get("activeHeroId"))
        self._same_turn_decisions = self._same_turn_decisions + 1 if marker == self._turn_marker else 1
        self._turn_marker = marker
        if self._same_turn_decisions > MAX_SAME_TURN_DECISIONS:
            return self._stuck(state, "no_progress",
                               f"{MAX_SAME_TURN_DECISIONS} decisions on turn {marker[0]} without the battle advancing")
        previous_mode = controller.ACTIVE_BOSS_MODE
        try:
            controller.ACTIVE_BOSS_MODE = "chimera"
            self._after_previous_command(state)
            if self.team_selection is not None:
                controller.annotate_team_positions(state, {"screen": "battle", "battle": self.team_selection})
            self.capability_memory.observe_state(state)
            self._record_objectives(state)
            controller.refresh_trial_planner_runtime(self.runtime_state, state)
            controller.annotate_chimera_form_first_turn(state, self.runtime_state)
            state["_decisionTrace"] = []
            state["_decisionTraceLite"] = True
            state["_reservedStrictSkillTypeIds"] = []
            state["_targetMisses"] = []
            if self.lookahead is not None:
                ask, actor = self.lookahead, state.get("activeHeroId")
                state["_lastTurnOracle"] = lambda alternative, decision: ask(
                    actor, alternative.skill.get("typeId"), alternative.target_id)
            decision = controller.pending_mythic_followup_decision(self.runtime_state, state)
            if decision is None:
                decision = controller.evaluate(self.strategy, state, self.capability_memory, self.runtime_state)
            diagnostic = None if decision is not None else controller.no_decision_diagnostic(self.strategy, state)
        except Exception as error:
            return {"status": "unknown", "reason": f"policy_evaluation_failed:{type(error).__name__}",
                    "detail": str(error)[:300]}
        finally:
            controller.ACTIVE_BOSS_MODE = previous_mode
        if decision is None:
            return self._stuck(state, "no_matching_rule", diagnostic)
        skill = decision.skill if isinstance(decision.skill, dict) else {}
        matching = [item for item in state.get("skills", [])
                    if item.get("skillId") == skill.get("skillId") and item.get("typeId") == skill.get("typeId")]
        if (len(matching) != 1 or matching[0].get("ready") is not True
                or not _integer(decision.target_id)
                or decision.target_id not in matching[0].get("validTargetIds", [])):
            stuck = self._stuck(state, "rule_command_not_legal",
                                f"{decision.rule}: skill {skill.get('typeId')} target {decision.target_id}")
            stuck["stuck"]["rule"] = decision.rule
            return stuck
        if (isinstance(decision.mythic_followup_action, dict) and isinstance(decision.mythic_followup_rule, str)
                and decision.mythic_followup_form_index in {0, 1}):
            self.runtime_state["mythicSkillFollowup"] = {
                "activeHeroId": state.get("activeHeroId"), "formIndex": decision.mythic_followup_form_index,
                "rule": decision.mythic_followup_rule, "action": decision.mythic_followup_action}
        elif decision.consumes_mythic_followup:
            self.runtime_state.pop("mythicSkillFollowup", None)
        if decision.capability_probe and isinstance(skill.get("typeId"), int):
            self.capability_memory.mark_probed(skill["typeId"])
        self.previous = (state, decision)
        released = any(isinstance(entry, dict) and entry.get("outcome") == "reservation_released"
                       for entry in state.get("_decisionTrace") or [])
        misses = state.get("_targetMisses") or []
        checks = [{key: entry.get(key) for key in ("rule", "alternative", "result")}
                  for entry in state.get("_decisionTrace") or []
                  if isinstance(entry, dict) and entry.get("outcome") == "last_turn_check"]
        return {"status": "command", "actorId": state["activeHeroId"], "skillTypeId": skill["typeId"],
                "skillSlot": skill.get("slot"), "targetId": decision.target_id, "rule": decision.rule,
                "ruleIndex": decision_rule_index(self.strategy, state, decision.rule),
                "trialId": decision.trial_id, **({"reservationReleased": True} if released else {}),
                **({"targetMisses": misses} if misses else {}),
                **({"waitedRule": decision.waited_rule} if decision.waited_rule else {}),
                **({"lastTurnChecks": checks} if checks else {})}


def _reply_line(decision: dict[str, Any], sequence: int) -> str:
    if decision["status"] == "command":
        return f"command\t{sequence}\t{decision['actorId']}\t{decision['skillTypeId']}\t{decision['targetId']}\n"
    return f"stop\t{sequence}\t{str(decision.get('reason') or 'unknown').split(':')[0]}\n"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@repeats_engine_failure
def run_simulation(probe: Path, packed_input: Path, strategy: dict[str, Any], *,
                   seed: int | None = None,
                   capability_memory: controller.SkillCapabilityMemory | None = None,
                   static_state: dict[str, Any] | None = None,
                   team_selection: dict[str, Any] | None = None,
                   start_selection: dict[str, Any] | None = None,
                   timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                   cancel: threading.Event | None = None,
                   on_progress: Callable[[dict[str, Any]], None] | None = None,
                   engine: PrestartedEngine | None = None,
                   stop_when_decided: bool = False,
                   keep_result_snapshots: bool = False,
                   background: bool = False) -> dict[str, Any]:
    """One isolated original-engine Chimera battle driven by the strategy.
    ``engine``: one started ahead for this battle (engine_prestart), used when it fits.
    ``stop_when_decided`` (the live opening forecast): end the battle once a required trial
    is past its last window; the run's status is then "decided".
    ``background``: one of several run beside a game in play (below normal priority)."""
    started = time.monotonic()
    result: dict[str, Any] = {"schema": SCHEMA, "type": "chimera_strategy_simulation", "status": "unknown",
                              "reason": None, "requestedSeed": seed, "decisions": []}
    for name in ("battle-setup.msgpack", "battle-settings.msgpack"):
        if not (packed_input / name).is_file():
            result["reason"] = f"input_missing:{name}"
            return result
    result["inputs"] = {"battleSetupSha256": _sha256(packed_input / "battle-setup.msgpack"),
                        "strategySha256": hashlib.sha256(json.dumps(
                            strategy, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()}
    try:
        session = ChimeraOfflinePolicySession(
            strategy, capability_memory=copy.deepcopy(capability_memory) if capability_memory else None,
            static_state=static_state, team_selection=team_selection, start_selection=start_selection,
            owns_states=True)
    except ValueError as error:
        result["reason"] = str(error)
        return result
    parameter = "captured" if seed is None else str(int(seed))
    process, engine = popen_with(engine, probe, "chimera-forecast", parameter, packed_input, lambda: subprocess.Popen(
        [str(probe), "chimera-forecast", str(packed_input), parameter],
        cwd=str(probe.parent), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=engine_creation_flags(background), env=engine_environment(keep_result_snapshots)))
    result["prestarted"] = engine is not None
    stderr_chunks: list[bytes] = []
    drain = threading.Thread(target=lambda: stderr_chunks.append(process.stderr.read()), daemon=True)
    drain.start()
    timed_out = threading.Event()

    def expire() -> None:
        timed_out.set()
        process.kill()

    current = {"sequence": 0}
    lookahead_stats: dict[str, Any] = {"probes": 0, "nestedDecisions": 0, "seconds": 0.0, "results": {}}

    def lookahead(actor_id: int, skill_type_id: int, target_id: int) -> str:
        """Asks the engine to play this action on a copy of the battle; answers the
        copy's other heroes with a throwaway twin of the policy."""
        assert process.stdout is not None and process.stdin is not None
        probe_started = time.monotonic()
        sequence = current["sequence"]
        process.stdin.write(f"probe\t{sequence}\t{actor_id}\t{skill_type_id}\t{target_id}\n".encode("utf-8"))
        process.stdin.flush()
        twin: ChimeraOfflinePolicySession | None = None
        while True:
            line = process.stdout.readline(MAX_REQUEST_BYTES + 1)
            if not line or len(line) > MAX_REQUEST_BYTES:
                raise SimulationError("lookahead_channel_failed")
            message = json.loads(line)
            if not isinstance(message, dict):
                raise SimulationError("unexpected_lookahead_output")
            if message.get("type") == "probe_result" and message.get("sequence") == sequence:
                outcome = str(message.get("result") or "unknown")
                lookahead_stats["probes"] += 1
                lookahead_stats["seconds"] += time.monotonic() - probe_started
                lookahead_stats["results"][outcome] = lookahead_stats["results"].get(outcome, 0) + 1
                return outcome
            nested, nested_state = message.get("sequence"), message.get("state")
            if (message.get("type") != "decision_request" or message.get("lookahead") is not True
                    or type(nested) is not int or not isinstance(nested_state, dict)):
                raise SimulationError("unexpected_lookahead_output")
            twin = twin or session.shadow()
            lookahead_stats["nestedDecisions"] += 1
            process.stdin.write(_reply_line(twin.decide(nested_state), nested).encode("utf-8"))
            process.stdin.flush()

    session.lookahead = lookahead
    result["lookahead"] = lookahead_stats
    watchdog = threading.Timer(timeout_seconds, expire)
    watchdog.daemon = True
    watchdog.start()
    wrapper: dict[str, Any] | None = None
    decisions: list[dict[str, Any]] = result["decisions"]
    decided_early = False
    try:
        assert process.stdout is not None and process.stdin is not None
        while True:
            line = process.stdout.readline(MAX_REQUEST_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_REQUEST_BYTES:
                raise SimulationError("decision_request_exceeds_bound")
            if line.startswith(b'{"childExitCode"'):
                wrapper = json.loads(line + process.stdout.read(64 * 1024 * 1024))
                break
            message = json.loads(line)
            if not isinstance(message, dict) or message.get("type") != "decision_request":
                raise SimulationError("unexpected_probe_output")
            sequence, state = message.get("sequence"), message.get("state")
            if type(sequence) is not int or not isinstance(state, dict):
                raise SimulationError("decision_request_invalid")
            if cancel is not None and cancel.is_set():
                raise SimulationError("simulation_cancelled")
            current["sequence"] = sequence
            if stop_when_decided and session.mandatory_trials_impossible(state):
                decided_early = True
                process.stdin.write(f"stop\t{sequence}\t{EARLY_STOP_REASON}\n".encode("utf-8"))
                process.stdin.flush()
                continue
            decision = session.decide(state)
            if "openingStats" not in result:
                result["openingStats"] = opening_stats(state)
            battle = state.get("battle", {})
            chimera = state.get("chimera", {})
            decisions.append({
                "sequence": sequence, "turn": battle.get("turn"), "playerTurnCount": battle.get("playerTurnCount"),
                "bossTurns": chimera.get("turnCount"), "form": chimera.get("currentFormIndex"),
                "activeHeroId": state.get("activeHeroId"), "activeHeroTypeId": state.get("activeHeroTypeId"),
                "heroTurnCount": state.get("activeHeroTurnCount"), "damage": battle.get("currentDamage"), "snapshot": battle_snapshot(state), **decision})
            if on_progress is not None and len(decisions) % 10 == 1:
                on_progress({"decisions": len(decisions), "bossTurns": chimera.get("turnCount")})
            process.stdin.write(_reply_line(decision, sequence).encode("utf-8"))
            process.stdin.flush()
    except Exception as error:  # A failed simulation is reported, never raised to the caller.
        process.kill()
        result["reason"] = (str(error) if isinstance(error, SimulationError)
                            else f"simulation_channel_failed:{type(error).__name__}")
    finally:
        watchdog.cancel()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        drain.join(timeout=5)
        if engine is not None:
            engine.finished()
    result["elapsedSeconds"] = round(time.monotonic() - started, 3)
    result["objectiveEvents"] = session.objective_events
    if timed_out.is_set():
        result["reason"] = "simulation_timeout"
        return result
    if result["reason"]:
        return result
    if wrapper is None:
        tail = b"".join(stderr_chunks)[-400:].decode("utf-8", "replace").strip()
        result["reason"] = "probe_report_missing" + (f":{tail}" if tail else "")
        return result
    observation = wrapper.get("observation")
    if (wrapper.get("childExitCode") != 0 or wrapper.get("timedOut") is not False
            or wrapper.get("nativeFault") is not None or not isinstance(observation, dict)
            or observation.get("appContainer") is not True
            or observation.get("phase") != "policy_forecast_executed"):
        result["reason"] = "isolated_engine_failed"
        result["engineFailure"] = {"childExitCode": wrapper.get("childExitCode"),
                                   "stage": (observation or {}).get("stage") if isinstance(observation, dict) else None,
                                   "error": (observation or {}).get("error") if isinstance(observation, dict) else None,
                                   "nativeFault": wrapper.get("nativeFault")}
        return result
    engine = {key: value for key, value in observation.items()
              if key not in ("schema", "pid", "appContainer", "capabilityCount", "parentMemoryAccessDenied", "phase")}
    engine["actions"] = [dict(zip(ACTION_FIELDS, row)) for row in engine.get("actions", [])]
    result["engine"] = engine
    result["status"] = "complete" if engine.get("stopReason") == "battle_finished" else "partial"
    if engine.get("stopReason") != "battle_finished":
        result["reason"] = engine.get("stopReason")
    last = decisions[-1] if decisions else None
    if decided_early and engine.get("stopReason") == "policy_stopped":
        # Ended once the regroup was certain: played far enough, not stuck or broken.
        result["status"], result["reason"], result["decidedEarly"] = "decided", None, True
    elif engine.get("stopReason") == "policy_stopped" and isinstance(last, dict) and last.get("status") == "stuck":
        result["status"] = "stuck"
        result["reason"] = last.get("reason")
        result["stuck"] = last.get("stuck")
    elif engine.get("stopReason") == "policy_command_rejected" and isinstance(last, dict):
        # The rule's command passed the state's legality data but the original
        # engine refused it: the live game would refuse it the same way.
        result["status"] = "stuck"
        result["reason"] = "engine_rejected_command"
        result["stuck"] = {"reason": "engine_rejected_command", "turn": last.get("turn"),
                           "bossTurns": last.get("bossTurns"), "activeHeroId": last.get("activeHeroId"),
                           "activeHeroTypeId": last.get("activeHeroTypeId"), "rule": last.get("rule"),
                           "ruleIndex": last.get("ruleIndex"), "skillTypeId": last.get("skillTypeId"),
                           "targetId": last.get("targetId"), "detail": engine.get("policyStop"),
                           "skills": [], "rules": []}
    return result


def form_window(boss_turns: int) -> int:
    """0-based five-Boss-turn window a player action belongs to (turns 1-5 → 0)."""
    return max(int(boss_turns) - 1, 0) // FORM_INTERVAL


def action_window(action: dict[str, Any]) -> int:
    """The Chimera's own action starts its next turn (and possibly a new form)."""
    boss_turns = int(action.get("bossTurns") or 0)
    return form_window(boss_turns + 1 if action.get("source") == "enemy" else boss_turns)


def summarize_run(result: dict[str, Any], strategy: dict[str, Any]) -> dict[str, Any]:
    """Compact per-run facts the report shows and aggregates."""
    engine = result.get("engine") or {}
    actions = engine.get("actions") or []
    decisions = result.get("decisions") or []
    objectives = strategy.get("objectives") if isinstance(strategy.get("objectives"), dict) else {}
    mandatory = [int(item) for item in controller.configured_trial_ids(
        objectives.get("mandatoryTrials", objectives.get("mandatoryTrialIds", [])))]
    trials = {trial["id"]: trial for trial in engine.get("trials", []) if isinstance(trial, dict)}
    best_ratio: dict[int, float] = {}
    progress_by_window: dict[int, dict[int, float]] = {}
    for action in actions:
        window = action_window(action)
        for trial_id, before, after, _, _, started, completed in action.get("trials") or []:
            target = trials.get(trial_id, {}).get("targetRaw") or 0
            ratio = 1.0 if completed else (after / target if target else 0.0)
            best_ratio[trial_id] = max(best_ratio.get(trial_id, 0.0), ratio)
            if ratio <= 0:
                continue  # Started or counter-only changes carry no progress.
            window_values = progress_by_window.setdefault(window, {})
            window_values[trial_id] = max(window_values.get(trial_id, 0.0), ratio)
    completed = {trial_id: trial.get("selfTurnWhichCompleted")
                 for trial_id, trial in trials.items() if trial.get("completed")}
    # Rule statistics: each decision request produced exactly one player
    # action, in order; attribute that action's damage and trial gains.
    player_actions = [action for action in actions if action.get("source") != "enemy"]
    rules: dict[str, dict[str, Any]] = {}
    for decision_index, (action, decision) in enumerate(zip(player_actions, decisions)):
        action["decisionIndex"] = decision_index
        key = str(decision.get("ruleIndex")) if decision.get("ruleIndex") is not None else f"name:{decision.get('rule')}"
        entry = rules.setdefault(key, {"ruleIndex": decision.get("ruleIndex"), "rule": decision.get("rule"),
                                       "uses": 0, "damage": 0.0, "trialGains": {}, "skills": {}, "heroes": {}})
        entry["uses"] += 1
        entry["damage"] += float(action.get("damage") or 0)
        entry["skills"][str(action.get("skillTypeId"))] = entry["skills"].get(str(action.get("skillTypeId")), 0) + 1
        entry["heroes"][str(action.get("actorTypeId"))] = entry["heroes"].get(str(action.get("actorTypeId")), 0) + 1
        for trial_id, before, after, _, _, _, done in action.get("trials") or []:
            target = trials.get(trial_id, {}).get("targetRaw") or 0
            gain = (after - before) / target if target and after > before else 0.0
            if gain > 0 or done:
                entry["trialGains"][str(trial_id)] = round(entry["trialGains"].get(str(trial_id), 0.0) + gain, 6)
    deaths = []
    actors = {actor["actorId"]: actor for actor in engine.get("actors", []) if isinstance(actor, dict)}
    for action in actions:
        for actor_id in action.get("deaths") or []:
            if actor_id >= 0 and actors.get(actor_id, {}).get("player"):
                deaths.append({"actorId": actor_id, "heroTypeId": actors[actor_id].get("heroTypeId"),
                               "bossTurn": action.get("bossTurns"), "turn": action.get("turn")})
    return {
        "seed": engine.get("seed"), "capturedSeed": engine.get("capturedSeed"),
        "exact": not engine.get("seedOverridden", False),
        "status": result.get("status"), "reason": result.get("reason"),
        "bossTurns": engine.get("bossTurns"),
        # A run ended once its regroup was certain has no whole-battle damage.
        "damage": None if result.get("status") == "decided" else engine.get("damage"),
        # Such a run's damage up to the Boss turn it stopped (shown as such, never as the battle's).
        "damageSoFar": engine.get("damage") if result.get("status") == "decided" else None,
        "bossDamageTaken": None if result.get("status") == "decided" else engine.get("bossDamageTaken"),
        "commands": engine.get("commands"),
        "stuck": result.get("stuck"),
        "reservationReleases": sum(1 for decision in decisions if decision.get("reservationReleased")),
        "targetMisses": target_misses(decisions),
        "completedTrials": completed,
        "mandatory": [{"trialId": trial_id, "completed": trial_id in completed,
                       "completedBossTurn": completed.get(trial_id),
                       "bestRatio": round(best_ratio.get(trial_id, 0.0), 4),
                       "started": bool(trials.get(trial_id, {}).get("started"))}
                      for trial_id in mandatory],
        "progressByWindow": {str(window): {str(k): round(v, 4) for k, v in values.items()}
                             for window, values in sorted(progress_by_window.items())},
        "rules": sorted(rules.values(), key=lambda item: (item["ruleIndex"] is None, item["ruleIndex"] or 0)),
        "deaths": deaths,
        "objectiveEvents": result.get("objectiveEvents") or [],
        "elapsedSeconds": result.get("elapsedSeconds"),
    }
