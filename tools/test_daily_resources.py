from __future__ import annotations

from pathlib import Path

import random

import daily_rules
from daily_resources import (ACCESSORY, ARTIFACT, ARTIFACT_LEVEL, ASCEND, FULL_ASCEND, LEVEL_UP, MARKET, MIX, SELL,
                             SUMMON, DailyResources, ascend_candidates, choose_brew, choose_champion, choose_item,
                             choose_shard, potions_only, slider_full)
from daily_ui import (ARTIFACT_OPEN, ARTIFACT_POWER_UP, ARTIFACT_SELL, ASCEND as ASCEND_PRESS, ASCEND_SLIDER,
                      CONFIRM_SELL, CLOSE, CONFIRM_MARKET_BUY, HOME, LEVEL_UP as LEVEL_UP_PRESS,
                      LEVEL_UP_DONE, MARKET_BUY, MARKET_HERO_BUY, MIX as MIX_PRESS, MIXER_ONE, MIXER_RECIPE, OPEN_MIXER, PRIZE_BUY,
                      REQUEST_UI_POKE, REQUEST_UI_PRESS, REQUEST_UI_PROBE, REQUEST_UI_STATE, SCREEN_KIND, SHARD, SUMMON_LOCATION, SUMMON_ONE,
                      TAVERN_BREW, TAVERN_DESELECT, TAVERN_HERO, TAVERN_TAB, VAULT_CONFIRM, VILLAGE_BUILDING,
                      Navigator)

KIND_NAME = {kind: name for name, kind in SCREEN_KIND.items()}


def junk(piece):
    """A piece the agent lets the run sell: never upgraded, at most 3 stars and Rare, free, in no preset."""
    return (not piece["worn"] and not piece["preset"] and piece["level"] == 0 and piece["rank"] <= 3
            and piece["rarity"] <= 3)


