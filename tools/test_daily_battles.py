from __future__ import annotations

from pathlib import Path

import daily_battles
from daily_battles import (ASCEND_ARTIFACT_15, CLEAR_SCENARIO, DEFEAT_DUNGEON_BOSS, DEFEAT_STORY_BOSS, DUNGEON_GEAR,
                           REQUEST_PVE_OPEN, REQUEST_PVE_STAGES, REQUEST_PVE_START, USE_ENERGY, DailyBattles,
                           battle_quests, battles_left, choose_stage)


def stage(stage_id, region, number, *, last=0, wins=10, losses=0, boss=False, passed=True, energy=8, climb=False):
    return {"id": stage_id, "region": region, "difficulty": 3, "number": number, "boss": boss, "passed": passed,
            "stars": 3, "wins": wins, "losses": losses, "last": last, "energy": energy, "autoClimb": climb}


STAGES = [
    stage(1203, 112, 3, last=500, energy=8),
    stage(1207, 112, 7, last=100, boss=True, energy=8),
    stage(107, 101, 7, last=300, boss=True, energy=4),
    stage(2620, 206, 20, last=900, energy=16),
    stage(2625, 206, 25, last=950, wins=6, losses=4, energy=16),   # its record is not looked at
    stage(21615, 216, 15, last=10, energy=18),
    stage(21614, 216, 14, last=990, energy=18),
]


def test_the_stage_for_each_quest_is_a_beaten_stage_played_last() -> None:
    """Only what a player sees: beaten, played last; no win rates (the user's rule, 2026-12-09)."""
    assert choose_stage(CLEAR_SCENARIO, STAGES)[0]["id"] == 1203
    assert choose_stage(DEFEAT_STORY_BOSS, STAGES)[0]["id"] == 107       # boss stages only, the latest
    assert choose_stage(DEFEAT_DUNGEON_BOSS, STAGES)[0]["id"] == 21614   # played last
    assert choose_stage(DUNGEON_GEAR, STAGES)[0]["id"] == 2625           # wins and losses play no part
    assert choose_stage(ASCEND_ARTIFACT_15, STAGES)[0]["id"] == 21615    # stage 15 or higher
    assert choose_stage(USE_ENERGY, STAGES)[0]["id"] == 21614            # the dungeon stage first
    assert choose_stage(USE_ENERGY, STAGES[:3])[0]["id"] == 1203         # else the campaign
    assert choose_stage(daily_battles.ASCEND_ACCESSORY_15, STAGES) == (None, "never_played")
    assert choose_stage(DUNGEON_GEAR, [stage(2625, 206, 25, wins=1, losses=40)])[0]["id"] == 2625
    assert choose_stage(DUNGEON_GEAR, [stage(2620, 206, 20, climb=True)]) == (None, "auto_climb_on")
    assert choose_stage(CLEAR_SCENARIO, [stage(1203, 112, 3, passed=False)]) == (None, "never_played")


def test_battles_left_follow_the_quest_and_the_energy_price() -> None:
    assert battles_left(CLEAR_SCENARIO, 2, 7, STAGES[0]) == 5
    assert battles_left(USE_ENERGY, 40, 100, STAGES[3]) == 4          # 60 energy at 16 each
    assert battles_left(CLEAR_SCENARIO, 7, 7, STAGES[0]) == 0


def row(quest_id, prototype, done, required, status="open", plan="battle"):
    return {"questId": quest_id, "prototypeId": prototype, "name": f"q{prototype}", "done": done,
            "required": required, "status": status, "plan": plan}


def board(rows, active=False, state=5):
    return {"status": "captured", "daily": rows, "advanced": [], "battle": {"active": active, "state": state}}


