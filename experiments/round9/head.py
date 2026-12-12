"""A local proposal classifier for standalone requests. No inventory, keys or game I/O."""

import torch
from safetensors import safe_open
from torch import nn

from experiments.round5.data import LEGACY, digest
from experiments.round9.corpus import CLASSES, OUT

WEIGHTS = OUT / "keep.safetensors"


def metadata():
    return {"labels": " ".join(CLASSES), "base": digest(LEGACY), "features": "pooled+tail-v1"}


def classifier(width):
    return nn.Sequential(nn.LayerNorm(width * 2), nn.Dropout(0.15), nn.Linear(width * 2, len(CLASSES)))


def embed(encoder, texts):
    # Many requests mention both places. Retain positional evidence from
    # the latter half of each sequence using a single encoder pass.
    hidden, mask, *_ = encoder.encode(texts)
    pooled, states = encoder.features(hidden, mask)
    h = states[..., -pooled.size(1) :]
    tail = mask & (torch.arange(mask.size(1)) >= mask.sum(1, keepdim=True) // 2)
    late = (h * tail.unsqueeze(-1)).sum(1) / tail.sum(1, keepdim=True)
    return torch.cat((pooled, late), dim=1)


def load(encoder, path=WEIGHTS):
    layer = classifier(encoder.bottom.config.hidden_size)
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1:
            raise ValueError("Incompatible keep classifier checkpoint")
        layer.load_state_dict({k: f.get_tensor(k) for k in f.keys()})
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not isinstance(text, str) or not text.strip() or not text.isprintable() or len(text) > 80:
            return "stop", 1.0
        score, index = layer(embed(encoder, [text]))[0].softmax(0).max(0)
        return CLASSES[int(index)], float(score)

    # Raw scores are available for comparisons. The caller must still apply
    # this cutoff and independently check the source, destination and amount.
    predict.threshold = threshold
    return predict
