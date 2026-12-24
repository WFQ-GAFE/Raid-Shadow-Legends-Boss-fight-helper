from __future__ import annotations

import tempfile
from pathlib import Path

import daily_quests
from daily_quests import (PLAN_ARENA, PLAN_BATTLE, PLAN_CLAIM, PLAN_EXCLUDED, PLAN_LATER, PLAN_MANUAL, PLAN_RULE,
                          QuestCatalog, decode, plan)

NAMES = {110102: "赢得{0}场关卡战斗", 110000: "召唤{0}名斗士", 5362003: "通关副本，赢得3件神器/配饰",
         110100: "在经典竞技场中进行战斗{0}次"}


def state(quest_id, prototype, *, collected=0, required=7, state_id=20, prize=False, **extra):
    return {"questId": quest_id, "prototypeId": prototype, "stateId": state_id, "prizeGiven": prize,
            "completions": [{"stateId": 9 if collected >= required else 0, "kind": "ByBattle",
                             "required": required, "collected": collected}], **extra}


def test_the_users_decisions_set_each_quests_plan() -> None:
    assert plan(110102) == PLAN_BATTLE and plan(110104) == PLAN_BATTLE
    assert plan(110000) == PLAN_RULE and plan(110203) == PLAN_RULE and plan(110200) == PLAN_RULE
    assert plan(110100) == plan(110101) == PLAN_ARENA  # Classic Arena battles and wins
    assert plan(5362004) == plan(5367003) == PLAN_ARENA  # Tag Team battles, Classic Arena materials
    assert plan(5365008) == plan(5369002) == PLAN_EXCLUDED  # live arena
    assert plan(5365000) == plan(5365002) == plan(5365007) == PLAN_MANUAL  # a chosen team or a stronger opponent
    assert plan(5363004) == plan(5369003) == PLAN_EXCLUDED  # Hydra and Chimera keys
    assert plan(5366003) == plan(5366002) == PLAN_RULE and plan(5367005) == PLAN_MANUAL  # selling, accessories; forge
    assert plan(5369005) == PLAN_BATTLE  # the Iron Twins' keys
    assert plan(110002) == plan(110004) == PLAN_MANUAL  # never seen as dailies
    assert plan(5362003) == PLAN_BATTLE and plan(5362001) == PLAN_LATER and plan(110300) == PLAN_CLAIM


def test_the_agents_read_becomes_the_board() -> None:
    raw = {"status": "captured", "periodic": [
        {"group": 1, "quests": [state(11, 110102, collected=3), state(12, 110000, collected=1, required=1,
                                                                        state_id=30, periodicStateId=15),
                                state(13, 110100, collected=2, required=2, prize=True)]},
        {"group": 2, "quests": [state(21, 110102, collected=30, required=50)]}],
        "advanced": {"completedThisPeriod": 4, "quests": [state(31, 5362003, collected=1, required=3)]}}
    board = decode(raw, NAMES)
    assert board["status"] == "captured" and board["advancedCompleted"] == 4
    first, second, third = board["daily"]
    assert first["name"] == "赢得7场关卡战斗" and (first["done"], first["required"]) == (3, 7)
    assert first["status"] == "open" and first["plan"] == PLAN_BATTLE
    assert second["status"] == "claimable" and second["plan"] == PLAN_RULE and second["name"] == "召唤1名斗士"
    assert third["status"] == "claimed" and third["plan"] == PLAN_ARENA
    assert board["weekly"][0]["done"] == 30 and board["advanced"][0]["plan"] == PLAN_BATTLE
    assert decode({"status": "unavailable", "reason": "user_unavailable"}, NAMES) == {
        "status": "unavailable", "reason": "user_unavailable"}
    unnamed = decode({"status": "captured", "periodic": [{"group": 1, "quests": [state(1, 999)]}]}, {})
    assert unnamed["daily"][0]["name"] == "#999"
    # A daily quest without a state yet: listed from its static data, nothing done.
    unstarted = {"questId": 7, "prototypeId": 110102, "stateId": 0, "prizeGiven": False, "started": False,
                 "completions": [{"stateId": 0, "kind": "Periodic", "points": 0, "required": 7}],
                 "periodicStateId": 5, "bonusReceived": False}
    row = decode({"status": "captured", "periodic": [{"group": 1, "quests": [unstarted]}]}, NAMES)["daily"][0]
    assert (row["name"], row["done"], row["required"], row["status"], row["plan"]) == (
        "赢得7场关卡战斗", 0, 7, "open", PLAN_BATTLE)
    # Two groups with the daily id: the game shows the first one.
    two = decode({"status": "captured", "periodic": [{"group": 1, "quests": [unstarted, state(8, 110000)]},
                                                     {"group": 1, "quests": [state(9, 110104)]}]}, NAMES)
    assert [r["questId"] for r in two["daily"]] == [7, 8]


