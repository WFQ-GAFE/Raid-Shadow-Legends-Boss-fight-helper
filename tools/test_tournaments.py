"""Read-only tournament snapshots. Dates use the client's Nullable<DateTime> format."""
from datetime import datetime, timezone
from unittest.mock import patch

import chimera_web as web
from tournaments import instant, decode
import reward_names


def snapshot():
    return {"type": "global_events", "status": "captured", "userId": 123,
            "lists": {"tournaments": [
                {"id": 4598, "quest": {"Id": 0, "PrototypeId": 3364598},
                 "start": "0100000000000000002874211c5cdf08", "end": "010000000000000000a84776ae5ddf08",
                 "takePrizeDeadline": "01000000000000000068584a9c61df08"},
                {"id": 4605, "quest": {"Id": 0, "PrototypeId": 3364605}}],
                "soloEvents": [{"id": 777}]},
            "opened": [{"questId": 123, "prototypeId": 3364598,
                        "timeOpened": "010000000000000050b80e291c5cdf08",
                        "timeDeadline": "0100000000000000f04456e2405fdf08",
                        "completions": [{"class": "QuestCompletion"}, {"points": 8703, "rank": 2}]}]}


def test_personal_deadline_is_separate_from_entry_and_collection():
    a, b, solo = decode(snapshot())["events"]
    assert solo["solo"] and solo["points"] is None
    def utc(ms):
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()
    assert utc(a["entryEnd"]) == "2026-12-19T09:00:00+00:00"
    assert utc(a["end"]) == "2026-12-21T09:00:38.975000+00:00"
    assert utc(a["claimEnd"]) == "2026-12-24T09:00:00+00:00"
    assert a["points"] == 8703 and a["rank"] == 2
    assert b["points"] is None and b["rank"] is None and b["end"] is None
    assert instant("0" * 32) is None and instant("01bad") is None
    assert instant("0100000000000000f04456e2405fdf48") == a["end"]


def test_zero_points_unranked_and_duplicate_states():
    raw = snapshot()
    raw["opened"].append({"prototypeId": 3364598, "timeOpened": "0100000000000000f04456e2405fdf08",
                          "completions": [{"points": 0, "rank": 0}]})
    row = decode(raw)["events"][0]
    assert row["points"] == 0 and row["rank"] is None


def test_solo_scoring_uses_the_event_end_without_a_personal_deadline():
    raw = snapshot()
    raw["lists"]["soloEvents"] = [{"id": 4598, "quest": {"PrototypeId": 364598},
                                  "end": "010000000000000000a84776ae5ddf08"}]
    raw["opened"].append({"prototypeId": 364598, "completions": [
        {"solo": True, "points": 0, "rewards": {"milestones": [{"points": 1000, "taken": False}]}}]})
    a, _, event = decode(raw)["events"]
    assert a["id"] == event["id"] and a["points"] == 8703 and not a["solo"]
    assert event["solo"] and event["points"] == 0 and event["entryEnd"] is None
    assert event["end"] == a["entryEnd"] and event["milestones"][0]["points"] == 1000
    assert event["rank"] is None and event["positions"] == []
    raw["opened"][-1]["timeDeadline"] = "0100000000000000f04456e2405fdf08"
    assert decode(raw)["events"][-1]["end"] == a["end"]


def test_player_rewards_and_group_positions_keep_gaps_and_thresholds():
    raw = snapshot()
    gem = {"category": "resource", "id": 3, "quantity": 30, "label": "Gem"}
    raw["opened"][0]["completions"][-1]["rewards"] = {
        "milestones": [{"points": 9000, "items": [gem]}, {"points": 100, "taken": True}],
        "positions": [{"rank": 1, "items": [gem], "required": 10000, "special": [gem]},
                      {"rank": 2, "items": [gem]}, {"rank": 3, "items": [gem]}, {"rank": 4},
                      {"rank": 5, "items": [gem]}]}
    row = decode(raw)["events"][0]
    assert [r["points"] for r in row["milestones"]] == [100, 9000]
    assert row["milestones"][0]["taken"] and not row["milestones"][1]["taken"]
    assert [(r["first"], r["last"]) for r in row["positions"]] == [(1, 1), (2, 3), (5, 5)]
    assert row["positions"][0]["required"] == 10000 and row["positions"][0]["special"] == [gem]


def test_read_is_pinned_to_the_selected_account():
    raw = snapshot()
    with patch.object(web, "latest_account_state", return_value={"userId": 123}), \
            patch.object(web.ChimeraService, "agent_request", return_value=raw) as request:
        assert web.ChimeraService.tournament_board(1, 123)["events"][0]["points"] == 8703
        assert request.call_args.args[:4] == (1, [2], 20, "team_data")
        raw["userId"] = 234
        for expected in [123, 234]:
            try:
                web.ChimeraService.tournament_board(1, expected)
            except web.TeamSetupError:
                continue
            raise AssertionError("Should not expose a different account's score")
        assert request.call_count == 2


def test_game_language_names_are_scoped_by_category_and_cover_bonus_rewards():
    texts = {"l10n:bmi/name?id=10600#static": "泰坦积分",
             "l10n:hero-type/name?id=10600#static": "平衡缔造者瓦拉林",
             "l10n:bmi/random-chest/bronze#label": "青铜宝箱",
             "l10n:bmi/name?id=15108#static": "Random chest_ bronze8",
             "l10n:prize/relics/material-winter#name": "天国水晶",
             "l10n:hero/rarity/epic#label": "史诗"}
    def item(category, number, label=""):
        return {"category": category, "id": number, "label": label, "quantity": 1}
    rows = [item("item", 10600), item("hero", 10606), item("item", 15108, "RandomChest_Bronze8"),
            item("resource", 4191, "RelicCraftMaterial_Winter_Epic"), item("item", 99999)]
    board = {"events": [{"milestones": [{"items": rows[:2]}],
                         "positions": [{"items": rows[2:3], "special": rows[3:]}]}]}
    with patch("chimera_simulation_service.engine_bundle", return_value="test"), \
            patch.object(reward_names, "_load", return_value=texts):
        reward_names.apply(board, 1)
    assert [row.get("gameName") for row in rows] == ["泰坦积分", "平衡缔造者瓦拉林", "青铜宝箱", "天国水晶 · 史诗", None]
    assert reward_names.resolve(rows[0], {"l10n:bmi/name?id=10600#static": "Titan Points"}) == "Titan Points"


def test_no_tournaments_is_distinct_from_a_failed_read():
    assert decode({"type": "global_events", "status": "captured", "lists": {"tournaments": []}})["events"] == []
    for raw in [{"status": "unavailable"}, {"type": "global_events", "status": "captured", "lists": {}}]:
        try:
            decode(raw)
        except ValueError:
            continue
        raise AssertionError("Unexpected empty success")
