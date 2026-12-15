"""Check both introductions using the original game client at each revision."""

from experiments.round24.snapshots import INPUTS
from experiments.round33.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round33", dict(rest="80a8642", limits="7a63134"), MODES, INPUTS, SIZES
    ).main()
