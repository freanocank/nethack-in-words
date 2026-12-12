"""Explicit local MiniLM experiment. Never installs a checkpoint or opens a game."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

import actions
from adventure import Adventure, Adviser
from experiments.merge import read
from experiments.round3.compare import timing
from experiments.round4 import pairs
from experiments.round4.public_eval import regression
from study import Clock

CURRENT = pairs.BASE.with_name("frozen.safetensors")


def score(samples, predictor):
    times = []
    correct = wrong = stopped = negatives = 0
    for row in samples:
        start = perf_counter()
        raw = predictor(row["text"])
        times.append((perf_counter() - start) * 1000)
        if "error" in raw:
            raise RuntimeError("Local inference failed")
        predicted = actions.normalize(raw)
        expected = row["label"]
        correct += predicted == expected
        wrong += predicted != expected and predicted["op"] != "unknown"
        if expected["op"] == "unknown":
            negatives += 1
            stopped += expected == predicted
    return dict(
        n=len(samples),
        exact=correct,
        wrong_proposals=wrong,
        stopped=stopped,
        negatives=negatives,
        ms=timing(times),
    )


def evaluate(weights, heldout, previous):
    client = Adventure.__new__(Adventure)
    client.review_context = True
    client.adviser = Adviser("mini2", checkpoint=weights)
    try:
        client.adviser.loader.result()

        def predict(text):
            return client.recognize(text, Clock())[0]

        return dict(
            heldout_model=score(heldout, client.adviser.suggest),
            heldout_client=score(heldout, predict),
            regression_client=score(previous, predict),
        )
    finally:
        client.adviser.pool.shutdown()


def fit(out):
    import torch

    from experiments.encoder.train import BASE, run

    torch.set_num_threads(2)
    # Only new training rows enter this file. Keep the base order used in round 2.
    combined = out / "combined.jsonl"
    with combined.open("xb") as f:
        f.write(pairs.BASE.read_bytes().rstrip(b"\n") + b"\n")
        f.write((out / "additions.jsonl").read_bytes())
    run(combined, BASE, out, False)


def trial(reviews, out):
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    counts = pairs.build(reviews, out)
    print(json.dumps(counts, sort_keys=True), flush=True)
    if not counts["heldout"] or not counts["additions"]:
        print("没有可独立评估的训练与留出组。保留整理结果，未训练或替换权重。")
        return None
    info = json.loads(CURRENT.with_suffix(".json").read_text())
    for path, field in ((pairs.BASE, "sha256_train"), (CURRENT, "sha256_weights")):
        if hashlib.sha256(path.read_bytes()).hexdigest() != info[field]:
            raise ValueError("第二轮训练数据或权重与记录不匹配。")
    previous = regression()
    fit(out)
    heldout = read(out / "heldout.jsonl")
    result = {
        k: evaluate(w, heldout, previous)
        for k, w in (("current", CURRENT), ("candidate", out / "frozen.safetensors"))
    }
    (out / "comparison.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="新建的私有实验目录")
    args = parser.parse_args()
    os.umask(0o077)
    trial(args.reviews, args.out)
