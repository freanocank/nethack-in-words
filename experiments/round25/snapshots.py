"""Check the first ordered key-help results in their original Git trees."""

from experiments.round24.snapshots import INPUTS
from experiments.round25.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(blind="2cb9075", desk="94e598b", field="b86a15d")

if __name__ == "__main__":
    Trials("round25", FIRST, MODES, INPUTS, SIZES).main()