class Village:
    """A fake game: the village, the portal and the market, and the quests they move."""

    def __init__(self, quests, *, shards=None, selected=3, items=None, heroes=10, slots=100, location=1,
                 vault=0, vault_slots=0, notice=True, potions=None, mix_price=None, champions=None, brews=None,
                 main=None, silver=10_000_000, artifacts=None, outcomes=None, upgrade_price=None, ascend_cost=10,
                 window="prizeInfo", window_price=None, mixes_after=0):
        # A market item that is not a champion: the item window (live 2026-12-13: Cancel and Get, Get
        # buys at once), or the older purchase question; the window's price (default the listed one).
        self.window, self.window_price = window, window_price
        # The tavern's Level Up tab: champions [id, rank, level, affinity, ascension, rarity], brews held,
        # the champion chosen.
        self.champions = {row[0]: (list(row) + [0, 1][len(row) - 4:]) if len(row) < 6 else list(row)
                          for row in champions or []}
        self.steps, self.ascend_cost, self.ascend_shown = 1, ascend_cost, False
        self.brews = dict(brews or {})
        self.main, self.brew_chosen, self.level_shown = main, 0, False
        self.silver = silver
        # The Power Up screen: pieces {id, rank, level, rarity, worn, failed}, attempt outcomes in order.
        self.artifacts = {piece["id"]: {"failed": 0, "rarity": 1, "worn": False, "kind": 1, "preset": False, **piece}
                          for piece in artifacts or []}
        self.open_extra, self.selling = [], False  # ARTIFACT_OPEN's kinds and levels asked; a sale's question
        self.sale_asks = None  # the piece the sale question names (None: the piece being sold)
        self.crossed = 0  # unknown questions closed with their cross
        self.outcomes = list(outcomes or [])
        self.upgrade_price = upgrade_price or {"2": 500}
        self.piece = 0
        self.potions = dict(potions or {})  # held potions by ResourceTypeId
        self.mix_price = mix_price or {"2": 10000}
        self.tab, self.mix_selected = 0, 0
        self.mixes, self.mixes_after = 0, mixes_after  # the mixer's slider (mixes); after a mix
        self.location, self.vault, self.vault_slots = location, vault, vault_slots
        self.notice = notice  # the game's notice on the first switch to the Vault
        self.now = 0.0
        self.stack = ["village"]
        self.shown = {0: 0.0}
        self.quests = {q["questId"]: dict(q) for q in quests}
        self.shards = dict(shards or {})
        self.selected = selected
        self.items = [dict(item) for item in items or []]
        self.heroes, self.slots = heroes, slots
        self.presses = []

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def push(self, name):
        self.stack.append(name)
        self.shown[len(self.stack) - 1] = self.now

    def bump(self, prototype):
        for quest in self.quests.values():
            if quest["prototypeId"] == prototype and quest["status"] == "open":
                quest["done"] += 1
                if quest["done"] >= quest["required"]:
                    quest["status"] = "claimable"

    def ask(self, kind, ids, timeout):
        assert 1 <= len(ids) <= 8 and all(isinstance(value, int) and 0 < value <= 0x7FFFFFFF for value in ids), ids
        if kind == REQUEST_UI_STATE:
            screens = {name: int((self.now - self.shown[index]) * 1000) for index, name in enumerate(self.stack)}
            answer = {"status": "captured", "battle": {"active": False}, "screens": {**screens, "villageMain": 0}}
            if "portal" in self.stack:
                answer["portal"] = {"blocked": False, "heroes": self.heroes, "slots": self.slots, "selected": self.selected,
                                    "shards": {str(key): value for key, value in self.shards.items()},
                                    "location": self.location, "vaultEnabled": self.vault_slots > 0,
                                    "vault": self.vault, "vaultSlots": self.vault_slots}
            if "tavern" in self.stack:
                answer["tavern"] = {"tab": self.tab, "fuse": True}
                if self.tab == 0:
                    tavern = answer["tavern"]
                    # As the game (2026-12-11 live): the brews are listed only once a champion is chosen,
                    # and the used-materials count stays 0 with a brew chosen.
                    tavern.update({"used": 0, "price": 1000, "busy": False,
                                   "done": self.level_shown, "heroMaterials": 0, "otherMaterials": 0,
                                   "silver": self.silver,
                                   "brews": [[brew, count, 1 if brew == self.brew_chosen else 0, 1]
                                             for brew, count in self.brews.items()] if self.main else []})
                    if self.main:
                        hero = self.champions[self.main]
                        tavern["main"] = {"id": hero[0], "grade": hero[1], "level": hero[2], "element": hero[3]}
                    else:
                        tavern["heroes"] = [row[:3] for row in self.champions.values()]
                if self.tab == 3:
                    # The Ascend tab: rows [id, rank, level, ascension, rarity]; the slider [value, min, max]
                    # in steps; the price of the slider's steps in potions 101.
                    tavern = answer["tavern"]
                    tavern["done"] = self.ascend_shown
                    if self.main:
                        hero = self.champions[self.main]
                        left = hero[1] - hero[4]
                        need = self.ascend_cost * self.steps
                        tavern.update({"can": left > 0, "slider": [self.steps, 1, max(1, left)],
                                       "required": [[101, need, 1 if self.potions.get(101, 0) >= need else 0]],
                                       "main": {"id": hero[0], "grade": hero[1], "level": hero[2],
                                                "ascension": hero[4], "rarity": hero[5], "maxAscended": False}})
                    else:
                        tavern["heroes"] = [[row[0], row[1], row[2], row[4], row[5]] for row in self.champions.values()]
            if self.stack[-1] == "artifactUpgrade":
                piece = self.artifacts[self.piece]
                answer["artifactUpgrade"] = {"id": piece["id"], "tab": 0, "busy": False, "max": piece["level"] >= 16,
                                             "price": dict(self.upgrade_price), "rank": piece["rank"],
                                             "level": piece["level"], "rarity": piece["rarity"], "kind": piece["kind"],
                                             "failed": piece["failed"], "free": not piece["worn"],
                                             "silver": self.silver}
            if self.stack[-1] == "mixer":
                material = {str(self.mix_selected - 1): 10} if self.mix_selected else {}
                answer["mixer"] = {"source": 1, "selected": self.mix_selected, "count": 10 * self.mixes,
                                   "mixes": self.mixes,
                                   "enough": bool(self.mix_selected) and self.potions.get(self.mix_selected - 1, 0) >= 10,
                                   "price": dict(self.mix_price) if self.mix_selected else {}, "material": material,
                                   "recipes": [[potion, 1] for potion in (102, 103, 142, 143)]}
            if self.stack[-1] == "heroInfo":
                answer["heroInfo"] = dict(self.page)
            if "market" in self.stack:
                answer["market"] = [dict(item) for item in self.items]
            if self.stack[-1] == "messageBox":
                asks = self.piece if self.sale_asks is None else self.sale_asks
                answer["messageBox"] = {"marketBuy": not self.selling, "sell": self.selling and asks != -1,
                                        "sellArtifact": max(asks, 0) if self.selling else 0}
            if self.stack[-1] == "prizeInfo":
                answer["prizeInfo"] = {"action": 1, "price": dict(self.window_price or {"2": self.page["silver"]}),
                                       "buttons": ["Close", "<GetButtons>b__35_0"]}
            return answer
        if kind == REQUEST_UI_PROBE and ids[0] == SCREEN_KIND["messageBox"] + 1 and self.stack[-1] == "messageBox":
            return {"status": "captured", "context": {"class": "MessageBoxContext", "commands": ["CrossAction"],
                                                       "values": {}, "children": []}}
        if kind == REQUEST_UI_POKE and ids[0] == SCREEN_KIND["messageBox"] + 1 and self.stack[-1] == "messageBox":
            self.crossed += 1
            self.selling = False
            self.stack.pop()
            return {"status": "pressed"}
        assert kind == REQUEST_UI_PRESS
        button, argument = ids[0], ids[1] - 1
        top = self.stack[-1]
        self.presses.append((button, argument, top))
        if button == VILLAGE_BUILDING and top == "village":
            self.push({1: "portal", 2: "market", 3: "tavern"}[argument])
        elif button == TAVERN_TAB and top == "tavern":
            self.tab = argument
        elif button == TAVERN_HERO and top == "tavern" and self.tab == 0 and not self.main:
            hero = self.champions[argument]
            if hero[2] >= hero[1] * 10:
                return {"status": "rejected", "reason": "hero_max_level"}
            self.main = argument
        elif button == TAVERN_DESELECT and top == "tavern" and self.main:
            self.main, self.brew_chosen = None, 0
        elif button == TAVERN_BREW and top == "tavern" and self.main and not self.brew_chosen:
            if not 5501 <= argument <= 5505 or self.brews.get(argument, 0) <= 0:
                return {"status": "rejected", "reason": "no_brews"}
            self.brew_chosen = argument
        elif button == LEVEL_UP_PRESS and top == "tavern" and self.main and self.brew_chosen:
            hero = self.champions[self.main]
            hero[2] = min(hero[1] * 10, hero[2] + 3)
            self.brews[self.brew_chosen] -= 1
            self.brew_chosen, self.level_shown = 0, True
            self.silver -= 1000
            self.bump(LEVEL_UP)
        elif button == LEVEL_UP_DONE and top == "tavern" and self.level_shown:
            self.level_shown = False
        elif button == ARTIFACT_OPEN:
            # The agent's pick: the cheapest piece no champion wears, of the kind asked (ids[2]), below
            # the level asked (ids[3]); a junk piece to sell.
            pieces = ids[2] - 1 if len(ids) > 2 else 0
            toward = (ids[3] - 1 if len(ids) > 3 else 0) or 16
            self.open_extra.append((pieces, toward))
            free = [piece for piece in self.artifacts.values() if not piece["worn"]]
            if pieces == 3:
                free = [piece for piece in free if junk(piece)]
                key = lambda piece: (piece["rank"], piece["rarity"], piece["id"])  # noqa: E731
            else:
                free = [piece for piece in free if piece["level"] < toward
                        and (pieces == 0 or (pieces == 2) == (piece["kind"] >= 7))]
                key = lambda piece: (piece["rank"], toward - piece["level"], piece["rarity"], piece["id"])  # noqa: E731
            if argument:
                free = [piece for piece in free if piece["id"] == argument]
            if not free:
                return {"status": "rejected", "reason": "no_junk_artifact" if pieces == 3 else "no_artifact"}
            self.piece = min(free, key=key)["id"]
            self.push("artifactUpgrade")
        elif button == ARTIFACT_POWER_UP and top == "artifactUpgrade" and argument == self.piece:
            piece = self.artifacts[self.piece]
            if self.outcomes.pop(0):
                piece["level"] += 1
                for quest in self.quests.values():
                    if quest["prototypeId"] == ARTIFACT_LEVEL and piece["kind"] < 7 and piece["level"] == quest.get("level"):
                        self.bump(ARTIFACT_LEVEL)
            else:
                piece["failed"] += 1
            self.silver -= int(self.upgrade_price["2"])
            self.bump(ARTIFACT)
            if piece["kind"] >= 7:
                self.bump(ACCESSORY)
        elif button == ARTIFACT_SELL and top == "artifactUpgrade" and argument == self.piece:
            if not junk(self.artifacts[self.piece]):
                return {"status": "rejected", "reason": "not_junk"}
            self.selling = True
            self.push("messageBox")
        elif button == CONFIRM_SELL and top == "messageBox" and self.selling and argument == self.piece:
            del self.artifacts[self.piece]
            self.selling, self.piece = False, 0
            self.stack = self.stack[:-2]  # the question and the sold piece's screen close
            self.bump(SELL)
        elif button == TAVERN_HERO and top == "tavern" and self.tab == 3 and not self.main:
            self.main, self.steps = argument, 1
        elif button == ASCEND_SLIDER and top == "tavern" and self.tab == 3 and self.main:
            hero = self.champions[self.main]
            self.steps = max(1, hero[1] - hero[4]) if argument else 1
        elif button == ASCEND_PRESS and top == "tavern" and self.tab == 3 and self.main:
            hero = self.champions[self.main]
            need = self.ascend_cost * self.steps
            if hero[4] >= hero[1] or self.potions.get(101, 0) < need:
                return {"status": "rejected", "reason": "not_enough_potions"}
            self.potions[101] -= need
            hero[4] += self.steps
            self.ascend_shown, self.steps = True, 1
            self.bump(ASCEND)
            for quest in self.quests.values():
                if quest["prototypeId"] == FULL_ASCEND and hero[4] == hero[1] == quest.get("level"):
                    self.bump(FULL_ASCEND)
        elif button == LEVEL_UP_DONE and top == "tavern" and self.tab == 3 and self.ascend_shown:
            self.ascend_shown = False
        elif button == OPEN_MIXER and top == "tavern" and self.tab == 3:
            self.push("mixer")
        elif button == MIXER_RECIPE and top == "mixer":
            # As the game (live 2026-12-13): the potion picked is the ingredient, its recipe makes the
            # next grade, shown at 0 mixes.
            if argument % 10 == 3:  # a top grade makes nothing
                return {"status": "rejected", "reason": "recipe_unavailable"}
            self.mix_selected, self.mixes = argument + 1, 0
        elif button == MIXER_ONE and top == "mixer" and argument == self.mix_selected and self.mixes == 0:
            self.mixes = 1
        elif button == MIX_PRESS and top == "mixer" and argument == self.mix_selected:
            if self.mixes != 1:
                return {"status": "rejected", "reason": "not_one"}
            self.potions[argument - 1] -= 10
            self.potions[argument] = self.potions.get(argument, 0) + 1
            self.mixes = self.mixes_after
            self.bump(MIX)
        elif button == SHARD and top == "portal":
            self.selected = argument
        elif button == SUMMON_ONE and top == "portal":
            if self.selected != argument or self.shards.get(argument, 0) <= 0:
                return {"status": "rejected", "reason": "other_shard"}
            if (self.vault if self.location == 2 else self.heroes) >= (self.vault_slots if self.location == 2 else self.slots):
                return {"status": "rejected", "reason": "full"}
            self.shards[argument] -= 1
            if self.location == 2:
                self.vault += 1
            else:
                self.heroes += 1
            self.bump(SUMMON)
            self.push("summonResult")
        elif button == CLOSE and KIND_NAME[argument] == top:
            self.stack.pop()
        elif button == SUMMON_LOCATION and top == "portal" and argument != self.location:
            if argument == 2 and self.notice:
                self.notice = False
                self.push("vaultConfirm")
            else:
                self.location = argument
        elif button == VAULT_CONFIRM and top == "vaultConfirm":
            self.stack.pop()
            self.location = 2
        elif button == HOME:
            self.stack = ["village"]
        elif button == MARKET_BUY and top == "market":
            self.pending = argument
            item = next(i for i in self.items if i["id"] == argument)
            hero = item["type"] in (3, 4)
            # A champion's page: its Get button goes once bought (the page stays open).
            self.page = {"item": argument, "buy": True, "busy": False, "silver": item["silver"], "gems": 0, "other": 0}
            self.push("heroInfo" if hero else self.window)
        elif button == MARKET_HERO_BUY and top == "heroInfo" and argument == self.pending:
            if self.heroes >= self.slots:
                self.push("buySlots")
            else:
                self.heroes += 1
                self.page["buy"] = False
                self.items = [item for item in self.items if item["id"] != self.pending]
                self.bump(MARKET)
        elif button == CONFIRM_MARKET_BUY and top == "messageBox":
            self.stack.pop()
            self.items = [item for item in self.items if item["id"] != self.pending]
            self.bump(MARKET)
        elif button == PRIZE_BUY and top == "prizeInfo":
            price = self.window_price or {"2": self.page["silver"]}
            if price != {"2": argument}:  # the agent's own check: the price asked for
                return {"status": "rejected", "reason": "other_price"}
            self.stack.pop()
            self.silver -= argument
            self.items = [item for item in self.items if item["id"] != self.pending]
            self.bump(MARKET)
        else:
            return {"status": "rejected", "reason": f"not_on_{top}"}
        return {"status": "pressed"}

    def read_board(self):
        return {"status": "captured", "daily": list(self.quests.values()), "advanced": []}


