#!/usr/bin/env python3
from __future__ import annotations

import json
import hashlib
import io
import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from urllib.parse import urlparse
from urllib.request import Request, urlopen

from raid_processes import is_supported_raid_executable, raid_processes
from ui_text import catalog, ui_text


PROJECT_ROOT = Path(
    os.environ.get("CHIMERA_PROJECT_ROOT", Path(__file__).resolve().parent.parent)
).resolve()
RESOURCE_ROOT = Path(os.environ.get("CHIMERA_RESOURCE_ROOT", PROJECT_ROOT)).resolve()
CACHE_DIR = PROJECT_ROOT / "cache" / "chimera-icons"
ASSET_CACHE_DIR = PROJECT_ROOT / "cache" / "chimera-visual-assets"
GAME_ASSET_MANIFEST = ASSET_CACHE_DIR / "game-assets.json"
_GAME_ASSET_LOCK = threading.RLock()
_GAME_ASSET_MANIFEST_MEMORY: dict[str, Any] | None = None
_GAME_AVATAR_PATHS_MEMORY: dict[str, Path] = {}
_GAME_SKILL_PATHS_MEMORY: dict[str, Path] = {}
# Skill type id -> icon, from the game's own VisualSkill records in the hero bundles.
_GAME_SKILL_ID_PATHS_MEMORY: dict[int, Path] = {}
_GAME_REWARD_PATHS_MEMORY: dict[str, Path] = {}
_GAME_AVATAR_CACHE_CHECKED = False
_GAME_AVATAR_NEXT_CHECK = 0.0
_GAME_AVATAR_RETRY_NEEDED = False
_GAME_AVATAR_RETRY_ACTIVE = False
_GAME_AVATAR_CACHE_REVISION = 0
_GAME_AVATAR_CANCELLED = lambda: False
_GAME_AVATAR_MISSING_IDS: set[str] = set()
# Discover resources that arrive after launch without decoding bundles for
# every portrait request. Failed decoders get a separate, longer backoff.
AVATAR_SOURCE_RECHECK_SECONDS = 10.0
AVATAR_DECODE_RETRY_SECONDS = 60.0
_GAME_AVATAR_FAILED_SOURCES: dict[str, tuple[dict[str, Any], float]] = {}
_GAME_SKILL_CACHE_CHECKED: set[int] = set()
_GAME_REWARD_CACHE_CHECKED = False
_GAME_BUILD_MEMORY: Path | None = None
_ICON_CACHE_LOCK = threading.RLock()


def _record_asset_extraction_error(stage: str, source: Path, error: Exception) -> None:
    """Persist compact first-run diagnostics when a packaged decoder is incomplete."""
    try:
        ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = ASSET_CACHE_DIR / "asset-extraction-errors.log"
        if path.is_file() and path.stat().st_size >= 64 * 1024:
            return
        with path.open("a", encoding="utf-8") as stream:
            stream.write(
                f"{stage}\t{source}\t{type(error).__name__}: {error}\n"
            )
    except OSError:
        pass


def game_build_directory() -> Path | None:
    """Resolve Plarium's current RAID build without assuming a drive letter."""
    global _GAME_BUILD_MEMORY
    if _GAME_BUILD_MEMORY is not None and _GAME_BUILD_MEMORY.is_dir():
        return _GAME_BUILD_MEMORY
    candidates: list[Path] = []
    configured = os.environ.get("CHIMERA_GAME_BUILD")
    if configured:
        candidates.append(Path(configured))
    try:
        candidates.extend(
            Path(str(process["path"])).resolve().parent
            for process in raid_processes().values()
            if isinstance(process.get("path"), str)
            and is_supported_raid_executable(str(process["path"]))
        )
    except OSError:
        pass
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        # Plarium Play's default folder; old installs name the game folder "raid".
        apps = Path(local_app_data) / "PlariumPlay" / "StandAloneApps"
        candidates.extend(apps / name / "build" for name in ("raid-shadow-legends", "raid"))
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except (OSError, ValueError):
            continue
        if is_supported_raid_executable(resolved / "Raid.exe"):
            _GAME_BUILD_MEMORY = resolved
            return resolved
    return None


def game_resource_directory() -> Path | None:
    build = game_build_directory()
    return build.parent / "resources" if build is not None else None


@lru_cache(maxsize=1)
def discover_game_hydra_heads() -> tuple[tuple[int, str], ...]:
    """Read every installed Hydra head identity without entering the game process."""
    resource_dir = game_resource_directory()
    if resource_dir is None or not resource_dir.is_dir():
        return ()
    pattern = re.compile(
        r"^Hydra_(?P<kind>[A-Za-z][A-Za-z0-9]*)_"
        r"(?P<type_id>\d+)_(?:\d+\.){2}\d+$",
        re.IGNORECASE,
    )
    discovered: dict[int, str] = {}
    try:
        directories = resource_dir.iterdir()
    except OSError:
        return ()
    for directory in directories:
        if not directory.is_dir():
            continue
        match = pattern.fullmatch(directory.name)
        if match is None:
            continue
        type_id = int(match.group("type_id"))
        if type_id > 0:
            discovered[type_id] = match.group("kind")
    return tuple(sorted(discovered.items()))


# Each visible choice stores one exact effect type.  The numeric value remains an
# implementation detail, but preserving it lets the strategy distinguish weak and
# strong variants that share the same runtime effect kind.
EFFECT_OPTIONS: tuple[dict[str, str], ...] = (
    {"token": "10", "icon": "Stun", "label": "眩晕", "group": "减益"},
    {"token": "20", "icon": "Freeze", "label": "冰冻", "group": "减益"},
    {"token": "30", "icon": "Sleep", "label": "沉睡", "group": "减益"},
    {"token": "40", "icon": "Provoke", "label": "激怒", "group": "减益"},
    {"token": "70", "icon": "BlockHeal", "label": "降低治疗（100%）", "group": "减益"},
    {"token": "71", "icon": "BlockHeal2", "label": "降低治疗（50%）", "group": "减益"},
    {"token": "80", "icon": "ContinuousDamage", "label": "中毒 5%", "group": "减益"},
    {"token": "81", "icon": "ContinuousDamage2", "label": "中毒 2.5%", "group": "减益"},
    {"token": "110", "icon": "BlockBuffs", "label": "阻挡增益", "group": "减益"},
    {"token": "130", "icon": "StatusReduceAttack", "label": "降低攻击 25%", "group": "减益"},
    {"token": "131", "icon": "StatusReduceAttack2", "label": "降低攻击 50%", "group": "减益"},
    {"token": "150", "icon": "StatusReduceDefence", "label": "降低防御 30%", "group": "减益"},
    {"token": "151", "icon": "StatusReduceDefence2", "label": "降低防御 60%", "group": "减益"},
    {"token": "170", "icon": "StatusReduceSpeed", "label": "降低速度 15%", "group": "减益"},
    {"token": "171", "icon": "StatusReduceSpeed2", "label": "降低速度 30%", "group": "减益"},
    {"token": "230", "icon": "StatusReduceAccuracy", "label": "降低精准 25%", "group": "减益"},
    {"token": "231", "icon": "StatusReduceAccuracy2", "label": "降低精准 50%", "group": "减益"},
    {"token": "250", "icon": "StatusReduceCriticalChance", "label": "降低暴击率 15%", "group": "减益"},
    {"token": "251", "icon": "StatusReduceCriticalChance2", "label": "降低暴击率 30%", "group": "减益"},
    {"token": "270", "icon": "StatusReduceCriticalDamage", "label": "降低暴击伤害 15%", "group": "减益"},
    {"token": "271", "icon": "StatusReduceCriticalDamage2", "label": "降低暴击伤害 25%", "group": "减益"},
    {"token": "290", "icon": "BlockActiveSkills", "label": "阻挡主动技能", "group": "减益"},
    {"token": "350", "icon": "IncreaseDamageTaken2", "label": "虚弱（25%）", "group": "减益"},
    {"token": "351", "icon": "IncreaseDamageTaken", "label": "虚弱（15%）", "group": "减益"},
    {"token": "360", "icon": "BlockRevive", "label": "阻挡复活", "group": "减益"},
    {"token": "470", "icon": "AoEContinuousDamage", "label": "生命值燃烧", "group": "减益"},
    {"token": "490", "icon": "Fear", "label": "恐惧", "group": "减益"},
    {"token": "491", "icon": "Fear2", "label": "真实恐惧", "group": "减益"},
    {"token": "500", "icon": "IncreasePoisoning", "label": "中毒敏感度（25%）", "group": "减益"},
    {"token": "501", "icon": "IncreasePoisoning2", "label": "中毒敏感度（50%）", "group": "减益"},
    {"token": "720", "icon": "StatusReduceResistance", "label": "降低抗性 25%", "group": "减益"},
    {"token": "721", "icon": "StatusReduceResistance2", "label": "降低抗性 50%", "group": "减益"},
    {"token": "740", "icon": "FireMark", "label": "重击", "group": "减益"},
    {"token": "770", "icon": "Polymorph", "label": "绵羊", "group": "减益"},
    {"token": "100", "icon": "BlockDebuff", "label": "阻挡减益", "group": "增益"},
    {"token": "50", "icon": "StatusCounterattack", "label": "反击", "group": "增益"},
    {"token": "60", "icon": "BlockDamage", "label": "阻挡伤害", "group": "增益"},
    {"token": "90", "icon": "ContinuousHeal", "label": "持续治疗 7.5%", "group": "增益"},
    {"token": "91", "icon": "ContinuousHeal2", "label": "持续治疗 15%", "group": "增益"},
    {"token": "120", "icon": "StatusIncreaseAttack", "label": "增加攻击 25%", "group": "增益"},
    {"token": "121", "icon": "StatusIncreaseAttack2", "label": "增加攻击 50%", "group": "增益"},
    {"token": "140", "icon": "StatusIncreaseDefence", "label": "增加防御 30%", "group": "增益"},
    {"token": "141", "icon": "StatusIncreaseDefence2", "label": "增加防御 60%", "group": "增益"},
    {"token": "160", "icon": "StatusIncreaseSpeed", "label": "增加速度 15%", "group": "增益"},
    {"token": "161", "icon": "StatusIncreaseSpeed2", "label": "增加速度 30%", "group": "增益"},
    {"token": "220", "icon": "StatusIncreaseAccuracy", "label": "增加精准 25%", "group": "增益"},
    {"token": "221", "icon": "StatusIncreaseAccuracy2", "label": "增加精准 50%", "group": "增益"},
    {"token": "240", "icon": "StatusIncreaseCriticalChance", "label": "增加暴击率 15%", "group": "增益"},
    {"token": "241", "icon": "StatusIncreaseCriticalChance2", "label": "增加暴击率 30%", "group": "增益"},
    {"token": "260", "icon": "StatusIncreaseCriticalDamage", "label": "增加暴击伤害 15%", "group": "增益"},
    {"token": "261", "icon": "StatusIncreaseCriticalDamage2", "label": "增加暴击伤害 30%", "group": "增益"},
    {"token": "280", "icon": "Shield", "label": "护盾", "group": "增益"},
    {"token": "300", "icon": "ReviveOnDeath", "label": "阵亡复活", "group": "增益"},
    {"token": "310", "icon": "ShareDamage", "label": "队友保护（50%）", "group": "增益"},
    {"token": "311", "icon": "ShareDamage2", "label": "队友保护（25%）", "group": "增益"},
    {"token": "320", "icon": "Unkillable", "label": "不死", "group": "增益"},
    {"token": "370", "icon": "Shield2", "label": "护盾（神器套装）", "group": "增益"},
    {"token": "410", "icon": "ReflectDamage", "label": "反弹伤害 15%", "group": "增益"},
    {"token": "411", "icon": "ReflectDamage2", "label": "反弹伤害 30%", "group": "增益"},
    {"token": "460", "icon": "LifeDrainOnDamage", "label": "血液榨取", "group": "减益"},
    {"token": "480", "icon": "Invisible", "label": "隐身", "group": "增益"},
    {"token": "481", "icon": "Invisible2", "label": "完美隐身", "group": "增益"},
    {"token": "510", "icon": "ReduceDamageTaken", "label": "加固（15%）", "group": "增益"},
    {"token": "511", "icon": "ReduceDamageTaken2", "label": "加固（25%）", "group": "增益"},
    {"token": "620", "icon": "StoneSkin", "label": "石肤", "group": "增益"},
    {"token": "640", "icon": "MirrorDamage", "label": "苦痛连接", "group": "增益"},
    {"token": "710", "icon": "StatusIncreaseResistance", "label": "增加抗性 25%", "group": "增益"},
    {"token": "711", "icon": "StatusIncreaseResistance2", "label": "增加抗性 50%", "group": "增益"},
    {"token": "840", "icon": "Negator", "label": "拦截", "group": "增益"},
    {"token": "860", "icon": "HuntersMark", "label": "猎人凝视", "group": "特殊"},
    {"token": "870", "icon": "Inspiration", "label": "狂热", "group": "特殊"},
    {"token": "910", "icon": "Duel", "label": "对决目标", "group": "奇美拉"},
    {"token": "920", "icon": "Duel", "label": "对决发起者", "group": "奇美拉"},
    {"token": "930", "icon": "Necrosis", "label": "死灵化来源", "group": "奇美拉"},
    {"token": "940", "icon": "Necrosis", "label": "死灵化", "group": "奇美拉"},
)

