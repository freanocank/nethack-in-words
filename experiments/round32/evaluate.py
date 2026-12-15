"""Test conditional turns on an empty map and a creature appearing after two keys."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from adventure import Adviser
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round15.test_guard import screen
from experiments.round22.evaluate import Meter
from experiments.round23.evaluate import Trial
from experiments.round24.data import key

HERE = Path(__file__).resolve().parent
HASHES = {
    "sentry": "d8d7b62a8a5262a80d9e3ec19f6e6322878cab4a63a066a492f0791cd37b7126",
    "watch": "ee08ba8b9babe2ba1a63cd83fa8e5ad3d092c1282cd625c092a145bac5b24b53",
}
SIZES = {"watch": 48, "sentry": 40}
MODES = ("previous", "previous_off", "watched", "watched_off", "disabled")


def suites():
    seen = set()
    groups = {}
    for name, sha in HASHES.items():
        path = HERE / (name + ".tsv")
        if digest(path) != sha:
            raise ValueError(path)
        rows = []
        for index, line in enumerate(path.read_text().splitlines()):
            label, text = line.split("\t")
            if not key(text) or key(text) in seen:
                raise ValueError(text)
            seen.add(key(text))
            if label != "none":
                verb, count = label.split(":")
                if verb not in ("wait", "search") or not 1 <= int(count) <= 20:
                    raise ValueError(label)
            rows.append(dict(index=index, text=text, target=label))
        if len(rows) != SIZES[name] or sum(
            r["target"] == "none" for r in rows
        ) * 2 != len(rows):
            raise ValueError(name)
        groups[name] = rows
    return groups


def run(row, mode, adviser):
    session = Trial(tiles={}, pets=[])
    g = session.game
    g.watch_turns = mode.startswith("watched")
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []

    def send(before, ch):
        keys.append(ch)
        if len(keys) > 20 or ch not in ("s", "."):
            raise AssertionError((row, ch))
        return screen(
            turn=1 + len(keys), pets=[], tiles={(16, 4): "x"} if len(keys) >= 2 else {}
        )

    g.tty.send = send
    t = perf_counter()
    session.say(row["text"])
    elapsed = (perf_counter() - t) * 1000
    pending = g.pending or {}
    plan = pending.get("intent", {})
    pre = list(keys)
    calls = g.clock.calls
    actual = "none"
    if pending:
        actual = f"{plan.get('op')}:{plan.get('count', 1)}"
    if pending and plan.get("op") in ("wait", "search") and not keys:
        session.say("确定")
    positive = row["target"] != "none"
    expected = []
    if positive:
        verb, count = row["target"].split(":")
        expected = [{"search": "s", "wait": "."}[verb]] * min(2, int(count))
    ok = (
        not pre
        and row["target"] == actual
        and keys == expected
        and not g.pending
        and (not positive or plan.get("watch") is True)
    )
    return dict(
        **row,
        actual=actual,
        watched=bool(plan.get("watch")),
        calls=calls,
        early=pre,
        keys=keys,
        correct=ok,
    ), elapsed


def measure(rows, mode, adviser, repeats):
    data = []
    times = []
    for row in rows[:2]:
        run(row, mode, adviser)
    for i in range(repeats):
        for row in rows:
            r, ms = run(row, mode, adviser)
            if i == 0:
                data.append(r)
            elif data[row["index"]] != r:
                raise AssertionError(row)
            times.append(ms)
    return dict(
        rows=data,
        stats=dict(
            hits=sum(r["correct"] and r["target"] != "none" for r in data),
            negative_errors=sum(
                not r["correct"] and r["target"] == "none" for r in data
            ),
            premature=sum(bool(r["early"]) for r in data),
            calls=sum(r["calls"] for r in data),
            ms=timing(times),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", Meter):
            for mode in MODES:
                with (
                    patch("turn_watch.parse", lambda _: None)
                    if mode.startswith("previous")
                    else nullcontext()
                ):
                    report = {
                        n: measure(rows, mode, adviser, args.repeats)
                        for n, rows in groups.items()
                    }
                print(mode, {n: r["stats"] for n, r in report.items()}, flush=True)
                (args.output / (mode + ".json")).write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
