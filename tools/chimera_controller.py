from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import random
import secrets
import sys
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from damage_units import damage_text
from decision_observability import emit_telemetry, record_rule, decision_details, decision_context, devour_details, pick
from agent_ipc import AgentIpc
from lifecycle_observability import ObservedIpc
from hydra_state import hydra_head_is_devouring, hydra_devouring_head_ids, hydra_swallowed_hero_ids
from boss_modes import (
    canonical_hydra_head_type_id,
    hydra_head_defence,
    hydra_head_has_native_markers,
    hydra_head_is_exposed_neck,
    load_strategy_store,
    mode_spec,
    normalize_mode,
    strategy_for_mode,
)
from controller_pause import ControllerPauseEvent
from chimera_catalog_cache import (
    is_unresolved_skill_name,
    load_hero_catalog,
    skill_display_name,
)
from inject_probe import queue_command, queue_lifecycle_command, set_takeover
from named_mutex import NamedMutex
from ui_text import ui_text


ACTIVE_BOSS_MODE = "chimera"
FIXED_CHIMERA_FORM_INTERVAL = 5
FIXED_CHIMERA_FORM_CYCLE = (
    "Ultimate",
    "Ram",
    "Ultimate",
    "Lion",
    "Ultimate",
    "Snake",
)
CANONICAL_TRIAL_RECIPE_DIFFICULTY_ID = 5
COMMAND_ACK_TIMEOUT_SECONDS = 3.0
COMMAND_CONFIRM_TIMEOUT_SECONDS = 45.0
LIFECYCLE_START_BATTLE = 1
# 2 was a second regroup step, retired in 1.1.7 (see submit_free_regroup).
LIFECYCLE_PREPARE_FREE_REGROUP = 3
# How long the game may take from the cancel request to the team screen.
REGROUP_EXIT_SECONDS = 15.0
LIFECYCLE_REFRESH_TEAM_SELECTION = 4
LIFECYCLE_SELECT_HEROES = 5
LIFECYCLE_RESTART_HYDRA_RESULT = 6
LIFECYCLE_RESTART_CHIMERA_RESULT = 7
LIFECYCLE_START_NONCE = 0x80000001
LIFECYCLE_FREE_REGROUP_NONCE = 0x80000002
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GetTickCount64.argtypes = []
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
kernel32.WaitForSingleObject.restype = ctypes.c_uint32
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = ctypes.c_int
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
INFINITE = 0xFFFFFFFF
_PARENT_EXITED = threading.Event()
_PARENT_CLEANUP_FINISHED = threading.Event()
PROJECT_ROOT = Path(
    os.environ.get("CHIMERA_PROJECT_ROOT", Path(__file__).resolve().parent.parent)
).resolve()
RESOURCE_ROOT = Path(os.environ.get("CHIMERA_RESOURCE_ROOT", PROJECT_ROOT)).resolve()
DEFAULT_ROTATION_ARCHIVE = RESOURCE_ROOT / "data" / "chimera-rotation-catalogs.json"
DEFAULT_CAPABILITY_SEED = RESOURCE_ROOT / "data" / "chimera-skill-capabilities.json"
DEFAULT_CAPABILITY_CACHE = PROJECT_ROOT / "cache" / "chimera-skill-capabilities.json"
DEFAULT_TRIAL_RECIPES = RESOURCE_ROOT / "data" / "chimera-trial-recipes.json"
CURRENT_AGENT = (
    PROJECT_ROOT / "build" / "agent-1236" / "Release" / "RaidChimeraAgent.dll"
)
_ARCHIVED_ROTATION_OBSERVATIONS: set[tuple[Any, ...]] = set()
_INITIAL_SKILL_NAMES = {
    int(skill["typeId"]): str(skill.get("name") or "")
    for hero in load_hero_catalog({}).values()
    if isinstance(hero, dict)
    for skill in hero.get("skills", [])
    if isinstance(skill, dict)
    and isinstance(skill.get("typeId"), int)
    and not is_unresolved_skill_name(skill.get("name"))
}
_INITIAL_SKILL_DESCRIPTIONS = {
    int(skill["typeId"]): str(skill.get("description") or "")
    for hero in load_hero_catalog({}).values()
    if isinstance(hero, dict)
    for skill in hero.get("skills", [])
    if isinstance(skill, dict) and isinstance(skill.get("typeId"), int)
}


def configure_text_streams() -> None:
    """Emit controller logs as UTF-8 even inside a frozen Windows worker."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(
                    encoding="utf-8",
                    errors="backslashreplace",
                    line_buffering=True,
                    write_through=True,
                )
            except (OSError, TypeError, ValueError):
                pass
SUPPORTED_CONDITION_KEYS = frozenset(
    {
        "form",
        "activeHeroTypeId",
        "activeHeroFormIndex",
        "activeHeroIsMetamorph",
        "activeHeroIsTransformed",
        "transformationReady",
        "round",
        "turn",
        "playerTurnCount",
        "chimeraTurnCount",
        "activeHeroTurnCount",
        "targetHeadTypeId",
        "targetHeadState",
        "allianceDifficultyId",
        "chimeraStageId",
        "stageRotationIndex",
        "nextForm",
        "catalogFingerprint",
        "trialDefinitionFingerprint",
        "rewardRotationFingerprint",
        "attributeRotationFingerprint",
        "turnAtLeast",
        "turnAtMost",
        "chimeraTurnAtLeast",
        "chimeraTurnAtMost",
        "activeHeroHpPctBelow",
        "bossHpPctBelow",
        "currentDamageAtLeast",
        "currentDamageBelow",
        "hydraHeadCountAtLeast",
        "hydraHeadCountAtMost",
        "devouringHeadsAtLeast",
        "exposedNecksAtLeast",
        "targetHeadDigestionTurnsAtLeast",
        "targetHeadDigestionTurnsAtMost",
        "bossEffectSlotsAtLeast",
        "bossEffectSlotsAtMost",
        "activeHeroEffectSlotsAtLeast",
        "activeHeroEffectSlotsAtMost",
        "anyAllyEffectSlotsAtLeast",
        "allAlliesEffectSlotsAtMost",
        "deadAlliesAtLeast",
        "livingAlliesAtLeast",
        "turnsUntilFormChangeAtLeast",
        "turnsUntilFormChangeAtMost",
        "anyAllyHpPctBelow",
        "bossHasEffects",
        "bossMissingEffects",
        "activeHeroHasEffects",
        "activeHeroMissingEffects",
        "bossHasEffect",
        "bossMissingEffect",
        "activeHeroHasEffect",
        "activeHeroMissingEffect",
        "anyAllyHasEffect",
        "anyAllyMissingEffect",
        "allAlliesHaveEffect",
        "allyHasEffect",
        "allyMissingEffect",
        "effectConditions",
        "effectConditionsMode",
        "skillCooldownConditions",
        "skillCooldownConditionsMode",
        "conditionTree",
        "allyEffectSlotsAtLeast",
        "allyEffectSlotsAtMost",
        "completedTrialsAll",
        "completedTrialsAny",
        "incompleteTrialsAll",
        "startedTrialsAll",
        "startedTrialsAny",
        "activeTrialsAll",
        "activeTrialsAny",
        "eligibleTrialsAll",
        "eligibleTrialsAny",
        "lockedTrialsAny",
        "possibleTrialsAll",
        "impossibleTrialsAny",
        "trialProgressAtLeast",
        "trialProgressBelow",
    }
)


MAX_CONDITION_TREE_DEPTH = 8
MAX_CONDITION_TREE_NODES = 64


def validate_effect_condition(condition: Any, *, path: str) -> None:
    if not isinstance(condition, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    if condition.get("target") not in {
        "boss", "bossPriority", "bossAny", "bossAll", "ally"
    }:
        raise ValueError(ui_text("ctl.targetUnsupported", path=path))
    if condition.get("presence") not in {"has", "missing"}:
        raise ValueError(ui_text("ctl.presenceUnsupported", path=path))
    if not isinstance(condition.get("effect"), dict) or not condition["effect"]:
        raise ValueError(ui_text("ctl.effectRequired", path=path))
    if condition.get("target") == "ally":
        hero_type_id = condition.get("heroTypeId")
        if (
            not isinstance(hero_type_id, int)
            or isinstance(hero_type_id, bool)
            or hero_type_id <= 0
        ):
            raise ValueError(ui_text("ctl.heroTypeIdInvalid", path=path))


def validate_effect_count_condition(condition: Any, *, path: str) -> None:
    if not isinstance(condition, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    if condition.get("target") not in {"boss", "bossPriority", "bossAny", "bossAll", "ally"}:
        raise ValueError(ui_text("ctl.targetUnsupported", path=path))
    if condition.get("polarity") not in {"all", "buff", "debuff"}:
        raise ValueError(ui_text("ctl.polarityInvalid", path=path))
    lower, upper = condition.get("countAtLeast"), condition.get("countAtMost")
    if lower is None and upper is None:
        raise ValueError(ui_text("ctl.countBoundRequired", path=path))
    for key in ("countAtLeast", "countAtMost"):
        if key in condition and (not isinstance(condition[key], int) or isinstance(condition[key], bool) or condition[key] < 0):
            raise ValueError(ui_text("ctl.countNotNegative", path=path))
    if lower is not None and upper is not None and lower > upper:
        raise ValueError(ui_text("ctl.countRange", path=path))
    if condition.get("target") == "ally":
        hero_id = condition.get("heroTypeId")
        if not isinstance(hero_id, int) or isinstance(hero_id, bool) or hero_id <= 0:
            raise ValueError(ui_text("ctl.heroTypeIdInvalid", path=path))
        position = condition.get("teamPosition")
        if position is not None and (not isinstance(position, int) or isinstance(position, bool) or not 1 <= position <= 6):
            raise ValueError(ui_text("ctl.teamPositionInvalid", path=path))


def validate_skill_cooldown_condition(condition: Any, *, path: str) -> None:
    if not isinstance(condition, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    for key in ("heroTypeId", "skillTypeId"):
        value = condition.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(ui_text("ctl.keyPositive", path=path, key=key))
    lower = condition.get("turnsAtLeast")
    upper = condition.get("turnsAtMost")
    if lower is None and upper is None:
        raise ValueError(ui_text("ctl.cooldownBoundRequired", path=path))
    for key, value in (("turnsAtLeast", lower), ("turnsAtMost", upper)):
        if value is not None and (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise ValueError(ui_text("ctl.keyNotNegative", path=path, key=key))
    if isinstance(lower, int) and isinstance(upper, int) and lower > upper:
        raise ValueError(ui_text("ctl.cooldownRange", path=path))


def validate_hero_state_condition(condition: Any, *, path: str) -> None:
    if not isinstance(condition, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    hero_type_id = condition.get("heroTypeId")
    if (
        not isinstance(hero_type_id, int)
        or isinstance(hero_type_id, bool)
        or hero_type_id <= 0
    ):
        raise ValueError(ui_text("ctl.heroTypeIdInvalid", path=path))
    team_position = condition.get("teamPosition")
    if team_position is not None and (
        not isinstance(team_position, int)
        or isinstance(team_position, bool)
        or not 1 <= team_position <= 6
    ):
        raise ValueError(ui_text("ctl.teamPositionInvalid", path=path))
    if condition.get("state") not in {"alive", "dead"}:
        raise ValueError(ui_text("ctl.stateInvalid", path=path))


def validate_condition_tree(
    node: Any,
    *,
    path: str,
    depth: int = 0,
    counter: list[int] | None = None,
) -> None:
    """Validate the bounded boolean tree used by the visual condition editor."""
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > MAX_CONDITION_TREE_NODES:
        raise ValueError(
            ui_text("ctl.treeTooLarge", path=path, MAXCONDITIONTREENODES=MAX_CONDITION_TREE_NODES)
        )
    if depth > MAX_CONDITION_TREE_DEPTH:
        raise ValueError(ui_text("ctl.treeTooDeep", path=path))
    if not isinstance(node, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    node_type = node.get("type")
    negate = node.get("negate")
    if negate is not None and not isinstance(negate, bool):
        raise ValueError(ui_text("ctl.negateInvalid", path=path))
    if node_type == "group":
        if node.get("operator") not in {"all", "any"}:
            raise ValueError(ui_text("ctl.operatorInvalid", path=path))
        children = node.get("children")
        if not isinstance(children, list) or not children:
            raise ValueError(ui_text("ctl.childrenEmpty", path=path))
        for index, child in enumerate(children):
            validate_condition_tree(
                child,
                path=f"{path}.children[{index}]",
                depth=depth + 1,
                counter=counter,
            )
        return
    if node_type == "effect":
        validate_effect_condition(node, path=path)
        return
    if node_type == "effectCount":
        validate_effect_count_condition(node, path=path)
        return
    if node_type == "skillCooldown":
        validate_skill_cooldown_condition(node, path=path)
        return
    if node_type == "heroState":
        validate_hero_state_condition(node, path=path)
        return
    raise ValueError(ui_text("ctl.typeUnsupported", path=path))


def validate_condition_values(when: dict[str, Any], *, path: str) -> None:
    for mode_key, conditions_key in (
        ("effectConditionsMode", "effectConditions"),
        ("skillCooldownConditionsMode", "skillCooldownConditions"),
    ):
        mode = when.get(mode_key)
        if mode is not None and mode not in {"all", "any"}:
            raise ValueError(ui_text("ctl.modeKeyInvalid", path=path, modeKey=mode_key))
        if mode is not None and conditions_key not in when:
            raise ValueError(ui_text("ctl.modeWithoutConditions", path=path, modeKey=mode_key, conditionsKey=conditions_key))
    effect_conditions = when.get("effectConditions")
    if effect_conditions is not None:
        if not isinstance(effect_conditions, list) or not effect_conditions:
            raise ValueError(ui_text("ctl.effectConditionsEmpty", path=path))
        for index, condition in enumerate(effect_conditions):
            validate_effect_condition(
                condition, path=f"{path}.effectConditions[{index}]"
            )
    cooldown_conditions = when.get("skillCooldownConditions")
    if cooldown_conditions is not None:
        if not isinstance(cooldown_conditions, list) or not cooldown_conditions:
            raise ValueError(ui_text("ctl.cooldownConditionsEmpty", path=path))
        for index, condition in enumerate(cooldown_conditions):
            validate_skill_cooldown_condition(
                condition, path=f"{path}.skillCooldownConditions[{index}]"
            )
    condition_tree = when.get("conditionTree")
    if condition_tree is not None:
        validate_condition_tree(condition_tree, path=f"{path}.conditionTree")


def validate_default_skill_policy(policy: Any, *, path: str) -> None:
    if not isinstance(policy, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    priority_skills = policy.get("prioritySkills")
    if not isinstance(priority_skills, list):
        raise ValueError(ui_text("ctl.prioritySkillsNotArray", path=path))
    seen_skill_ids: set[int] = set()
    for index, entry in enumerate(priority_skills):
        entry_path = f"{path}.prioritySkills[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(ui_text("ctl.entryNotObject", entryPath=entry_path))
        skill_type_id = entry.get("skillTypeId")
        if (
            not isinstance(skill_type_id, int)
            or isinstance(skill_type_id, bool)
            or skill_type_id <= 0
            or skill_type_id in seen_skill_ids
        ):
            raise ValueError(ui_text("ctl.entrySkillTypeId", entryPath=entry_path))
        seen_skill_ids.add(skill_type_id)
        if entry.get("skillSlot") is not None and (
            not isinstance(entry["skillSlot"], int)
            or isinstance(entry["skillSlot"], bool)
            or entry["skillSlot"] <= 0
        ):
            raise ValueError(ui_text("ctl.entrySkillSlot", entryPath=entry_path))
        if entry.get("isTransform") is not None and not isinstance(
            entry["isTransform"], bool
        ):
            raise ValueError(ui_text("ctl.entryIsTransform", entryPath=entry_path))
        if entry.get("formIndex") not in {None, 0, 1}:
            raise ValueError(ui_text("ctl.entryFormIndex", entryPath=entry_path))
    first_turn_skill = policy.get("firstTurnSkill")
    if first_turn_skill is not None:
        first_turn_path = f"{path}.firstTurnSkill"
        if not isinstance(first_turn_skill, dict):
            raise ValueError(ui_text("ctl.firstTurnNotObject", firstTurnPath=first_turn_path))
        skill_type_id = first_turn_skill.get("skillTypeId")
        if (
            not isinstance(skill_type_id, int)
            or isinstance(skill_type_id, bool)
            or skill_type_id <= 0
        ):
            raise ValueError(ui_text("ctl.firstTurnSkillTypeId", firstTurnPath=first_turn_path))
        if first_turn_skill.get("skillSlot") is not None and (
            not isinstance(first_turn_skill["skillSlot"], int)
            or isinstance(first_turn_skill["skillSlot"], bool)
            or first_turn_skill["skillSlot"] <= 0
        ):
            raise ValueError(ui_text("ctl.firstTurnSkillSlot", firstTurnPath=first_turn_path))
        if first_turn_skill.get("isTransform") is not None and not isinstance(
            first_turn_skill["isTransform"], bool
        ):
            raise ValueError(ui_text("ctl.firstTurnIsTransform", firstTurnPath=first_turn_path))
        if first_turn_skill.get("formIndex") not in {None, 0, 1}:
            raise ValueError(ui_text("ctl.firstTurnFormIndex", firstTurnPath=first_turn_path))
    blocked = policy.get("blockedSkillTypeIds", [])
    if (
        not isinstance(blocked, list)
        or any(
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
            for value in blocked
        )
        or len(blocked) != len(set(blocked))
    ):
        raise ValueError(
            ui_text("ctl.blockedSkillsInvalid", path=path)
        )


# Rule option: fire on the hero's last action before the Boss's next turn (wait_for_last_turn).
LAST_TURN_BEFORE_BOSS = "lastTurnBeforeBoss"


def validate_strategy_node(node: Any, *, path: str = "strategyTree") -> None:
    if not isinstance(node, dict):
        raise ValueError(ui_text("ctl.pathNotObject", path=path))
    if LAST_TURN_BEFORE_BOSS in node and not isinstance(node[LAST_TURN_BEFORE_BOSS], bool):
        raise ValueError(ui_text("ctl.lastTurnFlagInvalid", path=path))
    node_type = node.get("type", "rule")
    if node_type in {"priority", "selector"}:
        children = node.get("children")
        if not isinstance(children, list):
            raise ValueError(ui_text("ctl.childrenNotArray", path=path))
        for index, child in enumerate(children):
            validate_strategy_node(child, path=f"{path}.children[{index}]")
        return
    if node_type in {"branch", "condition"}:
        when = node.get("when")
        if not isinstance(when, dict) or any(
            not isinstance(key, str) or key not in SUPPORTED_CONDITION_KEYS
            for key in when
        ):
            raise ValueError(ui_text("ctl.unknownCondition", path=path))
        validate_condition_values(when, path=f"{path}.when")
        validate_strategy_node(node.get("then"), path=f"{path}.then")
        if node.get("else") is not None:
            validate_strategy_node(node.get("else"), path=f"{path}.else")
        return
    if node_type == "pause":
        return
    if node_type not in {
        "rule",
        "cast",
        "transform",
        "maintainEffects",
        "executeTrialRecipe",
        "defaultSkillPriority",
    }:
        raise ValueError(ui_text("ctl.nodeTypeUnsupported", path=path, nodeType=node_type))
    if node_type == "rule":
        when = node.get("when", {})
        if not isinstance(when, dict) or any(
            not isinstance(key, str) or key not in SUPPORTED_CONDITION_KEYS
            for key in when
        ):
            raise ValueError(ui_text("ctl.unknownCondition", path=path))
        validate_condition_values(when, path=f"{path}.when")
        action = node.get("action")
    else:
        action = node
    if not isinstance(action, dict):
        raise ValueError(ui_text("ctl.actionNotObject", path=path))
    action_type = action.get("type")
    if action_type == "transform":
        for key in ("skillSlot", "skillTypeId"):
            if key in action and (
                not isinstance(action[key], int)
                or isinstance(action[key], bool)
                or action[key] <= 0
            ):
                raise ValueError(ui_text("ctl.actionKeyPositive", path=path, key=key))
        if action.get("toFormIndex") not in {None, 0, 1}:
            raise ValueError(ui_text("ctl.toFormIndexInvalid", path=path))
        return
    if action_type == "defaultSkillPriority":
        validate_default_skill_policy(action, path=f"{path}.action")
        form_policies = action.get("formPolicies")
        if form_policies is not None:
            if not isinstance(form_policies, dict) or not form_policies:
                raise ValueError(ui_text("ctl.formPoliciesEmpty", path=path))
            supported_forms = {"Ultimate", "Ram", "Lion", "Snake"}
            for form, policy in form_policies.items():
                if form not in supported_forms:
                    raise ValueError(
                        ui_text("ctl.formPoliciesUnknownForm", path=path, form=form)
                    )
                validate_default_skill_policy(
                    policy, path=f"{path}.action.formPolicies.{form}"
                )
        if action.get("reserveStrictRuleSkills", True) is not True:
            raise ValueError(
                ui_text("ctl.reserveMustBeTrue", path=path)
            )
        return
    if action_type == "maintainEffects":
        requirements = action.get("requirements")
        if not isinstance(requirements, list) or not requirements:
            raise ValueError(f"{path}.action.requirements must be a non-empty array")
        for index, requirement in enumerate(requirements):
            requirement_path = f"{path}.action.requirements[{index}]"
            if not isinstance(requirement, dict):
                raise ValueError(f"{requirement_path} must be an object")
            if requirement.get("scope") not in {"boss", "activeHero", "anyAlly"}:
                raise ValueError(f"{requirement_path}.scope is not supported")
            selectors = requirement_effect_selectors(requirement)
            if not selectors:
                raise ValueError(
                    f"{requirement_path} needs effect or a non-empty anyOf array"
                )
            keep_turns = requirement.get("keepTurnsAtLeast", 1)
            if (
                not isinstance(keep_turns, int)
                or isinstance(keep_turns, bool)
                or keep_turns < 0
            ):
                raise ValueError(
                    f"{requirement_path}.keepTurnsAtLeast must be a non-negative integer"
                )
        for key in ("probeUnknownSkills", "probeTransforms"):
            if key in action and not isinstance(action[key], bool):
                raise ValueError(f"{path}.action.{key} must be true or false")
        return
    if action_type == "executeTrialRecipe":
        trial_ids = action.get("trialIds")
        if trial_ids is not None and not configured_trial_ids(trial_ids):
            raise ValueError(f"{path}.action.trialIds must contain positive trial IDs")
        prepare_turns = action.get("prepareWithinBossTurns", 0)
        if (
            not isinstance(prepare_turns, int)
            or isinstance(prepare_turns, bool)
            or not 0 <= prepare_turns <= FIXED_CHIMERA_FORM_INTERVAL
        ):
            raise ValueError(
                f"{path}.action.prepareWithinBossTurns must be between 0 and "
                f"{FIXED_CHIMERA_FORM_INTERVAL}"
            )
        for key in ("probeUnknownSkills", "probeTransforms"):
            if key in action and not isinstance(action[key], bool):
                raise ValueError(f"{path}.action.{key} must be true or false")
        return
    if action_type != "cast":
        raise ValueError(ui_text("ctl.actionTypeUnsupported", path=path))
    if action.get("formIndex") not in {None, 0, 1}:
        raise ValueError(ui_text("ctl.actionFormIndex", path=path))
    if "skillSlot" not in action and "skillTypeId" not in action:
        raise ValueError(ui_text("ctl.actionNoSkill", path=path))
    if "target" not in action:
        raise ValueError(ui_text("ctl.actionNoTarget", path=path))
    target = action.get("target")
    if isinstance(target, dict) and target.get("type") == "allyPosition":
        position = target.get("position")
        if (
            not isinstance(position, int)
            or isinstance(position, bool)
            or not 1 <= position <= 6
        ):
            raise ValueError(
                ui_text("ctl.targetPositionInvalid", path=path)
            )
    if isinstance(target, dict) and target.get("type") == "hydraHeadPriority":
        head_type_ids = target.get("headTypeIds", [])
        if (
            not isinstance(head_type_ids, list)
            or any(
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
                for value in head_type_ids
            )
            or len(head_type_ids) != len(set(head_type_ids))
        ):
            raise ValueError(
                ui_text("ctl.headTypeIdsInvalid", path=path)
            )
        if target.get("fallback", "lowestHp") not in {
            "lowestHp", "devouring", "exposedNeck", "none"
        }:
            raise ValueError(ui_text("ctl.fallbackUnsupported", path=path))


@dataclass(frozen=True)
class Decision:
    rule: str
    skill: dict[str, Any]
    target_id: int
    target_label: str
    capability_probe: bool = False
    trial_id: int | None = None
    mythic_followup_rule: str | None = None
    mythic_followup_action: dict[str, Any] | None = None
    mythic_followup_form_index: int | None = None
    consumes_mythic_followup: bool = False
    # Set when this action stands in for a rule that waits for the hero's last
    # action before the Boss's next turn (wait_for_last_turn).
    waited_rule: str | None = None


class SkillCapabilityMemory:
    """Small, roster-independent memory learned from live AppliedEffect models."""

    def __init__(self) -> None:
        self._capabilities: dict[int, list[dict[str, Any]]] = {}
        self._performance: dict[int, dict[str, Any]] = {}
        self._probed_skill_type_ids: set[int] = set()
        self.dirty = False

    @classmethod
    def load(
        cls,
        path: Path,
        seed_path: Path | None = None,
    ) -> "SkillCapabilityMemory":
        memory = cls()
        sources: list[Path] = []
        for source in (seed_path, path):
            if source is not None and source not in sources:
                sources.append(source)
        for source in sources:
            try:
                payload = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            skills = payload.get("skills") if isinstance(payload, dict) else None
            if isinstance(skills, dict):
                for raw_skill_type_id, raw_capabilities in skills.items():
                    try:
                        skill_type_id = int(raw_skill_type_id)
                    except (TypeError, ValueError):
                        continue
                    if skill_type_id <= 0 or not isinstance(raw_capabilities, list):
                        continue
                    for capability in raw_capabilities:
                        if isinstance(capability, dict):
                            memory._remember(
                                skill_type_id, capability, mark_dirty=False
                            )
            performance = (
                payload.get("performance") if isinstance(payload, dict) else None
            )
            if not isinstance(performance, dict):
                continue
            for raw_skill_type_id, raw_statistics in performance.items():
                try:
                    skill_type_id = int(raw_skill_type_id)
                except (TypeError, ValueError):
                    continue
                if skill_type_id > 0 and isinstance(raw_statistics, dict):
                    memory._performance[skill_type_id] = raw_statistics
        memory.dirty = False
        return memory

    def payload(self) -> dict[str, Any]:
        """The persisted form (also used for simulation snapshots)."""
        return {
            "version": 2,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "skills": {
                str(skill_type_id): capabilities
                for skill_type_id, capabilities in sorted(self._capabilities.items())
            },
            "performance": {
                str(skill_type_id): statistics
                for skill_type_id, statistics in sorted(self._performance.items())
            },
        }

    def save_if_changed(self, path: Path) -> bool:
        if not self.dirty:
            return False
        payload = self.payload()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")  # controllers run side by side
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
        self.dirty = False
        return True

    @staticmethod
    def _normalized_capability(capability: dict[str, Any]) -> dict[str, Any] | None:
        target_scope = capability.get("targetScope")
        if target_scope not in {"boss", "ally", "self"}:
            return None
        normalized: dict[str, Any] = {"targetScope": target_scope}
        for key in (
            "effectTypeId",
            "effectKindId",
            "effectKind",
            "lifetime",
            "turnsLeft",
        ):
            value = capability.get(key)
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                normalized[key] = value
        if not any(
            key in normalized for key in ("effectTypeId", "effectKindId", "effectKind")
        ):
            return None
        return normalized

    def _remember(
        self,
        skill_type_id: int,
        capability: dict[str, Any],
        *,
        mark_dirty: bool = True,
    ) -> bool:
        normalized = self._normalized_capability(capability)
        if normalized is None:
            return False
        items = self._capabilities.setdefault(skill_type_id, [])
        identity = (
            normalized.get("targetScope"),
            normalized.get("effectTypeId"),
            normalized.get("effectKindId"),
            normalized.get("effectKind"),
        )
        for existing in items:
            existing_identity = (
                existing.get("targetScope"),
                existing.get("effectTypeId"),
                existing.get("effectKindId"),
                existing.get("effectKind"),
            )
            if existing_identity != identity:
                continue
            changed = False
            for key in ("lifetime", "turnsLeft"):
                observed = normalized.get(key)
                previous = existing.get(key)
                if isinstance(observed, int) and (
                    not isinstance(previous, int) or observed > previous
                ):
                    existing[key] = observed
                    changed = True
            if changed and mark_dirty:
                self.dirty = True
            return changed
        items.append(normalized)
        if mark_dirty:
            self.dirty = True
        return True

    def observe_state(self, state: dict[str, Any]) -> int:
        learned = 0
        entities = (
            [(entity, "ally") for entity in state_entities(state, "heroes")]
            + [(entity, "boss") for entity in state_entities(state, "bosses")]
        )
        for entity, entity_scope in entities:
            entity_id = entity.get("id")
            for effect in entity.get("effects", []):
                if not isinstance(effect, dict):
                    continue
                skill_type_id = effect.get("skillTypeId")
                if (
                    not isinstance(skill_type_id, int)
                    or isinstance(skill_type_id, bool)
                    or skill_type_id <= 0
                ):
                    continue
                producer_id = effect.get("producerId")
                target_scope = entity_scope
                if entity_scope == "ally" and producer_id == entity_id:
                    target_scope = "self"
                capability = {
                    "targetScope": target_scope,
                    **{
                        key: effect[key]
                        for key in (
                            "effectTypeId",
                            "effectKindId",
                            "effectKind",
                            "lifetime",
                            "turnsLeft",
                        )
                        if key in effect
                    },
                }
                if self._remember(skill_type_id, capability):
                    learned += 1
        return learned

    def capabilities_for(self, skill_type_id: int) -> list[dict[str, Any]]:
        return list(self._capabilities.get(skill_type_id, []))

    @staticmethod
    def _update_damage_statistics(
        statistics: dict[str, Any], damage: float
    ) -> None:
        samples = int(statistics.get("samples", 0))
        previous_ema = statistics.get("emaDamage")
        ema = (
            float(damage)
            if not isinstance(previous_ema, (int, float)) or samples <= 0
            else float(previous_ema) * 0.75 + float(damage) * 0.25
        )
        statistics["samples"] = samples + 1
        statistics["emaDamage"] = round(ema, 3)
        statistics["maxDamage"] = round(
            max(float(statistics.get("maxDamage", 0)), float(damage)), 3
        )

    def observe_action_damage(
        self,
        skill_type_id: int,
        before: dict[str, Any],
        after: dict[str, Any],
        *,
        trial_id: int | None = None,
    ) -> bool:
        """Learn an in-memory damage estimate from one confirmed submitted action."""
        if skill_type_id <= 0:
            return False
        before_battle = before.get("battle", {})
        after_battle = after.get("battle", {})
        before_damage = before_battle.get("currentDamage")
        after_damage = after_battle.get("currentDamage")
        if not isinstance(before_damage, (int, float)) or not isinstance(
            after_damage, (int, float)
        ):
            return False
        damage = max(0.0, float(after_damage) - float(before_damage))
        statistics = self._performance.setdefault(skill_type_id, {})
        self._update_damage_statistics(statistics, damage)
        if isinstance(trial_id, int) and trial_id > 0:
            before_trial = trial_status_by_id(before).get(trial_id, {})
            after_trial = trial_status_by_id(after).get(trial_id, {})
            before_progress = before_trial.get("current")
            after_progress = after_trial.get("current")
            if isinstance(before_progress, (int, float)) and isinstance(
                after_progress, (int, float)
            ):
                credited = max(0.0, float(after_progress) - float(before_progress))
                trials = statistics.setdefault("trials", {})
                trial_statistics = trials.setdefault(str(trial_id), {})
                self._update_damage_statistics(trial_statistics, credited)
        self.dirty = True
        return True

    def damage_score(self, skill_type_id: int, trial_id: int | None = None) -> float | None:
        statistics = self._performance.get(skill_type_id)
        if not isinstance(statistics, dict):
            return None
        selected = statistics
        if isinstance(trial_id, int) and trial_id > 0:
            trials = statistics.get("trials")
            trial_statistics = (
                trials.get(str(trial_id)) if isinstance(trials, dict) else None
            )
            if isinstance(trial_statistics, dict) and int(
                trial_statistics.get("samples", 0)
            ) > 0:
                selected = trial_statistics
        value = selected.get("emaDamage")
        if isinstance(value, (int, float)) and int(selected.get("samples", 0)) > 0:
            return float(value)
        return None

    def mark_probed(self, skill_type_id: int) -> None:
        if skill_type_id > 0:
            self._probed_skill_type_ids.add(skill_type_id)

    def was_probed(self, skill_type_id: int) -> bool:
        return skill_type_id in self._probed_skill_type_ids


@dataclass(frozen=True)
class ObjectiveReport:
    mandatory_trial_ids: tuple[int, ...]
    completed_trial_ids: tuple[int, ...]
    missing_trial_ids: tuple[int, ...]
    impossible_trial_ids: tuple[int, ...]
    current_damage: float
    minimum_damage: float

    @property
    def all_met(self) -> bool:
        return (
            not self.missing_trial_ids
            and self.current_damage >= self.minimum_damage
        )

    @property
    def mandatory_impossible(self) -> bool:
        return bool(self.impossible_trial_ids)


@dataclass(frozen=True)
class HydraDevourRetryTrigger:
    condition_index: int
    mark_index: int
    relation: str
    expected_hero_type_ids: tuple[int, ...]
    actual_hero_type_id: int
    actual_hero_name: str
    observed_sequence: tuple[str, ...]
    mark_limit: int | None = None
    swallowed: bool = False


# isAnyOf/isNoneOf constrain one mark position. neverMarked ("never devoured";
# the historical key name) forbids the selected heroes being actually swallowed
# (optionally by one of the first N marks); being marked alone, or dying before
# the swallow, does not count.
HYDRA_DEVOUR_RELATIONS = frozenset({"isAnyOf", "isNoneOf", "neverMarked"})


def hydra_devour_relation(condition: dict[str, Any]) -> str:
    relation = condition.get("relation")
    return relation if relation in HYDRA_DEVOUR_RELATIONS else "isNoneOf"


def hydra_devour_mark_limit(condition: dict[str, Any]) -> int | None:
    limit = condition.get("markLimit")
    return (
        limit
        if isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 100
        else None
    )


def hydra_devour_requirement_text(
    relation: str, hero_labels: str, mark_limit: int | None = None
) -> str:
    if relation == "isAnyOf":
        return ui_text("ctl.devourMustBe", heroLabels=hero_labels)
    if relation == "neverMarked":
        scope = ui_text("ctl.withinMarks", markLimit=mark_limit) if mark_limit else ui_text("ctl.wholeBattle")
        return ui_text("ctl.devourNeverSwallowed", scope=scope, heroLabels=hero_labels)
    return ui_text("ctl.devourMustNotBe", heroLabels=hero_labels)


@dataclass(frozen=True)
class AccountBinding:
    pid: int
    account_name: str
    user_id: int


class TakeoverInterrupted(RuntimeError):
    pass


class ControllerPaused(RuntimeError):
    pass


class ParentProcessExited(RuntimeError):
    pass


class GamePaused(RuntimeError):
    pass


def start_parent_watchdog(parent_pid: int | None) -> None:
    if not isinstance(parent_pid, int) or parent_pid <= 0:
        return
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, parent_pid)
    if not handle:
        _PARENT_EXITED.set()
        return

    def watch() -> None:
        try:
            if kernel32.WaitForSingleObject(handle, INFINITE) == WAIT_OBJECT_0:
                _PARENT_EXITED.set()
                # Normal controller iterations observe the event and disarm the
                # takeover session.  If the controller itself is wedged, do not
                # let it survive its UI parent indefinitely.
                if not _PARENT_CLEANUP_FINISHED.wait(60.0):
                    os._exit(9)
        finally:
            kernel32.CloseHandle(handle)

    threading.Thread(
        target=watch,
        daemon=True,
        name="chimera-parent-watchdog",
    ).start()


_PAUSE_EVENT: ControllerPauseEvent | None = None

# These acknowledgements mean that the game moved on after a snapshot was
# published (for example because the user acted first).  The injected agent has
# already rejected the old command on the Unity main thread, so the controller
# can safely wait for the next snapshot instead of ending the takeover session.
RECOVERABLE_COMMAND_REJECTIONS = frozenset(
    {"guard_failed", "battle_guard_changed", "duplicate_turn"}
)


def recoverable_command_rejection(
    acknowledgement: dict[str, Any] | None,
) -> bool:
    return bool(
        isinstance(acknowledgement, dict)
        and acknowledgement.get("status") == "rejected"
        and acknowledgement.get("reason") in RECOVERABLE_COMMAND_REJECTIONS
    )


class FreeRegroupCompleted(RuntimeError):
    pass


def account_binding(account: dict[str, Any] | None, pid: int) -> AccountBinding:
    if not isinstance(account, dict):
        raise ValueError(ui_text("ctl.accountNotRead"))
    account_pid = account.get("pid")
    account_name = account.get("accountName")
    user_id = account.get("userId")
    if account_pid != pid:
        raise ValueError(ui_text("ctl.accountWrongProcess"))
    if not isinstance(account_name, str) or not account_name.strip():
        raise ValueError(ui_text("ctl.noUserName"))
    if (
        not isinstance(user_id, int)
        or isinstance(user_id, bool)
        or user_id <= 0
    ):
        raise ValueError(ui_text("ctl.noUserId"))
    return AccountBinding(pid=pid, account_name=account_name, user_id=user_id)


def require_account_binding(ipc: AgentIpc, expected: AccountBinding) -> None:
    try:
        current = account_binding(ipc.account(), expected.pid)
    except ValueError as error:
        raise TakeoverInterrupted(ui_text("ctl.accountUnconfirmed", error=error)) from error
    if current != expected:
        raise TakeoverInterrupted(
            ui_text("ctl.accountSwitched", accountName=expected.account_name, userId=expected.user_id, accountName2=current.account_name, userId2=current.user_id)
        )


def require_takeover_active(ipc: AgentIpc, session_id: int) -> None:
    if _PAUSE_EVENT is not None and _PAUSE_EVENT.is_set():
        raise ControllerPaused()
    lifecycle = ipc.lifecycle()
    if not lifecycle:
        raise RuntimeError(ui_text("ctl.noTakeoverState"))
    if lifecycle.get("sessionId") != session_id:
        raise RuntimeError(ui_text("ctl.takeoverSessionChanged"))
    state = lifecycle.get("takeoverState")
    if state == "interrupted":
        reason = lifecycle.get("reason", ui_text("ctl.guardTriggered"))
        source = lifecycle.get("inputSource", ui_text("ctl.agentGuard"))
        if reason == "game_pause_clicked":
            raise GamePaused()
        raise TakeoverInterrupted(
            ui_text("ctl.agentStoppedSafely", reason=reason, source=source)
        )
    if state != "active":
        raise RuntimeError(ui_text("ctl.agentNotTakingOver", state=state))
    if lifecycle.get("resultConfirmationAvailable") is False:
        emit_telemetry(lifecycle={"event": "result_confirmation_unavailable"})
        raise RuntimeError(ui_text("ctl.resultWatchUnavailable"))


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(ui_text("ctl.jsonRootNotObject", path=path))
    return value


def validate_strategy_config(
    config: dict[str, Any], *, boss_mode: str | None = None
) -> None:
    boss_mode = normalize_mode(boss_mode or config.get("bossMode", "chimera"))
    mode = config.get("mode", "observe")
    if mode not in {"observe", "execute"}:
        raise ValueError(ui_text("ctl.strategyModeInvalid"))

    objectives = config.get("objectives", {})
    if not isinstance(objectives, dict):
        raise ValueError(ui_text("ctl.objectivesNotObject"))
    if boss_mode == "chimera":
        raw_trial_ids = objectives.get(
            "mandatoryTrials", objectives.get("mandatoryTrialIds", [])
        )
        raw_trial_items = as_list(raw_trial_ids) if raw_trial_ids is not None else []
        trial_ids = configured_trial_ids(raw_trial_ids)
        if len(trial_ids) != len(raw_trial_items):
            raise ValueError(ui_text("ctl.trialIdsInvalid"))

    minimum_damage = objectives.get("minimumDamage", 0)
    if (
        not isinstance(minimum_damage, (int, float))
        or isinstance(minimum_damage, bool)
        or not math.isfinite(float(minimum_damage))
        or minimum_damage < 0
    ):
        raise ValueError(ui_text("ctl.minimumDamageInvalid"))
    if boss_mode == "chimera":
        behavior = objectives.get(
            "onMandatoryTrialImpossible", "free_regroup_and_retry_manual"
        )
        if behavior not in {
            "free_regroup_and_retry_manual",
            "free_regroup_and_stop",
        }:
            raise ValueError(ui_text("ctl.unknownTrialFailureBehavior"))
        if not isinstance(objectives.get("battleForecast", True), bool):
            raise ValueError(ui_text("ctl.battleForecastInvalid"))
    else:
        devour_conditions = objectives.get("devourOrderRetryConditions", [])
        if not isinstance(devour_conditions, list):
            raise ValueError(ui_text("ctl.devourConditionsNotArray"))
        if len(devour_conditions) > 20:
            raise ValueError(ui_text("ctl.devourConditionsTooMany"))
        for index, condition in enumerate(devour_conditions):
            path = f"devourOrderRetryConditions[{index}]"
            if not isinstance(condition, dict):
                raise ValueError(ui_text("ctl.pathNotObject", path=path))
            relation = condition.get("relation", "isNoneOf")
            if relation not in HYDRA_DEVOUR_RELATIONS:
                raise ValueError(
                    ui_text("ctl.relationInvalid", path=path)
                )
            if relation == "neverMarked":
                mark_limit = condition.get("markLimit")
                if mark_limit is not None and (
                    not isinstance(mark_limit, int)
                    or isinstance(mark_limit, bool)
                    or not 1 <= mark_limit <= 100
                ):
                    raise ValueError(ui_text("ctl.markLimitInvalid", path=path))
            else:
                mark_index = condition.get("markIndex")
                if (
                    not isinstance(mark_index, int)
                    or isinstance(mark_index, bool)
                    or not 1 <= mark_index <= 100
                ):
                    raise ValueError(ui_text("ctl.markIndexInvalid", path=path))
            raw_ids = condition.get("heroTypeIds", [])
            hero_type_ids = tuple(
                dict.fromkeys(
                    value
                    for value in raw_ids
                    if isinstance(value, int)
                    and not isinstance(value, bool)
                    and value > 0
                )
            ) if isinstance(raw_ids, list) else ()
            if not hero_type_ids or len(hero_type_ids) != len(raw_ids):
                raise ValueError(
                    ui_text("ctl.heroTypeIdsInvalid", path=path)
                )
        forecast = objectives.get("devourOrderForecast", False)
        if not isinstance(forecast, bool):
            raise ValueError(ui_text("ctl.devourForecastInvalid"))
        behavior = objectives.get(
            "onTeamDefeatedBeforeMinimumDamage",
            "free_regroup_and_retry_manual",
        )
        if behavior not in {
            "free_regroup_and_retry_manual",
            "hold_for_user",
        }:
            raise ValueError(ui_text("ctl.unknownDamageMissBehavior"))
    if objectives.get("onAllMetAtResult", "hold_for_user") != "hold_for_user":
        raise ValueError(ui_text("ctl.resultBehaviorInvalid"))

    safety = config.get("safety", {})
    if not isinstance(safety, dict):
        raise ValueError(ui_text("ctl.safetyNotObject"))
    fresh_ms = safety.get("requireFreshSnapshotMs", 500)
    if (
        not isinstance(fresh_ms, int)
        or isinstance(fresh_ms, bool)
        or not 50 <= fresh_ms <= 60_000
    ):
        raise ValueError(ui_text("ctl.freshSnapshotInvalid"))
    max_per_turn = safety.get("maxCommandsPerTurn", 1)
    if max_per_turn != 1 or isinstance(max_per_turn, bool):
        raise ValueError(ui_text("ctl.maxCommandsInvalid"))
    for key in ("onUnknownState", "onNoMatchingRule"):
        if safety.get(key, "pause") != "pause":
            raise ValueError(ui_text("ctl.onlyPause", key=key))

    tree = config.get("strategyTree")
    rules = config.get("rules")
    require_list_execution(config)
    if tree is not None and not isinstance(tree, dict):
        raise ValueError(ui_text("ctl.treeNotObject"))
    if tree is None and not isinstance(rules, list):
        raise ValueError(ui_text("ctl.noTreeOrRules"))
    if isinstance(tree, dict):
        validate_strategy_node(tree)
    if isinstance(rules, list):
        for index, rule in enumerate(rules):
            validate_strategy_node(rule, path=f"rules[{index}]")

    team = config.get("team")
    if team is not None:
        if not isinstance(team, dict):
            raise ValueError(ui_text("ctl.teamNotObject"))
        hero_ids = team.get("heroTypeIds", team.get("heroIds"))
        instance_ids = team.get("heroInstanceIds")
        expected_count = 5 if boss_mode == "chimera" else 6
        if (
            not isinstance(hero_ids, list)
            or len(hero_ids) > expected_count
            or any(
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
                for value in hero_ids
            )
            or len(set(hero_ids)) != len(hero_ids)
        ):
            raise ValueError(ui_text("ctl.teamTooLarge", count=5 if boss_mode == "chimera" else 6))
        if instance_ids is not None and (
            not isinstance(instance_ids, list)
            or len(instance_ids) != len(hero_ids)
            or any(
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
                for value in instance_ids
            )
            or len(set(instance_ids)) != len(instance_ids)
        ):
            raise ValueError(
                ui_text("ctl.heroInstanceIdsInvalid")
            )


def rotation_stage_observation(
    catalog_payload: dict[str, Any],
    lifecycle: dict[str, Any] | None,
    state: dict[str, Any] | None,
) -> dict[str, Any]:
    stage_id: int | None = None
    difficulty_id: int | None = None
    if isinstance(state, dict):
        raw_stage = state.get("chimeraStageId")
        raw_difficulty = state.get("allianceChimeraDifficultyId")
        stage_id = raw_stage if isinstance(raw_stage, int) and raw_stage > 0 else None
        difficulty_id = (
            raw_difficulty
            if isinstance(raw_difficulty, int) and raw_difficulty > 0
            else None
        )
    if stage_id is None and isinstance(lifecycle, dict):
        selection = lifecycle.get("selection")
        if isinstance(selection, dict):
            raw_stage = selection.get("stageId")
            if isinstance(raw_stage, int) and raw_stage > 0:
                stage_id = raw_stage

    stage_rotation_index: int | None = None
    catalog = catalog_payload.get("catalog", {})
    for difficulty in catalog.get("difficulties", []) if isinstance(catalog, dict) else []:
        if not isinstance(difficulty, dict):
            continue
        stage_ids = difficulty.get("stageIds", [])
        if stage_id in stage_ids:
            stage_rotation_index = stage_ids.index(stage_id)
            if difficulty_id is None:
                raw_difficulty = difficulty.get("difficultyId")
                if isinstance(raw_difficulty, int):
                    difficulty_id = raw_difficulty
            break
    return {
        "stageId": stage_id,
        "stageRotationIndex": stage_rotation_index,
        "difficultyId": difficulty_id,
    }


def split_rotation_catalog(
    payload: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    catalog = payload.get("catalog")
    identity = payload.get("identity")
    definitions: dict[str, Any] = {"available": False, "difficulties": []}
    rewards: dict[str, Any] = {"difficulties": []}
    attributes: dict[str, Any] = {
        "metadata": identity.get("metadata") if isinstance(identity, dict) else None,
        "difficulties": [],
    }
    if not isinstance(catalog, dict):
        return definitions, rewards, attributes
    definitions["available"] = catalog.get("available") is True
    for difficulty in catalog.get("difficulties", []):
        if not isinstance(difficulty, dict):
            continue
        difficulty_id = difficulty.get("difficultyId")
        definition_trials: list[dict[str, Any]] = []
        reward_trials: list[dict[str, Any]] = []
        for trial in difficulty.get("trials", []):
            if not isinstance(trial, dict):
                continue
            definition_trials.append(
                {key: value for key, value in trial.items() if key != "reward"}
            )
            reward_trials.append(
                {"id": trial.get("id"), "reward": trial.get("reward")}
            )
        definitions["difficulties"].append(
            {
                "difficultyId": difficulty_id,
                "difficulty": difficulty.get("difficulty"),
                "trials": definition_trials,
            }
        )
        rewards["difficulties"].append(
            {"difficultyId": difficulty_id, "trials": reward_trials}
        )
        attributes["difficulties"].append(
            {
                "difficultyId": difficulty_id,
                "health": difficulty.get("health"),
                "stageIds": difficulty.get("stageIds", []),
            }
        )
    return definitions, rewards, attributes


def archive_rotation_catalog_if_changed(
    ipc: AgentIpc,
    path: Path,
    *,
    state: dict[str, Any] | None = None,
) -> tuple[str, int | None, int | None] | None:
    payload = ipc.rotation_catalog()
    if not isinstance(payload, dict):
        return None
    identity = payload.get("identity")
    if not isinstance(identity, dict):
        return None
    definition_fingerprint = identity.get("trialDefinitionFingerprint")
    reward_fingerprint = identity.get("rewardRotationFingerprint")
    attribute_fingerprint = identity.get("attributeRotationFingerprint")
    if not all(
        isinstance(value, str) and value
        for value in (
            definition_fingerprint,
            reward_fingerprint,
            attribute_fingerprint,
        )
    ):
        return None
    lifecycle = ipc.lifecycle()
    observation = rotation_stage_observation(payload, lifecycle, state)
    key = (
        reward_fingerprint,
        observation.get("stageId"),
        observation.get("difficultyId"),
    )
    memory_key = (
        str(path.resolve()),
        definition_fingerprint,
        reward_fingerprint,
        attribute_fingerprint,
        observation.get("stageId"),
        observation.get("stageRotationIndex"),
        observation.get("difficultyId"),
    )
    if memory_key in _ARCHIVED_ROTATION_OBSERVATIONS and path.exists():
        return key
    definitions, rewards, attributes = split_rotation_catalog(payload)

    mutex = NamedMutex(r"Local\RaidChimeraRotationArchive")
    mutex.acquire()
    try:
        archive: dict[str, Any] = {
            "schemaVersion": 2,
            "trialDefinitions": {},
            "rewardRotations": {},
            "attributeRotations": {},
        }
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if (
                isinstance(loaded, dict)
                and loaded.get("schemaVersion") == 2
                and isinstance(loaded.get("trialDefinitions"), dict)
                and isinstance(loaded.get("rewardRotations"), dict)
                and isinstance(loaded.get("attributeRotations"), dict)
            ):
                archive = loaded
        changed = False
        now = datetime.now(timezone.utc).isoformat()
        trial_definitions = archive["trialDefinitions"]
        reward_rotations = archive["rewardRotations"]
        attribute_rotations = archive["attributeRotations"]
        if definition_fingerprint not in trial_definitions:
            trial_definitions[definition_fingerprint] = {
                "firstSeenUtc": now,
                "definition": definitions,
            }
            changed = True
        reward_added = False
        if reward_fingerprint not in reward_rotations:
            reward_rotations[reward_fingerprint] = {
                "firstSeenUtc": now,
                "trialDefinitionFingerprint": definition_fingerprint,
                "rewards": rewards,
            }
            reward_added = True
            changed = True
        record = attribute_rotations.get(attribute_fingerprint)
        if not isinstance(record, dict):
            record = {
                "firstSeenUtc": now,
                "attributes": attributes,
                "observations": [],
            }
            attribute_rotations[attribute_fingerprint] = record
            changed = True
        observations = record.setdefault("observations", [])
        observation_key = (
            observation.get("stageId"),
            observation.get("stageRotationIndex"),
            observation.get("difficultyId"),
        )
        has_stage_observation = any(value is not None for value in observation_key)
        if has_stage_observation and not any(
            isinstance(item, dict)
            and (
                item.get("stageId"),
                item.get("stageRotationIndex"),
                item.get("difficultyId"),
            )
            == observation_key
            for item in observations
        ):
            observations.append({**observation, "firstSeenUtc": now})
            changed = True
        if changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")  # controllers run side by side
            temporary.write_text(
                json.dumps(archive, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary, path)
            if reward_added:
                print(
                    ui_text("ctl.rotationArchived", rewardFingerprint=reward_fingerprint),
                    flush=True,
                )
        _ARCHIVED_ROTATION_OBSERVATIONS.add(memory_key)
        return key
    finally:
        mutex.close()


def decision_rotation_observation_key(
    state: dict[str, Any] | None,
) -> tuple[str, int | None, int | None] | None:
    if not isinstance(state, dict):
        return None
    identity = state.get("rotationIdentity")
    if not isinstance(identity, dict):
        return None
    fingerprint = identity.get(
        "rewardRotationFingerprint", identity.get("catalogFingerprint")
    )
    if not isinstance(fingerprint, str) or not fingerprint:
        return None
    stage_id = state.get("chimeraStageId")
    difficulty_id = state.get("allianceChimeraDifficultyId")
    return (
        fingerprint,
        stage_id if isinstance(stage_id, int) and stage_id > 0 else None,
        difficulty_id
        if isinstance(difficulty_id, int) and difficulty_id > 0
        else None,
    )


def is_battle_decision_state(state: Any) -> bool:
    """Reject catalog snapshots that share the native decision-state channel."""
    return isinstance(state, dict) and state.get("type") == "decision_state"


def latest_account_state(pid: int) -> dict[str, Any] | None:
    """The agent's account slot, or None when no readable agent state exists.

    An older agent (another shared-state layout) also reads as None, so the
    caller's version check can explain it instead of a raw access error.
    """
    try:
        with AgentIpc(pid) as ipc:
            return ipc.account()
    except OSError:
        return None


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def effects_of(entity: dict[str, Any]) -> set[str]:
    result: set[str] = set()
    for effect in entity.get("effects", []):
        if not isinstance(effect, dict):
            continue
        name = effect.get("effectKind")
        if isinstance(name, str) and name:
            result.add(name)
        kind_id = effect.get("effectKindId")
        if isinstance(kind_id, int):
            result.add(str(kind_id))
        # effectKind intentionally groups weak and strong variants together.
        # Keep the concrete type ID as well so a strategy can distinguish them.
        type_id = effect.get("effectTypeId")
        if isinstance(type_id, int):
            result.add(str(type_id))
    return result


def state_entities(state: dict[str, Any], key: str) -> list[dict[str, Any]]:
    values = state.get(key, [])
    return [value for value in values if isinstance(value, dict)]


def hydra_hunger_counter_effect(entity: dict[str, Any]) -> dict[str, Any] | None:
    """Return the Hydra mark that identifies the next devour victim.

    The current client publishes this as skill 260006 / effect type 680 /
    effect kind 9020 (HungerCounter).  Accept all four identities so a missing
    localized enum name cannot hide the target after a client update.
    """
    for effect in entity.get("effects", []):
        if not isinstance(effect, dict):
            continue
        if (
            effect.get("effectKind") == "HungerCounter"
            or effect.get("effectKindId") == 9020
            or effect.get("effectTypeId") == 680
            or effect.get("skillTypeId") == 260006
        ):
            return effect
    return None


def hydra_marked_target(state: dict[str, Any]) -> dict[str, Any] | None:
    marked = [
        hero
        for hero in state_entities(state, "heroes")
        if hero.get("dead") is not True and hydra_hunger_counter_effect(hero)
    ]
    if not marked:
        return None
    return min(
        marked,
        key=lambda hero: (
            hero.get("battlePosition")
            if isinstance(hero.get("battlePosition"), int)
            else 10_000,
            hero.get("id") if isinstance(hero.get("id"), int) else 10_000,
        ),
    )


def observe_hydra_devour_sequence(
    state: dict[str, Any], runtime_state: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, bool]:
    """Track marks in the order the game reveals them.

    Only a controller that observed the opening of this battle is armed.  A
    mid-battle attach cannot safely infer how many earlier marks occurred and
    therefore never relabels the current target as number one.
    """
    battle = state.get("battle", {})
    hydra = state.get("hydra", {})
    pointers = state.get("pointers", {})
    player_turn = battle.get("playerTurnCount") if isinstance(battle, dict) else None
    hydra_turn = hydra.get("turnCount") if isinstance(hydra, dict) else None
    context = pointers.get("context") if isinstance(pointers, dict) else None
    opening = bool(
        (
            isinstance(player_turn, int)
            and not isinstance(player_turn, bool)
            and player_turn in {0, 1}
        )
        or (
            not isinstance(player_turn, int)
            and isinstance(hydra_turn, int)
            and not isinstance(hydra_turn, bool)
            and hydra_turn in {0, 1}
        )
    )
    tracker = runtime_state.get("hydraDevourTracker")
    new_battle = False
    if isinstance(tracker, dict):
        previous_context = tracker.get("lastContext")
        previous_hydra_turn = tracker.get("lastHydraTurn")
        previous_player_turn = tracker.get("lastPlayerTurn")
        new_battle = bool(
            isinstance(context, int)
            and context > 0
            and isinstance(previous_context, int)
            and previous_context > 0
            and context != previous_context
        ) or bool(
            isinstance(hydra_turn, int)
            and isinstance(previous_hydra_turn, int)
            and hydra_turn < previous_hydra_turn
        ) or bool(
            isinstance(player_turn, int)
            and isinstance(previous_player_turn, int)
            and player_turn < previous_player_turn
        )
    if not isinstance(tracker, dict) or new_battle:
        tracker = {
            "armed": opening,
            "sequence": [],
            "lastMarkedActorId": None,
            "evaluatedConditionIndexes": set(),
            "midBattleNoticeEmitted": False,
        }
        runtime_state["hydraDevourTracker"] = tracker

    sequence = tracker.get("sequence")
    if not isinstance(sequence, list):
        sequence = []
        tracker["sequence"] = sequence
    evaluated = tracker.get("evaluatedConditionIndexes")
    if not isinstance(evaluated, set):
        evaluated = set(evaluated) if isinstance(evaluated, (list, tuple, set)) else set()
        tracker["evaluatedConditionIndexes"] = evaluated

    new_mark: dict[str, Any] | None = None
    target = hydra_marked_target(state)
    if tracker.get("armed") is True and isinstance(target, dict):
        actor_id = target.get("id")
        hero_type_id = target.get("typeId")
        if (
            isinstance(actor_id, int)
            and not isinstance(actor_id, bool)
            and isinstance(hero_type_id, int)
            and not isinstance(hero_type_id, bool)
            and hero_type_id > 0
            and actor_id != tracker.get("lastMarkedActorId")
        ):
            new_mark = {
                "actorId": actor_id,
                "heroTypeId": hero_type_id,
                "name": str(target.get("name") or f"英雄 {hero_type_id}"),
            }
            sequence.append(new_mark)
            tracker["lastMarkedActorId"] = actor_id

    # Heroes actually swallowed, each tied to the latest mark on them.
    inside_now = hydra_swallowed_hero_ids(state)
    inside_before = tracker.get("swallowedInside")
    inside_before = set(inside_before) if isinstance(inside_before, (set, list, tuple)) else set()
    swallows = tracker.get("swallows")
    if not isinstance(swallows, list):
        swallows = []
        tracker["swallows"] = swallows
    if tracker.get("armed") is True:
        for actor_id in sorted(inside_now - inside_before):
            position = next((index for index in range(len(sequence), 0, -1)
                             if sequence[index - 1].get("actorId") == actor_id), None)
            if position is None:
                continue
            mark = sequence[position - 1]
            swallows.append({"actorId": actor_id, "heroTypeId": mark.get("heroTypeId"),
                             "name": mark.get("name"), "markIndex": position})
    tracker["swallowedInside"] = inside_now
    tracker["lastContext"] = context
    tracker["lastHydraTurn"] = hydra_turn
    tracker["lastPlayerTurn"] = player_turn
    return sequence, new_mark, tracker.get("armed") is True


def evaluate_hydra_devour_retry_trigger(
    config: dict[str, Any],
    state: dict[str, Any],
    runtime_state: dict[str, Any],
) -> tuple[HydraDevourRetryTrigger | None, dict[str, Any] | None, bool]:
    sequence, new_mark, armed = observe_hydra_devour_sequence(state, runtime_state)
    objectives = config.get("objectives", {})
    conditions = (
        objectives.get("devourOrderRetryConditions", [])
        if isinstance(objectives, dict)
        else []
    )
    tracker = runtime_state.get("hydraDevourTracker", {})
    evaluated = (
        tracker.get("evaluatedConditionIndexes", set())
        if isinstance(tracker, dict)
        else set()
    )
    if not armed or not isinstance(conditions, list):
        return None, new_mark, armed
    for index, condition in enumerate(conditions):
        if index in evaluated or not isinstance(condition, dict):
            continue
        if hydra_devour_relation(condition) == "neverMarked":
            forbidden = tuple(
                value
                for value in condition.get("heroTypeIds", [])
                if isinstance(value, int) and not isinstance(value, bool) and value > 0
            )
            mark_limit = hydra_devour_mark_limit(condition)
            # Only an actual swallow counts; a mark's swallow comes when the next
            # mark lands, so the condition stays open for the whole battle.
            swallows = tracker.get("swallows", []) if isinstance(tracker, dict) else []
            actual = next(
                (
                    item
                    for item in swallows
                    if item.get("heroTypeId") in forbidden
                    and (mark_limit is None or item.get("markIndex", 0) <= mark_limit)
                ),
                None,
            )
            if actual is None:
                continue
            evaluated.add(index)
            return HydraDevourRetryTrigger(
                condition_index=index,
                mark_index=int(actual.get("markIndex") or 0),
                relation="neverMarked",
                expected_hero_type_ids=forbidden,
                actual_hero_type_id=actual["heroTypeId"],
                actual_hero_name=str(actual.get("name") or f"英雄 {actual['heroTypeId']}"),
                observed_sequence=tuple(
                    str(item.get("name") or f"英雄 {item.get('heroTypeId', '?')}")
                    for item in sequence
                ),
                mark_limit=mark_limit,
                swallowed=True,
            ), new_mark, armed
        mark_index = condition.get("markIndex")
        if (
            not isinstance(mark_index, int)
            or isinstance(mark_index, bool)
            or mark_index < 1
            or len(sequence) < mark_index
        ):
            continue
        actual = sequence[mark_index - 1]
        actual_type_id = actual.get("heroTypeId")
        if not isinstance(actual_type_id, int) or isinstance(actual_type_id, bool):
            continue
        expected = tuple(
            value
            for value in condition.get("heroTypeIds", [])
            if isinstance(value, int) and not isinstance(value, bool) and value > 0
        )
        relation = "isAnyOf" if condition.get("relation") == "isAnyOf" else "isNoneOf"
        violated = (
            actual_type_id not in expected
            if relation == "isAnyOf"
            else actual_type_id in expected
        )
        evaluated.add(index)
        if violated:
            return HydraDevourRetryTrigger(
                condition_index=index,
                mark_index=mark_index,
                relation=relation,
                expected_hero_type_ids=expected,
                actual_hero_type_id=actual_type_id,
                actual_hero_name=str(actual.get("name") or f"英雄 {actual_type_id}"),
                observed_sequence=tuple(
                    str(item.get("name") or f"英雄 {item.get('heroTypeId', '?')}")
                    for item in sequence
                ),
            ), new_mark, armed
    return None, new_mark, armed


def hydra_devouring_target_label(
    state: dict[str, Any], actor_id: int, fallback: str
) -> str:
    for hero in state_entities(state, "heroes"):
        for effect in hero.get("effects", []):
            if not isinstance(effect, dict) or effect.get("producerId") != actor_id:
                continue
            if effect.get("effectKind") == "Devoured" or effect.get(
                "effectKindId"
            ) == 9024:
                victim = hero.get("name")
                if isinstance(victim, str) and victim:
                    return ui_text("ctl.devouringTarget", victim=victim)
    return fallback


def hydra_target_sort_key(entity: dict[str, Any]) -> tuple[float, int]:
    health = entity.get("healthPct")
    actor_id = entity.get("id")
    return (
        float(health)
        if isinstance(health, (int, float)) and not isinstance(health, bool)
        else 101.0,
        int(actor_id)
        if isinstance(actor_id, int) and not isinstance(actor_id, bool)
        else 2**31 - 1,
    )


def hydra_defence_sort_key(entity: dict[str, Any]) -> tuple[float, float, int]:
    """Lowest current defence (buffs and debuffs included) first, then lowest health."""
    defence = hydra_head_defence(entity)
    return (defence if defence is not None else math.inf, *hydra_target_sort_key(entity))


def hydra_priority_targets(
    selector: dict[str, Any], bosses: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return stable identity-first targets without relying on field position."""
    living = [boss for boss in bosses if boss.get("dead") is not True]
    ordered: list[dict[str, Any]] = []
    used_actor_ids: set[int] = set()

    def append_targets(values: list[dict[str, Any]], key=hydra_target_sort_key) -> None:
        for boss in sorted(values, key=key):
            actor_id = boss.get("id")
            if not isinstance(actor_id, int) or actor_id in used_actor_ids:
                continue
            used_actor_ids.add(actor_id)
            ordered.append(boss)

    priorities = selector.get("headTypeIds", [])
    if isinstance(priorities, list):
        for wanted_type_id in priorities:
            if not isinstance(wanted_type_id, int) or isinstance(
                wanted_type_id, bool
            ):
                continue
            append_targets(
                [
                    boss
                    for boss in living
                    if canonical_hydra_head_type_id(boss) == wanted_type_id
                ]
            )

    fallback = selector.get("fallback", "lowestHp")
    remaining = [boss for boss in living if boss.get("id") not in used_actor_ids]
    if fallback == "devouring":
        append_targets(
            [boss for boss in remaining if hydra_head_is_devouring(boss)]
        )
    elif fallback == "exposedNeck":
        append_targets(
            [
                boss
                for boss in remaining
                if hydra_head_is_exposed_neck(boss)
            ],
            hydra_defence_sort_key,
        )
    elif fallback == "lowestHp":
        append_targets(remaining)
    return ordered


