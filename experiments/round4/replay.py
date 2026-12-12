"""Submit only refusal cases, each in a separate disposable NetHack game."""

import os
from collections import Counter

from adventure import Adviser
from experiments.game_check import case
from experiments.round4.public_eval import regression


def main():
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    samples = regression()
    adviser = Adviser("mini2")
    counts = Counter()
    try:
        adviser.loader.result()
        for index, row in enumerate(samples):
            if row["label"]["op"] != "unknown":
                continue
            source = dict(text=row["text"], label=row["label"])
            response = case(adviser, source, review_context=True)
            outcome = response["result"] if response["match"] else "wrong_proposal"
            counts[outcome] += 1
            if outcome != "stopped":
                print(index, outcome, response["keys"], response["prediction"], flush=True)
        print(dict(counts))
        if not counts["stopped"] or set(counts) != {"stopped"}:
            raise SystemExit(1)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
