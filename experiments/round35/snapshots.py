"""Check both introductions using the original game client at each revision."""

from experiments.round24.snapshots import INPUTS
from experiments.round35.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round35", dict(trail="8a378cd", bends="9f17b70"), MODES, INPUTS, SIZES
    ).main()
