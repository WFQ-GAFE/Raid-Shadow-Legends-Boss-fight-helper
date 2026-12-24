"""Account-specific event and tournament times, scores and reward ladders."""
from __future__ import annotations

import re
import time
from typing import Any


def instant(raw: Any) -> int | None:
    """Nullable<DateTime> from the client. Keep UTC milliseconds, strip the two Kind bits."""
    if not isinstance(raw, str) or not re.fullmatch(r"01[0-9a-fA-F]{30}", raw):
        return None
    ticks = int.from_bytes(bytes.fromhex(raw)[8:], "little") & ((1 << 62) - 1)
    ms = (ticks - 621355968000000000) // 10000
    return ms if 0 < ms < 253402300800000 else None


def _rows(value: Any):
    if isinstance(value, list):
        yield from (row for row in value if isinstance(row, dict))


def _number(value: Any, minimum: int = 0):
    return value if type(value) is int and minimum <= value <= 9007199254740991 else None


def _items(raw: Any):
    return [{"category": str(item["category"]), "id": _number(item.get("id")) or 0,
             "label": str(item.get("label") or ""), "quantity": item["quantity"]}
            for item in _rows(raw) if item.get("category") and type(item.get("quantity")) in (int, float)
            and 0 < item["quantity"] < 1e16]


def _tiers(rating: dict):
    reward = rating.get("rewards") or {}
    goals = [{"points": row["points"], "taken": row.get("taken") is True, "items": _items(row.get("items"))}
             for row in _rows(reward.get("milestones")) if _number(row.get("points")) is not None]
    goals.sort(key=lambda row: row["points"])
    places = []
    for row in _rows(reward.get("positions")):
        rank = _number(row.get("rank"), 1)
        if rank is None or not ("items" in row or "special" in row):
            continue
        benefits = {"items": _items(row.get("items")), "special": _items(row.get("special")),
                    "required": _number(row.get("required"))}
        if places and places[-1]["last"] + 1 == rank and any((benefits["items"], benefits["special"])) and all(
                places[-1][key] == value for key, value in benefits.items()):
            places[-1]["last"] = rank
        else:
            places.append({"first": rank, "last": rank, **benefits})
    return goals, places


def decode(raw: dict) -> dict:
    if raw.get("status") != "captured" or raw.get("type") != "global_events":
        raise ValueError("tournaments_unavailable")
    lists = raw.get("lists")
    if not isinstance(lists, dict) or not any(isinstance(lists.get(key), list) for key in ("tournaments", "soloEvents")):
        raise ValueError("tournaments_missing")
    states = {}
    for state in _rows(raw.get("opened")):
        prototype = _number(state.get("prototypeId"), 1)
        if prototype and (prototype not in states or (instant(state.get("timeOpened")) or 0) >
                          (instant(states[prototype].get("timeOpened")) or 0)):
            states[prototype] = state
    events = []
    for category, event in ((key, row) for key in ("tournaments", "soloEvents") for row in _rows(lists.get(key))):
        solo = category == "soloEvents"
        event_id = _number(event.get("id"), 1)
        if not event_id:
            continue
        quest = event.get("quest") or {}
        state = states.get(_number(quest.get("PrototypeId"), 1), {})
        rating = next((c for c in _rows(state.get("completions")) if bool(c.get("solo")) == solo
                       and ("points" in c or "rewards" in c)), {})
        points = _number(rating.get("points"))
        goals, places = _tiers(rating)
        name = str(event.get("name") or "").strip()
        if name.lower().startswith("l10n:"):
            name = ""
        # Only tournaments can have an entry cutoff before the player's deadline.
        public_end = instant(event.get("end"))
        events.append({"id": event_id, "solo": solo, "name": name, "kind": rating.get("kind") or event.get("kind") or "",
                       "start": instant(event.get("start")), "entryEnd": None if solo else public_end,
                       "started": instant(state.get("timeStarted")) or instant(state.get("timeOpened")),
                       "end": instant(state.get("timeDeadline")) or (public_end if solo else None),
                       "claimEnd": instant(state.get("takePrizeDeadline")) or instant(event.get("takePrizeDeadline")),
                       "points": points, "rank": None if solo else _number(rating.get("rank"), 1),
                       "milestones": goals, "positions": [] if solo else places})
    return {"events": events, "readAt": int(time.time() * 1000)}