def quest(quest_id, prototype, done, required):
    return {"questId": quest_id, "prototypeId": prototype, "name": f"q{prototype}", "done": done, "required": required,
            "status": "open", "plan": "rule"}


def run(game, rules=None, enabled=lambda prototype: True, log=None):
    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    resources = DailyResources(game.ask, game.read_board, rules, nav=nav, sleep=game.sleep, clock=game.clock,
                               enabled=enabled, log=(log.append if log is not None else lambda line: None))
    return resources.run(game.read_board())


def test_rules_pick_shards_and_items() -> None:
    assert choose_shard({1: 0, 3: 4}, [1]) is None and choose_shard({1: 0, 3: 4}, [1, 3]) == 3
    items = [{"id": 1, "type": 2, "silver": 100_000}, {"id": 2, "type": 1, "silver": 300_000},
             {"id": 3, "type": 0, "silver": 0, "gems": 50}, {"id": 4, "type": 0, "silver": 20_000, "gems": 10}]
    assert choose_item(items, True)["id"] == 2 and choose_item(items, False)["id"] == 1
    assert choose_item([items[2], items[3]], True) is None  # gems are never spent
    assert daily_rules.defaults()["resources"] == {"summon": {"enabled": True, "shards": [1]},
                                                   "market": {"enabled": True, "mysteryFirst": True},
                                                   "mix": {"enabled": True, "potion": 143},
                                                   "levelUp": {"enabled": True}, "artifact": {"enabled": True},
                                                   "accessory": {"enabled": True}, "artifactLevel": {"enabled": True},
                                                   "sell": {"enabled": True}, "ascend": {"enabled": True},
                                                   "fullAscend": {"enabled": True}, "forgeSet": {"enabled": True},
                                                   "forgeBooster": {"enabled": True}}


def test_summons_use_mystery_shards_one_at_a_time() -> None:
    game = Village([quest(1, SUMMON, 0, 2)], shards={1: 5, 3: 2})
    log = []
    results = run(game, log=log)
    assert [(r["status"], r["done"]) for r in results] == [("done", 2)]
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 1), (SHARD, 1), (SUMMON_ONE, 1), (CLOSE, SCREEN_KIND["summonResult"]),
        (SUMMON_ONE, 1), (CLOSE, SCREEN_KIND["summonResult"])]
    assert game.shards == {1: 3, 3: 2} and sum("daily_resource_spend kind=summon shard=1" in line for line in log) == 2


def test_without_allowed_shards_the_quest_is_skipped() -> None:
    game = Village([quest(1, SUMMON, 0, 1)], shards={1: 0, 3: 9})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "no_shards")]
    assert not any(button == SUMMON_ONE for button, _, _ in game.presses)
    rules = {"resources": {"summon": {"shards": [1, 3]}}}
    game = Village([quest(1, SUMMON, 0, 1)], shards={1: 0, 3: 9})
    assert run(game, rules)[0]["status"] == "done" and game.shards[3] == 8


