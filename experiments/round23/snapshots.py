"""Verify all three sets of first predictions in their original Git trees."""

from experiments.round22.snapshots import MODELS
from experiments.round23.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(blind="7891714", hall="a3b98f0", focus="11d895d")

if __name__ == "__main__":
    Trials("round23", FIRST, MODES, MODELS, SIZES).main()
