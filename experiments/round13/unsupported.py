"""Stress test the open set. A location question can have an unsupported answer."""

import argparse
import json
from collections import Counter
from pathlib import Path

from experiments.pilot import key
from experiments.round5.data import digest
from experiments.round13.evaluate import DATA, HERE, MODES, client, measure, suites


def audit(sha):
    src = HERE / "unsupported.json"
    if digest(src) != sha:
        raise ValueError("Unexpected test set")
    known = {key(r["text"]) for group in suites().values() for r in group}
    for split in ("train", "dev"):
        known.update(
            key(json.loads(row)["text"])
            for row in (DATA / f"{split}.jsonl").read_text().splitlines()
        )
    cases = json.loads(src.read_bytes())
    if len(cases) != 90 or any(c["target"] != "stop" for c in cases):
        raise ValueError("Expected 90 unsupported targets")
    for case in cases:
        canonical = key(case["text"])
        if canonical in known:
            raise ValueError("Overlapping test set")
        known.add(canonical)
    out = {}
    for variant in MODES:
        game = client(variant)
        try:
            for mode in [variant, "classifier"] if variant == "model" else [variant]:
                # All 90 cases are negatives, so recompute the counts on this split.
                result = measure(game, cases, 3, mode == "classifier")
                records = result["rows"]
                false = [r["index"] for r in records if r["actual"] != "stop"]
                out[mode] = {
                    "rejected": len(cases) - len(false),
                    "false_indices": false,
                    "predictions": Counter(r["actual"] for r in records),
                    "other_ops": Counter(
                        r["intent"]["op"] for r in records if "intent" in r
                    ),
                    "ms": result["stats"]["ms"],
                    "model_requests": result["stats"]["model_requests"],
                }
        finally:
            if game.adviser:
                game.adviser.pool.shutdown()
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.sha), indent=2, ensure_ascii=False))