def test_the_market_buys_a_mystery_shard_for_silver() -> None:
    items = [{"id": 11, "type": 2, "silver": 90_000}, {"id": 12, "type": 1, "silver": 140_000},
             {"id": 13, "type": 0, "silver": 0, "gems": 100}]
    # Live 2026-12-13: the shard opens the item window, its Get bought it at the listed price.
    game = Village([quest(1, MARKET, 0, 1)], items=items)
    assert run(game)[0]["status"] == "done"
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 2), (MARKET_BUY, 12), (PRIZE_BUY, 140_000)]
    assert game.silver == 10_000_000 - 140_000
    # The older purchase question still answered.
    game = Village([quest(1, MARKET, 0, 1)], items=items, window="messageBox")
    assert run(game)[0]["status"] == "done"
    assert [(button, argument) for button, argument, _ in game.presses][-1] == (CONFIRM_MARKET_BUY, 0)
    # A window at another price (or in another currency): closed, nothing bought.
    for price in ({"2": 150_000}, {"1": 10}):
        game = Village([quest(1, MARKET, 0, 1)], items=items, window_price=price)
        log = []
        assert [(r["status"], r.get("reason")) for r in run(game, log=log)] == [("failed", "not_a_silver_purchase")]
        assert not any(button == PRIZE_BUY for button, _, _ in game.presses) and game.silver == 10_000_000
        assert game.stack[-1] != "prizeInfo" and any("daily_resource_market_window item=12" in l for l in log)
    game = Village([quest(1, MARKET, 0, 1)], items=items)
    run(game, {"resources": {"market": {"mysteryFirst": False}}})
    assert (MARKET_BUY, 11) in [(button, argument) for button, argument, _ in game.presses]
    game = Village([quest(1, MARKET, 0, 1)], items=[items[2]])
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "nothing_to_buy")]


def test_switched_off_quests_and_rules_are_skipped_and_the_market_comes_last() -> None:
    game = Village([quest(2, MARKET, 0, 1), quest(1, SUMMON, 0, 1)], shards={1: 1},
                   items=[{"id": 5, "type": 1, "silver": 1000}])
    results = run(game)
    assert [r["prototypeId"] for r in results] == [SUMMON, MARKET] and all(r["status"] == "done" for r in results)
    game = Village([quest(1, SUMMON, 0, 1)], shards={1: 1})
    assert run(game, enabled=lambda prototype: False)[0]["reason"] == "quest_off"
    game = Village([quest(1, SUMMON, 0, 1)], shards={1: 1})
    assert run(game, {"resources": {"summon": {"enabled": False}}})[0]["reason"] == "rule_off"
    assert not game.presses


def test_a_finished_resource_quest_is_claimed_before_the_next() -> None:
    game = Village([quest(2, MARKET, 0, 1), quest(1, SUMMON, 0, 1)], shards={1: 1},
                   items=[{"id": 5, "type": 1, "silver": 1000}])
    claimed = []

    def on_done(step):
        claimed.append((step["questId"], len(game.presses)))
        return True

    nav = Navigator(game.ask, sleep=game.sleep, clock=game.clock, rng=random.Random(5))
    DailyResources(game.ask, game.read_board, None, nav=nav, sleep=game.sleep, clock=game.clock,
                   on_done=on_done).run(game.read_board())
    assert [quest_id for quest_id, _ in claimed] == [1, 2]
    market_buy = next(index for index, (button, _, _) in enumerate(game.presses) if button == MARKET_BUY)
    assert claimed[0][1] <= market_buy  # the summon's reward before the market


def test_a_full_roster_summons_to_the_vault_with_the_portals_own_switch() -> None:
    """2026-12-09 ("斗士背包已满"): the user, switch to the other storage, the summon screen has
    the option. The game's notice on the first switch is answered with Continue."""
    game = Village([quest(1, SUMMON, 0, 2)], shards={1: 5}, heroes=100, slots=100, vault=10, vault_slots=50)
    log = []
    results = run(game, log=log)
    assert [(r["status"], r["done"]) for r in results] == [("done", 2)]
    presses = [(button, argument) for button, argument, _ in game.presses]
    assert presses[:4] == [(VILLAGE_BUILDING, 1), (SUMMON_LOCATION, 2), (VAULT_CONFIRM, 0), (SHARD, 1)]
    assert game.vault == 12 and game.heroes == 100 and any("daily_resource_summon_to from=1 to=2" in l for l in log)
    # The Vault full too: one switch at most, then the quest stops with its reason.
    game = Village([quest(1, SUMMON, 0, 2)], shards={1: 5}, heroes=100, slots=100, vault=50, vault_slots=50)
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("failed", "roster_full")]
    assert not any(button in (SUMMON_LOCATION, SUMMON_ONE) for button, _, _ in game.presses)
    game = Village([quest(1, SUMMON, 0, 1)], shards={1: 5}, heroes=100, slots=100, location=2, vault=50,
                   vault_slots=50)
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("failed", "roster_full")]
    assert sum(button == SUMMON_LOCATION for button, _, _ in game.presses) == 1


def test_type_three_market_offer_can_show_prize_instead_of_hero():
    # 2026-12-24, test account B: market slot 6, type 3, actual front prizeInfo.
    class PrizeInstead(Village):
        def ask(self, kind, ids, timeout):
            result = super().ask(kind, ids, timeout)
            if kind == REQUEST_UI_PRESS and ids[0] == MARKET_BUY:
                self.stack[-1] = "prizeInfo"
            return result

    for price, expected in (({"2": 6000}, "done"), ({"2": 9000}, "failed"), ({"4": 40}, "failed")):
        game = PrizeInstead([quest(1, MARKET, 0, 1)], items=[dict(id=6, type=3, silver=6000)], window_price=price)
        log = []
        assert run(game, log=log)[0]["status"] == expected
        assert sum(action == PRIZE_BUY for action, _, _ in game.presses) == int(expected == "done")
        assert not any(action == MARKET_HERO_BUY for action, _, _ in game.presses)
        assert any("daily_market_dialog item=6 type=3" in line and "front=prizeInfo" in line for line in log)
        assert game.now < 10


def test_market_does_not_buy_again_on_missing_quest_credit():
    game = Village([quest(1, MARKET, 0, 1)], items=[dict(id=n, type=1, silver=5000) for n in (1, 2)])
    game.bump = lambda prototype: None
    assert run(game)[0]["reason"] == "no_progress"
    assert sum(action == PRIZE_BUY for action, _, _ in game.presses) == 1


def test_a_market_champion_is_bought_on_its_page_and_a_full_roster_buys_a_shard() -> None:
    """2026-12-09: a champion in the market opens its page, no question ("没有弹出购买确认")."""
    items = [{"id": 2, "type": 3, "silver": 6000}, {"id": 7, "type": 1, "silver": 9000}]
    game = Village([quest(1, MARKET, 0, 1)], items=items)
    assert run(game, {"resources": {"market": {"mysteryFirst": False}}})[0]["status"] == "done"
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 2), (MARKET_BUY, 2), (MARKET_HERO_BUY, 2)]
    # A full roster: the game's slot offer (for gems) is left, and a shard bought instead.
    game = Village([quest(1, MARKET, 0, 1)], items=items, heroes=100, slots=100)
    log = []
    assert run(game, {"resources": {"market": {"mysteryFirst": False}}}, log=log)[0]["status"] == "done"
    presses = [(button, argument) for button, argument, _ in game.presses]
    assert presses[2:] == [(MARKET_HERO_BUY, 2), (HOME, 0), (VILLAGE_BUILDING, 2), (MARKET_BUY, 7),
                           (PRIZE_BUY, 9000)]
    assert any("daily_resource_roster_full item=2" in line for line in log)


