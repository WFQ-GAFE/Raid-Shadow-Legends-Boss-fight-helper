"""The daily board's quests that spend resources, by the user's rules, through the game's screens.

Rules (daily_rules "resources", the user's of 2026-12-07, editable in the tool):
- summon (110000 "summon {0} champions"): only the shard types the rule allows, in its order
  (default Mystery only); with none of them left the quest is skipped with its reason. When the
  place summoned champions go to is full, the portal's own switch sends them to the other (the
  roster or the Vault, the user's wish of 2026-12-09), at most once a quest;
- market (110200 "buy an item in the market"): a Mystery Shard first, else the cheapest item; for
  silver only, never an item priced in gems or anything else. A champion is bought on its page
  (its Get button); with a full roster the game offers slots for gems: closed, and a shard instead;
- mix (5366001 "mix 1 affinity potion"): the potion mixer, one potion at a time (default a
  Superior Arcane Potion, the user's of 2026-12-09); paid in silver and potions only;
- levelUp (110003 "level up champions in the tavern {0} times"): XP brews only, one bottle a level-up,
  for the champion of the lowest rank and level below its top level, kept until it reaches it; the
  brew of its affinity first (more XP; every brew levels every affinity), else the XP Brew, else the
  brew held most. Never a champion as material, never the XP Barrel; no brews: skipped (the user's
  rule of 2026-12-09);
- artifact (110203 "try to upgrade artifacts/accessories {0} times"): one Power Up attempt a click
  (a failed one counts too) on the cheapest piece no champion wears: the lowest rank, then level, then
  rarity, kept for the quest (the user's rule of 2026-12-09); silver only;
- accessory (5366002 "try to upgrade accessories {0} times"): the same, accessories only;
- artifactLevel (110204 "upgrade {0} artifacts to level {1}"): the same, artifacts only, each piece
  below that level upgraded until it reaches it, then the next cheapest (the fewest levels to go);
- sell (5366003 "sell {0} artifacts/accessories"): only junk, one piece at a time: never upgraded, at
  most 3 stars and Rare, worn by no champion, in no preset (the agent checks each again); the lowest
  rank, then rarity; the game's question answered with its own sell button;
- ascend (110001 "ascend a champion {0} times"): the tavern's Ascend tab, one ascension step at a
  time, paid in potions and silver only, all held; champions of at most Rare rarity, the lowest rarity,
  then ascension, kept while their next step pays;
- fullAscend (110006 "fully ascend a {1}-star champion"): a champion of that rank and at most Rare,
  the fewest steps to go, ascended all the way in one Ascend only when the whole price is held;
- forgeSet (5367000 / 5367001 "craft 1 Resilience / Perception artifact in the Forge") and forgeBooster
  (5367004 "use 1 booster in the Forge"): one piece at a time, the set's lowest star range the account
  can pay, in forge materials and silver only; no booster for a set quest, exactly one for the booster
  quest (the one held most that the recipe takes), crafting the set of an open set quest so that one
  craft serves both (the user's rule of 2026-12-09: the least material, no extra material). The piece
  is shown by the game and closed; a question (the storage warning) is closed and stops the quest.

How, as a player does: village -> the building (Portal, Market) -> the shard or the item -> its button
(the market's purchase question answered with its own buy button) -> the result shown and closed; the
tavern -> its Ascend tab -> the potion mixer -> the potion -> Mix; the tavern's Level Up tab -> the
champion -> a brew -> Level Up; the piece's Power Up screen (opened on the client, as its own Power Up
button opens it) -> Power Up. One summon, purchase, level-up or attempt at a time; after each the
quest's progress is read again. Every spend is logged.
"""
from __future__ import annotations

import random
import time
from typing import Any, Callable

import daily_rules
import daily_ui

SUMMON = 110000   # summon {0} champions
MARKET = 110200   # buy an item in the market
MIX = 5366001     # mix 1 affinity potion (an advanced quest)
LEVEL_UP = 110003  # level up champions in the tavern {0} times
ARTIFACT = 110203  # try to upgrade artifacts/accessories {0} times
ACCESSORY = 5366002  # try to upgrade accessories {0} times (an advanced quest)
ARTIFACT_LEVEL = 110204  # upgrade {0} artifacts to level {1}
SELL = 5366003     # sell {0} artifacts/accessories (an advanced quest)
ASCEND = 110001    # ascend a champion {0} times
FULL_ASCEND = 110006  # fully ascend a {1}-star champion
FORGE_RESILIENCE = 5367000  # craft 1 Resilience artifact in the Forge (an advanced quest)
FORGE_PERCEPTION = 5367001  # craft 1 Perception artifact in the Forge
FORGE_BOOSTER = 5367004     # use 1 booster in the Forge
FORGE_SETS = {FORGE_RESILIENCE: 37, FORGE_PERCEPTION: 38}  # ArtifactSetKindId HpAndDefence, AccuracyAndSpeed
KIND = {SUMMON: "summon", MARKET: "market", MIX: "mix", LEVEL_UP: "levelUp", ARTIFACT: "artifact",
        ACCESSORY: "accessory", ARTIFACT_LEVEL: "artifactLevel", SELL: "sell", ASCEND: "ascend",
        FULL_ASCEND: "fullAscend", FORGE_RESILIENCE: "forgeSet", FORGE_PERCEPTION: "forgeSet",
        FORGE_BOOSTER: "forgeBooster"}
SUPPORTED = set(KIND)
# Summons and potions first, the market last; junk is sold before the upgrades (they take the cheapest
# pieces too, and a piece upgraded once is no longer sold).
# The booster quest's craft comes first: it crafts the set of an open set quest, one craft for both.
ORDER = [SUMMON, MIX, LEVEL_UP, ASCEND, FULL_ASCEND, SELL, ARTIFACT, ACCESSORY, ARTIFACT_LEVEL, FORGE_BOOSTER,
         FORGE_RESILIENCE, FORGE_PERCEPTION, MARKET]

