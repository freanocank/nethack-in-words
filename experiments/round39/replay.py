"""Cross-check a native gold walk in private vanilla games with autopickup on."""

from functools import partial
from unittest.mock import patch

import locate
import turn_watch
from experiments.round11.replay import check
from experiments.round15.replay import quiet
from experiments.round23.replay import reference
from experiments.round35.replay import confirm
from experiments.round36 import replay

CLIENT = partial(replay.CLIENT, spoken_walk=True, stair_walk=True, gold_walk=True)


def prepare(g, row):
    cells = locate.cells(g.frame, "gold")
    if len(cells) != 1:
        return "no_unique_target"
    if turn_watch.reason(g.frame):
        return "unsafe"
    x, y = row["goal"] = cells[0]
    f = g.frame
    row["origin"] = [f.x, f.y]
    row["money"] = f.stats["gold"]
    row["detail"] = reference(g, (x, y))
    toggle = g.press("@")
    check(
        toggle.mode == "play"
        and toggle.message.startswith("Autopickup: ON")
        and toggle.stats == f.stats,
        "autopickup",
    )
    row["setting"] = toggle.message
    side = ("左" if x < f.x else "右" if x > f.x else "") + (
        "上" if y < f.y else "下" if y > f.y else ""
    )
    row["text"] = f"走到{side}方的金币，有怪就停"
    return ""


def trial(g, row):
    if reason := prepare(g, row):
        return reason
    state, event = quiet(g, row, "request", row["text"])
    if not state["pending"]:
        row["reason"] = event["reply"]
        return "refused"
    path = event["path"]
    check(
        path["goal"] == path["points"][-1] == row["goal"]
        and state["pending"] == "route_walk"
        and "不拾取" in event["reply"],
        "target",
    )
    row["preview"] = event["reply"]
    check(not quiet(g, row, "cancel", "取消")[0]["pending"], "cancel")
    check(not quiet(g, row, "stale", "确定")[0]["pending"] and not g.walk_plan, "stale")
    state, event = quiet(g, row, "request", row["text"])
    check(state["pending"] == "route_walk" and event["path"] == path, "reoffer")
    if 1 < len(path["points"]) <= 20:
        replay.revise(g, row, path, "先走一格看看", 1)
        replay.revise(g, row, path, "整段都走完吧", len(path["points"]))
    result = confirm(g, row, path, 20, gold=True)
    if result == "arrived":
        before = g.frame
        row["money_after"] = before.stats["gold"]
        check(row["money_after"] == row["money"], "picked_up")
        floor = g.press(":")
        row["floor"] = floor.message
        check(
            floor.stats == before.stats and "gold piece" in floor.message,
            "missing_gold",
        )
    return result


if __name__ == "__main__":
    with patch.object(replay, "CLIENT", CLIENT):
        replay.main(trial)