class Game:
    """A fake game: answers the agent requests and plays one battle per start, over time."""

    def __init__(self, rows, *, refusals=None, gains=None, energy_battles=99, credit=None):
        self.now = 0.0
        self.rows = {r["questId"]: dict(r) for r in rows}
        self.refusals = refusals or {}
        self.gains = list(gains) if gains is not None else None  # progress each battle brings, in order
        self.energy_battles = energy_battles
        self.credit = credit or {}
        self.calls = []
        self.battle_until = None
        self.pending = None
        self.waits = 1

    def sleep(self, seconds):
        self.now += seconds
        if self.pending and self.now >= self.battle_until:
            quest_id = self.pending
            gain = self.gains.pop(0) if self.gains else 1
            paid = next((s for s in getattr(self, "stages", []) if s["id"] == self.pending_stage), None)
            if gain > 0 and paid and paid.get("keys"):  # crypt (or fortress) keys: a won battle pays
                region = "1101" if 211 <= paid["region"] <= 215 else str(paid["region"])
                self.keys[region] = self.keys.get(region, 0) - paid["keys"] * self.pending_times
            target = self.rows[quest_id]
            target["done"] = min(target["required"], target["done"] + gain)
            if target["done"] >= target["required"]:
                target["status"] = "claimable"
            self.pending = None

    def clock(self):
        return self.now

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), \
            f"the agent request rule (inject_probe): {ids}"
        self.calls.append((kind, list(ids)))
        if kind == REQUEST_PVE_STAGES:
            return {"status": "captured", "stages": getattr(self, "stages", STAGES), "keys": dict(getattr(self, "keys", {}))}
        if kind == REQUEST_PVE_OPEN:
            return {"status": "opened"}
        if kind == REQUEST_PVE_START:
            assert ids[1] == 1  # one ordinary battle per start
            if self.waits:
                self.waits -= 1
                return {"status": "waiting", "reason": "selection_not_open"}
            refusal = self.refusals.get(ids[0])
            if refusal:
                return {"status": "rejected", "reason": refusal}
            if self.energy_battles <= 0:
                return {"status": "rejected", "reason": "not_enough_energy"}
            self.energy_battles -= 1
            self.pending = self.credit.get(ids[0]) or next(q for q, r in self.rows.items() if r["status"] == "open")
            self.pending_stage, self.pending_times = ids[0], ids[2] if len(ids) >= 3 else 1
            self.battle_until = self.now + 30
            return {"status": "submitted", "runs": 1, "heroIds": [1, 2, 3], "superRaid": 1}
        raise AssertionError(kind)

    def read_board(self):
        return board(list(self.rows.values()), active=self.pending is not None)

    def starts(self):
        return [ids for kind, ids in self.calls if kind == REQUEST_PVE_START]


def runner(game, steps=None):
    return DailyBattles(game.ask, game.read_board, report=(steps.append if steps is not None else lambda s: None),
                        sleep=game.sleep, clock=game.clock, stage_name=lambda s: f"stage {s['id']}")


def test_a_battle_quest_is_played_one_battle_at_a_time_until_done() -> None:
    game = Game([row(1, CLEAR_SCENARIO, 2, 7)])
    steps = []
    results = runner(game, steps).run(board([row(1, CLEAR_SCENARIO, 2, 7)]))
    assert results == [{"step": "battle", "questId": 1, "prototypeId": CLEAR_SCENARIO, "name": f"q{CLEAR_SCENARIO}",
                        "done": 7, "required": 7, "status": "done", "stage": {"id": 1203, "region": 112, "difficulty": 3,
                                                                              "number": 3}, "stageName": "stage 1203"}]
    assert (REQUEST_PVE_OPEN, [1203, daily_battles.VIEW_STORY]) in game.calls
    # 5 battles, one start answered "waiting"; no Super Raid for the campaign (the default rule).
    assert len([ids for ids in game.starts() if ids == [1203, 1, 1]]) == 6
    assert any(step["status"] == "running" for step in steps)


def test_progress_is_aligned_with_the_game_before_a_quest_starts() -> None:
    # The board the run began with says 0/7; the game already counts 5 (earlier battles).
    game = Game([row(1, CLEAR_SCENARIO, 5, 7), row(2, USE_ENERGY, 100, 100, status="claimable")])
    results = runner(game).run(board([row(1, CLEAR_SCENARIO, 0, 7), row(2, USE_ENERGY, 60, 100)]))
    assert [(r["questId"], r["status"], r["done"]) for r in results] == [(1, "done", 7), (2, "done", 100)]
    assert len(game.starts()) == 3  # 2 battles (and one "waiting"), none for the energy quest that is already done


