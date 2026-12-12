"""Optional predictors are loaded lazily and never receive any game state."""

import re
from pathlib import Path

import actions
import local_ai

RUN = Path(__file__).resolve().parent / ".local"
NAMES = {
    "qwen": local_ai.MODEL_NAME,
    "mini": "MiniLM · 118M",
    "mini2": "MiniLM · 118M · 第二轮",
    "lora": "Qwen2.5 · 0.5B LoRA",
}


def build(name, *, checkpoint=None):
    if name == "qwen":
        return local_ai.build_parser()
    if name in ("mini", "mini2"):
        import torch

        from experiments.encoder.model import load_predictor

        torch.set_num_threads(1)
        weights = (
            "round2/candidate/fluent/frozen.safetensors"
            if name == "mini2"
            else "encoder/frozen.safetensors"
        )
        predictor = load_predictor(checkpoint or RUN / weights, guarded=True)
    elif name == "lora":
        from experiments.lora.pilot import build_parser

        predictor = build_parser(adapter=RUN / "lora/adapter.safetensors")
    else:
        raise ValueError("Unknown model")

    def suggest(text):
        if not actions.is_utterance(text) or local_ai.RISK.search(text) or local_ai.LIMIT.search(text):
            return {"op": "unknown"}
        candidate = actions.normalize(predictor(text))
        target = candidate.get("target")
        if target is not None and (target not in text or re.fullmatch("[A-Za-z]", target)):
            return {"op": "unknown"}
        return candidate

    # Warm up separately from the first in-game request.
    suggest("看看背包")
    return suggest
