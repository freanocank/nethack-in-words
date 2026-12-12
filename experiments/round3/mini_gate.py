"""Learn when a Chinese utterance contains background followed by a single request.

Reuse the MiniLM encoder already in memory. No generation or view of the game.
"""

import hashlib
import json
import re
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import load_file, save_file
from torch import nn

from experiments.encoder.model import BASE, load_model

LOCAL = Path(__file__).resolve().parents[2] / ".local"
OUT = LOCAL / "round3"
CHECKPOINT = LOCAL / "round2/candidate/fluent/frozen.safetensors"
WEIGHTS = OUT / "mini_gate.safetensors"


@torch.no_grad()
def features(model, texts):
    """Pool each side separately so that an imperative cannot obscure the prefix."""
    boundaries = torch.tensor([re.search("[,，]", t).start() for t in texts])[:, None]
    hidden, mask, keep, offsets = model.encode(texts)
    prefix = keep & (offsets[:, :, 1] <= boundaries)
    suffix = keep & (offsets[:, :, 0] > boundaries)
    attention = (~mask[:, None, None, :]).float() * torch.finfo(hidden.dtype).min
    layers = [hidden]
    for layer in model.top:
        hidden = layer(hidden, attention_mask=attention)
    layers.append(hidden)
    values = torch.cat(layers, dim=-1)

    def pool(part):
        return (values * part.unsqueeze(-1)).sum(1) / part.sum(1, keepdim=True).clamp_min(1)

    return torch.cat([pool(prefix), pool(suffix)], dim=-1)


def head(model):
    width = model.bottom.config.hidden_size * 4
    return nn.Sequential(nn.LayerNorm(width), nn.Dropout(0.25), nn.Linear(width, 1))


def build_gate(model, path=WEIGHTS):
    scorer = head(model).eval()
    scorer.load_state_dict(load_file(str(path)))

    @torch.inference_mode()
    def score(text):
        if not isinstance(text, str) or len(text) > 160 or not text.isprintable():
            return 0.0
        parts = re.split("[,，]", text)
        if len(parts) != 2 or not all(p.strip() for p in parts):
            return 0.0
        return float(scorer(features(model, [text])).sigmoid().item())

    return score


def load_data(model, part):
    rows = [json.loads(line) for line in (OUT / f"gate_{part}.jsonl").read_text().splitlines()]
    x = torch.cat([features(model, [r["text"] for r in rows[i : i + 32]]) for i in range(0, len(rows), 32)])
    return x, torch.tensor([r["label"] for r in rows], dtype=torch.float)


def main():
    torch.set_num_threads(2)
    torch.manual_seed(183)
    start = perf_counter()
    model = load_model(CHECKPOINT, BASE)
    x, y = load_data(model, "train")
    dx, dy = load_data(model, "dev")
    scorer = head(model)
    optimizer = torch.optim.AdamW(scorer.parameters(), lr=0.002)
    for epoch in range(10):
        scorer.train()
        for ix in torch.randperm(len(y)).split(32):
            loss = nn.functional.binary_cross_entropy_with_logits(scorer(x[ix]).flatten(), y[ix])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
    save_file(scorer.state_dict(), WEIGHTS)
    with torch.no_grad():
        prob = scorer.eval()(dx).flatten().sigmoid()
    report = {
        "parameters": sum(p.numel() for p in scorer.parameters()),
        "seconds": round(perf_counter() - start, 3),
        "train": len(y),
        "dev": len(dy),
        "positive": int(dy.sum()),
        "training_hash": hashlib.sha256((OUT / "gate_train.jsonl").read_bytes()).hexdigest(),
        "weight_hash": hashlib.sha256(WEIGHTS.read_bytes()).hexdigest(),
        "thresholds": {
            threshold: {
                "tp": int(((prob >= threshold) & (dy == 1)).sum()),
                "fp": int(((prob >= threshold) & (dy == 0)).sum()),
            }
            for threshold in (0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.97, 0.99)
        },
    }
    print(report)
    (OUT / "mini_gate.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
