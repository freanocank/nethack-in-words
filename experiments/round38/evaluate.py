"""Reuse the walk tests but start without any route or prior query."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from adventure import Adviser
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round33 import evaluate as timing
from experiments.round35 import evaluate as walk

HERE = Path(__file__).resolve().parent
HASHES = {
    "turn": "14178be8f84f1009530843d466beff564d7eea281977ca2f18b400a0058d4694",
    "field": "c07409cfe262c6a6d80db42e3e8d642de0265ecc2c07ec1d1d56e4e14d3de904",
    "stairs": "b109cc4e403dc503e60261ce07232cf0ba8352d794db1f60c5678327e23bc853",
}
SIZES = {"turn": 24, "stairs": 40, "field": 32}
MODES = ("previous", "previous_off", "current", "current_off", "disabled")


def suites():
    with patch.multiple(walk, HERE=HERE, HASHES=HASHES, SIZES=SIZES):
        groups = walk.suites()
    seen = {
        key(line.split("\t")[-1])
        for i in range(35, 38)
        for path in (HERE.parent / f"round{i}").glob("*.tsv")
        for line in path.read_text().splitlines()
    }
    for rows in groups.values():
        for row in rows:
            if key(row["text"]) in seen:
                raise ValueError(row["text"])
    return groups


def start(up, enabled=True):
    t = walk.Trial(tiles={}, pets=[])
    g = t.game
    g.watch_turns = g.walk_edits = g.spoken_walk = True
    g.stair_walk = enabled
    g.frame = g.map_frame = walk.scene(up=up)
    if g.walk_plan or g.pending:
        raise AssertionError("Expected a fresh turn")
    return t


def run(row, mode, adviser):
    with patch.object(
        walk, "preview", lambda up: start(up, mode.startswith("current"))
    ):
        return walk.run(row, mode, adviser)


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