def current_boss(state: dict[str, Any]) -> dict[str, Any] | None:
    bosses = state_entities(state, "bosses")
    condition_boss_id = state.get("_conditionBossId")
    if isinstance(condition_boss_id, int):
        selected = next(
            (boss for boss in bosses if boss.get("id") == condition_boss_id),
            None,
        )
        if selected is not None:
            return selected
    chimera_id = state.get("chimera", {}).get("id")
    return next(
        (boss for boss in bosses if boss.get("id") == chimera_id),
        bosses[0] if bosses else None,
    )


def match_skill_cooldown_conditions(
    requested: Any,
    state_or_heroes: dict[str, Any] | list[dict[str, Any]],
    mode: Any = "all",
) -> bool:
    if mode not in {"all", "any"} or not isinstance(requested, list) or not requested:
        return False
    state = state_or_heroes if isinstance(state_or_heroes, dict) else {}
    heroes = (
        state_entities(state, "heroes")
        if isinstance(state_or_heroes, dict)
        else state_or_heroes
    )

    def stable_type_id(hero: dict[str, Any]) -> int | None:
        source = str(hero.get("avatar") or hero.get("avatarUrl") or "")
        tail = source.rsplit("/", 1)[-1].split("-", 1)[0]
        return int(tail) if tail.isdigit() else None

    def skill_for_hero(
        hero: dict[str, Any], skill_type_id: Any
    ) -> dict[str, Any] | None:
        # The top-level list is the active hero's authoritative HUD/model
        # snapshot. Other heroes retain their own model skill list.
        if hero.get("id") == state.get("activeHeroId"):
            active_skill = next(
                (
                    skill
                    for skill in state.get("skills", [])
                    if isinstance(skill, dict)
                    and skill.get("typeId") == skill_type_id
                ),
                None,
            )
            if active_skill is not None:
                return active_skill
        return next(
            (
                skill
                for skill in hero.get("skills", [])
                if isinstance(skill, dict)
                and skill.get("typeId") == skill_type_id
            ),
            None,
        )

    results: list[bool] = []
    for condition in requested:
        if not isinstance(condition, dict):
            return False
        hero_type_id = condition.get("heroTypeId")
        skill_type_id = condition.get("skillTypeId")
        living = [hero for hero in heroes if hero.get("dead") is not True]
        hero = next(
            (
                candidate
                for candidate in living
                if candidate.get("typeId") == hero_type_id
                or stable_type_id(candidate) == hero_type_id
            ),
            None,
        )
        # Runtime/form TypeIds may differ from the stable identity saved by the
        # editor. An exact skill TypeId is a safe final identity link.
        if hero is None:
            hero = next(
                (
                    candidate
                    for candidate in living
                    if skill_for_hero(candidate, skill_type_id) is not None
                ),
                None,
            )
        skill = skill_for_hero(hero, skill_type_id) if hero is not None else None
        cooldown = skill.get("cooldown") if skill else None
        if (
            not isinstance(cooldown, int)
            or isinstance(cooldown, bool)
            or cooldown < 0
        ):
            results.append(False)
            continue
        lower = condition.get("turnsAtLeast")
        upper = condition.get("turnsAtMost")
        matched = True
        if isinstance(lower, int) and cooldown < lower:
            matched = False
        if isinstance(upper, int) and cooldown > upper:
            matched = False
        results.append(matched)
    return any(results) if mode == "any" else all(results)


def _state_scoped_to_boss(
    state: dict[str, Any], selected: dict[str, Any]
) -> dict[str, Any]:
    actor_id = selected.get("id")
    if not isinstance(actor_id, int) or isinstance(actor_id, bool):
        return state
    scoped = dict(state)
    scoped["_conditionBossId"] = actor_id
    if not any(
        boss.get("id") == actor_id
        for boss in state_entities(state, "bosses")
    ):
        scoped["bosses"] = [*state_entities(state, "bosses"), selected]
    return scoped


def states_for_rule_targets(
    state: dict[str, Any], action: Any
) -> list[dict[str, Any]]:
    """Return condition scopes in the same order as the action's targets.

    A Hydra priority selector is a search order, not one fixed target. Each
    legal head must therefore get a chance to satisfy target-bound conditions;
    otherwise a protected first head incorrectly blocks a later eligible one.
    """
    if not isinstance(action, dict):
        return [state]
    selector = action.get("target")
    if isinstance(selector, str):
        selector = {"type": selector}
    if not isinstance(selector, dict):
        return [state]
    selector_type = selector.get("type")
    bosses = [
        boss for boss in state_entities(state, "bosses")
        if boss.get("dead") is not True
    ]
    # Scope target-dependent conditions to the same legal target set that the
    # selected skill will use.  This prevents a preferred Hydra identity from
    # satisfying a condition when that head cannot actually be attacked and
    # the final action would fall through to another head.
    skill = select_skill(action, state) if action.get("type") == "cast" else None
    valid_target_ids = {
        value
        for value in (skill.get("validTargetIds", []) if skill else [])
        if isinstance(value, int) and not isinstance(value, bool)
    }
    if valid_target_ids:
        bosses = [boss for boss in bosses if boss.get("id") in valid_target_ids]
    selected_targets: list[dict[str, Any]] = []
    if selector_type == "devouringHead":
        devouring_ids = hydra_devouring_head_ids(state)
        selected = next(
            (
                boss for boss in bosses
                if hydra_head_is_devouring(boss) or boss.get("id") in devouring_ids
            ),
            None,
        )
        if selected is None:
            unresolved_ids = sorted(
                devouring_ids & valid_target_ids
                if valid_target_ids
                else devouring_ids
            )
            if unresolved_ids:
                selected = {
                    "id": unresolved_ids[0],
                    "isDevouring": True,
                    "effects": [],
                }
        if selected is not None:
            selected_targets.append(selected)
    elif selector_type in {"exposedNeck", "lowestDefenseBoss"}:
        # Lowest current defence first; each candidate gets its chance to
        # satisfy the rule's target conditions before the rule is skipped.
        selected_targets.extend(sorted(
            (
                boss for boss in bosses
                if selector_type == "lowestDefenseBoss" or hydra_head_is_exposed_neck(boss)
            ),
            key=hydra_defence_sort_key,
        ))
    elif selector_type == "lowestHpBoss":
        selected = min(
            bosses,
            key=lambda boss: boss.get("healthPct")
            if isinstance(boss.get("healthPct"), (int, float))
            else 101,
            default=None,
        )
        if selected is not None:
            selected_targets.append(selected)
    elif selector_type == "hydraHeadPriority":
        selected_targets.extend(hydra_priority_targets(selector, bosses))
    elif selector_type == "hydraHeadSlot":
        # Legacy rules used an unstable visual slot.  Keep them safe by
        # treating the old selector as a loose lowest-health fallback.
        selected_targets.extend(
            hydra_priority_targets(
                {"type": "hydraHeadPriority", "fallback": "lowestHp"},
                bosses,
            )
        )
    if not selected_targets:
        return [state]
    return [_state_scoped_to_boss(state, selected) for selected in selected_targets]


def state_for_rule_target(
    state: dict[str, Any], action: Any
) -> dict[str, Any]:
    return states_for_rule_targets(state, action)[0]