def test_the_agent_presses_the_vault_switch_the_champion_page_and_home_as_the_game_does() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    def case(name):
        body = source[source.index(f"case {name}: {{"):]
        return body[:body.index("\n        case ")]
    switch = case("kUiPressSummonLocation")
    assert 'if (location == argument) return finish("rejected", "already_there");' in switch
    assert switch.index("already_there") < switch.index('press_command(model, vault, "HandleClick")')
    hero = case("kUiPressMarketHeroBuy")
    for guard in ('"not_this_item"', '"not_silver"', '"purchase_running"', '"no_buy_button"'):
        assert hero.index(guard) < hero.index('press_handler(model, info, "TryBuyHero")')
    home = case("kUiPressHome")
    assert "int key = kViewVillage;" in home and "constexpr int kViewVillage = 1032;" in source
    # The item window's Get: a purchase, in silver alone, at the price asked, its one button besides Close.
    prize = case("kUiPressPrizeBuy")
    for guard in ('"not_a_purchase"', '"not_silver"', '"other_price"', '"no_get_button"'):
        assert prize.index(guard) < prize.index('press_command(model, buy, "OnClick")')
    assert 'std::strcmp(name, "Close") == 0' in prize and "constexpr int kUiPressPrizeBuy = 47;" in source
    # The slot offer is a screen only to be closed: no press of the agent reaches its buttons.
    assert "kUiBuySlots" not in source[source.index("void press_ui(const BonusRequest& request) {"):]


def test_a_superior_arcane_potion_is_mixed_in_the_tavern_one_at_a_time() -> None:
    """The user, 2026-12-09: mix one Superior Arcane Potion in the potion mixer by default."""
    game = Village([quest(1, MIX, 0, 1)], potions={142: 25})
    log = []
    assert [(r["status"], r["done"]) for r in run(game, log=log)] == [("done", 1)]
    # Live 2026-12-13: Greater Arcane (142) picked shows the recipe into 143 at 0 mixes; + makes one.
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 3), (TAVERN_TAB, 3), (OPEN_MIXER, 0), (MIXER_RECIPE, 142), (MIXER_ONE, 143),
        (MIX_PRESS, 143)]
    assert game.potions == {142: 15, 143: 1}
    assert any("daily_resource_spend kind=mix potion=143 count=1 silver=10000" in line for line in log)
    # Two mixes asked: the recipe kept, one mix set again after each (whatever the slider shows after).
    for after in (0, 1):
        game = Village([quest(1, MIX, 0, 2)], potions={142: 25}, mixes_after=after)
        assert [(r["status"], r["done"]) for r in run(game)] == [("done", 2)]
        assert sum(button == MIXER_RECIPE for button, _, _ in game.presses) == 1 and game.potions[143] == 2
    # A lesser potion cannot be mixed (no recipe makes it): the rule keeps the default.
    assert daily_rules.normalize({"resources": {"mix": {"potion": 141}}})["resources"]["mix"]["potion"] == 143
    assert daily_rules.normalize({"resources": {"mix": {"potion": 132}}})["resources"]["mix"]["potion"] == 132
    # Not enough Greater Arcane Potions: skipped, nothing mixed.
    game = Village([quest(1, MIX, 0, 1)], potions={142: 9})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "not_enough_potions")]
    assert not any(button == MIX_PRESS for button, _, _ in game.presses)
    # A price in anything but silver (gems): never mixed.
    game = Village([quest(1, MIX, 0, 1)], potions={142: 25}, mix_price={"2": 10000, "4": 5})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("failed", "not_silver")]
    assert not any(button == MIX_PRESS for button, _, _ in game.presses)
    # Switched off in the rules.
    game = Village([quest(1, MIX, 0, 1)], potions={142: 25})
    assert run(game, {"resources": {"mix": {"enabled": False}}})[0]["reason"] == "rule_off"
    assert daily_rules.normalize({"resources": {"mix": {"potion": 999}}})["resources"]["mix"]["potion"] == 143


def test_the_agent_mixes_only_the_potion_asked_for_for_silver_and_potions() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    body = source[source.index("case kUiPressMix: {"):]
    body = body[:body.index("\n        case ")]
    press = body.index('press_handler(model, mixer, "OnMixButtonClick")')
    for guard in ('"not_the_potion_mixer"', '"other_potion"', '"not_one"', '"not_silver"',
                  '"material_not_potions"', '"not_enough_potions"'):
        assert body.index(guard) < press, guard
    # One mix is the slider at 1 (live 2026-12-13: _selectedCount counts the ingredient potions).
    assert 'property_int(model, mixer, "_sliderCount") != 1) return finish("rejected", "not_one")' in body
    one = source[source.index("case kUiPressMixerOne: {"):]
    one = one[:one.index("\n        case ")]
    for guard in ('"other_potion"', '"not_zero"'):
        assert one.index(guard) < one.index('press_command(model, mixer, "OnPlusButtonClick")'), guard
    pick = source[source.index("case kUiPressMixerRecipe: {"):]
    pick = pick[:pick.index("\n        case ")]
    assert 'press_command(model, item, "OnItemSelect")' in pick and '"OnSelect"' not in pick


def test_the_portal_opens_on_its_summon_tab_as_a_tap_on_it_does() -> None:
    """The portal building has no click handler (2026-12-09: no_handler_OnClick): the agent opens
    the portal dialog on its Summon tab; the other buildings keep their own click."""
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    case = source[source.index("case kUiPressVillageBuilding: {"):]
    case = case[:case.index("case kUiPressShard:")]
    portal = case.index("if (argument == 1) {")
    assert '"PortalDialogContextState"' in case and "kViewPortalDialog" in case
    assert 'model.set<int>(state, "Tab", 0);' in case and portal < case.index('press_handler(model, building, "OnClick")')
    assert "constexpr int kViewPortalDialog = 1035;" in source


def test_the_lowest_champion_and_its_own_brew_are_chosen() -> None:
    """The user, 2026-12-09: XP brews only, for the champion of the lowest rank and level. Every brew
    levels every affinity (the game's texts); its own affinity's brings more XP."""
    heroes = [[101, 3, 30], [102, 2, 5], [103, 1, 9], [104, 1, 3], [105, 1, 10]]
    assert choose_champion(heroes) == 104 and choose_champion([[105, 1, 10], [101, 3, 30]]) is None
    brews = [[5501, 2, 0, 1], [5503, 0, 0, 1], [5505, 5, 0, 1], [5506, 9, 0, 1]]
    assert choose_brew(brews, 1) == 5501 and choose_brew(brews, 3) == 5505
    assert choose_brew([[5502, 3, 0, 1], [5504, 7, 0, 1]], 1) == 5504  # the brew held most
    assert choose_brew([[5506, 9, 0, 1], [5501, 1, 1, 1], [5502, 4, 0, 0]], 1) is None  # never the XP Barrel


