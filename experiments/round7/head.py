"""Classify the relationship of a reply to a public action type. No game state or keys."""

import torch
from safetensors import safe_open
from torch import nn

from experiments.round5.data import LEGACY, digest
from experiments.round7.corpus import CLASSES, CONTEXTS, OUT, prompt

WEIGHTS = OUT / "reply.safetensors"


def metadata():
    return {"labels": " ".join(CLASSES), "base": digest(LEGACY), "input": " ".join(CONTEXTS.values())}


def classifier(width):
    return nn.Sequential(nn.LayerNorm(width), nn.Dropout(0.15), nn.Linear(width, len(CLASSES)))


def embed(encoder, texts):
    hidden, mask, *_ = encoder.encode(texts)
    return encoder.features(hidden, mask)[0]


def build(encoder, path=WEIGHTS):
    head = classifier(encoder.bottom.config.hidden_size)
    with safe_open(path, framework="pt", device="cpu") as f:
        if f.metadata() != metadata():
            raise ValueError("Wrong reply checkpoint")
        head.load_state_dict({k: f.get_tensor(k) for k in f.keys()})
    head.eval()

    @torch.inference_mode()
    def predict(op, text):
        if op not in CONTEXTS or not text.isprintable() or len(text) > 80:
            return "stop", 1.0
        x = embed(encoder, [prompt(op, text)])
        probability, idx = head(x)[0].softmax(0).max(0)
        return CLASSES[int(idx)], float(probability)

    return predict
