"""Current location for the header, using only observations already made by the tool."""
from __future__ import annotations

import threading
import time
from typing import Any

from ui_text import ui_text


# A dialog can leave its map, the battle menu and the village enabled behind it.
# The view list has no guaranteed stacking order.
AREAS = (
    ("hero.area.Arena3X3", ("Arena3x3Dialog", "Arena3x3BattleTab", "BattleFinishArena3x3Dialog",
                           "BattleFinishArena3x3RewardDialog", "HeroesSelectionArena3x3Dialog",
                           "QuickBattleFinishArena3X3Overlay")),
    ("hero.area.Arena", ("ArenaDialog", "HeroesSelectionArenaDialog", "BattleFinishArenaDialog",
                        "ArenaMap", "ArenaHUD")),
    ("hero.area.FoggyForest", ("FoggyForestMap", "FoggyForestHUD", "HeroesSelectionFoggyForestDialog",
                              "BattleFinishFoggyForestDialog", "FoggyForestRollHeroesOverlay",
                              "FoggyForestLevelUpOverlay", "FoggyForestLevelUpCardSelectionOverlay")),
    ("hero.area.CursedCity", ("CursedCityMap", "CursedCityHUD", "HeroesSelectionCursedCityDialog",
                             "BattleFinishCursedCityDialog")),
    ("hero.area.Fractions", ("FractionWarsMap", "FractionWarsHUD", "FractionWarsDialog",
                            "HeroesSelectionFractionWarsDialog", "BattleFinishFractionWarsDialog")),
    ("hero.area.DoomTower", ("DoomTowerMap", "DoomTowerHUD", "HeroesSelectionDoomTowerDialog",
                            "BattleFinishDoomTowerDialog")),
    ("hero.area.Dungeon", ("DungeonsMap", "DungeonsMapHUD", "DungeonsDialog", "BattleFinishDungeonDialog",
                          "BattleFinishDoubleAscendDungeonDialog")),
    ("hero.area.Story", ("Map", "MapHUD", "StorylineRegionDialog", "BattleFinishStorylineDialog")),
    ("hero.area.AllianceBoss", ("BattleFinishAllianceBossDialog",)),
    ("area.battle", ("BattleHUD",)),
    ("area.menu", ("BattleModeSelectionDialog",)),
    ("area.portal", ("PortalDialog", "PortalHeroInfoDialog")),
    ("area.market", ("Market",)),
    ("area.shop", ("ShopAggregatorDialog",)),
    ("area.tavern", ("HeroesDevelopmentDialog",)),
    ("area.forge", ("ForgeDialog",)),
    ("area.village", ("Village", "VillageHUD")),
)


class GameAreas:
    def __init__(self, max_age: float):
        self.max_age = max_age
        self.lock = threading.Lock()
        self.samples: dict[int, tuple[int, int, float, str]] = {}

    def observe(self, pid: int, instance: int, reply: dict[str, Any]) -> None:
        views = reply.get("views")
        tick = reply.get("observedAtTick")
        if not instance or not isinstance(tick, int) or not isinstance(views, list) or reply.get("status") != "captured":
            return
        enabled = {v["class"] for v in views if isinstance(v, dict) and v.get("enabled") is True
                   and isinstance(v.get("class"), str)}
        key = next((key for key, names in AREAS if any(name + "Context" in enabled for name in names)), "")
        with self.lock:
            now = time.monotonic()
            self.samples = {p: s for p, s in self.samples.items() if now - s[2] < self.max_age}
            self.samples[pid] = instance, tick, now, key

    def label(self, pid: int, instance: int, lifecycle: dict[str, Any], decision: dict[str, Any]) -> str:
        screen = lifecycle.get("screen")
        if screen in ("team_selection", "battle", "result"):
            section = lifecycle.get("selection" if screen == "team_selection" else screen)
            mode = section.get("bossMode") if isinstance(section, dict) else None
            if screen == "battle":
                reason = lifecycle.get("reason")
                if reason in ("hydra_battle_verified", "chimera_battle_verified"):
                    mode = reason.split("_")[0]
                elif (decision.get("type") == "decision_state" and decision.get("bossMode") in ("chimera", "hydra")
                      and decision.get("battleGeneration") is not None
                      and decision["battleGeneration"] == lifecycle.get("battleGeneration")):
                    mode = decision["bossMode"]
            if mode == "hydra":
                return ui_text("hero.area.Hydra")
            return ui_text("hero.area.Chimera") if mode == "chimera" else ""

        # The agent's screen and view timestamps use the same system uptime clock.
        # Never resurrect a map sampled before the last battle or client restart.
        with self.lock:
            sample = self.samples.get(pid)
        if not sample or sample[0] != instance or time.monotonic() - sample[2] >= self.max_age:
            return ""
        changed = lifecycle.get("observedAtTick")
        if isinstance(changed, int) and sample[1] <= changed:
            return ""
        return ui_text(sample[3]) if sample[3] else ""
