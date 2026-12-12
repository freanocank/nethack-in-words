"""Measure guarded MiniLM and the running interpreter separately. No TTY access."""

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
LOCKED = {
    "audit": "c5dd87d94335e5857bb12207cb05ca583813cf970a6ab823da1d78a0195d8662",
    "mixed": "95174cd2a22af715efa30a0cffcc566805270fa8e1a93c39bfd03ccdae11e3c6",
    "accept": "b211076400455898a4d45fa7cade0712b72a99a84d9287c7f76decfd36f63516",
    "blind": "50ba24c5d37b13e7ebb41cab83c22c4eaf84ea09ab98241750d8d118dfe25acf",
    "verify": "6c51beaf55ff31e372f29ae413730acfd6d737caf62f326cde86a7f1ea158a26",
}


def rows(suite):
    import actions
    from experiments.pilot import holdout

    if suite in LOCKED:
        raw = Path(__file__).with_name(suite + ".json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != LOCKED[suite]:
            raise ValueError("Frozen evaluation set changed")
        cases = json.loads(raw)
    elif suite == "players":
        from experiments.scenarios.replay import cases as player_cases

        cases = [r for r in player_cases() if r["label"] != "gap"]
    else:
        cases = [dict(r, group="stop" if r["label"]["op"] == "unknown" else "core") for r in holdout()]
    for row in cases:
        # Older clients cannot produce the new query classes. Score those as
        # misses rather than excluding them from the denominator.
        if row["label"]["op"] in actions.NAMES or row["label"]["op"] not in (
            "inspect",
            "balance",
            "drop_some",
        ):
            actions.validate(row["label"])
        if not actions.is_utterance(row["text"]):
            raise ValueError("Invalid input")
    return cases


def summary(results):
    stats = {}
    for name in ("rules", "model", "client"):
        summary = {}
        for group in sorted(set(r["group"] for r in results)):
            sub = [r for r in results if r["group"] == group]
            summary[group] = [sum(r[name] == r["label"] for r in sub), len(sub)]
        if name != "rules":
            ms = sorted(r[f"{name}_ms"] for r in results)
            summary.update(
                p50=round(statistics.median(ms), 3), p95=round(ms[math.ceil(0.95 * len(ms)) - 1], 3)
            )
        stats[name] = summary
    stats["fallback"] = sum(r["source"] == "模型" for r in results)
    return stats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--suite", choices=["dev", "players", *LOCKED], default="dev")
    p.add_argument("--weights", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    sys.path.insert(0, str(args.root.resolve()))
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    import actions
    from adventure import Adventure, Adviser
    from experiments.pilot import key
    from study import Clock

    examples = rows(args.suite)
    if args.suite in LOCKED:
        training = (
            (args.weights.parent / "train.jsonl") if args.weights else ROOT / ".local/pilot/train.jsonl"
        )
        seen = {key(json.loads(s)["text"]) for s in training.read_text().splitlines()}
        if any(key(r["text"]) in seen for r in examples):
            raise ValueError("Overlap with training inputs")
    agent = Adventure.__new__(Adventure)
    agent.adviser = Adviser("mini", checkpoint=args.weights) if args.weights else Adviser("mini")
    rules = Adventure.__new__(Adventure)
    rules.adviser = None
    results = []
    try:
        agent.adviser.loader.result()
        for text in ["看看背包", "朝西边迈一步", "来件衣服"]:
            agent.adviser.suggest(text)
            agent.recognize(text, Clock())
        for r in examples:
            text = r["text"]
            t = perf_counter()
            model = actions.normalize(agent.adviser.suggest(text))
            elapsed = (perf_counter() - t) * 1000
            t = perf_counter()
            intent, source = agent.recognize(text, Clock())
            latency = (perf_counter() - t) * 1000
            if "error" in intent:
                raise RuntimeError(intent["error"])
            results.append(
                dict(
                    r,
                    rules=actions.normalize(rules.recognize(text, Clock())[0]),
                    model=model,
                    client=actions.normalize(intent),
                    source=source,
                    model_ms=round(elapsed, 4),
                    client_ms=round(latency, 4),
                )
            )
    finally:
        agent.adviser.pool.shutdown()
    stats = summary(results)
    print(args.suite, stats)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(dict(summary=stats, results=results), ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
