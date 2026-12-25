from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import plarium_launcher as launcher


def test_only_fixed_actions_and_confirmed_restart():
    with patch.object(launcher.subprocess, "run") as run:
        for action in ("", "other", "restart", "raid';exit"):
            try:
                launcher.launch(action)
            except ValueError:
                continue
            raise AssertionError(action)
        run.assert_not_called()
        run.return_value.returncode = 0
        launcher.launch("restart", True)
        script = run.call_args.args[0][-1]
        assert "$main.Kill()" in script and "PlariumPlay.exe" in script and "Get-AuthenticodeSignature" in script
        assert "taskkill" not in script.lower() and "Stop-Process" not in script and "$game.Kill" not in script
        assert "-gameid=101" in script and "$roots.Count -ne 1" in script


def test_queue_pins_the_order_skips_online_and_waits_for_a_new_account():
    with TemporaryDirectory() as folder:
        online = [{"pid": 1, "userId": 10, "accountName": "first"}]
        q = launcher.AccountQueue(Path(folder), lambda: list(online), lambda _: None)
        q.stop.wait = lambda seconds: False
        calls = []
        current = ["second"]

        def menu(mode, name="", *, session=None):
            host = (11, 22) if not launch.called else (33, 44)
            if mode == "choose":
                current[0] = name
            if mode == "play":
                assert name == current[0] and session == host
                calls.append(("play", name))
            running = len(online) > 1 and not launch.called
            return {"current": current[0], "others": ["first", "third"], "running": running,
                    "playable": not running, "launcherPid": host[0], "hostPid": host[1]}

        def ready(before):
            assert before == {a["pid"] for a in online}
            added = dict(pid=len(online)+1, userId=len(online)+10, accountName="other " + current[0])
            online.append(added)
            calls.append(("ready", current[0]))
            return added

        with patch.object(launcher, "menu", menu), patch.object(launcher, "launch") as launch, \
                patch.object(q, "pids", side_effect=lambda: {c["pid"] for c in online}), \
                patch.object(q, "wait_game", ready):
            assert q.scan()["online"] == ["first"]
            q.run(["first", "second", "third"])
            launch.assert_called_once_with("restart", True)
            assert q.state["status"] == "finished" and q.state["skipped"] == ["first"]
            assert calls == [("play", "second"), ("ready", "second"), ("play", "third"), ("ready", "third")]
            saved = launcher.AccountQueue(Path(folder), lambda: online, lambda _: None)
            assert saved.online("second", online) and saved.online("third", online)


def test_restart_rejects_old_host_and_prevents_play_during_an_account_change():
    with TemporaryDirectory() as folder:
        q = launcher.AccountQueue(Path(folder), lambda: [], lambda _: None)
        q.state["running"] = True
        q.stop.wait = lambda seconds: False
        page = dict(current="one", playable=True, launcherPid=2, hostPid=3)
        with patch.object(launcher, "menu", return_value=page):
            try:
                q.await_menu(previous=(1, 3))
            except RuntimeError as error:
                assert "launch.hostChanged" in str(error)
            else:
                raise AssertionError("old host accepted")
        with patch.object(q, "pids", return_value=set()), patch.object(
                launcher, "menu", side_effect=[page, page, {**page, "hostPid": 5}]) as menu:
            q.run(["one"])
            assert q.state["status"] == "failed" and "launch.hostChanged" in q.state["error"]
            assert all(call.args[0] != "play" for call in menu.call_args_list)


def test_running_launcher_reads_cache_without_ending_any_process():
    with TemporaryDirectory() as folder, patch.object(launcher, "launch") as launch:
        q = launcher.AccountQueue(Path(folder), lambda: [], lambda _: None)
        with patch.object(launcher, "menu", return_value=dict(current="first", others=["second"])):
            assert not q.scan()["cached"]
        with patch.object(launcher, "menu", return_value=dict(current="second", others=[], running=True)):
            assert q.scan() == {"names": ["second", "first"], "cached": True, "online": ["second"]}
        launch.assert_not_called()


def test_queue_requires_identity_even_if_battle_controls_are_unavailable():
    with TemporaryDirectory() as folder:
        player = {"pid": 81, "userId": 88, "accountName": "player", "error": launcher.ui_text("runtime.incomplete")}
        q = launcher.AccountQueue(Path(folder), lambda: [player], lambda _: None)
        with patch.object(q, "pids", return_value={81}), patch.object(q.stop, "wait") as wait:
            assert q.wait_game(set()) == player and wait.call_count == 3
        player.pop("userId")
        with patch.object(q, "pids", return_value={81}), patch.object(q.stop, "wait", side_effect=lambda n: q.stop.set()):
            try:
                q.wait_game(set())
            except RuntimeError as error:
                assert "cancelled" in str(error)
            else:
                raise AssertionError("missing identity accepted")


def test_no_launch_for_stale_selection_wrong_account_or_cancelled_queue():
    with TemporaryDirectory() as folder:
        q = launcher.AccountQueue(Path(folder), lambda: [], lambda _: None)
        q.choices = ["abc"]
        for names, confirm in ((["other"], True), (["abc"], False), (["abc", "abc"], True)):
            try:
                q.start(names, confirm)
            except ValueError:
                continue
            raise AssertionError("invalid queue started")
        with patch.object(launcher, "menu") as menu, patch.object(launcher, "launch") as launch:
            q.stop.set()
            q.run(["abc"])
            launch.assert_not_called()
            menu.assert_not_called()
            assert q.state["status"] == "cancelled"