EFFECT_BY_TOKEN = {item["token"]: item for item in EFFECT_OPTIONS}

# Match the names shown by RAID while retaining the numeric strength in the
# editor, because weak and strong variants are distinct strategy conditions.
GAME_EFFECT_LABELS_EN: dict[str, str] = {
    "10": "Stun", "20": "Freeze", "30": "Sleep", "40": "Provoke",
    "50": "Counterattack", "60": "Block Damage",
    "70": "Heal Reduction (100%)", "71": "Heal Reduction (50%)",
    "80": "Poison (5%)", "81": "Poison (2.5%)",
    "90": "Continuous Heal (7.5%)", "91": "Continuous Heal (15%)",
    "100": "Block Debuffs", "110": "Block Buffs",
    "120": "Increase ATK (25%)", "121": "Increase ATK (50%)",
    "130": "Decrease ATK (25%)", "131": "Decrease ATK (50%)",
    "140": "Increase DEF (30%)", "141": "Increase DEF (60%)",
    "150": "Decrease DEF (30%)", "151": "Decrease DEF (60%)",
    "160": "Increase SPD (15%)", "161": "Increase SPD (30%)",
    "170": "Decrease SPD (15%)", "171": "Decrease SPD (30%)",
    "220": "Increase ACC (25%)", "221": "Increase ACC (50%)",
    "230": "Decrease ACC (25%)", "231": "Decrease ACC (50%)",
    "240": "Increase C. RATE (15%)", "241": "Increase C. RATE (30%)",
    "250": "Decrease C. RATE (15%)", "251": "Decrease C. RATE (30%)",
    "260": "Increase C. DMG (15%)", "261": "Increase C. DMG (30%)",
    "270": "Decrease C. DMG (15%)", "271": "Decrease C. DMG (25%)",
    "280": "Shield", "290": "Block Active Skills", "300": "Revive on Death",
    "310": "Ally Protection (50%)", "311": "Ally Protection (25%)",
    "320": "Unkillable", "350": "Weaken (25%)", "351": "Weaken (15%)",
    "360": "Block Revive", "370": "Shield (Artifact Set)",
    "410": "Reflect Damage (15%)", "411": "Reflect Damage (30%)",
    "460": "Leech", "470": "HP Burn", "480": "Veil",
    "481": "Perfect Veil", "490": "Fear", "491": "True Fear",
    "500": "Poison Sensitivity (25%)", "501": "Poison Sensitivity (50%)",
    "510": "Strengthen (15%)", "511": "Strengthen (25%)",
    "620": "Stone Skin", "640": "Pain Link",
    "710": "Increase RES (25%)", "711": "Increase RES (50%)",
    "720": "Decrease RES (25%)", "721": "Decrease RES (50%)",
    "740": "Smite", "770": "Sheep", "840": "Intercept",
    "860": "Hunter's Mark", "870": "Inspiration",
    "910": "Duel Target", "920": "Duel Initiator",
    "930": "Necrosis Source", "940": "Necrosis",
}

GAME_EFFECT_LABELS_ZH: dict[str, str] = {
    "40": "激怒", "60": "阻挡伤害",
    "70": "降低治疗（100%）", "71": "降低治疗（50%）",
    "100": "阻挡减益", "110": "阻挡增益",
    "290": "阻挡主动技能", "300": "阵亡复活",
    "310": "队友保护（50%）", "311": "队友保护（25%）",
    "320": "不死", "350": "虚弱（25%）", "351": "虚弱（15%）",
    "360": "阻挡复活", "370": "护盾（神器套装）",
    "460": "血液榨取", "470": "生命值燃烧",
    "480": "隐身", "481": "完美隐身",
    "500": "中毒敏感度（25%）", "501": "中毒敏感度（50%）",
    "510": "加固（15%）", "511": "加固（25%）",
    "640": "苦痛连接", "740": "重击", "770": "绵羊",
    "840": "拦截", "860": "猎人凝视", "870": "狂热",
}

# Runtime names come from SharedModel.Battle.Effects.StatusEffectTypeId.  The
# game owns the numeric IDs; these labels only make the native names friendlier.
RUNTIME_EFFECT_LABELS: dict[str, str] = {
    "AoEContinuousDamage": "生命值燃烧",
    "BlockPassiveSkills": "阻挡被动技能",
    "BloodRage": "复仇",
    "BoneShield": "骨盾",
    "BoneShield20": "骨盾 20%",
    "BoneShield30": "骨盾 30%",
    "Brutality": "粉碎",
    "Brutality2": "粉碎（强化）",
    "Brutality075": "粉碎 7.5%",
    "Brutality15": "粉碎 15%",
    "Chewing": "吞食",
    "Chrono": "不变",
    "Cocoon": "生命屏障",
    "CrabShell": "蟹壳",
    "CritShield25": "暴击护盾 25%",
    "CritShield50": "暴击护盾 50%",
    "CritShield75": "暴击护盾 75%",
    "CritShield100": "暴击护盾 100%",
    "DamageCounter": "伤害计数",
    "DelayedDamage": "延迟",
    "Digestion": "消化",
    "Devoured": "被吞噬",
    "ElectricMark": "电击标记",
    "Eclipse": "月蚀",
    "Enfeeble": "衰弱",
    "Enrage": "永恒狂怒",
    "Ensnare": "诱捕",
    "Ensnare2": "诱捕（强化）",
    "Ensnare50": "诱捕 50%",
    "Ensnare100": "诱捕 100%",
    "Entangle": "纠缠",
    "Fatigue": "疲劳",
    "Fortify": "巩固",
    "Fortify2": "巩固（强）",
    "Fortify15": "巩固 15%",
    "Fortify25": "巩固 25%",
    "GoldenArmor": "镀金",
    "Grabbed": "被抓取",
    "GreaterSeal": "强效封印",
    "HitCounterShield": "次数护盾",
    "HungerCounter": "六头蛇印记",
    "HydraHitCounter": "复仇",
    "HydraNeckIncreaseDamageTaken": "斩首",
    "IncreaseCritResistance": "增加暴击抗性",
    "IncreaseMaxHp": "增加最大生命值",
    "IncreaseStamina": "增加行动条",
    "Infest": "感染",
    "LightOrbs": "光球",
    "LesserSeal": "封印",
    "MagmaShield": "熔岩护盾",
    "Mark": "妖术",
    "MarkOfDeath": "死亡烙印",
    "MarkOfMadness": "钢铁印记",
    "NewbieDefence": "巨蟒意志",
    "Nullifier": "废除",
    "OnGuard": "全面守护",
    "Petrification": "石化",
    "PoisonCloud": "毒云",
    "Rage": "狂暴",
    "ReduceStamina": "降低行动条",
    "ReflectiveStoneSkin": "反射石肤",
    "Seal": "封印",
    "Seal2": "封印（强化）",
    "Selection": "选中",
    "SkyWrath": "天怒",
    "SleepCounter": "睡眠计数",
    "SoulCounter": "灵魂计数",
    "StatusBanish": "放逐",
    "SwapHealth": "生命值交换",
    "Syphon": "虹吸",
    "Taunt": "嘲讽",
    "Thunder": "风暴召唤",
    "ThunderStunApplier": "雷霆眩晕",
    "TimeBomb": "炸弹",
    "VoidAbyss": "虚空深渊",
}

