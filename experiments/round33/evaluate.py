"""Score rest requests against a simulated rise of one HP per turn."""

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
from experiments.round32.history import samples
from nhtty import Frame

HERE = Path(__file__).resolve().parent
HASHES = {
    "rest": "e7f24dae60772d0384df781d44a70326daff7444e02de81aa938168d077d1828",
    "limits": "5f469a34847901380bcaddaa6b40b70a23c45de5a00570b398b1bb9427402784",
}
SIZES = {"rest": 48, "limits": 40}
MODES = ("previous", "previous_off", "watched", "watched_off", "disabled")


def suites():
    seen = set(map(key, samples()))
    for path in (HERE.parent / "round32").glob("*.tsv"):
        seen.update(key(t.split("\t")[-1]) for t in path.read_text().splitlines())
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
                if (verb != "full" and not 12 <= int(verb) <= 18) or not 1 <= int(
                    count
                ) <= 20:
                    raise ValueError(label)
            rows.append(dict(index=index, text=text, target=label))
        if len(rows) != SIZES[name] or sum(
            r["target"] == "none" for r in rows
        ) * 2 != len(rows):
            raise ValueError(name)
        groups[name] = rows
    return groups


def frame(hp=11, turn=1, **kwargs):
    f = screen(turn=turn, pets=[], **kwargs)
    return Frame(f.view.replace("HP:11(11)", f"HP:{hp}(18)"), f.x, f.y, pets=f.pets)


class Attempt(Exception):
    pass


def run(row, mode, adviser):
    session = Trial(tiles={}, pets=[])
    g = session.game
    g.watch_turns = mode != "disabled"
    g.frame = g.map_frame = frame()
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []

    def send(before, ch):
        keys.append(ch)
        if len(keys) > 20 or ch != ".":
            raise Attempt
        return frame(min(18, 11 + len(keys)), 1 + len(keys))

    def say(text):
        try:
            session.say(text)
        except Attempt:
            pass

    g.tty.send = send
    t = perf_counter()
    say(row["text"])
    elapsed = (perf_counter() - t) * 1000
    pending = g.pending or {}
    plan = pending.get("intent", {})
    pre = list(keys)
    calls = g.clock.calls
    actual = "none"
    if pending:
        actual = f"{plan.get('hp_goal', plan.get('op'))}:{plan.get('count', 1)}"
    if pending and plan.get("op") in ("wait", "search") and not keys:
        say("确定")
    positive = row["target"] != "none"
    expected = []
    if positive:
        verb, count = row["target"].split(":")
        expected = ["."] * min((18 if verb == "full" else int(verb)) - 11, int(count))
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
                    patch("rest_until.parse", lambda _: None)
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