def test_energy_runs_out_and_the_rest_is_skipped() -> None:
    rows = [row(1, CLEAR_SCENARIO, 0, 7), row(2, DEFEAT_DUNGEON_BOSS, 0, 3)]
    game = Game(rows, energy_battles=0)
    results = runner(game).run(board(rows))
    assert [(r["status"], r.get("reason")) for r in results] == [("failed", "not_enough_energy"),
                                                                  ("skipped", "not_enough_energy")]


def test_a_stage_refusal_only_ends_its_own_quest() -> None:
    rows = [row(1, CLEAR_SCENARIO, 0, 2), row(2, DEFEAT_DUNGEON_BOSS, 0, 2)]
    game = Game(rows, refusals={1203: "auto_battle_off"}, credit={21614: 2})
    results = runner(game).run(board(rows))
    assert [(r["status"], r.get("reason")) for r in results] == [("failed", "auto_battle_off"), ("done", None)]


def test_a_lost_battle_is_retried_as_the_rule_says() -> None:
    rows = [row(1, CLEAR_SCENARIO, 0, 6)]
    game = Game(rows, gains=[1, 0, 0])  # a win, then two losses: the default allows one retry
    results = runner(game).run(board(rows))
    assert (results[0]["status"], results[0]["reason"], results[0]["done"]) == ("failed", "lost_battles", 1)
    assert len(game.starts()) == 4  # three battles (one start answered "waiting"), then no more
    game = Game(rows, gains=[1, 0])
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           rules={"battles": {"retries": 0}}).run(board(rows))
    assert (results[0]["status"], results[0]["reason"]) == ("failed", "lost_battles")
    assert len(game.starts()) == 3  # no retry: two battles, then no more


def test_gear_battles_may_win_without_a_drop() -> None:
    rows = [row(1, DUNGEON_GEAR, 0, 3)]
    game = Game(rows, gains=[1, 0, 1, 1])
    results = runner(game).run(board(rows))
    assert (results[0]["status"], results[0]["done"]) == ("done", 3)


def test_only_open_battle_quests_are_played_in_order() -> None:
    from daily_battles import FW_KEYS
    quests = battle_quests(board([row(1, USE_ENERGY, 0, 100), row(2, CLEAR_SCENARIO, 0, 7),
                                  row(3, DEFEAT_DUNGEON_BOSS, 3, 3, status="claimable"),
                                  row(4, 110000, 0, 1, plan="rule"), row(5, FW_KEYS, 0, 12)]))
    # Faction Wars (keys, no energy) first, the energy quest last.
    assert [q["questId"] for q in quests] == [5, 2, 1]
    assert runner(Game([])).run(board([])) == [{"step": "battle", "status": "nothing"}]


def test_daily_battles_are_single_ordinary_battles_super_raid_only_by_the_rules() -> None:
    """The user's rules: one ordinary battle per start, on the area's auto battle; Super Raid only
    when the run's rules ask for it (ids[2]), else none (a single battle at the single price)."""
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    start = source[source.index("void start_pve_battle(const BonusRequest& request) {"):]
    start = start[:start.index("\nvoid ", 10)]
    single = start.index('model.set<int>(context, "Multiplier", wanted)')
    assert "? request.hero_ids[2] : kSingleBattle;" in start  # none asked: a single battle
    # The dialog's own Start button (one ordinary battle), after the energy and Super Raid checks.
    pressed = start.index('press_command(model, context, "StartBattle")')
    assert single < start.index('"get_StartPrice"') < pressed
    assert start.index('"not_enough_energy"') < pressed and '"StartBattle", 2' not in start
    assert 'return finish("rejected", "super_raid_unknown")' in start
    assert 'return finish("rejected", "auto_battle_off")' in start and "const int runs = 1;" in start
    # Only stages with an enabled auto battle checkbox can be fought by hand; elsewhere battles are auto.
    assert '"get_IsAutoBattleCheckboxEnabled"' in start and '"AutoBattleSelected", {user}' not in start
    assert "count_argument[" not in start  # the Nullable count stays empty: no repeat
    # The game's Account.Count throws at zero energy (the resource is missing); the agent counts itself.
    assert '"Count", {price}' not in start and '"ResourceCount", {&resource}' in start


