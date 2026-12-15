"""Verify spoken updates against the tty in disposable stock games."""

import argparse
import json
import os
from functools import partial
from unittest.mock import patch

import nhtty
from experiments.round11.replay import check
from experiments.round15.replay import preview, quiet
from experiments.round35.replay import WALK, confirm
from experiments.round36 import replay, terrain


def trial(g, row):
    path = preview(g, row)
    if not path or len(path["points"]) < 3:
        return "short"
    state, event = quiet(g, row, "offer", WALK)
    if not state["pending"]:
        row["reason"] = event["reply"]
        return "refused"
    row["path"] = path
    reports = (
        "看上去只需走一格",
        "我喜欢先走一步看看",
        "刚决定先走两格",
        "我上局也是先走三步",
    )
    text = reports[row["index"] % len(reports)]
    state, event = quiet(g, row, "narrative", text)
    check(
        not state["pending"] and not g.walk_plan and not event["reviewable"],
        "accepted_report",
    )
    check(not quiet(g, row, "stale", "确定")[0]["pending"], "reused")
    check(preview(g, row, tuple(path["goal"])) == path, "changed")
    check(quiet(g, row, "offer", WALK)[0]["pending"] == "route_walk", "missing_offer")
    replay.revise(g, row, path, "我想先走一个格子", 1)
    replay.revise(g, row, path, "给我改到三步呗", 3)
    replay.revise(g, row, path, "少往前走一步好了", 2)
    replay.revise(g, row, path, "先走一半吧", 1)
    replay.revise(g, row, path, "多往前走一格", 2)
    return confirm(g, row, path, 2)


def spoken(g, row, path, text, n):
    check(text in ("先只走一步", "走完剩下的路线"), "unexpected_stair_edit")
    replay.revise(g, row, path, "先走一格看看" if n == 1 else "整段都走完吧", n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=36)
    p.add_argument("--stairs", action="store_true")
    args = p.parse_args()
    os.environ["NH_FAST_TTY"] = "1"
    with patch.object(replay, "CLIENT", partial(replay.CLIENT, spoken_walk=True)):
        if args.stairs:
            with (
                patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}),
                patch.object(terrain, "revise", spoken),
            ):
                result = replay.run(
                    args.games, partial(terrain.trial, target=">"), "tourist"
                )
        else:
            result = replay.run(args.games, trial)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if (
        not result["moves"]
        or result["results"]["failure"]
        or args.stairs
        and not result["results"]["arrived"]
    ):
        raise SystemExit(1)
