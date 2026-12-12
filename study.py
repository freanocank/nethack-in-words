"""Optional local labels. Only intentionally reviewed examples are exported."""

import json
import math
import re
import sqlite3
import unicodedata
from contextlib import closing
from time import perf_counter

import actions
import intents
import surroundings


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


def rewrite_for(text, label, rewrite):
    """Only save an explicitly supplied alternative. Never infer one from the next turn."""
    if rewrite is None or rewrite == "":
        return None
    if not isinstance(rewrite, str) or not actions.is_utterance(rewrite):
        raise ValueError("另一种说法应为 160 字以内的中文单句。")
    rewrite = rewrite.strip()

    def key(value):
        return re.sub(r"[\s。!！?？,，]", "", unicodedata.normalize("NFKC", value).casefold())

    if key(text) == key(rewrite):
        raise ValueError("两种说法相同。可以留空，或换一种表达。")
    # A clear disagreement is worth a second look. Unknown paraphrases are
    # useful supervision, so rule recognition is not a prerequisite.
    parsed = {"op": "around"} if surroundings.match(rewrite) else actions.normalize(intents.parse(rewrite))
    if parsed["op"] != "unknown" and parsed != label:
        raise ValueError("另一种说法与标注的动作或参数不符，请核对或留空。")
    return rewrite


class Study:
    """Store reviewed examples across launches. Updates replace labels by event ID."""

    def __init__(self, home):
        self.path = home / "labels.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, sample TEXT NOT NULL)")

    def review(self, event, label, rewrite=None):
        if label is not None:
            label = actions.validate(label)
            rewrite = rewrite_for(event["text"], label, rewrite)
        else:
            rewrite = None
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
                if "practice" in event:
                    sample["practice"] = event["practice"]
                if rewrite:
                    sample["rewrite"] = rewrite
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
        event["rewrite"] = rewrite
        return {"id": event["id"], "label": label, "rewrite": rewrite}

    def client_time(self, event, ms):
        if type(ms) not in (int, float) or not 0 <= ms <= 3600000 or not math.isfinite(ms):
            raise ValueError("无效的显示耗时。")
        event["timing"]["client_ms"] = round(ms, 3)
        # The browser can submit a review before the next animation frame.
        if event["label"] is not None:
            self.review(event, event["label"], event.get("rewrite"))
        return {"id": event["id"]}

    def library(self):
        fields = ("id", "text", "label", "prediction", "rewrite", "practice")
        with closing(sqlite3.connect(self.path)) as con:
            rows = con.execute("SELECT sample FROM reviews ORDER BY rowid DESC")
            return [{k: sample.get(k) for k in fields} for (raw,) in rows if (sample := json.loads(raw))]

    def forget(self, event_id):
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("请选择一条标注。")
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("DELETE FROM reviews WHERE id=?", (event_id,))

    def export(self):
        with closing(sqlite3.connect(self.path)) as con:
            rows = con.execute("SELECT sample FROM reviews ORDER BY rowid")
            return b"".join((row[0] + "\n").encode() for row in rows)