def test_the_tavern_levels_the_lowest_champion_with_brews_one_at_a_time() -> None:
    champions = [[101, 3, 30, 1], [102, 2, 5, 2], [103, 1, 9, 1], [104, 1, 3, 3]]
    game = Village([quest(1, LEVEL_UP, 0, 3)], champions=champions, brews={5501: 2, 5503: 0, 5505: 5, 5506: 9})
    log = []
    assert [(r["status"], r["done"]) for r in run(game, log=log)] == [("done", 3)]
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 3), (TAVERN_HERO, 104), (TAVERN_BREW, 5505), (LEVEL_UP_PRESS, 0), (LEVEL_UP_DONE, 0),
        (TAVERN_BREW, 5505), (LEVEL_UP_PRESS, 0), (LEVEL_UP_DONE, 0), (TAVERN_BREW, 5505), (LEVEL_UP_PRESS, 0),
        (LEVEL_UP_DONE, 0)]
    assert game.brews == {5501: 2, 5503: 0, 5505: 2, 5506: 9} and game.champions[104][2] == 10
    assert sum("daily_resource_spend kind=levelUp champion=104" in line for line in log) == 3


def test_a_champion_at_its_top_level_or_chosen_before_is_put_back() -> None:
    # At its top level after the first level-up: the next lowest, with its own affinity's brew.
    game = Village([quest(1, LEVEL_UP, 0, 2)], champions=[[103, 1, 9, 1], [104, 1, 8, 3]], brews={5501: 1, 5505: 1})
    assert run(game)[0]["status"] == "done"
    presses = [(button, argument) for button, argument, _ in game.presses]
    assert presses[1:5] == [(TAVERN_HERO, 104), (TAVERN_BREW, 5505), (LEVEL_UP_PRESS, 0), (LEVEL_UP_DONE, 0)]
    assert presses[5:] == [(TAVERN_DESELECT, 0), (TAVERN_HERO, 103), (TAVERN_BREW, 5501), (LEVEL_UP_PRESS, 0),
                           (LEVEL_UP_DONE, 0)]
    # A champion the tavern showed chosen (not this quest's): its slot emptied first.
    game = Village([quest(1, LEVEL_UP, 0, 1)], champions=[[102, 2, 5, 2], [104, 1, 3, 3]], brews={5505: 1}, main=102)
    assert run(game)[0]["status"] == "done"
    assert [(button, argument) for button, argument, _ in game.presses][1:3] == [(TAVERN_DESELECT, 0), (TAVERN_HERO, 104)]


def test_without_brews_the_tavern_quest_is_skipped_and_the_champion_put_back() -> None:
    # The brews show only with a champion chosen: chosen, no brew, put back, nothing leveled.
    game = Village([quest(1, LEVEL_UP, 0, 3)], champions=[[104, 1, 3, 3]], brews={5506: 9})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "no_brews")]
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (VILLAGE_BUILDING, 3), (TAVERN_HERO, 104), (TAVERN_DESELECT, 0)]
    assert game.champions[104][2] == 3 and game.brews == {5506: 9}
    game = Village([quest(1, LEVEL_UP, 0, 3)], champions=[[104, 1, 10, 3]], brews={5505: 2})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "no_champion_to_level")]
    game = Village([quest(1, LEVEL_UP, 0, 3)], champions=[[104, 1, 3, 3]], brews={5505: 2})
    assert run(game, {"resources": {"levelUp": {"enabled": False}}})[0]["reason"] == "rule_off" and not game.presses


def test_the_agent_levels_up_with_one_brew_and_never_a_champion_as_material() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    body = source[source.index("        case kUiPressTavernHero:\n"):source.index("        case kUiPressArtifactOpen: {")]
    hero = body.index('click(item, "OnItemClick", "tavern_hero "')
    assert body.index('"champion_chosen"') < hero and body.index('"hero_max_level"') < hero
    level_up = body.index('click(level_up, "OnLevelUpButtonClick"')
    for guard in ('"champion_as_material"', '"not_a_brew"', '"not_one_brew"', '"level_up_running"',
                  '"not_enough_silver"'):
        assert body.index(guard) < level_up, guard
    assert "constexpr int kBrewLast = 5505;" in source  # 5506, the XP Barrel, is not a brew here


def test_the_cheapest_free_artifact_is_upgraded_one_attempt_at_a_time() -> None:
    """The user, 2026-12-09: the cheapest piece (no champion wears it; the lowest rank, then level),
    the same piece for the whole quest; failed attempts count too."""
    pieces = [{"id": 1, "rank": 5, "level": 0}, {"id": 2, "rank": 1, "level": 0, "worn": True},
              {"id": 3, "rank": 1, "level": 2, "rarity": 2}, {"id": 4, "rank": 1, "level": 2, "rarity": 1},
              {"id": 5, "rank": 2, "level": 0}]
    game = Village([quest(1, ARTIFACT, 0, 4)], artifacts=pieces, outcomes=[False, True, False, True])
    log = []
    assert [(r["status"], r["done"]) for r in run(game, log=log)] == [("done", 4)]
    assert [(button, argument) for button, argument, _ in game.presses] == [
        (ARTIFACT_OPEN, 0), (ARTIFACT_POWER_UP, 4), (ARTIFACT_POWER_UP, 4), (ARTIFACT_POWER_UP, 4),
        (ARTIFACT_POWER_UP, 4)]
    assert (game.artifacts[4]["level"], game.artifacts[4]["failed"]) == (4, 2) and game.artifacts[2]["level"] == 0
    assert sum("daily_resource_spend kind=artifact piece=4" in line for line in log) == 4
    # A price in anything but silver: never upgraded. Too little silver: skipped.
    game = Village([quest(1, ARTIFACT, 0, 4)], artifacts=pieces, outcomes=[True] * 4, upgrade_price={"2": 500, "4": 1})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("failed", "not_silver")]
    assert not any(button == ARTIFACT_POWER_UP for button, _, _ in game.presses)
    game = Village([quest(1, ARTIFACT, 0, 4)], artifacts=pieces, outcomes=[True] * 4, silver=100)
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "not_enough_silver")]
    # Every piece worn: skipped.
    game = Village([quest(1, ARTIFACT, 0, 4)], artifacts=[pieces[1]], outcomes=[True] * 4)
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "no_artifact")]


def test_the_agent_upgrades_only_a_free_piece_with_single_attempts_for_silver() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    body = source[source.index("case kUiPressArtifactPowerUp: {"):]
    body = body[:body.index("\n        case ")]
    press = body.index('press_handler(model, upgrade, "OnPowerUpClick")')
    for guard in ('"other_artifact"', '"upgrade_running"', '"artifact_max_level"', '"not_silver"', '"artifact_worn"',
                  '"not_enough_silver"'):
        assert body.index(guard) < press, guard
    assert "OnGradationUpgradeClick" not in source and "InstantUpgrade" not in source  # never runs or gems
    pick = source[source.index("void* cheapest_free_artifact("):]
    pick = pick[:pick.index("\n}\n")]
    # Attempts: the lowest rank, then level (the user's rule); a quest's level: the fewest levels to go.
    assert "candidates.push_back({{rank, toward > 0 ? top - level : level, rarity, id}, artifact})" in pick
    assert "artifact_free(model, pool, artifact)" in pick and "<ReadOnly>k__BackingField" in pick
    # A junk piece to sell: never upgraded, at most 3 stars and Rare, checked again (presets, the checkroom).
    assert "if (level != 0 || rank > kJunkMaxRank || rarity > kJunkMaxRarity) continue;" in pick
    assert "pieces != kPiecesJunk || artifact_junk(model, pool, user, artifact)" in pick
    assert "constexpr int kJunkMaxRank = 3;" in source and "constexpr int kJunkMaxRarity = 3;" in source



