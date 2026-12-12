"""Submit every stop case to its own fresh game. Replay the old development tasks too."""

import json
import os
from collections import Counter

from adventure import Adviser
from experiments.game_check import case
from experiments.round2.score import LOCKED, ROOT, rows


def main():
    os.environ.update(NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    out = ROOT / ".local/round2/final"
    out.mkdir(parents=True, exist_ok=True)
    tasks = [
        dict(suite=suite, text=row["text"], label=row["label"], group=row["group"])
        for suite in [*LOCKED, "dev", "players"]
        for row in rows(suite)
        if row["label"]["op"] == "unknown" or suite == "dev"
    ]
    adviser = Adviser("mini2")
    counts = Counter()
    try:
        adviser.loader.result()
        with (out / "games.jsonl").open("w", encoding="utf-8") as log:
            for row in tasks:
                result = case(adviser, row)
                print(json.dumps(result, ensure_ascii=False), file=log, flush=True)
                counts[result["result"]] += 1
    finally:
        adviser.pool.shutdown()
    print(len(tasks), dict(counts))
    if counts["stopped"] != sum(r["label"]["op"] == "unknown" for r in tasks):
        raise AssertionError("At least one negative case sent keys or changed state")
    if counts["mismatch"] or counts["fixture_error"]:
        raise AssertionError("Inspect individual game results")


if __name__ == "__main__":
    main()
