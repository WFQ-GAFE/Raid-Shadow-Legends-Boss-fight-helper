"""Resume a stopped pass using account and quest identity, never saved UI handles."""
import json
import time
from pathlib import Path

from strategy_storage import atomic_write_json


def day():
    return time.strftime("%Y-%m-%d", time.gmtime())


def signature(board):
    return sorted([str(board.get("deadlineTicks")), group, str(q.get("questId")), str(q.get("prototypeId"))]
                  for group in ("daily", "advanced") for q in board.get(group, []) if isinstance(q, dict))


class Progress:
    def __init__(self, path: Path, user: int):
        self.path, self.user, self.day = path, user, day()
        self.done = set()
        self.losses = {k: {} for k in ("climb", "crypts", "fortress", "city", "tower", "classic", "tag", "forest", "battle")}
        self.steps = []
        self.board = []
        self.round = 0
        self.boss_attempts = {}
        self.resumed = False

    def load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if (raw["version"], raw["day"], raw["account"]) != (1, self.day, self.user):
                return False
            losses = {name: {(tuple(k) if name in ("city", "forest") else int(k)): int(v) for k, v in raw["losses"][name]}
                      for name in self.losses}
            done, steps, board, number = set(raw["done"]), raw["steps"], raw["board"], int(raw["round"])
            if not board or not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
                return False
            self.done, self.steps, self.board, self.round = done, steps, board, number
            self.boss_attempts = {int(stage): 1 for stage in raw.get("bossAttempts", [])}
            if "bossAttempts" not in raw:
                # Older versions marked the phase complete even when navigation failed.
                from daily_rerun import retry_phases
                if number and not done:
                    # The former rerun timer cleared all progress before waiting. Restore
                    # only completed phases with explicit evidence in that checkpoint.
                    for row in steps:
                        if row.get("status") != "done":
                            continue
                        phase = {"tower": "silver", "ironTwins": "fortress", "crypts": "crypts",
                                 "towerClimb": "climb"}.get(row.get("step"))
                        if row.get("tokens"):
                            phase = row.get("mode")
                        if row.get("spend") in ("cityKeys", "forestEnergy"):
                            phase = "city" if row["spend"] == "cityKeys" else "forest"
                        if phase:
                            done.add(phase)
                done.difference_update(retry_phases(steps))
                if any(s.get("step") == "towerClimb" and s.get("reason") == "boss_floor_first" for s in steps):
                    done.discard("climb")
                steps[:] = [s for s in steps if not (s.get("step") == "battle" and s.get("prototypeId") == 5362005)]
            self.losses.update(losses)
            self.resumed = True
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def align(self, board):
        if board.get("status") != "captured" or board.get("partial") or not signature(board):
            raise ValueError("incomplete_daily_board")
        current = signature(board)
        if self.board and self.board != current:
            self.done.clear()
            self.steps.clear()
            self.boss_attempts.clear()
            for counts in self.losses.values():
                counts.clear()
            self.resumed = False
            self.round = 0
        self.board = current

    def save(self):
        if self.board:
            atomic_write_json(self.path, {"version": 1, "day": self.day, "account": self.user,
                "bossAttempts": sorted(self.boss_attempts), "board": self.board, "done": sorted(self.done), "steps": self.steps, "round": self.round,
                "losses": {name: list(table.items()) for name, table in self.losses.items()}})

    def finish(self):
        self.path.unlink(missing_ok=True)
