"""Optional local labels. Only intentionally reviewed examples are exported."""

import json
import math
import sqlite3
from contextlib import closing
from time import perf_counter

import actions


class Clock:
    def __init__(self, previous=None):
        self.start = perf_counter()
        self.ms = dict(parse_ms=0.0, model_ms=0.0, game_ms=0.0, total_ms=0.0)
        if previous:
            self.ms.update(previous)

    def measure(self, stage, fn, *args):
        start = perf_counter()
        try:
            return fn(*args)
        finally:
            self.ms[stage] += (perf_counter() - start) * 1000

    def snapshot(self):
        values = self.ms.copy()
        values["total_ms"] += (perf_counter() - self.start) * 1000
        return {key: round(value, 4) for key, value in values.items()}


def compact_context(frame, items):
    """Keep pre-action state, without terminal text, character names or inventory letters."""
    result = {k: frame.stats[k] for k in ("turn", "hp", "maxhp", "ac", "xl") if k in frame.stats}
    result["items"] = [{"category": i["category"], "equipped": bool(i["equipped"])} for i in items]
    return result


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Study:
    """Store reviewed examples across launches. Updates replace labels by event ID."""

    def __init__(self, home):
        self.path = home / "labels.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, sample TEXT NOT NULL)")

    def review(self, event, label):
        if label is not None:
            label = actions.validate(label)
        with closing(sqlite3.connect(self.path)) as con, con:
            if label is None:
                con.execute("DELETE FROM reviews WHERE id=?", (event["id"],))
            else:
                fields = (
                    "id",
                    "text",
                    "prediction",
                    "source",
                    "timing",
                    "context",
                    "previewed",
                    "review_only",
                    "model",
                )
                sample = {key: event[key] for key in fields}
                sample.update(
                    schema=actions.SCHEMA,
                    label=label,
                    review="accepted" if label == event["prediction"] else "corrected",
                )
                con.execute(
                    "INSERT OR REPLACE INTO reviews VALUES(?,?)",
                    (event["id"], dumps(sample)),
                )
        event["label"] = label
        return {"id": event["id"], "label": label}

    def client_time(self, event, ms):
        if type(ms) not in (int, float) or not 0 <= ms <= 3600000 or not math.isfinite(ms):
            raise ValueError("无效的显示耗时。")
        event["timing"]["client_ms"] = round(ms, 3)
        # The browser can submit a review before the next animation frame.
        if event["label"] is not None:
            self.review(event, event["label"])
        return {"id": event["id"]}

    def export(self):
        with closing(sqlite3.connect(self.path)) as con:
            rows = con.execute("SELECT sample FROM reviews ORDER BY rowid")
            return b"".join((row[0] + "\n").encode() for row in rows)
