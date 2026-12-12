"""Verify the first one-step predictions from each archived client version."""

from experiments.round15.evaluate import MODES
from experiments.verify_trials import Trials

FIRST = {
    "field": "7baa98e",
    "blind": "095e396",
    "transfer": "a1cacdc",
    "caution": "c4a6fdc",
}
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round15/model/char.json",
    "round15/model/light.json",
    "round15/model/step.safetensors",
    "round15/model/train.jsonl",
    "round15/model/dev.jsonl",
)


if __name__ == "__main__":
    Trials("round15", FIRST, MODES, INPUTS, dict.fromkeys(FIRST, 120)).main()
