"""Score inspection routing only. Other commands are recorded but never executed."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from nhtty import OFFSET
from study import Clock
from test_surroundings import scene

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / ".local/round11/model"
HASHES = {
    "challenge": "45eac11d74358afe98e7a368be47d3a93b0a1e93ddb5e0488351021c328868dc",
    "third": "35cbceeed7e43f324f2982c1a55e2e9ac2dc652a6dd92e78870ff228e1888e42",
    "second": "f9d929f77a12a38d6c0f95c9f57eb2fa925ca391782c4500e2fcd1eb3b450e87",
    "blind": "ff19605dfc036d97613c0d822f17e1ad84401a1ad87b6237b7cb927c1c10cd9c",
}
MODES = ("round10", "strict", "wide", "model", "offline")
EXPECTED = {**dict.fromkeys(OFFSET, 4), "pet": 12, "+": 12, "$": 12, "": 52}


def suites():
    seen = set()
    for split in ("train", "dev"):
        for line in (DATA / (split + ".jsonl")).read_text().splitlines():
            seen.add(key(json.loads(line)["text"]))
    result = {}
    for name, sha in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != sha:
            raise ValueError(f"Changed suite {name}")
        rows = json.loads(path.read_bytes())
        if Counter(row["target"] for row in rows) != EXPECTED:
            raise ValueError(f"Unexpected target counts in {name}")
        for i, row in enumerate(rows):
            text = row["text"]
            if (
                not isinstance(text, str)
                or not text.isprintable()
                or not text.strip()
                or len(text) > 160
            ):
                raise ValueError(f"Invalid input in {name} at {i}")
            canonical = key(text)
            if canonical in seen:
                raise ValueError(f"Overlapping input in {name} at {i}")
            seen.add(canonical)
        result[name] = rows
    return result


def fixture():
    tiles = {(7 + dx, 4 + dy): "." for dx, dy in OFFSET.values()}
    tiles.update({(6, 3): "f", (9, 4): "+", (5, 6): "$"})
    return scene(tiles, x=7, y=4, pets=[[6, 3]])


def forbidden(*args, **kwargs):
    raise AssertionError("Game interaction during offline evaluation")


class Meter(Clock):
    """Count each timed adviser call, including multiple calls in one request."""

    def __init__(self):
        super().__init__()
        self.calls = 0

    def measure(self, stage, fn, *args):
        if stage == "model_ms":
            self.calls += 1
        return super().measure(stage, fn, *args)


def client(mode):
    if mode not in MODES:
        raise ValueError("Unsupported mode")
    g = Adventure.__new__(Adventure)
    g.dialogue_mode = g.review_context = g.portions = g.reserves = g.revisions = True
    g.glances = mode != "round10"
    g.broad_glances = mode != "strict"
    g.focus = g.pending = None
    g.press = g.execute = forbidden
    g.adviser = (
        None if mode == "offline" else Adviser("mini11" if mode == "model" else "mini7")
    )
    if g.adviser:
        try:
            g.adviser.loader.result()
        except BaseException:
            g.adviser.pool.shutdown()
            raise
    return g


def predict(game, text):
    game.frame = game.map_frame = fixture()
    game.focus = game.pending = game._next_focus = None
    game.items, game.steps = [], []
    game.intent, game.source = {}, "中文"
    game.native_menu = False
    game.clock = Meter()
    start = perf_counter()
    intent, source = game.understand(text, game.clock)
    ms = 1000 * (perf_counter() - start)
    if intent.get("error"):
        raise RuntimeError(intent["error"])
    if game.pending or game.steps:
        raise RuntimeError("Unexpected game interaction")
    glance = intent["op"] == "glance"
    if glance and (not isinstance(intent.get("target"), str) or not intent["target"]):
        raise ValueError("Missing inspection target")
    return (
        dict(
            predicted=intent,
            source=source,
            glance_target=intent["target"] if glance else "",
            model=game.clock.calls > 0,
            calls=game.clock.calls,
        ),
        ms,
        game.clock.ms["model_ms"],
    )


def measure(game, rows, repeats):
    records, times, model_times = [], [], []
    for row in rows[:3]:
        predict(game, row["text"])
    for rep in range(repeats):
        for i, row in enumerate(rows):
            result, elapsed, model_ms = predict(game, row["text"])
            times.append(elapsed)
            if result["model"]:
                model_times.append(model_ms)
            record = dict(**row, **result, index=i)
            if not rep:
                records.append(record)
            elif record != records[i]:
                raise ValueError(f"Inconsistent routing at {i}")
    hits = Counter(r["target"] for r in records if r["glance_target"] == r["target"])
    wrong = [
        r["index"]
        for r in records
        if r["glance_target"] and r["glance_target"] != r["target"]
    ]
    n = len(records)
    negatives = sum(not r["target"] for r in records)
    false_accept = negatives - hits[""]
    stats = dict(
        n=n,
        exact=sum(hits.values()),
        commands=[sum(hits.values()) - hits[""], n - negatives],
        stop=[hits[""], negatives],
        hits={t or "stop": hits[t] for t in EXPECTED},
        wrong=len(wrong),
        wrong_indices=wrong,
        wrong_target=len(wrong) - false_accept,
        false_accept=false_accept,
        missed=sum(bool(r["target"]) and not r["glance_target"] for r in records),
        model_calls=sum(r["calls"] for r in records),
        model_requests=sum(r["model"] for r in records),
        ms=timing(times),
        model_ms=timing(model_times),
    )
    return dict(stats=stats, rows=records)


def standalone(classify, rows, repeats):
    """Evaluate only the binary head. It cannot identify a location."""
    records, times = [], []
    for rep in range(repeats):
        for i, row in enumerate(rows):
            start = perf_counter()
            score = classify(row["text"])
            times.append(1000 * (perf_counter() - start))
            guess = score >= classify.threshold
            if not rep:
                records.append(
                    dict(
                        index=i,
                        expected=bool(row["target"]),
                        predicted=guess,
                        score=score,
                    )
                )
            elif guess != records[i]["predicted"]:
                raise ValueError(f"Inconsistent binary classification at {i}")
    tp = sum(r["expected"] and r["predicted"] for r in records)
    fp = sum(not r["expected"] and r["predicted"] for r in records)
    positives = sum(r["expected"] for r in records)
    negatives = len(records) - positives
    stats = dict(
        n=len(records),
        threshold=classify.threshold,
        commands=[tp, positives],
        stop=[negatives - fp, negatives],
        false_accept=fp,
        missed=positives - tp,
        model_calls=len(records),
        ms=timing(times),
    )
    return dict(stats=stats, rows=records)


def save(out, mode, data):
    for name, result in data.items():
        print(mode, name, result["stats"], flush=True)
    (out / f"{mode}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Expect a positive repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        game = client(mode)
        try:
            data = {n: measure(game, rows, args.repeats) for n, rows in groups.items()}
            save(args.output, mode, data)
            if mode == "model":
                classify = game.adviser.loader.result().glance
                results = {
                    n: standalone(classify, rows, args.repeats)
                    for n, rows in groups.items()
                }
                save(args.output, "classifier", results)
        finally:
            if game.adviser:
                game.adviser.pool.shutdown()


if __name__ == "__main__":
    main()