MYSTERY_SHARD_ITEM = 1      # MagicShopItemTypeId.ShardMystery
HERO_ITEMS = (3, 4)         # MagicShopItemTypeId.HeroCommon, HeroUncommon: bought on the champion's page
ROSTER, VAULT = 1, 2        # where summoned champions go (the portal's switch)
SILVER = 2                  # ResourceTypeId.Silver
ASCEND_TAB = 3              # TavernTabsType.Ascend: the potion mixer's button
LEVEL_UP_TAB = 0            # TavernTabsType.LevelUp
OWN_BREW = {1: 5501, 2: 5502, 3: 5503, 4: 5504}  # affinity -> its brew (BlackMarketItemId Magic .. Void Brew)
XP_BREW = 5505              # the XP Brew; 5506, the XP Barrel, is never used
BREWS = (5501, 5502, 5503, 5504, XP_BREW)
ARTIFACT_MAX_LEVEL = 16
ASCEND_MAX_RARITY = 3       # champions the ascension quests may ascend: at most Rare (HeroRarity)
ASCEND_TRIES = 6            # champions tried in one quest before it stops (each one looked at, put back)
# Ends a quest the account cannot do now (nothing spent): skipped, not failed.
CANNOT = ("no_shards", "nothing_to_buy", "stopped", "not_enough_potions", "no_potion_recipe", "mixer_locked",
          "no_brews", "no_champion_to_level", "not_enough_silver", "no_artifact", "no_junk_artifact",
          "no_champion_to_ascend", "no_level", "ascension_unpaid", "not_enough_materials", "no_boosters",
          "storage_full")
RESULT_WAIT = 30.0          # longest wait for a summon's or a purchase's result
PROGRESS_WAIT = 8.0         # the quest's progress arrives a moment after the server answers
IDLE_LIMIT = 2              # spends in a row that brought no progress: stop


class ResourceStop(Exception):
    """Ends one resource quest: nothing allowed to spend, or the game refused."""


