"""Verify rest in disposable stock games, including the stop before each write."""

import argparse
import json
import os
from collections import Counter
from functools import partial
from time import perf_counter
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round32.replay import attempt, visible
from experiments.round33.fixture import prepare
from test_real import isolated_game


def trial(game, row, *, full_text="原地休息到满血", negatives=()):
    def no_key(text, offer=False):
        event = attempt(game, text)
        row["actions"].append(event)
        check(
            event["pending"] == "confirm" if offer else not event["pending"],
            "unexpected_offer",
        )

    for text in ("原地休息到满血", "喝药把血回满", "等到满血再走一步"):
        no_key(text)
    if skip := prepare(game, row):
        return skip
    start = game.frame
    hp = start.stats["hp"]
    maximum = start.stats["maxhp"]
    cap = 1 if row["kind"] == "cap" else 20
    goal = hp + 1 if row["kind"] == "point" else maximum
    text = {
        "point": f"等到{goal}点血",
        "cap": "最多等一回合，满血就停",
        "full": full_text,
    }[row["kind"]]
    row.update(hp=[hp], maxhp=maximum, goal=goal, cap=cap, start=start.stats["turn"])
    for negative in negatives:
        no_key(negative)
    no_key(f"等到{hp}点血")
    no_key(f"等到{maximum + 1}点血")
    no_key(text, True)
    no_key("取消")
    no_key("确定")
    no_key(text, True)
    channel = game.tty.control()
    send = channel.send
    keys = row["keys"]

    def guarded(key):
        f = game.frame
        current = f.stats["hp"]
        check(key == "." and len(keys) < cap, "unexpected_key")
        check(f.mode == "play" and not f.dead and not visible(f), "unsafe_map")
        check(row["hp"][-1] <= current < goal, "hp_bound")
        check(
            (f.x, f.y) == (start.x, start.y) and not f.stats["effects"],
            "moved_or_affected",
        )
        check(
            f.stats
            == {**start.stats, "hp": current, "turn": start.stats["turn"] + len(keys)},
            "status",
        )
        check(not keys or not f.message, "message")
        check(game.tty.read().snapshot() == f.snapshot(), "stale")
        if keys:
            row["hp"].append(current)
        keys.append(key)
        send(key)

    t = perf_counter()
    with patch.object(channel, "send", guarded):
        result = game.act("确定", typed=True)
    end = game.frame
    event = result["events"][-1]
    row.update(
        ms=round((perf_counter() - t) * 1000, 3),
        reply=event["reply"],
        message=end.message,
        turn=end.stats.get("turn"),
    )
    check(not event["timing"]["model_ms"] and not event["model"], "model_called")
    check(keys and [a["key"] for a in game.steps] == keys and not game.pending, "trace")
    if end.mode != "play" or end.dead:
        return "prompt"
    row["hp"].append(end.stats["hp"])
    check(row["turn"] - row["start"] == len(keys), "turn_count")
    no_key("确定")
    if visible(end):
        return "appeared"
    if end.message:
        return "message"
    if row["hp"][-1] < row["hp"][-2] or end.stats != {
        **start.stats,
        "turn": row["turn"],
        "hp": row["hp"][-1],
    }:
        return "status"
    if row["hp"][-1] >= goal:
        check("达到目标" in row["reply"], "goal_receipt")
        return "target"
    check(len(keys) == cap and "上限" in row["reply"], "early_end")
    return "limit"


def run(n, *, requests=(), negatives=()):
    rows = []
    kinds = ("full",) if requests else ("full", "point", "cap")
    for i in range(n):
        row = dict(index=i, kind=kinds[i % len(kinds)], setup=[], actions=[], keys=[])
        rows.append(row)
        try:
            with (
                patch(
                    "test_real.Adventure",
                    partial(Adventure, watch_turns=True, dialogue_mode=True),
                ),
                isolated_game() as game,
            ):
                row["result"] = (
                    trial(
                        game,
                        row,
                        full_text=requests[i % len(requests)],
                        negatives=negatives,
                    )
                    if requests
                    else trial(game, row)
                )
        except Exception as e:
            row.update(result="failure", error=repr(e)[:250])
    times = [r["ms"] for r in rows if "ms" in r]
    return dict(
        results={
            k: Counter(r["result"] for r in rows if r["kind"] == k) for k in kinds
        },
        no_key=sum(len(r["actions"]) for r in rows),
        sent=sum(len(r["keys"]) for r in rows),
        ms=timing(times) if times else {},
        trials=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=72)
    os.environ["NH_FAST_TTY"] = "1"
    data = run(p.parse_args().games)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if not data["sent"] or any(r["result"] == "failure" for r in data["trials"]):
        raise SystemExit(1)
