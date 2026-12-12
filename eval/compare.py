"""Compare all models sequentially, running in fresh processes. Offline only."""

import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import local_ai

SUITE = "fallback" if os.getenv("NH_FALLBACK") == "1" else "cases"
FILE = HERE / f"{SUITE}.json"
CASES = json.loads(FILE.read_text())
OUT = HERE if SUITE == "cases" else HERE / "fallback"
OUT.mkdir(exist_ok=True)


def measure(name):
    print(name, flush=True)
    start = perf_counter()
    parse = local_ai.build_parser(name)
    loaded = perf_counter()
    parse("检查一下脚边")
    warm = perf_counter()
    rows = []
    for group, text, label in CASES:
        target = local_ai.decode(label, text, guard=False)
        target.pop("raw")
        assert target["op"] != "unknown" or label == "未知"
        t = perf_counter()
        suggestion = parse(text)
        ms = round((perf_counter() - t) * 1000, 2)
        raw = suggestion.pop("raw")
        direct = local_ai.decode(raw, text, guard=False)
        direct.pop("raw")
        if direct["op"] == "unknown" and raw != "未知":
            direct = {"op": "invalid"}
        row = {
            "group": group,
            "text": text,
            "expected": target,
            "raw": raw,
            "direct": direct,
            "guarded": suggestion,
            "ms": ms,
        }
        rows.append(row)
        print(text, raw, suggestion == target, ms, flush=True)
    data = {
        "model": name,
        "python": platform.python_version(),
        "packages": {p: version(p) for p in ["mlx", "mlx-vlm", "transformers"]},
        "prompt_sha256": hashlib.sha256(local_ai.SYSTEM.encode()).hexdigest(),
        "cases_sha256": hashlib.sha256(FILE.read_bytes()).hexdigest(),
        "load_s": round(loaded - start, 3),
        "warm_s": round(warm - loaded, 3),
        "rows": rows,
    }
    (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    summary(data)


def summary(data):
    rows = data["rows"]
    print(
        data["model"],
        len(rows),
        "load",
        data["load_s"],
        "first",
        data["warm_s"],
        "median",
        round(statistics.median(r["ms"] for r in rows), 2),
        "p95",
        sorted(r["ms"] for r in rows)[(95 * len(rows) + 99) // 100 - 1],
    )
    for stage in ["direct", "guarded"]:
        print(stage, end=" ")
        for group in ["all", "现场", "查看", "行动", "物品", "额外", "停手"]:
            subset = [r for r in rows if group == "all" or r["group"] == group]
            if subset:
                print(
                    group, sum(r[stage] == r["expected"] for r in subset), "/", len(subset), end=" "
                )
        false = [
            r["text"]
            for r in rows
            if r[stage] != r["expected"] and r[stage]["op"] not in {"unknown", "invalid"}
        ]
        print(
            "invalid",
            sum(r[stage]["op"] == "invalid" for r in rows),
            "wrong suggestion",
            len(false),
            "including on stop",
            sum(r["text"] in false and r["group"] == "停手" for r in rows),
            "of which go beyond inspection",
            sum(
                r["text"] in false
                and r["group"] == "停手"
                and r[stage]["op"] not in local_ai.READ_ONLY
                for r in rows
            ),
        )


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "regrade":
        for f in sorted(OUT.glob("Qwen*.json")):
            data = json.loads(f.read_text())
            assert data["prompt_sha256"] == hashlib.sha256(local_ai.SYSTEM.encode()).hexdigest()
            assert data["cases_sha256"] == hashlib.sha256(FILE.read_bytes()).hexdigest()
            for row in data["rows"]:
                graded = local_ai.decode(row["raw"], row["text"])
                graded.pop("raw")
                row["guarded"] = graded
            f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            summary(data)
    elif len(sys.argv) > 1 and sys.argv[1] == "summary":
        for f in sorted(OUT.glob("Qwen*.json")):
            summary(json.loads(f.read_text()))
    elif len(sys.argv) > 1:
        measure(sys.argv[1])
    else:
        for name in local_ai.MODELS:
            subprocess.run([sys.executable, "-B", __file__, name], check=True)
