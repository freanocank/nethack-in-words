"""Deterministic training on synthetic replies. No access to private play sessions."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round7.corpus import CLASSES, OUT, SEED, prepare, prompt
from experiments.round7.head import classifier, embed, metadata


@torch.no_grad()
def encode(encoder, rows):
    rows = sorted(rows, key=lambda r: len(r["text"]))
    texts = [prompt(r["prior"], r["text"]) for r in rows]
    x = torch.cat([embed(encoder, texts[i : i + 32]) for i in range(0, len(rows), 32)])
    y = torch.tensor([CLASSES.index(r["kind"]) for r in rows])
    return x, y


def train(out):
    train_rows, dev_rows = prepare(out)
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    t = perf_counter()
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    head = classifier(encoder.bottom.config.hidden_size)
    x, y = encode(encoder, train_rows)
    xd, yd = encode(encoder, dev_rows)
    optim = torch.optim.AdamW(head.parameters(), lr=0.003)
    losses = []
    for epoch in range(20):
        head.train()
        total = 0.0
        for idx in torch.randperm(len(x)).split(64):
            optim.zero_grad(set_to_none=True)
            loss = F.cross_entropy(head(x[idx]), y[idx])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1.0)
            optim.step()
            total += float(loss.detach()) * len(idx)
        losses.append(round(total / len(y), 5))
    head.eval()
    with torch.no_grad():
        probs, guess = head(xd).softmax(1).max(1)
    dev = {}
    for threshold in (0.0, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
        pred = guess.masked_fill(probs < threshold, 0)
        dev[str(threshold)] = dict(
            correct=int((pred == yd).sum()),
            false_accept=int(((pred > 0) & (yd == 0)).sum()),
            wrong=int(((pred > 0) & (yd != pred)).sum()),
            miss=int(((pred == 0) & (yd != 0)).sum()),
        )
    path = out / "reply.safetensors"
    save_file(head.state_dict(), path, metadata=metadata())
    report = dict(
        seed=SEED,
        seconds=round(perf_counter() - t, 3),
        parameters=sum(p.numel() for p in head.parameters()),
        bytes=path.stat().st_size,
        train=len(y),
        dev=len(yd),
        losses=losses,
        dev_grid=dev,
        sha256={f: digest(out / f) for f in ("train.jsonl", "dev.jsonl", path.name)},
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=OUT)
    train(p.parse_args().out)
