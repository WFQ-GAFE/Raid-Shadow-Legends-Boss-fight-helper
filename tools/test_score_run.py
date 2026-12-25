import time
from pathlib import Path

import score_run as sr
import daily_ui as ui


class Game:
    def __init__(self, **options):
        self.points, self.gain, self.energy, self.gems = 95, 4, 100, 100
        self.bottles, self.starts, self.replays, self.charges = 0, 0, 0, []
        self.now, self.screen, self.overlay = 0, "pveSelection", False
        self.change = self.uncertain = self.interrupt = False
        settings = dict(user=123)
        if options.get("mode") != "normal":
            settings.update(id=12, end=int(time.time() * 1000) + 200000, solo=False, target=100)
        self.run = sr.Run({**settings, **options}, self.request, self.board, lambda s: None, lambda: self.now)
        self.run.wait = self.wait

    def board(self):
        return {"events": [dict(id=12, solo=False, end=self.run.end, points=self.points),
                           dict(id=12, solo=True, end=self.run.end, points=999)]}

    def wait(self, seconds):
        self.now += seconds
        if seconds == 30:
            self.energy += 10
        if self.interrupt:
            self.run.stop.set()
        self.run.check()

    def request(self, kind, ids, timeout):
        if kind == 15:
            return dict(status="captured", userId=123, energy=self.energy, gems=self.gems,
                        screens={self.screen: 1}, battle={"active": False},
                        selection=dict(stage=2079010, heroes=[33 if self.change and self.replays else 22], stamp=9))
        if kind == 7:
            return dict(status="captured", stages=[dict(id=2079010, energy=10, region=207, passed=True)])
        if kind == 9:
            assert ids == [2079010, 1, 1, 123, 9] and self.energy >= 10
            self.starts += 1
            self.energy -= 10
            self.screen = "dungeonResult"
            self.points += self.gain
            return dict(status="submitted")
        if kind == 17:
            if ids == [999]:
                return dict(status="captured", views=[{"enabled": True, "class": sr.OFFER, "n": 7}] if self.overlay else [])
            return dict(context={"class": sr.OFFER, "values": {"IconUrl": "UI/Icons/Bmi/ResourceEnergyMax",
                                                              "InboxCount": self.bottles}})
        assert kind == 16
        if ids[0] == ui.PVE_RESTART:
            self.replays += 1
            self.screen = "pveSelection"
        elif ids[0] in (sr.OPEN, sr.CLOSE):
            self.overlay = ids[0] == sr.OPEN
        else:
            self.charges.append(ids[0])
            assert ids[1:5] == [123, 2079010, 9, 10]
            self.overlay = False
            if self.bottles:
                assert ids[0] == sr.INBOX and ids[-1] == 1
                self.bottles -= 1
            else:
                assert ids[0] == sr.GEMS and ids[-1] == 41
                self.gems -= 40
            if not self.uncertain:
                self.energy += 10
        return dict(status="pressed")

    def play(self):
        self.run.run()
        assert not self.run.snapshot()["running"]
        return self.run.snapshot()["status"]


def test_target_at_start_and_crossing_mid_run():
    game = Game()
    assert game.play() == "reached" and (game.starts, game.replays) == (2, 1)
    game = Game(target=95)
    assert game.play() == "reached" and not game.starts
    game = Game(solo=True)
    assert game.play() == "reached" and not game.starts


def test_normal_repeat_no_event_or_limit_stops_only_at_energy_or_manual_stop():
    for limit in (None, 3):
        game = Game(mode="normal", limit=limit)
        game.run.board = lambda: (_ for _ in ()).throw(AssertionError("unexpected event query"))
        game.energy = 310
        assert game.play() == ("energy" if limit is None else "limit")
        assert game.starts == (31 if limit is None else 3)
        assert game.run.state["mode"] == "normal" and game.run.state["points"] is None
        assert not game.charges
    game = Game(mode="normal")
    game.interrupt = True
    assert game.play() == "stopped" and game.starts == 1


