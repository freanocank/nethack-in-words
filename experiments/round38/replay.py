"""Walk away from spawn in a temporary game, then ask to return with no preview."""

from functools import partial
from unittest.mock import patch

from experiments.round11.replay import check
from experiments.round15.replay import preview, quiet
from experiments.round35.replay import confirm
from experiments.round36 import replay

UP = "回到上楼梯，有怪就停"
DOWN = "走到下楼梯，有怪就停"


def prepare(g, row):
    origin = [g.frame.x, g.frame.y]
    row["origin"] = origin
    state, event = quiet(g, row, "missing", UP)
    check(not state["pending"] and not g.walk_plan, "walk_to_hidden_stairs")
    path = preview(g, row)
    if not path:
        return "no_path"
    state, event = quiet(g, row, "setup", "沿路线走四步，有怪就停")
    if not state["pending"]:
        return "unsafe"
    row["out"] = confirm(g, row, path, min(4, len(path["points"])))
    row["setup"] = row["walks"].pop()
    if row["out"] not in ("arrived", "limit"):
        return "interrupted"
    if g.frame.cell(*origin) != "<":
        return "no_stairs"
    check(not g.pending and not g.walk_plan, "stale")
    return ""


def trial(g, row):
    if issue := prepare(g, row):
        return issue
    for text in ("我刚才走到上楼梯，有怪就停了", "回到上楼梯，有怪就停，再上去"):
        state, event = quiet(g, row, "reject", text)
        check(
            not state["pending"] and not event["reviewable"] and not g.walk_plan,
            "false_positive",
        )
    state, event = quiet(g, row, "request", UP)
    if not state["pending"]:
        row["reason"] = event["reply"]
        return "refused"
    shown = event["path"]
    check(
        not event["reviewable"]
        and shown["goal"] == row["origin"]
        and shown["points"][-1] == row["origin"]
        and state["pending"] == "route_walk"
        and "上楼梯" in event["reply"]
        and state["walk_length"] == min(20, len(shown["points"])),
        "bad_preview",
    )
    row["preview"] = event["reply"]
    check(not quiet(g, row, "cancel", "取消")[0]["pending"], "cancel")
    check(
        not quiet(g, row, "stale", "确定")[0]["pending"] and not g.walk_plan, "reused"
    )
    state, event = quiet(g, row, "request", UP)
    check(state["pending"] == "route_walk" and event["path"] == shown, "reoffer")
    if len(shown["points"]) > 1:
        replay.revise(g, row, shown, "先走一格看看", 1)
        replay.revise(g, row, shown, "整段都走完吧", len(shown["points"]))
    return confirm(g, row, shown, 20)


if __name__ == "__main__":
    with patch.object(
        replay, "CLIENT", partial(replay.CLIENT, spoken_walk=True, stair_walk=True)
    ):
        replay.main(trial)
