"""Assemble offline exact matches, rejections and display timing. Only reads pilot artifacts."""

import hashlib
import json
import math
import statistics
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".local"
OUT = LOCAL / "pilot"


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def timing(values):
    times = sorted(values)
    return dict(
        n=len(times),
        p50_ms=round(statistics.median(times), 3),
        p95_ms=round(times[math.ceil(len(times) * 0.95) - 1], 3),
        under_100=sum(t < 100 for t in times),
    )


def score(reference, rows, pred, durations):
    if [(r["text"], r["label"]) for r in reference] != [(r["text"], r["label"]) for r in rows]:
        raise ValueError("Holdout mismatch")
    negatives = [r for r in rows if r["label"]["op"] == "unknown"]
    positive = [r for r in rows if r["label"]["op"] != "unknown"]
    return dict(
        exact=sum(r[pred] == r["label"] for r in rows),
        valid_exact=sum(r[pred] == r["label"] for r in positive),
        invalid=sum(r[pred] is None for r in rows),
        refused_valid=sum(r[pred] == {"op": "unknown"} for r in positive),
        rejected=sum(r[pred] == {"op": "unknown"} for r in negatives),
        false_proposals=sum(r[pred] is not None and r[pred] != {"op": "unknown"} for r in negatives),
        latency=timing(durations),
    )


def main():
    test = jsonl(OUT / "test.jsonl")
    sha = hashlib.sha256((OUT / "test.jsonl").read_bytes()).hexdigest()
    results = {}
    current = json.loads((OUT / "current.json").read_text())
    for name, field, ms in [("rules", "rules", "parse_ms"), ("qwen_4b_guarded", "ai", "ai_ms")]:
        results[name] = score(test, current, field, [r[ms] for r in current])
    for run in ("base", "eval"):
        rows = json.loads((LOCAL / "lora" / f"{run}.json").read_text())["predictions"]
        results[f"lora_{run}"] = score(test, rows, "pred", [r["ms"] for r in rows])
    for run in ("frozen", "tuned"):
        rows = jsonl(LOCAL / "encoder" / f"{run}.predictions.jsonl")
        for field, ms in [("prediction", "ms"), ("guarded", "guarded_ms")]:
            results[f"mini_{run}_{field}"] = score(test, rows, field, [r[ms] for r in rows])
    for model in ("mini", "lora", "qwen"):
        rows = json.loads((OUT / f"route-{model}.json").read_text())
        stats = score(test, rows, "pred", [r["timing"]["total_ms"] for r in rows])
        stats["model_only"] = timing(r["timing"]["model_ms"] for r in rows if r["source"] == "模型")
        results[f"route_{model}"] = stats
    display = {}
    for method in ("browser", "browser-channel"):
        path = OUT / f"{method}.json"
        if not path.exists():
            continue
        rows = json.loads(path.read_text())
        display[method] = {}
        for text in dict.fromkeys(r["text"] for r in rows):
            group = [r["timing"] for r in rows if r["text"] == text]
            display[method][text] = {
                stage: timing(r[stage] for r in group)
                for stage in ("client_ms", "total_ms", "model_ms", "game_ms")
            }
        display[method]["all"] = timing(r["timing"]["client_ms"] for r in rows)
    output = dict(holdout_sha256=sha, experiments=results, browser=display)
    (OUT / "summary.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    for name, row in results.items():
        print(
            name,
            row["exact"],
            row["valid_exact"],
            row["rejected"],
            row["false_proposals"],
            row["latency"],
            row.get("model_only", ""),
        )
    for name, rows in display.items():
        print(
            name,
            rows["all"],
            [
                (t, r["client_ms"]["p50_ms"], r["client_ms"]["p95_ms"])
                for t, r in rows.items()
                if t != "all"
            ],
        )


if __name__ == "__main__":
    main()
