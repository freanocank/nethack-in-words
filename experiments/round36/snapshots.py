"""Replay edits at the version that first scored each frozen set."""

from experiments.round17.snapshots import INPUTS
from experiments.round36.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(
    revise="98d8eab", stretch="c89fd49", shorten="15223f2", assessment="4922f9a"
)

if __name__ == "__main__":
    Trials("round36", FIRST, MODES, INPUTS, SIZES).main()