def test_daily_points_milestones_and_second_numbers() -> None:
    names = {**NAMES, 110004: "升阶一名斗士至{1}阶", 5361000: "50个高级任务", 5361001: "100个高级任务"}
    periodic = {"questId": 1, "prototypeId": 110102, "stateId": 20, "completions": [
        {"stateId": 0, "kind": "Periodic", "points": 4, "required": 7}]}
    rank = {"questId": 2, "prototypeId": 110004, "stateId": 20, "completions": [
        {"stateId": 0, "kind": "Periodic", "points": 0, "required": 1, "level": 3}]}
    milestones = [{"questId": 10 + i, "prototypeId": 5361000 + i, "stateId": 20, "completions": []} for i in range(5)]
    raw = {"status": "captured", "periodic": [{"group": 1, "quests": [periodic, rank]}],
           "advanced": {"completedThisPeriod": 142, "milestoneSteps": [55, 80, 110, 175, 275], "quests": milestones}}
    board = decode(raw, names)
    first, second = board["daily"]
    assert first["name"] == "赢得7场关卡战斗" and (first["done"], first["required"]) == (4, 7)
    assert second["name"] == "升阶一名斗士至3阶"
    rows = board["advanced"]
    assert [row["plan"] for row in rows] == [PLAN_CLAIM] * 5
    assert rows[0]["name"] == "55个高级任务"  # the account's own steps, not the fixed names
    assert rows[4]["name"] == "275个高级任务" and (rows[4]["done"], rows[4]["required"]) == (142, 275)
    assert (rows[1]["done"], rows[1]["required"]) == (80, 80)


def test_quest_names_are_read_once_per_static_data_file() -> None:
    calls = []

    def runner(bundle):
        calls.append(bundle)
        return {"l10n:quest/name?id=110102#static": "赢得{0}场关卡战斗", "l10n:quest/description?id=1#static": "x"}

    with tempfile.TemporaryDirectory() as folder:
        catalog = QuestCatalog(Path(folder), runner)
        assert catalog.load(Path("b"), "abc") == {110102: "赢得{0}场关卡战斗"}
        assert catalog.load(Path("b"), "abc") and len(calls) == 1
        again = QuestCatalog(Path(folder), runner)
        assert again.load(Path("b"), "abc") == {110102: "赢得{0}场关卡战斗"} and len(calls) == 1  # from the file
        assert (Path(folder) / "names-abc.json").is_file()
    assert daily_quests.GROUPS[1] == "daily"


def test_finished_advanced_quests_are_claimed_like_the_advanced_tab_does() -> None:
    """2026-12-09: finished advanced quests stayed unclaimed (CanClaimReward refused them). The
    agent claims a completed one whose prize was not given, as the advanced tab's claim button and
    its claim all do, and reports each advanced state; the tool asks again shortly when nothing
    was ready yet."""
    root = Path(__file__).resolve().parents[1]
    source = (root / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    claim = source[source.index("void claim_quests(const BonusRequest& request) {"):]
    claim = claim[:claim.index("\nvoid ", 10)]
    assert "bool claimable = state_id == kQuestCompleted && !given;" in claim
    assert "constexpr int kQuestCompleted = 30;" in claim and '"CollectAllQuestsRewardsCmd"' in claim
    assert claim.index('output << ",\\"advanced\\":["') > claim.index("for (void* state : items(quest_data")
    web = (root / "tools" / "chimera_web.py").read_text(encoding="utf-8")
    after = web[web.index("def claim_after(step"):]
    after = after[:after.index("return True")]
    assert "for attempt in range(3):" in after and "sleep(2.0)" in after
    assert "if stop.wait(seconds):" in web
