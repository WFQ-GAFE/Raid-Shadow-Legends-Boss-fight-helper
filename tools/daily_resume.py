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
            for counts in self.losses.values():
                counts.clear()
            self.resumed = False
            self.round = 0
        self.board = current

    def save(self):
        if self.board:
            atomic_write_json(self.path, {"version": 1, "day": self.day, "account": self.user,
                "board": self.board, "done": sorted(self.done), "steps": self.steps, "round": self.round,
                "losses": {name: list(table.items()) for name, table in self.losses.items()}})

    def finish(self):
        self.path.unlink(missing_ok=True)
