"""Replay the recorded comparisons at the exact versions that introduced each set."""

import argparse
import json

from experiments.round24.snapshots import INPUTS
from experiments.round28.evaluate import HERE, MODES, SIZES
from experiments.verify_trials import Trials

FIRST = {
    "lost": ("dfbd817", 8),
    "tickets": ("36ea5d5", 10),
    "short": ("b27ac48", 12),
    "returning": ("3a58496", 12),
}
WEIGHTS = (
    *INPUTS,
    "round27/model/contrast.json",
    "round28/model/dual.json",
    "round28/plain/dual.json",
)


def verify(record=False):
    output = HERE / "first.json"
    reports = {} if record else json.loads(output.read_text())
    for group, (revision, size) in FIRST.items():
        trial = Trials("round28", {group: revision}, MODES[:size], WEIGHTS, SIZES)
        if record:
            reports[group] = trial.evidence()
        trial.verify(reports[group])
    if record:
        with output.open("x") as stream:
            stream.write(json.dumps(reports, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    verify(parser.parse_args().record)
