"""Measure full client predictions and optional standalone heads without opening NetHack."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import actions
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import BASE, HASHES, LEGACY, OUT, digest, reserved, suite
from study import Clock

MODES = ("rules", "mini2", "mini5", "raw2", "raw5")


def stats(rows):
    negative = [r for r in rows if r["label"]["op"] == "unknown"]
    positive = [r for r in rows if r["label"]["op"] != "unknown"]
    targets = [r for r in positive if "target" in r["label"]]
    params = [r for r in positive if len(r["label"]) > 1]

    def hits(items):
        return sum(r["predicted"] == r["label"] for r in items)

    return {
        "n": len(rows),
        "exact": hits(rows),
        "commands": [hits(positive), len(positive)],
        "op": [sum(r["label"]["op"] == r["predicted"]["op"] for r in positive), len(positive)],
        "items": [hits(targets), len(targets)],
        "parameters": [hits(params), len(params)],
        "stop": [hits(negative), len(negative)],
        "wrong": sum(r["predicted"]["op"] != "unknown" and r["predicted"] != r["label"] for r in rows),
    }


def measure(mode, sets, repeats):
    g = Adventure.__new__(Adventure)
    g.review_context = True
    g.adviser = Adviser(mode) if mode in ("mini2", "mini5") else None
    try:
        if g.adviser:
            g.adviser.loader.result()
        if mode.startswith("raw"):
            import torch

            from experiments.encoder.model import BASE as CACHE
            from experiments.encoder.model import load_model
            from experiments.round5.head import build

            torch.set_num_threads(1)
            enc = load_model(LEGACY, CACHE)
            direct = build(enc) if mode == "raw5" else None

        def predict(text):
            if mode.startswith("raw"):
                return (direct(text, raw=True) if direct else enc.predict(text, guarded=False)), "模型"
            return g.recognize(text, Clock())

        for sentence in ("查钱包", "往北移动一格", "比划一下", "检查背包"):
            predict(sentence)
        reports = {}
        for name, rows in sets.items():
            elapsed, routed, output = [], [], []
            for rep in range(repeats):
                for i, row in enumerate(rows):
                    start = perf_counter()
                    intent, source = predict(row["text"])
                    ms = 1000 * (perf_counter() - start)
                    if "error" in intent:
                        raise RuntimeError(intent["error"])
                    elapsed.append(ms)
                    if source == "模型":
                        routed.append(ms)
                    predicted = actions.normalize(intent)
                    if rep:
                        if output[i]["predicted"] != predicted:
                            raise ValueError("Non-deterministic prediction")
                    else:
                        output.append(
                            dict(
                                index=i,
                                text=row["text"],
                                group=row["group"],
                                label=row["label"],
                                predicted=predicted,
                                source=source,
                                review=bool(intent.get("model_review")),
                            )
                        )
            summary = stats(output)
            if name != "previous":
                summary["groups"] = {
                    group: stats([r for r in output if r["group"] == group])
                    for group in sorted({r["group"] for r in output})
                }
            summary.update(
                ms=timing(elapsed),
                model_ms=timing(routed),
                model_calls=sum(r["source"] == "模型" for r in output),
            )
            reports[name] = dict(stats=summary, rows=output)
            print(mode, name, {k: v for k, v in summary.items() if k != "groups"}, flush=True)
        return reports
    finally:
        if g.adviser:
            g.adviser.pool.shutdown()


def verify():
    forbidden = reserved()
    for source in (BASE, OUT / "train.jsonl"):
        rows = [key(json.loads(line)["text"]) for line in source.read_text().splitlines()]
        if len(rows) != len(set(rows)) or forbidden.intersection(rows):
            raise ValueError("Duplicate or overlapping training corpus")
    report = json.loads((OUT / "wide.json").read_bytes())
    for name, field in (("train.jsonl", "train_sha256"), ("wide.safetensors", "weights_sha256")):
        if digest(OUT / name) != report[field]:
            raise ValueError("Training manifest mismatch")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite", choices=[*HASHES, "previous"], nargs="+", default=["blind", "previous"])
    p.add_argument("--mode", choices=MODES, nargs="+", default=list(MODES))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    if args.repeats < 1:
        p.error("Invalid repetition count")
    verify()
    args.out.mkdir(parents=True, exist_ok=False)
    sets = {s: suite(s) for s in args.suite}
    for mode in args.mode:
        result = measure(mode, sets, args.repeats)
        (args.out / (mode + ".json")).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
