"""Replay the current rules and optional 4B fallback, without a game session."""

import argparse
import json
from pathlib import Path
from time import perf_counter_ns

import intents
import local_ai
import surroundings

ROOT = Path(__file__).resolve().parents[1]


def parse(text):
    command = intents.parse(text)
    return {"op": "around"} if surroundings.match(text) else command


def clean(action):
    if action["op"] in ("unsafe", "info", "no", "cancel", "yes", "more"):
        return {"op": "unknown"}
    return {k: v for k, v in action.items() if k in ("op", "direction", "count", "target") and v}


def measure(fn, text):
    start = perf_counter_ns()
    result = fn(text)
    return result, (perf_counter_ns() - start) / 1e6


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", action="store_true")
    opts = ap.parse_args()
    model = local_ai.build_parser() if opts.model else None
    folder = ROOT / ".local/pilot"
    rows = [json.loads(line) for line in (folder / "test.jsonl").read_text().splitlines()]
    parse("往北走两步")
    if model:
        model("往北走两步")
    results = []
    for row in rows:
        text = row["text"]
        cmd, ms = measure(parse, text)
        fallback = cmd["op"] == "unknown"
        report = {
            **row,
            "rules": clean(cmd),
            "op": cmd["op"],
            "parse_ms": ms,
            "fallback": fallback,
        }
        if model:
            ai, elapsed = measure(model, text)
            report.update(
                ai=clean(ai),
                raw=ai["raw"],
                ai_ms=elapsed,
                hybrid=clean(ai if fallback else cmd),
                hybrid_ms=ms + (elapsed if fallback else 0),
            )
        results.append(report)
    out = folder / ("current.json" if model else "rules.json")
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    for key in ["rules", "ai", "hybrid"] if model else ["rules"]:
        print(key, sum(row[key] == row["label"] for row in results), len(results))


if __name__ == "__main__":
    main()