def resource_quests(board: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [row for key in ("daily", "advanced") for row in board.get(key) or []
            if row.get("prototypeId") in SUPPORTED and row.get("status") == "open"
            and isinstance(row.get("required"), int) and row["required"] > 0]
    return sorted(rows, key=lambda row: ORDER.index(row["prototypeId"]))


def _row(board: dict[str, Any] | None, quest_id: Any) -> dict[str, Any] | None:
    return next((row for key in ("daily", "advanced") for row in (board or {}).get(key) or []
                 if row.get("questId") == quest_id), None)


def choose_shard(shards: dict[int, int], allowed: list[int]) -> int | None:
    """The first allowed shard type the account holds."""
    return next((shard for shard in allowed if shards.get(shard, 0) > 0), None)


def location_full(portal: dict[str, Any]) -> bool:
    """Whether the place summoned champions go to (the roster, or the Vault) has no room."""
    if portal.get("location") == VAULT:
        count, slots = int(portal.get("vault") or 0), int(portal.get("vaultSlots") or 0)
    else:
        count, slots = int(portal.get("heroes") or 0), int(portal.get("slots") or 0)
    return slots > 0 and count >= slots


def choose_item(items: list[dict[str, Any]], mystery_first: bool, champions: bool = True) -> dict[str, Any] | None:
    """A silver-only item: a Mystery Shard first (when the rule says so), else the cheapest (no
    champion once the roster turned out full)."""
    silver = [item for item in items if int(item.get("silver") or 0) > 0 and not item.get("gems") and not item.get("other")
              and (champions or item.get("type") not in HERO_ITEMS)]
    if mystery_first:
        mystery = [item for item in silver if item.get("type") == MYSTERY_SHARD_ITEM]
        if mystery:
            return min(mystery, key=lambda item: int(item["silver"]))
    return min(silver, key=lambda item: int(item["silver"])) if silver else None


def choose_champion(heroes: list[Any]) -> int | None:
    """The champion to level: the lowest rank, then the lowest level, below its rank's top level
    (10 a star). Rows: [id, rank, level]."""
    rows = [row for row in heroes if isinstance(row, list) and len(row) >= 3
            and all(isinstance(value, int) and not isinstance(value, bool) for value in row[:3]) and row[2] < row[1] * 10]
    best = min(rows, key=lambda row: (row[1], row[2], row[0]), default=None)
    return best[0] if best else None


def brews_held(brews: list[Any]) -> dict[int, int]:
    """The XP brews that can be chosen, by bottles left. Rows: [id, held, chosen, usable]."""
    held: dict[int, int] = {}
    for row in brews:
        if not (isinstance(row, list) and len(row) >= 3 and row[0] in BREWS):
            continue
        left = int(row[1]) - int(row[2])
        if left > 0 and (len(row) < 4 or row[3]):
            held[row[0]] = left
    return held


def brews_chosen(brews: list[Any]) -> int:
    """XP brew bottles chosen as material, counted on their tiles (the game's used-materials count
    stays 0 with a brew chosen, 2026-12-11 live). Rows: [id, held, chosen, usable]."""
    return sum(int(row[2]) for row in brews if isinstance(row, list) and len(row) >= 3 and row[0] in BREWS
               and isinstance(row[2], int) and row[2] > 0)


def choose_brew(brews: list[Any], element: int) -> int | None:
    """One XP brew: the champion's affinity's (it gets more XP), else the XP Brew, else the brew held most."""
    held = brews_held(brews)
    if OWN_BREW.get(element) in held:
        return OWN_BREW[element]
    if XP_BREW in held:
        return XP_BREW
    return max(held, key=lambda brew: (held[brew], -brew), default=None)


def ascend_candidates(heroes: list[Any], rank: int | None = None) -> list[int]:
    """Champions the ascension quests may ascend, in order. Rows: [id, rank, level, ascension, rarity].
    At most Rare, below their rank's top ascension (a champion ascends up to its rank). Every step
    (rank None): the lowest rarity, then ascension; fully (a rank): champions of that rank, the fewest
    steps to go, then the lowest rarity."""
    rows = [row for row in heroes if isinstance(row, list) and len(row) >= 5
            and all(isinstance(value, int) and not isinstance(value, bool) for value in row[:5])
            and 1 <= row[4] <= ASCEND_MAX_RARITY and 0 <= row[3] < row[1]]
    if rank is not None:
        rows = [row for row in rows if row[1] == rank]
        rows.sort(key=lambda row: (row[1] - row[3], row[4], row[0]))
    else:
        rows.sort(key=lambda row: (row[4], row[3], row[1], row[0]))
    return [row[0] for row in rows]


def potions_only(required: list[Any]) -> bool:
    """Whether an ascension's price is potions and silver only, all held. Rows: [type, count, enough]."""
    rows = [row for row in required if isinstance(row, list) and len(row) >= 3]
    return bool(rows) and all((row[0] == SILVER or 101 <= int(row[0]) <= 143) and row[2] for row in rows)


def slider_full(main: dict[str, Any], slider: list[Any]) -> bool:
    """Whether the Ascend slider at its end takes the champion to its rank's top ascension. The slider
    counts steps (its minimum 1) or target ascensions (its minimum the next one); both read the same."""
    if not (isinstance(slider, list) and len(slider) >= 3):
        return False
    value, low = int(slider[0]), int(slider[1])
    ascension, rank = int(main.get("ascension") or 0), int(main.get("grade") or 0)
    target = ascension + value if low == 1 and ascension > 0 else value
    return target >= rank > ascension


def _part(state: dict[str, Any], key: str) -> dict[str, Any]:
    value = state.get(key)
    return value if isinstance(value, dict) else {}


class DailyResources:
    def __init__(self, ask: Callable[[int, list[int], float], dict[str, Any]],
                 read_board: Callable[[], dict[str, Any]], rules: dict[str, Any] | None = None, *,
                 nav: daily_ui.Navigator,
                 report: Callable[[dict[str, Any]], None] = lambda step: None,
                 log: Callable[[str], None] = lambda line: None,
                 stopped: Callable[[], bool] = lambda: False,
                 enabled: Callable[[int], bool] = lambda prototype: True,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None,
                 on_done: Callable[[dict[str, Any]], bool] = lambda step: False):
        self.ask, self.read_board, self.report, self.log, self.stopped = ask, read_board, report, log, stopped
        self.on_done = on_done  # claims a finished quest's reward before the next one
        self.rules = daily_rules.normalize(rules or {})
        self.nav, self.enabled = nav, enabled
        self.sleep, self.clock = sleep, clock
        self.rng = rng or random.Random()
        self.open_forge_sets: list[int] = []  # the set quests still open (the booster quest crafts their set)
        self.forge_booster: list[Any] | None = None

    def run(self, board: dict[str, Any]) -> list[dict[str, Any]]:
        quests = resource_quests(board)
        if not quests:
            return [self.reported({"step": "resource", "status": "nothing"})]
        results: list[dict[str, Any]] = []
        self.open_forge_sets = [quest["prototypeId"] for quest in quests if quest["prototypeId"] in FORGE_SETS
                                and self.enabled(quest["prototypeId"]) and self.rules["resources"]["forgeSet"]["enabled"]]
        for quest in quests:
            kind = KIND[quest["prototypeId"]]
            step = {"step": "resource", "kind": kind, "questId": quest["questId"], "prototypeId": quest["prototypeId"],
                    "name": quest["name"], "done": int(quest.get("done") or 0), "required": quest["required"],
                    "level": quest.get("level")}
            rule = self.rules["resources"][kind]
            if not self.enabled(quest["prototypeId"]):
                results.append(self.reported({**step, "status": "skipped", "reason": "quest_off"}))
                continue
            if not rule["enabled"] or (kind == "summon" and not rule["shards"]):
                results.append(self.reported({**step, "status": "skipped", "reason": "rule_off"}))
                continue
            if self.stopped():
                results.append(self.reported({**step, "status": "skipped", "reason": "stopped"}))
                continue
            try:
                {"summon": self.summon, "market": self.market, "mix": self.mix, "levelUp": self.level_up,
                 "artifact": self.upgrade_artifact,
                 "accessory": lambda s, r: self.upgrade_artifact(s, r, pieces=daily_ui.PIECES_ACCESSORIES),
                 "artifactLevel": self.upgrade_to_level, "sell": self.sell, "ascend": self.ascend,
                 "fullAscend": self.full_ascend, "forgeSet": self.forge, "forgeBooster": self.forge}[kind](step, rule)
                results.append(self.reported({**step, "status": "done"}))
                try:
                    self.on_done(results[-1])
                except Exception as error:  # the next quest goes on
                    self.log(f"daily_resource_claim_failed {type(error).__name__}: {error}")
            except (ResourceStop, daily_ui.UiStop) as stop:
                self.log(f"daily_resource_refused quest={quest['prototypeId']} reason={stop}")
                status = "skipped" if str(stop) in CANNOT else "failed"
                results.append(self.reported({**step, "status": status, "reason": str(stop)}))
        return results

    def reported(self, step: dict[str, Any]) -> dict[str, Any]:
        self.report(step)
        return step

    def leave_question(self, state: dict[str, Any]) -> None:
        """A question the tool does not know, closed with its own cross (the game's cancel): the run
        goes on instead of every later screen being blocked by it (2026-12-15, test account C)."""
        try:
            self.nav.poke(state, "messageBox", "CrossAction")
        except Exception as error:  # noqa: BLE001 - the stop reason stays the unknown question
            self.log(f"daily_resource_question_not_closed {type(error).__name__}: {error}")

    def progress(self, step: dict[str, Any], before: int) -> bool:
        """The quest's progress as the game shows it; whether it moved past `before`."""
        deadline = self.clock() + PROGRESS_WAIT
        while True:
            try:
                row = _row(self.read_board(), step["questId"])
            except Exception as error:  # the progress read before stands
                self.log(f"daily_resource_read_failed {type(error).__name__}: {error}")
                row = None
            if row is not None:
                done = step["required"] if row.get("status") != "open" else int(row.get("done") or 0)
                step["done"] = max(step["done"], min(step["required"], done))
            if step["done"] > before or self.clock() > deadline:
                return step["done"] > before
            self.sleep(0.8)

    def current(self, step: dict[str, Any]) -> None:
        """The quest's progress read again, once, before it starts."""
        try:
            row = _row(self.read_board(), step["questId"])
        except Exception as error:  # the progress read before stands
            self.log(f"daily_resource_read_failed {type(error).__name__}: {error}")
            return
        if row is not None:
            done = step["required"] if row.get("status") != "open" else int(row.get("done") or 0)
            step["done"] = max(step["done"], min(step["required"], done))

    def summon(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        idle = 0
        switched = False  # the portal's "summon to" switch: at most once a quest
        while step["done"] < step["required"]:
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.to_building("portal")
            portal = state.get("portal") if isinstance(state.get("portal"), dict) else {}
            shards = {int(key): int(value) for key, value in (portal.get("shards") or {}).items() if str(key).isdigit()}
            shard = choose_shard(shards, rule["shards"])
            if shard is None:
                raise ResourceStop("no_shards")
            if location_full(portal):
                if switched or not self.switch_location(state, portal):
                    raise ResourceStop("roster_full")
                switched = True
                continue
            if portal.get("selected") != shard:
                state = self.nav.press(state, daily_ui.SHARD, shard)
            before = step["done"]
            state = self.nav.press(state, daily_ui.SUMMON_ONE, shard)
            self.log(f"daily_resource_spend kind=summon shard={shard} count=1 held_before={shards.get(shard)}")
            self.after_summon(state)
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")

    def switch_location(self, state: dict[str, Any], portal: dict[str, Any]) -> bool:
        """The portal's "summon to" switch, as the summon screen offers it: to the Vault when the
        roster is full and the Vault has room, back to the roster when the Vault is full. The game's
        notice on the first switch to the Vault is answered with its Continue."""
        location = portal.get("location")
        vault, vault_slots = int(portal.get("vault") or 0), int(portal.get("vaultSlots") or 0)
        if location == ROSTER and portal.get("vaultEnabled") and 0 <= vault < vault_slots:
            target = VAULT
        elif location == VAULT:
            target = ROSTER
        else:
            self.log(f"daily_resource_summon_to_unavailable location={location} "
                     f"vault={vault}/{vault_slots} enabled={portal.get('vaultEnabled')}")
            return False
        self.log(f"daily_resource_summon_to from={location} to={target} roster={portal.get('heroes')}/"
                 f"{portal.get('slots')} vault={vault}/{vault_slots}")
        state = self.nav.press(state, daily_ui.SUMMON_LOCATION, target)
        if daily_ui.front(state) == "vaultConfirm":
            self.nav.press(state, daily_ui.VAULT_CONFIRM)
        return True

    def after_summon(self, state: dict[str, Any]) -> None:
        """Until the summoned champion is shown and closed, back on the portal."""
        deadline = self.clock() + RESULT_WAIT
        while True:
            top = daily_ui.front(state)
            portal = state.get("portal") if isinstance(state.get("portal"), dict) else {}
            if top == "summonResult":
                state = self.nav.press(state, daily_ui.CLOSE, daily_ui.SCREEN_KIND["summonResult"],
                                       span=daily_ui.PAUSE_RESULT)
                continue
            if top == "portal" and not portal.get("blocked"):
                return
            if self.clock() > deadline:
                raise ResourceStop("summon_result_missing")
            self.sleep(0.6)
            state = self.nav.state()

    def market(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        champions = True  # until the roster turns out full
        excluded = set()
        while step["done"] < step["required"]:
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.to_building("market")
            items = [item for item in state.get("market") or []
                     if isinstance(item, dict) and item.get("id") not in excluded]
            item = choose_item(items, rule["mysteryFirst"], champions)
            if item is None or len(excluded) >= 4:
                if excluded:
                    raise ResourceStop("not_a_silver_purchase")
                raise ResourceStop("nothing_to_buy" if champions else "roster_full")
            before = step["done"]
            state = self.nav.press(state, daily_ui.MARKET_BUY, int(item["id"]))
            # The same item type can be offered in different windows. Match the
            # actual dialog before deciding which purchase checks to apply.
            deadline = self.clock() + daily_ui.CHANGE_WAIT
            while daily_ui.front(state) in ("market", "shop", "") and self.clock() < deadline:
                self.sleep(0.4)
                state = self.nav.state()
            top = daily_ui.front(state)
            self.log(f"daily_market_dialog item={item['id']} type={item.get('type')} silver={item['silver']} "
                     f"front={top} screens={sorted(state.get('screens') or {})}")
            if top == "heroInfo":
                try:
                    if not self.buy_champion(state, item):
                        champions = False
                        continue
                except ResourceStop as error:
                    if str(error) != "not_a_silver_purchase":
                        raise
                    excluded.add(item["id"])
                    self.nav.to_village()
                    continue
            elif top == "prizeInfo":
                # The item window (live 2026-12-13: a Mystery Shard opened it, Cancel and Get; Get
                # buys at once): only a purchase at the market's own silver price.
                prize = state.get("prizeInfo") if isinstance(state.get("prizeInfo"), dict) else {}
                price = prize.get("price") if isinstance(prize.get("price"), dict) else {}
                silver = int(item["silver"])
                if (prize.get("action") != 1 or {str(kind): value for kind, value in price.items()} != {str(SILVER): silver}
                        or len([b for b in prize.get("buttons") or [] if b != "Close"]) != 1):
                    self.log(f"daily_resource_market_window item={item['id']} action={prize.get('action')} price={price}")
                    self.nav.back(state, "prizeInfo")
                    excluded.add(item["id"])
                    continue
                state = self.nav.press(state, daily_ui.PRIZE_BUY, silver)
                if daily_ui.front(state) == "buySlots" and item.get("type") in HERO_ITEMS:
                    self.nav.to_village(state)
                    champions = False
                    continue
            else:
                box = state.get("messageBox") if isinstance(state.get("messageBox"), dict) else {}
                if daily_ui.front(state) != "messageBox" or not box.get("marketBuy"):
                    raise ResourceStop("no_purchase_question")
                state = self.nav.press(state, daily_ui.CONFIRM_MARKET_BUY)
            self.log(f"daily_resource_spend kind=market item={item['id']} type={item.get('type')} silver={item['silver']}")
            # A delayed credit must never cause a second purchase for the same point.
            if not self.progress(step, before):
                raise ResourceStop("no_progress")

    def mix(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        """The potion mixer as a player opens it: the tavern, its Ascend tab, the mixer button; the
        potion, one at a time, the mixer's Mix button."""
        potion = int(rule["potion"])
        idle = 0
        while step["done"] < step["required"]:
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.state()
            if daily_ui.front(state) != "mixer":
                state = self.nav.to_building("tavern")
                if (state.get("tavern") or {}).get("tab") != ASCEND_TAB:
                    state = self.nav.press(state, daily_ui.TAVERN_TAB, ASCEND_TAB)
                if not (state.get("tavern") or {}).get("fuse"):
                    raise ResourceStop("mixer_locked")
                state = self.nav.press(state, daily_ui.OPEN_MIXER)
            mixer = state.get("mixer") if isinstance(state.get("mixer"), dict) else {}
            if daily_ui.front(state) != "mixer" or mixer.get("source") not in (1, -1):
                raise ResourceStop("mixer_not_open")
            if mixer.get("selected") != potion:
                # The mixer lists the potions held; one picked shows its recipe into the next grade
                # (live 2026-12-13: Greater Arcane 142 picked, the recipe 10 x 142 -> 143).
                ingredient = potion - 1
                if potion % 10 not in (2, 3) or not any(entry[0] == ingredient and entry[1]
                                                          for entry in mixer.get("recipes") or []):
                    raise ResourceStop("no_potion_recipe")
                state = self.nav.press(state, daily_ui.MIXER_RECIPE, ingredient)
                mixer = state.get("mixer") if isinstance(state.get("mixer"), dict) else {}
                if mixer.get("selected") != potion:
                    raise ResourceStop("other_recipe")
            if mixer.get("mixes") == 0:  # a recipe picked shows 0 mixes: its + makes one
                state = self.nav.press(state, daily_ui.MIXER_ONE, potion)
                mixer = state.get("mixer") if isinstance(state.get("mixer"), dict) else {}
            if mixer.get("mixes", 1) != 1:
                raise ResourceStop("mix_count")
            price = {int(key): value for key, value in (mixer.get("price") or {}).items()}
            if any(kind != SILVER for kind in price):
                raise ResourceStop("not_silver")
            if not mixer.get("enough"):
                raise ResourceStop("not_enough_potions")
            before = step["done"]
            try:
                state = self.nav.press(state, daily_ui.MIX, potion)
            except daily_ui.UiStop as stop:
                if str(stop) != "no_change":  # the mixer may look as it did once mixed
                    raise
            self.log(f"daily_resource_spend kind=mix potion={potion} count=1 silver={price.get(SILVER, 0)} "
                     f"material={mixer.get('material')}")
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")

    def level_up(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        """The tavern's Level Up tab as a player levels a champion with brews: the champion (chosen
        once, kept until its top level), one brew, Level Up, the result clicked away."""
        idle = 0
        chosen: int | None = None  # this quest's champion
        for _ in range(8 * step["required"] + 8):
            if step["done"] >= step["required"]:
                return
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.to_building("tavern")
            if _part(state, "tavern").get("tab") != LEVEL_UP_TAB:
                state = self.nav.press(state, daily_ui.TAVERN_TAB, LEVEL_UP_TAB)
            tavern = _part(state, "tavern")
            if tavern.get("busy"):
                self.level_up_finished(state)
                continue
            main = tavern.get("main") if isinstance(tavern.get("main"), dict) else {}
            used = brews_chosen(tavern.get("brews") or [])
            if int(tavern.get("heroMaterials") or 0) or int(tavern.get("otherMaterials") or 0):
                raise ResourceStop("other_materials_chosen")  # never the run's: left as they are
            if main.get("id") and (main["id"] != chosen or int(main.get("level") or 0) >= int(main.get("grade") or 0) * 10):
                self.nav.press(state, daily_ui.TAVERN_DESELECT)  # not this quest's, or at its top level
                continue
            if not main.get("id"):
                chosen = choose_champion(tavern.get("heroes") or [])
                if chosen is None:
                    raise ResourceStop("no_champion_to_level")
                self.nav.press(state, daily_ui.TAVERN_HERO, chosen)
                continue
            brew = 0
            if not used:
                # The brews show only once a champion is chosen, as in the game's own list (the list
                # without one has champions only: every run said "no brews", 2026-12-11).
                if not brews_held(tavern.get("brews") or []):
                    self.nav.press(state, daily_ui.TAVERN_DESELECT)  # the tavern left as it was
                    raise ResourceStop("no_brews")
                brew = choose_brew(tavern.get("brews") or [], int(main.get("element") or 0)) or 0
                state = self.nav.press(state, daily_ui.TAVERN_BREW, brew)
                tavern = _part(state, "tavern")
                used = brews_chosen(tavern.get("brews") or [])
            if used != 1:
                raise ResourceStop("not_one_brew")
            price = int(tavern.get("price") or 0)
            silver = tavern.get("silver")
            if isinstance(silver, int) and 0 <= silver < price:
                raise ResourceStop("not_enough_silver")
            before = step["done"]
            state = self.nav.press(state, daily_ui.LEVEL_UP)
            self.log(f"daily_resource_spend kind=levelUp champion={main['id']} rank={main.get('grade')} "
                     f"level={main.get('level')} brew={brew or 'chosen'} count=1 silver={price}")
            self.level_up_finished(state)
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")
        if step["done"] < step["required"]:
            raise ResourceStop("too_many_steps")

    def level_up_finished(self, state: dict[str, Any]) -> None:
        """Until the level-up ran; its result (the new stats) clicked away."""
        deadline = self.clock() + RESULT_WAIT
        while _part(state, "tavern").get("busy"):
            if self.clock() > deadline:
                raise ResourceStop("level_up_result_missing")
            self.sleep(0.6)
            state = self.nav.state()
        if _part(state, "tavern").get("done"):
            try:  # the result panel's close shows in nothing the screens report (a 20 s wait, 2026-12-11)
                self.nav.press(state, daily_ui.LEVEL_UP_DONE, span=daily_ui.PAUSE_RESULT, changes=False)
            except daily_ui.UiStop as stop:
                if str(stop) not in ("no_change", "no_level_up_result"):
                    raise

    def upgrade_artifact(self, step: dict[str, Any], rule: dict[str, Any], *, pieces: int = daily_ui.PIECES_ANY,
                         toward: int = 0, attempts: int = 0) -> None:
        """A piece's Power Up screen, one attempt a click: the cheapest piece no champion wears (the
        agent picks it among `pieces`: the lowest rank, then level, then rarity), the same piece for the
        whole quest. With `toward` (a quest's level): each piece below it until it reaches it."""
        idle = 0
        piece = 0  # this quest's piece (0: the agent picks the cheapest)
        for _ in range(attempts or 4 * step["required"] + 8):
            if step["done"] >= step["required"]:
                return
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.state()
            screen = _part(state, "artifactUpgrade")
            # This quest's own piece, opened for it: a Power Up screen left open by an earlier quest
            # shows that quest's piece (live 2026-12-14, test account C: the accessory quest found the
            # artifact quest's piece still open and stopped with other_piece_kind).
            if daily_ui.front(state) != "artifactUpgrade" or not piece or screen.get("id") != piece:
                state = self.nav.to_village(state)
                state = self.nav.press(state, daily_ui.ARTIFACT_OPEN, piece, extra=(pieces, toward))
                if daily_ui.front(state) != "artifactUpgrade":
                    raise ResourceStop("artifact_not_open")
                screen = _part(state, "artifactUpgrade")
                piece = int(screen.get("id") or 0)
            if screen.get("free") is not True:
                raise ResourceStop("artifact_worn")  # never a piece a champion wears
            if screen.get("busy"):
                self.attempt_finished(state, None)
                continue
            if screen.get("max") or int(screen.get("level") or 0) >= (toward or ARTIFACT_MAX_LEVEL):
                piece = 0  # at its top level (or the quest's): the next cheapest
                self.nav.back(state, "artifactUpgrade")
                continue
            accessory = int(screen.get("kind") or 0) >= 7  # ArtifactKindId Ring, Cloak, Banner
            if (pieces == daily_ui.PIECES_ACCESSORIES and not accessory) or (pieces == daily_ui.PIECES_ARTIFACTS and accessory):
                raise ResourceStop("other_piece_kind")
            price = {int(key): value for key, value in (screen.get("price") or {}).items() if str(key).isdigit()}
            if not price:
                raise ResourceStop("price_unread")
            if any(kind != SILVER for kind in price):
                raise ResourceStop("not_silver")
            silver = screen.get("silver")
            if isinstance(silver, int) and 0 <= silver < price[SILVER]:
                raise ResourceStop("not_enough_silver")
            piece = int(screen["id"])
            before = step["done"]
            state = self.nav.press(state, daily_ui.ARTIFACT_POWER_UP, piece)
            self.log(f"daily_resource_spend kind=artifact piece={piece} rank={screen.get('rank')} "
                     f"level={screen.get('level')} rarity={screen.get('rarity')} silver={price[SILVER]}")
            after = _part(self.attempt_finished(state, screen), "artifactUpgrade")
            if toward:
                # A quest of pieces at a level moves only once a piece gets there: an attempt that ran
                # (the level or the failed attempts moved) is progress of its own.
                if int(after.get("level") or 0) >= toward:
                    self.progress(step, before)
                ran = (after.get("level"), after.get("failed")) != (screen.get("level"), screen.get("failed"))
                idle = 0 if ran else idle + 1
            else:
                idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")
        if step["done"] < step["required"]:
            raise ResourceStop("too_many_steps")

    def upgrade_to_level(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        """Artifacts to the quest's level: Power Up attempts on the cheapest free artifact below it."""
        level = step.get("level")
        if not isinstance(level, int) or not 1 <= level <= ARTIFACT_MAX_LEVEL:
            raise ResourceStop("no_level")
        self.upgrade_artifact(step, rule, pieces=daily_ui.PIECES_ARTIFACTS, toward=level,
                              attempts=3 * level * step["required"] + 16)

    def sell(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        """Junk pieces sold one at a time on their own Power Up screen: Sell, the game's question
        answered with its sell button. The agent picks the piece and checks it again at Sell."""
        idle = 0
        for _ in range(3 * step["required"] + 6):
            if step["done"] >= step["required"]:
                return
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.nav.to_village(self.nav.state())
            state = self.nav.press(state, daily_ui.ARTIFACT_OPEN, 0, extra=(daily_ui.PIECES_JUNK, 0))
            screen = _part(state, "artifactUpgrade")
            if daily_ui.front(state) != "artifactUpgrade" or not screen.get("id"):
                raise ResourceStop("artifact_not_open")
            if screen.get("free") is not True or int(screen.get("level") or 0) != 0:
                raise ResourceStop("not_junk")
            piece = int(screen["id"])
            before = step["done"]
            state = self.nav.press(state, daily_ui.ARTIFACT_SELL, piece)
            if daily_ui.front(state) == "messageBox":
                box = _part(state, "messageBox")
                asked = int(box.get("sellArtifact") or 0)  # 12.00: the piece the question sells
                if not box.get("sell") or asked not in (0, piece):
                    self.log(f"daily_resource_sell_question_unknown buttons={box.get('buttons')} "
                             f"artifact={asked} piece={piece}")
                    self.leave_question(state)
                    raise ResourceStop("not_a_sale")
                state = self.nav.press(state, daily_ui.CONFIRM_SELL, piece)
            self.log(f"daily_resource_spend kind=sell piece={piece} rank={screen.get('rank')} "
                     f"rarity={screen.get('rarity')} level={screen.get('level')} piece_kind={screen.get('kind')}")
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")
        if step["done"] < step["required"]:
            raise ResourceStop("too_many_steps")

    def forge_open(self) -> dict[str, Any]:
        """The forge as a player opens it (the village, the Forge), its piece shown after a craft and
        its boosters list closed."""
        state = self.nav.state()
        for _ in range(6):
            top = daily_ui.front(state)
            if top == "prizeInfo":
                state = self.nav.back(state, "prizeInfo")
                continue
            if top != "forge":
                state = self.nav.to_building("forge")
                continue
            forge = _part(state, "forge")
            if forge.get("busy"):
                state = self.forge_crafted(state)
                continue
            return state
        raise ResourceStop("forge_not_open")

    def forge_recipe(self, state: dict[str, Any], set_kind: int) -> tuple[dict[str, Any], list[Any]]:
        """The set and its star range chosen as a player clicks them: the lowest star range the forge
        lists for the set whose price is forge materials and silver only, all held. The screens, and
        the recipe [id, set, variation, allowed, held]."""
        forge = _part(state, "forge")
        listed = {entry[0]: entry for entry in forge.get("sets") or [] if isinstance(entry, list) and len(entry) >= 3}
        if set_kind not in listed:
            raise ResourceStop("forge_set_not_listed")
        if not listed[set_kind][1]:
            state = self.nav.press(state, daily_ui.FORGE_SET, set_kind)
            forge = _part(state, "forge")
        recipes = sorted((entry for entry in forge.get("recipes") or []
                          if isinstance(entry, list) and len(entry) >= 5 and entry[1] == set_kind),
                         key=lambda entry: entry[2])
        payable = [entry for entry in recipes if entry[3] and entry[4]]
        if not payable:
            self.log(f"daily_resource_forge_unpaid set={set_kind} recipes={recipes}")
            raise ResourceStop("not_enough_materials" if any(entry[3] for entry in recipes) else "not_forge_materials")
        recipe = payable[0]
        ranks = {entry[0]: entry for entry in forge.get("ranks") or [] if isinstance(entry, list) and len(entry) >= 2}
        if not ranks.get(recipe[2], [0, 0])[1] or forge.get("recipe") != recipe[0]:
            if recipe[2] not in ranks:
                raise ResourceStop("forge_rank_not_listed")
            state = self.nav.press(state, daily_ui.FORGE_RANK, recipe[2])
        if _part(state, "forge").get("recipe") != recipe[0]:
            raise ResourceStop("forge_recipe_not_chosen")
        return state, recipe

    def forge_boosters(self, state: dict[str, Any], wanted: int) -> dict[str, Any]:
        """Exactly `wanted` boosters put in (0 or 1): any other taken out; one put in through its slot,
        as a player does: the slot, the booster's Use, back to the sets. The booster: one held that the
        recipe takes (not blocked), the one held most."""
        forge = _part(state, "forge")
        # Boosters already put in (not by this run) are taken out: only the one picked here is spent.
        for entry in list(forge.get("boosters") or []):
            if isinstance(entry, list) and len(entry) >= 5 and entry[3]:
                state = self.nav.press(state, daily_ui.FORGE_BOOSTER_OFF, int(entry[0]))
        forge = _part(state, "forge")
        if int(forge.get("chosenBoosters") or 0) > 0:
            raise ResourceStop("boosters_chosen")
        if wanted == 0:
            if forge.get("tab") == 1:
                state = self.nav.press(state, daily_ui.FORGE_BOOSTERS_BACK)
            return state
        slots = [int(entry[0]) for entry in forge.get("slots") or [] if isinstance(entry, list) and entry]

        def candidates(view: dict[str, Any]) -> list[list[Any]]:
            return sorted((entry for entry in view.get("boosters") or []
                           if isinstance(entry, list) and len(entry) >= 5 and entry[2] > 0 and not entry[4]
                           and entry[1] in slots), key=lambda entry: (-entry[2], entry[0]))

        found = candidates(forge)
        opened = None  # the slot whose boosters show
        if not found and slots and forge.get("tab") != 1:
            opened = slots[0]
            state = self.nav.press(state, daily_ui.FORGE_BOOSTER_SLOT, opened)  # the list fills once opened
            forge = _part(state, "forge")
            found = candidates(forge)
        if not found:
            raise ResourceStop("no_boosters")
        booster = found[0]
        if forge.get("tab") != 1 or opened != int(booster[1]):
            state = self.nav.press(state, daily_ui.FORGE_BOOSTER_SLOT, int(booster[1]))  # its own slot
        state = self.nav.press(state, daily_ui.FORGE_BOOSTER, int(booster[0]))
        if _part(state, "forge").get("tab") == 1:
            state = self.nav.press(state, daily_ui.FORGE_BOOSTERS_BACK)
        if int(_part(state, "forge").get("chosenBoosters") or 0) != wanted:
            raise ResourceStop("booster_not_chosen")
        self.forge_booster = booster
        return state

    def forge_crafted(self, state: dict[str, Any]) -> dict[str, Any]:
        """Until the craft ran: the crafted piece shown (closed with its back button), or the forge
        idle again. A question instead (the storage warning) is closed, never answered: the quest stops."""
        deadline = self.clock() + RESULT_WAIT
        while True:
            top = daily_ui.front(state)
            if top == "messageBox":
                self.log(f"daily_resource_forge_question buttons={_part(state, 'messageBox').get('buttons')}")
                self.nav.back(state, "messageBox")
                raise ResourceStop("forge_question")
            if top == "prizeInfo":
                return self.nav.back(state, "prizeInfo")
            if top != "forge":
                return state
            if self.clock() > deadline:
                if _part(state, "forge").get("busy"):
                    raise ResourceStop("craft_result_missing")
                return state
            self.sleep(0.6)
            state = self.nav.state()

    def forge(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        """The forge, one piece at a time: the quest's set (any set for the booster quest: the set of an
        open set quest first, so one craft serves both), its lowest star range the account can pay in
        forge materials and silver; no booster, or exactly one for the booster quest."""
        boosters = 1 if step["prototypeId"] == FORGE_BOOSTER else 0
        self.current(step)  # the booster quest's craft may have done a set quest already
        idle = 0
        reopened = False
        for _ in range(3 * step["required"] + 6):
            if step["done"] >= step["required"]:
                return
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.forge_open()
            forge = _part(state, "forge")
            if not forge.get("room"):
                raise ResourceStop("storage_full")
            state, recipe = self.forge_recipe(state, self.forge_set(step, forge))
            self.forge_booster = None
            state = self.forge_boosters(state, boosters)
            forge = _part(state, "forge")
            if "craft" not in forge:
                # The Craft button is seen as it shows: a forge already open when the agent loaded has
                # one unseen (2026-12-11 live). Left and opened again once, as a player would.
                if reopened:
                    raise ResourceStop("no_craft_button")
                reopened = True
                self.nav.to_village(state)
                continue
            price = {int(key): value for key, value in (forge.get("price") or {}).items() if str(key).isdigit()}
            before = step["done"]
            state = self.nav.press(state, daily_ui.FORGE_CRAFT, int(recipe[0]), extra=(boosters,))
            self.log(f"daily_resource_spend kind=forge set={recipe[1]} recipe={recipe[0]} variation={recipe[2]} "
                     f"boosters={self.forge_booster[0] if self.forge_booster else 0} price={price}")
            self.forge_crafted(state)
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")
        if step["done"] < step["required"]:
            raise ResourceStop("too_many_steps")

    def forge_set(self, step: dict[str, Any], forge: dict[str, Any]) -> int:
        """The set to craft: the quest's own; for the booster quest the set of an open set quest, else
        the set chosen, else the first the forge lists."""
        if step["prototypeId"] in FORGE_SETS:
            return FORGE_SETS[step["prototypeId"]]
        listed = [entry for entry in forge.get("sets") or [] if isinstance(entry, list) and len(entry) >= 2]
        for prototype in self.open_forge_sets:
            if any(entry[0] == FORGE_SETS[prototype] for entry in listed):
                return FORGE_SETS[prototype]
        chosen = next((entry[0] for entry in listed if entry[1]), None)
        if chosen is None and not listed:
            raise ResourceStop("forge_set_not_listed")
        return int(chosen if chosen is not None else listed[0][0])

    def ascend_tab(self) -> dict[str, Any]:
        """The tavern's Ascend tab, as a player opens it."""
        state = self.nav.to_building("tavern")
        if _part(state, "tavern").get("tab") != ASCEND_TAB:
            state = self.nav.press(state, daily_ui.TAVERN_TAB, ASCEND_TAB)
        if _part(state, "tavern").get("tab") != ASCEND_TAB:
            raise ResourceStop("ascend_tab_not_open")
        return state

    def ascend(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        self.ascend_steps(step, rank=None)

    def full_ascend(self, step: dict[str, Any], rule: dict[str, Any]) -> None:
        rank = step.get("level")
        if not isinstance(rank, int) or not 1 <= rank <= 6:
            raise ResourceStop("no_level")
        self.ascend_steps(step, rank=rank)

    def ascend_steps(self, step: dict[str, Any], *, rank: int | None) -> None:
        """The Ascend tab: a champion chosen (the candidates in order, each one looked at and put back
        while its price is not held), the slider at one step (all the way for a full ascension, only
        when that reaches the rank's top), Ascend, the result clicked away."""
        idle = 0
        chosen: int | None = None
        tried: set[int] = set()
        for _ in range(8 * step["required"] + 4 * ASCEND_TRIES + 8):
            if step["done"] >= step["required"]:
                return
            if self.stopped():
                raise ResourceStop("stopped")
            self.report({**step, "status": "running"})
            state = self.ascend_tab()
            tavern = _part(state, "tavern")
            if tavern.get("done"):
                self.level_up_finished(state)
                continue
            main = tavern.get("main") if isinstance(tavern.get("main"), dict) else {}
            if main.get("id") and main["id"] != chosen:
                self.nav.press(state, daily_ui.TAVERN_DESELECT)  # not this quest's
                continue
            if not main.get("id"):
                order = [hero for hero in ascend_candidates(tavern.get("heroes") or [], rank) if hero not in tried]
                if not order or len(tried) >= ASCEND_TRIES:
                    raise ResourceStop("no_champion_to_ascend" if not tried else "ascension_unpaid")
                chosen = order[0]
                tried.add(chosen)
                self.nav.press(state, daily_ui.TAVERN_HERO, chosen)
                continue
            full = rank is not None
            ascension = int(main.get("ascension") or 0)
            if ascension >= int(main.get("grade") or 0) or (full and int(main.get("grade") or 0) != rank):
                chosen = None  # at its rank's top (or not the quest's rank): the next one
                self.nav.press(state, daily_ui.TAVERN_DESELECT)
                continue
            slider = tavern.get("slider") if isinstance(tavern.get("slider"), list) else []
            end = 1 if full else 0
            if len(slider) >= 3 and slider[0] != slider[2 if full else 1]:
                state = self.nav.press(state, daily_ui.ASCEND_SLIDER, end)
                tavern = _part(state, "tavern")
                slider = tavern.get("slider") if isinstance(tavern.get("slider"), list) else []
            payable = tavern.get("can") and potions_only(tavern.get("required") or [])
            if not payable or (full and not slider_full(main, slider)):
                self.log(f"daily_resource_ascend_unpaid champion={main['id']} ascension={ascension} "
                         f"required={tavern.get('required')} slider={slider}")
                chosen = None
                self.nav.press(state, daily_ui.TAVERN_DESELECT)
                continue
            before = step["done"]
            state = self.nav.press(state, daily_ui.ASCEND, end)
            self.log(f"daily_resource_spend kind=ascend champion={main['id']} rank={main.get('grade')} "
                     f"rarity={main.get('rarity')} ascension={ascension} slider={slider} "
                     f"required={tavern.get('required')}")
            self.ascend_finished(state)
            idle = 0 if self.progress(step, before) else idle + 1
            if idle >= IDLE_LIMIT:
                raise ResourceStop("no_progress")
        if step["done"] < step["required"]:
            raise ResourceStop("too_many_steps")

    def ascend_finished(self, state: dict[str, Any]) -> None:
        """Until the ascension's result shows; clicked away."""
        deadline = self.clock() + RESULT_WAIT
        while not _part(state, "tavern").get("done"):
            if self.clock() > deadline or daily_ui.front(state) != "tavern":
                return  # the progress read decides
            self.sleep(0.6)
            state = self.nav.state()
        self.level_up_finished(state)

    def attempt_finished(self, state: dict[str, Any], before: dict[str, Any] | None) -> dict[str, Any]:
        """Until the attempt ran: no attempt running, and the piece's level or failed attempts moved
        (from `before`, the screen as it was before the click; None: an attempt already running).
        The screens then."""
        deadline = self.clock() + RESULT_WAIT
        while True:
            screen = _part(state, "artifactUpgrade")
            moved = before is None or ((screen.get("level"), screen.get("failed"))
                                       != (before.get("level"), before.get("failed")))
            if daily_ui.front(state) != "artifactUpgrade" or (not screen.get("busy") and moved):
                return state
            if self.clock() > deadline:
                raise ResourceStop("upgrade_result_missing")
            self.sleep(0.6)
            state = self.nav.state()

    def buy_champion(self, state: dict[str, Any], item: dict[str, Any]) -> bool:
        """A market champion: its page opens, no question; its Get button buys it for silver. False
        when the roster is full: the game's offer of slots for gems is closed, never bought."""
        deadline = self.clock() + daily_ui.CHANGE_WAIT
        mismatches = 0
        while True:  # the press may come back on the market's own change, the page a moment later
            info = state.get("heroInfo") if isinstance(state.get("heroInfo"), dict) else {}
            if daily_ui.front(state) != "heroInfo" or info.get("item") not in (None, 0, int(item["id"])):
                self.log(f"daily_market_changed expected={item['id']} actual={info.get('item')} front={daily_ui.front(state)}")
                raise ResourceStop("no_champion_page")
            if info.get("item") == int(item["id"]) and info.get("buy") and not info.get("busy"):
                valid = (info.get("gems") == 0 and info.get("other") == 0 and info.get("silver") == item["silver"])
                self.log(f"daily_market_price item={item['id']} expected={item['silver']} "
                         f"silver={info.get('silver')} gems={info.get('gems')} other={info.get('other')} "
                         f"matched={valid} read={mismatches+1}")
                if valid:
                    break
                mismatches += 1
                if mismatches >= 4 or self.clock() >= deadline:
                    raise ResourceStop("not_a_silver_purchase")
            if self.clock() > deadline:
                self.log(f"daily_resource_no_champion_page item={item['id']} type={item.get('type')} "
                         f"front={daily_ui.front(state)} page_item={info.get('item')}")
                raise ResourceStop("no_champion_page")
            self.sleep(0.5)
            state = self.nav.state()
        try:
            state = self.nav.press(state, daily_ui.MARKET_HERO_BUY, int(item["id"]))
        except daily_ui.UiStop as stop:
            if str(stop) != "no_change":  # the page may stay as it was once bought
                raise
            state = self.nav.state()
        if daily_ui.front(state) == "buySlots":
            self.log(f"daily_resource_roster_full item={item['id']}: the slot offer closed")
            self.nav.to_village(state)
            return False
        return True
