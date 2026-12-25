"""Resolve schedule rewards from the installed RAID texts, independent of the UI locale."""
from functools import lru_cache
from pathlib import Path
import re
import threading

from daily_quests import static_texts

_PREFIXES = ("l10n:bmi/name?,l10n:bmi/random-chest/,l10n:prize/,l10n:user-prize/,"
             "l10n:hero-type/name?,l10n:hero/rarity/,l10n:artifact/multiple-artifacts")
_LOCK = threading.Lock()
_CATEGORY = {
    "Artifacts": "artifact/multiple-artifacts#label", "artifactDrops": "artifact/multiple-artifacts#label",
    "HeroSouls": "user-prize/hero-soul#name", "HeroSkins": "user-prize/hero-skin#name",
    "Avatars": "user-prize/avatar#label", "Frames": "user-prize/avatar-frame#label",
    "Backgrounds": "user-prize/background#label",
}
_RESOURCE = {
    "Energy": "resource/energy", "Silver": "resource/silver", "Gem": "resource/gems",
    "Token": "resource/tokens", "Arena3x3Token": "resource/arena3x3-tokens",
    "Arena3X3ShopCurrency": "resource/arena3x3-shop_currency", "LiveArenaToken": "resource/live-arena-tokens",
    "Forge_Magisteel": "forge/material/ArenaMaterial", "Forge_Corehammer": "forge/material/EventMaterial",
    "MythicalDust": "mythical-dust", "LiveBossKeys": "resource/live-boss-keys",
}


@lru_cache(maxsize=3)
def _load(bundle: Path) -> dict[str, str]:
    # Bundle identity includes the static data hash. A failed read is never cached.
    texts = static_texts(bundle, _PREFIXES, 12)
    if not any(key.startswith("l10n:bmi/name?") and value for key, value in texts.items()):
        raise ValueError("missing item names")
    return texts


def _slug(value: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "-", value).lower()


def resolve(item: dict, texts: dict[str, str]) -> str:
    category, identifier, label = item["category"], item["id"], item["label"]

    def lookup(key: str) -> str:
        value = texts.get("l10n:" + key, "").strip()
        if not value or value.startswith("l10n:") or value in ("None", "<N/A>") or "{" in value:
            return ""
        return re.sub(r"<[^>]+>", "", value).strip()

    if category == "item":
        # Some individual chests have internal placeholders, even in a translated client.
        chest = re.fullmatch(r"RandomChest_([A-Za-z]+)\d+", label)
        if chest and (name := lookup(f"bmi/random-chest/{chest[1].lower()}#label")):
            return name
        name = lookup(f"bmi/name?id={identifier}#static")
        glyph = re.fullmatch(r"PowerUpItem\w+Grade([1-6])", label)
        return f"{glyph[1]}★ {name}" if glyph and name and "★" not in name else name
    if category in ("hero", "fragments", "fragmentChest"):
        base = identifier - identifier % 10 if 1 <= identifier % 10 <= 6 else identifier
        name = lookup(f"hero-type/name?id={identifier}#static") or lookup(f"hero-type/name?id={base}#static")
        if category != "hero":
            parts = lookup("user-prize/hero-parts#name")
            return f"{name} · {parts}" if name and parts else ""
        return name
    if category in _CATEGORY:
        return lookup(_CATEGORY[category])
    if category != "resource":
        return ""
    if label.startswith("Orb_"):
        return lookup(f"prize/essense/{label[4:]}#name")
    if label.startswith("DoubleAscend_"):
        return lookup(f"prize/resource/{_slug(label[13:])}#name")
    material = re.fullmatch(r"(RelicCraftMaterial_|Forge_)(\w+?)_?(Rare|Epic|Legendary|Leg|Mythical)", label)
    if material:
        group, kind, quality = material.groups()
        path = "relics/material-" + _slug(kind) if group == "RelicCraftMaterial_" else "forge/material/" + kind
        name = lookup(f"prize/{path}#name")
        rarity = lookup(f"hero/rarity/{'legendary' if quality == 'Leg' else quality.lower()}#label")
        return f"{name} · {rarity}" if name and rarity else ""
    return lookup(f"prize/{_RESOURCE[label]}#name") if label in _RESOURCE else ""


def apply(board: dict, pid: int) -> None:
    items = [item for event in board["events"] for row in event["milestones"] + event["positions"]
             for key in ("items", "special") for item in row.get(key, [])]
    if not items:
        return
    from chimera_simulation_service import engine_bundle
    with _LOCK:
        texts = _load(engine_bundle(pid))
    for item in items:
        if name := resolve(item, texts):
            item["gameName"] = name