RUNTIME_EFFECT_LABELS_EN: dict[str, str] = {
    "AoEContinuousDamage": "AoE Continuous Damage",
    "BlockPassiveSkills": "Block Passive Skills",
    "BloodRage": "Blood Rage", "BoneShield": "Bone Shield",
    "BoneShield20": "Bone Shield (20%)", "BoneShield30": "Bone Shield (30%)",
    "Brutality": "Brutality", "Brutality2": "Brutality",
    "Brutality075": "Brutality (7.5%)", "Brutality15": "Brutality (15%)",
    "Chewing": "Chewing", "Chrono": "Chrono", "Cocoon": "Cocoon",
    "CrabShell": "Crab Shell", "DamageCounter": "Damage Counter",
    "DelayedDamage": "Delayed Damage", "Digestion": "Digestion",
    "Devoured": "Devoured", "ElectricMark": "Electric Mark",
    "Eclipse": "Eclipse", "Enfeeble": "Enfeeble", "Enrage": "Enrage",
    "Ensnare": "Ensnare", "Ensnare2": "Ensnare",
    "Ensnare50": "Ensnare (50%)", "Ensnare100": "Ensnare (100%)",
    "Entangle": "Entangle", "Fatigue": "Fatigue",
    "Fortify": "Fortify", "Fortify2": "Fortify",
    "Fortify15": "Fortify (15%)", "Fortify25": "Fortify (25%)",
    "GoldenArmor": "Golden Armor", "Grabbed": "Grabbed",
    "GreaterSeal": "Greater Seal", "HitCounterShield": "Hit Counter Shield",
    "HungerCounter": "Hunger Counter", "HydraHitCounter": "Hydra Hit Counter",
    "HydraNeckIncreaseDamageTaken": "Exposed Neck",
    "IncreaseCritResistance": "Increase Critical Resistance",
    "IncreaseMaxHp": "Increase MAX HP", "IncreaseStamina": "Increase Turn Meter",
    "Infest": "Infest", "LightOrbs": "Light Orbs",
    "LesserSeal": "Lesser Seal", "MagmaShield": "Magma Shield",
    "Mark": "Mark", "MarkOfDeath": "Mark of Death",
    "MarkOfMadness": "Mark of Madness", "NewbieDefence": "New Player Protection",
    "Nullifier": "Nullifier", "OnGuard": "On Guard",
    "Petrification": "Petrification", "PoisonCloud": "Poison Cloud",
    "Rage": "Rage", "ReduceStamina": "Decrease Turn Meter",
    "ReflectiveStoneSkin": "Reflective Stone Skin", "Seal": "Seal",
    "Seal2": "Greater Seal", "SkyWrath": "Sky Wrath",
    "SleepCounter": "Sleep Counter", "SoulCounter": "Soul Counter",
    "StatusBanish": "Banish", "SwapHealth": "Swap HP", "Syphon": "Syphon",
    "Taunt": "Taunt", "Thunder": "Thunder",
    "ThunderStunApplier": "Thunder Stun", "TimeBomb": "Bomb",
    "VoidAbyss": "Void Abyss", "Negator": "Intercept",
    "HuntersMark": "Hunter's Mark", "Inspiration": "Inspiration",
}

RUNTIME_DEBUFF_EFFECTS = {
    "AoEContinuousDamage", "BlockPassiveSkills", "Chewing", "DelayedDamage",
    "Digestion", "Devoured", "ElectricMark", "Enfeeble", "Ensnare", "Ensnare2",
    "Ensnare50", "Ensnare100", "Entangle", "Fatigue", "Grabbed", "GreaterSeal",
    "Infest", "LesserSeal", "Mark", "MarkOfDeath", "MarkOfMadness", "Petrification",
    "PoisonCloud", "ReduceStamina", "Seal", "Seal2", "StatusBanish",
    "ThunderStunApplier", "TimeBomb", "VoidAbyss",
}
RUNTIME_BUFF_EFFECTS = {
    "BloodRage", "BoneShield", "Brutality", "Brutality2", "Chrono", "Cocoon",
    "BoneShield20", "BoneShield30", "Brutality075", "Brutality15", "CrabShell",
    "CritShield25", "CritShield50", "CritShield75", "CritShield100", "Enrage",
    "Fortify", "Fortify2", "Fortify15", "Fortify25", "GoldenArmor", "HitCounterShield",
    "IncreaseCritResistance", "IncreaseMaxHp", "IncreaseStamina", "LightOrbs",
    "MagmaShield", "NewbieDefence", "OnGuard", "Rage", "ReflectiveStoneSkin",
    "SkyWrath", "Thunder", "Taunt", "Negator", "Inspiration",
}

RUNTIME_EFFECT_ICONS: dict[str, str] = {
    "BoneShield20": "BoneShield",
    "BoneShield30": "BoneShield",
    "Brutality075": "Brutality",
    "Brutality15": "Brutality2",
    "CrabShell": "Shield",
    "CritShield25": "Shield",
    "CritShield50": "Shield",
    "CritShield75": "Shield2",
    "CritShield100": "Shield2",
    "Devoured": "Digestion",
    "Ensnare50": "Ensnare",
    "Ensnare100": "Ensnare2",
    "Fortify15": "Fortify",
    "Fortify25": "Fortify2",
    "Grabbed": "Entangle",
    "GreaterSeal": "Seal2",
    "HitCounterShield": "Shield",
    "LesserSeal": "Seal",
    "ReflectiveStoneSkin": "StoneSkin",
    "SkyWrath": "Thunder",
    "SleepCounter": "Sleep",
    "StatusBanish": "Selection",
    "ThunderStunApplier": "Thunder",
    "VoidAbyss": "Eclipse",
}


def native_effect_icon_names() -> frozenset[str]:
    try:
        payload = json.loads((CACHE_DIR / "manifest.json").read_text(encoding="utf-8"))
        icons = payload.get("icons", {})
        if isinstance(icons, dict):
            return frozenset(str(name) for name in icons)
    except (OSError, ValueError, TypeError):
        pass
    return frozenset()