def test_normal_without_score_still_checks_team_and_refill_budget():
    game = Game(mode="normal", inbox=1, gems=40, confirmed=True)
    game.energy, game.bottles = 0, 1
    assert game.play() == "energy" and game.charges == [sr.INBOX, sr.GEMS]
    game = Game(mode="normal")
    game.change = True
    assert game.play() == "changed" and game.starts == 1


def test_invalid_mixed_mode_never_starts_without_goal():
    for values in ({"mode": "normal", "target": 100}, {"id": None}, {"mode": "normal", "limit": 0},
                   {"mode": "normal", "id": 12}, {"mode": "normal", "limit": -1}, {"mode": "invalid"}):
        try:
            Game(**values)
        except sr.Halt as error:
            assert str(error) == "invalid"
        else:
            raise AssertionError(values)


def test_score_and_limit_stop_at_first_condition():
    game = Game(limit=4)
    assert game.play() == "reached" and game.starts == 2
    game = Game(limit=1)
    assert game.play() == "limit" and game.starts == 1
    game = Game(limit=None)
    assert game.play() == "reached" and game.starts == 2


def test_points_missing_stale_or_replaced_and_limit():
    game = Game()
    game.gain = 0
    assert game.play() == "unchanged" and game.starts == 1 and not game.replays
    game = Game(limit=1)
    assert game.play() == "limit" and game.starts == 1
    game = Game()
    game.points = None
    assert game.play() == "missing" and not game.starts
    game = Game()
    game.run.board = lambda: {"events": [dict(id=12, solo=False, end=game.run.end+1, points=10)]}
    assert game.play() == "ended" and not game.starts


def test_wrong_dungeon_rejected_before_spending():
    game = Game(gems=40, confirmed=True)
    game.energy = 0
    game.run.board = lambda: {"events": [dict(id=12, solo=False, kind="DragonTurnAttack", end=game.run.end, points=5)]}
    assert game.play() == "wrongStage" and not game.starts and not game.charges


def test_changed_team_and_stop_during_battle():
    game = Game()
    game.change = True
    assert game.play() == "changed" and game.starts == 1
    game = Game()
    game.interrupt = True
    assert game.play() == "stopped" and game.starts == 1 and not game.replays


def test_no_spending_by_default_or_without_confirmation():
    game = Game()
    game.energy = 0
    assert game.play() == "energy" and not game.charges and not game.starts
    for args in (dict(gems=40), dict(inbox=1), dict(confirmed=True, gems=15), dict(limit=True)):
        try:
            Game(**args)
        except sr.Halt:
            continue
        raise AssertionError(args)


def test_inbox_first_then_gems_then_no_more_than_budget():
    game = Game(gems=40, inbox=1, confirmed=True, target=200)
    game.energy, game.bottles = 0, 1
    assert game.play() == "energy" and game.charges == [sr.INBOX, sr.GEMS] and game.starts == 2
    assert game.run.state["spent"] == 40 and game.run.state["bottles"] == 1
    game = Game(gems=40, confirmed=True)
    game.energy, game.bottles = 0, 1
    assert game.play() == "energy" and not game.charges


def test_wait_for_energy_and_do_not_repeat_uncertain_charge():
    game = Game(regen=True)
    game.energy = 0
    assert game.play() == "reached" and game.now >= 60 and not game.charges
    game = Game(gems=400, confirmed=True)
    game.energy, game.uncertain = 0, True
    assert game.play() == "refillFailed" and game.charges == [sr.GEMS] and not game.starts


def test_game_thread_verifies_resource_type_price_and_one_unit_before_press():
    source = (Path(__file__).parents[1] / "src/agent/agent.cpp").read_text(encoding="utf8")
    check = source[source.index("bool score_energy("):source.index("void press_ui(const BonusRequest& request) {")]
    press = check.index('"OnPurchaseClick"')
    for marker in ("ResourceEnergyMax", "ResourceIcons/Gem", 'slider, "Value"', "!= 41", "list.size() == 1",
                   "squad_stamp", "capture_account_user_id", "energy >= r.hero_ids[4]", "CanPurchase"):
        assert check.index(marker) < press
