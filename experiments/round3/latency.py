"""Warm in-process latency for a reviewed request, including TTY and local logging."""

import argparse
import json
import os
from collections import defaultdict
from time import perf_counter

from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import RUN, timing
from test_real import finish_messages, isolated_game


def sample(adviser):
    elapsed = {}
    with isolated_game("archeologist") as g:
        g.adviser = adviser
        g.review_context = True
        before = summary(g)

        def submit(stage, text, expected=None, no_keys=False):
            start = perf_counter()
            state = g.act(text, typed=True)
            elapsed[stage] = 1000 * (perf_counter() - start)
            if state["pending"] != expected or (no_keys and g.steps):
                raise RuntimeError((stage, state["pending"], state["events"][-1]["reply"]))
            return [s["key"] for s in g.steps]

        submit("reject", "等我说好了，往西走两格", None, True)
        submit("look_review", "脚底好像硌着东西，看看脚下", "clause", True)
        if submit("look_approved", "确定")[:1] != [":"]:
            raise RuntimeError("Missing inspection")
        finish_messages(g)
        submit("drop_review", "背囊勒得肩膀疼，放下一份口粮", "clause", True)
        if "d" in submit("drop_inventory", "确定", "confirm") or summary(g) != before:
            raise RuntimeError("Unexpected action before final approval")
        if "d" not in submit("drop_approved", "确定"):
            raise RuntimeError("Missing drop")
        finish_messages(g)
        if not g.refresh() or g.frame.stats["turn"] != before["turn"] + 1:
            raise RuntimeError("Failed turn check")
        ration = next(i for i in g.items if "food ration" in i["raw"])
        if before["items"][ration["letter"]][2] != ration["count"] + 1:
            raise RuntimeError("Failed quantity check")
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=20)
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    adviser = Adviser("mini2")
    values = defaultdict(list)
    try:
        adviser.loader.result()
        sample(adviser)
        for _ in range(args.games):
            for stage, ms in sample(adviser).items():
                values[stage].append(ms)
    finally:
        adviser.pool.shutdown()
    results = json.dumps({k: timing(v) for k, v in values.items()}, indent=2)
    print(results)
    RUN.mkdir(exist_ok=True, parents=True)
    (RUN / "latency.json").write_text(results + "\n")


if __name__ == "__main__":
    main()
