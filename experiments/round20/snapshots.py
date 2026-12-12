"""Check the five first-run meal comparisons with the original clients."""

from experiments.round20.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(
    food="d7d0bb6",
    produce="cd10d57",
    last="0cfe9df",
    stress="2c3bf1a",
    monk="3b4dd7f",
)
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round15/model/light.json",
    "round17/model/light.json",
    "round19/model/light.json",
)

if __name__ == "__main__":
    Trials("round20", FIRST, MODES, INPUTS, SIZES).main()