def _readable_effect_name(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("_", " ")


def runtime_effect_options(status_effects: Any) -> list[dict[str, Any]]:
    """Merge the complete live StatusEffectTypeId enum with curated labels."""
    status_rows = status_effects if isinstance(status_effects, list) else []
    live_names = {
        str(raw["id"]): str(raw["name"])
        for raw in status_rows
        if isinstance(raw, dict)
        and isinstance(raw.get("id"), int)
        and isinstance(raw.get("name"), str)
    }
    icons = native_effect_icon_names()
    options: list[dict[str, Any]] = []
    for raw_option in EFFECT_OPTIONS:
        option: dict[str, Any] = dict(raw_option)
        token = option["token"]
        option["label"] = GAME_EFFECT_LABELS_ZH.get(token, option["label"])
        option["labelEn"] = GAME_EFFECT_LABELS_EN.get(
            token, _readable_effect_name(option["icon"])
        )
        option["nativeName"] = live_names.get(token, "")
        option["iconReady"] = option["icon"] in icons
        options.append(option)
    seen = {option["token"] for option in options}
    if not isinstance(status_effects, list):
        return options
    additions: list[dict[str, Any]] = []
    for raw in status_effects:
        if not isinstance(raw, dict):
            continue
        effect_id = raw.get("id")
        name = raw.get("name")
        if not isinstance(effect_id, int) or isinstance(effect_id, bool) or effect_id <= 0:
            continue
        if not isinstance(name, str) or not name or str(effect_id) in seen:
            continue
        preferred_icon = RUNTIME_EFFECT_ICONS.get(name, name)
        icon = preferred_icon if preferred_icon in icons else "Status_Effect_Temp"
        group = (
            "减益" if name in RUNTIME_DEBUFF_EFFECTS
            else "增益" if name in RUNTIME_BUFF_EFFECTS
            else "特殊"
        )
        additions.append({
            "token": str(effect_id),
            "icon": icon,
            "label": RUNTIME_EFFECT_LABELS.get(name, _readable_effect_name(name)),
            "labelEn": RUNTIME_EFFECT_LABELS_EN.get(name, _readable_effect_name(name)),
            "group": group,
            "nativeName": name,
            "iconReady": icon in icons,
        })
        seen.add(str(effect_id))
    additions.sort(key=lambda option: (option["group"], option["label"], int(option["token"])))
    return options + additions

EFFECT_TOKEN_ALIASES = {
    "Fear1": "490", "Fear2": "491", "Invisible1": "480", "Invisible2": "481",
    "IncreaseAttack25": "120", "IncreaseAttack50": "121",
    "DecreaseAttack25": "130", "DecreaseAttack50": "131",
    "IncreaseDefence30": "140", "IncreaseDefence60": "141",
    "DecreaseDefence30": "150", "DecreaseDefence60": "151",
    "IncreaseSpeed15": "160", "IncreaseSpeed30": "161",
    "DecreaseSpeed15": "170", "DecreaseSpeed30": "171",
    "IncreaseAccuracy25": "220", "IncreaseAccuracy50": "221",
    "DecreaseAccuracy25": "230", "DecreaseAccuracy50": "231",
    "IncreaseCriticalChance15": "240", "IncreaseCriticalChance30": "241",
    "DecreaseCriticalChance15": "250", "DecreaseCriticalChance30": "251",
    "IncreaseCriticalDamage15": "260", "IncreaseCriticalDamage30": "261",
    "DecreaseCriticalDamage15p": "270", "DecreaseCriticalDamage25p": "271",
    "ContinuousDamage5p": "80", "ContinuousDamage025p": "81",
    "ContinuousHeal075p": "90", "ContinuousHeal15p": "91",
    "IncreaseDamageTaken25": "350", "IncreaseDamageTaken15": "351",
    "IncreasePoisoning25": "500", "IncreasePoisoning50": "501",
    "ReduceDamageTaken15": "510", "ReduceDamageTaken25": "511",
    "IncreaseResistance25": "710", "IncreaseResistance50": "711",
    "DecreaseResistance25": "720", "DecreaseResistance50": "721",
    "Counterattack": "50", "SimpleStoneSkin": "620", "Burn": "470",
    "FireMark": "740", "DuelTargetMark": "910", "DuelProducerMark": "920",
    "NecrosisSource": "930", "Necrosis": "940",
    # Earlier GUI versions saved these friendly aliases without a strength.
    "IncreaseAttack": "StatusIncreaseAttack",
    "IncreaseDefense": "StatusIncreaseDefence",
    "IncreaseDefence": "StatusIncreaseDefence",
    "IncreaseSpeed": "StatusIncreaseSpeed",
    "IncreaseAccuracy": "StatusIncreaseAccuracy",
    "IncreaseResistance": "StatusIncreaseResistance",
    "IncreaseCriticalChance": "StatusIncreaseCriticalChance",
    "IncreaseCriticalDamage": "StatusIncreaseCriticalDamage",
    "DecreaseAttack": "StatusReduceAttack",
    "DecreaseDefense": "StatusReduceDefence",
    "DecreaseDefence": "StatusReduceDefence",
    "DecreaseSpeed": "StatusReduceSpeed",
    "DecreaseAccuracy": "StatusReduceAccuracy",
    "DecreaseResistance": "StatusReduceResistance",
    "DecreaseCriticalChance": "StatusReduceCriticalChance",
    "DecreaseCriticalDamage": "StatusReduceCriticalDamage",
}

COMPAT_EFFECT_LABELS = {
    "Fear": "恐惧（旧策略：未区分恐惧类型）",
    "Invisible": "隐身（旧策略：未区分类型）",
    "StatusIncreaseAttack": "增加攻击（旧策略：未区分强度）",
    "StatusIncreaseDefence": "增加防御（旧策略：未区分强度）",
    "StatusIncreaseSpeed": "增加速度（旧策略：未区分强度）",
    "StatusIncreaseAccuracy": "增加精准（旧策略：未区分强度）",
    "StatusIncreaseResistance": "增加抗性（旧策略：未区分强度）",
    "StatusIncreaseCriticalChance": "增加暴击率（旧策略：未区分强度）",
    "StatusIncreaseCriticalDamage": "增加暴击伤害（旧策略：未区分强度）",
    "StatusReduceAttack": "降低攻击（旧策略：未区分强度）",
    "StatusReduceDefence": "降低防御（旧策略：未区分强度）",
    "StatusReduceSpeed": "降低速度（旧策略：未区分强度）",
    "StatusReduceAccuracy": "降低精准（旧策略：未区分强度）",
    "StatusReduceResistance": "降低抗性（旧策略：未区分强度）",
    "StatusReduceCriticalChance": "降低暴击率（旧策略：未区分强度）",
    "StatusReduceCriticalDamage": "降低暴击伤害（旧策略：未区分强度）",
    "IncreaseDamageTaken": "虚弱（旧策略：未区分强度）",
    "ContinuousDamage": "中毒（旧策略：未区分强度）",
    "ContinuousHeal": "持续治疗（旧策略：未区分强度）",
    "IncreasePoisoning": "中毒敏感（旧策略：未区分强度）",
    "ReduceDamageTaken": "减少承受伤害（旧策略：未区分强度）",
    "ShareDamage": "分担伤害（旧策略：未区分强度）",
    "ReflectDamage": "反射伤害（旧策略：未区分强度）",
    "Shield": "护盾（旧策略：按效果种类匹配）",
    "BlockDamage": "伤害免疫（旧策略：按效果种类匹配）",
    "BlockDebuff": "封锁减益（旧策略：按效果种类匹配）",
    "BlockBuffs": "封锁增益（旧策略：按效果种类匹配）",
    "BlockActiveSkills": "封锁主动技能（旧策略：按效果种类匹配）",
    "StatusCounterattack": "反击（旧策略：按效果种类匹配）",
    "Unkillable": "不死（旧策略：按效果种类匹配）",
    "ReviveOnDeath": "死亡后复活（旧策略：按效果种类匹配）",
    "LifeDrainOnDamage": "吸血（旧策略：按效果种类匹配）",
    "StoneSkin": "石肤（旧策略：按效果种类匹配）",
    "MirrorDamage": "伤害转移（旧策略：按效果种类匹配）",
    "Stun": "眩晕（旧策略：按效果种类匹配）",
    "Freeze": "冰冻（旧策略：按效果种类匹配）",
    "Sleep": "睡眠（旧策略：按效果种类匹配）",
    "Provoke": "挑衅（旧策略：按效果种类匹配）",
    "Burn": "生命值燃烧（旧策略：按效果种类匹配）",
    "Polymorph": "变羊（旧策略：按效果种类匹配）",
}


def canonical_effect_token(token: Any) -> str:
    text = str(token or "").strip()
    if text in EFFECT_BY_TOKEN:
        return text
    if text.isdigit():
        return text
    if text in EFFECT_TOKEN_ALIASES:
        return EFFECT_TOKEN_ALIASES[text]
    return text

# Concrete status type ID to its native Raid icon.  Unlike effectKind, these IDs
# preserve weak/strong variants and therefore are also safe for strategy choices.
EFFECT_TYPE_ICONS: dict[int, str] = {
    10: "Stun", 20: "Freeze", 30: "Sleep", 40: "Provoke",
    50: "StatusCounterattack", 60: "BlockDamage",
    70: "BlockHeal", 71: "BlockHeal2",
    80: "ContinuousDamage", 81: "ContinuousDamage2",
    90: "ContinuousHeal", 91: "ContinuousHeal2",
    100: "BlockDebuff", 110: "BlockBuffs",
    120: "StatusIncreaseAttack", 121: "StatusIncreaseAttack2",
    130: "StatusReduceAttack", 131: "StatusReduceAttack2",
    140: "StatusIncreaseDefence", 141: "StatusIncreaseDefence2",
    150: "StatusReduceDefence", 151: "StatusReduceDefence2",
    160: "StatusIncreaseSpeed", 161: "StatusIncreaseSpeed2",
    170: "StatusReduceSpeed", 171: "StatusReduceSpeed2",
    220: "StatusIncreaseAccuracy", 221: "StatusIncreaseAccuracy2",
    230: "StatusReduceAccuracy", 231: "StatusReduceAccuracy2",
    240: "StatusIncreaseCriticalChance", 241: "StatusIncreaseCriticalChance2",
    250: "StatusReduceCriticalChance", 251: "StatusReduceCriticalChance2",
    260: "StatusIncreaseCriticalDamage", 261: "StatusIncreaseCriticalDamage2",
    270: "StatusReduceCriticalDamage", 271: "StatusReduceCriticalDamage2",
    280: "Shield", 290: "BlockActiveSkills", 300: "ReviveOnDeath",
    310: "ShareDamage", 311: "ShareDamage2", 320: "Unkillable",
    # RAID numbers the strong 25% variant before the weak 15% variant here,
    # while the native sprite suffix follows visual strength (2 = strong).
    350: "IncreaseDamageTaken2", 351: "IncreaseDamageTaken",
    360: "BlockRevive", 370: "Shield2",
    410: "ReflectDamage", 411: "ReflectDamage2", 460: "LifeDrainOnDamage",
    470: "AoEContinuousDamage", 480: "Invisible", 481: "Invisible2", 490: "Fear",
    491: "Fear2", 500: "IncreasePoisoning", 501: "IncreasePoisoning2",
    510: "ReduceDamageTaken", 511: "ReduceDamageTaken2", 620: "StoneSkin",
    640: "MirrorDamage", 710: "StatusIncreaseResistance",
    711: "StatusIncreaseResistance2", 720: "StatusReduceResistance",
    721: "StatusReduceResistance2", 740: "FireMark", 770: "Polymorph",
    840: "Negator", 860: "HuntersMark", 870: "Inspiration",
    910: "Duel", 920: "Duel", 930: "Necrosis", 940: "Necrosis",
}


def effect_label(token: Any) -> str:
    text = canonical_effect_token(token)
    if not text:
        return ui_text("effect.unselected")
    option = EFFECT_BY_TOKEN.get(text)
    if option:
        return option["label"]
    compatibility_label = COMPAT_EFFECT_LABELS.get(text)
    if compatibility_label:
        return compatibility_label
    if text.isdigit():
        icon = EFFECT_TYPE_ICONS.get(int(text))
        for candidate in EFFECT_OPTIONS:
            if candidate["icon"] == icon:
                return candidate["label"]
    return ui_text("effect.customSaved")


@lru_cache(maxsize=1)
def _skill_capabilities() -> dict[int, list[dict[str, Any]]]:
    path = RESOURCE_ROOT / "data" / "chimera-skill-capabilities.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    result: dict[int, list[dict[str, Any]]] = {}
    for raw_key, capabilities in payload.get("skills", {}).items():
        if not str(raw_key).isdigit() or not isinstance(capabilities, list):
            continue
        result[int(raw_key)] = [
            dict(capability)
            for capability in capabilities
            if isinstance(capability, dict)
        ]
    return result


def skill_effect_details(skill_type_id: Any) -> list[dict[str, Any]]:
    """Return learned effects for details; these are never used as skill art."""
    try:
        type_id = int(skill_type_id)
    except (TypeError, ValueError):
        return []
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for capability in _skill_capabilities().get(type_id, []):
        effect_id = capability.get("effectTypeId")
        token = str(effect_id if isinstance(effect_id, int) else capability.get("effectKind") or "")
        scope = str(capability.get("targetScope") or "unknown")
        key = (scope, token)
        if key in seen:
            continue
        seen.add(key)
        turns = capability.get("lifetime")
        result.append(
            {
                "token": token,
                "label": effect_label(token),
                "scope": scope,
                "turns": turns if isinstance(turns, int) and turns > 0 else None,
            }
        )
    return result


def skill_effect_summary(skill_type_id: Any, *, limit: int = 5) -> str:
    details = skill_effect_details(skill_type_id)
    if not details:
        return ui_text("effectSummary.none")
    values = [
        ui_text("effectSummary.item", scope=ui_text(f"effectSummary.scope.{item['scope'] if item['scope'] in ('boss', 'ally', 'self') else 'target'}"),
                effect=effect_name_text(item["token"]), turns=item.get("turns") or 0)
        for item in details[:limit]
    ]
    if len(details) > limit:
        values.append(ui_text("effectSummary.more", count=len(details) - limit))
    return ui_text("forecast.separator").join(values)


def effect_name_text(token: Any) -> str:
    """An effect's name as a message (effect.<type id>) when the catalog has it, else its Chinese label."""
    key = f"effect.{canonical_effect_token(token)}"
    return ui_text(key) if key in catalog("en") else effect_label(token)


def _asset_cache_path(source: str, kind: str, identity: Any) -> Path:
    digest = hashlib.sha256(source.encode("utf-8", errors="ignore")).hexdigest()[:16]
    safe_identity = _safe_name(str(identity or "unknown"))
    return ASSET_CACHE_DIR / f"{kind}-{safe_identity}-{digest}.png"


def cache_visual_asset(
    source: Any,
    kind: str,
    identity: Any,
    *,
    allow_network: bool = False,
) -> Path | None:
    """Cache a game-provided image once. Relative Unity addresses stay unresolved."""
    value = str(source or "").strip()
    if not value:
        return None
    local = Path(value)
    if local.is_file():
        return local
    if value.startswith("//"):
        value = "https:" + value
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        return None
    target = _asset_cache_path(value, kind, identity)
    if target.is_file() and target.stat().st_size > 0:
        return target
    if not allow_network:
        return None
    try:
        request = Request(value, headers={"User-Agent": "RaidChimeraTool/1.0"})
        with urlopen(request, timeout=6) as response:
            payload = response.read(8 * 1024 * 1024 + 1)
        if not payload or len(payload) > 8 * 1024 * 1024:
            return None
        ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import Image  # type: ignore

            with Image.open(io.BytesIO(payload)) as image:
                image.convert("RGBA").save(target, format="PNG", optimize=True)
        except (ImportError, OSError):
            if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                return None
            target.write_bytes(payload)
        return target
    except (OSError, ValueError):
        return None


def _read_game_asset_manifest() -> dict[str, Any]:
    global _GAME_ASSET_MANIFEST_MEMORY
    if _GAME_ASSET_MANIFEST_MEMORY is not None:
        return _GAME_ASSET_MANIFEST_MEMORY
    try:
        value = json.loads(GAME_ASSET_MANIFEST.read_text(encoding="utf-8"))
        if isinstance(value, dict) and value.get("version") == 1:
            _GAME_ASSET_MANIFEST_MEMORY = value
            return value
    except (OSError, ValueError, TypeError):
        pass
    _GAME_ASSET_MANIFEST_MEMORY = {
        "version": 1,
        "avatarSources": [],
        "avatars": {},
        "skillSources": {},
        "skills": {},
    }
    return _GAME_ASSET_MANIFEST_MEMORY


def _write_game_asset_manifest(manifest: dict[str, Any]) -> None:
    global _GAME_ASSET_MANIFEST_MEMORY
    ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = GAME_ASSET_MANIFEST.with_suffix(
        GAME_ASSET_MANIFEST.suffix + f".{os.getpid()}.tmp"
    )
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, GAME_ASSET_MANIFEST)
    _GAME_ASSET_MANIFEST_MEMORY = manifest


