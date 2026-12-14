"""Run all new positive examples through both modes in isolated stock games."""

import argparse
import json
import os

from experiments.round27 import history, replay
from experiments.round28 import evaluate, model

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=8)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    guide = model.load(mode="checked")
    report = (
        history.run(guide=guide)
        if args.history
        else replay.run(args.games, guide=guide, groups=evaluate.suites())
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
