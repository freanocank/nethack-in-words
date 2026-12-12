"""Offline comparison of the actual interpreter before any game or preview input."""

import argparse
import hashlib
import json
import math
import os
import statistics
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / ".local/round3"
FROZEN = "500e4ed0bccbe2bb48f333be5afcd597ecab76089c8663041a76efcc59031759"
CHECKPOINT = "aa685ef6d94cacb474488c936681644ccbc2d253f1cf62fabd26e9db8a964cea"
PROBE = "e070350f3e783f1f7f8a4c01239df6d39fdcb5816aa5dbc09acecc093170ad80"
SETS = {"unseen": FROZEN, "checkpoint": CHECKPOINT, "probe": PROBE}
MODES = ["rules", "mini2", "split-only", "split", "context-mini", "context-qwen", "hybrid"]


def examples(suite="unseen"):
    import actions
    from experiments.pilot import key
    from experiments.round2.score import LOCKED, rows
    from experiments.round2.train_candidate import development

    path = Path(__file__).with_name(suite + ".json")
    if hashlib.sha256(path.read_bytes()).hexdigest() != SETS[suite]:
        raise ValueError("Sealed set changed")
    items = json.loads(path.read_bytes())
    blocked = {key(r["text"]) for group in development() for r in group}
    blocked.update(key(r["text"]) for old in [*LOCKED, "dev", "players"] for r in rows(old))
    for name in SETS:
        if name == suite:
            break
        blocked.update(key(r["text"]) for r in examples(name))
    for train in [
        RUN / "gate_train.jsonl",
        RUN / "gate_dev.jsonl",
        ROOT / ".local/round2/candidate/fluent/train.jsonl",
    ]:
        blocked.update(key(json.loads(line)["text"]) for line in train.read_text().splitlines())
    for i, row in enumerate(items):
        text = row["text"]
        if key(text) in blocked or not actions.is_utterance(text):
            raise ValueError(f"Overlap or invalid case at {i}")
        blocked.add(key(text))
        if (row["group"] == "stop") != (row["label"]["op"] == "unknown"):
            raise ValueError(f"Inconsistent label at {i}")
        actions.validate(row["label"])
    return items


def timing(values):
    if not values:
        return None
    return dict(
        n=len(values),
        median=round(statistics.median(values), 3),
        p95=round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 3),
    )


def measure(mode, rows, repeats=3):
    import actions
    from adventure import Adventure, Adviser
    from study import Clock

    client = Adventure.__new__(Adventure)
    client.review_context = mode in ("split", "split-only")
    client.adviser = (
        None if mode in ("rules", "split-only") else Adviser("mini2" if mode == "split" else mode)
    )
    adviser = client.adviser
    try:
        if adviser:
            adviser.loader.result()
        for text in ("天色又暗了，看看背包", "沿楼梯回上一层", "这只猫盯着我，等两轮"):
            client.recognize(text, Clock())
        elapsed, routed, output = [], [], []
        for rep in range(repeats):
            for idx, row in enumerate(rows):
                clock = Clock()
                start = perf_counter()
                intent, source = client.recognize(row["text"], clock)
                ms = (perf_counter() - start) * 1000
                elapsed.append(ms)
                if "error" in intent:
                    raise RuntimeError(intent["error"])
                route = intent.get("route")
                if route:
                    routed.append(ms)
                prediction = actions.normalize(intent)
                if rep == 0:
                    output.append(
                        dict(row, predicted=prediction, source=source, route=route, ms=round(ms, 4))
                    )
                elif output[idx]["predicted"] != prediction:
                    raise AssertionError("Inconsistent predictions on repeated inputs")
        stats = {}
        for group in sorted(set(row["group"] for row in rows)):
            part = [row for row in output if row["group"] == group]
            stats[group] = [sum(r["label"] == r["predicted"] for r in part), len(part)]
        stats["wrong_proposals"] = sum(
            r["predicted"]["op"] != "unknown" and r["label"] != r["predicted"] for r in output
        )
        stats["qwen"] = sum("qwen" in (r["route"] or {}) for r in output)
        stats["short_model"] = sum(r["source"] == "模型" and not r["route"] for r in output)
        stats["times_ms"] = timing(elapsed)
        stats["routed_ms"] = timing(routed)
        return dict(mode=mode, stats=stats, rows=output)
    finally:
        if adviser:
            adviser.pool.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--mode", nargs="+", choices=MODES, default=MODES)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--suite", choices=[*SETS, "previous"], default="probe")
    parser.add_argument("--out", type=Path, default=RUN / "current")
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    sys.path.insert(0, str(args.root.resolve()))
    from experiments.round2.score import LOCKED, rows

    tasks = (
        examples(args.suite)
        if args.suite != "previous"
        else [row for suite in [*LOCKED, "dev", "players"] for row in rows(suite)]
    )
    args.out.mkdir(parents=True, exist_ok=True)
    for mode in args.mode:
        result = measure(mode, tasks, args.repeats)
        print(mode, result["stats"], flush=True)
        (args.out / f"{args.suite}-{mode}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
