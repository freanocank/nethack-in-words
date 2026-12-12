"""Verify each route suite against the code and cases from its first evaluation."""

from experiments.verify_trials import Trials

FIRST = {
    "field": "1d0f48a",
    "blind": "485a57b",
    "unsupported": "4fb9c2a",
    "transfer": "7c6f1af",
    "open": "dc38d08",
    "final": "33133d0",
}
OUTPUTS = ("round13", "strict", "wide", "model", "recover", "offline", "classifier")
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round14/model/train.jsonl",
    "round14/model/dev.jsonl",
)


if __name__ == "__main__":
    sizes = {k: 100 if k in ("unsupported", "open") else 150 for k in FIRST}
    Trials("round14", FIRST, OUTPUTS, INPUTS, sizes).main()
