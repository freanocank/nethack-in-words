"""Evaluate fixed checkpoints without adjusting parameters or thresholds."""

import argparse
import hashlib
import json
import math
import platform
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter

import torch

from .model import BASE, ITEM, OUT, VIEWS, load_model


def report(rows, pred, ms):
    def rejected(r):
        return r[pred]["op"] == "unknown"

    def exact(r):
        return r[pred] == r["label"]

    unknown = [r for r in rows if r["label"]["op"] == "unknown"]
    valid = [r for r in rows if r["label"]["op"] != "unknown"]
    items = [r for r in valid if r["label"]["op"] in ITEM]
    times = sorted(r[ms] for r in rows)
    return {
        "rows": len(rows),
        "exact": sum(map(exact, rows)),
        "op_correct": sum(r[pred]["op"] == r["label"]["op"] for r in rows),
        "valid": len(valid),
        "valid_exact": sum(map(exact, valid)),
        "valid_rejected": sum(map(rejected, valid)),
        "valid_wrong_proposal": sum(not rejected(r) and not exact(r) for r in valid),
        "items": len(items),
        "items_exact": sum(map(exact, items)),
        "unknown": len(unknown),
        "unknown_rejected": sum(map(rejected, unknown)),
        "unknown_non_view": sum(not rejected(r) and r[pred]["op"] not in VIEWS for r in unknown),
        "latency_ms_p50": round(median(times), 3),
        "latency_ms_p95": times[math.ceil(len(times) * 0.95) - 1],
    }


def run(name, base, out, samples):
    weights = out / f"{name}.safetensors"
    model = load_model(weights, base)
    for _ in range(5):
        model.predict("看一下身上的装备")
        model.predict("把帽子摘下来")
    rows = []
    for sample in samples:
        text = sample["text"]
        t = perf_counter()
        pred = model.predict(text, guarded=False)
        dt = perf_counter() - t
        t = perf_counter()
        guarded = model.predict(text)
        gdt = perf_counter() - t
        rows.append(
            {
                "text": text,
                "label": sample["label"],
                "prediction": pred,
                "ms": round(dt * 1000, 4),
                "guarded": guarded,
                "guarded_ms": round(gdt * 1000, 4),
            }
        )
    with (out / f"{name}.predictions.jsonl").open("w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {
        "sha256_weights": hashlib.sha256(weights.read_bytes()).hexdigest(),
        "prediction": report(rows, "prediction", "ms"),
        "guarded": report(rows, "guarded", "guarded_ms"),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", type=Path, default=BASE)
    p.add_argument("--test", type=Path, default=Path(".local/pilot/test.jsonl"))
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    torch.set_num_threads(1)
    samples = [json.loads(line) for line in args.test.read_text().splitlines()]
    metrics = {
        "python": platform.python_version(),
        "versions": {p: version(p) for p in ("torch", "transformers", "safetensors", "tokenizers")},
        "threads": torch.get_num_threads(),
        "sha256_test": hashlib.sha256(args.test.read_bytes()).hexdigest(),
        "sha256_model_py": hashlib.sha256(
            Path(__file__).with_name("model.py").read_bytes()
        ).hexdigest(),
        **{name: run(name, args.base, args.out, samples) for name in ("frozen", "tuned")},
    }
    text = json.dumps(metrics, indent=2)
    (args.out / "metrics.json").write_text(text + "\n")
    print(text)
