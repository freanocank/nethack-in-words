"""Replay the first seven-way comparison from each of four archived versions."""

from experiments.round22.snapshots import MODELS
from experiments.round24.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(
    voices="ea9860c",
    street="ea9860c",
    pressure="ad5e666",
    field="e408db7",
    lobby="e6c3e0f",
)
INPUTS = (
    *MODELS,
    "round24/model/char.json",
    "round24/model/light.json",
    "round24/model/door.safetensors",
)

if __name__ == "__main__":
    Trials("round24", FIRST, MODES, INPUTS, SIZES).main()
