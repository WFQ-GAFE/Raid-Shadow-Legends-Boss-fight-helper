from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import chimera_web as web
from daily_resume import Progress

BOARD = {"status": "captured", "daily": [{"questId": 5, "prototypeId": 110102, "done": 1}], "deadlineTicks": 12}


def test_resume_identity_deadline_and_loss_limits():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "resume.json"
        original = Progress(path, 1)
        original.align(BOARD)
        original.done.add("classic")
        original.losses["city"][(1, 3)] = 2
        original.losses["climb"][7] = 1
        original.boss_attempts[7012070] = 1
        original.save()
        assert not Progress(path, 2).load()
        loaded = Progress(path, 1)
        assert loaded.load()
        loaded.align({**BOARD, "daily": [{**BOARD["daily"][0], "done": 7}]})
        assert loaded.boss_attempts == {7012070: 1}
        assert loaded.done == {"classic"} and loaded.losses == original.losses
        loaded.align({**BOARD, "deadlineTicks": 13})
        assert not loaded.boss_attempts
        assert not loaded.done and not loaded.losses["city"]
        loaded.finish()
        assert not path.exists()


def test_interrupted_forest_resumes_before_resources_without_repeating_earlier_steps():
    service = web.ChimeraService
    calls = []
    with TemporaryDirectory() as folder, ExitStack() as stack:
        path = Path(folder) / "resume.json"
        def job():
            progress = Progress(path, 1)
            progress.load()
            return dict(progress=progress, steps=progress.steps, board=None, running=True, stop=Event(), error=None)

        def modes(self, board, only):
            calls.append(only)
            if only == web.daily_modes.GRIM_FOREST and calls.count(only) == 1:
                first["stop"].set()
            return []

        def stub(owner, method, result):
            return stack.enter_context(patch.object(owner, method, return_value=result))

        stub(web, "latest_account_state", {"userId": 1})
        stub(web, "desktop_lifecycle_log", None)
        stub(service, "quest_names", {})
        stub(service, "agent_request", {})
        stub(service, "load_daily_rules", web.daily_rules.defaults())
        stub(service, "daily_claim", {"step": "claim", "status": "nothing"})
        stub(web.daily_ui.Navigator, "state", {})
        stub(web.daily_modes, "recover_screen", None)
        stub(web.daily_quests, "decode", BOARD.copy())
        climb = stub(web.daily_tower.DailyClimb, "start", [])
        stub(web.daily_tower.DailyTower, "wanted", False)
        fortress = stub(web.daily_fortress.DailyFortress, "start", [])
        stub(web.daily_crypts.DailyCrypts, "start", [])
        arena = stub(web.daily_arena.DailyArena, "run", [])
        resources = stub(web.daily_resources.DailyResources, "run", [])
        stub(web.daily_battles.DailyBattles, "run", [])
        stack.enter_context(patch.object(web.daily_modes.DailyModes, "run", modes))
        first = job()
        service.daily_work(111, first)
        assert path.exists() and not first["running"] and not first["error"]
        assert resources.call_count == 0 and first["stop"].is_set()
        second = job()
        assert second["progress"].resumed
        service.daily_work(222, second)
        assert calls == [web.daily_modes.CURSED_CITY, web.daily_modes.GRIM_FOREST, web.daily_modes.GRIM_FOREST]
        assert arena.call_count == 2 and resources.call_count == fortress.call_count == climb.call_count == 1
        assert not path.exists() and not second["error"]

def test_old_checkpoint_reopens_failed_phases_and_saved_boss_only():
    import json
    with TemporaryDirectory() as folder:
        path = Path(folder) / "resume.json"
        p = Progress(path, 1)
        p.align(BOARD)
        p.done.update(("first", "climb", "city", "forest", "resources", "classic"))
        p.steps.extend([{"step": "towerClimb", "status": "done", "reason": "boss_floor_first"},
                        {"step": "battle", "status": "failed", "prototypeId": 5368000, "reason": "bad_item"},
                        {"step": "resource", "status": "failed", "reason": "not_silver"},
                        {"step": "battle", "prototypeId": 5362005, "status": "skipped"}])
        p.save()
        data = json.loads(path.read_bytes())
        del data["bossAttempts"]
        path.write_text(json.dumps(data), encoding="utf-8")
        resumed = Progress(path, 1)
        assert resumed.load() and resumed.done == {"first", "forest", "classic"}
        assert len(resumed.steps) == 3
