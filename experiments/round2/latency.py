"""Time complete requests against separate, disposable stock NetHack games."""

import argparse
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]


def measure(game):
    records = []

    def rations():
        return sum(i["count"] for i in game.items if "food ration" in i["raw"])

    original = rations()
    if not original:
        raise AssertionError("No starting rations")

    def run(stage, text, pending=None):
        start = perf_counter()
        state = game.act(text, typed=True)
        elapsed = round((perf_counter() - start) * 1000, 3)
        event = state["events"][-1]
        if pending != state["pending"]:
            raise AssertionError((text, event["reply"], game.frame.mode))
        records.append(dict(stage=stage, ms=elapsed, keys=len(game.steps), mode=game.frame.mode))
        return event["reply"]

    def finish():
        from test_real import finish_messages

        finish_messages(game)

    turn = game.frame.stats["turn"]
    run("status", "状态")
    run("inventory", "看看背包")
    run("look", "看脚下")
    finish()
    run("look_again", "看脚下")
    finish()
    run("stash_request", "把口粮放进麻袋", "confirm")
    if game.frame.stats["turn"] != turn:
        raise AssertionError("Unexpected turn before confirmation")
    run("stash_confirm", "确定")
    finish()
    if rations():
        raise AssertionError("Rations were not stored")
    turn = game.frame.stats["turn"]
    view = run("inspect", "看看麻袋里有什么")
    if "口粮" not in view or game.frame.stats["turn"] != turn:
        raise AssertionError(view)
    run("take_request", "从麻袋里拿出口粮", "confirm")
    run("take_confirm", "确定")
    finish()
    if rations() != original:
        raise AssertionError("Items not restored")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--games", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.root.resolve()))
    os.environ["NH_FAST_TTY"] = "1"
    from test_real import isolated_game

    args.out.parent.mkdir(parents=True, exist_ok=True)
    times = defaultdict(list)
    with args.out.open("w") as file:
        for index in range(args.games):
            with isolated_game("archeologist") as game:
                result = measure(game)
                print(json.dumps(dict(index=index, result=result)), file=file, flush=True)
                for row in result:
                    times[row["stage"]].append(row["ms"])
    for stage, values in times.items():
        print(
            stage,
            len(values),
            round(statistics.median(values), 2),
            sorted(values)[math.ceil(len(values) * 0.95) - 1],
        )


if __name__ == "__main__":
    main()
