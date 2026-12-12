"""Replay each set using the first version that saw it."""

from experiments.round17.evaluate import MODES
from experiments.verify_trials import Trials

FIRST = dict(
    field="0bb0666",
    list="0bb0666",
    rows="4ea11e0",
    carrot="4ea11e0",
    apple="9baf56b",
    caution="9baf56b",
    spot="e9d5998",
)
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round15/model/light.json",
    "round17/model/char.json",
    "round17/model/light.json",
    "round17/model/edit.safetensors",
    "round17/model/train.jsonl",
    "round17/model/dev.jsonl",
)

if __name__ == "__main__":
    Trials(
        "round17",
        FIRST,
        MODES,
        INPUTS,
        {k: 120 for k in FIRST},
    ).main()
