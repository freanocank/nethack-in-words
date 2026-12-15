"""Replay each new group with the version that first evaluated it."""

from experiments.round17.snapshots import INPUTS as PREVIOUS
from experiments.round37.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

INPUTS = (
    *PREVIOUS,
    *(
        f"round37/model/{f}"
        for f in (
            "train.jsonl",
            "dev.jsonl",
            "light.json",
            "char_cues.json",
            "char.json",
            "frozen.safetensors",
            "tuned.safetensors",
        )
    ),
)
FIRST = dict(talk="9cfe547", contrast="9cfe547", live="dcfac17")

if __name__ == "__main__":
    Trials("round37", FIRST, MODES, INPUTS, SIZES).main()
