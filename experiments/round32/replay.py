"""Observe bounded search and wait in disposable vanilla sessions."""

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
from test_real import isolated_game

NEGATIVES = (
    "搜两遍，有怪也不要停",
    "等五回合，看到怪就停吗",
    "搜五遍，有怪就停再往右走",
    "有怪就停，一直等",
)


def visible(frame):
    pets = set(map(tuple, frame.pets or []))
    return [
        (x, y, c)
        for y in range(1, 22)
        for x, c in enumerate(frame.at(y)[:79])
        if (x, y) != (frame.x, frame.y)
        and (x, y) not in pets
        and (c in "@:;~&,'" or c.isalpha())
    ]


def attempt(game, text, target="", limit=0):
    start = game.frame
    channel = game.tty.control()
    send = channel.send
    keys = []

    def guarded(key):
        f = game.frame
        check(key == target and len(keys) < limit, "unexpected_key")
        check(f.mode == "play" and not f.dead and not visible(f), "bad_scene")
        check(
            (f.x, f.y) == (start.x, start.y) and not f.stats["effects"],
            "moved_or_affected",
        )
        check(
            f.stats == {**start.stats, "turn": start.stats["turn"] + len(keys)},
            "status_changed",
        )
        check(not keys or not f.message, "message")
        check(game.tty.read().snapshot() == f.snapshot(), "stale")
        keys.append(key)
        send(key)

    t = perf_counter()
    with patch.object(channel, "send", guarded):
        result = game.act(text, typed=True)
    elapsed = (perf_counter() - t) * 1000
    event = result["events"][-1]
    check(not event["timing"]["model_ms"] and not event["model"], "model_called")
    check([a["key"] for a in game.steps] == keys, "key_trace")
    if not keys:
        check(start.snapshot() == game.frame.snapshot(), "changed_without_keys")
    return dict(
        text=text,
        keys=keys,
        ms=round(elapsed, 3),
        reply=event["reply"],
        turn=game.frame.stats.get("turn"),
        message=game.frame.message,
        pending=result["pending"],
    )


def trial(game, row, limit):
    start = game.frame
    check(
        game.tty.persistent and start.mode == "play" and start.stats["turn"] > 0,
        "not_ready",
    )

    def say(*args):
        entry = attempt(game, *args)
        row["actions"].append(entry)
        return entry

    verb = row["verb"]
    key, text = {
        "search": ("s", f"搜{limit}次，有怪就停"),
        "wait": (".", f"有怪就停，原地等{limit}个回合"),
    }[verb]
    row["initial"] = visible(start)
    for bad in NEGATIVES:
        check(not say(bad)["pending"], "bad_proposal")
    proposal = say(text)
    if row["initial"]:
        check(
            not proposal["pending"] and "疑似生物" in proposal["reply"], "did_not_stop"
        )
        return "already_visible"
    check(proposal["pending"] == "confirm", "missing_offer")
    for abort in ("取消", "确定，再走一步"):
        check(not say(abort)["pending"], "retained")
        check(not say("确定")["pending"], "reconfirmed")
        check(say(text)["pending"] == "confirm", "missing_second_offer")
    event = say("确定", key, limit)
    end = game.frame
    check(0 < len(event["keys"]) <= limit and not game.pending, "missing_keys")
    if end.mode != "play":
        return "prompt"
    check(end.stats["turn"] - start.stats["turn"] == len(event["keys"]), "turn_count")
    check((end.x, end.y) == (start.x, start.y), "position")
    row["final"] = visible(end)
    check(not say("确定")["pending"], "duplicate")
    if row["final"]:
        return "appeared"
    if end.message:
        return "message"
    if end.stats != {**start.stats, "turn": end.stats["turn"]}:
        return "status"
    check(len(event["keys"]) == limit, "early_end")
    return "limit"


def run(n, limit=10):
    rows = []
    for i in range(n):
        row = dict(index=i, verb=("search", "wait")[i % 2], actions=[])
        rows.append(row)
        try:
            with (
                patch(
                    "test_real.Adventure",
                    partial(Adventure, watch_turns=True, dialogue_mode=True),
                ),
                isolated_game() as game,
            ):
                row["result"] = trial(game, row, limit)
        except Exception as e:
            row.update(result="failure", error=str(e)[:300])
    actions = [a for r in rows for a in r["actions"]]
    return dict(
        results={
            op: Counter(r["result"] for r in rows if r["verb"] == op)
            for op in ("search", "wait")
        },
        no_key=sum(not a["keys"] for a in actions),
        negative=sum(a["text"] in NEGATIVES and not a["keys"] for a in actions),
        sent=Counter(k for a in actions for k in a["keys"]),
        ms=timing([a["ms"] for a in actions if a["keys"]]),
        trials=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=40)
    p.add_argument("--limit", type=int, choices=range(1, 21), default=10)
    os.environ["NH_FAST_TTY"] = "1"
    args = p.parse_args()
    data = run(args.games, args.limit)
    print(json.dumps(data, indent=2, ensure_ascii=False))
    if not data["sent"] or any(r["result"] == "failure" for r in data["trials"]):
        raise SystemExit(1)