def trial_status_by_id(state: dict[str, Any]) -> dict[int, dict[str, Any]]:
    boss = current_boss(state)
    result: dict[int, dict[str, Any]] = {}
    if not boss:
        return result
    for trial in boss.get("challenges", []):
        if not isinstance(trial, dict):
            continue
        trial_id = trial.get("id")
        if isinstance(trial_id, int):
            result[trial_id] = trial
    return result


def configured_trial_ids(value: Any) -> tuple[int, ...]:
    result: list[int] = []
    for item in as_list(value) if value is not None else []:
        trial_id = item.get("id") if isinstance(item, dict) else item
        if (
            isinstance(trial_id, int)
            and not isinstance(trial_id, bool)
            and trial_id > 0
            and trial_id not in result
        ):
            result.append(trial_id)
    return tuple(result)


def objective_trial_ids(
    config: dict[str, Any], state: dict[str, Any]
) -> tuple[int, ...]:
    """Return selected mandatory trials in prerequisite-first order."""
    objectives = config.get("objectives", {})
    if not isinstance(objectives, dict):
        objectives = {}
    configured_mandatory_ids = configured_trial_ids(
        objectives.get("mandatoryTrials", objectives.get("mandatoryTrialIds", []))
    )
    statuses = trial_status_by_id(state)
    mandatory_order: list[int] = []
    visiting: set[int] = set()

    def add_trial_with_prerequisites(trial_id: int) -> None:
        if trial_id in mandatory_order or trial_id in visiting:
            return
        visiting.add(trial_id)
        prerequisites = configured_trial_ids(
            statuses.get(trial_id, {}).get("requiredPrerequisiteTrialIds", [])
        )
        for prerequisite_id in prerequisites:
            add_trial_with_prerequisites(prerequisite_id)
        visiting.discard(trial_id)
        if trial_id not in mandatory_order:
            mandatory_order.append(trial_id)

    for configured_id in configured_mandatory_ids:
        add_trial_with_prerequisites(configured_id)
    return tuple(mandatory_order)


def evaluate_objectives(
    config: dict[str, Any], state: dict[str, Any]
) -> ObjectiveReport:
    objectives = config.get("objectives", {})
    if not isinstance(objectives, dict):
        objectives = {}
    statuses = trial_status_by_id(state)
    mandatory_ids = objective_trial_ids(config, state)
    completed = tuple(
        trial_id
        for trial_id in mandatory_ids
        if statuses.get(trial_id, {}).get("completed") is True
    )
    missing = tuple(trial_id for trial_id in mandatory_ids if trial_id not in completed)
    boss_turn = state.get("chimera", {}).get("turnCount")

    def explicitly_or_deadline_impossible(trial_id: int) -> bool:
        status = statuses.get(trial_id, {})
        if status.get("possible") is False or status.get("impossible") is True:
            return True
        deadline = status.get("lastEligibleBossTurn")
        return (
            isinstance(boss_turn, int)
            and not isinstance(boss_turn, bool)
            and isinstance(deadline, int)
            and not isinstance(deadline, bool)
            and boss_turn > deadline
        )

    # Fail closed: only runtime-published impossibility or an already-expired
    # runtime-published deadline may trigger a free regroup. A form transition,
    # missing progress, or a guessed damage forecast is not enough.
    impossible = tuple(
        trial_id
        for trial_id in missing
        if explicitly_or_deadline_impossible(trial_id)
    )
    battle = state.get("battle", {})
    damage = battle.get("currentDamage", 0)
    minimum_damage = objectives.get("minimumDamage", 0)
    return ObjectiveReport(
        mandatory_trial_ids=mandatory_ids,
        completed_trial_ids=completed,
        missing_trial_ids=missing,
        impossible_trial_ids=impossible,
        current_damage=float(damage) if isinstance(damage, (int, float)) else 0.0,
        minimum_damage=(
            float(minimum_damage)
            if isinstance(minimum_damage, (int, float))
            else 0.0
        ),
    )


def match_effect_condition(
    entity: dict[str, Any] | None,
    required: Any,
    *,
    missing: bool,
) -> bool:
    if entity is None:
        return False
    actual = effects_of(entity)
    wanted = {str(value) for value in as_list(required)}
    if not wanted:
        return False
    return wanted.isdisjoint(actual) if missing else wanted.issubset(actual)


def effect_matches(effect: dict[str, Any], selector: Any) -> bool:
    if isinstance(selector, (str, int)):
        selector = {"kind": selector}
    if not isinstance(selector, dict):
        return False
    if not selector:
        return False
    wanted_kind = selector.get("kind")
    if wanted_kind is not None and str(wanted_kind) not in {
        str(effect.get("effectKind")),
        str(effect.get("effectKindId")),
    }:
        return False
    wanted_type = selector.get("effectTypeId")
    if wanted_type is not None and effect.get("effectTypeId") != wanted_type:
        return False
    turns_left = effect.get("turnsLeft")
    for key, comparison in (
        ("turnsAtLeast", lambda actual, wanted: actual >= wanted),
        ("turnsAtMost", lambda actual, wanted: actual <= wanted),
    ):
        if key not in selector:
            continue
        wanted_turns = selector[key]
        if (
            not isinstance(turns_left, int)
            or isinstance(turns_left, bool)
            or not isinstance(wanted_turns, int)
            or isinstance(wanted_turns, bool)
            or wanted_turns < 0
            or not comparison(turns_left, wanted_turns)
        ):
            return False
    producer_id = selector.get("producerId")
    if producer_id is not None and effect.get("producerId") != producer_id:
        return False
    return True


def entity_has_effect(entity: dict[str, Any] | None, selector: Any) -> bool:
    if entity is None:
        return False
    return any(
        isinstance(effect, dict) and effect_matches(effect, selector)
        for effect in entity.get("effects", [])
    )


def effect_count(entity: dict[str, Any] | None) -> int:
    if entity is None:
        return 0
    return sum(isinstance(effect, dict) for effect in entity.get("effects", []))


# The agent exposes the game's effect-kind ID for live effects. RAID keeps
# ordinary buffs in the 2xxx range and debuffs in the 3xxx range. Type-ID
# fallbacks cover saved capability data and older captures that did not retain
# the kind ID correctly.
BUFF_EFFECT_TYPE_IDS = frozenset(
    {
        50, 60, 91, 100, 120, 121, 140, 141, 160, 161, 220, 221, 240,
        241, 260, 261, 280, 310, 320, 370, 410, 411, 480, 481, 511, 600,
        610, 620, 650, 670, 710, 711, 760, 780, 840, 870, 880, 991,
    }
)
DEBUFF_EFFECT_TYPE_IDS = frozenset(
    {
        10, 20, 30, 40, 70, 80, 81, 110, 130, 131, 150, 151, 170, 171,
        230, 231, 250, 251, 270, 271, 290, 350, 351, 431, 440, 460, 470,
        490, 491, 500, 630, 640, 720, 721, 740, 860, 930, 940,
    }
)


def effect_polarity(effect: dict[str, Any] | None) -> str | None:
    if not isinstance(effect, dict):
        return None
    effect_kind_id = effect.get("effectKindId")
    if isinstance(effect_kind_id, int) and not isinstance(effect_kind_id, bool):
        if 2_000 <= effect_kind_id < 3_000:
            return "buff"
        if 3_000 <= effect_kind_id < 4_000:
            return "debuff"
    effect_type_id = effect.get("effectTypeId")
    if isinstance(effect_type_id, int) and not isinstance(effect_type_id, bool):
        if effect_type_id in BUFF_EFFECT_TYPE_IDS:
            return "buff"
        if effect_type_id in DEBUFF_EFFECT_TYPE_IDS:
            return "debuff"
    return None


def buff_count(entity: dict[str, Any] | None) -> int:
    if entity is None:
        return 0
    return sum(
        effect_polarity(effect) == "buff"
        for effect in entity.get("effects", [])
        if isinstance(effect, dict)
    )


def debuff_count(entity: dict[str, Any] | None) -> int:
    if entity is None:
        return 0
    return sum(
        effect_polarity(effect) == "debuff"
        for effect in entity.get("effects", [])
        if isinstance(effect, dict)
    )


def current_stage_rotation_index(state: dict[str, Any]) -> int | None:
    stage_id = state.get("chimeraStageId")
    catalog = state.get("trialCatalog")
    if not isinstance(stage_id, int) or not isinstance(catalog, dict):
        return None
    for difficulty in catalog.get("difficulties", []):
        if not isinstance(difficulty, dict):
            continue
        stage_ids = difficulty.get("stageIds", [])
        if stage_id in stage_ids:
            return stage_ids.index(stage_id)
    return None


def turns_until_form_change(state: dict[str, Any]) -> int | None:
    identity = state.get("rotationIdentity")
    metadata = identity.get("metadata") if isinstance(identity, dict) else None
    interval = metadata.get("turnsBetweenForms") if isinstance(metadata, dict) else None
    if not isinstance(interval, int) or interval <= 0:
        interval = FIXED_CHIMERA_FORM_INTERVAL
    turn_count = state.get("chimera", {}).get("turnCount")
    if (
        not isinstance(turn_count, int)
        or turn_count < 0
    ):
        return None
    elapsed = turn_count % interval
    if turn_count == 0:
        return interval
    return 0 if elapsed == 0 else interval - elapsed


def canonical_chimera_form(value: Any) -> Any:
    if isinstance(value, str) and value.casefold() in {"snake", "viper"}:
        return "Snake"
    return value


def champion_type_id(value: Any) -> Any:
    """The champion behind a hero type id: battles and rosters report the base id
    plus the ascension level (1-6), while a rule may hold only the base id (a
    champion the catalog has not yet seen in a battle) or an id from before the
    champion ascended."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value % 10 <= 6:
        return value - value % 10
    return value


def next_chimera_form(state: dict[str, Any]) -> str | None:
    identity = state.get("rotationIdentity")
    metadata = identity.get("metadata") if isinstance(identity, dict) else None
    interval = metadata.get("turnsBetweenForms") if isinstance(metadata, dict) else None
    if not isinstance(interval, int) or interval <= 0:
        interval = FIXED_CHIMERA_FORM_INTERVAL
    turn_count = state.get("chimera", {}).get("turnCount")
    if not isinstance(turn_count, int) or turn_count < 0:
        return None
    phase_index = (
        0
        if turn_count == 0
        else ((turn_count - 1) // interval) % len(FIXED_CHIMERA_FORM_CYCLE)
    )
    return FIXED_CHIMERA_FORM_CYCLE[
        (phase_index + 1) % len(FIXED_CHIMERA_FORM_CYCLE)
    ]


def selected_ally(
    heroes: list[dict[str, Any]], selector: dict[str, Any]
) -> dict[str, Any] | None:
    actor_id = selector.get("actorId")
    hero_type_id = selector.get("heroTypeId")
    if actor_id is None and hero_type_id is None:
        return None
    return next(
        (
            hero
            for hero in heroes
            if hero.get("dead") is not True
            and (actor_id is None or hero.get("id") == actor_id)
            and (hero_type_id is None or hero.get("typeId") == hero_type_id)
        ),
        None,
    )


def match_effect_conditions(
    required: Any,
    boss: dict[str, Any] | None,
    bosses: list[dict[str, Any]],
    heroes: list[dict[str, Any]],
    mode: Any = "all",
) -> bool:
    """Match the unified UI effect-condition list with explicit group logic."""
    if mode not in {"all", "any"} or not isinstance(required, list) or not required:
        return False
    results: list[bool] = []
    for condition in required:
        if not isinstance(condition, dict):
            return False
        target = condition.get("target")
        presence = condition.get("presence")
        selector = condition.get("effect")
        if target not in {
            "boss", "bossPriority", "bossAny", "bossAll", "ally"
        } or presence not in {"has", "missing"}:
            return False
        if not isinstance(selector, dict) or not selector:
            return False
        if target == "ally":
            entity = selected_ally(heroes, condition)
            if entity is None:
                return False
            present = entity_has_effect(entity, selector)
            results.append(present if presence == "has" else not present)
            continue
        if target in {"boss", "bossPriority"}:
            if boss is None:
                return False
            present = entity_has_effect(boss, selector)
            results.append(present if presence == "has" else not present)
            continue
        living_bosses = [item for item in bosses if item.get("dead") is not True]
        if not living_bosses:
            return False
        presence_results = [
            entity_has_effect(entity, selector) if presence == "has"
            else not entity_has_effect(entity, selector)
            for entity in living_bosses
        ]
        results.append(
            all(presence_results) if target == "bossAll" else any(presence_results)
        )
    return any(results) if mode == "any" else all(results)


def annotate_team_positions(
    state: dict[str, Any], lifecycle: dict[str, Any] | None
) -> None:
    """Attach stable 1-based preparation slots to live battle hero entities."""
    if not isinstance(lifecycle, dict):
        return
    screen = lifecycle.get("screen")
    section = lifecycle.get("battle" if screen == "battle" else "selection")
    if not isinstance(section, dict):
        return
    type_ids = section.get("heroTypeIds")
    expected_team_size = 6 if state.get("bossMode") == "hydra" else 5
    if not isinstance(type_ids, list) or len(type_ids) != expected_team_size:
        return
    normalized = [
        value
        for value in type_ids
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
    ]
    if len(normalized) != expected_team_size:
        return
    state["teamHeroTypeIds"] = normalized
    instance_ids = section.get("heroIds")
    if isinstance(instance_ids, list) and len(instance_ids) == expected_team_size:
        state["teamHeroInstanceIds"] = list(instance_ids)

    heroes = state_entities(state, "heroes")
    assigned: set[int] = set()
    for position, type_id in enumerate(normalized, 1):
        hero = next(
            (
                item
                for item in heroes
                if id(item) not in assigned and item.get("typeId") == type_id
            ),
            None,
        )
        if hero is not None:
            hero["teamPosition"] = position
            assigned.add(id(hero))


def select_transform_skill(
    state: dict[str, Any], action: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Return the current form's ready self-targeting metamorph toggle."""
    if state.get("activeHeroIsMetamorph") is not True:
        return None
    active_hero_id = state.get("activeHeroId")
    if not isinstance(active_hero_id, int):
        return None
    candidates = [
        skill
        for skill in state.get("skills", [])
        if isinstance(skill, dict)
        and skill.get("ready") is True
        and skill.get("passive") is not True
        and skill.get("blocked") is not True
        and isinstance(skill.get("slot"), int)
        and skill["slot"] >= 4
        and active_hero_id in skill.get("validTargetIds", [])
        and (
            not isinstance(action, dict)
            or "skillTypeId" not in action
            or skill.get("typeId") == action.get("skillTypeId")
        )
        and (
            not isinstance(action, dict)
            or "skillSlot" not in action
            or skill.get("slot") == action.get("skillSlot")
        )
    ]
    return max(candidates, key=lambda skill: skill["slot"], default=None)


def configured_skill_form_index(action: Any) -> int | None:
    """Return the Mythical form that owns a configured non-transform skill."""
    if not isinstance(action, dict):
        return None
    value = action.get("formIndex")
    return (
        value
        if isinstance(value, int)
        and not isinstance(value, bool)
        and value in {0, 1}
        else None
    )


def automatic_mythic_form_switch_decision(
    name: str,
    configured_action: dict[str, Any],
    state: dict[str, Any],
    *,
    desired_form_index: int | None = None,
) -> Decision | None:
    """Switch forms once before a configured skill that belongs to the other form."""
    desired_form = (
        desired_form_index
        if desired_form_index in {0, 1}
        else configured_skill_form_index(configured_action)
    )
    current_form = state.get("activeHeroFormIndex")
    if (
        desired_form not in {0, 1}
        or current_form not in {0, 1}
        or current_form == desired_form
        or state.get("activeHeroIsMetamorph") is not True
        or state.get("_mythicAutoFormSwitchBlocked") is True
    ):
        return None
    transform_skill = select_transform_skill(state)
    if transform_skill is None:
        return None
    target = select_target({"type": "self"}, transform_skill, state)
    if target is None:
        return None
    followup_action = {
        **configured_action,
        "type": "cast",
        "formIndex": desired_form,
    }
    form_label = "变形形态" if desired_form == 1 else "原始形态"
    return Decision(
        rule=f"{name} · 自动切换至{form_label}",
        skill=transform_skill,
        target_id=target[0],
        target_label=target[1],
        mythic_followup_rule=name,
        mythic_followup_action=followup_action,
        mythic_followup_form_index=desired_form,
    )


def pending_mythic_followup_decision(
    runtime_state: dict[str, Any], state: dict[str, Any]
) -> Decision | None:
    """Finish the configured skill immediately after an automatic form switch."""
    intent = runtime_state.get("mythicSkillFollowup")
    if not isinstance(intent, dict):
        return None
    active_hero_id = state.get("activeHeroId")
    if active_hero_id != intent.get("activeHeroId"):
        runtime_state.pop("mythicSkillFollowup", None)
        return None
    desired_form = intent.get("formIndex")
    if state.get("activeHeroFormIndex") != desired_form:
        runtime_state.pop("mythicSkillFollowup", None)
        state["_mythicAutoFormSwitchBlocked"] = True
        return None
    action = intent.get("action")
    name = intent.get("rule")
    if not isinstance(action, dict) or not isinstance(name, str):
        runtime_state.pop("mythicSkillFollowup", None)
        return None
    decision = decision_from_action(name, action, state)
    if decision is None:
        # The inactive form's cooldown/targets are not visible until after the
        # switch. If the requested skill is still unusable, abandon this one
        # attempt and let same-form/later rules continue without ping-ponging.
        runtime_state.pop("mythicSkillFollowup", None)
        state["_mythicAutoFormSwitchBlocked"] = True
        return None
    return Decision(
        rule=decision.rule,
        skill=decision.skill,
        target_id=decision.target_id,
        target_label=decision.target_label,
        capability_probe=decision.capability_probe,
        trial_id=decision.trial_id,
        consumes_mythic_followup=True,
    )


def effect_count_checks(condition: dict, state: dict) -> list[dict]:
    """Count observed slots per entity, without pooling targets or deduplicating poisons."""
    try:
        validate_effect_count_condition(condition, path="effectCount")
    except ValueError:
        return []
    target = condition["target"]
    if target == "ally":
        entities = [hero for hero in state_entities(state, "heroes")
                    if hero.get("typeId") == condition["heroTypeId"] and hero.get("dead") is not True]
        position = condition.get("teamPosition")
        if position is not None:
            positioned = [hero for hero in entities if hero.get("teamPosition") == position]
            if positioned:
                entities = positioned
            elif any("teamPosition" in hero for hero in entities):
                entities = []
        # Duplicate copies require an observed preparation position.
        if len(entities) != 1:
            entities = []
    elif target in {"boss", "bossPriority"}:
        boss = current_boss(state)
        entities = [boss] if boss and boss.get("dead") is not True else []
    else:
        entities = [boss for boss in state_entities(state, "bosses") if boss.get("dead") is not True]
    checks = []
    for entity in entities:
        observed = isinstance(entity.get("effects"), list)
        buffs = buff_count(entity) if observed else None
        debuffs = debuff_count(entity) if observed else None
        total = effect_count(entity) if observed else None
        count = {"all": total, "buff": buffs, "debuff": debuffs}[condition["polarity"]]
        passed = count is not None and (
            "countAtLeast" not in condition or count >= condition["countAtLeast"]
        ) and ("countAtMost" not in condition or count <= condition["countAtMost"])
        checks.append({"entityId": entity.get("id"), "name": entity.get("name"),
                       "observed": observed, "buffs": buffs, "debuffs": debuffs,
                       "other": total - buffs - debuffs if observed else None,
                       "polarity": condition["polarity"], "count": count,
                       "countAtLeast": condition.get("countAtLeast"),
                       "countAtMost": condition.get("countAtMost"), "passed": passed})
    return checks


def match_condition_tree(
    node: Any,
    state: dict[str, Any],
    *,
    depth: int = 0,
    counter: list[int] | None = None,
) -> bool:
    """Evaluate a bounded nested AND/OR tree of visual condition leaves."""
    if counter is None:
        counter = [0]
    counter[0] += 1
    if (
        counter[0] > MAX_CONDITION_TREE_NODES
        or depth > MAX_CONDITION_TREE_DEPTH
        or not isinstance(node, dict)
    ):
        return False
    node_type = node.get("type")
    matched = False
    if node_type == "group":
        operator = node.get("operator")
        children = node.get("children")
        if operator not in {"all", "any"} or not isinstance(children, list) or not children:
            return False
        results = [
            match_condition_tree(
                child,
                state,
                depth=depth + 1,
                counter=counter,
            )
            for child in children
        ]
        matched = all(results) if operator == "all" else any(results)
    elif node_type == "effect":
        matched = match_effect_conditions(
            [node],
            current_boss(state),
            state_entities(state, "bosses"),
            state_entities(state, "heroes"),
        )
    elif node_type == "effectCount":
        checks = effect_count_checks(node, state)
        if not checks or any(not check["observed"] for check in checks):
            return False
        matched = (all(check["passed"] for check in checks) if node.get("target") == "bossAll"
                   else any(check["passed"] for check in checks))
    elif node_type == "skillCooldown":
        matched = match_skill_cooldown_conditions([node], state)
    elif node_type == "heroState":
        hero_type_id = node.get("heroTypeId")
        team_position = node.get("teamPosition")
        candidates = [
            hero
            for hero in state_entities(state, "heroes")
            if hero.get("typeId") == hero_type_id
        ]
        if isinstance(team_position, int) and not isinstance(team_position, bool):
            positioned = [
                hero
                for hero in candidates
                if hero.get("teamPosition") == team_position
            ]
            # Older/partial live snapshots may not expose preparation slots.
            # A unique type identity is still safe; duplicate copies require
            # the exact annotated slot to avoid guessing the wrong champion.
            if positioned:
                candidates = positioned
            elif len(candidates) != 1:
                candidates = []
        desired_state = node.get("state")
        matched = bool(candidates) and any(
            (hero.get("dead") is True) == (desired_state == "dead")
            for hero in candidates
        )
    else:
        return False
    return not matched if node.get("negate") is True else matched


def _rotation_identity_value(state: dict[str, Any], key: str) -> Any:
    identity = state.get("rotationIdentity")
    return identity.get(key) if isinstance(identity, dict) else None


# What each condition key of a rule compares, read only when a rule tests it:
# matches() runs for every rule at every decision of a simulated battle.
_EQUALITY_FIELDS: dict[str, Callable[[dict[str, Any], dict[str, Any], dict[str, Any], Any], Any]] = {
    "form": lambda state, battle, chimera, boss: chimera.get("currentForm"),
    "activeHeroTypeId": lambda state, battle, chimera, boss: state.get("activeHeroTypeId"),
    "activeHeroFormIndex": lambda state, battle, chimera, boss: state.get("activeHeroFormIndex"),
    "activeHeroIsMetamorph": lambda state, battle, chimera, boss: state.get("activeHeroIsMetamorph"),
    "activeHeroIsTransformed": lambda state, battle, chimera, boss: state.get("activeHeroIsTransformed"),
    "transformationReady": lambda state, battle, chimera, boss: select_transform_skill(state) is not None,
    "round": lambda state, battle, chimera, boss: battle.get("round"),
    "turn": lambda state, battle, chimera, boss: battle.get("turn"),
    "playerTurnCount": lambda state, battle, chimera, boss: battle.get("playerTurnCount"),
    "chimeraTurnCount": lambda state, battle, chimera, boss: chimera.get("turnCount"),
    "activeHeroTurnCount": lambda state, battle, chimera, boss: state.get("activeHeroTurnCount"),
    "targetHeadTypeId": lambda state, battle, chimera, boss: canonical_hydra_head_type_id(boss) if boss else None,
    "targetHeadState": lambda state, battle, chimera, boss: boss.get("headState") if boss else None,
    "allianceDifficultyId": lambda state, battle, chimera, boss: state.get("allianceChimeraDifficultyId"),
    "chimeraStageId": lambda state, battle, chimera, boss: state.get("chimeraStageId"),
    "stageRotationIndex": lambda state, battle, chimera, boss: current_stage_rotation_index(state),
    "nextForm": lambda state, battle, chimera, boss: next_chimera_form(state),
    "catalogFingerprint": lambda state, battle, chimera, boss: _rotation_identity_value(state, "catalogFingerprint"),
    "trialDefinitionFingerprint": lambda state, battle, chimera, boss: _rotation_identity_value(
        state, "trialDefinitionFingerprint"),
    "rewardRotationFingerprint": lambda state, battle, chimera, boss: _rotation_identity_value(
        state, "rewardRotationFingerprint"),
    "attributeRotationFingerprint": lambda state, battle, chimera, boss: _rotation_identity_value(
        state, "attributeRotationFingerprint"),
}


def _at_least(actual: Any, wanted: Any) -> bool:
    return actual >= wanted


def _at_most(actual: Any, wanted: Any) -> bool:
    return actual <= wanted


def _below(actual: Any, wanted: Any) -> bool:
    return actual < wanted


# key -> (value(state, battle, chimera, heroes, bosses, active, boss), comparison with the rule's number)
_COMPARISONS: dict[str, tuple[Callable[..., Any], Callable[[Any, Any], bool]]] = {
    "turnAtLeast": (lambda state, battle, chimera, heroes, bosses, active, boss: battle.get("turn"), _at_least),
    "turnAtMost": (lambda state, battle, chimera, heroes, bosses, active, boss: battle.get("turn"), _at_most),
    "chimeraTurnAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: chimera.get("turnCount"), _at_least),
    "chimeraTurnAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: chimera.get("turnCount"), _at_most),
    "activeHeroHpPctBelow": (
        lambda state, battle, chimera, heroes, bosses, active, boss: active.get("healthPct") if active else None,
        _below),
    "bossHpPctBelow": (
        lambda state, battle, chimera, heroes, bosses, active, boss: boss.get("healthPct") if boss else None, _below),
    "currentDamageAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: battle.get("currentDamage"), _at_least),
    "currentDamageBelow": (
        lambda state, battle, chimera, heroes, bosses, active, boss: battle.get("currentDamage"), _below),
    "hydraHeadCountAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            item.get("dead") is not True for item in bosses), _at_least),
    "hydraHeadCountAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            item.get("dead") is not True for item in bosses), _at_most),
    "devouringHeadsAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            hydra_head_is_devouring(item) for item in bosses), _at_least),
    "exposedNecksAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            hydra_head_is_exposed_neck(item) for item in bosses), _at_least),
    "targetHeadDigestionTurnsAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: boss.get("digestionTurns") if boss else None,
        _at_least),
    "targetHeadDigestionTurnsAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: boss.get("digestionTurns") if boss else None,
        _at_most),
    "bossEffectSlotsAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: effect_count(boss), _at_least),
    "bossEffectSlotsAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: effect_count(boss), _at_most),
    "activeHeroEffectSlotsAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: effect_count(active), _at_least),
    "activeHeroEffectSlotsAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: effect_count(active), _at_most),
    "anyAllyEffectSlotsAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: max(
            (effect_count(hero) for hero in heroes), default=0), _at_least),
    "allAlliesEffectSlotsAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: max(
            (effect_count(hero) for hero in heroes), default=0), _at_most),
    "deadAlliesAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            hero.get("dead") is True for hero in heroes), _at_least),
    "livingAlliesAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: sum(
            hero.get("dead") is not True for hero in heroes), _at_least),
    "turnsUntilFormChangeAtLeast": (
        lambda state, battle, chimera, heroes, bosses, active, boss: turns_until_form_change(state), _at_least),
    "turnsUntilFormChangeAtMost": (
        lambda state, battle, chimera, heroes, bosses, active, boss: turns_until_form_change(state), _at_most),
}

# The conditions on trial states, all read from the Boss's trial list.
_TRIAL_CONDITION_KEYS = frozenset({
    "completedTrialsAll", "completedTrialsAny", "incompleteTrialsAll", "startedTrialsAll", "startedTrialsAny",
    "activeTrialsAll", "activeTrialsAny", "eligibleTrialsAll", "eligibleTrialsAny", "lockedTrialsAny",
    "possibleTrialsAll", "impossibleTrialsAny", "trialProgressAtLeast", "trialProgressBelow"})


def matches(when: dict[str, Any], state: dict[str, Any]) -> bool:
    if not isinstance(when, dict) or any(
        not isinstance(key, str) or key not in SUPPORTED_CONDITION_KEYS
        for key in when
    ):
        return False
    # Most rules name another champion: settle those before reading anything else.
    if "activeHeroTypeId" in when and champion_type_id(state.get("activeHeroTypeId")) not in [
        champion_type_id(value) for value in as_list(when["activeHeroTypeId"])
    ]:
        return False
    battle = state.get("battle", {})
    chimera = state.get("chimera", {})
    heroes = state_entities(state, "heroes")
    bosses = state_entities(state, "bosses")
    active = next(
        (hero for hero in heroes if hero.get("id") == state.get("activeHeroId")),
        None,
    )
    boss = current_boss(state)

    for key in when:
        read = _EQUALITY_FIELDS.get(key)
        if read is None:
            continue
        actual = read(state, battle, chimera, boss)
        expected = as_list(when[key])
        if key in {"form", "nextForm"}:
            actual = canonical_chimera_form(actual)
            expected = [canonical_chimera_form(value) for value in expected]
        elif key == "activeHeroTypeId":
            actual = champion_type_id(actual)
            expected = [champion_type_id(value) for value in expected]
        if actual not in expected:
            return False

    for key in when:
        comparison = _COMPARISONS.get(key)
        if comparison is None:
            continue
        read, operation = comparison
        actual = read(state, battle, chimera, heroes, bosses, active, boss)
        wanted = when[key]
        if (
            not isinstance(actual, (int, float))
            or isinstance(actual, bool)
            or not isinstance(wanted, (int, float))
            or isinstance(wanted, bool)
            or not operation(actual, wanted)
        ):
            return False

    if "anyAllyHpPctBelow" in when:
        threshold = when["anyAllyHpPctBelow"]
        if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
            return False
        if not any(
            isinstance(hero.get("healthPct"), (int, float))
            and hero["healthPct"] < threshold
            and not hero.get("dead", False)
            for hero in heroes
        ):
            return False

    effect_checks = (
        ("bossHasEffects", boss, False),
        ("bossMissingEffects", boss, True),
        ("activeHeroHasEffects", active, False),
        ("activeHeroMissingEffects", active, True),
    )
    for key, entity, missing in effect_checks:
        if key in when and not match_effect_condition(
            entity, when[key], missing=missing
        ):
            return False

    detailed_effect_checks = (
        ("bossHasEffect", boss, False),
        ("bossMissingEffect", boss, True),
        ("activeHeroHasEffect", active, False),
        ("activeHeroMissingEffect", active, True),
    )
    for key, entity, missing in detailed_effect_checks:
        if key not in when:
            continue
        present = entity_has_effect(entity, when[key])
        if present == missing:
            return False

    living_heroes = [hero for hero in heroes if hero.get("dead") is not True]
    for key, mode in (
        ("anyAllyHasEffect", "any_has"),
        ("anyAllyMissingEffect", "any_missing"),
        ("allAlliesHaveEffect", "all_have"),
    ):
        if key not in when:
            continue
        selector = when[key]
        if not living_heroes:
            return False
        presence = [entity_has_effect(hero, selector) for hero in living_heroes]
        if mode == "any_has" and not any(presence):
            return False
        if mode == "any_missing" and all(presence):
            return False
        if mode == "all_have" and not all(presence):
            return False

    for key, missing in (
        ("allyHasEffect", False),
        ("allyMissingEffect", True),
    ):
        requested = when.get(key)
        if requested is None:
            continue
        if not isinstance(requested, dict):
            return False
        ally = selected_ally(heroes, requested)
        effect_selector = requested.get("effect")
        if ally is None or effect_selector is None:
            return False
        present = entity_has_effect(ally, effect_selector)
        if present == missing:
            return False

    if "effectConditions" in when and not match_effect_conditions(
        when["effectConditions"],
        boss,
        bosses,
        heroes,
        when.get("effectConditionsMode", "all"),
    ):
        return False

    if "skillCooldownConditions" in when and not match_skill_cooldown_conditions(
        when["skillCooldownConditions"],
        state,
        when.get("skillCooldownConditionsMode", "all"),
    ):
        return False

    if "conditionTree" in when and not match_condition_tree(
        when["conditionTree"], state
    ):
        return False

    if (
        "effectConditionsMode" in when and "effectConditions" not in when
    ) or (
        "skillCooldownConditionsMode" in when
        and "skillCooldownConditions" not in when
    ):
        return False

    for key, operation in (
        ("allyEffectSlotsAtLeast", lambda actual, wanted: actual >= wanted),
        ("allyEffectSlotsAtMost", lambda actual, wanted: actual <= wanted),
    ):
        requested = when.get(key)
        if requested is None:
            continue
        if not isinstance(requested, dict):
            return False
        ally = selected_ally(heroes, requested)
        wanted = requested.get("count")
        if (
            ally is None
            or not isinstance(wanted, int)
            or not operation(effect_count(ally), wanted)
        ):
            return False

    if _TRIAL_CONDITION_KEYS.isdisjoint(when):
        return True
    trials = trial_status_by_id(state)
    completed_ids = {
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("completed") is True
    }
    started_ids = {
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("started") is True
    }
    active_ids = {
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("activeInChain") is True
        and trial.get("completed") is not True
    }
    eligible_ids = {
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("eligibleNow") is True
        and trial.get("completed") is not True
    }
    locked_ids = {
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("chainState") == "locked"
    }
    set_checks = (
        ("completedTrialsAll", completed_ids, "all"),
        ("completedTrialsAny", completed_ids, "any"),
        ("incompleteTrialsAll", completed_ids, "none"),
        ("startedTrialsAll", started_ids, "all"),
        ("startedTrialsAny", started_ids, "any"),
        ("activeTrialsAll", active_ids, "all"),
        ("activeTrialsAny", active_ids, "any"),
        ("eligibleTrialsAll", eligible_ids, "all"),
        ("eligibleTrialsAny", eligible_ids, "any"),
        ("lockedTrialsAny", locked_ids, "any"),
        (
            "possibleTrialsAll",
            {
                trial_id
                for trial_id, trial in trials.items()
                if trial.get("possible") is True or trial.get("completed") is True
            },
            "all",
        ),
        (
            "impossibleTrialsAny",
            {
                trial_id
                for trial_id, trial in trials.items()
                if trial.get("possible") is False
                or trial.get("impossible") is True
            },
            "any",
        ),
    )
    for key, actual, mode in set_checks:
        if key not in when:
            continue
        wanted = set(configured_trial_ids(when[key]))
        if not wanted:
            return False
        if mode == "all" and not wanted.issubset(actual):
            return False
        if mode == "any" and wanted.isdisjoint(actual):
            return False
        if mode == "none" and not wanted.isdisjoint(actual):
            return False

    for key, comparison in (
        ("trialProgressAtLeast", lambda actual, wanted: actual >= wanted),
        ("trialProgressBelow", lambda actual, wanted: actual < wanted),
    ):
        requested = when.get(key)
        if requested is None:
            continue
        if not isinstance(requested, dict):
            return False
        if not requested:
            return False
        for raw_id, threshold in requested.items():
            try:
                trial_id = int(raw_id)
            except (TypeError, ValueError):
                return False
            progress = trials.get(trial_id, {}).get("progressRatio")
            if (
                not isinstance(progress, (int, float))
                or isinstance(progress, bool)
                or not isinstance(threshold, (int, float))
                or isinstance(threshold, bool)
                or not comparison(progress, threshold)
            ):
                return False
    return True


def select_skill(action: dict[str, Any], state: dict[str, Any]) -> dict[str, Any] | None:
    if "skillTypeId" not in action and "skillSlot" not in action:
        return None
    for skill in state.get("skills", []):
        if not isinstance(skill, dict) or not skill.get("ready", False):
            continue
        if "skillTypeId" in action and skill.get("typeId") != action["skillTypeId"]:
            continue
        if "skillSlot" in action and skill.get("slot") != action["skillSlot"]:
            continue
        return skill
    return None