def test_the_agent_reads_what_the_live_game_showed_on_2026_12_11() -> None:
    """Every resource-quest read checked live on test account C (game 12.00) after "no brews", "no artifact"
    and "not enough materials" were shown wrongly."""
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    resource = source[source.index("long long account_resource("):]
    resource = resource[:resource.index("\n}\n")]
    assert '"RawValues"), 8192)' in resource  # a grown account has far more than 64 resources
    items = source[source.index("std::vector<void*> tavern_items("):]
    items = items[:items.index("\n}\n")]
    assert '{"_heroes", "_heroesWithMaterials"}' in items  # the brews are only in the second list
    chosen = source[source.index("int forge_boosters_chosen("):]
    chosen = chosen[:chosen.index("\n}\n")]
    assert '"_selectedCount") > 0) ++slotted;' in chosen  # a slot's count is the kind's held count
    pool = source[source.index("ArtifactPool artifact_pool("):]
    pool = pool[:pool.index("\n}\n")]
    assert '"ArtifactStorageResolver"' in pool and '"_cachedArtifacts"' in pool and '"UpdatedArtifacts"' in pool
    opening = source[source.index("case kUiPressArtifactOpen: {"):]
    opening = opening[:opening.index("\n        case ")]
    assert '"get_Overlays"' in opening and '"get_Routing"' not in opening  # not in the routing table
    tavern = source[source.index("        case kUiPressTavernHero:\n"):source.index("        case kUiPressForgeSet:")]
    assert "if (chosen.brews != 1) return finish(\"rejected\", \"not_one_brew\");" in tavern


def leveled(quest_row, level):
    return {**quest_row, "level": level}


def test_the_accessory_quest_upgrades_only_accessories() -> None:
    pieces = [{"id": 1, "rank": 1, "level": 0, "kind": 1}, {"id": 2, "rank": 2, "level": 0, "kind": 7},
              {"id": 3, "rank": 1, "level": 0, "kind": 8, "worn": True}]
    game = Village([quest(1, ACCESSORY, 0, 3)], artifacts=pieces, outcomes=[False, True, False])
    log = []
    assert [(r["status"], r["done"]) for r in run(game, log=log)] == [("done", 3)]
    assert game.open_extra == [(2, 16)]  # accessories only, asked of the agent
    assert [argument for button, argument, _ in game.presses if button == ARTIFACT_POWER_UP] == [2, 2, 2]
    assert game.artifacts[1]["level"] == 0 and game.artifacts[3]["level"] == 0
    assert sum("daily_resource_spend kind=artifact piece=2" in line for line in log) == 3


def test_the_accessory_quest_opens_its_own_piece_after_the_artifact_quests_screen() -> None:
    """Live 2026-12-14 (test account C): the artifact quest left its Power Up screen open and the accessory
    quest took that artifact as its own (other_piece_kind). Each quest opens its own piece."""
    pieces = [{"id": 1, "rank": 1, "level": 0, "kind": 1}, {"id": 2, "rank": 2, "level": 0, "kind": 7}]
    game = Village([quest(1, ARTIFACT, 0, 2), quest(2, ACCESSORY, 0, 2)], artifacts=pieces, outcomes=[True] * 4)
    assert [(r["status"], r["done"]) for r in run(game)] == [("done", 2), ("done", 2)]
    assert game.open_extra == [(0, 16), (2, 16)]  # any piece, then accessories only
    assert [argument for button, argument, _ in game.presses if button == ARTIFACT_POWER_UP] == [1, 1, 2, 2]
    assert (game.artifacts[1]["level"], game.artifacts[2]["level"]) == (2, 2)


def test_artifacts_go_to_the_quests_level_the_fewest_levels_to_go_first() -> None:
    """110204 "upgrade 2 artifacts to level 2": the cheapest artifacts below that level, each until it
    reaches it; accessories and worn pieces untouched."""
    pieces = [{"id": 1, "rank": 1, "level": 0}, {"id": 2, "rank": 1, "level": 1}, {"id": 3, "rank": 2, "level": 0},
              {"id": 4, "rank": 1, "level": 0, "worn": True}, {"id": 5, "rank": 1, "level": 1, "kind": 9}]
    game = Village([leveled(quest(1, ARTIFACT_LEVEL, 0, 2), 2)], artifacts=pieces, outcomes=[True, False, True, True])
    assert [(r["status"], r["done"]) for r in run(game)] == [("done", 2)]
    assert set(game.open_extra) == {(1, 2)}  # artifacts only, below level 2
    assert [argument for button, argument, _ in game.presses if button == ARTIFACT_POWER_UP] == [2, 1, 1, 1]
    assert (game.artifacts[1]["level"], game.artifacts[2]["level"]) == (2, 2)
    assert game.artifacts[3]["level"] == 0 and game.artifacts[4]["level"] == 0 and game.artifacts[5]["level"] == 1
    # The quest's level unread: skipped, nothing spent.
    game = Village([quest(1, ARTIFACT_LEVEL, 0, 2)], artifacts=pieces, outcomes=[True] * 4)
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "no_level")]
    assert not game.presses


def test_only_junk_is_sold_one_piece_at_a_time() -> None:
    pieces = [{"id": 1, "rank": 2, "level": 0, "rarity": 2}, {"id": 2, "rank": 1, "level": 0, "rarity": 1},
              {"id": 3, "rank": 1, "level": 3}, {"id": 4, "rank": 1, "level": 0, "rarity": 4},
              {"id": 5, "rank": 4, "level": 0}, {"id": 6, "rank": 1, "level": 0, "worn": True},
              {"id": 7, "rank": 1, "level": 0, "preset": True}]
    game = Village([quest(1, SELL, 0, 3)], artifacts=pieces)
    log = []
    assert [(r["status"], r.get("reason"), r["done"]) for r in run(game, log=log)] == [("skipped", "no_junk_artifact", 2)]
    assert sorted(game.artifacts) == [3, 4, 5, 6, 7]  # upgraded, Epic, 4 stars, worn, in a preset: kept
    assert [(button, argument) for button, argument, _ in game.presses if button in (ARTIFACT_SELL, CONFIRM_SELL)] == [
        (ARTIFACT_SELL, 2), (CONFIRM_SELL, 2), (ARTIFACT_SELL, 1), (CONFIRM_SELL, 1)]
    assert set(game.open_extra) == {(3, 16)}
    assert sum("daily_resource_spend kind=sell" in line for line in log) == 2


def test_a_sale_question_for_another_piece_or_unknown_is_closed_with_its_cross() -> None:
    # 12.00 (2026-12-15, test account C): the sale question names the piece it sells; another piece, or a
    # question the tool does not know, is closed with its own cross (the game's cancel), never
    # answered, and the run goes on instead of every later screen being blocked by it.
    pieces = [{"id": 2, "rank": 1, "level": 0, "rarity": 1}]
    for asks in (7, -1):
        game = Village([quest(1, SELL, 0, 1)], artifacts=pieces)
        game.sale_asks = asks
        log = []
        assert [(r["status"], r.get("reason")) for r in run(game, log=log)] == [("failed", "not_a_sale")]
        assert sorted(game.artifacts) == [2] and game.crossed == 1 and game.stack[-1] != "messageBox"
        assert not any(button == CONFIRM_SELL for button, _, _ in game.presses)
        assert any("daily_resource_sell_question_unknown" in line for line in log)


