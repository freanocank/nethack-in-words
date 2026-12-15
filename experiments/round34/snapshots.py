"""Recheck ordered first runs from the revisions that first saw each suite."""

from experiments.round24.snapshots import INPUTS as BASE
from experiments.round34.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(breath="e187e3f", pause="f8e28e7", still="7b7f763")
INPUTS = (
    *BASE,
    *(
        f"round34/model/{name}"
        for name in (
            "char.json",
            "char_cues.json",
            "light.json",
            "rest.safetensors",
            "train.jsonl",
            "dev.jsonl",
        )
    ),
)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    record = parser.parse_args().record
    path = Trials("round34", FIRST, MODES, INPUTS, SIZES).report
    results = {"first": {}} if record else json.loads(path.read_text())
    for group, revision in FIRST.items():
        modes = MODES if group != "breath" else MODES[:7]
        trial = Trials("round34", {group: revision}, modes, INPUTS, SIZES)
        if record:
            results["first"].update(trial.evidence()["first"])
        trial.verify({"first": {group: results["first"][group]}})
    if record:
        with path.open("x") as output:
            json.dump(results, output, indent=2)
            output.write("\n")
