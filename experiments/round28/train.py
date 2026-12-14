"""CPU-only fitting. The caller never needs torch for runtime inference."""

import hashlib
import json
from collections import Counter

import torch
from torch.nn import functional as F

import howto
from experiments.round28 import data, model


def matrix(rows, vocab, cues):
    indices = [
        (i, vocab[g])
        for i, (t, _) in enumerate(rows)
        for g in model.features(t, cues)
        if g in vocab
    ]
    return torch.sparse_coo_tensor(
        torch.tensor(indices).T,
        torch.ones(len(indices)),
        (len(rows), len(vocab)),
        check_invariants=True,
    ).coalesce()


def calibrate(x, bias, w, gold, proposed):
    # Calibrate on the integer export. Each wrong card costs 25 correct ones.
    logits = x @ w + bias
    scope = logits[:, -1].sigmoid()
    prob, pred = logits[:, :-1].softmax(-1).max(1)
    best = None
    for s in (0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.995):
        for t in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
            for v in (0.97, 0.99, 0.999, 1.0):
                if v < t:
                    continue
                accept = (scope >= s) & (
                    ((pred == proposed) & (prob >= t))
                    | ((proposed < 0) & (prob >= v) & (v < 1))
                )
                hits = int(((gold == pred) & accept).sum())
                wrong = int(((gold != pred) & accept).sum())
                rank = (hits - 25 * wrong, -wrong, s, t, v)
                if best is None or rank > best[0]:
                    best = (
                        rank,
                        dict(scope=s, topic=t, novel=v),
                        dict(hits=hits, wrong=wrong),
                    )
    return best


def train(out, cues=True, *, splits=data.splits, min_count=3):
    torch.set_num_threads(1)
    train, dev = ([r for r in rows if howto.live_candidate(r[0])] for rows in splits())
    labels = model.LABELS

    def code(label):
        return labels.index(label) if label in labels else -1

    y, yd = (torch.tensor([code(label) for _, label in rows]) for rows in (train, dev))
    proposed = torch.tensor([code(howto.rules(t)[0]) for t, _ in dev])
    counts = Counter(g for t, _ in train for g in model.features(t, cues))
    vocab = {
        g: i
        for i, g in enumerate(sorted(g for g, c in counts.items() if c >= min_count))
    }
    x, xd = matrix(train, vocab, cues), matrix(dev, vocab, cues)
    factor = torch.tensor([6.0 if g.startswith("hint") else 1.0 for g in vocab])[
        :, None
    ]
    weight = torch.zeros((len(vocab), len(labels) + 1), requires_grad=True)
    bias = torch.zeros(len(labels) + 1, requires_grad=True)
    opt = torch.optim.AdamW([weight, bias], lr=0.055, weight_decay=0.03)
    active = y >= 0
    best = None
    for epoch in range(1, 81):
        opt.zero_grad()
        logits = x @ (weight * factor) + bias
        loss = F.cross_entropy(
            logits[active, :-1], y[active]
        ) + F.binary_cross_entropy_with_logits(logits[:, -1], active.float())
        loss.backward()
        opt.step()
        if epoch % 10:
            continue
        with torch.no_grad():
            scale = (weight * factor).abs().max().item() / 127
            qw = (weight * factor / scale).round()
            rank, cuts, stats = calibrate(xd, bias, qw * scale, yd, proposed)
            if best is None or rank > best:
                best = rank
                doc = dict(
                    version=model.VERSION,
                    cues=cues,
                    labels=labels,
                    bias=bias.tolist(),
                    scale=scale,
                    cutoffs=cuts,
                    weights=dict(zip(vocab, qw.int().tolist(), strict=True)),
                )
                report = dict(
                    train=len(train),
                    dev=len(dev),
                    dev_positive=int((yd >= 0).sum()),
                    epoch=epoch,
                    cutoffs=cuts,
                    features=len(vocab),
                    **stats,
                )
    out.mkdir(parents=True, exist_ok=False)
    path = out / model.WEIGHTS.name
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    exported = model.load(path)
    hits = wrong = 0
    for text, gold in dev:
        label, _ = exported(text)
        if label != "none":
            hits += label == gold
            wrong += label != gold
    if (hits, wrong) != (report["hits"], report["wrong"]):
        raise ValueError("Dev predictions changed after export")
    report.update(
        bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plain", action="store_true")
    plain = parser.parse_args().plain
    train(model.OUT.parent / "plain" if plain else model.OUT, not plain)