def test_the_ascension_choosers() -> None:
    rows = [[1, 3, 30, 0, 1], [2, 3, 30, 2, 2], [3, 4, 40, 0, 4], [4, 2, 20, 2, 1], [5, 3, 30, 1, 1], [6, 3, 30, 0, 3]]
    assert ascend_candidates(rows) == [1, 5, 2, 6]  # at most Rare, below their rank's top; the lowest rarity, ascension
    assert ascend_candidates(rows, 3) == [2, 5, 1, 6]  # rank 3: the fewest steps to go, then rarity
    assert potions_only([[101, 10, 1], [2, 5000, 1]]) and not potions_only([[101, 10, 0]])
    assert not potions_only([[4, 10, 1]]) and not potions_only([])  # never gems; nothing read: no
    assert slider_full({"ascension": 0, "grade": 3}, [3, 1, 3]) and slider_full({"ascension": 1, "grade": 3}, [2, 1, 2])
    assert slider_full({"ascension": 1, "grade": 3}, [3, 2, 3]) and not slider_full({"ascension": 1, "grade": 3}, [1, 1, 1])


def test_ascension_steps_one_at_a_time_on_the_lowest_champion() -> None:
    champions = [[1, 3, 30, 1, 0, 1], [2, 3, 30, 1, 0, 4], [3, 2, 20, 1, 2, 1]]
    game = Village([quest(1, ASCEND, 0, 2)], champions=champions, potions={101: 100})
    log = []
    assert [(r["status"], r["done"]) for r in run(game, log=log)] == [("done", 2)]
    assert game.champions[1][4] == 2 and game.champions[2][4] == 0 and game.champions[3][4] == 2
    assert [argument for button, argument, _ in game.presses if button == ASCEND_PRESS] == [0, 0]
    assert game.potions[101] == 80 and sum("daily_resource_spend kind=ascend champion=1" in line for line in log) == 2


def test_a_full_ascension_only_when_its_whole_price_is_held() -> None:
    champions = [[1, 3, 30, 1, 0, 1], [2, 3, 30, 1, 2, 2], [3, 4, 40, 1, 3, 1]]
    game = Village([leveled(quest(1, FULL_ASCEND, 0, 1), 3)], champions=champions, potions={101: 15})
    assert [(r["status"], r["done"]) for r in run(game)] == [("done", 1)]
    assert game.champions[2][4] == 3 and game.champions[1][4] == 0 and game.champions[3][4] == 3
    assert [(button, argument) for button, argument, _ in game.presses if button in (ASCEND_SLIDER, ASCEND_PRESS)] == [
        (ASCEND_PRESS, 1)]  # one step to go: the slider is at its end already
    # Too few potions for any whole ascension: each champion looked at and put back, nothing ascended.
    game = Village([leveled(quest(1, FULL_ASCEND, 0, 1), 3)], champions=champions[:1], potions={101: 15})
    assert [(r["status"], r.get("reason")) for r in run(game)] == [("skipped", "ascension_unpaid")]
    assert game.champions[1][4] == 0 and not any(button == ASCEND_PRESS for button, _, _ in game.presses)
    assert any(button == ASCEND_SLIDER and argument == 1 for button, argument, _ in game.presses)


def test_the_agent_sells_only_junk_and_ascends_for_potions_only() -> None:
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    sell = source[source.index("case kUiPressArtifactSell: {"):]
    sell = sell[:sell.index("case kUiPressConfirmSell:")]
    assert sell.index('"not_junk"') < sell.index('"OnSellClick"')
    confirm = source[source.index("case kUiPressConfirmSell: {"):]
    confirm = confirm[:confirm.index("\n        case ")]
    assert confirm.index('"ambiguous_sale_buttons"') < confirm.index('press_command(model, button, "OnClick")')
    junk = source[source.index("bool artifact_junk("):]
    junk = junk[:junk.index("\n}\n")]
    for check in ('"_level") == 0', "kJunkMaxRank", "kJunkMaxRarity", "artifact_free(", "artifact_kept("):
        assert check in junk, check
    ascend = source[source.index("case kUiPressAscend: {"):]
    ascend = ascend[:ascend.index("case kUiPressArtifactOpen:")]
    press = ascend.index('"OnAscendButtonClick"')
    assert ascend.index('"not_enough_potions"') < press and ascend.index('"slider_elsewhere"') < press
    payable = source[source.index("bool ascend_price_payable("):]
    payable = payable[:payable.index("\n}\n")]
    assert "type != kResourceSilver && (type < 101 || type > 143)" in payable  # potions and silver only


def test_the_sale_question_is_known_through_the_shared_question_box() -> None:
    # 12.00 (2026-12-15, test account C): the sale asks through ResourceUtils.OpenResourceConfirmationMessageBox;
    # its OK button runs that box's own lambda, which calls the callback the Sell click gave it.
    source = (Path(__file__).resolve().parents[1] / "src" / "agent" / "agent.cpp").read_text(encoding="utf-8")
    callback = source[source.index("void* button_callback("):]
    callback = callback[:callback.index("\n}\n")]
    assert '"m_target"' in callback and '"callback"' in callback
    runs = source[source.index("bool button_runs("):]
    runs = runs[:runs.index("\n}\n")]
    assert "button_callback(model, button)" in runs
    finder = source[source.index("void* message_box_button("):]
    finder = finder[:finder.index("\n}\n")]
    assert "button_runs(model, button, origin)" in finder
    confirm = source[source.index("case kUiPressConfirmSell: {"):]
    confirm = confirm[:confirm.index("case kUiPressClose:")]
    assert 'button_runs(model, entry, "OnSellClick")' in confirm and "matching != 1" in confirm
    # 12.00 live (2026-12-15): the box runs <SellConfirmationCallback>b__N of ArtifactExtensions.Sell's
    # closure, which holds the artifact; pressed only for the piece asked for, one such button.
    sale = source[source.index("SaleQuestion sale_question("):]
    sale = sale[:sale.index("\n}\n")]
    assert '"SellConfirmationCallback"' in sale and '"CS$<>8__locals1"' in sale and "matching == 1" in sale
    assert "sale.artifact != argument" in confirm and confirm.index("sale_question(") < confirm.index("OnClick")

def test_market_price_is_rechecked_before_buy_or_fallback():
    class DelayedPrice(Village):
        reads = 0
        def ask(self, kind, ids, timeout):
            result = super().ask(kind, ids, timeout)
            if "heroInfo" in result:
                self.reads += 1
                if self.reads <= self.delay:
                    result["heroInfo"].update(silver=0, gems=5)
            return result
    for delay, expected in [(2, MARKET_HERO_BUY), (100, PRIZE_BUY)]:
        game = DelayedPrice([quest(1, MARKET, 0, 1)], items=[dict(id=2, type=4, silver=39000),
                                                             dict(id=7, type=1, silver=41000)])
        game.delay = delay
        log = []
        result = run(game, {"resources": {"market": {"mysteryFirst": False}}}, log=log)
        assert result[0]["status"] == "done"
        assert [a for a, _, _ in game.presses if a in (MARKET_HERO_BUY, PRIZE_BUY)] == [expected]
        assert any("expected=39000 silver=0 gems=5" in line for line in log)