def select_target(
    selector: Any,
    skill: dict[str, Any],
    state: dict[str, Any],
) -> tuple[int, str] | None:
    valid_ordered: list[int] = []
    for value in skill.get("validTargetIds", []):
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and value not in valid_ordered
        ):
            valid_ordered.append(value)
    valid = set(valid_ordered)
    if not valid:
        return None
    if isinstance(selector, str):
        selector = {"type": selector}
    if not isinstance(selector, dict):
        return None

    selector_type = selector.get("type", "boss")
    heroes = state_entities(state, "heroes")
    bosses = state_entities(state, "bosses")
    active_hero_id = state.get("activeHeroId")
    chimera_id = state.get("chimera", {}).get("id")
    devouring_head_ids = hydra_devouring_head_ids(state)

    def unresolved_hydra_target() -> tuple[int, str] | None:
        """Trust the current SkillData target window over a stale boss cache.

        Hydra replaces heads with new battle actors throughout a long fight.
        GetAcceptableTargets is the authoritative legality check used by the
        game, so a generic/automatic target may safely use a legal actor ID
        during the brief interval before its head metadata reaches the snapshot.
        """
        hydra = state.get("hydra")
        if state.get("bossMode") != "hydra" and not (
            isinstance(hydra, dict) and hydra.get("active") is True
        ):
            return None
        hero_ids = {
            item.get("id")
            for item in heroes
            if isinstance(item.get("id"), int)
            and not isinstance(item.get("id"), bool)
        }
        known_boss_ids = {
            item.get("id")
            for item in bosses
            if isinstance(item.get("id"), int)
            and not isinstance(item.get("id"), bool)
        }
        for target_id in valid_ordered:
            if target_id not in hero_ids and target_id not in known_boss_ids:
                return (
                    target_id,
                    ui_text("ctl.hydraTargetUnsynced", targetId=target_id),
                )
        return None

    if selector_type == "auto":
        dead_candidates = [
            item
            for item in heroes
            if item.get("id") in valid and item.get("dead") is True
        ]
        if dead_candidates:
            target = min(
                dead_candidates,
                key=lambda item: int(item.get("teamPosition", 99)),
            )
            return target["id"], ui_text("ctl.reviveTarget", get=target.get('name', target['id']))
        if isinstance(chimera_id, int) and chimera_id in valid:
            return chimera_id, "奇美拉"
        if isinstance(active_hero_id, int) and active_hero_id in valid:
            return active_hero_id, ui_text("ctl.self")
        valid_bosses = [
            item
            for item in bosses
            if item.get("id") in valid and item.get("dead") is not True
        ]
        unresolved_devouring_ids = sorted(
            target_id
            for target_id in devouring_head_ids
            if target_id in valid
            and not any(item.get("id") == target_id for item in valid_bosses)
        )
        if unresolved_devouring_ids:
            target_id = unresolved_devouring_ids[0]
            return target_id, hydra_devouring_target_label(
                state, target_id, ui_text("ctl.devouringHead", targetId=target_id)
            )
        if valid_bosses:
            target = next(
                (
                    item
                    for item in valid_bosses
                    if hydra_head_is_devouring(item)
                    or item.get("id") in devouring_head_ids
                ),
                None,
            )
            if target is None:
                target = next(
                    (
                        item
                        for item in valid_bosses
                        if hydra_head_is_exposed_neck(item)
                    ),
                    None,
                )
            if target is None:
                target = min(
                    valid_bosses,
                    key=lambda item: item.get("healthPct")
                    if isinstance(item.get("healthPct"), (int, float))
                    else 101,
                )
            target_label = target.get("name", "Boss")
            if target.get("id") in devouring_head_ids:
                target_label = hydra_devouring_target_label(
                    state,
                    target["id"],
                    ui_text("ctl.devouringTargetLabel", targetLabel=target_label),
                )
            return target["id"], target_label
        candidates = [
            item
            for item in heroes
            if item.get("id") in valid and not item.get("dead", False)
        ]
        if not candidates:
            return unresolved_hydra_target()
        target = min(
            candidates,
            key=lambda item: item.get("healthPct")
            if isinstance(item.get("healthPct"), (int, float))
            else 101,
        )
        return target["id"], target.get("name", str(target["id"]))
    if selector_type == "boss":
        if isinstance(chimera_id, int) and chimera_id in valid:
            chimera = next(
                (
                    item
                    for item in bosses
                    if item.get("id") == chimera_id
                    and item.get("dead") is not True
                ),
                None,
            )
            if chimera is not None:
                return chimera_id, "奇美拉"
        boss = next(
            (
                item
                for item in bosses
                if item.get("id") in valid and item.get("dead") is not True
            ),
            None,
        )
        return (
            (boss["id"], boss.get("name", "Boss"))
            if boss
            else unresolved_hydra_target()
        )
    if selector_type in {
        "lowestHpBoss",
        "lowestDefenseBoss",
        "devouringHead",
        "exposedNeck",
        "hydraHeadPriority",
        "hydraHeadSlot",
    }:
        candidates = [
            item
            for item in bosses
            if item.get("id") in valid and item.get("dead") is not True
        ]
        if selector_type == "devouringHead":
            candidates = [
                item
                for item in candidates
                if hydra_head_is_devouring(item)
                or item.get("id") in devouring_head_ids
            ]
            if not candidates:
                known_boss_ids = {
                    item.get("id")
                    for item in bosses
                    if isinstance(item.get("id"), int)
                    and not isinstance(item.get("id"), bool)
                }
                unresolved_ids = sorted(
                    target_id
                    for target_id in devouring_head_ids & valid
                    if target_id not in known_boss_ids
                )
                if unresolved_ids:
                    target_id = unresolved_ids[0]
                    return target_id, hydra_devouring_target_label(
                        state, target_id, ui_text("ctl.devouringHead", targetId=target_id)
                    )
        elif selector_type == "exposedNeck":
            candidates = [
                item
                for item in candidates
                if hydra_head_is_exposed_neck(item)
            ]
        elif selector_type == "hydraHeadPriority":
            candidates = hydra_priority_targets(selector, candidates)
        elif selector_type == "hydraHeadSlot":
            candidates = hydra_priority_targets(
                {"type": "hydraHeadPriority", "fallback": "lowestHp"},
                candidates,
            )
        if not candidates:
            return None
        condition_boss_id = state.get("_conditionBossId")
        condition_target = next(
            (
                item
                for item in candidates
                if isinstance(condition_boss_id, int)
                and not isinstance(condition_boss_id, bool)
                and item.get("id") == condition_boss_id
            ),
            None,
        )
        target = (
            condition_target
            or (
                candidates[0]
                if selector_type in {"hydraHeadPriority", "hydraHeadSlot"}
                else min(candidates, key=hydra_defence_sort_key)
                if selector_type in {"exposedNeck", "lowestDefenseBoss"}
                else min(candidates, key=hydra_target_sort_key)
            )
        )
        target_label = target.get("name", f"蛇头 {target['id']}")
        if selector_type == "devouringHead":
            target_label = hydra_devouring_target_label(
                state,
                target["id"],
                ui_text("ctl.devouringTargetLabel", targetLabel=target_label),
            )
        return target["id"], target_label
    if selector_type == "self":
        active = next(
            (item for item in heroes if item.get("id") == active_hero_id),
            None,
        )
        return (
            (active_hero_id, ui_text("ctl.self"))
            if isinstance(active_hero_id, int)
            and active_hero_id in valid
            and active is not None
            and active.get("dead") is not True
            else None
        )
    if selector_type == "allyHeroTypeId":
        wanted = selector.get("heroTypeId")
        hero = next(
            (
                item
                for item in heroes
                if item.get("typeId") == wanted
                and item.get("id") in valid
                and item.get("dead") is not True
            ),
            None,
        )
        return (hero["id"], hero.get("name", str(wanted))) if hero else None
    if selector_type == "allyPosition":
        position = selector.get("position")
        if not isinstance(position, int) or isinstance(position, bool) or not 1 <= position <= 6:
            return None
        hero = next(
            (
                item
                for item in heroes
                if item.get("teamPosition") == position
                and item.get("id") in valid
                and item.get("dead") is not True
            ),
            None,
        )
        return (
            (hero["id"], ui_text("ctl.positionTarget", position=position, get=hero.get('name', hero['id'])))
            if hero
            else None
        )
    if selector_type == "lowestHpAlly":
        candidates = [
            item
            for item in heroes
            if item.get("id") in valid
            and not item.get("dead", False)
            and isinstance(item.get("healthPct"), (int, float))
        ]
        if not candidates:
            return None
        hero = min(candidates, key=lambda item: item["healthPct"])
        return hero["id"], hero.get("name", str(hero["id"]))
    return None


def safety_reason(
    state: dict[str, Any],
    max_age_ms: int,
    *,
    ignore_freshness: bool = False,
) -> str | None:
    battle = state.get("battle", {})
    active_hero_id = state.get("activeHeroId")
    active_hero_type_id = state.get("activeHeroTypeId")
    active_entity = next(
        (
            hero
            for hero in state_entities(state, "heroes")
            if hero.get("id") == active_hero_id
            and hero.get("typeId") == active_hero_type_id
        ),
        None,
    )
    if ACTIVE_BOSS_MODE == "hydra":
        bosses = state_entities(state, "bosses")
        hydra_identity_confirmed = (
            state.get("bossMode") == "hydra"
            or battle.get("hydraBattle") is True
            or any(
                boss.get("isHydraHead") is True
                or hydra_head_is_exposed_neck(boss)
                or hydra_head_has_native_markers(boss)
                for boss in bosses
            )
        )
        mode_checks = (
            (hydra_identity_confirmed, ui_text("ctl.notConfirmedHydra")),
        )
    else:
        chimera = state.get("chimera", {})
        chimera_identity_confirmed = (
            state.get("bossMode") == "chimera"
            or battle.get("chimeraPreset") is True
            or (
                isinstance(chimera, dict)
                and isinstance(chimera.get("typeId"), int)
                and chimera.get("typeId", 0) > 0
            )
        )
        mode_checks = (
            (chimera_identity_confirmed, ui_text("ctl.notConfirmedChimera")),
        )
    checks = (*mode_checks,
        (battle.get("finished") is False, ui_text("ctl.battleOver")),
        (battle.get("autoMode") is False, ui_text("ctl.autoMode")),
        (battle.get("waitingForManualCommand") is True, ui_text("ctl.notWaitingManual")),
        (
            isinstance(active_hero_id, int)
            and active_hero_id >= 0
            and active_entity is not None,
            ui_text("ctl.heroNotSynced"),
        ),
    )
    for passed, reason in checks:
        if not passed:
            return reason
    if ignore_freshness:
        return None
    observed = state.get("observedAtTick")
    if not isinstance(observed, int):
        return ui_text("ctl.noTimestamp")
    age = int(kernel32.GetTickCount64()) - observed
    if age < 0 or age > max_age_ms:
        return ui_text("ctl.snapshotStale", age=age)
    return None


def wait_for_command_ack(
    ipc: AgentIpc,
    *,
    session_id: int,
    nonce: int,
    timeout_seconds: float = COMMAND_ACK_TIMEOUT_SECONDS,
) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        require_takeover_active(ipc, session_id)
        acknowledgement = ipc.acknowledgement()
        if (
            acknowledgement
            and acknowledgement.get("sessionId") == session_id
            and acknowledgement.get("nonce") == nonce
        ):
            return acknowledgement
        time.sleep(0.01)
    return None


def lifecycle_nonce(seed: int, offset: int) -> int:
    payload = ((int(seed) & 0x000FFFFF) * 512 + int(offset)) & 0x7FFFFFFF
    return 0x80000000 | payload


# Human-like pacing. Anti-bot checks look for buttons pressed instantly and
# attempts restarted over and over without a break, so every wait is random,
# never the same twice:
# - before each automatic regroup, 0.3-1 s;
# - on the team screen before Start, 0.3-1 s; every 15-30 retries in a row a
#   short break instead, 2-5 s;
# - before each skill command, 0.05-0.25 s, now and then 0.02-0.05 s more (at most 0.3 s).
# Built in on purpose (the user's choice): no setting, short enough not to slow
# battles much.


@dataclass(frozen=True)
class RetryPause:
    before_regroup: float = 0.0  # in battle or on the result screen, before pressing regroup
    on_team_screen: float = 0.0  # on the team screen, before pressing Start
    rest: bool = False  # on_team_screen includes a longer break


class HumanPacing:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.SystemRandom()
        self.since_rest = 0
        self.next_rest = self.rng.randint(15, 30)

    def before_regroup(self) -> float:
        return self.rng.uniform(0.3, 1.0)

    def retry(self) -> RetryPause:
        self.since_rest += 1
        rest = self.since_rest >= self.next_rest
        if rest:
            on_team_screen = self.rng.uniform(2.0, 5.0)
            self.since_rest = 0
            self.next_rest = self.rng.randint(15, 30)
        else:
            on_team_screen = self.rng.uniform(0.3, 1.0)
        return RetryPause(self.before_regroup(), on_team_screen, rest)

    def action(self) -> float:
        seconds = self.rng.uniform(0.05, 0.25)
        if self.rng.random() < 0.08:
            seconds += self.rng.uniform(0.02, 0.05)
        return seconds


_PACING = HumanPacing()


def plan_retry_pause() -> RetryPause:
    return _PACING.retry()


def pace_before_command(ipc: AgentIpc, session_id: int, sequence: Any, seconds: float) -> bool:
    """Wait before sending a skill command. The decision snapshot is taken only when the
    game changes, so a newer (or cleared) one during the wait means the state moved on:
    False, and the loop decides again from it. The agent checks the turn again when it
    runs the command."""
    deadline = time.monotonic() + max(0.0, seconds)
    while (remaining := deadline - time.monotonic()) > 0:
        require_takeover_active(ipc, session_id)
        current = ipc.decision()
        if not isinstance(current, dict) or current.get("sequence") != sequence:
            return False
        time.sleep(min(0.05, remaining))
    return True


def pace_on_screen(ipc: AgentIpc, session_id: int, seconds: float, screen: str) -> None:
    """Wait up to `seconds` while the game stays on `screen`; a change ends the wait
    early and is left to the caller's own checks. Pausing the takeover stops it."""
    deadline = time.monotonic() + max(0.0, seconds)
    while (remaining := deadline - time.monotonic()) > 0:
        require_takeover_active(ipc, session_id)
        if (ipc.lifecycle() or {}).get("screen") != screen:
            return
        time.sleep(min(0.1, remaining))


def pace_before_start(ipc: AgentIpc, session_id: int, pause: RetryPause | None, mode: str) -> None:
    if not pause or pause.on_team_screen <= 0:
        return
    seconds = round(pause.on_team_screen, 1)
    emit_telemetry(lifecycle={"event": "retry_pacing", "bossMode": mode, "beforeRegroup": round(pause.before_regroup, 2),
                              "onTeamScreen": seconds, "rest": pause.rest})
    print(ui_text("ctl.pacingRest" if pause.rest else "ctl.pacingPause", seconds=seconds), flush=True)
    pace_on_screen(ipc, session_id, pause.on_team_screen, "team_selection")


