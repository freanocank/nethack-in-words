"""Reproduce each choice trial at the commit used for its first score."""

from experiments.round40.snapshots import FILES
from experiments.round41.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round41",
        dict(piles="c5f987a", replies="836ed7b"),
        MODES,
        FILES,
        SIZES,
    ).main()
