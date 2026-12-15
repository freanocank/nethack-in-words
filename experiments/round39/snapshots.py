"""Replay the first complete comparison per group without using revised code."""

from experiments.round24.snapshots import INPUTS
from experiments.round39.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round39",
        dict(gold="c1ed509", field="62acfbd"),
        MODES,
        INPUTS,
        SIZES,
    ).main()