def wait_for_lifecycle_screen(
    ipc: AgentIpc,
    session_id: int,
    wanted: str,
    *,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        require_takeover_active(ipc, session_id)
        last = ipc.lifecycle()
        if isinstance(last, dict) and last.get("screen") == wanted:
            return last
        time.sleep(0.05)
    raise RuntimeError(ui_text("ctl.screenTimeout", wanted=wanted, last=last))


def turn_key(state: dict[str, Any]) -> tuple[Any, ...]:
    battle = state.get("battle", {})
    pointers = state.get("pointers", {})
    return (
        state.get("pid"),
        pointers.get("mode"),
        battle.get("round"),
        battle.get("turn"),
        battle.get("playerTurnCount"),
        state.get("activeHeroId"),
        state.get("activeHeroTurnCount"),
        state.get("activeHeroFormIndex"),
        state.get("activeHeroSkillsUpdateCounter"),
    )


def hero_action_window_key(state: dict[str, Any]) -> tuple[Any, ...]:
    """Identify one hero action window without volatile skill refresh counters."""
    battle = state.get("battle", {})
    return (
        state.get("pid"),
        battle.get("round"),
        battle.get("turn"),
        battle.get("playerTurnCount"),
        state.get("activeHeroId"),
        state.get("activeHeroTurnCount"),
        state.get("activeHeroFormIndex"),
    )


def annotate_chimera_form_first_turn(
    state: dict[str, Any], runtime_state: dict[str, Any]
) -> None:
    """Mark the active hero's first observed action in each Chimera form phase.

    The game only exposes a battle-wide personal turn counter. This tracker
    follows real form transitions and remembers which heroes have completed an
    action window in the current phase. A controller attached mid-phase stays
    conservative until the next form transition, so resuming cannot replay an
    opener in the middle of a phase.
    """
    chimera = state.get("chimera", {})
    battle = state.get("battle", {})
    current_form = canonical_chimera_form(
        chimera.get("currentForm") if isinstance(chimera, dict) else None
    )
    active_hero_id = state.get("activeHeroId")
    if (
        not isinstance(current_form, str)
        or not isinstance(active_hero_id, int)
        or isinstance(active_hero_id, bool)
    ):
        state["_chimeraFormHeroFirstTurn"] = False
        return

    chimera_turn = chimera.get("turnCount") if isinstance(chimera, dict) else None
    player_turn = battle.get("playerTurnCount") if isinstance(battle, dict) else None
    hero_turn = state.get("activeHeroTurnCount")
    tracker = runtime_state.get("chimeraFormTurnTracker")

    def at_battle_opening() -> bool:
        return (
            isinstance(player_turn, int)
            and not isinstance(player_turn, bool)
            and player_turn in {0, 1}
            and isinstance(hero_turn, int)
            and not isinstance(hero_turn, bool)
            and hero_turn in {0, 1}
            and (
                not isinstance(chimera_turn, int)
                or isinstance(chimera_turn, bool)
                or chimera_turn in {0, 1}
            )
        )

    reset_battle = False
    if isinstance(tracker, dict):
        previous_chimera_turn = tracker.get("lastChimeraTurn")
        previous_player_turn = tracker.get("lastPlayerTurn")
        reset_battle = (
            isinstance(chimera_turn, int)
            and not isinstance(chimera_turn, bool)
            and isinstance(previous_chimera_turn, int)
            and not isinstance(previous_chimera_turn, bool)
            and chimera_turn < previous_chimera_turn
        ) or (
            isinstance(player_turn, int)
            and not isinstance(player_turn, bool)
            and isinstance(previous_player_turn, int)
            and not isinstance(previous_player_turn, bool)
            and player_turn < previous_player_turn
            and at_battle_opening()
        )

    if not isinstance(tracker, dict) or reset_battle:
        tracker = {
            "form": current_form,
            "armed": at_battle_opening(),
            "seenHeroIds": set(),
            "pendingHeroId": None,
            "pendingWindow": None,
        }
        runtime_state["chimeraFormTurnTracker"] = tracker
    elif tracker.get("form") != current_form:
        tracker.update(
            {
                "form": current_form,
                "armed": True,
                "seenHeroIds": set(),
                "pendingHeroId": None,
                "pendingWindow": None,
            }
        )

    seen = tracker.get("seenHeroIds")
    if not isinstance(seen, set):
        seen = (
            {
                value
                for value in seen
                if isinstance(value, int) and not isinstance(value, bool)
            }
            if isinstance(seen, (list, tuple, set))
            else set()
        )
        tracker["seenHeroIds"] = seen

    current_window = hero_action_window_key(state)
    pending_hero_id = tracker.get("pendingHeroId")
    pending_window = tracker.get("pendingWindow")
    if (
        isinstance(pending_hero_id, int)
        and not isinstance(pending_hero_id, bool)
        and pending_window is not None
        and pending_window != current_window
    ):
        seen.add(pending_hero_id)

    state["_chimeraFormHeroFirstTurn"] = bool(
        tracker.get("armed") is True and active_hero_id not in seen
    )
    state["_chimeraFormPhase"] = current_form
    tracker["pendingHeroId"] = active_hero_id
    tracker["pendingWindow"] = current_window
    tracker["lastChimeraTurn"] = chimera_turn
    tracker["lastPlayerTurn"] = player_turn


def require_confirmed_result(ipc: AgentIpc, lifecycle: dict | None = None) -> tuple[dict, dict]:
    """Reject unverified, cross-battle, or contradictory result observations.

    A live snapshot before the dialog opened is normal; a newer running
    snapshot contradicts the claimed result. Never infer a wipe from HP.
    """
    lifecycle = lifecycle if lifecycle is not None else (ipc.lifecycle() or {})
    result = lifecycle.get("result")
    result = result if isinstance(result, dict) else {}
    ledger = ipc.battle_ledger()
    ledger = ledger if isinstance(ledger, dict) else {}
    current = ipc.decision()
    current = current if isinstance(current, dict) else {}
    after = ipc.lifecycle() or {}
    reason = None
    generation = result.get("battleGeneration")
    opened = result.get("openedAtTick")
    if lifecycle.get("screen") != "result" or not isinstance(result, dict):
        reason = "result_screen_changed"
    elif result.get("confirmed") is not True or result.get("battleFinished") is not True:
        reason = "result_not_confirmed"
    elif result.get("source") != "dialog_enabled_and_battle_finished":
        reason = "result_confirmation_source_missing"
    elif (type(generation) is not int or generation <= 0 or type(opened) is not int or opened <= 0
          or lifecycle.get("battleGeneration") != generation):
        reason = "result_battle_identity_missing"
    elif (ledger.get("confirmed") is not True or ledger.get("battleGeneration") != generation
          or ledger.get("resultOpenedAtTick") != opened
          or ledger.get("bossMode") != result.get("bossMode")):
        reason = "result_ledger_mismatch"
    elif (after.get("screen") != "result" or after.get("sessionId") != lifecycle.get("sessionId")
          or after.get("battleGeneration") != generation
          or after.get("result") != result):
        reason = "result_changed_during_read"
    elif isinstance(current.get("battle"), dict):
        observed = current.get("observedAtTick")
        if current.get("battleGeneration") != generation or type(observed) is not int:
            reason = "battle_snapshot_identity_missing_or_changed"
        elif observed >= opened and current["battle"].get("finished") is not True:
            reason = "newer_running_battle_conflicts_with_result"
    if reason:
        emit_telemetry(lifecycle={"event": "result_rejected", "reason": reason,
            "result": pick(result, ("confirmed", "battleFinished", "battleGeneration", "openedAtTick", "source", "bossMode")),
            "ledger": pick(ledger, ("confirmed", "battleGeneration", "resultOpenedAtTick", "damage", "completedChallengeIds")),
            "context": decision_context(current)})
        raise RuntimeError(ui_text("ctl.resultNotConfirmed", reason=reason))
    return lifecycle, ledger


def wait_for_turn_advance(
    ipc: AgentIpc,
    baseline: dict[str, Any],
    session_id: int,
    timeout_seconds: float = COMMAND_CONFIRM_TIMEOUT_SECONDS,
    interrupt: Callable[[], bool] | None = None,
) -> dict[str, Any] | None:
    """The next turn after a command, None on the result screen or timeout. `interrupt`
    is asked while the action plays out; True (it regrouped) ends the wait with None."""
    baseline_key = turn_key(baseline)
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        require_takeover_active(ipc, session_id)
        lifecycle = ipc.lifecycle()
        if isinstance(lifecycle, dict) and lifecycle.get("screen") == "result":
            require_confirmed_result(ipc, lifecycle)
            return None
        current = ipc.decision()
        if current and turn_key(current) != baseline_key:
            return current
        if interrupt is not None and interrupt():
            return None
        time.sleep(0.05)
    return None


def start_first_battle_if_ready(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    command_nonce: int = LIFECYCLE_START_NONCE,
    desired_hero_ids: list[int] | None = None,
    desired_hero_type_ids: list[int] | None = None,
    boss_mode: str | None = None,
    announce_wait: bool = False,
) -> bool:
    lifecycle = ipc.lifecycle()
    if not lifecycle or lifecycle.get("screen") != "team_selection":
        return False
    selection = lifecycle.get("selection")
    if not isinstance(selection, dict):
        raise RuntimeError(ui_text("ctl.teamScreenNoState"))
    selected_mode = selection.get("bossMode")
    mode = normalize_mode(boss_mode or selected_mode or ACTIVE_BOSS_MODE)
    label = "六头蛇" if mode == "hydra" else "奇美拉"
    team_size = 6 if mode == "hydra" else 5
    if selected_mode in {"chimera", "hydra"} and selected_mode != mode:
        raise RuntimeError(
            ui_text("ctl.wrongModeScreen", value='六头蛇' if selected_mode == 'hydra' else '奇美拉', label=label)
        )
    selected_count = len(
        {
            item
            for item in selection.get("heroIds", [])
            if isinstance(item, int) and not isinstance(item, bool) and item > 0
        }
    )
    if selection.get("filled") is not True and announce_wait:
        print(
            ui_text("ctl.teamPartial", label=label, selectedCount=selected_count, teamSize=team_size),
            flush=True,
        )

    def complete_ids(value: Any) -> list[int]:
        if not isinstance(value, list):
            return []
        result = [
            item
            for item in value
            if isinstance(item, int) and not isinstance(item, bool) and item > 0
        ]
        return result if len(result) == team_size and len(set(result)) == team_size else []

    current_hero_ids = complete_ids(selection.get("heroIds"))
    current_hero_type_ids = complete_ids(selection.get("heroTypeIds"))
    expected_hero_ids = complete_ids(desired_hero_ids)
    expected_hero_type_ids = complete_ids(desired_hero_type_ids)
    selection_is_full = selection.get("filled") is True
    if selection_is_full and expected_hero_ids and current_hero_ids != expected_hero_ids:
        raise RuntimeError(ui_text("ctl.teamDiffersCopies", teamSize=team_size))
    if selection_is_full and expected_hero_type_ids and current_hero_type_ids != expected_hero_type_ids:
        raise RuntimeError(ui_text("ctl.teamDiffersOrder", teamSize=team_size))
    context = selection.get("context")
    if not isinstance(context, int) or context <= 0:
        raise RuntimeError(ui_text("ctl.firstStartCancelled"))
    acknowledgement: dict[str, Any] | None = None
    start_deadline = time.monotonic() + 6.0
    start_attempt = 0
    retryable_reasons = {
        "auto_battle_disable_failed",
        "auto_battle_disable_pending",
        "team_selection_guard_failed",
    }
    while time.monotonic() < start_deadline:
        attempt_nonce = (
            command_nonce
            if start_attempt == 0
            else lifecycle_nonce(command_nonce, start_attempt)
        )
        result = queue_lifecycle_command(
            pid,
            agent,
            session_id=session_id,
            context=context,
            action=LIFECYCLE_START_BATTLE,
            nonce=attempt_nonce,
        )
        if not result.get("queued"):
            raise RuntimeError(ui_text("ctl.firstStartRejected", result=result))
        acknowledgement = wait_for_command_ack(
            ipc,
            session_id=session_id,
            nonce=attempt_nonce,
            timeout_seconds=1.5,
        )
        if acknowledgement and acknowledgement.get("status") == "submitted":
            break
        reason = acknowledgement.get("reason") if acknowledgement else ui_text("ctl.ackTimeout")
        current = ipc.lifecycle() or {}
        current_selection = current.get("selection", {})
        same_selection = (
            current.get("screen") == "team_selection"
            and isinstance(current_selection, dict)
            and current_selection.get("context") == context
        )
        if (
            reason in retryable_reasons
            and same_selection
            and current_selection.get("quickBattle") is not True
        ):
            start_attempt += 1
            if start_attempt == 1:
                print(
                    ui_text("ctl.waitingTeamScreen", label=label),
                    flush=True,
                )
            time.sleep(0.12)
            continue
        break
    if not acknowledgement or acknowledgement.get("status") != "submitted":
        reason = acknowledgement.get("reason") if acknowledgement else ui_text("ctl.ackTimeout")
        current = ipc.lifecycle() or {}
        current_selection = current.get("selection", {})
        if isinstance(current_selection, dict):
            if current_selection.get("autoBattle") is True:
                reason = ui_text("ctl.autoBattleOn")
            elif current_selection.get("quickBattle") is True:
                reason = ui_text("ctl.quickBattleOn")
            elif current_selection.get("filled") is not True:
                reason = ui_text("ctl.partialTeamRejected")
            elif current_selection.get("valid") is not True:
                reason = ui_text("ctl.teamStillResolving")
        diagnostic = ipc.diagnostic()
        detail = ui_text("ctl.agentDiagnostic", diagnostic=diagnostic) if diagnostic else ""
        raise RuntimeError(ui_text("ctl.firstStartUnsafe", reason=reason, detail=detail))
    print(ui_text("ctl.firstStarted", selectedCount=selected_count, label=label), flush=True)
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        require_takeover_active(ipc, session_id)
        current = ipc.lifecycle()
        if current and current.get("screen") == "battle":
            return True
        decision = ipc.decision()
        if is_battle_decision_state(decision):
            detected_mode = decision.get("bossMode")
            if detected_mode == mode:
                return True
        time.sleep(0.05)
    raise RuntimeError(ui_text("ctl.startNotConfirmed", label=label))


def regroup_left_battle(
    ipc: AgentIpc,
    *,
    session_id: int,
    battle_context: int,
    seconds: float,
) -> str | None:
    """Waits for the team screen after a regroup was requested: None once it is there, the
    screen the game went to instead (a result, another battle), or "timeout".

    Between the battle and the team screen the game is briefly on no screen, or still
    on the battle that is finishing.
    """
    deadline = time.monotonic() + seconds
    while True:
        require_takeover_active(ipc, session_id)
        lifecycle = ipc.lifecycle() or {}
        screen = lifecycle.get("screen")
        if screen == "team_selection":
            return None
        battle = lifecycle.get("battle")
        same_battle = (
            screen == "battle"
            and isinstance(battle, dict)
            and battle.get("context") == battle_context
        )
        if screen != "unknown" and not same_battle:
            return str(screen)
        if time.monotonic() >= deadline:
            return "timeout"
        time.sleep(0.02)


def submit_free_regroup(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int = LIFECYCLE_FREE_REGROUP_NONCE,
) -> dict[str, Any]:
    """Asks the game to cancel the battle (what its own "cancel battle" button does) and
    waits until it is back on the team screen.

    The game finishes a cancelled battle by itself: once the server has validated the
    battle, its finish flow sends the cancel and opens the team screen. Until 1.1.7 a second
    request repeated that last step; it never ran on current games and is gone.
    """
    lifecycle = ipc.lifecycle()
    battle = lifecycle.get("battle", {}) if isinstance(lifecycle, dict) else {}
    context = battle.get("context") if isinstance(battle, dict) else None
    if (
        not lifecycle
        or lifecycle.get("screen") != "battle"
        or not isinstance(context, int)
        or context <= 0
    ):
        raise RuntimeError(ui_text("ctl.battleChangedNoRegroup"))
    preparation_nonce = lifecycle_nonce(nonce, 1)
    preparation = queue_lifecycle_command(
        pid,
        agent,
        session_id=session_id,
        context=context,
        action=LIFECYCLE_PREPARE_FREE_REGROUP,
        nonce=preparation_nonce,
    )
    if not preparation.get("queued"):
        raise RuntimeError(ui_text("ctl.regroupPrepRejected", preparation=preparation))
    preparation_ack = wait_for_command_ack(
        ipc,
        session_id=session_id,
        nonce=preparation_nonce,
        timeout_seconds=5.0,
    )
    if not preparation_ack or preparation_ack.get("status") != "submitted":
        reason = preparation_ack.get("reason") if preparation_ack else ui_text("ctl.ackTimeout")
        raise RuntimeError(ui_text("ctl.regroupPrepFailed", reason=reason))
    elsewhere = regroup_left_battle(ipc, session_id=session_id, battle_context=context,
                                    seconds=REGROUP_EXIT_SECONDS)
    if elsewhere is None:
        return preparation_ack
    if elsewhere == "timeout":
        raise RuntimeError(ui_text("ctl.regroupExitTimeout"))
    raise RuntimeError(ui_text("ctl.regroupUnsafe", reason=f"screen_{elsewhere}"))


def refresh_team_selection(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int,
) -> dict[str, Any]:
    lifecycle = ipc.lifecycle() or {}
    selection = lifecycle.get("selection") or {}
    context = selection.get("context") if isinstance(selection, dict) else None
    if lifecycle.get("screen") != "team_selection" or not isinstance(context, int):
        raise RuntimeError(ui_text("ctl.notRefreshable"))
    refresh_nonce = lifecycle_nonce(nonce, 300)
    queued = queue_lifecycle_command(
        pid,
        agent,
        session_id=session_id,
        context=context,
        action=LIFECYCLE_REFRESH_TEAM_SELECTION,
        nonce=refresh_nonce,
    )
    if not queued.get("queued"):
        raise RuntimeError(ui_text("ctl.refreshRejected", queued=queued))
    acknowledgement = wait_for_command_ack(
        ipc,
        session_id=session_id,
        nonce=refresh_nonce,
        timeout_seconds=5.0,
    )
    if not acknowledgement or acknowledgement.get("status") != "validated":
        reason = acknowledgement.get("reason") if acknowledgement else ui_text("ctl.ackTimeout")
        raise RuntimeError(ui_text("ctl.refreshFailed", reason=reason))
    refreshed = ipc.lifecycle() or {}
    if refreshed.get("screen") != "team_selection":
        raise RuntimeError(ui_text("ctl.refreshInstanceChanged"))
    return refreshed


def select_team_heroes(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    hero_ids: list[int],
    nonce: int,
) -> dict[str, Any]:
    lifecycle = ipc.lifecycle() or {}
    selection = lifecycle.get("selection") or {}
    context = selection.get("context") if isinstance(selection, dict) else None
    if lifecycle.get("screen") != "team_selection" or not isinstance(context, int):
        raise RuntimeError(ui_text("ctl.selectLeftScreen"))
    select_nonce = lifecycle_nonce(nonce, 350)
    queued = queue_lifecycle_command(
        pid,
        agent,
        session_id=session_id,
        context=context,
        action=LIFECYCLE_SELECT_HEROES,
        nonce=select_nonce,
        hero_ids=hero_ids,
    )
    if not queued.get("queued"):
        raise RuntimeError(ui_text("ctl.selectRejected", queued=queued))
    acknowledgement = wait_for_command_ack(
        ipc,
        session_id=session_id,
        nonce=select_nonce,
        timeout_seconds=5.0,
    )
    if not acknowledgement or acknowledgement.get("status") not in {
        "submitted",
        "validated",
    }:
        reason = acknowledgement.get("reason") if acknowledgement else ui_text("ctl.ackTimeout")
        raise RuntimeError(ui_text("ctl.selectFailed", reason=reason))
    refreshed = ipc.lifecycle() or {}
    current = (refreshed.get("selection") or {}).get("heroIds", [])
    if (
        refreshed.get("screen") != "team_selection"
        or current != hero_ids
        or (refreshed.get("selection") or {}).get("filled") is not True
    ):
        raise RuntimeError(ui_text("ctl.selectCheckFailed"))
    return refreshed


def free_regroup_and_retry_manual(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int,
    desired_hero_ids: list[int] | None = None,
    desired_hero_type_ids: list[int] | None = None,
    boss_mode: str | None = None,
    pause: RetryPause | None = None,
) -> None:
    mode = normalize_mode(boss_mode or ACTIVE_BOSS_MODE)
    label = "六头蛇" if mode == "hydra" else "奇美拉"
    team_size = 6 if mode == "hydra" else 5
    if pause and pause.before_regroup > 0:
        pace_on_screen(ipc, session_id, pause.before_regroup, "battle")
    before = ipc.lifecycle() or {}
    before_battle = before.get("battle") or {}
    old_context = before_battle.get("context")
    def valid_team_ids(value: Any) -> list[int]:
        if not isinstance(value, list):
            return []
        result = [
            item
            for item in value
            if isinstance(item, int) and not isinstance(item, bool) and item > 0
        ]
        return (
            result
            if 1 <= len(result) <= team_size and len(set(result)) == len(result)
            else []
        )

    original_hero_ids = valid_team_ids(before_battle.get("heroIds"))
    original_hero_type_ids = valid_team_ids(before_battle.get("heroTypeIds"))
    configured_hero_ids = valid_team_ids(desired_hero_ids)
    configured_hero_type_ids = valid_team_ids(desired_hero_type_ids)
    expected_hero_ids = original_hero_ids or configured_hero_ids
    if not expected_hero_ids:
        raise RuntimeError(ui_text("ctl.noLiveTeamForRegroup", label=label))
    expected_hero_type_ids = (
        original_hero_type_ids
        if len(original_hero_type_ids) == len(expected_hero_ids)
        else (
            configured_hero_type_ids
            if len(configured_hero_type_ids) == len(expected_hero_ids)
            else []
        )
    )
    if not isinstance(old_context, int) or old_context <= 0:
        raise RuntimeError(ui_text("ctl.noBattleBeforeRegroup"))
    submit_free_regroup(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        nonce=nonce,
    )
    regrouped_selection = wait_for_lifecycle_screen(
        ipc, session_id, "team_selection", timeout_seconds=30.0
    )
    refreshed = refresh_team_selection(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        nonce=nonce,
    )
    selection = refreshed.get("selection") or {}
    regrouped_hero_ids = [
        value
        for value in selection.get("heroIds", [])
        if isinstance(value, int) and value > 0
    ]
    regrouped_hero_type_ids = [
        value
        for value in selection.get("heroTypeIds", [])
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
    ]
    if (
        not regrouped_hero_ids
        and len(expected_hero_ids) == team_size
        and selection.get("valid") is True
        and mode == "chimera"
    ):
        refreshed = select_team_heroes(
            ipc,
            pid=pid,
            agent=agent,
            session_id=session_id,
            hero_ids=expected_hero_ids,
            nonce=nonce,
        )
        selection = refreshed.get("selection") or {}
        regrouped_hero_ids = list(selection.get("heroIds", []))
        regrouped_hero_type_ids = list(selection.get("heroTypeIds", []))
    if (
        selection.get("valid") is not True
        or not regrouped_hero_ids
        or len(regrouped_hero_ids) != len(expected_hero_ids)
        or selection.get("bossMode") not in {None, mode}
        or selection.get("quickBattle") is True
    ):
        raise RuntimeError(ui_text("ctl.regroupTeamCheckFailed", label=label))
    if regrouped_hero_ids != expected_hero_ids:
        raise RuntimeError(ui_text("ctl.regroupTeamChanged"))
    if expected_hero_type_ids and regrouped_hero_type_ids != expected_hero_type_ids:
        raise RuntimeError(ui_text("ctl.regroupOrderChanged"))
    pace_before_start(ipc, session_id, pause, mode)
    started = start_first_battle_if_ready(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        command_nonce=lifecycle_nonce(nonce, 400),
        desired_hero_ids=expected_hero_ids,
        desired_hero_type_ids=expected_hero_type_ids or None,
        boss_mode=mode,
    )
    if not started:
        raise RuntimeError(ui_text("ctl.regroupNoNewBattle", label=label))
    new_battle = wait_for_lifecycle_screen(
        ipc, session_id, "battle", timeout_seconds=30.0
    )
    new_battle_state = new_battle.get("battle") or {}
    new_context = new_battle_state.get("context")
    if not isinstance(new_context, int) or new_context <= 0:
        raise RuntimeError(ui_text("ctl.restartNoInstance"))
    if new_battle_state.get("bossMode") not in {None, mode}:
        raise RuntimeError(ui_text("ctl.restartWrongBoss", label=label))
    restarted_hero_ids = [
        value
        for value in new_battle_state.get("heroIds", [])
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
    ]
    restarted_hero_type_ids = [
        value
        for value in new_battle_state.get("heroTypeIds", [])
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
    ]
    if restarted_hero_ids and restarted_hero_ids != expected_hero_ids:
        raise RuntimeError(ui_text("ctl.restartTeamDiffers", label=label))
    if (
        expected_hero_type_ids
        and restarted_hero_type_ids
        and restarted_hero_type_ids != expected_hero_type_ids
    ):
        raise RuntimeError(ui_text("ctl.restartOrderDiffers", label=label))

    # ClientBattleViewContext is a reusable UI object.  The game can keep the
    # same address when a free regroup goes battle -> team selection -> battle,
    # so pointer inequality is not a valid new-battle requirement.  The fully
    # observed team-selection transition above is the authoritative boundary.
    # When lifecycle ordering metadata is available, also reject an old battle
    # snapshot that predates that boundary.
    selection_sequence = regrouped_selection.get("sequence")
    battle_sequence = new_battle.get("sequence")
    if (
        isinstance(selection_sequence, int)
        and isinstance(battle_sequence, int)
        and battle_sequence <= selection_sequence
    ):
        raise RuntimeError(ui_text("ctl.restartOldState"))
    selection_tick = regrouped_selection.get("observedAtTick")
    battle_tick = new_battle.get("observedAtTick")
    if (
        isinstance(selection_tick, int)
        and isinstance(battle_tick, int)
        and battle_tick < selection_tick
    ):
        raise RuntimeError(ui_text("ctl.restartStateTooOld"))
    print(
        ui_text("ctl.regroupDone", label=label),
        flush=True,
    )


def free_regroup_and_stop(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
) -> None:
    pace_on_screen(ipc, session_id, _PACING.before_regroup(), "battle")
    submit_free_regroup(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
    )
    print(
        ui_text("ctl.trialsImpossibleStop"),
        flush=True,
    )


def _restart_from_result(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int,
    boss_mode: str,
    action: int,
    desired_hero_ids: list[int] | None,
    desired_hero_type_ids: list[int] | None,
    pause: RetryPause | None = None,
) -> bool:
    mode = normalize_mode(boss_mode)
    label = mode_spec(mode)["label"]
    team_size = mode_spec(mode)["teamSize"]
    # A player reads the result before pressing regroup; the result is checked after it.
    if pause and pause.before_regroup > 0:
        pace_on_screen(ipc, session_id, pause.before_regroup, "result")
    lifecycle, _ = require_confirmed_result(ipc)
    result_state = lifecycle.get("result") or {}
    context = result_state.get("context") if isinstance(result_state, dict) else None
    if (
        lifecycle.get("screen") != "result"
        or result_state.get("bossMode") != mode
        or not isinstance(context, int)
        or context <= 0
    ):
        raise RuntimeError(ui_text("ctl.resultInstanceChanged", label=label))

    restart_nonce = lifecycle_nonce(nonce, 400)
    emit_telemetry(lifecycle={"event": "result_restart_requested", "bossMode": mode,
        "battleGeneration": lifecycle.get("battleGeneration"), "nonce": restart_nonce})
    queued = queue_lifecycle_command(
        pid,
        agent,
        session_id=session_id,
        context=context,
        action=action,
        nonce=restart_nonce,
    )
    if not queued.get("queued"):
        emit_telemetry(lifecycle={"event": "result_restart_queue_rejected", "bossMode": mode,
            "reason": queued.get("reason", "queue_rejected")})
        raise RuntimeError(ui_text("ctl.autoRegroupRejected", label=label, queued=queued))
    acknowledgement = wait_for_command_ack(
        ipc,
        session_id=session_id,
        nonce=restart_nonce,
        timeout_seconds=5.0,
    )
    emit_telemetry(lifecycle={"event": "result_restart_acknowledged", "bossMode": mode,
        "acknowledgement": pick(acknowledgement, ("status", "reason", "nonce"))
            if acknowledgement else {"status": "timeout"}})
    if not acknowledgement or acknowledgement.get("status") != "submitted":
        reason = acknowledgement.get("reason") if acknowledgement else ui_text("ctl.ackTimeout")
        raise RuntimeError(ui_text("ctl.autoRegroupUnsafe", label=label, reason=reason))

    restart_started = time.monotonic()
    deadline = restart_started + 30.0
    stable_selection_key: tuple[Any, ...] | None = None
    stable_since = 0.0
    saw_selection = False
    paced = False
    last_progress_key = None
    last_progress_at = restart_started - 5.0
    while time.monotonic() < deadline:
        require_takeover_active(ipc, session_id)
        current = ipc.lifecycle() or {}
        screen = current.get("screen")
        now = time.monotonic()
        saw_selection = saw_selection or screen == "team_selection"
        selection_summary = pick(current.get("selection"), ("valid", "filled", "bossMode", "areaTypeId", "stageId", "heroTypeIds", "autoBattle", "quickBattle"))
        result_summary = pick(current.get("result"), ("confirmed", "battleFinished", "battleGeneration"))
        progress_key = json.dumps([screen, selection_summary, result_summary], sort_keys=True)
        if progress_key != last_progress_key or now - last_progress_at >= 5.0:
            emit_telemetry(lifecycle={"event": "result_restart_progress", "bossMode": mode,
                "elapsedSeconds": round(now - restart_started, 3), "screen": screen,
                "sawTeamSelection": saw_selection, "selection": selection_summary,
                "result": result_summary, "lastNativeReason": current.get("reason")})
            last_progress_key, last_progress_at = progress_key, now
        if screen != "team_selection":
            stable_selection_key = None
            stable_since = 0.0
        if screen == "team_selection":
            selection = current.get("selection") or {}
            if not isinstance(selection, dict):
                time.sleep(0.05)
                continue
            selection_key = (
                selection.get("context"),
                selection.get("areaTypeId"),
                selection.get("stageId"),
                selection.get("valid"),
                selection.get("bossMode"),
                selection.get("autoBattle"),
                selection.get("quickBattle"),
                tuple(selection.get("heroIds") or []),
                tuple(selection.get("heroTypeIds") or []),
            )
            if selection.get("valid") is not True:
                stable_selection_key = None
                stable_since = 0.0
                time.sleep(0.05)
                continue
            now = time.monotonic()
            if selection_key != stable_selection_key:
                stable_selection_key = selection_key
                stable_since = now
                time.sleep(0.05)
                continue
            # The result button performs an asynchronous server-side regroup.
            # Wait for the returned selection and its current (even partial)
            # roster to remain unchanged before pressing Start.
            if now - stable_since < 2.0:
                time.sleep(0.05)
                continue
            # Then the retry pause, once; the selection is read again after it.
            if pause and pause.on_team_screen > 0 and not paced:
                paced = True
                pace_before_start(ipc, session_id, pause, mode)
                deadline = max(deadline, time.monotonic() + 30.0)
                continue
            started = start_first_battle_if_ready(
                ipc,
                pid=pid,
                agent=agent,
                session_id=session_id,
                command_nonce=lifecycle_nonce(nonce, 401),
                desired_hero_ids=desired_hero_ids,
                desired_hero_type_ids=desired_hero_type_ids,
                boss_mode=mode,
            )
            if started:
                emit_telemetry(lifecycle={"event": "result_restart_completed", "bossMode": mode,
                    "via": "team_selection", "elapsedSeconds": round(time.monotonic() - restart_started, 3)})
                return True
        elif screen == "battle":
            battle = current.get("battle") or {}
            if not isinstance(battle, dict) or battle.get("bossMode") != mode:
                raise RuntimeError(ui_text("ctl.autoRegroupWrongBoss", label=label))
            actual_instances = battle.get("heroIds")
            actual_types = battle.get("heroTypeIds")
            actual_team_is_full = (
                isinstance(actual_types, list)
                and len(actual_types) == team_size
                and all(
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and value > 0
                    for value in actual_types
                )
                and len(set(actual_types)) == team_size
            )
            if actual_team_is_full and desired_hero_ids and actual_instances != desired_hero_ids:
                raise RuntimeError(ui_text("ctl.autoRegroupTeamCopies", teamSize=team_size))
            if actual_team_is_full and desired_hero_type_ids and actual_types != desired_hero_type_ids:
                raise RuntimeError(ui_text("ctl.autoRegroupTeamOrder", teamSize=team_size))
            emit_telemetry(lifecycle={"event": "result_restart_completed", "bossMode": mode,
                "via": "battle", "elapsedSeconds": round(time.monotonic() - restart_started, 3)})
            return True
        time.sleep(0.05)
    current = ipc.lifecycle() or {}
    emit_telemetry(lifecycle={"event": "result_restart_timeout", "bossMode": mode,
        "elapsedSeconds": round(time.monotonic() - restart_started, 3),
        "screen": current.get("screen"), "sawTeamSelection": saw_selection,
        "lastNativeReason": current.get("reason"),
        "selection": pick(current.get("selection"), ("valid", "filled", "bossMode", "heroTypeIds", "autoBattle", "quickBattle")),
        "result": pick(current.get("result"), ("confirmed", "battleFinished", "battleGeneration"))})
    if current.get("screen") == "team_selection":
        return False
    if saw_selection:
        raise RuntimeError(ui_text("ctl.autoRegroupStuckPrep", label=label, get=current.get('screen', 'unknown')))
    raise RuntimeError(ui_text("ctl.autoRegroupTimeout", label=label))


def restart_hydra_from_result(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int,
    desired_hero_ids: list[int] | None,
    desired_hero_type_ids: list[int] | None,
    pause: RetryPause | None = None,
) -> bool:
    return _restart_from_result(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        nonce=nonce,
        boss_mode="hydra",
        action=LIFECYCLE_RESTART_HYDRA_RESULT,
        desired_hero_ids=desired_hero_ids,
        desired_hero_type_ids=desired_hero_type_ids,
        pause=pause,
    )


def restart_chimera_from_result(
    ipc: AgentIpc,
    *,
    pid: int,
    agent: Path,
    session_id: int,
    nonce: int,
    desired_hero_ids: list[int] | None,
    desired_hero_type_ids: list[int] | None,
    pause: RetryPause | None = None,
) -> bool:
    return _restart_from_result(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        nonce=nonce,
        boss_mode="chimera",
        action=LIFECYCLE_RESTART_CHIMERA_RESULT,
        desired_hero_ids=desired_hero_ids,
        desired_hero_type_ids=desired_hero_type_ids,
        pause=pause,
    )


def result_screen_reached(
    ipc: AgentIpc,
    *,
    config: dict[str, Any] | None = None,
    pid: int | None = None,
    agent: Path | None = None,
    session_id: int = 0,
    boss_mode: str | None = None,
    execute_requested: bool = False,
    runtime_state: dict[str, Any] | None = None,
    desired_hero_ids: list[int] | None = None,
    desired_hero_type_ids: list[int] | None = None,
    nonce: int = LIFECYCLE_FREE_REGROUP_NONCE,
) -> bool:
    lifecycle = ipc.lifecycle()
    if not lifecycle or lifecycle.get("screen") != "result":
        return False
    lifecycle, ledger = require_confirmed_result(ipc, lifecycle)
    emit_telemetry(lifecycle={"event": "result_confirmed",
        "result": pick(lifecycle.get("result"), ("confirmed", "battleFinished", "battleGeneration", "openedAtTick", "source", "bossMode")),
        "ledger": pick(ledger, ("damage", "completedChallengeIds", "battleGeneration", "resultOpenedAtTick"))})
    detected_mode = normalize_mode(
        boss_mode or ledger.get("bossMode") or ACTIVE_BOSS_MODE
    )
    raw_damage = ledger.get("damage")
    damage = (
        float(raw_damage)
        if isinstance(raw_damage, (int, float))
        and not isinstance(raw_damage, bool)
        and math.isfinite(float(raw_damage))
        and raw_damage >= 0
        else None
    )

    if config is None:
        print(
            ui_text("ctl.resultStay", damage=damage_text(damage) if damage is not None else ui_text("ctl.unknown"), get=ledger.get('completedChallengeCount', ui_text("ctl.unknown"))),
            flush=True,
        )
        return True

    objectives = config.get("objectives") or {}
    minimum_damage = float(objectives.get("minimumDamage", 0))
    runtime = runtime_state if runtime_state is not None else {}

    if detected_mode == "chimera":
        last_report = runtime.get("lastObjectiveReport")
        if not isinstance(last_report, dict):
            last_report = {}
        mandatory_ids = configured_trial_ids(
            last_report.get(
                "mandatoryTrialIds",
                objectives.get(
                    "mandatoryTrials",
                    objectives.get("mandatoryTrialIds", []),
                ),
            )
        )
        completed_ids = set(
            configured_trial_ids(last_report.get("completedTrialIds", []))
        )
        completed_ids.update(
            configured_trial_ids(ledger.get("completedChallengeIds", []))
        )
        missing_ids = tuple(
            trial_id for trial_id in mandatory_ids if trial_id not in completed_ids
        )
        damage_met = minimum_damage <= 0 or (
            damage is not None and damage >= minimum_damage
        )
        trials_met = not missing_ids
        if damage_met and trials_met:
            print(
                ui_text("ctl.chimeraGoalsMet", damage=damage_text(damage), damage2=damage_text(minimum_damage), mandatoryIdsCount=len(mandatory_ids)),
                flush=True,
            )
            return True

        behavior = objectives.get(
            "onObjectivesUnmetAtResult",
            objectives.get(
                "onMandatoryTrialImpossible",
                "free_regroup_and_retry_manual",
            ),
        )
        execute = execute_requested and config.get("mode") == "execute"
        damage_label = (
            f"{damage_text(damage)}/{damage_text(minimum_damage)}"
            if damage is not None
            else ui_text("ctl.unknownOf", damage=damage_text(minimum_damage))
        )
        missing_label = (
            ", ".join(map(str, missing_ids)) if missing_ids else ui_text("ctl.none")
        )
        emit_telemetry(lifecycle={"event": "result_objectives_unmet", "damage": damage,
            "minimumDamage": minimum_damage, "missingTrialIds": list(missing_ids),
            "behavior": behavior, "execute": execute, "retriesUsed": runtime.get("regroupRetries", 0)})
        if behavior != "free_regroup_and_retry_manual" or not execute:
            print(
                ui_text("ctl.chimeraGoalsMissedStay", damageLabel=damage_label, missingLabel=missing_label),
                flush=True,
            )
            return True

        used = int(runtime.get("regroupRetries", 0))
        if pid is None or agent is None or session_id <= 0:
            raise RuntimeError(ui_text("ctl.chimeraNoSession"))

        print(
            ui_text("ctl.chimeraRegrouping", damageLabel=damage_label, missingLabel=missing_label, value=used + 1),
            flush=True,
        )
        prestart_forecast_engine(config, pid, "chimera")
        restarted = restart_chimera_from_result(
            ipc,
            pid=pid,
            agent=agent,
            session_id=session_id,
            nonce=nonce,
            desired_hero_ids=desired_hero_ids,
            desired_hero_type_ids=desired_hero_type_ids,
            pause=plan_retry_pause(),
        )
        runtime["regroupRetries"] = used + 1
        emit_telemetry(retriesUsed=used + 1)
        runtime.pop("lastObjectiveReport", None)
        if restarted:
            print(ui_text("ctl.chimeraRestarted"), flush=True)
        else:
            print(
                ui_text("ctl.chimeraOnPrep"),
                flush=True,
            )
        return False

    if damage is None:
        print(
            ui_text("ctl.hydraNoResultDamage"),
            flush=True,
        )
        return True
    if damage >= minimum_damage:
        print(
            ui_text("ctl.hydraGoalMet", damage=damage_text(damage), damage2=damage_text(minimum_damage)),
            flush=True,
        )
        return True

    behavior = objectives.get(
        "onTeamDefeatedBeforeMinimumDamage",
        "free_regroup_and_retry_manual",
    )
    execute = execute_requested and config.get("mode") == "execute"
    if behavior != "free_regroup_and_retry_manual" or not execute:
        print(
            ui_text("ctl.hydraGoalMissedStay", damage=damage_text(damage), damage2=damage_text(minimum_damage)),
            flush=True,
        )
        return True

    used = int(runtime.get("regroupRetries", 0))
    if pid is None or agent is None or session_id <= 0:
        raise RuntimeError(ui_text("ctl.hydraNoSession"))

    print(
        ui_text("ctl.hydraRegrouping", damage=damage_text(damage), damage2=damage_text(minimum_damage), value=used + 1),
        flush=True,
    )
    runtime.pop("hydraDevourTracker", None)
    prestart_forecast_engine(config, pid, "hydra")
    restarted = restart_hydra_from_result(
        ipc,
        pid=pid,
        agent=agent,
        session_id=session_id,
        nonce=nonce,
        desired_hero_ids=desired_hero_ids,
        desired_hero_type_ids=desired_hero_type_ids,
        pause=plan_retry_pause(),
    )
    runtime["regroupRetries"] = used + 1
    emit_telemetry(retriesUsed=used + 1)
    if restarted:
        print(ui_text("ctl.hydraRestarted"), flush=True)
    else:
        print(
            ui_text("ctl.hydraOnPrep"),
            flush=True,
        )
    return False


def effect_identity_selector(selector: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in selector.items()
        if key not in {"turnsAtLeast", "turnsAtMost", "producerId"}
    }


def requirement_effect_selectors(
    requirement: dict[str, Any]
) -> list[dict[str, Any]]:
    effect = requirement.get("effect")
    if isinstance(effect, dict) and effect and any(
        key in effect for key in ("kind", "effectTypeId")
    ):
        return [effect]
    any_of = requirement.get("anyOf")
    if not isinstance(any_of, list):
        return []
    return [
        selector
        for selector in any_of
        if isinstance(selector, dict)
        and selector
        and any(key in selector for key in ("kind", "effectTypeId"))
    ]


def effect_requirement_entities(
    requirement: dict[str, Any], state: dict[str, Any]
) -> list[dict[str, Any]]:
    scope = requirement.get("scope")
    if scope == "boss":
        boss = current_boss(state)
        return [boss] if boss is not None else []
    heroes = [
        hero for hero in state_entities(state, "heroes")
        if hero.get("dead") is not True
    ]
    if scope == "activeHero":
        active_hero_id = state.get("activeHeroId")
        return [hero for hero in heroes if hero.get("id") == active_hero_id]
    if scope == "anyAlly":
        return heroes
    return []


def effect_requirement_satisfied(
    requirement: dict[str, Any], state: dict[str, Any]
) -> bool:
    selectors = requirement_effect_selectors(requirement)
    if not selectors:
        return False
    entities = effect_requirement_entities(requirement, state)
    for selector in selectors:
        wanted = dict(selector)
        wanted["turnsAtLeast"] = max(
            int(requirement.get("keepTurnsAtLeast", 1)),
            int(wanted.get("turnsAtLeast", 0)),
        )
        if any(entity_has_effect(entity, wanted) for entity in entities):
            return True
    return False


def capability_matches_requirement(
    capability: dict[str, Any], requirement: dict[str, Any]
) -> bool:
    scope = requirement.get("scope")
    target_scope = capability.get("targetScope")
    if scope == "boss" and target_scope != "boss":
        return False
    if scope in {"activeHero", "anyAlly"} and target_scope not in {"ally", "self"}:
        return False
    return any(
        effect_matches(capability, effect_identity_selector(selector))
        for selector in requirement_effect_selectors(requirement)
    )


def effect_requirement_target(
    requirement: dict[str, Any],
    skill: dict[str, Any],
    state: dict[str, Any],
    *,
    capability: dict[str, Any] | None = None,
) -> tuple[int, str] | None:
    valid = {
        target_id
        for target_id in skill.get("validTargetIds", [])
        if isinstance(target_id, int) and not isinstance(target_id, bool)
    }
    if not valid:
        return None
    scope = requirement.get("scope")
    if scope == "boss":
        return select_target({"type": "boss"}, skill, state)
    active_hero_id = state.get("activeHeroId")
    # An effect recipient is not necessarily the command target. Many Chimera
    # skills attack the boss and then buff the whole team (or debuff the boss
    # after targeting self). Prefer self when legal, otherwise use the game's
    # authoritative automatic target set instead of rejecting such providers.
    if isinstance(active_hero_id, int) and active_hero_id in valid:
        self_target = select_target({"type": "self"}, skill, state)
        if self_target is not None:
            return self_target
    automatic = select_target({"type": "auto"}, skill, state)
    if automatic is not None:
        return automatic
    heroes = [
        hero
        for hero in state_entities(state, "heroes")
        if hero.get("dead") is not True and hero.get("id") in valid
    ]
    if not heroes:
        return None
    # Prefer self for a friendly skill because a self buff is deterministic and
    # follows the same actor into its later damaging turn. Otherwise use the
    # lowest-health legal ally.
    self_entity = next(
        (hero for hero in heroes if hero.get("id") == active_hero_id), None
    )
    chosen = self_entity or min(
        heroes,
        key=lambda hero: (
            float(hero.get("healthPct", 101))
            if isinstance(hero.get("healthPct"), (int, float))
            else 101.0
        ),
    )
    return int(chosen["id"]), str(chosen.get("name", chosen["id"]))


def effect_target_has_capacity(
    requirement: dict[str, Any],
    target_id: int,
    state: dict[str, Any],
    *,
    capability: dict[str, Any] | None = None,
) -> bool:
    recipients = effect_requirement_entities(requirement, state)
    if not recipients:
        entities = state_entities(state, "heroes") + state_entities(state, "bosses")
        fallback = next(
            (entity for entity in entities if entity.get("id") == target_id), None
        )
        recipients = [fallback] if fallback is not None else []
    if not recipients:
        return False
    for selector in requirement_effect_selectors(requirement):
        if any(
            entity_has_effect(recipient, effect_identity_selector(selector))
            for recipient in recipients
        ):
            return True
    polarity = effect_polarity(capability)
    if polarity is None:
        polarities = {
            value
            for selector in requirement_effect_selectors(requirement)
            if (value := effect_polarity(selector)) is not None
        }
        if len(polarities) == 1:
            polarity = next(iter(polarities))
    if polarity == "buff":
        return any(buff_count(recipient) < 10 for recipient in recipients)
    if polarity == "debuff":
        return any(debuff_count(recipient) < 10 for recipient in recipients)
    return any(effect_count(recipient) < 10 for recipient in recipients)


KNOWN_SKILL_MECHANICS: dict[int, frozenset[str]] = {
    # Lady Mikage: both attacks explicitly call one/all allies into the hit.
    82501: frozenset({"allyAttack"}),
    82503: frozenset({"allyAttack"}),
}


def skill_mechanics(skill: dict[str, Any]) -> set[str]:
    skill_type_id = skill.get("typeId")
    result = set(
        KNOWN_SKILL_MECHANICS.get(skill_type_id, frozenset())
        if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool)
        else ()
    )
    description = str(
        skill.get("description")
        or (
            _INITIAL_SKILL_DESCRIPTIONS.get(skill_type_id, "")
            if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool)
            else ""
        )
    ).casefold()
    compact = " ".join(description.replace("<", " <").split())
    if any(
        token in compact
        for token in (
            "组队攻击",
            "一起攻击",
            "加入战斗",
            "join the attack",
            "team up",
            "ally attack",
        )
    ):
        result.add("allyAttack")
    if "反击" in compact or "counterattack" in compact:
        result.add("counterattack")
    if any(
        token in compact
        for token in ("敌人最大生命值", "enemy max hp", "enemy's max hp")
    ):
        result.add("enemyMaxHpDamage")
    if any(token in compact for token in ("复活所有", "复活多名", "revives all")):
        result.add("multiTargetRevive")
    if any(token in compact for token in ("反弹伤害", "reflect damage")):
        result.add("reflectDamage")
    if "苦痛连接" in compact or "pain link" in compact:
        result.add("painLink")
    return result


def skill_has_forbidden_effect(
    skill_type_id: int,
    capability_memory: SkillCapabilityMemory,
    forbidden_effect_type_ids: set[int],
) -> bool:
    return bool(
        forbidden_effect_type_ids
        and any(
            capability.get("effectTypeId") in forbidden_effect_type_ids
            for capability in capability_memory.capabilities_for(skill_type_id)
        )
    )


def skill_violates_trial_recipe(
    skill: dict[str, Any],
    recipe: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
) -> bool:
    skill_type_id = skill.get("typeId")
    if not isinstance(skill_type_id, int) or isinstance(skill_type_id, bool):
        return True
    forbidden = {
        value
        for value in recipe.get("forbiddenBossEffectTypeIds", [])
        if isinstance(value, int) and not isinstance(value, bool)
    }
    if skill_has_forbidden_effect(skill_type_id, capability_memory, forbidden):
        return True
    mechanics = skill_mechanics(skill)
    required = set(recipe.get("requiredMechanics", []))
    return bool(
        ("excludeEnemyMaxHpDamage" in required and "enemyMaxHpDamage" in mechanics)
        or ("excludeCounterattack" in required and "counterattack" in mechanics)
    )


def maintain_effects_decision(
    name: str,
    action: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    forbidden_effect_type_ids: set[int] | None = None,
    excluded_skill_type_ids: set[int] | None = None,
    trial_id: int | None = None,
) -> Decision | None:
    requirements = [
        requirement
        for requirement in action.get("requirements", [])
        if isinstance(requirement, dict)
        and not effect_requirement_satisfied(requirement, state)
    ]
    if not requirements:
        return None
    forbidden = forbidden_effect_type_ids or set()
    excluded = excluded_skill_type_ids or set()
    ready_skills = [
        skill
        for skill in state.get("skills", [])
        if isinstance(skill, dict)
        and skill.get("ready") is True
        and skill.get("blocked") is not True
        and skill.get("passive") is not True
        and isinstance(skill.get("typeId"), int)
        and skill.get("typeId") not in excluded
        and not skill_has_forbidden_effect(
            int(skill["typeId"]), capability_memory, forbidden
        )
    ]

    # Known providers always take priority over exploration.
    for requirement in requirements:
        for skill in ready_skills:
            skill_type_id = int(skill["typeId"])
            for capability in capability_memory.capabilities_for(skill_type_id):
                if not capability_matches_requirement(capability, requirement):
                    continue
                target = effect_requirement_target(
                    requirement,
                    skill,
                    state,
                    capability=capability,
                )
                if target is None or not effect_target_has_capacity(
                    requirement, target[0], state, capability=capability
                ):
                    continue
                return Decision(
                    rule=f"{name}：维持必要效果",
                    skill=skill,
                    target_id=target[0],
                    target_label=target[1],
                    trial_id=trial_id,
                )

    if action.get("probeUnknownSkills") is not True:
        return None
    transform = select_transform_skill(state)
    for requirement in requirements:
        candidates = sorted(
            ready_skills,
            key=lambda skill: int(skill.get("slot", 0)),
            reverse=True,
        )
        for skill in candidates:
            skill_type_id = int(skill["typeId"])
            if (
                capability_memory.was_probed(skill_type_id)
                or capability_memory.capabilities_for(skill_type_id)
            ):
                continue
            is_transform = bool(
                transform is not None
                and transform.get("typeId") == skill_type_id
                and transform.get("slot") == skill.get("slot")
            )
            if is_transform and action.get("probeTransforms") is not True:
                continue
            # Basic attacks rarely teach a missing support effect and are kept
            # as the ordinary fallback instead of spending the probe budget.
            if skill.get("slot") == 1:
                continue
            target = effect_requirement_target(requirement, skill, state)
            if target is None or not effect_target_has_capacity(
                requirement, target[0], state
            ):
                continue
            return Decision(
                rule=f"{name}：学习未知技能效果",
                skill=skill,
                target_id=target[0],
                target_label=target[1],
                capability_probe=True,
                trial_id=trial_id,
            )
    return None


_TRIAL_RECIPE_CACHE: dict[int, dict[str, Any]] | None = None


def load_trial_recipes(
    path: Path = DEFAULT_TRIAL_RECIPES,
) -> dict[int, dict[str, Any]]:
    global _TRIAL_RECIPE_CACHE
    if path == DEFAULT_TRIAL_RECIPES and _TRIAL_RECIPE_CACHE is not None:
        return _TRIAL_RECIPE_CACHE
    payload = load_json(path)
    raw_recipes = payload.get("recipes")
    if not isinstance(raw_recipes, list):
        raise ValueError("trial recipe file needs a recipes array")
    recipes: dict[int, dict[str, Any]] = {}
    for index, recipe in enumerate(raw_recipes):
        if not isinstance(recipe, dict):
            raise ValueError(f"trial recipe {index} must be an object")
        trial_id = recipe.get("trialId")
        if (
            not isinstance(trial_id, int)
            or isinstance(trial_id, bool)
            or trial_id <= 0
            or trial_id in recipes
        ):
            raise ValueError(f"trial recipe {index} has an invalid or duplicate trialId")
        if recipe.get("automation") not in {"automatic", "assisted", "manual"}:
            raise ValueError(f"trial recipe {trial_id} has invalid automation")
        if recipe.get("actionGoal") not in {
            "damageBoss",
            "applyDistinctEffects",
            "periodicDamage",
            "survive",
            "absorbDamage",
            "reflectDamage",
            "resistDebuffs",
            "manual",
        }:
            raise ValueError(f"trial recipe {trial_id} has invalid actionGoal")
        requirements = recipe.get("requirements", [])
        if not isinstance(requirements, list):
            raise ValueError(f"trial recipe {trial_id} requirements must be an array")
        for requirement in requirements:
            if (
                not isinstance(requirement, dict)
                or requirement.get("scope") not in {"boss", "activeHero", "anyAlly"}
                or not requirement_effect_selectors(requirement)
            ):
                raise ValueError(f"trial recipe {trial_id} has an invalid requirement")
        difficulty_overrides = recipe.get("difficultyOverrides", {})
        if not isinstance(difficulty_overrides, dict):
            raise ValueError(
                f"trial recipe {trial_id} difficultyOverrides must be an object"
            )
        for difficulty_id, override in difficulty_overrides.items():
            if (
                difficulty_id not in {"1", "2", "3", "4", "5", "6"}
                or not isinstance(override, dict)
            ):
                raise ValueError(
                    f"trial recipe {trial_id} has an invalid difficulty override"
                )
            for field, value in override.items():
                if field not in {
                    "minimumBossDebuffs",
                    "minimumActiveHeroBuffs",
                    "maximumBossBuffs",
                    "minimumLivingAllies",
                } or (
                    not isinstance(value, int)
                    or isinstance(value, bool)
                    or value < 0
                ):
                    raise ValueError(
                        f"trial recipe {trial_id} has invalid {field} for "
                        f"difficulty {difficulty_id}"
                    )
        recipes[trial_id] = dict(recipe)
    if path == DEFAULT_TRIAL_RECIPES:
        _TRIAL_RECIPE_CACHE = recipes
    return recipes


def canonical_trial_recipe_id(trial_id: int) -> int:
    """Locate the shared recipe skeleton for a trial ordinal."""
    offset = trial_id - 8_000_000
    difficulty_id, ordinal = divmod(offset, 100)
    if 1 <= difficulty_id <= 6 and 1 <= ordinal <= 27:
        return (
            8_000_000
            + CANONICAL_TRIAL_RECIPE_DIFFICULTY_ID * 100
            + ordinal
        )
    return trial_id


def trial_recipe_for_id(
    recipes: dict[int, dict[str, Any]], trial_id: int
) -> dict[str, Any] | None:
    recipe = recipes.get(canonical_trial_recipe_id(trial_id))
    if recipe is None:
        return None
    effective = dict(recipe)
    offset = trial_id - 8_000_000
    difficulty_id, ordinal = divmod(offset, 100)
    if 1 <= difficulty_id <= 6 and 1 <= ordinal <= 27:
        overrides = recipe.get("difficultyOverrides", {})
        override = (
            overrides.get(str(difficulty_id))
            if isinstance(overrides, dict)
            else None
        )
        if isinstance(override, dict):
            effective.update(override)
        effective["trialId"] = trial_id
        effective["allianceDifficultyId"] = difficulty_id
    effective.pop("difficultyOverrides", None)
    return effective


def effect_type_identity(effect: dict[str, Any]) -> tuple[str, str]:
    effect_type_id = effect.get("effectTypeId")
    if isinstance(effect_type_id, int) and not isinstance(effect_type_id, bool):
        return "type", str(effect_type_id)
    effect_kind_id = effect.get("effectKindId")
    if isinstance(effect_kind_id, int) and not isinstance(effect_kind_id, bool):
        return "kind", str(effect_kind_id)
    return "name", str(effect.get("effectKind", ""))


def select_ready_boss_damage(
    name: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory | None = None,
    *,
    trial_id: int | None = None,
    preferred_skill_type_ids: tuple[int, ...] = (),
    recipe: dict[str, Any] | None = None,
    excluded_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    boss = current_boss(state)
    if boss is None or not isinstance(boss.get("id"), int):
        return None
    boss_id = int(boss["id"])
    excluded = excluded_skill_type_ids or set()
    candidates = [
        skill
        for skill in state.get("skills", [])
        if isinstance(skill, dict)
        and skill.get("ready") is True
        and skill.get("blocked") is not True
        and skill.get("passive") is not True
        and boss_id in skill.get("validTargetIds", [])
        and skill.get("typeId") not in excluded
        and (
            recipe is None
            or capability_memory is None
            or not skill_violates_trial_recipe(
                skill, recipe, capability_memory
            )
        )
    ]
    preferred_rank = {
        skill_type_id: len(preferred_skill_type_ids) - index
        for index, skill_type_id in enumerate(preferred_skill_type_ids)
    }

    def support_utility(value: dict[str, Any]) -> int:
        skill_type_id = value.get("typeId")
        if (
            capability_memory is None
            or not isinstance(skill_type_id, int)
            or isinstance(skill_type_id, bool)
        ):
            return 0
        seen: set[tuple[Any, ...]] = set()
        score = 0
        for capability in capability_memory.capabilities_for(skill_type_id):
            identity = (
                capability.get("targetScope"),
                capability.get("effectTypeId"),
                capability.get("effectKindId"),
                capability.get("effectKind"),
            )
            if identity in seen:
                continue
            seen.add(identity)
            scope = capability.get("targetScope")
            # Team-wide buffs and boss debuffs usually contribute more than
            # their caster's direct hit, especially for support champions.
            score += 2 if scope in {"ally", "boss"} else 1
        return score

    def priority(value: dict[str, Any]) -> tuple[int, int, int, int, float, int]:
        skill_type_id = value.get("typeId")
        score = (
            capability_memory.damage_score(skill_type_id, trial_id)
            if capability_memory is not None
            and isinstance(skill_type_id, int)
            and not isinstance(skill_type_id, bool)
            else None
        )
        configured_rank = (
            preferred_rank.get(skill_type_id, 0)
            if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool)
            else 0
        )
        # A form-specific default policy is the user's strongest combat signal.
        # Without one, known team/boss utility outranks direct-hit history;
        # damage remains the tiebreaker and unknown skills still get bounded
        # exploration instead of being permanently ignored.
        return (
            int(configured_rank > 0),
            configured_rank,
            support_utility(value),
            1 if score is None else 0,
            float(score or 0),
            int(value.get("slot", 0)),
        )

    skill = max(candidates, key=priority, default=None)
    if skill is None:
        return None
    skill_type_id = skill.get("typeId")
    selection_reason = (
        "沿用当前形态技能优先级"
        if isinstance(skill_type_id, int) and preferred_rank.get(skill_type_id, 0) > 0
        else "综合辅助价值与历史伤害"
    )
    return Decision(
        rule=f"{name}（{selection_reason}）",
        skill=skill,
        target_id=boss_id,
        target_label=str(boss.get("name", "奇美拉")),
        trial_id=trial_id,
    )


