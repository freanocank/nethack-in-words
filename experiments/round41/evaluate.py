"""Run the two-turn choice through both the walk and pickup confirmations."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from adventure import Adviser
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round33 import evaluate as timing
from experiments.round39.evaluate import start
from experiments.round40 import evaluate as previous

HERE = Path(__file__).resolve().parent
HASHES = {
    "replies": "b1ffaa7a98c99c24891c5e945e66965813ebf8a0b133bdb7a7a53b379458bf71",
    "piles": "a329f9bdb5549848c40c2a539a51ecbf9a069226a62d8a54880cabea1b1b3246",
}
SIZES = {"piles": 48, "replies": 24}
MODES = ("previous", "previous_off", "current", "current_off")


def suites():
    with patch.multiple(previous, HERE=HERE, HASHES=HASHES, SIZES=SIZES):
        groups = previous.suites()
    seen = {
        key(line.split("\t")[-1])
        for p in previous.HERE.glob("*.tsv")
        for line in p.read_text().splitlines()
    }
    for rows in groups.values():
        for row in rows:
            if key(row["text"]) in seen:
                raise ValueError(row)
    return groups


def run(row, mode, adviser):
    def prompt(layout):
        t = start(layout)
        g = t.game
        g.collect_gold = True
        g.gold_choice = mode.startswith("current")
        g.adviser = None if mode.endswith("_off") else adviser
        t.say("去捡两枚金币")
        if g.steps or g.walk_plan or len(g.locate_info["cells"]) != len(layout):
            raise AssertionError("Invalid setup")
        if g.gold_choice:
            if g.pending["type"] != "gold_choice" or len(g.pending["choices"]) != len(
                layout
            ):
                raise AssertionError("Missing choice list")
        elif g.pending:
            raise AssertionError("Unexpected offer")
        return t

    client = "live_off" if mode.endswith("_off") else "live"
    with patch.object(previous, "start", prompt):
        return previous.run(row, client, adviser, {})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14", collect_gold=True)
    try:
        adviser.loader.result()
        if not adviser.has_fetch():
            raise RuntimeError("Missing fetch weights")
        with patch("adventure.Clock", Meter), patch.object(timing, "run", run):
            for mode in MODES:
                data = {
                    name: timing.measure(rows, mode, adviser, args.repeats)
                    for name, rows in tests.items()
                }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {name: v["stats"] for name, v in data.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
