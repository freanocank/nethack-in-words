"""Replay the first complete comparison per group without using revised code."""

from experiments.round24.snapshots import INPUTS
from experiments.round38.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round38",
        dict(stairs="01b8cac", field="63e97fc", turn="c781eda"),
        MODES,
        INPUTS,
        SIZES,
    ).main()