PREPARATION_PROTECTIVE_EFFECT_KINDS = {
    "Shield",
    "Negator",
    "StatusIncreaseDefence",
    "ReduceDamageTaken",
    "BlockDebuff",
    "Unkillable",
    "ReviveOnDeath",
}


def adaptive_combat_decision(
    name: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    excluded_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    """Use a hero's useful ready skills when no trial-specific action applies.

    Explicit default rules remain the primary baseline.  This is the final
    baseline for an automatic-trial policy without a usable default rule, so it
    prefers revival, urgent known protection and ordinary cooldown skills over
    repeatedly falling back to the basic attack.
    """
    excluded = excluded_skill_type_ids or set()
    heroes = state_entities(state, "heroes")
    dead_hero_ids = {
        hero.get("id")
        for hero in heroes
        if hero.get("dead") is True and isinstance(hero.get("id"), int)
    }
    living_health = [
        float(hero["healthPct"])
        for hero in heroes
        if hero.get("dead") is not True
        and isinstance(hero.get("healthPct"), (int, float))
        and not isinstance(hero.get("healthPct"), bool)
    ]
    team_needs_protection = bool(living_health and min(living_health) <= 50.0)
    transform = select_transform_skill(state)
    candidates: list[
        tuple[tuple[int, int, int, int, float, int], dict[str, Any], tuple[int, str], str]
    ] = []
    for skill in state.get("skills", []):
        if (
            not isinstance(skill, dict)
            or skill.get("ready") is not True
            or skill.get("blocked") is True
            or skill.get("passive") is True
        ):
            continue
        skill_type_id = skill.get("typeId")
        if isinstance(skill_type_id, int) and skill_type_id in excluded:
            continue
        target = select_target({"type": "auto"}, skill, state)
        if target is None:
            continue
        capabilities = (
            capability_memory.capabilities_for(skill_type_id)
            if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool)
            else []
        )
        revives_dead = target[0] in dead_hero_ids
        protective = team_needs_protection and any(
            capability.get("targetScope") in {"self", "ally"}
            and capability.get("effectKind") in PREPARATION_PROTECTIVE_EFFECT_KINDS
            for capability in capabilities
        )
        is_transform = transform is skill
        slot = int(skill.get("slot", 0))
        damage_score = (
            capability_memory.damage_score(skill_type_id)
            if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool)
            else None
        )
        rank = (
            int(revives_dead),
            int(protective),
            int(not is_transform),
            int(slot > 1),
            float(damage_score) if damage_score is not None else -1.0,
            slot,
        )
        reason = (
            "优先复活阵亡队友"
            if revives_dead
            else "队伍低生命，优先使用已知防护技能"
            if protective
            else "按常规技能优先级继续战斗"
        )
        candidates.append((rank, skill, target, reason))
    if not candidates:
        return None
    _, skill, target, reason = max(candidates, key=lambda item: item[0])
    return Decision(
        rule=f"{name}：{reason}",
        skill=skill,
        target_id=target[0],
        target_label=target[1],
    )


def select_upcoming_trial_preparation(
    name: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    requirements: list[dict[str, Any]],
) -> Decision | None:
    """Protect the team while preserving cooldown-based trial providers."""
    reserved: set[int] = set()
    ready_skills = [
        skill
        for skill in state.get("skills", [])
        if isinstance(skill, dict)
        and skill.get("ready") is True
        and skill.get("blocked") is not True
        and skill.get("passive") is not True
        and isinstance(skill.get("typeId"), int)
    ]
    for skill in ready_skills:
        skill_type_id = int(skill["typeId"])
        if int(skill.get("slot", 0)) <= 1:
            continue
        if any(
            capability_matches_requirement(capability, requirement)
            for requirement in requirements
            for capability in capability_memory.capabilities_for(skill_type_id)
        ):
            reserved.add(skill_type_id)

    for skill in sorted(
        ready_skills, key=lambda value: int(value.get("slot", 0)), reverse=True
    ):
        skill_type_id = int(skill["typeId"])
        if skill_type_id in reserved:
            continue
        capabilities = capability_memory.capabilities_for(skill_type_id)
        # Share-damage can move lethal damage onto the wrong champion, so it is
        # deliberately not treated as a generic preparation defence.
        if any(capability.get("effectKind") == "ShareDamage" for capability in capabilities):
            continue
        for capability in capabilities:
            if (
                capability.get("targetScope") not in {"self", "ally"}
                or capability.get("effectKind") not in PREPARATION_PROTECTIVE_EFFECT_KINDS
            ):
                continue
            requirement = {
                "scope": "activeHero"
                if capability.get("targetScope") == "self"
                else "anyAlly",
                "effect": effect_identity_selector(capability),
                "keepTurnsAtLeast": 0,
            }
            target = effect_requirement_target(
                requirement, skill, state, capability=capability
            )
            if target is None:
                continue
            return Decision(
                rule=f"{name}：先建立保护并保留试炼关键技能",
                skill=skill,
                target_id=target[0],
                target_label=target[1],
            )
    return adaptive_combat_decision(
        f"{name}：保留试炼关键技能",
        state,
        capability_memory,
        excluded_skill_type_ids=reserved,
    )


def new_effect_decision(
    name: str,
    scope: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    forbidden_effect_type_ids: set[int] | None = None,
    excluded_skill_type_ids: set[int] | None = None,
    probe_unknown_skills: bool = False,
    probe_transforms: bool = False,
    trial_id: int | None = None,
) -> Decision | None:
    forbidden = forbidden_effect_type_ids or set()
    excluded = excluded_skill_type_ids or set()
    if scope == "boss":
        target_entities = [current_boss(state)]
    else:
        target_entities = effect_requirement_entities(
            {"scope": "activeHero" if scope == "activeHero" else "anyAlly"},
            state,
        )
    target_entities = [entity for entity in target_entities if entity is not None]
    present = {
        effect_type_identity(effect)
        for entity in target_entities
        for effect in entity.get("effects", [])
        if isinstance(effect, dict)
    }
    ready_skills = [
        skill
        for skill in state.get("skills", [])
        if isinstance(skill, dict)
        and skill.get("ready") is True
        and skill.get("blocked") is not True
        and skill.get("passive") is not True
        and isinstance(skill.get("typeId"), int)
        and skill.get("typeId") not in excluded
        and not skill_has_forbidden_effect(
            int(skill["typeId"]), capability_memory, forbidden
        )
    ]
    for skill in sorted(
        ready_skills, key=lambda value: int(value.get("slot", 0)), reverse=True
    ):
        skill_type_id = int(skill["typeId"])
        for capability in capability_memory.capabilities_for(skill_type_id):
            target_scope = capability.get("targetScope")
            if scope == "boss" and target_scope != "boss":
                continue
            if scope != "boss" and target_scope not in {"self", "ally"}:
                continue
            effect_type_id = capability.get("effectTypeId")
            if isinstance(effect_type_id, int) and effect_type_id in forbidden:
                continue
            if effect_type_identity(capability) in present:
                continue
            selector: dict[str, Any]
            if isinstance(effect_type_id, int):
                selector = {"effectTypeId": effect_type_id}
            else:
                selector = {"kind": capability.get("effectKind")}
            requirement = {
                "scope": scope,
                "effect": selector,
                "keepTurnsAtLeast": 0,
            }
            target = effect_requirement_target(
                requirement, skill, state, capability=capability
            )
            if target is None or not effect_target_has_capacity(
                requirement, target[0], state, capability=capability
            ):
                continue
            return Decision(
                rule=name,
                skill=skill,
                target_id=target[0],
                target_label=target[1],
                trial_id=trial_id,
            )

    if not probe_unknown_skills:
        return None
    transform = select_transform_skill(state)
    for skill in sorted(
        ready_skills, key=lambda value: int(value.get("slot", 0)), reverse=True
    ):
        skill_type_id = int(skill["typeId"])
        if (
            skill.get("slot") == 1
            or capability_memory.was_probed(skill_type_id)
            or capability_memory.capabilities_for(skill_type_id)
        ):
            continue
        is_transform = bool(
            transform is not None
            and transform.get("typeId") == skill_type_id
            and transform.get("slot") == skill.get("slot")
        )
        if is_transform and not probe_transforms:
            continue
        synthetic = {
            "scope": scope,
            "effect": {"kind": "__unknown_effect_probe__"},
            "keepTurnsAtLeast": 0,
        }
        target = effect_requirement_target(synthetic, skill, state)
        if target is None or not effect_target_has_capacity(
            synthetic, target[0], state
        ):
            continue
        return Decision(
            rule=f"{name}：学习未知技能效果",
            skill=skill,
            target_id=target[0],
            target_label=target[1],
            capability_probe=True,
            trial_id=trial_id,
        )
    return None


def trial_progress_values(trial: dict[str, Any]) -> tuple[float | None, float | None]:
    current = trial.get("current")
    target = trial.get("target")
    return (
        float(current)
        if isinstance(current, (int, float)) and not isinstance(current, bool)
        else None,
        float(target)
        if isinstance(target, (int, float)) and not isinstance(target, bool)
        else None,
    )


def trial_progress_text(trial: dict[str, Any]) -> str:
    current, target = trial_progress_values(trial)
    if current is not None and target is not None and target > 0:
        if trial.get("basedOnDamage") is True or target >= 1000:
            return f"{current:g}/{target:g}"
        return f"{int(round(current))}/{int(round(target))}"
    ratio = trial.get("progressRatio")
    if isinstance(ratio, (int, float)) and not isinstance(ratio, bool):
        return f"{max(0.0, min(float(ratio), 1.0)) * 100:.0f}%"
    return "等待游戏计数"


def trial_used_skill_type_ids(
    planner_state: dict[str, Any] | None,
    trial_id: int,
) -> set[int]:
    if not isinstance(planner_state, dict):
        return set()
    raw = planner_state.get("trialContributors", {}).get(str(trial_id), [])
    return {
        value
        for value in raw
        if isinstance(value, int) and not isinstance(value, bool) and value > 0
    }


