"""Offline binary classification with a frozen local Qwen2.5-0.5B-Instruct.

Only a background statement followed by a single request is a positive.
No text generation, game state or game input. Run with the MLX environment
from experiments/lora, plus SciPy for fitting the logistic head.
"""

import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from time import perf_counter

from experiments.pilot import key

ROOT = Path(__file__).resolve().parents[2] / ".local/round3"
OUT = ROOT / "qwen"
WEIGHTS = OUT / "gate.safetensors"
BASE = Path.home() / "Models/local/Qwen2.5-0.5B-Instruct"
BATCH = 32
DEPTH = 12
MAX_TOKENS = 128
L2 = 1.0
THRESHOLD = 0.9


def sequence(tokenizer, text):
    """Encode the comma and final delimiter separately for stable readout positions."""
    if not isinstance(text, str) or not 1 <= len(text) <= 160 or not text.isprintable() or "<|" in text:
        return None
    parts = [p.strip() for p in re.split(r"[,，]", text)]
    if len(parts) != 2 or not all(parts):
        return None
    prefix, suffix = parts
    before = tokenizer.encode(prefix, add_special_tokens=False)
    after = tokenizer.encode(suffix, add_special_tokens=False)
    comma = tokenizer.encode("，", add_special_tokens=False)
    end = tokenizer.encode("\n", add_special_tokens=False)
    ids = before + comma + after + end
    if not before or not after or len(ids) > MAX_TOKENS:
        return None
    return ids, len(before) + len(comma) - 1


def features(model, batch):
    import mlx.core as mx

    width = max(len(ids) for ids, _ in batch)
    padded = [ids + [0] * (width - len(ids)) for ids, _ in batch]
    # Qwen is causal. Right padding cannot affect either selected token.
    # The first readout can see only the prefix, the second the full request.
    h = model.model(mx.array(padded))
    rows = mx.arange(len(batch))
    prefix = h[rows, mx.array([idx for _, idx in batch])]
    full = h[rows, mx.array([len(ids) - 1 for ids, _ in batch])]
    return mx.concatenate([prefix, full], axis=-1).astype(mx.float32)


def load_base(base):
    if not (base / "model.safetensors").is_file():
        raise FileNotFoundError("Missing local Qwen2.5-0.5B-Instruct weights")
    from experiments.lora.pilot import load_intent_model

    model, tokenizer = load_intent_model(base)
    if model.args.hidden_size != 896 or len(model.layers) != 24:
        raise ValueError("Expected Qwen2.5-0.5B-Instruct")
    # In-memory only. The first 12 blocks plus Qwen's final RMSNorm
    # outperformed all 24 blocks on held-out synthetic development pairs.
    model.model.layers = model.model.layers[:DEPTH]
    return model, tokenizer


def scorer(model, tokenizer, head):
    import mlx.core as mx

    def score(text):
        row = sequence(tokenizer, text)
        if row is None:
            return 0.0
        x = (features(model, [row]) - head["mean"]) / head["scale"]
        probability = mx.sigmoid(x @ head["weight"] + head["bias"]).item()
        return probability if math.isfinite(probability) else 0.0

    return score


def build_gate(base=BASE, checkpoint=WEIGHTS):
    """Return an uncalibrated score in [0, 1]. Load and call on the same MLX worker."""
    import mlx.core as mx

    model, tokenizer = load_base(Path(base))
    head = mx.load(str(checkpoint))
    return scorer(model, tokenizer, head)


def fit(model, tokenizer, rows):
    import mlx.core as mx
    import numpy as np
    from scipy.optimize import minimize
    from scipy.special import expit

    examples = [(sequence(tokenizer, row["text"]), row["label"]) for row in rows]
    if any(label and not seq for seq, label in examples):
        raise ValueError("Invalid positive training input")
    valid = [(seq, label) for seq, label in examples if seq]
    # Bin by length so inference cost is bounded by similar-sized examples.
    valid.sort(key=lambda row: len(row[0][0]))
    tokens, labels = zip(*valid)
    chunks = [np.asarray(features(model, tokens[i : i + BATCH])) for i in range(0, len(tokens), BATCH)]
    x = np.concatenate(chunks).astype(np.float64)
    y = np.array(labels)
    mean = x.mean(0)
    scale = np.maximum(x.std(0), 1e-4)
    x = (x - mean) / scale

    def objective(params):
        w, b = params[:-1], params[-1]
        logits = x @ w + b
        loss = (np.logaddexp(0, logits) - y * logits).sum() + 0.5 * L2 * np.dot(w, w)
        error = expit(logits) - y
        return loss, np.r_[x.T @ error + L2 * w, error.sum()]

    result = minimize(objective, np.zeros(x.shape[1] + 1), jac=True, method="L-BFGS-B")
    if not result.success:
        raise RuntimeError(result.message)
    head = dict(mean=mean, scale=scale, weight=result.x[:-1], bias=result.x[-1:])
    mx.save_safetensors(str(WEIGHTS), {k: mx.array(v.astype(np.float32)) for k, v in head.items()})
    return dict(rows=len(rows), used=len(valid), trainable=len(result.x), iterations=result.nit)


def read_rows(name):
    path = ROOT / f"gate_{name}.jsonl"
    rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s]
    if {r["label"] for r in rows} != {0, 1}:
        raise ValueError("Expected both 0 and 1 in each split")
    return rows, hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    import mlx.core as mx

    train, train_hash = read_rows("train")
    dev, dev_hash = read_rows("dev")
    if {key(r["text"]) for r in train}.intersection(key(r["text"]) for r in dev):
        raise ValueError("Training and development inputs overlap")
    OUT.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    model, tokenizer = load_base(BASE)
    report = fit(model, tokenizer, train)
    report.update(
        depth=DEPTH,
        l2=L2,
        threshold=THRESHOLD,
        seconds=round(perf_counter() - start, 3),
        training_hash=train_hash,
        dev_hash=dev_hash,
        weight_hash=hashlib.sha256(WEIGHTS.read_bytes()).hexdigest(),
        peak_mb=round(mx.get_peak_memory() / 1e6),
    )
    print(report, flush=True)
    predict = scorer(model, tokenizer, mx.load(str(WEIGHTS)))
    for row in dev[:5]:
        predict(row["text"])
    predictions = []
    for row in dev:
        start = perf_counter()
        prob = predict(row["text"])
        predictions.append(dict(row, prob=prob, ms=round(1000 * (perf_counter() - start), 4)))
    times = sorted(row["ms"] for row in predictions)
    report.update(
        dev=len(dev),
        positive=sum(row["label"] for row in dev),
        median_ms=statistics.median(times),
        p95_ms=times[math.ceil(0.95 * len(times)) - 1],
        thresholds={
            t: {
                "tp": sum(r["label"] == 1 and r["prob"] >= t for r in predictions),
                "fp": sum(r["label"] == 0 and r["prob"] >= t for r in predictions),
            }
            for t in (0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.97, 0.99, 0.995, 0.999)
        },
    )
    print(report, flush=True)
    (OUT / "dev.json").write_text(
        json.dumps(dict(report, predictions=predictions), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
