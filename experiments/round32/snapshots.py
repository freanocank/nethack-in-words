"""Check both introductions using the original game client at each revision."""

from experiments.round24.snapshots import INPUTS
from experiments.round32.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

if __name__ == "__main__":
    Trials(
        "round32", dict(watch="6865e84", sentry="8af37a5"), MODES[:4], INPUTS, SIZES
    ).main()
