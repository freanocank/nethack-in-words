"""Predict a help topic or abstain. Outputs are never executable intents."""

import json
import math
from pathlib import Path

from experiments.round15.head import ngrams, valid
from experiments.round27.data import PHRASES

OUT = Path(__file__).resolve().parents[2] / ".local/round27/model"
LABELS = ("none", *PHRASES)
VERSION = "guide-topic-v1"


def load(name="char", path=None, encoder=None):
    if name not in ("char", "mini", "topic", "contrast"):
        raise ValueError(name)
    doc = json.loads((path or OUT / f"{name}.json").read_text())
    if (
        doc["version"] != VERSION
        or doc["model"] != name
        or tuple(doc["labels"]) != LABELS
        or not 0.5 <= doc["threshold"] <= 1
    ):
        raise ValueError("Incompatible guide classifier")
    weights, bias = doc["weights"], doc["bias"]
    if name != "mini":

        def logits(text):
            scores = bias.copy()
            for gram in ngrams(text, False):
                if w := weights.get(gram):
                    for j, v in enumerate(w):
                        scores[j] += v
            return scores

        if not isinstance(weights, dict):
            raise ValueError("Expected n-gram weights")
        vectors = weights.values()
    else:
        import torch

        from experiments.round5.data import LEGACY, digest

        if (
            encoder is None
            or doc["encoder"] != digest(LEGACY)
            or len(weights) != encoder.bottom.config.hidden_size
        ):
            raise ValueError("Expected matching MiniLM")
        w, b = torch.tensor(weights), torch.tensor(bias)
        vectors = weights

        @torch.inference_mode()
        def logits(text):
            return (embed(encoder, [text]) @ w + b)[0].tolist()

    if not weights or any(
        len(row) != len(LABELS) or not all(map(math.isfinite, row))
        for row in [bias, *vectors]
    ):
        raise ValueError("Invalid guide parameters")

    def predict(text):
        if not valid(text):
            return "none", 1.0
        scores = logits(text)
        top = max(range(len(scores)), key=scores.__getitem__)
        return LABELS[top], 1.0 / sum(math.exp(x - scores[top]) for x in scores)

    predict.threshold = doc["threshold"]
    predict.kind = name
    return predict


def embed(encoder, texts):
    from torch.nn.functional import layer_norm

    hidden, mask, *_ = encoder.encode(texts)
    pooled, _ = encoder.features(hidden, mask)
    return layer_norm(pooled, (pooled.shape[-1],))
