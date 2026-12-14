"""Fit a 15-way topic classifier on character n-grams and frozen MiniLM."""

import json
import os
from collections import Counter

import torch
from torch.nn.functional import cross_entropy

import howto
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round15.head import ngrams
from experiments.round27 import data, head

SEED = 27003


def matrix(rows, vocab):
    indices = [
        (i, vocab[g])
        for i, (t, _) in enumerate(rows)
        for g in ngrams(t, False)
        if g in vocab
    ]
    return torch.sparse_coo_tensor(
        torch.tensor(indices).T,
        torch.ones(len(indices)),
        (len(rows), len(vocab)),
        check_invariants=True,
    ).coalesce()


@torch.no_grad()
def encode(rows, encoder):
    return torch.cat(
        [
            head.embed(encoder, [t for t, _ in rows[i : i + 32]])
            for i in range(0, len(rows), 32)
        ]
    )


def fit(name, train, dev):
    if name in ("topic", "contrast"):
        train, dev = (
            [r for r in rows if howto.candidate(r[0])] for rows in (train, dev)
        )
    torch.manual_seed(SEED)
    doc = dict(version=head.VERSION, model=name, labels=head.LABELS)
    if name != "mini":
        counts = Counter(g for text, _ in train for g in ngrams(text, False))
        vocab = {
            g: i for i, g in enumerate(sorted(k for k, n in counts.items() if n >= 2))
        }
        x, val = matrix(train, vocab), matrix(dev, vocab)
    else:
        encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
        doc["encoder"] = digest(LEGACY)
        x, val = encode(train, encoder), encode(dev, encoder)
    labels, gold = (
        torch.tensor([head.LABELS.index(label) for _, label in rows])
        for rows in (train, dev)
    )
    weight = torch.zeros((x.shape[1], len(head.LABELS)), requires_grad=True)
    bias = torch.zeros(len(head.LABELS), requires_grad=True)
    opt = torch.optim.AdamW([weight, bias], lr=0.006 if name == "mini" else 0.06)
    best = None
    for epoch in range(1, 121):
        opt.zero_grad()
        loss = cross_entropy(x @ weight + bias, labels)
        loss.backward()
        opt.step()
        if epoch % 5:
            continue
        with torch.no_grad():
            probabilities, predicted = (val @ weight + bias).softmax(-1).max(-1)
            for threshold in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999):
                accept = (predicted != 0) & (probabilities >= threshold)
                right = int(((predicted == gold) & accept).sum())
                wrong = int(((predicted != gold) & accept).sum())
                score = (right - 25 * wrong, -wrong, threshold)
                if best is None or score > best:
                    best = score
                    report = dict(
                        epoch=epoch, threshold=threshold, hits=right, wrong=wrong
                    )
                    doc.update(
                        threshold=threshold, bias=bias.tolist(), weights=weight.tolist()
                    )
    if name != "mini":
        doc["weights"] = dict(zip(vocab, doc["weights"], strict=True))
    path = head.OUT / f"{name}.json"
    path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n")
    predict = head.load(name, encoder=encoder if name == "mini" else None)
    checks = Counter()
    for t, expected in dev:
        label, p = predict(t)
        if label != "none" and p >= predict.threshold:
            checks["hits" if label == expected else "wrong"] += 1
    if any(checks[k] != report[k] for k in ("hits", "wrong")):
        raise ValueError("Export changed predictions")
    report.update(
        train=len(train), dev=len(dev), bytes=path.stat().st_size, sha256=digest(path)
    )
    return report


def main():
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    torch.set_num_threads(1)
    head.OUT.mkdir(parents=True, exist_ok=False)
    train, dev = data.splits()
    report = dict(train=len(train), dev=len(dev), seed=SEED)
    for name in ("topic", "char", "mini"):
        report[name] = fit(name, train, dev)
        print(name, report[name], flush=True)
    report["contrast"] = fit("contrast", *data.contrasts())
    (head.OUT / "run.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