def test_a_quest_switched_off_on_the_board_is_not_played() -> None:
    game = Game([row(1, CLEAR_SCENARIO, 0, 7)])
    quests = board([row(1, CLEAR_SCENARIO, 0, 7)])
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           enabled=lambda prototype: prototype != CLEAR_SCENARIO).run(quests)
    assert [(r["questId"], r["status"], r.get("reason")) for r in results] == [(1, "skipped", "quest_off")]
    assert not any(kind in (REQUEST_PVE_OPEN, REQUEST_PVE_START) for kind, _ in game.calls)


def fw_stage(stage_id, region, number, *, difficulty=1, boss=False, wins=10, losses=0, keys=1, passed=True):
    return {"id": stage_id, "region": region, "difficulty": difficulty, "number": number, "boss": boss, "passed": passed,
            "wins": wins, "losses": losses, "last": 0, "energy": 0, "keys": keys, "autoClimb": False}


def test_faction_wars_bosses_go_to_the_strongest_boss_the_rest_to_the_crypt_with_most_keys() -> None:
    from daily_battles import FW_BOSSES, FW_KEYS, choose_faction_stage
    import daily_rules
    rule = daily_rules.default_faction_wars()
    stages = [fw_stage(50101, 501, 1), fw_stage(50112, 501, 12), fw_stage(50114, 501, 14, boss=True),
              fw_stage(50815, 508, 15), fw_stage(50821, 508, 21, boss=True, wins=1, losses=3),  # record ignored
              fw_stage(50820, 508, 20, passed=False), fw_stage(50207, 502, 7, difficulty=2, boss=True)]
    keys = {"501": 2, "508": 5, "502": 1}
    assert choose_faction_stage(FW_KEYS, stages, keys, rule)[0]["id"] == 50821       # most keys: crypt 508, last beaten
    # The strongest boss beaten: Hard over Normal, then the stage number.
    assert choose_faction_stage(FW_BOSSES, stages, keys, rule)[0]["id"] == 50207
    assert choose_faction_stage(FW_BOSSES, stages, {**keys, "502": 0}, rule)[0]["id"] == 50821
    assert choose_faction_stage(FW_BOSSES, stages, keys, {**rule, "difficulty": "normal"})[0]["id"] == 50821
    assert choose_faction_stage(FW_KEYS, stages, {"508": 0}, rule) == (None, "no_keys")
    hard = {**rule, "difficulty": "hard"}
    assert choose_faction_stage(FW_BOSSES, stages, keys, hard)[0]["id"] == 50207
    assert choose_faction_stage(FW_KEYS, stages, keys, {**rule, "difficulty": "normal"})[0]["difficulty"] == 1
    # Normal crypt stages carry DifficultyId None (9) in the game's data: they count as Normal.
    none = [fw_stage(51620, 516, 20, difficulty=9)]
    assert choose_faction_stage(FW_KEYS, none, {"516": 3}, {**rule, "difficulty": "normal"})[0]["id"] == 51620
    # Hard first, Normal where the crypt has no Hard stage beaten (2026-12-18: "选困难就默认这个操作").
    assert choose_faction_stage(FW_KEYS, none, {"516": 3}, {**rule, "difficulty": "hard"})[0]["id"] == 51620
    # Only crypts open today: crypt 508 is closed, so crypt 501 (fewer keys) is played, its last beaten stage.
    assert choose_faction_stage(FW_KEYS, stages, keys, rule, open_crypts=[501, 502])[0]["id"] == 50114
    assert choose_faction_stage(FW_KEYS, stages, keys, rule, open_crypts=[]) == (None, "no_open_crypt")


def test_super_raid_follows_the_rule_as_far_as_the_account_can_pay() -> None:
    from daily_battles import multiplier
    assert multiplier("off", 99, 1) == 1 and multiplier("x2", 99, 1) == 2 and multiplier("x3", 99, 1) == 3
    assert multiplier("max", 5, 2) == 2 and multiplier("max", 1, 1) == 1 and multiplier("max", 3, 1) == 3