def _source_fingerprint(sources: list[Path]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for source in sources:
        try:
            stat = source.stat()
        except OSError:
            continue
        result.append(
            {
                "path": str(source),
                "size": stat.st_size,
                "mtimeNs": stat.st_mtime_ns,
            }
        )
    return result


def _hero_base_id(hero: Any, fallback: Any = None) -> int | None:
    if isinstance(hero, dict):
        source = str(hero.get("avatar") or hero.get("avatarUrl") or "")
        # "HeroAvatars/8250"; a few carry a suffix ("1770_temp", "1190temp", "6480_avatar").
        match = re.search(r"(?:^|/)HeroAvatars/(\d+)\D*$", source, re.IGNORECASE)
        if match:
            return int(match.group(1))
    try:
        value = int(fallback)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _valid_manifest_paths(values: Any) -> dict[str, Path]:
    if not isinstance(values, dict):
        return {}
    return {
        str(key): ASSET_CACHE_DIR / str(filename)
        for key, filename in values.items()
        if isinstance(filename, str)
        and (ASSET_CACHE_DIR / filename).is_file()
        and (ASSET_CACHE_DIR / filename).stat().st_size > 0
    }


def _avatar_bundle_sources() -> list[Path]:
    resource_dir = game_resource_directory()
    sources = [
        path
        for directory in resource_dir.glob("HeroAvatars*")
        if directory.is_dir()
        for path in directory.rglob("__data")
        if path.is_file()
    ] if resource_dir is not None and resource_dir.is_dir() else []
    # Starter and early heroes' portraits ship with the build (HeroAvatarsLocal, HeroAvatarsLocal_2).
    build = game_build_directory()
    shipped = build / "Raid_Data" / "StreamingAssets" / "AssetBundles" if build is not None else None
    if shipped is not None and shipped.is_dir():
        sources.extend(path for directory in shipped.glob("HeroAvatarsLocal*") if directory.is_dir()
                       for path in directory.rglob("*.unity3d") if path.is_file())
    # Older bundles are read first, so a newer sprite with the same ID wins.
    return sorted(sources, key=lambda value: (value.stat().st_mtime_ns, str(value)))


def game_avatar_cache_revision() -> int:
    """A cheap signal for clients to retry portraits that previously failed."""
    return _GAME_AVATAR_CACHE_REVISION


def _schedule_avatar_retry() -> None:
    """Called under the asset lock; only one background retry worker runs."""
    global _GAME_AVATAR_RETRY_ACTIVE
    if _GAME_AVATAR_RETRY_ACTIVE or _GAME_AVATAR_CANCELLED():
        return
    _GAME_AVATAR_RETRY_ACTIVE = True

    def work() -> None:
        global _GAME_AVATAR_RETRY_ACTIVE
        try:
            while True:
                time.sleep(AVATAR_SOURCE_RECHECK_SECONDS)
                with _GAME_ASSET_LOCK:
                    if not _GAME_AVATAR_RETRY_NEEDED or _GAME_AVATAR_CANCELLED():
                        return
                try:
                    ensure_game_avatar_cache()
                except Exception:
                    # Optional art must not terminate startup or this recovery
                    # path when a bundle is being downloaded/replaced.
                    continue
        finally:
            with _GAME_ASSET_LOCK:
                _GAME_AVATAR_RETRY_ACTIVE = False
                if _GAME_AVATAR_RETRY_NEEDED and not _GAME_AVATAR_CANCELLED():
                    _schedule_avatar_retry()

    threading.Thread(target=work, name="avatar-cache-retry", daemon=True).start()


def _save_avatar_image(sprite: Any, destination: Path) -> bool:
    """Publish a complete PNG only when its bytes have actually changed."""
    payload = io.BytesIO()
    sprite.image.save(payload, format="PNG")
    data = payload.getvalue()
    try:
        if destination.read_bytes() == data:
            return False
    except FileNotFoundError:
        pass
    temporary = destination.with_suffix(destination.suffix + f".{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, destination)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return True


def ensure_game_avatar_cache() -> dict[str, Path]:
    """Reuse portraits; discover late resources with a bounded background retry."""
    global _GAME_AVATAR_CACHE_CHECKED, _GAME_AVATAR_PATHS_MEMORY
    global _GAME_AVATAR_NEXT_CHECK, _GAME_AVATAR_RETRY_NEEDED, _GAME_AVATAR_CACHE_REVISION
    with _GAME_ASSET_LOCK:
        now = time.monotonic()
        if _GAME_AVATAR_CANCELLED() or (_GAME_AVATAR_CACHE_CHECKED and now < _GAME_AVATAR_NEXT_CHECK):
            return dict(_GAME_AVATAR_PATHS_MEMORY)
        _GAME_AVATAR_CACHE_CHECKED = True
        _GAME_AVATAR_NEXT_CHECK = now + AVATAR_SOURCE_RECHECK_SECONDS
        manifest = _read_game_asset_manifest()
        cached = _valid_manifest_paths(manifest.get("avatars"))
        if cached != _GAME_AVATAR_PATHS_MEMORY:
            _GAME_AVATAR_PATHS_MEMORY = cached
            _GAME_AVATAR_CACHE_REVISION += 1
        try:
            sources = _avatar_bundle_sources()
        except OSError:
            _GAME_AVATAR_RETRY_NEEDED = True
            _schedule_avatar_retry()
            return dict(_GAME_AVATAR_PATHS_MEMORY)
        fingerprint = _source_fingerprint(sources)
        avatar_entries = manifest.get("avatars")
        avatar_count = len(avatar_entries) if isinstance(avatar_entries, dict) else 0
        if (
            fingerprint
            and manifest.get("avatarExtractorVersion") == AVATAR_EXTRACTION
            and manifest.get("avatarSources") == fingerprint
            and len(cached) == avatar_count
        ):
            _GAME_AVATAR_MISSING_IDS.difference_update(cached)
            _GAME_AVATAR_RETRY_NEEDED = bool(_GAME_AVATAR_MISSING_IDS)
            if _GAME_AVATAR_RETRY_NEEDED:
                _schedule_avatar_retry()
            return dict(cached)
        _GAME_AVATAR_RETRY_NEEDED = True
        if not sources:
            _schedule_avatar_retry()
            return dict(cached)
        try:
            import UnityPy  # type: ignore
        except ImportError:
            _GAME_AVATAR_NEXT_CHECK = now + AVATAR_DECODE_RETRY_SECONDS
            _schedule_avatar_retry()
            return dict(cached)

        ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        avatars = {key: manifest["avatars"][key] for key in cached}
        previous_plain = manifest.get("avatarPlainIds")
        plain = {value for value in previous_plain if isinstance(value, str)} if isinstance(previous_plain, list) else set(cached)
        suffixed: dict[str, tuple[str, Any]] = {}
        completed: set[str] = set()
        incomplete_suffixes: set[str] = set()
        failed = False
        changed = False
        by_path = {item["path"]: item for item in fingerprint}
        # A bad bundle must not invalidate all the healthy ones. Keep each
        # successful fingerprint, including when another source is incomplete.
        previous_sources = manifest.get("avatarSources")
        successful = {
            item["path"]: item for item in previous_sources
            if isinstance(item, dict) and isinstance(item.get("path"), str)
            and by_path.get(item["path"]) == item
        } if isinstance(previous_sources, list) and manifest.get("avatarExtractorVersion") == AVATAR_EXTRACTION and len(cached) == avatar_count else {}
        for source in sources:
            if _GAME_AVATAR_CANCELLED():
                failed = True
                break
            source_key = str(source)
            source_fingerprint = by_path.get(source_key)
            if source_fingerprint is not None and successful.get(source_key) == source_fingerprint:
                continue
            previous_failure = _GAME_AVATAR_FAILED_SOURCES.get(source_key)
            if previous_failure and previous_failure[0] == source_fingerprint and now < previous_failure[1]:
                failed = True
                continue
            try:
                environment = UnityPy.load(str(source))
                for obj in environment.objects:
                    if _GAME_AVATAR_CANCELLED():
                        failed = True
                        break
                    if obj.type.name != "Sprite":
                        continue
                    sprite = obj.read()
                    name = str(getattr(sprite, "m_Name", "") or "")
                    identity = re.fullmatch(r"(\d+)(?:-\d+)?", name)
                    if identity is None:
                        # A few heroes only have a suffixed portrait ("1510_skin", "1410_temp", "6480_avatar").
                        suffix = re.fullmatch(r"(\d{2,})_?[A-Za-z]+", name)
                        if suffix:
                            suffixed[suffix.group(1)] = (source_key, sprite)
                        continue
                    base_name = identity.group(1)
                    filename = f"native-hero-{base_name}.png"
                    changed = _save_avatar_image(sprite, ASSET_CACHE_DIR / filename) or changed
                    avatars[base_name] = filename
                    plain.add(base_name)
                if _GAME_AVATAR_CANCELLED():
                    failed = True
                    break
                completed.add(source_key)
                _GAME_AVATAR_FAILED_SOURCES.pop(source_key, None)
            except Exception as error:
                failed = True
                if source_fingerprint is not None:
                    _GAME_AVATAR_FAILED_SOURCES[source_key] = (source_fingerprint, now + AVATAR_DECODE_RETRY_SECONDS)
                _record_asset_extraction_error("avatar", source, error)
                continue
        for base_name, (source_key, sprite) in suffixed.items():
            if _GAME_AVATAR_CANCELLED():
                failed = True
                break
            if base_name in plain:
                continue
            try:
                filename = f"native-hero-{base_name}.png"
                changed = _save_avatar_image(sprite, ASSET_CACHE_DIR / filename) or changed
                avatars[base_name] = filename
            except Exception as error:
                failed = True
                incomplete_suffixes.add(source_key)
                if by_path.get(source_key) is not None:
                    _GAME_AVATAR_FAILED_SOURCES[source_key] = (by_path[source_key], now + AVATAR_DECODE_RETRY_SECONDS)
                _record_asset_extraction_error("avatar", Path(base_name), error)
        if not _GAME_AVATAR_CANCELLED():
            for source_key in completed - incomplete_suffixes:
                if by_path.get(source_key) is not None:
                    successful[source_key] = by_path[source_key]
        manifest["avatarExtractorVersion"] = AVATAR_EXTRACTION
        manifest["avatarSources"] = [item for item in fingerprint if successful.get(item["path"]) == item]
        manifest["avatarPlainIds"] = sorted(plain)
        manifest["avatars"] = avatars
        try:
            _write_game_asset_manifest(manifest)
        except OSError as error:
            failed = True
            _record_asset_extraction_error("avatar-manifest", GAME_ASSET_MANIFEST, error)
        previous_paths = _GAME_AVATAR_PATHS_MEMORY
        _GAME_AVATAR_PATHS_MEMORY = _valid_manifest_paths(avatars)
        _GAME_AVATAR_MISSING_IDS.difference_update(_GAME_AVATAR_PATHS_MEMORY)
        if changed or _GAME_AVATAR_PATHS_MEMORY != previous_paths:
            _GAME_AVATAR_CACHE_REVISION += 1
        _GAME_AVATAR_RETRY_NEEDED = failed or bool(_GAME_AVATAR_MISSING_IDS)
        if failed:
            _GAME_AVATAR_NEXT_CHECK = now + AVATAR_DECODE_RETRY_SECONDS
        if _GAME_AVATAR_RETRY_NEEDED:
            _schedule_avatar_retry()
        return dict(_GAME_AVATAR_PATHS_MEMORY)


def _version_tuple(name: str) -> tuple[int, ...]:
    match = re.search(r"_(\d+)\.(\d+)\.(\d+)$", name)
    return tuple(map(int, match.groups())) if match else ()


def _hero_skill_bundle_sources(base_id: int) -> list[Path]:
    """Locate only the hero prefab bundles that can contain this hero's sprites.

    Downloaded bundles are "<resources>/<name>_<version>/<hash>/__data"; starter
    heroes' bundles ship with the build as
    "<StreamingAssets>/AssetBundles/<name>/<version>/<n>/WindowsPlayer/<name>_<version>.unity3d"
    (Kael's icons are only there).
    """
    token = re.compile(rf"(?:id|_){base_id}(?:_|$)", re.IGNORECASE)

    def wanted(name: str) -> bool:
        # "1032_Order_10270"; some carry a letter ("0245a_BloodMage_1510", "0081b_coldheart_id40").
        return (re.match(r"^\d+[a-z]?_", name) is not None and token.search(name) is not None
                and re.search(r"_(?:LOD|Res|Boss)(?:_|$)", name, re.IGNORECASE) is None)

    # Keep the newest version of every logical prefab/form bundle.
    newest: dict[str, tuple[tuple[int, ...], Path]] = {}

    def offer(logical: str, version: tuple[int, ...], source: Path) -> None:
        if logical not in newest or version > newest[logical][0]:
            newest[logical] = (version, source)

    resource_dir = game_resource_directory()
    if resource_dir is not None and resource_dir.is_dir():
        for directory in resource_dir.iterdir():
            logical = re.sub(r"_\d+\.\d+\.\d+$", "", directory.name)
            if directory.is_dir() and wanted(logical):
                for path in directory.rglob("__data"):
                    if path.is_file():
                        offer(logical, _version_tuple(directory.name), path)
    build = game_build_directory()
    shipped = build / "Raid_Data" / "StreamingAssets" / "AssetBundles" if build is not None else None
    if shipped is not None and shipped.is_dir():
        for directory in shipped.iterdir():
            if directory.is_dir() and wanted(directory.name):
                for path in directory.rglob("*.unity3d"):
                    if path.is_file():
                        offer(directory.name, _version_tuple(path.stem), path)
    return sorted((source for _, source in newest.values()), key=str)


def _shared_icon_sources(icon_names: set[str]) -> list[Path]:
    """Bundles holding icons a hero's bundle refers to, by icon name ("21030_s1" -> 21030's bundles).

    That is another hero's bundle (shared art) or, for newer heroes, its own
    SkillIcons_<id> bundle; older SkillIcons folders are empty and skipped.
    """
    resource_dir = game_resource_directory()
    owners = {int(match.group(1)) for name in icon_names if (match := re.match(r"^(\d+)_", name))}
    if not owners or resource_dir is None or not resource_dir.is_dir():
        return []
    newest: dict[str, Path] = {}
    for directory in resource_dir.iterdir():
        name = directory.name
        if (not directory.is_dir() or re.search(r"_(?:LOD|Res|Boss)_", name, re.IGNORECASE)
                or not any(re.search(rf"(?:^|id|_){owner}(?:_|$)", name, re.IGNORECASE) for owner in owners)):
            continue
        source = next((path for path in directory.rglob("__data") if path.is_file()), None)
        if source is None:
            continue
        logical = re.sub(r"_\d+\.\d+\.\d+$", "", name)
        previous = newest.get(logical)
        if previous is None or _version_tuple(name) > _version_tuple(previous.parents[1].name):
            newest[logical] = source
    return sorted(newest.values(), key=str)


_NORMAL_SKILL_SPRITE = re.compile(r"^(\d+)_s(\d+)$", re.IGNORECASE)
_FORM_SKILL_SPRITE = re.compile(r"^(\d+)_f(\d+)_s(\d+)$", re.IGNORECASE)


# Bumped when the skill id -> icon extraction changes, so cached heroes are read again.
SKILL_ID_EXTRACTION = 3
# Bumped when the portrait extraction changes (3: suffixed portraits such as "1510_skin").
AVATAR_EXTRACTION = 3


def _skill_id_paths(manifest: dict[str, Any], base_id: int) -> dict[int, Path]:
    entries = manifest.get("skillIds")
    by_hero = entries.get(str(base_id)) if isinstance(entries, dict) else None
    return {int(key): path for key, path in _valid_manifest_paths(by_hero).items() if str(key).isdigit()}


def ensure_game_skill_cache(base_id: int) -> dict[str, Path]:
    """Extract one hero's skill sprites, including both mythical forms.

    Each skill's icon comes from the hero bundle's VisualSkill records (skill
    type id -> sprite), which the game itself uses: sprite names vary by hero
    ("8250_f1_s1", "8460_form_1_s2", "1440_3") and their numbers follow neither
    the skill slot nor the type id. Sprites named in the two common patterns are
    also kept by form and slot, for skills without a record.
    """
    global _GAME_SKILL_PATHS_MEMORY
    with _GAME_ASSET_LOCK:
        if base_id in _GAME_SKILL_CACHE_CHECKED:
            return {
                key: path
                for key, path in _GAME_SKILL_PATHS_MEMORY.items()
                if key.startswith(f"{base_id}:")
            }
        manifest = _read_game_asset_manifest()
        sources = _hero_skill_bundle_sources(base_id)
        fingerprint = _source_fingerprint(sources)
        all_cached = _valid_manifest_paths(manifest.get("skills"))
        cached = {
            key: path for key, path in all_cached.items() if key.startswith(f"{base_id}:")
        }
        cached_ids = _skill_id_paths(manifest, base_id)
        skill_sources = manifest.get("skillSources")
        if not isinstance(skill_sources, dict):
            skill_sources = {}
        id_sources = manifest.get("skillIdSources")
        if not isinstance(id_sources, dict):
            id_sources = {}
        skill_entries = manifest.get("skills")
        expected_count = (
            sum(1 for key in skill_entries if str(key).startswith(f"{base_id}:"))
            if isinstance(skill_entries, dict)
            else 0
        )
        if (
            fingerprint
            and skill_sources.get(str(base_id)) == fingerprint
            and id_sources.get(str(base_id)) == {"version": SKILL_ID_EXTRACTION, "sources": fingerprint}
            and (cached or cached_ids)
            and len(cached) == expected_count
        ):
            _GAME_SKILL_PATHS_MEMORY.update(cached)
            _GAME_SKILL_ID_PATHS_MEMORY.update(cached_ids)
            _GAME_SKILL_CACHE_CHECKED.add(base_id)
            return cached
        if not sources:
            _GAME_SKILL_PATHS_MEMORY.update(cached)
            _GAME_SKILL_ID_PATHS_MEMORY.update(cached_ids)
            _GAME_SKILL_CACHE_CHECKED.add(base_id)
            return cached
        try:
            import UnityPy  # type: ignore
        except ImportError:
            return cached

        ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        skills = dict(manifest.get("skills", {})) if isinstance(manifest.get("skills"), dict) else {}
        skill_ids: dict[str, str] = {}
        external: dict[int, str] = {}
        for source in sources:
            try:
                environment = UnityPy.load(str(source))
                sprites: dict[int, Any] = {}
                records: list[tuple[int, int]] = []
                for obj in environment.objects:
                    if obj.type.name == "Sprite":
                        sprites[obj.path_id] = obj
                    elif obj.type.name == "MonoBehaviour":
                        try:
                            visual = obj.read_typetree().get("VisualSkill")
                        except Exception:
                            continue
                        reference = visual.get("SkillSprite") if isinstance(visual, dict) else None
                        if not (isinstance(reference, dict) and isinstance(visual.get("SkillId"), int) and visual["SkillId"] > 0):
                            continue
                        if reference.get("m_FileID") == 0:
                            records.append((visual["SkillId"], reference.get("m_PathID")))
                        else:
                            # The sprite lives in another bundle (shared art): find it by its icon name.
                            icon_name = str(visual.get("SkillIcon") or "").rsplit("/", 1)[-1]
                            if icon_name:
                                external[visual["SkillId"]] = icon_name
                saved: dict[int, str] = {}
                for path_id, obj in sprites.items():
                    sprite = obj.read()
                    name = str(getattr(sprite, "m_Name", "") or "")
                    form_match = _FORM_SKILL_SPRITE.fullmatch(name)
                    normal_match = _NORMAL_SKILL_SPRITE.fullmatch(name)
                    if form_match and int(form_match.group(1)) == base_id:
                        form, slot = int(form_match.group(2)), int(form_match.group(3))
                        filename = f"native-skill-{base_id}-f{form}-s{slot}.png"
                        skills[f"{base_id}:{form}:{slot}"] = filename
                    elif normal_match and int(normal_match.group(1)) == base_id:
                        slot = int(normal_match.group(2))
                        filename = f"native-skill-{base_id}-f0-s{slot}.png"
                        skills[f"{base_id}:0:{slot}"] = filename
                    elif any(reference == path_id for _, reference in records):
                        filename = f"native-skill-{base_id}-{_safe_name(name or str(path_id))}.png"
                    else:
                        continue
                    sprite.image.save(ASSET_CACHE_DIR / filename)
                    saved[path_id] = filename
                for skill_id, reference in records:
                    if reference in saved:
                        skill_ids[str(skill_id)] = saved[reference]
            except Exception as error:
                _record_asset_extraction_error("skill", source, error)
                continue
        wanted = {skill_id: name for skill_id, name in external.items() if str(skill_id) not in skill_ids}
        for source in _shared_icon_sources(set(wanted.values())):
            try:
                environment = UnityPy.load(str(source))
                found: dict[str, str] = {}
                for obj in environment.objects:
                    if obj.type.name != "Sprite":
                        continue
                    sprite = obj.read()
                    name = str(getattr(sprite, "m_Name", "") or "")
                    if name in wanted.values() and name not in found:
                        filename = f"native-skill-{base_id}-{_safe_name(name)}.png"
                        sprite.image.save(ASSET_CACHE_DIR / filename)
                        found[name] = filename
                for skill_id, name in list(wanted.items()):
                    if name in found:
                        skill_ids[str(skill_id)] = found[name]
                        del wanted[skill_id]
            except Exception as error:
                _record_asset_extraction_error("skill", source, error)
        skill_sources[str(base_id)] = fingerprint
        id_sources[str(base_id)] = {"version": SKILL_ID_EXTRACTION, "sources": fingerprint}
        all_ids = manifest.get("skillIds") if isinstance(manifest.get("skillIds"), dict) else {}
        all_ids[str(base_id)] = skill_ids
        manifest["skillSources"] = skill_sources
        manifest["skillIdSources"] = id_sources
        manifest["skills"] = skills
        manifest["skillIds"] = all_ids
        _write_game_asset_manifest(manifest)
        resolved = {
            key: path
            for key, path in _valid_manifest_paths(skills).items()
            if key.startswith(f"{base_id}:")
        }
        _GAME_SKILL_PATHS_MEMORY.update(resolved)
        _GAME_SKILL_ID_PATHS_MEMORY.update(_skill_id_paths(manifest, base_id))
        _GAME_SKILL_CACHE_CHECKED.add(base_id)
        return resolved


def game_skill_icon(base_id: int, skill_type_id: Any) -> Path | None:
    """The icon the game shows for one skill type id of a hero (its VisualSkill record)."""
    if not isinstance(skill_type_id, int) or isinstance(skill_type_id, bool):
        return None
    ensure_game_skill_cache(base_id)
    return _GAME_SKILL_ID_PATHS_MEMORY.get(skill_type_id)


def _latest_resource_bundle_source(prefix: str) -> Path | None:
    """Return the newest downloaded game-resource bundle for one UI family."""
    resource_dir = game_resource_directory()
    if resource_dir is None or not resource_dir.is_dir():
        return None
    directories = [
        directory
        for directory in resource_dir.glob(f"{prefix}_*")
        if directory.is_dir() and _version_tuple(directory.name)
    ]
    if not directories:
        return None
    latest = max(directories, key=lambda directory: _version_tuple(directory.name))
    return next((path for path in latest.rglob("__data") if path.is_file()), None)


def ensure_game_reward_cache() -> dict[str, Path]:
    """Extract the small set of native icons used by Chimera trial rewards."""
    global _GAME_REWARD_CACHE_CHECKED, _GAME_REWARD_PATHS_MEMORY
    with _GAME_ASSET_LOCK:
        if _GAME_REWARD_CACHE_CHECKED:
            return dict(_GAME_REWARD_PATHS_MEMORY)
        manifest = _read_game_asset_manifest()
        source = _latest_resource_bundle_source("Relics")
        sources = [source] if source is not None else []
        fingerprint = _source_fingerprint(sources)
        cached = _valid_manifest_paths(manifest.get("rewardSprites"))
        entries = manifest.get("rewardSprites")
        entry_count = len(entries) if isinstance(entries, dict) else 0
        if (
            fingerprint
            and manifest.get("rewardSources") == fingerprint
            and cached
            and len(cached) == entry_count
        ):
            _GAME_REWARD_PATHS_MEMORY = cached
            _GAME_REWARD_CACHE_CHECKED = True
            return cached
        if not sources:
            _GAME_REWARD_PATHS_MEMORY = cached
            _GAME_REWARD_CACHE_CHECKED = True
            return cached
        try:
            import UnityPy  # type: ignore
        except ImportError:
            return cached

        wanted = {
            "RelicCraftMaterial_Chimera",
            "Relics_Stones",
            "Relics_Stones_Chest",
            "Chimera",
        }
        ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        reward_sprites = (
            dict(entries) if isinstance(entries, dict) else {}
        )
        try:
            environment = UnityPy.load(str(source))
            for obj in environment.objects:
                if obj.type.name != "Sprite":
                    continue
                sprite = obj.read()
                name = str(getattr(sprite, "m_Name", "") or "")
                if name not in wanted or name in reward_sprites:
                    continue
                filename = f"native-reward-{_safe_name(name)}.png"
                sprite.image.save(ASSET_CACHE_DIR / filename)
                reward_sprites[name] = filename
        except Exception as error:
            _record_asset_extraction_error("reward", source, error)
        manifest["rewardSources"] = fingerprint
        manifest["rewardSprites"] = reward_sprites
        _write_game_asset_manifest(manifest)
        _GAME_REWARD_PATHS_MEMORY = _valid_manifest_paths(reward_sprites)
        _GAME_REWARD_CACHE_CHECKED = True
        return dict(_GAME_REWARD_PATHS_MEMORY)


def game_reward_asset(identity: str) -> Path | None:
    """Resolve a UI reward identity to a cached native game sprite."""
    if identity.startswith("resource-410"):
        sprite_name = "RelicCraftMaterial_Chimera"
    elif identity == "relic-stones":
        sprite_name = "Relics_Stones"
    elif identity.startswith("bmi-1900"):
        sprite_name = "Relics_Stones_Chest"
    else:
        sprite_name = "Chimera"
    return ensure_game_reward_cache().get(sprite_name)


def game_hero_asset(hero_id: Any, hero: Any) -> Path | None:
    global _GAME_AVATAR_RETRY_NEEDED
    base_id = _hero_base_id(hero, hero_id)
    if base_id is None:
        return None
    # This dictionary is replaced as a whole after a scan; known portraits
    # must stay readable while another thread is decoding a large new bundle.
    path = _GAME_AVATAR_PATHS_MEMORY.get(str(base_id))
    if path is not None and path.is_file():
        return path
    path = ensure_game_avatar_cache().get(str(base_id))
    if path is None:
        # A successful scan may contain only the portraits shipped with the
        # build. Keep watching for the requested downloaded portrait even if
        # the browser stops retrying its failed image request.
        with _GAME_ASSET_LOCK:
            _GAME_AVATAR_MISSING_IDS.add(str(base_id))
            _GAME_AVATAR_RETRY_NEEDED = True
            _schedule_avatar_retry()
    return path


def game_skill_asset(hero_id: Any, hero: Any, skill: Any) -> Path | None:
    if not isinstance(skill, dict):
        return None
    base_id = _hero_base_id(hero, hero_id)
    if base_id is None:
        return None
    by_id = game_skill_icon(base_id, skill.get("typeId"))
    if by_id is not None:
        return by_id
    try:
        slot = int(skill.get("slot"))
    except (TypeError, ValueError):
        return None
    try:
        form = int(skill.get("formIndex", 0)) + 1
    except (TypeError, ValueError):
        form = 1
    cached = ensure_game_skill_cache(base_id)
    # Mythical bundles use f1/f2. Ordinary heroes omit the form marker.
    return cached.get(f"{base_id}:{form}:{slot}") or cached.get(f"{base_id}:0:{slot}") or shared_passive_icon(base_id)


_SHARED_PASSIVE_BUNDLE = re.compile(r"^SkillIcons_(\d+)_(\d+)_Passive_(\d+\.\d+\.\d+)$")


def shared_passive_icon(base_id: int) -> Path | None:
    """A passive several heroes share, without a record of its own.

    The Assassin's Creed heroes (10240-10280) all have 102505, drawn from the
    bundle SkillIcons_10240_10280_Passive, whose name gives the heroes it serves.
    """
    resource_dir = game_resource_directory()
    if resource_dir is None or not resource_dir.is_dir():
        return None
    newest: dict[tuple[int, int], tuple[tuple[int, ...], Path]] = {}
    for directory in resource_dir.glob("SkillIcons_*_Passive_*"):
        match = _SHARED_PASSIVE_BUNDLE.match(directory.name)
        if not match or not int(match.group(1)) <= base_id <= int(match.group(2)):
            continue
        key = (int(match.group(1)), int(match.group(2)))
        version = _version_tuple(directory.name)
        if key not in newest or version > newest[key][0]:
            newest[key] = (version, directory)
    for (low, high), (_, directory) in sorted(newest.items()):
        target = ASSET_CACHE_DIR / f"native-skill-shared-{low}-{high}-{'.'.join(map(str, _version_tuple(directory.name)))}.png"
        with _GAME_ASSET_LOCK:
            if target.is_file() and target.stat().st_size > 0:
                return target
            source = next((path for path in directory.rglob("__data") if path.is_file()), None)
            if source is None:
                continue
            try:
                import UnityPy  # type: ignore

                sprites = [obj.read() for obj in UnityPy.load(str(source)).objects if obj.type.name == "Sprite"]
                if len(sprites) != 1:
                    continue
                ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                sprites[0].image.save(target)
                return target
            except Exception as error:
                _record_asset_extraction_error("skill", source, error)
    return None


def preload_game_visuals(
    catalog: dict[int, dict[str, Any]], hero_ids: Any = (), *, cancelled=lambda: False,
) -> dict[str, int]:
    """Warm native effect icons, portraits, rewards, and current-team skills."""
    global _GAME_AVATAR_CANCELLED
    _GAME_AVATAR_CANCELLED = cancelled
    effects = {} if cancelled() else ensure_icon_cache()
    avatars = {} if cancelled() else ensure_game_avatar_cache()
    rewards = {} if cancelled() else ensure_game_reward_cache()
    skill_count = 0
    visited: set[int] = set()
    for raw_id in hero_ids or ():
        if cancelled():
            break
        try:
            hero_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        hero = catalog.get(hero_id)
        if hero is None:
            hero = next(
                (
                    candidate
                    for candidate in catalog.values()
                    if isinstance(candidate, dict)
                    and hero_id in candidate.get("runtimeTypeIds", [])
                ),
                None,
            )
        base_id = _hero_base_id(hero, hero_id)
        if base_id is None or base_id in visited:
            continue
        visited.add(base_id)
        skill_count += len(ensure_game_skill_cache(base_id))
    return {
        "effects": len(effects),
        "avatars": len(avatars),
        "skills": skill_count,
        "heroes": len(visited),
        "rewards": len(rewards),
    }


def _latest_bundle(category: str) -> Path | None:
    game_build = game_build_directory()
    if game_build is None:
        return None
    base = game_build / "Raid_Data" / "StreamingAssets" / "AssetBundles" / category
    candidates = list(base.glob("*/*/WindowsPlayer/*.unity3d")) if base.is_dir() else []
    return max(candidates, key=lambda value: value.stat().st_mtime_ns, default=None)


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._") or "icon"


def _ensure_icon_cache_unlocked() -> dict[str, Path]:
    """Extract native UI sprites once. A source fingerprint prevents repeated writes."""
    sources = [value for value in (_latest_bundle("StatusEffectIcons"), _latest_bundle("Challenges")) if value]
    fingerprint = [
        {"path": str(value), "size": value.stat().st_size, "mtimeNs": value.stat().st_mtime_ns}
        for value in sources
    ]
    manifest_path = CACHE_DIR / "manifest.json"
    cached_icons: dict[str, Path] = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            cached_icons = {
                key: CACHE_DIR / filename
                for key, filename in manifest.get("icons", {}).items()
                if (CACHE_DIR / filename).is_file()
            }
            if manifest.get("sources") == fingerprint:
                return cached_icons
        except (OSError, ValueError, TypeError):
            pass
    if not sources:
        return {}
    try:
        import UnityPy  # type: ignore
    except ImportError:
        return cached_icons

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    icons: dict[str, str] = {}
    for source in sources:
        try:
            environment = UnityPy.load(str(source))
            for obj in environment.objects:
                if obj.type.name != "Sprite":
                    continue
                sprite = obj.read()
                name = str(getattr(sprite, "m_Name", "") or "")
                if not name or (source.parent.parent.parent.parent.name == "Challenges" and name != "alliance_chimera"):
                    continue
                filename = _safe_name(name) + ".png"
                sprite.image.save(CACHE_DIR / filename)
                icons[name] = filename
        except Exception as error:
            _record_asset_extraction_error("effect-icons", source, error)
            continue
    if not icons:
        return cached_icons
    manifest_path.write_text(
        json.dumps({"version": 1, "sources": fingerprint, "icons": icons}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {key: CACHE_DIR / filename for key, filename in icons.items()}


def ensure_icon_cache() -> dict[str, Path]:
    """Extract effect icons once, serializing concurrent startup/API requests."""
    with _ICON_CACHE_LOCK:
        return _ensure_icon_cache_unlocked()


# Team preview icons: artifact sets (the game's own icon name per set), blessings,
# masteries (by mastery id) and relics (by relic type id).
# Sprite families for the team preview; set and blessing sprites carry the
# names of the game's own icon URLs ("UI/Sets/Protection" -> "Protection").
TEAM_ICON_BUNDLES = {
    "market": "BmiIcons",
    "currency": "ResourceIcons",
    "material": "Relics",
    "forge": "ForgeResourceIcons",
    "soul": "DoubleAscendResourceIcons",
    "bonus": "Icons",
    "set": "ArtifactSets",
    "blessing": "BlessingIcon",
    "mastery": "MasteryIcons",
    "relic": "RelicIcons_1",
}
_NAMED_SPRITE_INDEX: dict[str, dict[str, Any]] = {}


def _latest_icon_bundle_source(prefix: str) -> Path | None:
    """The newest bundle of an icon family: downloaded resources or the build's own StreamingAssets."""
    candidates: list[tuple[tuple[int, ...], Path]] = []
    downloaded = _latest_resource_bundle_source(prefix)
    if downloaded is not None:
        candidates.append((_version_tuple(downloaded.parents[1].name), downloaded))
    build = game_build_directory()
    shipped = build / "Raid_Data" / "StreamingAssets" / "AssetBundles" / prefix if build is not None else None
    if shipped is not None and shipped.is_dir():
        for directory in shipped.iterdir():
            version = _version_tuple(f"_{directory.name}")
            bundle = next((path for path in directory.rglob(f"{prefix}_*.unity3d") if path.is_file()), None)
            if version and bundle is not None:
                candidates.append((version, bundle))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def _sprite_area(sprite: Any) -> float:
    rect = getattr(sprite, "m_Rect", None)
    try:
        return float(rect.width) * float(rect.height)
    except (AttributeError, TypeError, ValueError):
        return 0.0


def game_named_sprite(prefix: str, name: str) -> Path | None:
    """One native sprite by name from the newest bundle of an icon family, cached as PNG."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name or ""):
        return None
    source = _latest_icon_bundle_source(prefix)
    if source is None:
        return None
    version = _safe_name(source.stem if source.suffix == ".unity3d" else source.parent.name)
    target = ASSET_CACHE_DIR / f"native-{_safe_name(prefix)}-{version}-{_safe_name(name)}.png"
    if target.is_file():
        return target
    with _GAME_ASSET_LOCK:
        if target.is_file():
            return target
        index = _NAMED_SPRITE_INDEX.get(str(source))
        if index is None:
            try:
                import UnityPy  # type: ignore
                environment = UnityPy.load(str(source))
                index = {}
                for obj in environment.objects:
                    if obj.type.name == "Sprite":
                        sprite = obj.read()
                        name_key = str(getattr(sprite, "m_Name", "") or "")
                        # Some families hold a small and a large sprite of one name: keep the large one.
                        if name_key not in index or _sprite_area(sprite) > _sprite_area(index[name_key]):
                            index[name_key] = sprite
            except Exception as error:
                _record_asset_extraction_error(prefix, source, error)
                index = {}
            _NAMED_SPRITE_INDEX.clear()  # One bundle in memory at a time.
            _NAMED_SPRITE_INDEX[str(source)] = index
        sprite = index.get(name)
        if sprite is None:
            return None
        try:
            ASSET_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            sprite.image.save(target)
        except Exception as error:
            _record_asset_extraction_error(prefix, source, error)
            return None
        return target
