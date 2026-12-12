"""Train 36 actions and a rejection class on local synthetic examples only."""

import argparse
import json
import random
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.encoder.train import make_targets
from experiments.round5.data import LEGACY, OUT, digest, prepare
from experiments.round5.head import ITEMS, OPS, Head, metadata

SEED = 1205
EPOCHS = 12


@torch.no_grad()
def encode(encoder, rows):
    examples = sorted(rows, key=lambda r: len(r["text"]))
    for start in range(0, len(examples), 32):
        part = examples[start : start + 32]
        hidden, mask, keep, offsets = encoder.encode([r["text"] for r in part])
        labels = make_targets(part, keep, offsets, ops=OPS, items=ITEMS)
        yield (*encoder.features(hidden, mask), keep, *labels)


def train(out=OUT):
    rows = prepare(out)
    started = perf_counter()
    rng = random.Random(SEED)
    rng.shuffle(rows)
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    head = Head(encoder.bottom.config.hidden_size)
    batches = list(encode(encoder, rows))
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.002)
    losses = []
    for epoch in range(EPOCHS):
        rng.shuffle(batches)
        total = 0
        for pool, tokens, keep, intent, spans in batches:
            optimizer.zero_grad(set_to_none=True)
            logits, scores = head(pool, tokens, keep)
            loss = F.cross_entropy(logits, intent)
            if (spans != -100).any():
                loss = loss + F.cross_entropy(scores, spans)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1.0)
            optimizer.step()
            total += float(loss.detach())
        losses.append(round(total / len(batches), 5))
        print(epoch + 1, losses[-1], flush=True)
    path = out / "wide.safetensors"
    save_file(head.state_dict(), path, metadata=metadata())
    report = dict(
        seed=SEED,
        epochs=EPOCHS,
        losses=losses,
        rows=len(rows),
        total_items=sum(r["label"]["op"] in ITEMS for r in rows),
        supervised_items=sum(int((b[-1][:, 0] >= 0).sum()) for b in batches),
        trainable=sum(p.numel() for p in head.parameters()),
        seconds=round(perf_counter() - started, 3),
        train_sha256=digest(out / "train.jsonl"),
        weights_sha256=digest(path),
        bytes=path.stat().st_size,
    )
    (out / "wide.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    train(args.out)
