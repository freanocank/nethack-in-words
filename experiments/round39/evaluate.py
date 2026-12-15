"""Check the chosen pile, every inspection and the no-pickup move."""

import argparse
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import farlook
from adventure import Adviser
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round33 import evaluate as timing
from experiments.round35 import evaluate as walk
from nhtty import DIRECTIONS, OFFSET

HERE = Path(__file__).resolve().parent
HASHES = {
    "field": "e87949b72683f10bd68befbfc4d0b4abee967a42d1d52465de15707477bc2ad6",
    "gold": "d33e9f724ccc5b38556438e02ee3b0da5a22bbd267c871ac0c96b780ec9c9231",
}
SIZES = {"field": 24, "gold": 48}
MODES = walk.MODES
VECTORS = dict(L="w", R="e", U="n", S="s", A="nw", B="ne", C="sw", D="se")
DELTAS = {DIRECTIONS[name]: delta for name, delta in OFFSET.items()}


def point(label, n=3):
    dx, dy = OFFSET[VECTORS[label]]
    return (10 + n * dx, 9 + n * dy)


def suites():
    seen = set(map(key, walk.samples()))
    for i in range(32, 39):
        for path in (HERE.parent / f"round{i}").glob("*.tsv"):
            seen.update(
                key(line.split("\t")[-1]) for line in path.read_text().splitlines()
            )
    groups = {}
    for group, digest in HASHES.items():
        path = HERE / (group + ".tsv")
        if walk.digest(path) != digest:
            raise ValueError(path)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            layout, target, text = line.split("\t")
            if key(text) in seen or not key(text) or set(layout) - set(VECTORS) - {"-"}:
                raise ValueError(line)
            seen.add(key(text))
            if target != "none":
                label, limit = target.split(":")
                if label not in layout or not 1 <= int(limit) <= 20:
                    raise ValueError(line)
            rows.append(dict(index=i, text=text, target=target, layout=layout))
        if len(rows) != SIZES[group] or 2 * sum(
            r["target"] == "none" for r in rows
        ) != len(rows):
            raise ValueError(group)
        groups[group] = rows
    return groups


def start(layout, enabled=True):
    t = walk.Trial(tiles={}, pets=[])
    g = t.game
    g.watch_turns = g.walk_edits = g.spoken_walk = g.stair_walk = True
    g.gold_walk = enabled
    t.tiles = {(x, y): "." for x in range(6, 15) for y in range(5, 14)}
    t.tiles.update({point(c): "$" for c in layout if c != "-"})
    g.frame = g.map_frame = walk.screen((10, 9), tiles=t.tiles, pets=[])
    return t


def trial(row, mode, adviser, interrupted):
    t = start(row["layout"], mode.startswith("current"))
    g = t.game
    g.watch_turns = mode != "disabled"
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []
    looks = []

    def read(game, x, y):
        looks.append([x, y])
        glyph = game.frame.cell(x, y)
        return farlook.Glance(
            True,
            glyph,
            {"$": "3 gold pieces", ".": "floor of a room"}.get(glyph, "unknown"),
        )

    def send(before, ch):
        keys.append(ch)
        if ch[-1] not in DELTAS or len(keys) > 3:
            raise timing.Attempt
        dx, dy = DELTAS[ch[-1]]
        if interrupted:
            t.tiles[29, 12] = "x"
        return walk.screen(
            (before.x + dx, before.y + dy), turn=1 + len(keys), tiles=t.tiles, pets=[]
        )

    def say(text):
        try:
            t.say(text)
        except timing.Attempt:
            pass

    g.tty.send = send
    with patch("farlook.inspect_cell", read):
        then = perf_counter()
        say(row["text"])
        ms = (perf_counter() - then) * 1000
        calls = g.clock.calls
        early = bool(keys or looks)
        pending = g.pending or {}
        actual = pending.get("type", "none")
        if actual == "route_walk":
            plan = pending["plan"]
            dest = next((c for c in VECTORS if point(c) == plan.goal), "?")
            actual = f"{dest}:{pending['intent']['limit']}"
            if not early:
                say("确定")
    expected = []
    positions = []
    end = (10, 9)
    if row["target"] != "none":
        label, limit = row["target"].split(":")
        for i in range(1, min(1 if interrupted else 3, int(limit)) + 1):
            end = point(label, i)
            positions.append(list(end))
            expected.append(("m" if i == 3 else "") + DIRECTIONS[VECTORS[label]])
    ok = (
        not early
        and actual == row["target"]
        and not g.pending
        and keys == expected
        and looks == positions
        and (g.frame.x, g.frame.y) == end
    )
    return dict(
        actual=actual, early=early, calls=calls, keys=keys, looks=looks, correct=ok
    ), ms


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
        with patch("adventure.Clock", Meter), patch.object(timing, "run", run):
            for mode in MODES:
                data = {
                    k: timing.measure(v, mode, adviser, args.repeats)
                    for k, v in tests.items()
                }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {k: g["stats"] for k, g in data.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
