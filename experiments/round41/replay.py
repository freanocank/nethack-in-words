"""Exercise the displayed order and a verbal direction on the same two live piles."""

from functools import partial
from unittest.mock import patch

import nhtty
from experiments.round11.replay import check
from experiments.round15.replay import quiet
from experiments.round35.replay import confirm
from experiments.round36 import replay
from experiments.round39.pairs import prepare
from experiments.round40.replay import CLIENT as BASE
from experiments.round40.replay import pickup

CLIENT = partial(BASE, gold_choice=True)


def trial(g, row):
    if reason := prepare(g, row):
        return reason
    natural, dropped, axis = row["natural"], row["dropped"], row["axis"]
    side = ("左右", "上下")[axis][int(natural[axis] > row["origin"][axis])]
    for i in range(2):
        state, event = quiet(g, row, "question", "去捡一枚金币")
        check(state["pending"] == "gold_choice" and not g.walk_plan, "guessed")
        shown = [[p["x"], p["y"]] for p in state["choices"]]
        check(
            shown == event["locate"]["cells"]
            and sorted(shown) == sorted([natural, dropped]),
            "markers",
        )
        row["shown"] = shown
        if not i:
            answer = f"第{shown.index(dropped) + 1}堆"
            row["ordinal"] = answer
            target = dropped
        else:
            answer = f"{side}边那堆"
            row["direction"] = answer
            target = natural
        state, event = quiet(g, row, "select", answer)
        if not state["pending"]:
            row["refusal"] = event["reply"]
            return "refused"
        path = event["path"]
        check(
            state["pending"] == "route_walk"
            and path["goal"] == target == path["points"][-1]
            and g.pending["intent"]["collect_count"] == 1,
            "wrong_target",
        )
        row.setdefault("proposals", []).append(event["reply"])
        if not i:
            check(not quiet(g, row, "cancel", "取消")[0]["pending"], "cancel")
            check(not quiet(g, row, "stale", "确定")[0]["pending"], "stale")
    result = confirm(g, row, path, 20, gold=True, collect=True)
    if result != "arrived":
        return result
    row["money"] = g.frame.stats["gold"]
    check(row["money"] == 0, "early_pickup")
    if not g.pending:
        return "floor_unverified"
    row["floor"] = g.frame.message
    check(
        g.pending["count"] == 1
        and g.pending["intent"].get("after_walk")
        and "gold piece" in row["floor"],
        "wrong_review",
    )
    return pickup(g, row)


if __name__ == "__main__":
    with (
        patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}),
        patch.object(replay, "CLIENT", CLIENT),
    ):
        replay.main(trial, "tourist")
