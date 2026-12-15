"""Recheck ordered first runs from the revisions that first saw each suite."""

from experiments.round24.snapshots import INPUTS
from experiments.round31.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(latch="d3eec6d", hinge="eede87c", porch="e256760")


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    record = parser.parse_args().record
    path = Trials("round31", FIRST, MODES, INPUTS, SIZES).report
    results = {"first": {}} if record else json.loads(path.read_text())
    for group, revision in FIRST.items():
        modes = MODES if group == "porch" else MODES[:7]
        trial = Trials("round31", {group: revision}, modes, INPUTS, SIZES)
        if record:
            results["first"].update(trial.evidence()["first"])
        trial.verify({"first": {group: results["first"][group]}})
    if record:
        with path.open("x") as output:
            json.dump(results, output, indent=2)
            output.write("\n")
