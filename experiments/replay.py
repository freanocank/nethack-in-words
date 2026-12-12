"""Replay an unchanged test file through the app's real rule/model routing, with no game."""

import argparse
import json
from pathlib import Path

from actions import normalize
from adventure import Adventure, Adviser
from study import Clock

PILOT = Path(__file__).resolve().parents[1] / ".local/pilot"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model", choices=("mini", "qwen", "lora"))
    args = ap.parse_args()
    agent = Adventure.__new__(Adventure)
    agent.adviser = Adviser(args.model)
    agent.adviser.loader.result()
    for example in ("打量周边环境吧", "研究一下身边有什么", "往右一步"):
        agent.recognize(example, Clock())
    records = []
    try:
        for line in (PILOT / "test.jsonl").read_text().splitlines():
            row = json.loads(line)
            clock = Clock()
            intent, source = agent.recognize(row["text"], clock)
            if "error" in intent:
                raise RuntimeError(intent["error"])
            row.update(pred=normalize(intent), source=source, timing=clock.snapshot())
            records.append(row)
    finally:
        agent.adviser.pool.shutdown()
    out = PILOT / f"route-{args.model}.json"
    out.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
    print(args.model, len(records), sum(r["pred"] == r["label"] for r in records))


if __name__ == "__main__":
    main()
