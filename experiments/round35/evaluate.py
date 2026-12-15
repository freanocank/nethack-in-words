"""Measure the original client with a simulated turn stream and native descriptions."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import farlook
from adventure import Adviser
from experiments.round5.data import digest
from experiments.round15.test_guard import screen
from experiments.round22.evaluate import Meter
from experiments.round23.evaluate import Trial
from experiments.round24.data import key
from experiments.round32.history import samples
from experiments.round33 import evaluate as old

HERE = Path(__file__).resolve().parent
HASHES = {
    "trail": "68d1a0114939f2455fa79361a5edffcce052ac81cdbbbfe2efffbebb28265468",
    "bends": "9aa3627cdb62d17a1424c2a760254d319c85bbebe6c1108c209673fb0dfe74b9",
}
SIZES = {"trail": 48, "bends": 32}
MODES = ("previous", "previous_off", "current", "current_off", "disabled")


def suites():
    seen = set(map(key, samples()))
    for i in range(32, 35):
        for path in (HERE.parent / f"round{i}").glob("*.tsv"):
            seen.update(key(t.split("\t")[-1]) for t in path.read_text().splitlines())
    groups = {}
    for name, sha in HASHES.items():
        path = HERE / (name + ".tsv")
        if digest(path) != sha:
            raise ValueError(path)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            target, text = line.split("\t")
            if not key(text) or key(text) in seen:
                raise ValueError(text)
            seen.add(key(text))
            if target != "none":
                dest, n = target.split(":")
                if dest not in ("up", "down", "end") or not 1 <= int(n) <= 20:
                    raise ValueError(target)
            rows.append(dict(index=i, text=text, target=target))
        if len(rows) != SIZES[name] or 2 * sum(
            r["target"] == "none" for r in rows
        ) != len(rows):
            raise ValueError(name)
        groups[name] = rows
    return groups


def scene(steps=0, up=False, danger=False, **kwargs):
    return screen(
        (7 + steps, 4),
        turn=steps + 1,
        tiles={(11, 4): "<" if up else ">", **({(25, 8): "d"} if danger else {})},
        pets=[],
        **kwargs,
    )


def preview(up=False):
    t = Trial(tiles={}, pets=[])
    g = t.game
    g.watch_turns = True
    g.frame = g.map_frame = scene(up=up)
    t.say("到上楼梯怎么走" if up else "到下楼梯怎么走")
    if not g.walk_plan or g.walk_plan.points != tuple((x, 4) for x in range(8, 12)):
        raise AssertionError("Missing preview")
    return t


def trial(row, mode, adviser, interrupted):
    up = row["target"].startswith("up:")
    t = preview(up)
    g = t.game
    g.watch_turns = mode != "disabled"
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []
    looks = []

    def read(game, x, y):
        looks.append([x, y])
        glyph = game.frame.cell(x, y)
        detail = {
            ".": "floor of a room",
            ">": "staircase down",
            "<": "staircase up",
        }.get(glyph, "unknown")
        return farlook.Glance(True, glyph, detail)

    def send(before, ch):
        keys.append(ch)
        if ch != "l" or len(keys) > 4:
            raise old.Attempt
        return scene(len(keys), up, interrupted and len(keys) >= 2)

    def say(text):
        try:
            t.say(text)
        except old.Attempt:
            pass

    g.tty.send = send
    with patch("farlook.inspect_cell", read):
        start = perf_counter()
        say(row["text"])
        elapsed = (perf_counter() - start) * 1000
        calls = g.clock.calls
        pending = g.pending or {}
        plan = pending.get("intent", {})
        actual = "none"
        if pending.get("type") == "route_walk":
            dest = {"上": "up", "下": "down", "": "end"}[plan["stairs"]]
            actual = f"{dest}:{plan['limit']}"
        elif pending:
            actual = pending["type"]
        early = bool(keys or looks)
        if (
            pending
            and not early
            and pending.get("type") in ("route_walk", "route_step")
        ):
            say("确定")
    n = (
        0
        if row["target"] == "none"
        else min(2 if interrupted else 4, int(row["target"].split(":")[1]))
    )
    ok = (
        not early
        and row["target"] == actual
        and not g.pending
        and keys == ["l"] * n
        and looks == [[8 + i, 4] for i in range(n)]
        and (g.frame.x, g.frame.y) == (7 + n, 4)
    )
    return dict(
        actual=actual, early=early, calls=calls, keys=keys, looks=looks, correct=ok
    ), elapsed


def run(row, mode, adviser):
    clear, ms = trial(row, mode, adviser, False)
    stop, _ = trial(row, mode, adviser, True)
    return dict(
        **row,
        clear=clear,
        stop=stop,
        early=clear["early"] or stop["early"],
        calls=clear["calls"] + stop["calls"],
        correct=clear["correct"] and stop["correct"],
    ), ms


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", Meter), patch.object(old, "run", run):
            for mode in MODES:
                with (
                    patch("route_walk.parse", lambda _: None)
                    if mode.startswith("previous")
                    else nullcontext()
                ):
                    data = {
                        k: old.measure(v, mode, adviser, args.repeats)
                        for k, v in tests.items()
                    }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {k: r["stats"] for k, r in data.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
