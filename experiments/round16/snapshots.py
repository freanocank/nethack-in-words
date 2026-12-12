"""Replay each set using the first version that saw it."""

from experiments.round16.evaluate import MODES
from experiments.verify_trials import Trials

FIRST = dict(
    caution="dacc1d6",
    field="8013755",
    counts="8013755",
    transfer="2ef73e3",
    pile="2bc287a",
)
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round15/model/light.json",
    "round16/model/char.json",
    "round16/model/light.json",
    "round16/model/pickup.safetensors",
    "round16/model/train.jsonl",
    "round16/model/dev.jsonl",
)

if __name__ == "__main__":
    Trials(
        "round16",
        FIRST,
        MODES,
        INPUTS,
        {k: 100 if k == "caution" else 120 for k in FIRST},
    ).main()
