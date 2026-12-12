"""Check refusals and model review/cancel in actual, disposable NetHack sessions."""

import argparse
import json
import os
from collections import Counter
from time import perf_counter

from adventure import Adventure, Adviser
from experiments.game_check import case, summary
from experiments.round3.compare import timing
from experiments.round5.compare import verify
from experiments.round5.data import HASHES, OUT, suite
from study import Clock
from test_real import isolated_game


def review(adviser, row):
    with isolated_game("archeologist") as game:
        game.review_context = True
        game.adviser = adviser
        before = summary(game)
        start = perf_counter()
        state = game.act(row["text"], typed=True)
        elapsed = 1000 * (perf_counter() - start)
        if state["pending"] != "clause" or game.steps or summary(game) != before:
            return "review_error", elapsed
        right = state["events"][-1]["prediction"] == row["label"]
        game.act("取消")
        if game.steps or game.pending or summary(game) != before:
            return "cancel_error", elapsed
        return ("reviewed" if right else "wrong_proposal"), elapsed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite", choices=[*HASHES, "previous"], nargs="+", default=["previous", *HASHES])
    args = p.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    verify()
    client = Adventure.__new__(Adventure)
    client.review_context = True
    client.adviser = Adviser("mini5")
    report = {}
    times = []
    ok = True
    try:
        client.adviser.loader.result()
        for name in args.suite:
            counts = Counter()
            for i, row in enumerate(suite(name)):
                if row["label"]["op"] == "unknown":
                    result = case(
                        client.adviser, dict(text=row["text"], label=row["label"]), review_context=True
                    )
                    outcome = result["result"] if result["match"] else "wrong_proposal"
                else:
                    prediction, _ = client.recognize(row["text"], Clock())
                    if "error" in prediction:
                        raise RuntimeError(prediction["error"])
                    if not prediction.get("model_review"):
                        continue
                    outcome, elapsed = review(client.adviser, row)
                    times.append(elapsed)
                counts[outcome] += 1
                if outcome not in ("reviewed", "stopped"):
                    print(name, i, outcome, flush=True)
                    ok = False
            report[name] = dict(counts)
            print(name, dict(counts), flush=True)
            if not counts["stopped"]:
                ok = False
    finally:
        client.adviser.pool.shutdown()
    report["review_ms"] = timing(times)
    print(report["review_ms"])
    (OUT / "replay.json").write_text(json.dumps(report, indent=2) + "\n")
    if not ok or not times:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
