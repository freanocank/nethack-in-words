"""Reproducible CPU experiment. The holdout is never read during training."""

import argparse
import hashlib
import json
import random
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from .model import BASE, ITEM, OPS, OUT, Mini

SEED = 1205
BATCH = 32
EPOCHS = 8


def make_targets(rows, keep, offsets, *, ops=OPS, items=ITEM):
    intent = torch.tensor([ops.index(row["label"]["op"]) for row in rows])
    spans = torch.full((len(rows), 2), -100)
    for i, row in enumerate(rows):
        if row["label"]["op"] not in items:
            continue
        item = row["label"]["target"]
        a = row["text"].index(item)
        b = a + len(item)
        start = (keep[i] & (offsets[i, :, 0] == a)).nonzero().flatten()
        end = (keep[i] & (offsets[i, :, 1] == b)).nonzero().flatten()
        # Do not teach partial tokens or offset approximations.
        if start.numel() and end.numel():
            spans[i, 0], spans[i, 1] = start[0], end[-1]
    return intent, spans


def run(train, base, out, tuned):
    started = perf_counter()
    name = "tuned" if tuned else "frozen"
    torch.manual_seed(SEED)
    rng = random.Random(SEED)
    model = Mini(base)
    model.bottom.eval()
    model.top.requires_grad_(tuned).train(tuned)
    rows = [json.loads(line) for line in train.read_text().splitlines()]
    rows.sort(key=lambda r: len(r["text"]))
    batches = []
    for i in range(0, len(rows), BATCH):
        part = rows[i : i + BATCH]
        h, mask, keep, offsets = model.encode([r["text"] for r in part])
        intent, spans = make_targets(part, keep, offsets)
        # Keep only live tokens for span detection. For the frozen variant,
        # BERT's last two layers also remain in evaluation mode.
        batches.append((h, mask, keep, intent, spans))
    groups = [
        {"params": model.intent.parameters(), "lr": 0.002},
        {"params": model.span.parameters(), "lr": 0.002},
    ]
    if tuned:
        groups.append({"params": model.top.parameters(), "lr": 5e-5})
    optimizer = torch.optim.AdamW(groups)
    losses = []
    for epoch in range(EPOCHS):
        rng.shuffle(batches)
        total = 0.0
        for h, mask, keep, intent, spans in batches:
            optimizer.zero_grad(set_to_none=True)
            ops, scores = model(h, mask, keep)
            loss = F.cross_entropy(ops, intent)
            if (spans != -100).any():
                loss = loss + F.cross_entropy(scores, spans)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            total += float(loss.detach())
        losses.append(round(total / len(batches), 5))
        print(name, "epoch", epoch + 1, losses[-1], round(perf_counter() - started, 2), flush=True)
    path = out / (name + ".safetensors")
    save_file({k: t for k, t in model.state_dict().items() if not k.startswith("bottom.")}, path)
    info = {
        "name": name,
        "rows": len(rows),
        "epochs": EPOCHS,
        "batch": BATCH,
        "seed": SEED,
        "parameters": sum(p.numel() for p in model.parameters()),
        "trainable": sum(p.numel() for p in model.parameters() if p.requires_grad),
        "supervised_items": sum(int((b[-1][:, 0] >= 0).sum()) for b in batches),
        "total_items": sum(row["label"]["op"] in ITEM for row in rows),
        "seconds": round(perf_counter() - started, 3),
        "loss": losses,
        "sha256_train": hashlib.sha256(train.read_bytes()).hexdigest(),
        "sha256_weights": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    (out / (name + ".json")).write_text(json.dumps(info, indent=2) + "\n")
    print(info, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", type=Path, default=BASE)
    p.add_argument("--train", type=Path, default=Path(".local/pilot/train.jsonl"))
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    for version in (False, True):
        run(args.train, args.base, args.out, version)
