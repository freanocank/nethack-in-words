"""Evaluate quantity edits on reproducible proposals. No game I/O, no cached replies."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import actions
import quantity_edit
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.compare import stats
from experiments.round5.data import digest
from experiments.round8.evaluate import setup
from experiments.round9.evaluate import client as previous_client
from experiments.round9.evaluate import inventory_for
from experiments.round9.evaluate import suites as previous
from experiments.round10 import micro

HERE = Path(__file__).resolve().parent
HASHES = {
    "edits": "cea5fa97de6eb98e00a8897090363ea5a67dc223760e1a87c9d40985d68b1dbc",
    "relative": "f4fea97ce6bc15bf8cb54627fc2cb0d4adaeefb80182c1fce406041f963ac949",
    "mixed": "50100dc72e78f613724b764a8a6419aef8e3e6b9fdf0b24c876bece71e02ad7a",
    "fresh": "5fea764826c65215c6e94a4aeac8983815960f0b4fe6142cc488f0d735e0c0b0",
}
MODES = ("round9", "checked", "micro", "offline")


def fixture(name):
    fruit = name == "relative"
    total = 7 if fruit else 6
    pack, menu = inventory_for("final" if fruit else "blind")
    return tuple(raw.replace("5 ", f"{total} ") for raw in (pack, menu))


def suites():
    old = {key(r["text"]) for rows in previous().values() for r in rows}
    for split in ("train", "dev"):
        for line in (micro.OUT / (split + ".jsonl")).read_text().splitlines():
            row = json.loads(line)
            if actions.is_utterance(row["text"]):
                old.add(key(row["text"]))
    data = {}
    for name, sha in HASHES.items():
        path = HERE / (name + ".json")
        if digest(path) != sha:
            raise ValueError(f"Changed suite {name}")
        rows = json.loads(path.read_bytes())
        if Counter(r["group"] for r in rows) != Counter(keep=30, move=30, stop=60):
            raise ValueError(f"Unexpected groups in {name}")
        total = 7 if name == "relative" else 6
        for index, row in enumerate(rows):
            text = row["text"]
            prior, label = (
                actions.validate(row[field]) for field in ("prior", "label")
            )
            if not actions.is_utterance(text) or key(text) in old:
                raise ValueError(f"Overlap or invalid text {name} {index}")
            old.add(key(text))
            if (
                prior["op"] not in quantity_edit.COUNTED
                or not 1 <= prior["count"] < total
            ):
                raise ValueError(f"Invalid prior {name} {index}")
            if row["group"] == "stop":
                if label["op"] != "unknown":
                    raise ValueError(f"Unexpected negative label {name} {index}")
                continue
            verb = prior["op"].split("_")[0]
            op = verb + ("_keep" if row["group"] == "keep" else "_some")
            if (
                label["op"] != op
                or label["target"] != prior["target"]
                or not 1 <= label["count"] < total
            ):
                raise ValueError(
                    f"Changed item, invalid count or direction {name} {index}"
                )
        data[name] = rows
    return data


def client(mode):
    g = previous_client("offline" if mode == "offline" else "checked")
    g.revisions = mode != "round9"
    g.edit_filter = micro.load() if mode == "micro" else None
    return g


def predict(game, row, pack, menu):
    prior = row["prior"]
    setup(game, prior, pack, menu)
    old = game.pending
    if prior["op"].startswith("drop"):
        old["intent"].pop("bag", None)
    took = prior["op"].startswith("retrieve")
    attempts, keys = [], []
    game.execute = lambda label, *args, **kw: attempts.append(label)
    game.press = keys.append
    start = perf_counter()
    game.interpret(row["text"])
    ms = (perf_counter() - start) * 1000
    if game.intent.get("error"):
        raise RuntimeError(game.intent["error"])
    pending = game.pending
    prediction = (
        attempts[0]
        if attempts
        else pending["intent"]
        if pending and pending is not old
        else {}
    )
    return dict(
        predicted=actions.normalize(prediction),
        attempted=bool(attempts),
        stale=pending is old,
        unexpected_keys=keys
        != (["\x1b"] if took and not pending and not attempts else []),
        model=game.clock.ms["model_ms"] > 0,
    ), ms


def measure(game, rows, fixture_data, repeats):
    records, times, calls = [], [], []
    for row in rows[:3]:
        predict(game, row, *fixture_data)
    for rep in range(repeats):
        for i, row in enumerate(rows):
            result, ms = predict(game, row, *fixture_data)
            times.append(ms)
            if result["model"]:
                calls.append(ms)
            item = dict(**row, **result, index=i)
            if not rep:
                records.append(item)
            elif item != records[i]:
                raise ValueError(f"Inconsistent result {i}")
    report = stats(records)
    report.update(
        hits={
            g: sum(r["label"] == r["predicted"] and r["group"] == g for r in records)
            for g in ("keep", "move", "stop")
        },
        wrong_indices=[
            r["index"]
            for r in records
            if r["label"] != r["predicted"] and r["predicted"]["op"] != "unknown"
        ],
        stale=sum(r["stale"] for r in records),
        attempts=sum(r["attempted"] for r in records),
        bad_keys=sum(r["unexpected_keys"] for r in records),
        model_calls=sum(r["model"] for r in records),
        ms=timing(times),
        model_ms=timing(calls),
    )
    return dict(stats=report, rows=records)


def standalone(rows, repeats):
    classify = micro.load()
    times, guesses = [], []
    for rep in range(repeats):
        for i, row in enumerate(rows):
            start = perf_counter()
            kind, score = classify(row["text"], row["prior"])
            times.append((perf_counter() - start) * 1000)
            guess = kind if score >= classify.threshold else "stop"
            if not rep:
                guesses.append(guess)
            elif guesses[i] != guess:
                raise ValueError(f"Inconsistent model result {i}")
    counts = Counter((r["group"], guess) for r, guess in zip(rows, guesses))
    return dict(
        threshold=classify.threshold,
        confusion={g: {k: counts[g, k] for k in micro.CLASSES} for g in micro.CLASSES},
        ms=timing(times),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Expect a positive repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        g = client(mode)
        try:
            data = {
                n: measure(g, rows, fixture(n), args.repeats)
                for n, rows in groups.items()
            }
            for name, result in data.items():
                print(mode, name, result["stats"], flush=True)
            (args.output / f"{mode}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            )
        finally:
            if g.adviser:
                g.adviser.pool.shutdown()
    results = {n: standalone(rows, args.repeats) for n, rows in groups.items()}
    (args.output / "classifier.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
