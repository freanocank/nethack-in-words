"""Each comparison has its original modes, scripts and frozen weights."""

import argparse
import json
from pathlib import Path

from experiments.round16.snapshots import INPUTS
from experiments.round40.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

HERE = Path(__file__).resolve().parent
FIRST = {
    "collect": ("93bc126", 8),
    "field": ("d55bc48", 11),
    "holdout": ("e6bfcde", 15),
    "stress": ("e9b53c8", 17),
    "client": ("d3094a1", 19),
}
FILES = (
    *INPUTS[:4],
    *INPUTS[5:8],
    *(
        f"round40/model/{name}"
        for name in ("char.json", "char_cues.json", "fetch.safetensors")
    ),
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", action="store_true")
    args = p.parse_args()
    path = HERE / "first.json"
    if args.record and path.exists():
        p.error("Already archived")
    report = {} if args.record else json.loads(path.read_bytes())
    for name, (commit, n) in FIRST.items():
        trial = Trials("round40", {name: commit}, MODES[:n], FILES, SIZES)
        if args.record:
            report[name] = trial.evidence()["first"][name]
        trial.verify({"first": {name: report[name]}})
    if args.record:
        with path.open("x") as f:
            f.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
