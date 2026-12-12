"""Verify floor list reuse against the first archived run."""

from experiments.round17.snapshots import INPUTS
from experiments.round18.evaluate import MODES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round18",
        {"flow": "191f0c6"},
        MODES,
        (*INPUTS, "round16/model/train.jsonl", "round16/model/dev.jsonl"),
        {"flow": 100},
    ).main()
