"""Replay the recorded comparisons at the exact versions that introduced each set."""

import argparse
import json

from experiments.round24.snapshots import INPUTS
from experiments.round27.evaluate import HERE, MODES, SIZES
from experiments.verify_trials import Trials

FIRST = {
    "newcomer": ("4a78846", 8),
    "chat": ("b846742", 10),
    "lounge": ("2b155b8", 12),
    "desk": ("8bbfe3c", 15),
}
WEIGHTS = (
    *INPUTS,
    *(f"round27/model/{n}.json" for n in ("char", "topic", "mini", "contrast")),
)


def verify(record=False):
    output = HERE / "first.json"
    reports = {} if record else json.loads(output.read_text())
    for group, (revision, size) in FIRST.items():
        trial = Trials("round27", {group: revision}, MODES[:size], WEIGHTS, SIZES)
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
