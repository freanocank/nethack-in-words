"""Contrast routes, bindings and non-requests on the same visible board."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import route_words
from adventure import Adviser
from experiments.round25 import evaluate as prior

HERE = Path(__file__).resolve().parent
SUITES = {
    "crossing": (24, "54087d253decc9e53dc744527bbba8bb9514ababef236c4bcb4cf1d55e5fe1a2"),
    "turn": (12, "85a58e2ae56f6310654cfa67749ce93bb7ff66dd4dd0bdcf7a36a01a35883ede"),
    "exit": (8, "7ae1a7c094e0d2b7b3fd9b838ac8d729321def5a5f6a8899cad57d1576aa837a"),
}
MODES = ("current", "offline")
GOALS = dict(
    up=(5, 2),
    down=(9, 2),
    gold=(5, 4),
    food=(9, 4),
    potion=(5, 6),
    plus=(9, 6),
    fountain=(7, 2),
    last=(7, 6),
)
BOARD = {
    point: (glyph, "") for point, glyph in zip(GOALS.values(), "<>$%!+{.", strict=True)
}


def suites():
    seen = {r["text"] for rows in prior.suites().values() for r in rows}
    return {name: load(name, size, sha, seen) for name, (size, sha) in SUITES.items()}


def load(name, size, sha, seen):
    path = HERE / f"{name}.tsv"
    if prior.digest(path) != sha:
        raise ValueError(f"Changed {name} suite")
    cases = []
    for i, line in enumerate(path.read_text().splitlines()):
        label, text = line.split("\t")
        topic, _, side = label.partition(":")
        if not text or text in seen or not text.isprintable():
            raise ValueError(text)
        seen.add(text)
        if topic == "path":
            kind, expected = "path", list(GOALS[side])
        elif topic == "none":
            kind, expected = "none", None
        else:
            kind, expected = "key", prior.sequence(topic, side or None)
        cases.append(
            dict(index=i, text=text, label=label, kind=kind, expected=expected)
        )
    if Counter(c["kind"] for c in cases) != dict(key=size, path=size, none=size):
        raise ValueError("Unbalanced suite")
    return cases


def run(row, heads, adviser):
    trial = prior.Trial(tiles=BOARD)
    g = trial.game
    (
        g.step_filter,
        g.ground_edit_filter,
        g.ground_slot_filter,
        g.meal_filter,
        g.door_filter,
    ) = heads
    g.fast_meals = bool(g.meal_filter)
    g.adviser = adviser
    g.key_help = True
    g.map_focus = route_words.stamp(g.frame), GOALS["last"]

    def intercept(frame, ch):
        trial.keys.append(ch)
        raise prior.Attempt

    g.tty.send = intercept
    start = perf_counter()
    try:
        trial.say(row["text"])
    except prior.Attempt:
        pass
    ms = (perf_counter() - start) * 1000
    tip = g.key_tip or {}
    goal = (g.path_info or {}).get("goal")
    if g.intent.get("error") or trial.keys or g.pending:
        raise AssertionError((row, g.intent, trial.keys, g.pending))
    if tip:
        topic = tip["topic"]
        if side := g.intent.get("key_direction"):
            topic += ":" + side
        actual, value = topic, tip["keys"]
    elif g.intent["op"] == "path":
        actual, value = "path:" + g.intent["target"], goal
    elif g.intent["op"] in ("help", "unsafe", "unknown"):
        actual, value = "none", None
    else:
        actual, value = "other", None
    return dict(
        **row,
        actual=actual,
        value=value,
        calls=g.clock.calls,
        op=g.intent["op"],
        match=(actual, value) == (row["label"], row["expected"]),
    ), ms


def measure(rows, adviser, repeats):
    heads = (
        (prior.step(), prior.edit(), prior.role(), prior.meal(), prior.load_light())
        if adviser
        else (None,) * 5
    )
    results, times = [], []
    for row in rows[:3]:
        run(row, heads, adviser)
    for i in range(repeats):
        for row in rows:
            result, ms = run(row, heads, adviser)
            if not i:
                results.append(result)
            elif results[row["index"]] != result:
                raise AssertionError(row)
            times.append(ms)
    stats = {
        k: sum(r["match"] for r in results if r["kind"] == k)
        for k in ("path", "key", "none")
    }
    stats.update(
        wrong=sum(not r["match"] and r["actual"] != "none" for r in results),
        calls=sum(r["calls"] for r in results),
        ms=prior.timing(times),
    )
    return dict(rows=results, stats=stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", prior.Meter):
            for mode in MODES:
                report = {
                    n: measure(
                        rows, adviser if mode == "current" else None, args.repeats
                    )
                    for n, rows in groups.items()
                }
                print(mode, {k: v["stats"] for k, v in report.items()})
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