def test_faction_wars_battles_use_super_raid_and_retry_after_a_loss() -> None:
    from daily_battles import FW_KEYS
    stages = [fw_stage(50815, 508, 15)]
    game = Game([row(1, FW_KEYS, 0, 12)], gains=[0, 3, 3, 3, 3])  # a loss first, then 3 keys a battle
    game.stages = stages
    game.keys = {"508": 20}
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock).run(board([row(1, FW_KEYS, 0, 12)]))
    assert results[0]["status"] == "done"
    starts = [ids for ids in game.starts() if len(ids) == 3]
    assert starts and all(ids[0] == 50815 and ids[2] == 3 for ids in starts)  # Super Raid x3 by default


def test_faction_wars_retries_without_limit_and_moves_on_when_a_crypt_runs_out_of_keys() -> None:
    from daily_battles import FW_BOSSES
    import daily_rules
    assert daily_rules.defaults()["factionWars"]["retries"] == daily_rules.UNLIMITED
    assert "minWinRate" not in daily_rules.defaults()["battles"]
    # Rules saved before (schema 1) had one retry, the old default: now without limit.
    old = daily_rules.normalize({"schema": 1, "factionWars": {"retries": 1}, "battles": {"retries": 2}})
    assert old["factionWars"]["retries"] == -1 and old["battles"]["retries"] == 2
    assert daily_rules.normalize({"schema": 2, "factionWars": {"retries": 3}})["factionWars"]["retries"] == 3
    # Lost battles cost no keys (the user, 2026-12-09): eight losses on the strongest boss with a
    # single key, then the win, all in crypt 502. No limit means until it is won or stopped (the
    # user, 2026-12-15).
    stages = [fw_stage(50207, 502, 7, difficulty=2, boss=True), fw_stage(50114, 501, 14, boss=True)]
    rows = [row(1, FW_BOSSES, 0, 1)]
    game = Game(rows, gains=[0] * 8 + [1])
    game.stages = stages
    game.keys = {"502": 1, "501": 4}
    game.waits = 0  # every start is a battle
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           rules={"schema": 2, "factionWars": {"superRaid": "off"}}).run(board(rows))
    assert results[0]["status"] == "done"
    played = [ids[0] for ids in game.starts() if len(ids) == 3]
    assert played.count(50207) == 9 and 50114 not in played and game.keys == {"502": 0, "501": 4}
    # Won battles spend the keys: crypt 508 (6 keys, 3 a battle) pays two, then crypt 501 goes on.
    from daily_battles import FW_KEYS
    stages = [fw_stage(50815, 508, 15, keys=3), fw_stage(50114, 501, 14, keys=3)]
    rows = [row(1, FW_KEYS, 0, 12)]
    game = Game(rows, gains=[3, 3, 3, 3])
    game.stages = stages
    game.keys = {"508": 6, "501": 5}
    game.waits = 0
    log = []
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock, log=log.append,
                           rules={"schema": 2, "factionWars": {"superRaid": "off"}}).run(board(rows))
    played = [ids[0] for ids in game.starts() if len(ids) == 3]
    assert played == [50815, 50815, 50114] and game.keys == {"508": 0, "501": 2}
    assert (results[0]["status"], results[0]["reason"], results[0]["done"]) == ("failed", "no_keys", 9)
    assert any("daily_battle_next_crypt" in line and "from=508 to=501" in line for line in log)


def test_faction_wars_can_be_switched_off() -> None:
    from daily_battles import FW_BOSSES
    game = Game([row(1, FW_BOSSES, 0, 1)])
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           rules={"factionWars": {"enabled": False}}).run(board([row(1, FW_BOSSES, 0, 1)]))
    assert [(r["status"], r.get("reason")) for r in results] == [("skipped", "rule_off")]


