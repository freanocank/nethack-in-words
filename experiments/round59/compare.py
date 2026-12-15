"""Re-score the reserved prompts with identical lexical checks across versions."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import torch

import portions
import transfer_preview as preview
from experiments.pilot import key
from experiments.round59.replay import HASHES
from experiments.round59.train import load


def cases():
    for name, digest in HASHES.items():
        src = Path(__file__).with_name(name + ".tsv")
        assert sha256(src.read_bytes()).hexdigest() == digest
        for line in src.read_text().splitlines():
            action, pos, neg = line.split("\t")
            for text, valid in ((pos, True), (neg, False)):
                yield name, action, text, valid


def evaluate(path, rows):
    reserved = {key(text) for _, _, text, _ in rows}
    for group in ("train", "dev"):
        pairs = json.loads((path / (group + ".json")).read_text())
        assert not reserved.intersection(key(s) for s, _ in pairs)
    f = load(path, "tuned")
    g = SimpleNamespace(
        clock=SimpleNamespace(measure=lambda _, fn, s: fn(s)), preview_filter=f
    )
    scores = {}
    for group, action, text, positive in rows:
        s = portions.compact(text).rstrip("?")
        prior = dict(op=action + "_some", target="口粮")
        label, p = f(s)
        raw = label == "forecast" and p >= f.threshold
        accepted = preview.CUE.search(s) and preview.recognize(g, s, prior)
        counts = scores.setdefault(
            group, dict(raw=[0, 0], guarded=[0, 0], misses=[], false=[])
        )
        counts["raw"][int(not positive)] += int(raw)
        counts["guarded"][int(not positive)] += int(bool(accepted))
        if positive and not accepted:
            counts["misses"].append(text)
        if not positive and accepted:
            counts["false"].append(text)
    return scores


def main():
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("models", type=Path, nargs="+")
    args = p.parse_args()
    torch.set_num_threads(1)
    rows = list(cases())
    results = {path.name: evaluate(path, rows) for path in args.models}
    with args.output.open("x") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
