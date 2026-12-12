"""Replay joint role predictions from their first archived versions."""

from experiments.round17.snapshots import INPUTS as PREVIOUS
from experiments.round19.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(
    field="a1e2e63",
    extra="a1e2e63",
    carrot="5bfe6f1",
    pressure="e44ce41",
    final="68c91f4",
)
INPUTS = (
    *PREVIOUS,
    "round19/model/train.jsonl",
    "round19/model/dev.jsonl",
    "round19/model/char.json",
    "round19/model/light.json",
    "round19/model/slots.safetensors",
)

if __name__ == "__main__":
    Trials("round19", FIRST, MODES, INPUTS, SIZES).main()
