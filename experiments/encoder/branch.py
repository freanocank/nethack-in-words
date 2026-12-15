"""Compare a frozen encoder to a private copy of its final two layers."""

import json
import random
from copy import deepcopy
from time import perf_counter

import torch
from safetensors.torch import load_file, save_file
from torch import nn

from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest


def head(labels):
    return nn.Sequential(
        nn.LayerNorm(384), nn.Dropout(0.15), nn.Linear(384, len(labels))
    )


def batches(enc, rows, labels):
    for i in range(0, len(rows), 48):
        texts, ys = zip(*rows[i : i + 48])
        h, mask, *_ = enc.encode(list(texts))
        yield h, mask, torch.tensor([labels.index(y) for y in ys])


def fit(out, mode, enc, train, dev, *, labels, seed, costly_from):
    tuned = mode == "tuned"
    torch.manual_seed(seed)
    rng = random.Random(seed)
    classifier = head(labels)
    enc.top.requires_grad_(tuned).train(tuned)
    groups = [dict(params=classifier.parameters(), lr=0.002)]
    if tuned:
        groups.append(dict(params=enc.top.parameters(), lr=4e-5))
    opt = torch.optim.AdamW(groups)
    params = [*classifier.parameters(), *(enc.top.parameters() if tuned else [])]
    losses = []
    t = perf_counter()
    train = train.copy()
    for epoch in range(6):
        rng.shuffle(train)
        total = 0.0
        for h, mask, y in train:
            opt.zero_grad(set_to_none=True)
            logits = classifier(enc.features(h, mask)[0])
            loss = nn.functional.cross_entropy(logits, y)
            loss.backward()
            nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            total += float(loss.detach()) * len(y)
        losses.append(round(total / sum(len(r[2]) for r in train), 5))
        print(mode, epoch + 1, losses[-1], flush=True)
    elapsed = perf_counter() - t
    classifier.eval()
    enc.eval()
    with torch.no_grad():
        logits = torch.cat([classifier(enc.features(h, m)[0]) for h, m, y in dev])
        prob, guess = logits.softmax(1).max(1)
        gold = torch.cat([y for h, m, y in dev])
    grid = []
    for threshold in (0.6, 0.75, 0.85, 0.9, 0.95, 0.98, 0.99, 0.995):
        y = guess.masked_fill(prob < threshold, 0)
        grid.append(
            dict(
                threshold=threshold,
                hits=int(((y == gold) & (gold > 0)).sum()),
                wrong=int(((y != gold) & (y > 0)).sum()),
                false_switch=int(((y != gold) & (y >= costly_from)).sum()),
            )
        )
    best = max(
        grid,
        key=lambda r: (
            r["hits"] - 30 * r["wrong"] - 70 * r["false_switch"],
            r["threshold"],
        ),
    )
    weights = classifier.state_dict()
    if tuned:
        weights.update({"top." + k: v for k, v in enc.top.state_dict().items()})
    path = out / (mode + ".safetensors")
    save_file(weights, path)
    return dict(
        params=sum(p.numel() for p in params),
        seconds=round(elapsed, 3),
        loss=losses,
        grid=grid,
        selected=best,
        bytes=path.stat().st_size,
        sha256=digest(path),
    )


def load(out, mode, labels, shared=None):
    info = json.loads((out / "training.json").read_text())
    path = out / (mode + ".safetensors")
    if info["base"] != digest(LEGACY) or digest(path) != info[mode]["sha256"]:
        raise ValueError("Incompatible MiniLM branch checkpoint")
    weights = load_file(path)
    # Only the last two transformer layers belong to this task. Keep mini14 intact.
    enc = (
        load_model(LEGACY, BASE)
        if shared is None
        else deepcopy(
            shared, {id(shared.bottom): shared.bottom, id(shared.tokens): shared.tokens}
        )
    )
    if mode == "tuned":
        enc.top.load_state_dict(
            {k[4:]: weights.pop(k) for k in list(weights) if k.startswith("top.")}
        )
    classifier = head(labels).eval()
    classifier.load_state_dict(weights)
    threshold = info[mode]["selected"]["threshold"]

    @torch.inference_mode()
    def predict(text):
        h, m, *_ = enc.encode([text])
        prob, idx = classifier(enc.features(h, m)[0])[0].softmax(0).max(0)
        return labels[int(idx)], float(prob)

    predict.threshold = threshold
    return predict