def test_each_finished_quest_is_claimed_before_the_next_quest_starts() -> None:
    """The user's rule (2026-12-09): a quest's reward may pay for the next quest; the account's
    energy and keys are read again after a claim."""
    rows = [row(1, CLEAR_SCENARIO, 0, 2), row(2, DEFEAT_DUNGEON_BOSS, 0, 2)]
    game = Game(rows)
    claims = []

    def on_done(step):
        claims.append((step["questId"], len(game.calls)))
        game.rows[step["questId"]]["status"] = "claimed"
        return True

    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           on_done=on_done).run(board(rows))
    assert [(r["questId"], r["status"]) for r in results] == [(1, "done"), (2, "done")]
    assert [quest for quest, _ in claims] == [1, 2]
    first_claim = claims[0][1]
    assert game.calls[first_claim] == (REQUEST_PVE_STAGES, [1])  # energy and keys read again
    dungeon_starts = [index for index, (kind, ids) in enumerate(game.calls)
                      if kind == REQUEST_PVE_START and ids[0] == 21614]
    assert dungeon_starts and min(dungeon_starts) > first_claim
    # Nothing to claim: no extra read; a failing claim never stops the run.
    game = Game(rows)
    DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                 on_done=lambda step: False).run(board(rows))
    assert sum(1 for kind, _ in game.calls if kind == REQUEST_PVE_STAGES) == 1

    def broken(step):
        raise RuntimeError("agent busy")

    game = Game(rows)
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           on_done=broken).run(board(rows))
    assert [r["status"] for r in results] == ["done", "done"]


def test_the_iron_twins_keys_are_used_on_the_fortress_stage_played_last() -> None:
    """5369005 "use 6 fortress keys": the fortress stage beaten and played last, one battle a key, its
    team selection opened directly; the keys read again after each battle."""
    from daily_battles import FORTRESS_KEYS, key_of
    fortress = [{**stage(21510, 215, 10, last=700, energy=0), "keys": 1},
                {**stage(21509, 215, 9, last=200, energy=0), "keys": 1}]
    stages = STAGES + fortress
    assert choose_stage(FORTRESS_KEYS, stages, keys={"1101": 6})[0]["id"] == 21510
    assert choose_stage(FORTRESS_KEYS, stages, keys={"1101": 0}) == (None, "no_fortress_keys")
    assert choose_stage(FORTRESS_KEYS, STAGES, keys={"1101": 6}) == (None, "never_played")
    assert key_of(fortress[0]) == "1101" and key_of({"region": 503}) == "503" and key_of(STAGES[0]) is None
    assert battles_left(FORTRESS_KEYS, 2, 6, fortress[0]) == 4
    rows = [row(1, FORTRESS_KEYS, 0, 6)]
    game = Game(rows, gains=[1] * 6)
    game.stages = stages
    game.keys = {"1101": 4}
    game.waits = 0
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           rules={"schema": 2, "battles": {"superRaid": "x3"}}).run(board(rows))
    assert (results[0]["status"], results[0]["reason"], results[0]["done"]) == ("failed", "no_fortress_keys", 4)
    assert [ids for ids in game.starts()] == [[21510, 1, 1]] * 4  # single battles, whatever the Super Raid rule
    assert (REQUEST_PVE_OPEN, [21510, daily_battles.VIEW_DUNGEONS]) in game.calls and game.keys == {"1101": 0}


def test_a_fortress_battle_short_of_energy_with_keys_left_waits_for_the_energy() -> None:
    """A fortress battle costs energy too (live 2026-12-18): the game's price refusal with keys
    still held is the energy, ended "not_enough_energy" (a rerun after the energy wait), keys kept."""
    from daily_battles import FORTRESS_KEYS
    fortress = [{**stage(21510, 215, 10, last=700, energy=20), "keys": 1}]
    rows = [row(1, FORTRESS_KEYS, 0, 6)]
    game = Game(rows, gains=[1] * 6, energy_battles=2)
    game.stages = STAGES + fortress
    game.keys = {"1101": 6}
    game.waits = 0
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock).run(board(rows))
    assert (results[0]["status"], results[0]["reason"], results[0]["done"]) == ("failed", "not_enough_energy", 2)
    assert game.keys == {"1101": 4}


