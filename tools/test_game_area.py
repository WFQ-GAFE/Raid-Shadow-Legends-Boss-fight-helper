from unittest.mock import MagicMock, patch

from game_area import AREAS, GameAreas
from ui_text import LOCALES, catalog, render


def sample(*names):
    return {"status": "captured", "observedAtTick": 101,
            "views": [{"class": name + "Context", "enabled": True} for name in names]}


def test_view_priority_localization_and_disabled_views():
    areas = GameAreas(15)
    for lang in LOCALES:
        assert all(catalog(lang)[key] for key, _ in AREAS)
    views = sample("VillageHUD", "BattleModeSelectionDialog", "ArenaMap", "Arena3x3Dialog")
    areas.observe(1, 2, views)
    assert render(areas.label(1, 2, {}, {}), "en") == "Tag Team Arena"
    views["views"][-1]["enabled"] = False
    areas.observe(1, 2, views)
    assert render(areas.label(1, 2, {}, {}), "zh-CN") == "竞技场"
    areas.observe(1, 2, sample("Village", "FoggyForestHUD"))
    assert render(areas.label(1, 2, {}, {}), "zh-CN") == "阴冷森林"
    areas.observe(1, 2, sample("Unrecognized"))
    assert not areas.label(1, 2, {}, {})


def test_stale_area_cannot_follow_a_client_restart_or_battle_exit():
    areas = GameAreas(15)
    with patch("game_area.time.monotonic", return_value=1):
        areas.observe(1, 2, sample("Village"))
        assert render(areas.label(1, 2, {}, {}), "zh-CN") == "主城"
        assert not areas.label(2, 2, {}, {})
        assert not areas.label(1, 3, {}, {})
        assert not areas.label(1, 2, {"screen": "unknown", "observedAtTick": 102}, {"bossMode": "hydra"})
    with patch("game_area.time.monotonic", return_value=16):
        assert not areas.label(1, 2, {}, {})


def test_live_screen_has_priority_over_cached_map_and_previous_battle():
    areas = GameAreas(15)
    areas.observe(1, 2, sample("Village"))
    old = {"bossMode": "chimera", "type": "decision_state", "battleGeneration": 4}
    for screen, field in (("team_selection", "selection"), ("battle", "battle"), ("result", "result")):
        live = {"screen": screen, field: {"bossMode": "hydra"}, "battleGeneration": 5}
        assert render(areas.label(1, 2, live, old), "zh-CN") == "六头蛇"
    assert render(areas.label(1, 2, {"screen": "battle", "reason": "chimera_battle_verified"}, {}), "en") == "Chimera"


def test_header_ignores_tool_tab_and_reuses_existing_view_reply():
    import chimera_web as web
    service = web.ChimeraService.__new__(web.ChimeraService)
    service.update_rotation_catalog = MagicMock()
    service.update_hero_catalog = MagicMock()
    with patch.object(web, "AgentIpc") as ipc, patch.object(web, "request_account_bonuses", return_value={"queued": True}) as ask, \
            patch.object(web.secrets, "randbits", return_value=12), patch.object(web.ChimeraService, "game_areas", GameAreas(15)):
        reader = ipc.return_value.__enter__.return_value
        reader.header.return_value = {"ready": True, "instanceId": 99}
        reader.decision.return_value = reader.battle_ledger.return_value = reader.lifecycle.return_value = {}
        reader.read_json.return_value = dict(sample("Village"), nonce=13)
        service.agent_request(123, [web.daily_ui.VIEW_LIST], web.daily_ui.REQUEST_UI_PROBE, "team_data", "check")
        for tab in ("chimera", "hydra"):
            assert render(service.live_state(123, tab)["areaLabel"], "zh-CN") == "主城"
        reader.lifecycle.return_value = {"screen": "team_selection", "selection": {"bossMode": "hydra"}}
        assert render(service.live_state(123, "chimera")["areaLabel"], "zh-CN") == "六头蛇"
        reader.header.return_value["ready"] = False
        assert not service.live_state(123, "chimera")["areaLabel"]
        ask.assert_called_once()
