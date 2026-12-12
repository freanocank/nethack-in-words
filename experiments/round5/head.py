"""One frozen MiniLM backbone. The additional classifier stores no encoder tensors."""

import torch
from safetensors import safe_open
from torch import nn

from experiments.encoder import model
from experiments.round5.data import EXTRA, LEGACY, OBJECTS, OUT, digest

OPS = (*model.OPS, *EXTRA)
ITEMS = model.ITEM | OBJECTS
WEIGHTS = OUT / "wide.safetensors"


class Head(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.intent = nn.Sequential(nn.LayerNorm(width), nn.Dropout(0.2), nn.Linear(width, len(OPS)))
        self.span = nn.Sequential(nn.LayerNorm(2 * width), nn.Dropout(0.2), nn.Linear(2 * width, 2))

    def forward(self, pooled, tokens, keep):
        return self.intent(pooled), self.span(tokens).masked_fill(~keep.unsqueeze(-1), -1e4)


def metadata():
    return dict(ops=" ".join(OPS), checkpoint=digest(LEGACY))


def load(encoder, path=WEIGHTS):
    head = Head(encoder.bottom.config.hidden_size)
    with safe_open(path, framework="pt", device="cpu") as file:
        if file.metadata() != metadata():
            raise ValueError("Wrong label order or MiniLM checkpoint")
        head.load_state_dict({k: file.get_tensor(k) for k in file.keys()})
    return head.eval()


def unpack(text, logits, spans, offsets):
    """Return the top joint prediction with a verbatim span and copied arguments."""
    from experiments.round5.policy import arguments

    confidence, index = logits[0].softmax(0).max(0)
    op = OPS[int(index)]
    target = ""
    if op in ITEMS:
        start, end = spans[0].argmax(0).tolist()
        if start <= end:
            target = text[int(offsets[0, start, 0]) : int(offsets[0, end, 1])]
    label = arguments(text, op, target) if op in EXTRA else model.fields(text, op, target)
    return label, float(confidence)


def build(encoder, path=WEIGHTS):
    from experiments.round5.policy import allowed

    head = load(encoder, path)

    @torch.inference_mode()
    def predict(text, *, raw=False):
        hidden, mask, keep, offsets = encoder.encode([text])
        pool, tokens = encoder.features(hidden, mask)
        label, prob = unpack(text, *head(pool, tokens, keep), offsets)
        if raw:
            return label
        if label["op"] in EXTRA and prob >= 0.60:
            return label if allowed(text, label) else {"op": "unknown"}
        # Keep the original operating point for the existing actions.
        return encoder.decode(text, *encoder.classify(pool, tokens, keep), offsets)

    return predict