def distinct_effect_progress_decision(
    name: str,
    scope: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    trial_id: int,
    forbidden_effect_type_ids: set[int] | None = None,
    excluded_skill_type_ids: set[int] | None = None,
    used_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    """Prefer the ready skill that can add the most still-useful identities."""
    forbidden = forbidden_effect_type_ids or set()
    excluded = excluded_skill_type_ids or set()
    used = used_skill_type_ids or set()
    targets = (
        [current_boss(state)]
        if scope == "boss"
        else effect_requirement_entities(
            {"scope": "activeHero" if scope == "activeHero" else "anyAlly"},
            state,
        )
    )
    present = {
        effect_type_identity(effect)
        for entity in targets
        if isinstance(entity, dict)
        for effect in entity.get("effects", [])
        if isinstance(effect, dict)
    }
    candidates: list[
        tuple[tuple[int, int, int, float, int], dict[str, Any], tuple[int, str]]
    ] = []
    for skill in state.get("skills", []):
        if (
            not isinstance(skill, dict)
            or skill.get("ready") is not True
            or skill.get("blocked") is True
            or skill.get("passive") is True
            or not isinstance(skill.get("typeId"), int)
        ):
            continue
        skill_type_id = int(skill["typeId"])
        if skill_type_id in excluded or skill_has_forbidden_effect(
            skill_type_id, capability_memory, forbidden
        ):
            continue
        capabilities = [
            capability
            for capability in capability_memory.capabilities_for(skill_type_id)
            if (
                scope == "boss"
                and capability.get("targetScope") == "boss"
                and effect_polarity(capability) != "buff"
            )
            or (
                scope != "boss"
                and capability.get("targetScope") in {"self", "ally"}
                and effect_polarity(capability) != "debuff"
            )
        ]
        if not capabilities:
            continue
        identities = {effect_type_identity(capability) for capability in capabilities}
        new_identities = identities - present
        if not new_identities and skill_type_id in used:
            continue
        representative = next(
            (
                capability
                for capability in capabilities
                if effect_type_identity(capability) in new_identities
            ),
            capabilities[0],
        )
        requirement = {
            "scope": scope,
            "effect": effect_identity_selector(representative),
            "keepTurnsAtLeast": 0,
        }
        target = effect_requirement_target(
            requirement, skill, state, capability=representative
        )
        if target is None or not effect_target_has_capacity(
            requirement, target[0], state, capability=representative
        ):
            continue
        damage = capability_memory.damage_score(skill_type_id, trial_id) or 0.0
        rank = (
            int(skill_type_id not in used),
            len(new_identities),
            len(identities),
            float(damage),
            int(skill.get("slot", 0)),
        )
        candidates.append((rank, skill, target))
    if not candidates:
        return None
    _, skill, target = max(candidates, key=lambda item: item[0])
    return Decision(
        rule=name,
        skill=skill,
        target_id=target[0],
        target_label=target[1],
        trial_id=trial_id,
    )


PERIODIC_DAMAGE_EFFECT_KINDS = frozenset(
    {"ContinuousDamage", "IncreasePoisoning", "FireMark", "ElectricMark"}
)
PERIODIC_DAMAGE_EFFECT_TYPE_IDS = frozenset({80, 81, 470, 500})


def periodic_damage_skill_decision(
    name: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    trial_id: int,
    recipe: dict[str, Any],
    excluded_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    excluded = excluded_skill_type_ids or set()
    boss = current_boss(state)
    if boss is None:
        return None
    candidates: list[tuple[int, float, int, dict[str, Any], tuple[int, str]]] = []
    for skill in state.get("skills", []):
        if (
            not isinstance(skill, dict)
            or skill.get("ready") is not True
            or skill.get("blocked") is True
            or skill.get("passive") is True
            or not isinstance(skill.get("typeId"), int)
        ):
            continue
        skill_type_id = int(skill["typeId"])
        if skill_type_id in excluded or skill_violates_trial_recipe(
            skill, recipe, capability_memory
        ):
            continue
        periodic = [
            capability
            for capability in capability_memory.capabilities_for(skill_type_id)
            if capability.get("targetScope") == "boss"
            and (
                capability.get("effectTypeId") in PERIODIC_DAMAGE_EFFECT_TYPE_IDS
                or capability.get("effectKind") in PERIODIC_DAMAGE_EFFECT_KINDS
            )
        ]
        if not periodic:
            continue
        target = select_target({"type": "boss"}, skill, state)
        if target is None:
            continue
        candidates.append(
            (
                len({effect_type_identity(value) for value in periodic}),
                float(capability_memory.damage_score(skill_type_id, trial_id) or 0),
                int(skill.get("slot", 0)),
                skill,
                target,
            )
        )
    if not candidates:
        return None
    _, _, _, skill, target = max(candidates, key=lambda item: item[:3])
    return Decision(
        rule=name,
        skill=skill,
        target_id=target[0],
        target_label=target[1],
        trial_id=trial_id,
    )


def mechanic_trial_decision(
    name: str,
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    *,
    trial_id: int,
    recipe: dict[str, Any],
    excluded_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    excluded = excluded_skill_type_ids or set()
    required = set(recipe.get("requiredMechanics", []))
    wanted: set[str] = set()
    if "allyAttackDamage" in required:
        wanted.add("allyAttack")
    if "counterattackDamage" in required:
        wanted.add("counterattack")
    if "multiTargetRevive" in required:
        wanted.add("multiTargetRevive")
    if "reflectDamage" in required or "passiveReflect" in required:
        wanted.add("reflectDamage")
    if "painLink" in required:
        wanted.add("painLink")
    if not wanted:
        return None
    for skill in sorted(
        (item for item in state.get("skills", []) if isinstance(item, dict)),
        key=lambda item: int(item.get("slot", 0)),
        reverse=True,
    ):
        skill_type_id = skill.get("typeId")
        if (
            skill.get("ready") is not True
            or skill.get("blocked") is True
            or skill.get("passive") is True
            or not isinstance(skill_type_id, int)
            or skill_type_id in excluded
            or skill_violates_trial_recipe(skill, recipe, capability_memory)
            or skill_mechanics(skill).isdisjoint(wanted)
        ):
            continue
        target = select_target({"type": "auto"}, skill, state)
        if target is None:
            continue
        return Decision(
            rule=name,
            skill=skill,
            target_id=target[0],
            target_label=target[1],
            trial_id=trial_id,
        )
    return None


def active_provider_skill_ids_for_recipe(
    recipe: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
) -> set[int]:
    """Return this actor's non-basic skills that a near-future trial needs."""
    requirements = [
        value for value in recipe.get("requirements", []) if isinstance(value, dict)
    ]
    goal = recipe.get("actionGoal")
    required_mechanics = set(recipe.get("requiredMechanics", []))
    result: set[int] = set()
    for skill in state.get("skills", []):
        if (
            not isinstance(skill, dict)
            or not isinstance(skill.get("typeId"), int)
            or int(skill.get("slot", 0)) <= 1
            or skill.get("passive") is True
            or skill_violates_trial_recipe(skill, recipe, capability_memory)
        ):
            continue
        skill_type_id = int(skill["typeId"])
        capabilities = capability_memory.capabilities_for(skill_type_id)
        supplies_requirement = any(
            capability_matches_requirement(capability, requirement)
            for capability in capabilities
            for requirement in requirements
        )
        supplies_count = (
            int(recipe.get("minimumBossDebuffs", 0)) > 0
            and any(capability.get("targetScope") == "boss" for capability in capabilities)
        ) or (
            int(recipe.get("minimumActiveHeroBuffs", 0)) > 0
            and any(
                capability.get("targetScope") in {"self", "ally"}
                for capability in capabilities
            )
        )
        mechanics = skill_mechanics(skill)
        supplies_mechanic = bool(
            ("allyAttackDamage" in required_mechanics and "allyAttack" in mechanics)
            or ("counterattackDamage" in required_mechanics and "counterattack" in mechanics)
            or ("multiTargetRevive" in required_mechanics and "multiTargetRevive" in mechanics)
        )
        supplies_periodic = goal == "periodicDamage" and any(
            capability.get("effectKind") in PERIODIC_DAMAGE_EFFECT_KINDS
            or capability.get("effectTypeId") in PERIODIC_DAMAGE_EFFECT_TYPE_IDS
            for capability in capabilities
        )
        if supplies_requirement or supplies_count or supplies_mechanic or supplies_periodic:
            result.add(skill_type_id)
    return result


def execute_trial_recipe_decision(
    name: str,
    action: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory,
    preferred_skill_type_ids: tuple[int, ...] = (),
    reserved_skill_type_ids: set[int] | None = None,
    planner_state: dict[str, Any] | None = None,
) -> Decision | None:
    reserved = reserved_skill_type_ids or set()
    if reserved:
        # A skill referenced by an explicit strict rule belongs to that rule.
        # Trial automation may observe effects it already produced, but must not
        # spend the skill while the strict rule is waiting for its full condition.
        state = {
            **state,
            "skills": [
                skill
                for skill in state.get("skills", [])
                if not isinstance(skill, dict)
                or skill.get("typeId") not in reserved
            ],
        }
    try:
        recipes = load_trial_recipes()
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    trials = trial_status_by_id(state)
    requested_ids = configured_trial_ids(action.get("trialIds"))
    live_eligible = [
        trial_id
        for trial_id, trial in trials.items()
        if trial.get("eligibleNow") is True and trial.get("completed") is not True
    ]
    live_eligible_set = set(live_eligible)
    eligible_ids = (
        [trial_id for trial_id in requested_ids if trial_id in live_eligible_set]
        if requested_ids
        else live_eligible
    )
    if not eligible_ids and requested_ids:
        # Two boss turns are enough to avoid wasting a key cooldown immediately
        # before the relevant form, while remaining short enough not to replace
        # the user's normal rotation through an entire Ultimate phase.
        prepare_within = int(action.get("prepareWithinBossTurns", 2))
        remaining = turns_until_form_change(state)
        upcoming_form = canonical_chimera_form(next_chimera_form(state))
        if (
            prepare_within > 0
            and isinstance(remaining, int)
            and 0 <= remaining <= prepare_within
        ):
            for trial_id in requested_ids:
                trial = trials.get(trial_id, {})
                recipe = trial_recipe_for_id(recipes, trial_id)
                if (
                    trial.get("completed") is not True
                    and recipe
                    and canonical_chimera_form(recipe.get("form")) == upcoming_form
                ):
                    requirements = [
                        requirement
                        for requirement in recipe.get("requirements", [])
                        if isinstance(requirement, dict)
                    ]
                    preparation = maintain_effects_decision(
                        f"{name} · 为{recipe.get('name', trial_id)}准备：提前建立条件",
                        {
                            "requirements": requirements,
                            "probeUnknownSkills": False,
                            "probeTransforms": False,
                        },
                        state,
                        capability_memory,
                        forbidden_effect_type_ids={
                            value
                            for value in recipe.get(
                                "forbiddenBossEffectTypeIds", []
                            )
                            if isinstance(value, int)
                            and not isinstance(value, bool)
                        },
                        excluded_skill_type_ids=reserved,
                        trial_id=trial_id,
                    )
                    if preparation is not None:
                        return preparation
                    future_reserved = active_provider_skill_ids_for_recipe(
                        recipe, state, capability_memory
                    )
                    if future_reserved:
                        safe = adaptive_combat_decision(
                            f"{name} · 保留下一试炼关键技能",
                            state,
                            capability_memory,
                            excluded_skill_type_ids=reserved | future_reserved,
                        )
                        if safe is not None:
                            return safe
                    general_preparation = select_upcoming_trial_preparation(
                        f"{name} · 为{recipe.get('name', trial_id)}准备",
                        state,
                        capability_memory,
                        requirements,
                    )
                    if general_preparation is not None:
                        return general_preparation
                    break
    probe_unknown = action.get("probeUnknownSkills") is True
    probe_transforms = action.get("probeTransforms") is True
    for trial_id in eligible_ids:
        recipe = trial_recipe_for_id(recipes, trial_id)
        if not recipe:
            continue
        recipe_name = str(recipe.get("name", trial_id))
        trial = trials.get(trial_id, {})
        progress_label = trial_progress_text(trial)
        forbidden = {
            value
            for value in recipe.get("forbiddenBossEffectTypeIds", [])
            if isinstance(value, int) and not isinstance(value, bool)
        }
        requirements = [
            requirement
            for requirement in recipe.get("requirements", [])
            if isinstance(requirement, dict)
        ]
        maintenance_action = {
            "type": "maintainEffects",
            "requirements": requirements,
            "probeUnknownSkills": probe_unknown,
            "probeTransforms": probe_transforms,
        }
        if requirements:
            maintenance = maintain_effects_decision(
                f"{name} · {recipe_name}",
                maintenance_action,
                state,
                capability_memory,
                forbidden_effect_type_ids=forbidden,
                excluded_skill_type_ids=reserved,
                trial_id=trial_id,
            )
            if maintenance is not None:
                return maintenance
            if not all(
                effect_requirement_satisfied(requirement, state)
                for requirement in requirements
            ):
                # Another enrolled hero may be the provider. Spend this turn
                # without consuming this actor's own near-future provider.
                provider_ids = active_provider_skill_ids_for_recipe(
                    recipe, state, capability_memory
                )
                if provider_ids:
                    safe = adaptive_combat_decision(
                        f"{name} · {recipe_name}（{progress_label}）：等待队友补齐条件",
                        state,
                        capability_memory,
                        excluded_skill_type_ids=reserved | provider_ids,
                    )
                    if safe is not None:
                        return safe
                continue

        boss = current_boss(state)
        active = next(
            (
                hero for hero in state_entities(state, "heroes")
                if hero.get("id") == state.get("activeHeroId")
            ),
            None,
        )
        if boss is not None and any(
            isinstance(effect, dict)
            and effect.get("effectTypeId") in forbidden
            for effect in boss.get("effects", [])
        ):
            continue
        maximum_boss_buffs = int(recipe.get("maximumBossBuffs", 10))
        if boss is not None and buff_count(boss) > maximum_boss_buffs:
            continue
        trial_current, trial_target = trial_progress_values(trial)
        counter_still_open = bool(
            recipe.get("actionGoal") == "applyDistinctEffects"
            and trial_current is not None
            and trial_target is not None
            and trial_current < trial_target
        )
        minimum_boss_debuffs = int(recipe.get("minimumBossDebuffs", 0))
        if minimum_boss_debuffs and (
            debuff_count(boss) < minimum_boss_debuffs or counter_still_open
        ):
            decision = distinct_effect_progress_decision(
                f"{name} · {recipe_name}（{progress_label}）：补充不同Boss减益",
                "boss",
                state,
                capability_memory,
                trial_id=trial_id,
                forbidden_effect_type_ids=forbidden,
                excluded_skill_type_ids=reserved,
                used_skill_type_ids=trial_used_skill_type_ids(
                    planner_state, trial_id
                ),
            )
            if decision is None:
                decision = new_effect_decision(
                    f"{name} · {recipe_name}（{progress_label}）：探索新Boss减益",
                    "boss",
                    state,
                    capability_memory,
                    forbidden_effect_type_ids=forbidden,
                    excluded_skill_type_ids=reserved,
                    probe_unknown_skills=probe_unknown,
                    probe_transforms=probe_transforms,
                    trial_id=trial_id,
                )
            if decision is not None:
                return decision
            continue
        minimum_active_buffs = int(recipe.get("minimumActiveHeroBuffs", 0))
        if minimum_active_buffs and (
            buff_count(active) < minimum_active_buffs or counter_still_open
        ):
            decision = distinct_effect_progress_decision(
                f"{name} · {recipe_name}（{progress_label}）：补充不同行动者增益",
                "activeHero",
                state,
                capability_memory,
                trial_id=trial_id,
                excluded_skill_type_ids=reserved,
                used_skill_type_ids=trial_used_skill_type_ids(
                    planner_state, trial_id
                ),
            )
            if decision is None:
                decision = new_effect_decision(
                    f"{name} · {recipe_name}（{progress_label}）：探索新行动者增益",
                    "activeHero",
                    state,
                    capability_memory,
                    excluded_skill_type_ids=reserved,
                    probe_unknown_skills=probe_unknown,
                    probe_transforms=probe_transforms,
                    trial_id=trial_id,
                )
            if decision is not None:
                return decision
            continue
        minimum_living = int(recipe.get("minimumLivingAllies", 0))
        if minimum_living and sum(
            hero.get("dead") is not True for hero in state_entities(state, "heroes")
        ) < minimum_living:
            continue

        goal = recipe.get("actionGoal")
        if goal == "damageBoss":
            damage = select_ready_boss_damage(
                f"{name} · {recipe_name}（{progress_label}）：条件完整，推进试炼伤害",
                state,
                capability_memory,
                trial_id=trial_id,
                preferred_skill_type_ids=preferred_skill_type_ids,
                recipe=recipe,
                excluded_skill_type_ids=reserved,
            )
            if damage is not None:
                return damage
            continue
        if goal == "periodicDamage":
            periodic = periodic_damage_skill_decision(
                f"{name} · {recipe_name}（{progress_label}）：施加试炼持续伤害",
                state,
                capability_memory,
                trial_id=trial_id,
                recipe=recipe,
                excluded_skill_type_ids=reserved,
            )
            if periodic is not None:
                return periodic
            continue
        if goal == "applyDistinctEffects":
            # The authoritative counter may complete only after the game
            # processes the effect. If no new legal identity exists now, keep
            # the normal rotation instead of repeating a known duplicate.
            continue
        if goal == "manual" or recipe.get("automation") == "manual":
            mechanic = mechanic_trial_decision(
                f"{name} · {recipe_name}（{progress_label}）：执行已识别的专用机制",
                state,
                capability_memory,
                trial_id=trial_id,
                recipe=recipe,
                excluded_skill_type_ids=reserved,
            )
            if mechanic is not None:
                return mechanic
            continue
        if goal in {
            "survive", "absorbDamage", "reflectDamage", "resistDebuffs"
        }:
            defensive = new_effect_decision(
                f"{name} · {recipe_name}（{progress_label}）：补充防护效果",
                "activeHero",
                state,
                capability_memory,
                excluded_skill_type_ids=reserved,
                probe_unknown_skills=probe_unknown,
                probe_transforms=probe_transforms,
                trial_id=trial_id,
            )
            if defensive is not None:
                return defensive
            # Survival-style trials advance through the boss response, not by
            # demanding a player basic attack.  Preserve the configured combat
            # rotation when no useful defensive effect can be added now.
            continue
    # Preserve this actor's providers for the current/next selected chain
    # milestone. Returning a safe alternative here prevents a later default
    # rule from putting the only provider on cooldown just before it is needed.
    reservation_candidates = list(eligible_ids)
    reservation_candidates.extend(
        trial_id
        for trial_id in requested_ids
        if trial_id not in reservation_candidates
        and trials.get(trial_id, {}).get("completed") is not True
    )
    current_form = canonical_chimera_form(
        state.get("chimera", {}).get("currentForm")
    )
    for trial_id in reservation_candidates:
        recipe = trial_recipe_for_id(recipes, trial_id)
        if not recipe:
            continue
        recipe_form = canonical_chimera_form(recipe.get("form"))
        if recipe_form != current_form and trial_id not in eligible_ids:
            continue
        provider_ids = active_provider_skill_ids_for_recipe(
            recipe, state, capability_memory
        )
        if not provider_ids:
            continue
        safe = adaptive_combat_decision(
            f"{name} · 保留试炼 {trial_id} 的关键技能",
            state,
            capability_memory,
            excluded_skill_type_ids=reserved | provider_ids,
        )
        if safe is not None:
            return safe
    # Automatic trials are still an overlay: when this actor has no relevant
    # provider, its configured default rule remains the combat baseline.
    return None


DEFAULT_POLICY_SCOPE_KEYS = frozenset(
    {
        "form",
        "activeHeroTypeId",
        "activeHeroFormIndex",
        "activeHeroIsMetamorph",
        "activeHeroIsTransformed",
    }
)

# These conditions determine whether a strict rule belongs to the current
# trial window at all. Unlike effect/cooldown/timing conditions, a different or
# completed trial is not something worth reserving a skill for.
STRICT_RESERVATION_SCOPE_KEYS = DEFAULT_POLICY_SCOPE_KEYS | frozenset(
    {
        "activeTrialsAll",
        "activeTrialsAny",
        "eligibleTrialsAll",
        "eligibleTrialsAny",
    }
)


def is_basic_skill(action: dict[str, Any], state: dict[str, Any]) -> bool:
    """A basic (slot 1, no cooldown) skill is never reserved for a rule.

    It has no cooldown to preserve, and it is the one skill an actor can
    always use: reserving it for a future strict or trial condition leaves the
    actor with no action whenever its other skills are cooling down.
    """
    if action.get("skillSlot") == 1:
        return True
    skill_type_id = action.get("skillTypeId")
    live_skill = next(
        (
            skill
            for skill in state.get("skills", [])
            if isinstance(skill, dict) and skill.get("typeId") == skill_type_id
        ),
        None,
    )
    if not isinstance(live_skill, dict):
        return False
    return live_skill.get("slot") == 1 or live_skill.get("defaultCooldown") == 0


def strict_rule_reserved_skill_ids(
    rules: list[Any], state: dict[str, Any]
) -> set[int]:
    reserved: set[int] = set()
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        action = rule.get("action")
        if not isinstance(action, dict) or action.get("type") not in {"cast", "transform"}:
            continue
        when = rule.get("when", {})
        if not isinstance(when, dict) or not matches(
            {
                key: value
                for key, value in when.items()
                if key in STRICT_RESERVATION_SCOPE_KEYS
            },
            state,
        ):
            continue
        if is_basic_skill(action, state):
            continue
        skill_type_id = action.get("skillTypeId")
        if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool):
            reserved.add(skill_type_id)
    return reserved


def trial_rule_skill_owners(rules: list[Any], state: dict[str, Any]) -> dict[int, list[dict]]:
    """Trial-specific casts own their skill while their trial scope applies."""
    owners: dict[int, list[dict]] = {}
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        when = rule.get("when")
        if not isinstance(when, dict):
            continue
        trial_scope = {key: value for key, value in when.items()
                       if key.endswith(("TrialsAll", "TrialsAny")) and value}
        if not trial_scope or not matches(trial_scope, state):
            continue
        if not matches({key: value for key, value in when.items() if key in DEFAULT_POLICY_SCOPE_KEYS}, state):
            continue
        action = rule.get("action", {})
        if not isinstance(action, dict) or action.get("type") not in {"cast", "transform"}:
            continue
        if is_basic_skill(action, state):
            continue
        skill_id = action.get("skillTypeId")
        if isinstance(skill_id, int) and not isinstance(skill_id, bool):
            owners.setdefault(skill_id, []).append(rule)
    return owners


def protect_trial_skill(decision: Decision | None, rule: Any, state: dict[str, Any]) -> Decision | None:
    if decision is None:
        return None
    owners = state.get("_trialSkillOwners", {}).get(decision.skill.get("typeId"), [])
    if not owners or any(owner is rule for owner in owners):
        return decision
    if isinstance(state.get("_decisionTrace"), list) and len(state["_decisionTrace"]) < 100:
        state["_decisionTrace"].append({"rule": decision.rule, "name": decision.rule,
            "kind": "reservation", "outcome": "reserved_for_trial", "conditions": [], "matched": False,
            "reason": "skill_reserved_for_trial_rule", "skillTypeId": decision.skill.get("typeId"),
            "reservedByRules": [str(owner.get("name", "试炼专用规则")) for owner in owners]})
    return None


def default_skill_policy_for_state(
    action: dict[str, Any], state: dict[str, Any]
) -> dict[str, Any]:
    """Overlay the current Chimera form's default skill policy when present."""
    form_policies = action.get("formPolicies")
    current_form = canonical_chimera_form(
        state.get("chimera", {}).get("currentForm")
    )
    if not isinstance(form_policies, dict) or not isinstance(current_form, str):
        return action
    form_policy = form_policies.get(current_form)
    if not isinstance(form_policy, dict):
        return action
    effective = {**action, **form_policy}
    # The top-level policy mirrors Ultimate for backwards compatibility.
    # An opener is not an inheritable default: omitting it from Ram/Lion/Snake
    # explicitly means that form has no first-turn action.
    if "firstTurnSkill" not in form_policy:
        effective.pop("firstTurnSkill", None)
    effective.pop("formPolicies", None)
    effective["type"] = "defaultSkillPriority"
    return effective


def default_combat_skill_priority(
    rules: list[Any], state: dict[str, Any]
) -> tuple[int, ...]:
    """Return the active hero's configured priority for the current form."""
    result: list[int] = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        action = rule.get("action")
        if not isinstance(action, dict) or action.get("type") != "defaultSkillPriority":
            continue
        when = rule.get("when", {})
        if not isinstance(when, dict) or not matches(
            {key: value for key, value in when.items() if key in DEFAULT_POLICY_SCOPE_KEYS},
            state,
        ):
            continue
        effective = default_skill_policy_for_state(action, state)
        blocked = {
            value
            for value in effective.get("blockedSkillTypeIds", [])
            if isinstance(value, int) and not isinstance(value, bool)
        }
        for entry in effective.get("prioritySkills", []):
            skill_type_id = entry.get("skillTypeId") if isinstance(entry, dict) else None
            if (
                isinstance(skill_type_id, int)
                and not isinstance(skill_type_id, bool)
                and skill_type_id not in blocked
                and skill_type_id not in result
            ):
                result.append(skill_type_id)
    return tuple(result)


def default_skill_priority_decision(
    name: str,
    action: dict[str, Any],
    state: dict[str, Any],
    reserved_skill_type_ids: set[int] | None = None,
) -> Decision | None:
    action = default_skill_policy_for_state(action, state)
    blocked = {
        value
        for value in action.get("blockedSkillTypeIds", [])
        if isinstance(value, int) and not isinstance(value, bool)
    }
    reserved = reserved_skill_type_ids or set()
    for entry in action.get("prioritySkills", []):
        if not isinstance(entry, dict):
            continue
        skill_type_id = entry.get("skillTypeId")
        if skill_type_id in blocked or skill_type_id in reserved:
            continue
        decision = default_skill_entry_decision(name, entry, state)
        if decision is not None:
            return decision
    return None


def default_skill_entry_decision(
    name: str,
    entry: dict[str, Any],
    state: dict[str, Any],
) -> Decision | None:
    """Select one configured default skill with its own target policy."""
    if entry.get("isTransform"):
        skill = select_transform_skill(state, entry)
        target_selector: Any = {"type": "self"}
    else:
        form_switch = automatic_mythic_form_switch_decision(name, entry, state)
        if form_switch is not None:
            return form_switch
        skill = select_skill(entry, state)
        target_selector = entry.get("target", {"type": "auto"})
    if skill is None:
        return None
    valid_target_ids = {
        value
        for value in skill.get("validTargetIds", [])
        if isinstance(value, int) and not isinstance(value, bool)
    }
    has_dead_legal_target = any(
        hero.get("dead") is True and hero.get("id") in valid_target_ids
        for hero in state_entities(state, "heroes")
    )
    target = select_target(
        {"type": "auto"} if has_dead_legal_target else target_selector,
        skill,
        state,
    )
    selector_type = (
        target_selector.get("type")
        if isinstance(target_selector, dict)
        else target_selector
    )
    used_automatic_fallback = False
    if target is None and selector_type != "auto":
        target = select_target({"type": "auto"}, skill, state)
        used_automatic_fallback = target is not None
    if target is None:
        return None
    target_label = target[1]
    if used_automatic_fallback:
        target_label = ui_text("ctl.priorityTargetFallback", targetLabel=target_label)
    return Decision(
        rule=name,
        skill=skill,
        target_id=target[0],
        target_label=target_label,
    )


def first_turn_default_decision(
    rules: list[Any], state: dict[str, Any]
) -> Decision | None:
    """Run an explicit opener before strict and normal default rules."""
    is_chimera = ACTIVE_BOSS_MODE == "chimera" and isinstance(
        state.get("chimera"), dict
    )
    form_first_turn = state.get("_chimeraFormHeroFirstTurn")
    if is_chimera and isinstance(form_first_turn, bool):
        if not form_first_turn:
            return None
    else:
        # Hydra keeps its battle-wide opener. The fallback also supports direct
        # strategy evaluation when no live form tracker has annotated the state.
        hero_turn_count = state.get("activeHeroTurnCount")
        if (
            not isinstance(hero_turn_count, int)
            or isinstance(hero_turn_count, bool)
            or hero_turn_count not in {0, 1}
        ):
            return None
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        action = rule.get("action")
        if not isinstance(action, dict) or action.get("type") != "defaultSkillPriority":
            continue
        action = default_skill_policy_for_state(action, state)
        entry = action.get("firstTurnSkill")
        if not isinstance(entry, dict):
            continue
        when = rule.get("when", {})
        if not isinstance(when, dict) or not matches(
            {key: value for key, value in when.items() if key in DEFAULT_POLICY_SCOPE_KEYS},
            state,
        ):
            continue
        current_form = canonical_chimera_form(
            state.get("_chimeraFormPhase")
            or state.get("chimera", {}).get("currentForm")
        )
        opener_label = (
            f"{current_form or '当前'}形态首回合技能"
            if is_chimera
            else "首回合技能"
        )
        decision = default_skill_entry_decision(
            f"{rule.get('name', '默认技能顺序')} · {opener_label}",
            entry,
            state,
        )
        if decision is not None and protect_trial_skill(decision, rule, state) is not None:
            return decision
    return None


# A rule's target as the editor names it (catalog keys), for "target unavailable" notes.
TARGET_LABEL_KEYS = {
    "auto": "app.automaticLegalTarget", "self": "app.self", "lowestHpAlly": "app.lowestHpAlly", "allyPosition": "app.allyInSlot",
    "allyHeroTypeId": "app.specifiedAlly", "boss": "app.chimeraBoss", "lowestHpBoss": "app.lowestHpHead",
    "lowestDefenseBoss": "app.lowestDefHead", "hydraHeadPriority": "app.headTypePriorityLowestHp",
    "hydraHeadSlot": "app.lowestHpHeadOldSlot", "devouringHead": "app.devouringHead", "exposedNeck": "app.exposedNeck",
}


def target_reach(state: dict[str, Any], target_ids: Any) -> str:
    """Who a skill could be cast on at that moment (the target.reach.* messages)."""
    heroes = {hero.get("id"): hero for hero in state_entities(state, "heroes")}
    kinds: set[str] = set()
    for target_id in target_ids if isinstance(target_ids, list) else []:
        if target_id == state.get("activeHeroId"):
            kinds.add("self")
        elif target_id in heroes:
            kinds.add("deadAlly" if heroes[target_id].get("dead") is True else "ally")
        elif isinstance(target_id, int):
            kinds.add("enemy")
    if not kinds:
        return "none"
    if kinds == {"enemy"}:
        return "enemy"
    if "enemy" in kinds:
        return "any"
    if kinds == {"deadAlly"}:
        return "deadAlly"
    if kinds == {"self"}:
        return "self"
    return "ally" if "self" in kinds else "otherAlly"


def target_label_text(selector: Any) -> str:
    """A rule target's name as a message token (the editor's wording)."""
    selector = {"type": selector} if isinstance(selector, str) else selector if isinstance(selector, dict) else {}
    key = TARGET_LABEL_KEYS.get(str(selector.get("type")))
    if key is None:
        return str(selector.get("type") or "?")
    return ui_text(key, position=selector.get("position", "?")) if key == "app.allyInSlot" else ui_text(key)


def note_target_miss(state: dict[str, Any], rule_name: str, skill: dict[str, Any], selector: Any) -> None:
    """A cast rule whose skill was ready but whose target could not be chosen (reports and the log)."""
    misses = state.get("_targetMisses")
    if not isinstance(misses, list):
        return
    misses.append({"rule": rule_name, **target_miss(state, skill, selector)})


ENEMY_TARGET_TYPES = frozenset({"boss", "lowestHpBoss", "lowestDefenseBoss", "hydraHeadPriority", "hydraHeadSlot",
                                "devouringHead", "exposedNeck"})


def wrong_target_kind(reach: str, selector_type: Any, at_caster: bool | None = None) -> bool:
    """Whether one moment's legal targets show the skill can never take this rule target.

    Only certain cases: an ally target for a skill on enemies, an enemy target
    for one on allies, the caster for one on other or dead allies. A skill on
    allies whose other allies are dead reaches only the caster for now, so an
    ally target there is just not available then. at_caster: the named ally
    (slot or champion) is the caster itself; None when unknown.
    """
    if selector_type == "auto" or reach in ("any", "none") or selector_type not in TARGET_LABEL_KEYS:
        return False
    if reach == "enemy":
        return selector_type not in ENEMY_TARGET_TYPES
    if selector_type in ENEMY_TARGET_TYPES:
        return True
    return reach in ("otherAlly", "deadAlly") and (selector_type == "self" or at_caster is True)


def selector_at_caster(state: dict[str, Any], selector: Any) -> bool | None:
    if not isinstance(selector, dict):
        return None
    if selector.get("type") == "allyPosition":
        hero = next((item for item in state_entities(state, "heroes") if item.get("teamPosition") == selector.get("position")), None)
        return None if hero is None else hero.get("id") == state.get("activeHeroId")
    if selector.get("type") == "allyHeroTypeId":
        return selector.get("heroTypeId") == state.get("activeHeroTypeId")
    return None


def target_miss(state: dict[str, Any], skill: dict[str, Any], selector: Any) -> dict[str, Any]:
    """The skill, the rule's target and who the skill could reach: what the target warnings show.

    Unless the target is of a kind the skill never takes, none was there then
    (no devouring head, the slot's ally dead): the reach is "absent".
    """
    selector_type = selector.get("type") if isinstance(selector, dict) else selector
    reach = target_reach(state, skill.get("validTargetIds"))
    if reach != "none" and not wrong_target_kind(reach, selector_type, selector_at_caster(state, selector)):
        reach = "absent"
    return {"heroTypeId": state.get("activeHeroTypeId"), "skillTypeId": skill.get("typeId"), "target": selector_type,
            **({"position": selector["position"]} if isinstance(selector, dict) and "position" in selector else {}),
            "reach": reach}


def decision_from_action(
    name: str,
    action: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory | None = None,
    reserved_skill_type_ids: set[int] | None = None,
    automatic_trial_ids: tuple[int, ...] = (),
    preferred_skill_type_ids: tuple[int, ...] = (),
    planner_state: dict[str, Any] | None = None,
) -> Decision | None:
    action_type = action.get("type")
    if action_type == "defaultSkillPriority":
        return default_skill_priority_decision(
            name, action, state, reserved_skill_type_ids
        )
    if action_type == "executeTrialRecipe":
        memory = capability_memory or SkillCapabilityMemory()
        memory.observe_state(state)
        scoped_action = action
        if "trialIds" not in action and automatic_trial_ids:
            scoped_action = {**action, "trialIds": list(automatic_trial_ids)}
        return execute_trial_recipe_decision(
            name,
            scoped_action,
            state,
            memory,
            preferred_skill_type_ids,
            reserved_skill_type_ids,
            planner_state,
        )
    if action_type == "maintainEffects":
        memory = capability_memory or SkillCapabilityMemory()
        memory.observe_state(state)
        return maintain_effects_decision(name, action, state, memory)
    if action_type == "transform":
        skill = select_transform_skill(state, action)
        if skill is None:
            return None
        target = select_target({"type": "self"}, skill, state)
        if target is None:
            return None
        return Decision(
            rule=name,
            skill=skill,
            target_id=target[0],
            target_label=target[1],
        )
    if action_type != "cast":
        return None
    if "target" not in action:
        return None
    skill = select_skill(action, state)
    if skill is None:
        return None
    target = select_target(action.get("target", "boss"), skill, state)
    if target is None:
        note_target_miss(state, name, skill, action.get("target", "boss"))
        return None
    return Decision(
        rule=name,
        skill=skill,
        target_id=target[0],
        target_label=target[1],
    )


def evaluate_strategy_node(node: Any, state: dict[str, Any], **kwargs: Any) -> Decision | None:
    decision = _evaluate_strategy_node(node, state, **kwargs)
    if isinstance(node, dict) and node.get("type", "rule") in {"priority", "selector", "branch", "condition"}:
        return decision  # Leaf rules already checked their ownership.
    return protect_trial_skill(decision, node, state)


def _evaluate_strategy_node(
    node: Any,
    state: dict[str, Any],
    *,
    depth: int = 0,
    capability_memory: SkillCapabilityMemory | None = None,
    reserved_skill_type_ids: set[int] | None = None,
    automatic_trial_ids: tuple[int, ...] = (),
    preferred_skill_type_ids: tuple[int, ...] = (),
    planner_state: dict[str, Any] | None = None,
) -> Decision | None:
    if depth > 32 or not isinstance(node, dict):
        return None
    node_type = node.get("type", "rule")
    if node_type in {"priority", "selector"}:
        children = node.get("children", [])
        if not isinstance(children, list):
            return None
        for child in children:
            decision = evaluate_strategy_node(
                child,
                state,
                depth=depth + 1,
                capability_memory=capability_memory,
                reserved_skill_type_ids=reserved_skill_type_ids,
                automatic_trial_ids=automatic_trial_ids,
                preferred_skill_type_ids=preferred_skill_type_ids,
                planner_state=planner_state,
            )
            if decision is not None:
                return decision
        return None
    if node_type in {"branch", "condition"}:
        selected = node.get("then") if matches(node.get("when", {}), state) else node.get("else")
        return evaluate_strategy_node(
            selected,
            state,
            depth=depth + 1,
            capability_memory=capability_memory,
            reserved_skill_type_ids=reserved_skill_type_ids,
            automatic_trial_ids=automatic_trial_ids,
            preferred_skill_type_ids=preferred_skill_type_ids,
            planner_state=planner_state,
        )
    if node_type == "pause":
        return None
    if node_type not in {
        "rule",
        "cast",
        "transform",
        "maintainEffects",
        "executeTrialRecipe",
        "defaultSkillPriority",
    }:
        return None
    action = node.get(
        "action",
        node
        if node_type in {
            "cast",
            "transform",
            "maintainEffects",
            "executeTrialRecipe",
            "defaultSkillPriority",
        }
        else {},
    )
    if not isinstance(action, dict):
        return None
    if node_type == "rule":
        scoped_states = states_for_rule_targets(state, action)
        when = node.get("when", {})
        matched_state = next(
            (candidate for candidate in scoped_states if matches(when, candidate)),
            None,
        )
        if matched_state is None:
            desired_form = configured_skill_form_index(action)
            if (
                action.get("type") == "cast"
                and isinstance(when, dict)
                and desired_form is None
                and when.get("activeHeroFormIndex") in {0, 1}
            ):
                desired_form = when["activeHeroFormIndex"]
            conditions_without_hero_form = (
                {
                    key: value
                    for key, value in when.items()
                    if key != "activeHeroFormIndex"
                }
                if isinstance(when, dict)
                else {}
            )
            form_switch_state = next(
                (
                    candidate
                    for candidate in scoped_states
                    if matches(conditions_without_hero_form, candidate)
                ),
                None,
            )
            if (
                action.get("type") == "cast"
                and desired_form in {0, 1}
                and state.get("activeHeroFormIndex") != desired_form
                and form_switch_state is not None
            ):
                return automatic_mythic_form_switch_decision(
                    str(node.get("name", f"strategy-node-{depth}")),
                    action,
                    form_switch_state,
                    desired_form_index=desired_form,
                )
            return None
        state = matched_state
    return decision_from_action(
        str(node.get("name", f"strategy-node-{depth}")),
        action,
        state,
        capability_memory,
        reserved_skill_type_ids,
        automatic_trial_ids,
        preferred_skill_type_ids,
        planner_state,
    )


def require_list_execution(config: dict[str, Any]) -> None:
    if config.get("executionMode", "list") != "list":
        raise ValueError(ui_text("ctl.flowchartRemoved"))


def wait_for_last_turn(
    config: dict[str, Any],
    state: dict[str, Any],
    rule_index: int,
    decision: Decision,
    capability_memory: SkillCapabilityMemory | None,
    planner_state: dict[str, Any] | None,
) -> Decision:
    """A rule set to fire on the hero's last action before the Boss's next turn.

    What the hero would do without this rule (the other rules; strict rules keep
    their skills reserved) is tried on a copy of the battle by the original
    engine (state["_lastTurnOracle"]): when the hero is active again before the
    Boss, this action is not the last one, so the hero takes the other action
    now and the rule fires later. Otherwise, or without an oracle (a live battle
    with no matching opening simulation), the rule fires now.

    oracle(alternative, decision) -> "again" | "boss" | "end" | "unknown" | None:
    offline the engine plays the alternative on a battle copy; live the opening
    simulation's answer at this same point (chimera_last_turn_oracle)."""
    oracle = state.get("_lastTurnOracle")
    if not callable(oracle) or state.get("_lastTurnDepth"):
        return decision
    # The stand-in comes from rules that never wait: another waiting rule (a
    # mythical's other form, say) would otherwise fire unchecked in its place.
    waiting = {index for index, rule in enumerate(config.get("rules") or [])
               if isinstance(rule, dict) and rule.get(LAST_TURN_BEFORE_BOSS) is True} | {rule_index}
    alternative_state = {**state, "_lastTurnDepth": 1, "_skipRuleIndexes": waiting,
                         "_decisionTrace": [], "_targetMisses": []}
    alternative = evaluate(config, alternative_state, capability_memory, planner_state)
    if alternative is None:
        return decision
    outcome = oracle(alternative, decision)
    trace = state.get("_decisionTrace")
    if isinstance(trace, list):
        trace.append({"outcome": "last_turn_check", "rule": decision.rule, "alternative": alternative.rule,
                      "result": outcome})
    if outcome == "again":
        return replace(alternative, waited_rule=decision.rule)
    return decision


def evaluate(
    config: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory | None = None,
    planner_state: dict[str, Any] | None = None,
) -> Decision | None:
    require_list_execution(config)
    automatic_trial_ids = objective_trial_ids(config, state)
    rules = config.get("rules", [])
    input_state = state
    # Keep this evaluation's ownership separate from subsequent live snapshots.
    state = {**state, "_trialSkillOwners": trial_rule_skill_owners(rules, state) if isinstance(rules, list) else {}}
    if isinstance(rules, list):
        first_turn = first_turn_default_decision(rules, state)
        if first_turn is not None:
            return first_turn
    preferred_skill_type_ids = (
        default_combat_skill_priority(rules, state)
        if isinstance(rules, list)
        else ()
    )
    tree = config.get("strategyTree")
    if isinstance(tree, dict):
        return evaluate_strategy_node(
            tree,
            state,
            capability_memory=capability_memory,
            automatic_trial_ids=automatic_trial_ids,
            preferred_skill_type_ids=preferred_skill_type_ids,
            planner_state=planner_state,
        )
    if not isinstance(rules, list):
        return None
    reserved = strict_rule_reserved_skill_ids(rules, state) | set(state.get("_trialSkillOwners", {}))
    if isinstance(state.get("_decisionTrace"), list):
        state["_reservedStrictSkillTypeIds"] = sorted(reserved)
        input_state["_reservedStrictSkillTypeIds"] = sorted(reserved)

    # Explicit cast/transform/effect rules are strict regardless of where the
    # editor happens to display an automatic-trial rule. Preserve their mutual
    # order, but always evaluate them before trial automation.
    skipped = state.get("_skipRuleIndexes") or ()
    for rule_index, rule in enumerate(rules):
        action = rule.get("action") if isinstance(rule, dict) else None
        action_type = action.get("type") if isinstance(action, dict) else None
        if action_type in {"defaultSkillPriority", "executeTrialRecipe"} or rule_index in skipped:
            continue
        misses = state.get("_targetMisses")
        noted = len(misses) if isinstance(misses, list) else 0
        decision = evaluate_strategy_node(
            rule,
            state,
            capability_memory=capability_memory,
            reserved_skill_type_ids=reserved,
            automatic_trial_ids=automatic_trial_ids,
            preferred_skill_type_ids=preferred_skill_type_ids,
            planner_state=planner_state,
        )
        if isinstance(misses, list):
            for miss in misses[noted:]:
                miss.setdefault("ruleIndex", rule_index + 1)
        record_rule(state, rule, rule_index, decision, matches, states_for_rule_targets, effect_count_checks)
        if decision is not None and isinstance(rule, dict) and rule.get(LAST_TURN_BEFORE_BOSS) is True:
            return wait_for_last_turn(config, input_state, rule_index, decision, capability_memory, planner_state)
        if decision is not None:
            return decision

    matched_trial_policy_name: str | None = None
    for rule_index, rule in enumerate(rules):
        action = rule.get("action") if isinstance(rule, dict) else None
        if not isinstance(action, dict) or action.get("type") != "executeTrialRecipe":
            continue
        if (
            matched_trial_policy_name is None
            and isinstance(rule, dict)
        ):
            when = rule.get("when", {})
            scoped_state = state_for_rule_target(state, action)
            if isinstance(when, dict) and matches(when, scoped_state):
                matched_trial_policy_name = str(
                    rule.get("name", "按当前试炼自动决策")
                )
        decision = evaluate_strategy_node(
            rule,
            state,
            capability_memory=capability_memory,
            reserved_skill_type_ids=reserved,
            automatic_trial_ids=automatic_trial_ids,
            preferred_skill_type_ids=preferred_skill_type_ids,
            planner_state=planner_state,
        )
        record_rule(state, rule, rule_index, decision, matches, states_for_rule_targets, effect_count_checks)
        if decision is not None:
            return decision

    for rule_index, rule in enumerate(rules):
        action = rule.get("action") if isinstance(rule, dict) else None
        if not isinstance(action, dict) or action.get("type") != "defaultSkillPriority":
            continue
        decision = evaluate_strategy_node(
            rule,
            state,
            capability_memory=capability_memory,
            reserved_skill_type_ids=reserved,
            automatic_trial_ids=automatic_trial_ids,
            preferred_skill_type_ids=preferred_skill_type_ids,
            planner_state=planner_state,
        )
        record_rule(state, rule, rule_index, decision, matches, states_for_rule_targets, effect_count_checks)
        if decision is not None:
            return decision
    if matched_trial_policy_name is not None:
        memory = capability_memory or SkillCapabilityMemory()
        memory.observe_state(state)
        decision = adaptive_combat_decision(
            f"{matched_trial_policy_name} · 当前无可执行试炼专用动作",
            state,
            memory,
            excluded_skill_type_ids=reserved,
        )
        if decision is not None:
            return decision
    if reserved:
        return reserved_skill_fallback_decision(rules, state, reserved)
    return None


def reserved_skill_fallback_decision(
    rules: list[Any], state: dict[str, Any], reserved: set[int]
) -> Decision | None:
    """Use a reserved skill rather than leave the actor with nothing to do.

    Reservation keeps a cooldown skill for a strict or trial rule's window.
    When every unreserved skill is unusable, waiting would stall the battle,
    so the default priority is evaluated once more without reservations.
    """
    for rule_index, rule in enumerate(rules):
        action = rule.get("action") if isinstance(rule, dict) else None
        if not isinstance(action, dict) or action.get("type") != "defaultSkillPriority":
            continue
        when = rule.get("when", {})
        if not isinstance(when, dict) or not matches(when, state):
            continue
        decision = default_skill_priority_decision(
            f"{rule.get('name', '默认技能顺序')} · 保留技能已无替代，按默认顺序使用",
            action,
            state,
        )
        if decision is None:
            continue
        if isinstance(state.get("_decisionTrace"), list) and len(state["_decisionTrace"]) < 100:
            state["_decisionTrace"].append({
                "rule": decision.rule, "name": decision.rule, "index": rule_index + 1,
                "kind": "reservation", "outcome": "reservation_released", "conditions": [],
                "matched": True, "reason": "no_unreserved_skill_available",
                "skillTypeId": decision.skill.get("typeId")})
        return decision
    return None


# Why a rule did not act (ctl.noDecision.<code>, with expected / actual where the code has them).
NO_DECISION_REASON_ARGUMENTS = {
    "hero_form_mismatch": ("expected", "actual"), "chimera_form_mismatch": ("actual",), "conditions_not_met": (),
    "default_no_ready_skill": (), "trial_no_action": (), "skill_unavailable": (), "target_unavailable": ("target", "reach"),
}


def report_target_misses(state: dict[str, Any], runtime_state: dict[str, Any] | None) -> None:
    """Log, once per rule and battle, a rule skipped because its target could not be chosen."""
    misses = state.get("_targetMisses")
    if not isinstance(misses, list) or not misses:
        return
    reported = runtime_state.setdefault("targetMissesReported", {}) if isinstance(runtime_state, dict) else {}
    if reported.get("battleGeneration") != state.get("battleGeneration"):
        reported.clear()
        reported.update(battleGeneration=state.get("battleGeneration"), rules=[])
    for miss in misses:
        key = miss.get("ruleIndex") or miss.get("rule")
        if key in reported["rules"]:
            continue
        reported["rules"].append(key)
        print(ui_text("ctl.targetUnavailable", rule=miss.get("rule"),
                      target=target_label_text({"type": miss.get("target"), **({"position": miss["position"]} if "position" in miss else {})}),
                      reach=ui_text(f"target.reach.{miss.get('reach')}")), flush=True)


def no_decision_report(config: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """Why each of the active hero's flat rules did not yield an action."""
    rules = config.get("rules")
    if not isinstance(rules, list):
        return []
    report: list[dict[str, Any]] = []
    for rule_index, rule in enumerate(rules, 1):
        if not isinstance(rule, dict):
            continue
        when = rule.get("when") if isinstance(rule.get("when"), dict) else {}
        hero_scope = {
            key: value
            for key, value in when.items()
            if key in {"activeHeroTypeId"}
        }
        if hero_scope and not matches(hero_scope, state):
            continue
        action = rule.get("action") if isinstance(rule.get("action"), dict) else {}
        entry: dict[str, Any] = {
            "ruleIndex": rule_index,
            "name": str(rule.get("name") or "未命名规则"),
            "actionType": action.get("type"),
        }
        scoped_states = states_for_rule_targets(state, action)
        if not any(matches(when, scoped_state) for scoped_state in scoped_states):
            expected_form = when.get("activeHeroFormIndex")
            if expected_form is not None and not matches(
                {"activeHeroFormIndex": expected_form}, state
            ):
                entry.update(code="hero_form_mismatch", expected=expected_form,
                             actual=state.get("activeHeroFormIndex"))
            elif "form" in when and not matches({"form": when["form"]}, state):
                current_form = canonical_chimera_form(
                    state.get("chimera", {}).get("currentForm")
                    if isinstance(state.get("chimera"), dict)
                    else None
                )
                entry.update(code="chimera_form_mismatch", expected=when["form"],
                             actual=current_form or ui_text("ctl.unknown"))
            else:
                entry["code"] = "conditions_not_met"
        elif action.get("type") == "defaultSkillPriority":
            entry["code"] = "default_no_ready_skill"
        elif action.get("type") == "executeTrialRecipe":
            entry["code"] = "trial_no_action"
        else:
            entry["code"] = "skill_unavailable"
            if action.get("type", "cast") == "cast" and "target" in action:
                scoped = next((candidate for candidate in scoped_states if matches(when, candidate)), state)
                skill = select_skill(action, scoped)
                if skill is not None and select_target(action["target"], skill, scoped) is None:
                    miss = target_miss(scoped, skill, action["target"])
                    entry.update(code="target_unavailable", target=target_label_text(action["target"]),
                                 reach=ui_text(f"target.reach.{miss['reach']}"), targetMiss=miss)
        entry["reason"] = ui_text(f"ctl.noDecision.{entry['code']}",
                                  **{name: entry.get(name) for name in NO_DECISION_REASON_ARGUMENTS[entry["code"]]})
        report.append(entry)
    return report


def no_decision_diagnostic(config: dict[str, Any], state: dict[str, Any]) -> str:
    """Summarise why the active hero's flat rules did not yield an action."""
    if not isinstance(config.get("rules"), list):
        return ui_text("ctl.noTreeAction")
    candidates = [ui_text("ctl.ruleCheck", name=entry["name"], reason=entry["reason"]) for entry in no_decision_report(config, state)]
    if not candidates:
        return ui_text("ctl.noRulesForHero")
    shown = candidates[:3]
    return ui_text("ctl.checked", rules=ui_text("forecast.separator").join(shown), more=len(candidates) - len(shown))


def refresh_trial_planner_runtime(
    runtime_state: dict[str, Any] | None,
    state: dict[str, Any],
) -> None:
    if not isinstance(runtime_state, dict):
        return
    pointers = state.get("pointers", {})
    context = pointers.get("context") if isinstance(pointers, dict) else None
    turn = state.get("chimera", {}).get("turnCount")
    previous_context = runtime_state.get("trialPlannerBattleContext")
    previous_turn = runtime_state.get("trialPlannerLastBossTurn")
    new_battle = bool(
        isinstance(context, int)
        and context > 0
        and isinstance(previous_context, int)
        and previous_context > 0
        and context != previous_context
    ) or bool(
        isinstance(turn, int)
        and isinstance(previous_turn, int)
        and turn < previous_turn
    )
    if new_battle:
        runtime_state.pop("trialContributors", None)
    if isinstance(context, int) and context > 0:
        runtime_state["trialPlannerBattleContext"] = context
    if isinstance(turn, int):
        runtime_state["trialPlannerLastBossTurn"] = turn


def remember_trial_contributor(
    runtime_state: dict[str, Any] | None,
    trial_id: int,
    skill_type_id: int,
) -> None:
    if not isinstance(runtime_state, dict) or trial_id <= 0 or skill_type_id <= 0:
        return
    contributors = runtime_state.setdefault("trialContributors", {})
    if not isinstance(contributors, dict):
        contributors = {}
        runtime_state["trialContributors"] = contributors
    used = contributors.setdefault(str(trial_id), [])
    if not isinstance(used, list):
        used = []
        contributors[str(trial_id)] = used
    if skill_type_id not in used:
        used.append(skill_type_id)


_HYDRA_FORECAST_MONITOR: Any = None
_CHIMERA_CAPTURE_MONITOR: Any = None
_CHIMERA_CAPTURE_TELEMETRY: Any = None
_HYDRA_CAPTURE_MONITOR: Any = None
_HYDRA_CAPTURE_TELEMETRY: Any = None


def chimera_capture_monitor() -> Any:
    """Saves each Chimera battle's start data and decision trace (diagnostic)."""
    global _CHIMERA_CAPTURE_MONITOR
    if _CHIMERA_CAPTURE_MONITOR is None:
        from chimera_capture_live import ChimeraCaptureMonitor

        _CHIMERA_CAPTURE_MONITOR = ChimeraCaptureMonitor()
    return _CHIMERA_CAPTURE_MONITOR


def observe_chimera_capture(
    state: dict[str, Any],
    ipc: AgentIpc,
    config: dict[str, Any] | None = None,
    capability_memory: SkillCapabilityMemory | None = None,
) -> None:
    global _CHIMERA_CAPTURE_TELEMETRY
    try:
        monitor = chimera_capture_monitor()
        monitor.observe_decision(state, ipc=ipc, config=config,
                                 capability_memory=capability_memory)
        telemetry = monitor.telemetry()
    except Exception as error:  # Diagnostic capture must never stop control.
        telemetry = {"status": "unavailable", "reason": f"{type(error).__name__}: {error}"}
    # Report only status changes, not every recorded decision.
    key = (
        {name: telemetry.get(name) for name in ("status", "reason", "folder")}
        if telemetry is not None
        else None
    )
    if key is not None and key != _CHIMERA_CAPTURE_TELEMETRY:
        _CHIMERA_CAPTURE_TELEMETRY = key
        emit_telemetry(chimeraCapture=telemetry)


def observe_hydra_capture(
    state: dict[str, Any],
    ipc: AgentIpc,
    config: dict[str, Any] | None = None,
    capability_memory: SkillCapabilityMemory | None = None,
) -> None:
    """Saves each Hydra battle's start data for the strategy simulation."""
    global _HYDRA_CAPTURE_MONITOR, _HYDRA_CAPTURE_TELEMETRY
    try:
        if _HYDRA_CAPTURE_MONITOR is None:
            from chimera_capture_live import HydraCaptureMonitor

            _HYDRA_CAPTURE_MONITOR = HydraCaptureMonitor()
        _HYDRA_CAPTURE_MONITOR.observe_decision(state, ipc=ipc, config=config,
                                                capability_memory=capability_memory)
        telemetry = _HYDRA_CAPTURE_MONITOR.telemetry()
    except Exception as error:  # Capture must never stop control.
        telemetry = {"status": "unavailable", "reason": f"{type(error).__name__}: {error}"}
    key = (
        {name: telemetry.get(name) for name in ("status", "reason", "folder")}
        if telemetry is not None
        else None
    )
    if key is not None and key != _HYDRA_CAPTURE_TELEMETRY:
        _HYDRA_CAPTURE_TELEMETRY = key
        emit_telemetry(hydraCapture=telemetry)


_CHIMERA_FORECAST_MONITOR: Any = None
_CHIMERA_FORECAST_TELEMETRY: Any = None


def chimera_forecast_monitor() -> Any:
    """One battle-start whole-battle simulation monitor per controller process."""
    global _CHIMERA_FORECAST_MONITOR
    if _CHIMERA_FORECAST_MONITOR is None:
        # Imported lazily: the simulation modules import this controller.
        from chimera_forecast_live import ChimeraForecastMonitor

        _CHIMERA_FORECAST_MONITOR = ChimeraForecastMonitor()
    return _CHIMERA_FORECAST_MONITOR


def observe_chimera_forecast(
    config: dict[str, Any],
    state: dict[str, Any],
    capability_memory: SkillCapabilityMemory | None,
) -> Any:
    """Consult the battle-start simulation; a returned retry asks for a regroup."""
    global _CHIMERA_FORECAST_TELEMETRY
    try:
        monitor = chimera_forecast_monitor()
        retry = monitor.observe(config, state, capture=chimera_capture_monitor(),
                                capability_memory=capability_memory)
        telemetry = monitor.telemetry()
    except Exception as error:  # The forecast must never stop control.
        retry = None
        telemetry = {"status": "unavailable", "reason": f"{type(error).__name__}: {error}"}
    if telemetry is not None and telemetry != _CHIMERA_FORECAST_TELEMETRY:
        _CHIMERA_FORECAST_TELEMETRY = telemetry
        emit_telemetry(battleForecast=telemetry)
    return retry


def chimera_last_turn_oracle(state: dict[str, Any]) -> Any:
    """The opening simulation's answers for rules that wait for their hero's last action
    before the Boss (wait_for_last_turn), while the live battle still matches it."""
    try:
        return chimera_forecast_monitor().last_turn_oracle(state)
    except Exception:  # Without it such a rule fires at once.
        return None


def prestart_forecast_engine(config: dict[str, Any], pid: Any, boss_mode: str | None = None) -> None:
    """A new battle is about to start (a regroup, a restart, the first Start): start its
    opening forecast's engine now, so it is ready when the game has loaded the battle."""
    try:
        mode = normalize_mode(boss_mode or ACTIVE_BOSS_MODE)
        monitor = chimera_forecast_monitor() if mode == "chimera" else hydra_forecast_monitor()
        monitor.prestart(config, int(pid))
    except Exception:  # Without it the engine simply starts cold.
        pass


def cancel_prestarted_engines() -> None:
    """The takeover ends: an engine waiting for a battle is not needed."""
    for monitor in (_CHIMERA_FORECAST_MONITOR, _HYDRA_FORECAST_MONITOR):
        if monitor is not None:
            try:
                monitor.prestarter.cancel()
            except Exception:
                pass


def act_on_chimera_forecast(
    forecast_retry: Any,
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    agent: Path,
    ipc: AgentIpc,
    session_id: int,
    nonce: int,
    runtime_state: dict[str, Any] | None,
    execute_requested: bool,
) -> None:
    """The opening forecast predicts the goals will fail: regroup (or regroup and stop)."""
    emit_telemetry(lifecycle={"event": "battle_forecast_retry", "cause": forecast_retry.cause,
                              "recordId": forecast_retry.record_id, "context": decision_context(state)})
    execute = execute_requested and config.get("mode") == "execute"
    if not execute:
        print(ui_text("ctl.observeMode"), flush=True)
    elif forecast_retry.behavior == "free_regroup_and_stop":
        free_regroup_and_stop(
            ipc,
            pid=int(state["pid"]),
            agent=agent,
            session_id=session_id,
        )
        raise FreeRegroupCompleted()
    else:
        request_chimera_regroup_retry(
            config,
            state,
            agent=agent,
            ipc=ipc,
            session_id=session_id,
            nonce=nonce,
            runtime_state=runtime_state,
        )


def act_on_hydra_forecast(
    forecast_retry: Any,
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    agent: Path,
    ipc: AgentIpc,
    session_id: int,
    nonce: int,
    runtime_state: dict[str, Any],
    execute_requested: bool,
) -> None:
    """The opening forecast predicts a devour-order or damage violation: say why, then regroup."""
    if forecast_retry.cause == "damage":
        print(
            ui_text("ctl.forecastDamageRegroup", damage=damage_text(forecast_retry.predicted_damage), damage2=damage_text(forecast_retry.minimum_damage)),
            flush=True,
        )
    else:
        hero_names_by_type = {
            hero.get("typeId"): str(
                hero.get("name") or f"英雄 {hero.get('typeId')}"
            )
            for hero in state_entities(state, "heroes")
            if isinstance(hero.get("typeId"), int)
        }
        expected_labels = ", ".join(
            hero_names_by_type.get(type_id, f"英雄 {type_id}")
            for type_id in forecast_retry.expected_hero_type_ids
        )
        requirement = hydra_devour_requirement_text(
            forecast_retry.relation, expected_labels, forecast_retry.mark_limit
        )
        actual_label = hero_names_by_type.get(
            forecast_retry.actual_hero_type_id,
            f"英雄 {forecast_retry.actual_hero_type_id}",
        )
        what = (ui_text("ctl.forecastSwallow", markIndex=forecast_retry.mark_index, actualLabel=actual_label, applyTurn=forecast_retry.apply_turn)
                if forecast_retry.swallowed else
                ui_text("ctl.forecastMark", markIndex=forecast_retry.mark_index, applyTurn=forecast_retry.apply_turn, actualLabel=actual_label))
        print(
            ui_text("ctl.forecastConditionTriggered", value=forecast_retry.condition_index + 1, what=what, requirement=requirement),
            flush=True,
        )
    execute = execute_requested and config.get("mode") == "execute"
    if execute:
        runtime_state.pop("hydraDevourTracker", None)
        request_chimera_regroup_retry(
            config,
            state,
            agent=agent,
            ipc=ipc,
            session_id=session_id,
            nonce=nonce,
            runtime_state=runtime_state,
            boss_mode="hydra",
        )
    else:
        print(ui_text("ctl.observeMode"), flush=True)


def poll_forecast_verdict(
    config: dict[str, Any],
    state: Any,
    *,
    agent: Path,
    ipc: AgentIpc,
    session_id: int,
    nonce: int,
    runtime_state: dict[str, Any] | None,
    execute_requested: bool,
    capability_memory: SkillCapabilityMemory | None,
) -> bool:
    """Read the opening forecast's verdict (either boss) as soon as its simulation
    finishes, also while an action plays out. Waiting for the next hero turn cost about
    1.7 s (up to 2.5 s) per regroup. The agent allows a regroup at any point of a battle
    that is not over. `state` is the latest decision snapshot.
    True when it regrouped (or, observing only, reported that it would)."""
    if not is_battle_decision_state(state):
        return False
    if ACTIVE_BOSS_MODE == "chimera":
        if not chimera_forecast_monitor().verdict_ready(state) or (ipc.lifecycle() or {}).get("screen") != "battle":
            return False
        forecast_retry = observe_chimera_forecast(config, state, capability_memory)
        if forecast_retry is None:
            return False
        act_on_chimera_forecast(forecast_retry, config, state, agent=agent, ipc=ipc, session_id=session_id,
                                nonce=nonce, runtime_state=runtime_state, execute_requested=execute_requested)
        return True
    if ACTIVE_BOSS_MODE == "hydra" and runtime_state is not None:
        monitor = hydra_forecast_monitor()
        if not monitor.verdict_ready(state) or (ipc.lifecycle() or {}).get("screen") != "battle":
            return False
        # A running forecast only exists for a battle taken over from its opening.
        forecast_retry = monitor.observe(config, state, ipc=ipc, capability_memory=capability_memory,
                                         marked_target=hydra_marked_target, tracker_armed=True)
        forecast_telemetry = monitor.telemetry()
        if forecast_telemetry is not None:
            emit_telemetry(devourForecast=forecast_telemetry)
        if forecast_retry is None:
            return False
        act_on_hydra_forecast(forecast_retry, config, state, agent=agent, ipc=ipc, session_id=session_id,
                              nonce=nonce, runtime_state=runtime_state, execute_requested=execute_requested)
        return True
    return False


def hydra_forecast_monitor() -> Any:
    """One battle-start forecast monitor per controller process."""
    global _HYDRA_FORECAST_MONITOR
    if _HYDRA_FORECAST_MONITOR is None:
        # Imported lazily: the forecast modules import this controller.
        from hydra_forecast_live import HydraForecastMonitor

        _HYDRA_FORECAST_MONITOR = HydraForecastMonitor()
    return _HYDRA_FORECAST_MONITOR


def request_chimera_regroup_retry(
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    agent: Path,
    ipc: AgentIpc,
    session_id: int,
    nonce: int,
    runtime_state: dict[str, Any] | None,
    boss_mode: str = "chimera",
) -> None:
    """Use the single verified in-battle regroup/restart path."""
    objectives = config.get("objectives", {})
    objective_config = objectives if isinstance(objectives, dict) else {}
    runtime = runtime_state if runtime_state is not None else {}
    used = int(runtime.get("regroupRetries", 0))
    prestart_forecast_engine(config, state.get("pid"), boss_mode)
    free_regroup_and_retry_manual(
        ipc,
        pid=int(state["pid"]),
        agent=agent,
        session_id=session_id,
        nonce=nonce,
        desired_hero_ids=(
            list(config["team"]["heroInstanceIds"])
            if isinstance(config.get("team"), dict)
            and isinstance(config["team"].get("heroInstanceIds"), list)
            else None
        ),
        desired_hero_type_ids=(
            list(config["team"].get("heroTypeIds", config["team"].get("heroIds")))
            if isinstance(config.get("team"), dict)
            and isinstance(
                config["team"].get("heroTypeIds", config["team"].get("heroIds")),
                list,
            )
            else None
        ),
        boss_mode=boss_mode,
        pause=plan_retry_pause(),
    )
    runtime["regroupRetries"] = used + 1
    emit_telemetry(retriesUsed=used + 1)


def process_state(
    config: dict[str, Any],
    state: dict[str, Any],
    *,
    agent: Path,
    ipc: AgentIpc,
    session_id: int,
    execute_requested: bool,
    nonce: int,
    ignore_freshness: bool = False,
    runtime_state: dict[str, Any] | None = None,
    capability_memory: SkillCapabilityMemory | None = None,
) -> bool:
    require_takeover_active(ipc, session_id)
    annotate_team_positions(state, ipc.lifecycle())
    if capability_memory is not None:
        capability_memory.observe_state(state)
    max_age = int(config.get("safety", {}).get("requireFreshSnapshotMs", 500))
    reason = safety_reason(
        state,
        max_age,
        ignore_freshness=ignore_freshness,
    )
    if reason:
        print(ui_text("ctl.pausedFor", reason=reason), flush=True)
        return False
    if ACTIVE_BOSS_MODE == "chimera":
        observe_chimera_capture(state, ipc, config, capability_memory)
        forecast_retry = observe_chimera_forecast(config, state, capability_memory)
        if forecast_retry is not None:
            act_on_chimera_forecast(forecast_retry, config, state, agent=agent, ipc=ipc, session_id=session_id,
                                    nonce=nonce, runtime_state=runtime_state, execute_requested=execute_requested)
            return False
    if ACTIVE_BOSS_MODE == "hydra":
        observe_hydra_capture(state, ipc, config, capability_memory)
    if ACTIVE_BOSS_MODE == "hydra" and runtime_state is not None:
        devour_retry, new_mark, devour_tracking_armed = (
            evaluate_hydra_devour_retry_trigger(config, state, runtime_state)
        )
        emit_telemetry(devour=devour_details(runtime_state, config, devour_retry))
        tracker = runtime_state.get("hydraDevourTracker", {})
        sequence = tracker.get("sequence", []) if isinstance(tracker, dict) else []
        if new_mark is not None:
            print(
                ui_text("ctl.devourMarkObserved", sequenceCount=len(sequence), get=new_mark.get('name', ui_text("ctl.unknownChampion"))),
                flush=True,
            )
        objectives = config.get("objectives", {})
        devour_conditions = (
            objectives.get("devourOrderRetryConditions", [])
            if isinstance(objectives, dict)
            else []
        )
        if (
            devour_conditions
            and not devour_tracking_armed
            and isinstance(tracker, dict)
            and tracker.get("midBattleNoticeEmitted") is not True
        ):
            print(
                ui_text("ctl.devourNotFromOpening"),
                flush=True,
            )
            tracker["midBattleNoticeEmitted"] = True
        if devour_retry is not None:
            hero_names_by_type = {
                hero.get("typeId"): str(
                    hero.get("name") or f"英雄 {hero.get('typeId')}"
                )
                for hero in state_entities(state, "heroes")
                if isinstance(hero.get("typeId"), int)
            }
            expected_labels = ", ".join(
                hero_names_by_type.get(type_id, f"英雄 {type_id}")
                for type_id in devour_retry.expected_hero_type_ids
            )
            requirement = hydra_devour_requirement_text(
                devour_retry.relation, expected_labels, devour_retry.mark_limit
            )
            what = (ui_text("ctl.devourSwallowed", markIndex=devour_retry.mark_index, actualHeroName=devour_retry.actual_hero_name)
                    if devour_retry.swallowed else
                    ui_text("ctl.devourMarkOn", markIndex=devour_retry.mark_index, actualHeroName=devour_retry.actual_hero_name))
            print(
                ui_text("ctl.devourConditionTriggered", value=devour_retry.condition_index + 1, what=what, requirement=requirement, observedSequence=' → '.join(devour_retry.observed_sequence)),
                flush=True,
            )
            execute = execute_requested and config.get("mode") == "execute"
            if execute:
                runtime_state.pop("hydraDevourTracker", None)
                request_chimera_regroup_retry(
                    config,
                    state,
                    agent=agent,
                    ipc=ipc,
                    session_id=session_id,
                    nonce=nonce,
                    runtime_state=runtime_state,
                    boss_mode="hydra",
                )
            else:
                print(ui_text("ctl.observeMode"), flush=True)
            return False
        if isinstance(tracker, dict):
            monitor = hydra_forecast_monitor()
            forecast_retry = monitor.observe(
                config,
                state,
                ipc=ipc,
                capability_memory=capability_memory,
                marked_target=hydra_marked_target,
                tracker_armed=tracker.get("armed") is True,
            )
            forecast_telemetry = monitor.telemetry()
            if forecast_telemetry is not None:
                emit_telemetry(devourForecast=forecast_telemetry)
            if forecast_retry is not None:
                act_on_hydra_forecast(forecast_retry, config, state, agent=agent, ipc=ipc, session_id=session_id,
                                      nonce=nonce, runtime_state=runtime_state, execute_requested=execute_requested)
                return False
    objective_report = evaluate_objectives(config, state)
    if runtime_state is not None and ACTIVE_BOSS_MODE == "chimera":
        runtime_state["lastObjectiveReport"] = {
            "mandatoryTrialIds": list(objective_report.mandatory_trial_ids),
            "completedTrialIds": list(objective_report.completed_trial_ids),
            "missingTrialIds": list(objective_report.missing_trial_ids),
            "currentDamage": objective_report.current_damage,
            "minimumDamage": objective_report.minimum_damage,
        }
    if (
        objective_report.mandatory_trial_ids
        or objective_report.minimum_damage > 0
    ):
        print(
            ui_text("ctl.goalProgress", completedTrialIdsCount=len(objective_report.completed_trial_ids), mandatoryTrialIdsCount=len(objective_report.mandatory_trial_ids), damage=damage_text(objective_report.current_damage), damage2=damage_text(objective_report.minimum_damage)),
            flush=True,
        )
    if objective_report.mandatory_impossible:
        emit_telemetry(lifecycle={"event": "mandatory_trials_impossible",
            "impossibleTrialIds": list(objective_report.impossible_trial_ids), "context": decision_context(state)})
        objectives = config.get("objectives", {})
        behavior = (
            objectives.get(
                "onMandatoryTrialImpossible", "free_regroup_and_retry_manual"
            )
            if isinstance(objectives, dict)
            else "free_regroup_and_retry_manual"
        )
        print(
            ui_text("ctl.trialsImpossible")
            + ", ".join(map(str, objective_report.impossible_trial_ids)),
            flush=True,
        )
        execute = execute_requested and config.get("mode") == "execute"
        if behavior == "free_regroup_and_retry_manual" and execute:
            request_chimera_regroup_retry(
                config,
                state,
                agent=agent,
                ipc=ipc,
                session_id=session_id,
                nonce=nonce,
                runtime_state=runtime_state,
            )
            return False
        if behavior == "free_regroup_and_stop" and execute:
            free_regroup_and_stop(
                ipc,
                pid=int(state["pid"]),
                agent=agent,
                session_id=session_id,
            )
            raise FreeRegroupCompleted()
        if not execute:
            print(ui_text("ctl.observeMode"), flush=True)
        else:
            print(ui_text("ctl.unknownTrialFailure", behavior=behavior), flush=True)
        return False
    if ACTIVE_BOSS_MODE == "chimera":
        refresh_trial_planner_runtime(runtime_state, state)
        annotate_chimera_form_first_turn(
            state, runtime_state if runtime_state is not None else {}
        )
    state["_decisionTrace"] = []
    state["_reservedStrictSkillTypeIds"] = []
    state["_targetMisses"] = []
    if ACTIVE_BOSS_MODE == "chimera":
        oracle = chimera_last_turn_oracle(state)
        if oracle is not None:
            state["_lastTurnOracle"] = oracle
    decision = (
        pending_mythic_followup_decision(runtime_state, state)
        if runtime_state is not None
        else None
    )
    if decision is None:
        decision = evaluate(config, state, capability_memory, runtime_state)
    if decision is not None and decision.waited_rule:
        print(ui_text("ctl.lastTurnWait", rule=decision.waited_rule, alternative=decision.rule), flush=True)
    report_target_misses(state, runtime_state)
    emit_telemetry(decision=decision_details(state, decision), command=None)
    active_hero_label = str(
        state.get("activeHeroName")
        or (
            f"英雄 {state['activeHeroTypeId']}"
            if isinstance(state.get("activeHeroTypeId"), int)
            else ui_text("ctl.unknownChampion")
        )
    )
    if decision is None:
        diagnostic = no_decision_diagnostic(config, state)
        print(
            ui_text("ctl.noAction", activeHeroLabel=active_hero_label, diagnostic=diagnostic),
            flush=True,
        )
        return False

    skill = decision.skill
    skill_label = skill_display_name(skill)
    if is_unresolved_skill_name(skill.get("name")):
        skill_label = _INITIAL_SKILL_NAMES.get(skill.get("typeId"), skill_label)
    action_summary = (
        ui_text("ctl.preparing", activeHeroLabel=active_hero_label, rule=decision.rule, skillLabel=skill_label, targetLabel=decision.target_label)
    )
    if decision.rule.endswith("首回合技能"):
        if ACTIVE_BOSS_MODE == "chimera":
            action_summary += (
                ui_text("ctl.firstActionInForm", get=state.get('_chimeraFormPhase', '当前'))
            )
        else:
            action_summary += (
                ui_text("ctl.personalFirstTurn", get=state.get('activeHeroTurnCount', '?'))
            )
    if ACTIVE_BOSS_MODE == "hydra":
        hydra = state.get("hydra", {})
        hydra_turn = (
            hydra.get("turnCount", "?")
            if isinstance(hydra, dict)
            else "?"
        )
        living_heads = sum(
            boss.get("dead") is not True
            for boss in state_entities(state, "bosses")
        )
        action_summary += ui_text("ctl.hydraTurnState", hydraTurn=hydra_turn, livingHeads=living_heads)
    else:
        chimera = state.get("chimera", {})
        predicted_form = next_chimera_form(state)
        remaining_form_turns = turns_until_form_change(state)
        action_summary += (
            ui_text("ctl.chimeraTurnState", get=chimera.get('turnCount', '?'), get2=chimera.get('currentForm', 'Unknown'), predictedForm=predicted_form or 'Unknown', remainingFormTurns=remaining_form_turns if remaining_form_turns is not None else '?')
        )
    print(action_summary, flush=True)
    execute = execute_requested and config.get("mode") == "execute"
    pointers = state.get("pointers", {})
    battle = state.get("battle", {})
    region_id = battle.get("regionTypeId")
    # A player takes a moment to pick the skill (HumanPacing); validation only runs at once.
    think_seconds = _PACING.action() if execute else 0.0
    if think_seconds and not pace_before_command(ipc, session_id, state.get("sequence"), think_seconds):
        return False
    result = queue_command(
        int(state["pid"]),
        agent,
        session_id=session_id,
        context=int(pointers.get("context", 0)),
        generator=int(pointers["generator"]),
        mode=int(pointers["mode"]),
        skill_data=int(skill["skillDataPtr"]),
        target_id=decision.target_id,
        skill_id=int(skill["skillId"]),
        verified_skill_type_id=int(skill["typeId"]),
        expected_area_id=int(battle["areaTypeId"]),
        expected_region_id=int(region_id) if isinstance(region_id, int) else -(2**31),
        expected_round=int(battle["round"]),
        expected_turn=int(battle["turn"]),
        expected_player_turn_count=int(battle["playerTurnCount"]),
        expected_active_hero_id=int(state["activeHeroId"]),
        expected_active_hero_turn_count=int(state["activeHeroTurnCount"]),
        expected_active_hero_form_index=int(state["activeHeroFormIndex"]),
        execute=execute,
        nonce=nonce,
    )
    if not result.get("queued"):
        raise RuntimeError(ui_text("ctl.requestRejected", result=result))
    acknowledgement = wait_for_command_ack(
        ipc,
        session_id=session_id,
        nonce=nonce,
    )
    if acknowledgement is None:
        raise RuntimeError(ui_text("ctl.ackTimeoutNonce", nonce=nonce))
    emit_telemetry(command={"status": acknowledgement.get("status"), "reason": acknowledgement.get("reason"),
                            "thinkMs": round(think_seconds * 1000)})
    expected_status = "submitted" if execute else "validated"
    if acknowledgement.get("status") != expected_status:
        if recoverable_command_rejection(acknowledgement):
            rejection_reason = str(acknowledgement.get("reason") or "")
            changed_label = (
                ui_text("ctl.secondCheckFailed")
                if rejection_reason == "guard_failed"
                else ui_text("ctl.stateChangedByHand")
            )
            diagnostic_reader = getattr(ipc, "diagnostic", None)
            guard_detail = (
                diagnostic_reader()
                if rejection_reason == "guard_failed" and callable(diagnostic_reader)
                else None
            )
            detail_suffix = (
                ui_text("ctl.guardDetail", guardDetail=guard_detail)
                if isinstance(guard_detail, str) and guard_detail
                else ""
            )
            print(
                ui_text("ctl.notExecuted", activeHeroLabel=active_hero_label, rule=decision.rule, changedLabel=changed_label, rejectionReason=rejection_reason or ui_text("ctl.stateChanged"), detailSuffix=detail_suffix),
                flush=True,
            )
            return False
        raise RuntimeError(
            ui_text("ctl.requestRefused", get=acknowledgement.get('reason') or acknowledgement.get('status'))
        )
    if ACTIVE_BOSS_MODE == "chimera":
        try:
            chimera_capture_monitor().observe_command(
                state, skill_type_id=skill.get("typeId"), target_id=decision.target_id,
                rule=decision.rule, status=acknowledgement.get("status"), executed=execute)
            if execute:
                chimera_forecast_monitor().observe_command(
                    state, skill_type_id=skill.get("typeId"), target_id=decision.target_id)
        except Exception:
            pass  # Diagnostic trace and forecast check only.
    if execute and runtime_state is not None:
        if (
            isinstance(decision.mythic_followup_action, dict)
            and isinstance(decision.mythic_followup_rule, str)
            and decision.mythic_followup_form_index in {0, 1}
        ):
            runtime_state["mythicSkillFollowup"] = {
                "activeHeroId": state.get("activeHeroId"),
                "formIndex": decision.mythic_followup_form_index,
                "rule": decision.mythic_followup_rule,
                "action": decision.mythic_followup_action,
            }
        elif decision.consumes_mythic_followup:
            runtime_state.pop("mythicSkillFollowup", None)
    if execute and decision.capability_probe and capability_memory is not None:
        skill_type_id = skill.get("typeId")
        if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool):
            capability_memory.mark_probed(skill_type_id)
    if execute:
        regrouped = False

        def verdict_during_action() -> bool:
            # The opening forecast often finishes while this action plays out (about
            # 0.8 s before the next turn): act on it now, as between hero turns.
            nonlocal regrouped
            regrouped = poll_forecast_verdict(config, state, agent=agent, ipc=ipc, session_id=session_id,
                                              nonce=nonce, runtime_state=runtime_state,
                                              execute_requested=execute_requested,
                                              capability_memory=capability_memory)
            return regrouped

        advanced = wait_for_turn_advance(ipc, state, session_id, interrupt=verdict_during_action)
        if regrouped:
            return True
        if advanced is None:
            lifecycle_after = ipc.lifecycle() or {}
            if lifecycle_after.get("screen") == "result":
                require_confirmed_result(ipc, lifecycle_after)
                print(
                    ui_text("ctl.doneToResult", activeHeroLabel=active_hero_label, rule=decision.rule, skillLabel=skill_label),
                    flush=True,
                )
                return True
            print(
                ui_text("ctl.submittedNoAdvance", activeHeroLabel=active_hero_label, rule=decision.rule, skillLabel=skill_label),
                flush=True,
            )
            return True
        if isinstance(decision.trial_id, int) and decision.trial_id > 0:
            before_trial = trial_status_by_id(state).get(decision.trial_id, {})
            after_trial = trial_status_by_id(advanced).get(decision.trial_id, {})
            before_current, before_target = trial_progress_values(before_trial)
            after_current, after_target = trial_progress_values(after_trial)
            progressed = bool(
                before_current is not None
                and after_current is not None
                and after_current > before_current
            ) or bool(
                before_trial.get("completed") is not True
                and after_trial.get("completed") is True
            )
            skill_type_id = skill.get("typeId")
            if progressed and isinstance(skill_type_id, int):
                remember_trial_contributor(
                    runtime_state, decision.trial_id, skill_type_id
                )
            if before_current is not None and after_current is not None:
                target_value = (
                    after_target
                    if after_target is not None
                    else before_target
                )
                target_label = (
                    f"/{target_value:g}" if target_value is not None else ""
                )
                print(
                    ui_text("ctl.trialCount", trialId=decision.trial_id, beforeCurrent=f"{before_current:g}", afterCurrent=f"{after_current:g}", targetLabel=target_label)
                    + (ui_text("ctl.contributor") if progressed else ""),
                    flush=True,
                )
        if capability_memory is not None:
            learned = capability_memory.observe_state(advanced)
            if learned:
                print(ui_text("ctl.learnedEffects", learned=learned), flush=True)
            skill_type_id = skill.get("typeId")
            if isinstance(skill_type_id, int) and not isinstance(skill_type_id, bool):
                capability_memory.observe_action_damage(
                    skill_type_id,
                    state,
                    advanced,
                    trial_id=decision.trial_id,
                )
        if ACTIVE_BOSS_MODE == "hydra":
            previous_hydra = state.get("hydra", {})
            next_hydra = advanced.get("hydra", {})
            previous_turn = (
                previous_hydra.get("turnCount", "?")
                if isinstance(previous_hydra, dict)
                else "?"
            )
            next_turn = (
                next_hydra.get("turnCount", "?")
                if isinstance(next_hydra, dict)
                else "?"
            )
            progress_label = ui_text("ctl.hydraTurnAdvance", previousTurn=previous_turn, nextTurn=next_turn)
        else:
            previous_chimera = state.get("chimera", {})
            next_chimera = advanced.get("chimera", {})
            progress_label = (
                ui_text("ctl.chimeraTurnAdvance", get=previous_chimera.get('turnCount', '?'), get2=next_chimera.get('turnCount', '?'), get3=previous_chimera.get('currentForm', 'Unknown'), get4=next_chimera.get('currentForm', 'Unknown'))
            )
        print(
            ui_text("ctl.done", activeHeroLabel=active_hero_label, rule=decision.rule, skillLabel=skill_label, targetLabel=decision.target_label, progressLabel=progress_label),
            flush=True,
        )
    else:
        print(
            ui_text("ctl.dryRun", activeHeroLabel=active_hero_label, rule=decision.rule, skillLabel=skill_label, targetLabel=decision.target_label),
            flush=True,
        )
    return True


def main() -> int:
    global _PAUSE_EVENT, ACTIVE_BOSS_MODE
    configure_text_streams()
    parser = argparse.ArgumentParser(description="奇美拉策略控制器")
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--parent-pid", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--pause-token", default="", help=argparse.SUPPRESS)
    parser.add_argument(
        "--account-name",
        help="界面选定的游戏内用户名；控制器会与共享状态精确核对",
    )
    parser.add_argument(
        "--account-user-id",
        type=int,
        help="界面选定的游戏玩家 ID；代理会在游戏主线程再次核对",
    )
    parser.add_argument(
        "--config", type=Path, default=Path("config/chimera-strategy.example.json")
    )
    parser.add_argument(
        "--boss-mode",
        choices=("chimera", "hydra"),
        default="chimera",
        help="选择共享控制器中的 Boss 模式",
    )
    parser.add_argument(
        "--agent", type=Path, default=Path("build/agent-1236/Release/RaidChimeraAgent.dll")
    )
    parser.add_argument(
        "--rotation-archive",
        type=Path,
        default=DEFAULT_ROTATION_ARCHIVE,
        help="只在发现新试炼/奖励目录或新属性阶段时更新的轮换档案",
    )
    parser.add_argument("--once", action="store_true", help="只处理最新快照")
    parser.add_argument("--execute", action="store_true", help="允许实际执行")
    parser.add_argument(
        "--capability-cache",
        type=Path,
        default=DEFAULT_CAPABILITY_CACHE,
        help="Only rewritten when a new skill-to-effect capability is learned.",
    )
    parser.add_argument(
        "--capability-seed",
        type=Path,
        default=DEFAULT_CAPABILITY_SEED,
        help="Bundled read-only baseline merged before the persistent learned cache.",
    )
    parser.add_argument(
        "--auto-start",
        action="store_true",
        help="在当前 Boss 队伍界面用已选队伍开始首场战斗",
    )
    parser.add_argument(
        "--bootstrap-current",
        action="store_true",
        help=(
            "启动时允许使用最近的等待回合；"
            "游戏主线程守卫仍会重新验证全部对象"
        ),
    )
    parser.add_argument(
        "--max-commands",
        type=int,
        default=0,
        help="成功提交指定数量的请求后停止；0 表示不限制",
    )
    args = parser.parse_args()
    ACTIVE_BOSS_MODE = args.boss_mode
    start_parent_watchdog(args.parent_pid)

    try:
        config_path = args.config.resolve()
        raw_config = load_json(config_path)
        config = (
            strategy_for_mode(load_strategy_store(config_path), args.boss_mode)
            if isinstance(raw_config.get("modes"), dict)
            else raw_config
        )
        validate_strategy_config(config, boss_mode=args.boss_mode)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(ui_text("ctl.invalidConfig", error=error), flush=True)
        return 2
    agent = args.agent.resolve()
    requested_agent_parts = {part.lower() for part in agent.parts}
    requested_versioned_agent = any(
        part.startswith("agent-") and part[6:].isdigit()
        for part in requested_agent_parts
    )
    if (
        requested_versioned_agent
        and agent != CURRENT_AGENT.resolve()
        and CURRENT_AGENT.is_file()
    ):
        agent = CURRENT_AGENT.resolve()
    capability_cache = args.capability_cache.resolve()
    capability_memory = SkillCapabilityMemory.load(
        capability_cache,
        args.capability_seed.resolve(),
    )
    mutex = NamedMutex(rf"Local\RaidChimeraController-{args.pid}")
    try:
        mutex.acquire()
    except RuntimeError:
        print(ui_text("ctl.controllerRunning", pid=args.pid), flush=True)
        return 4
    session_id = 0
    takeover_armed = False
    pause_event = ControllerPauseEvent(args.pid, args.pause_token)
    try:
        pause_event.open(reset=not bool(args.pause_token))
        _PAUSE_EVENT = pause_event
        if pause_event.is_set():
            raise ControllerPaused()
        with AgentIpc(args.pid) as raw_ipc:
            ipc = ObservedIpc(raw_ipc)
            header = ipc.header()
            emit_telemetry(lifecycle={"event": "agent_attached", "agent": pick(header,
                ("buildId", "instanceId", "commandVersion", "sharedStateVersion", "compatible", "hooksReady", "ready"))})
            if not header.get("ready"):
                print(ui_text("ctl.agentMismatch", header=header), flush=True)
                return 5
            # The agent looked up, by name, every game field it reads from memory. One it
            # could not find means a game it was not written for: commands would act on
            # something else.
            layout = (raw_ipc.lifecycle() or {}).get("layout")
            if isinstance(layout, dict):
                emit_telemetry(lifecycle={"event": "agent_layout", "layout": pick(layout, ("checked", "ok", "moved", "missing"))})
                if layout.get("checked") is True and layout.get("ok") is not True:
                    print(ui_text("ctl.agentLayoutMismatch",
                                  fields=", ".join(str(item) for item in layout.get("missing") or [])), flush=True)
                    return 5
            binding = account_binding(ipc.account(), args.pid)
            if args.account_name is not None and args.account_name != binding.account_name:
                print(
                    ui_text("ctl.userNameChanged", accountName=args.account_name, accountName2=binding.account_name),
                    flush=True,
                )
                return 5
            if (
                args.account_user_id is not None
                and args.account_user_id != binding.user_id
            ):
                print(
                    ui_text("ctl.userIdChanged", accountUserId=args.account_user_id, userId=binding.user_id),
                    flush=True,
                )
                return 5
            session_id = secrets.randbits(63) or 1
            if pause_event.is_set():
                raise ControllerPaused()
            takeover = set_takeover(
                args.pid,
                agent,
                session_id=session_id,
                active=True,
                expected_user_id=binding.user_id,
                boss_mode=args.boss_mode,
            )
            if not takeover.get("accepted"):
                print(ui_text("ctl.takeoverRejected", takeover=takeover), flush=True)
                return 5
            takeover_armed = True
            require_takeover_active(ipc, session_id)
            require_account_binding(ipc, binding)
            print(
                ui_text("ctl.accountBound", accountName=binding.account_name, userId=binding.user_id),
                flush=True,
            )
            runtime_state: dict[str, Any] = {"regroupRetries": 0}
            rotation_archive = args.rotation_archive.resolve()
            last_rotation_archive_key = archive_rotation_catalog_if_changed(
                ipc, rotation_archive
            )
            lifecycle_at_start = ipc.lifecycle() or {}
            last_lifecycle_sequence = lifecycle_at_start.get("sequence")
            auto_start_enabled = (
                args.auto_start
                and args.execute
                and config.get("mode") == "execute"
            )
            configured_team = config.get("team")
            desired_hero_type_ids = (
                list(configured_team.get("heroTypeIds", configured_team.get("heroIds")))
                if isinstance(configured_team, dict)
                and isinstance(configured_team.get("heroTypeIds", configured_team.get("heroIds")), list)
                else None
            )
            desired_hero_ids = (
                list(configured_team["heroInstanceIds"])
                if isinstance(configured_team, dict)
                and isinstance(configured_team.get("heroInstanceIds"), list)
                else None
            )
            auto_start_attempted = False
            if auto_start_enabled:
                require_account_binding(ipc, binding)
                if (ipc.lifecycle() or {}).get("screen") == "team_selection":
                    prestart_forecast_engine(config, args.pid, args.boss_mode)
                auto_start_attempted = start_first_battle_if_ready(
                    ipc,
                    pid=args.pid,
                    agent=agent,
                    session_id=session_id,
                    desired_hero_ids=desired_hero_ids,
                    desired_hero_type_ids=desired_hero_type_ids,
                    boss_mode=args.boss_mode,
                    announce_wait=True,
                )
            if args.once:
                state = ipc.decision()
                if not is_battle_decision_state(state):
                    print(ui_text("ctl.noDecisionSnapshot"))
                    return 2
                require_account_binding(ipc, binding)
                return 0 if process_state(
                    config,
                    state,
                    agent=agent,
                    ipc=ipc,
                    session_id=session_id,
                    execute_requested=args.execute,
                    nonce=1,
                    ignore_freshness=args.bootstrap_current,
                    runtime_state=runtime_state,
                    capability_memory=capability_memory,
                ) else 3

            print(
                ui_text("ctl.listening", pid=args.pid),
                flush=True,
            )
            last_sequence: int | None = None
            nonce = 1
            submitted = 0
            initial = ipc.decision()
            if is_battle_decision_state(initial):
                initial_rotation_key = decision_rotation_observation_key(initial)
                if initial_rotation_key != last_rotation_archive_key:
                    last_rotation_archive_key = archive_rotation_catalog_if_changed(
                        ipc, rotation_archive, state=initial
                    )
                last_sequence = initial.get("sequence")
                if auto_start_attempted:
                    print(
                        ui_text("ctl.startedFromPrep", bossMode=mode_spec(args.boss_mode)['label']),
                        flush=True,
                    )
                else:
                    require_account_binding(ipc, binding)
                    if process_state(
                        config,
                        initial,
                        agent=agent,
                        ipc=ipc,
                        session_id=session_id,
                        execute_requested=args.execute,
                        nonce=nonce,
                        ignore_freshness=args.bootstrap_current,
                        runtime_state=runtime_state,
                        capability_memory=capability_memory,
                    ):
                        submitted += 1
                    nonce += 1
                    if args.max_commands > 0 and submitted >= args.max_commands:
                        return 0
            while True:
                if _PARENT_EXITED.is_set():
                    raise ParentProcessExited
                require_takeover_active(ipc, session_id)
                require_account_binding(ipc, binding)
                current_lifecycle = ipc.lifecycle() or {}
                current_lifecycle_sequence = current_lifecycle.get("sequence")
                if current_lifecycle_sequence != last_lifecycle_sequence:
                    last_lifecycle_sequence = current_lifecycle_sequence
                    archived_key = archive_rotation_catalog_if_changed(
                        ipc, rotation_archive
                    )
                    if archived_key is not None:
                        last_rotation_archive_key = archived_key
                if result_screen_reached(
                    ipc,
                    config=config,
                    pid=args.pid,
                    agent=agent,
                    session_id=session_id,
                    boss_mode=args.boss_mode,
                    execute_requested=args.execute,
                    runtime_state=runtime_state,
                    desired_hero_ids=desired_hero_ids,
                    desired_hero_type_ids=desired_hero_type_ids,
                    nonce=nonce,
                ):
                    return 0
                if auto_start_enabled and not auto_start_attempted:
                    require_account_binding(ipc, binding)
                    if (ipc.lifecycle() or {}).get("screen") == "team_selection":
                        prestart_forecast_engine(config, args.pid, args.boss_mode)
                    auto_start_attempted = start_first_battle_if_ready(
                        ipc,
                        pid=args.pid,
                        agent=agent,
                        session_id=session_id,
                        desired_hero_ids=desired_hero_ids,
                        desired_hero_type_ids=desired_hero_type_ids,
                        boss_mode=args.boss_mode,
                    )
                state = ipc.decision()
                # Between hero turns: act on the opening forecast as soon as it is ready.
                if is_battle_decision_state(state) and state.get("sequence") == last_sequence \
                        and poll_forecast_verdict(config, state, agent=agent, ipc=ipc, session_id=session_id, nonce=nonce,
                                                  runtime_state=runtime_state, execute_requested=args.execute,
                                                  capability_memory=capability_memory):
                    nonce += 1
                    continue
                if is_battle_decision_state(state):
                    state_rotation_key = decision_rotation_observation_key(state)
                    if state_rotation_key != last_rotation_archive_key:
                        archived_key = archive_rotation_catalog_if_changed(
                            ipc, rotation_archive, state=state
                        )
                        if archived_key is not None:
                            last_rotation_archive_key = archived_key
                    sequence = state.get("sequence")
                    if sequence != last_sequence:
                        last_sequence = sequence
                        require_account_binding(ipc, binding)
                        if process_state(
                            config,
                            state,
                            agent=agent,
                            ipc=ipc,
                            session_id=session_id,
                            execute_requested=args.execute,
                            nonce=nonce,
                            runtime_state=runtime_state,
                            capability_memory=capability_memory,
                        ):
                            submitted += 1
                        nonce += 1
                        if args.max_commands > 0 and submitted >= args.max_commands:
                            print(ui_text("ctl.actionLimit"), flush=True)
                            return 0
                time.sleep(0.05)
    except KeyboardInterrupt:
        print(ui_text("ctl.stopped"))
        return 0
    except ControllerPaused:
        emit_telemetry(lifecycle={"event": "controller_stopped", "reason": "user_paused"})
        print(ui_text("ctl.pausedByUser"), flush=True)
        return 0
    except ParentProcessExited:
        emit_telemetry(lifecycle={"event": "controller_stopped", "reason": "parent_exited"})
        print(ui_text("ctl.toolClosed"), flush=True)
        return 0
    except GamePaused:
        emit_telemetry(lifecycle={"event": "controller_stopped", "reason": "game_paused"})
        print(ui_text("ctl.pausedInGame"), flush=True)
        return 8
    except TakeoverInterrupted as error:
        emit_telemetry(lifecycle={"event": "controller_stopped", "reason": "takeover_interrupted"})
        print(str(error), flush=True)
        return 6
    except FreeRegroupCompleted:
        return 7
    except Exception as error:
        emit_telemetry(lifecycle={"event": "controller_stopped", "reason": "exception", "errorType": type(error).__name__})
        print(ui_text("ctl.stoppedForSafety", error=error), flush=True)
        return 5
    finally:
        cancel_prestarted_engines()
        try:
            capability_memory.save_if_changed(capability_cache)
        except OSError as error:
            print(ui_text("ctl.capabilityCacheFailed", error=error), flush=True)
        if takeover_armed and session_id:
            try:
                set_takeover(
                    args.pid,
                    agent,
                    session_id=session_id,
                    active=False,
                )
            except Exception as error:
                print(ui_text("ctl.cleanupFailed", error=error), flush=True)
        _PAUSE_EVENT = None
        pause_event.close()
        mutex.close()
        _PARENT_CLEANUP_FINISHED.set()


if __name__ == "__main__":
    sys.exit(main())
