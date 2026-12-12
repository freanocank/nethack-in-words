"""Replay refusal cases and inspect suggestions in fresh disposable NetHack sessions."""

import json
import os
from collections import Counter

from adventure import Adviser
from experiments.game_check import case, summary
from experiments.round2.score import LOCKED, rows
from experiments.round3.compare import RUN, examples
from test_real import isolated_game


def review(adviser, row):
    with isolated_game("archeologist") as g:
        g.adviser = adviser
        g.review_context = True
        before = summary(g)
        plan = g.preview(row["text"])
        if not g.preview_cache["intent"].get("clause"):
            return "no_clause"
        state = g.act(row["text"], typed=True, preview_id=plan["preview_id"])
        if state["pending"] != "clause" or g.steps or before != summary(g):
            return "unexpected_input"
        g.act("取消")
        if g.pending or g.steps or before != summary(g):
            return "unexpected_cancel"
        return "reviewed" if plan["prediction"] == row["label"] else "wrong_proposal"


def main():
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    adviser = Adviser("mini2")
    counts = Counter()
    try:
        adviser.loader.result()
        groups = {name: rows(name) for name in [*LOCKED, "dev", "players"]}
        groups.update(unseen=examples(), checkpoint=examples("checkpoint"))
        for group, inputs in groups.items():
            for i, row in enumerate(inputs):
                if row["label"]["op"] == "unknown":
                    stopped = case(adviser, dict(text=row["text"], label=row["label"]), review_context=True)
                    result = stopped["result"] if stopped["match"] else "wrong_proposal"
                elif group in ("unseen", "checkpoint") and row["group"] == "context":
                    result = review(adviser, row)
                else:
                    continue
                counts[result] += 1
                if result not in ("stopped", "reviewed", "no_clause"):
                    print(group, i, result, flush=True)
            print(group, dict(counts), flush=True)
        (RUN / "replay.json").write_text(json.dumps(counts, indent=2) + "\n")
        if set(counts) - {"stopped", "reviewed", "no_clause"} or counts["reviewed"] == 0:
            raise SystemExit(1)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