def test_a_fortress_price_read_as_zero_still_plays_a_battle_a_key() -> None:
    """Live 2026-12-14 (test account C): the fortress stage's price read 0, the quest "use 6 fortress keys"
    stopped "not finished" at 2/6 after two won battles (each counting one key). At least one key a
    battle: six battles for six keys."""
    from daily_battles import FORTRESS_KEYS
    fortress = [{**stage(21215, 212, 15, last=700, energy=0), "keys": 0}]
    assert battles_left(FORTRESS_KEYS, 0, 6, fortress[0]) == 6
    assert battles_left(FORTRESS_KEYS, 2, 6, fortress[0]) == 4
    rows = [row(1, FORTRESS_KEYS, 0, 6)]
    game = Game(rows, gains=[1] * 6)
    game.stages = STAGES + fortress
    game.keys = {"1101": 6}
    game.waits = 0
    results = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock,
                           rules={"schema": 2, "battles": {"retries": 1}}).run(board(rows))
    assert (results[0]["status"], results[0]["done"]) == ("done", 6)
    assert [ids for ids in game.starts()] == [[21215, 1, 1]] * 6


def test_only_areas_open_today_are_chosen() -> None:
    """Live 2026-12-14 (test account C): the fortress quest picked the affinity played last, closed that day
    (the agent refused: locked_today). The stage read marks a region closed today; a keep too."""
    from daily_battles import DEFEAT_DUNGEON_BOSS, FORTRESS_KEYS
    fortress = [{**stage(21310, 213, 10, last=900, energy=0), "keys": 1, "lockedToday": True},
                {**stage(21208, 212, 8, last=300, energy=0), "keys": 1, "lockedToday": False}]
    assert choose_stage(FORTRESS_KEYS, STAGES + fortress, keys={"1101": 6})[0]["id"] == 21208
    closed = [{**s, "lockedToday": True} for s in fortress]
    assert choose_stage(FORTRESS_KEYS, STAGES + closed, keys={"1101": 6}) == (None, "locked_today")
    keeps = [{**stage(20205, 202, 5, last=800), "lockedToday": True}, stage(20110, 201, 10, last=100)]
    assert choose_stage(DEFEAT_DUNGEON_BOSS, keeps)[0]["id"] == 20110
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    read = source[source.index("void capture_pve_stages(const BonusRequest& request) {"):]
    read = read[:read.index("\n}\n")]
    assert '"IsLockedByOpenDay", 2)' in read and '\\"lockedToday\\":' in read


class PanelNav:
    """The screens after a start pressed while a background run holds the slot: the game shows the
    background panel over the team selection (test account A, 2026-12-17)."""

    def __init__(self):
        self.screens = {"fwSelection": {}, "backgroundStatus": {}}
        self.closed = []

    def state(self):
        return {"status": "captured", "screens": dict(self.screens),
                "backgroundStatus": {"stopped": False, "results": False, "current": 3, "total": 8}}

    def overlay(self, state, top):
        self.closed.append(top)
        self.screens.pop(top, None)
        return self.state()


def test_a_battle_the_background_panel_replaced_waits_for_the_run_and_says_so() -> None:
    # Not 90 s on the panel and then "the battle did not start": the panel closed with its own button,
    # the quest stopped as background-busy (the rerun waits for the run).
    game = Game([row(1, CLEAR_SCENARIO, 2, 7)])
    nav = PanelNav()
    log = []
    battles = DailyBattles(game.ask, game.read_board, sleep=game.sleep, clock=game.clock, log=log.append)
    battles.nav = nav
    try:
        battles.wait({"questId": 1, "required": 7}, 2)
    except daily_battles.BattleStop as stop:
        assert str(stop) == "background_busy"
    else:
        raise AssertionError("no stop")
    assert nav.closed == ["backgroundStatus"]
    assert game.now < 10
    assert any(line.startswith("daily_battle_background_busy") for line in log)

def test_lost_menu_keeps_two_of_three_and_does_not_block_other_quests():
    rows = [row(1, CLEAR_SCENARIO, 0, 3), row(2, DEFEAT_DUNGEON_BOSS, 0, 1)]
    game = Game(rows, credit={21614: 2})
    battles = runner(game)
    start = battles.start
    def third(stage, *args):
        if stage == 1203 and game.rows[1]["done"] == 2:
            raise daily_battles.BattleStop("not_on_battleMenu")
        return start(stage, *args)
    battles.start = third
    results = battles.run(board(rows))
    assert [(r["status"], r["done"]) for r in results] == [("failed", 2), ("done", 1)]
