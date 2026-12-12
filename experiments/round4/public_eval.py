"""Measure an unchanged action interpreter on sourced questions and new Chinese commands."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import actions
from experiments.pilot import key
from experiments.round3.compare import measure

FROZEN = "5c5cb6b1a5672585eb08f94a37e0a0b735b17ffd20002f48c0bbb8035c55be62"
FRESH = "806dcb6ea40fea437c6405e7356c3b1b88b6e405183e8c6d3f95551e088729b2"
HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / ".local/round4"


def cases():
    raw = (HERE / "public.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != FROZEN:
        raise ValueError("Public evaluation data changed")
    tasks = []
    for i, r in enumerate(json.loads(raw)):
        if r["language"] == "zh":
            tasks.append(dict(index=i, group="original_zh", text=r["excerpt"], label={"op": "unknown"}))
        tasks.append(dict(index=i, group="question", text=r["question"], label={"op": "unknown"}))
        tasks.append(dict(index=i, group="command", text=r["command"], label=actions.validate(r["label"])))
    assert all(actions.is_utterance(row["text"]) for row in tasks)
    return tasks


def fresh():
    raw = (HERE / "fresh.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != FRESH:
        raise ValueError("New command set changed")
    rows = json.loads(raw)
    for i, r in enumerate(rows):
        r["index"] = i
        if not actions.is_utterance(r["text"]) or (r["group"] == "stop") != (r["label"]["op"] == "unknown"):
            raise ValueError(f"Invalid case {i}")
        actions.validate(r["label"])
    return rows


def regression():
    """Verify disjoint inputs and keep the order of the earlier suites."""
    from experiments.round2.score import LOCKED, rows
    from experiments.round3.compare import SETS, examples

    previous = [r for s in [*LOCKED, "dev", "players"] for r in rows(s)]
    previous.extend(r for s in SETS for r in examples(s))
    excluded = {key(r["text"]) for r in previous}
    for name in ["round2/candidate/fluent/train.jsonl", "round3/gate_train.jsonl", "round3/gate_dev.jsonl"]:
        excluded.update(
            key(json.loads(line)["text"]) for line in (OUT.parent / name).read_text().splitlines()
        )
    tasks = cases() + fresh()
    for row in tasks:
        if key(row["text"]) in excluded:
            raise ValueError("Overlap in case " + str(row["index"]))
        excluded.add(key(row["text"]))
    return previous + tasks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--suite", choices=["public", "fresh", "all"], default="public")
    parser.add_argument(
        "--mode",
        nargs="+",
        choices=["split-only", "split", "hybrid", "context-qwen"],
        default=["split-only", "split"],
    )
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    tasks = regression()
    if args.suite != "all":
        tasks = cases() if args.suite == "public" else fresh()
    args.out = args.out or OUT / (args.suite + "-current")
    args.out.mkdir(exist_ok=True, parents=True)
    for mode in args.mode:
        result = measure(mode, tasks)
        rows = result["rows"]
        result["stats"]["overall"] = [sum(r["label"] == r["predicted"] for r in rows), len(rows)]
        print(mode, result["stats"], flush=True)
        (args.out / (mode + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
