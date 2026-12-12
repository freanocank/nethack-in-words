"""Train only the keep classifier on offline synthetic requests and calibrate on dev."""

import argparse
import json
from copy import deepcopy
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round9.corpus import CLASSES, OUT, SEED, prepare
from experiments.round9.head import WEIGHTS, classifier, embed, metadata

CUTS = (0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.97, 0.99, 1.0)


@torch.no_grad()
def encode(encoder, rows):
    rows = sorted(rows, key=lambda r: len(r["text"]))
    texts = [r["text"] for r in rows]
    features = torch.cat([embed(encoder, texts[i : i + 32]) for i in range(0, len(rows), 32)])
    labels = torch.tensor([CLASSES.index(r["kind"]) for r in rows])
    return features, labels


def calibrate(scores, predicted, labels):
    grid = {}
    for cut in (0.0, *CUTS):
        actions = predicted.masked_fill(scores < cut, 0)
        hits = int(((actions == labels) & (labels != 0)).sum())
        wrong = int(((actions != 0) & (actions != labels)).sum())
        grid[cut] = dict(
            hits=hits,
            wrong=wrong,
            false_accept=int(((actions != 0) & (labels == 0)).sum()),
            miss=int(((actions == 0) & (labels != 0)).sum()),
            benefit=hits - 5 * wrong,
        )
    return max(CUTS, key=lambda cut: (grid[cut]["benefit"], cut)), grid


def train(out=OUT):
    start = perf_counter()
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    train_rows, dev_rows = prepare(out)
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    head = classifier(encoder.bottom.config.hidden_size)
    x, y = encode(encoder, train_rows)
    xd, yd = encode(encoder, dev_rows)
    optim = torch.optim.AdamW(head.parameters(), lr=0.003)
    weights = torch.tensor([0.5, 1.0, 1.0, 1.0])
    losses = []
    best = None
    for epoch in range(1, 21):
        head.train()
        total = 0.0
        for idx in torch.randperm(len(y)).split(64):
            optim.zero_grad(set_to_none=True)
            loss = F.cross_entropy(head(x[idx]), y[idx], weight=weights)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1.0)
            optim.step()
            total += float(loss.detach()) * len(idx)
        losses.append(round(total / len(y), 5))
        with torch.no_grad():
            scores, guess = head.eval()(xd).softmax(1).max(1)
        threshold, grid = calibrate(scores, guess, yd)
        row = grid[threshold]
        rank = (row["benefit"], threshold, -epoch)
        if best is None or rank > best[0]:
            best = (rank, epoch, threshold, grid, deepcopy(head.state_dict()))
    _, selected, threshold, grid, state = best
    path = out / WEIGHTS.name
    save_file(state, path, metadata=dict(metadata(), threshold=str(threshold)))
    report = dict(
        seed=SEED,
        seconds=round(perf_counter() - start, 3),
        parameters=sum(p.numel() for p in head.parameters()),
        bytes=path.stat().st_size,
        train=len(y),
        dev=len(yd),
        losses=losses,
        selected_epoch=selected,
        threshold=threshold,
        dev_grid=grid,
        sha256={name: digest(out / name) for name in ("train.jsonl", "dev.jsonl", path.name)},
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    train(parser.parse_args().out)
