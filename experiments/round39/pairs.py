"""Separate a naturally spawned pile from a Tourist's money in a private game."""

from unittest.mock import patch

import locate
import nhtty
import route_preview
import turn_watch
from experiments.round11.replay import check
from experiments.round15.replay import quiet
from experiments.round23.replay import reference
from experiments.round35.replay import confirm
from experiments.round36 import replay
from experiments.round39.replay import CLIENT


def prepare(g, row):
    f = g.frame
    cells = locate.cells(f, "gold")
    if len(cells) != 1 or turn_watch.reason(f):
        return "no_candidate"
    natural = cells[0]
    dropped = [f.x, f.y]
    plan = route_preview.plan(f, *natural, guarded=True)
    if not 2 <= len(plan.points) <= 20:
        return "no_setup"
    # Require a clean separation on at least one axis after the first step.
    axis = next(
        (
            i
            for i in (0, 1)
            if (natural[i] - plan.points[0][i]) * (dropped[i] - plan.points[0][i]) < 0
        ),
        None,
    )
    if axis is None:
        return "no_axis"
    row.update(natural=natural, dropped=dropped, amount=f.stats["gold"])
    reference(g, natural)
    prompt = g.press("d")
    check(
        prompt.mode == "item"
        and prompt.prompt.startswith("What do you want to drop? [$"),
        "drop_prompt",
    )
    floor = g.press("$")
    row["drop_message"] = floor.message
    amount = "a gold piece" if row["amount"] == 1 else f"{row['amount']} gold pieces"
    check(
        floor.mode == "play"
        and floor.message == f"You drop {amount}."
        and floor.stats["gold"] == 0,
        "drop",
    )
    if turn_watch.reason(floor):
        return "unsafe"
    state, event = quiet(g, row, "setup", "走到金币，最多一步，有怪就停")
    if not state["pending"]:
        return "no_step"
    check(
        event["path"]["goal"] == natural
        and event["path"]["points"][0] == list(plan.points[0]),
        "setup_changed",
    )
    result = confirm(g, row, event["path"], 1)
    row["setup"] = row["walks"].pop()
    if result != "limit":
        return "setup_interrupted"
    if sorted(locate.cells(g.frame, "gold")) != sorted([natural, dropped]):
        return "hidden"
    row["origin"] = [g.frame.x, g.frame.y]
    row["axis"] = axis
    return ""


def trial(g, row):
    if reason := prepare(g, row):
        return reason
    natural, dropped, axis = row["natural"], row["dropped"], row["axis"]
    state, event = quiet(g, row, "ambiguous", "走到金币，有怪就停")
    check(
        not state["pending"] and not g.walk_plan and "2 堆" in event["reply"], "guessed"
    )
    row["rejection"] = event["reply"]
    check(not quiet(g, row, "stale", "确定")[0]["pending"], "stale")
    origin = row["origin"]
    side = ("左右", "上下")[axis][int(natural[axis] > origin[axis])]
    row["text"] = f"走到{side}边那堆金币，有怪就停"
    state, event = quiet(g, row, "request", row["text"])
    if not state["pending"]:
        return "refused"
    check(
        event["path"]["goal"] == natural and state["pending"] == "route_walk", "target"
    )
    row["preview"] = event["reply"]
    result = confirm(g, row, event["path"], 20, gold=True)
    if result == "arrived":
        check(g.frame.stats["gold"] == 0 and g.frame.cell(*dropped) == "$", "pickup")
        row["floor"] = g.press(":").message
        check("gold piece" in row["floor"], "missing")
    return result


if __name__ == "__main__":
    with (
        patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}),
        patch.object(replay, "CLIENT", CLIENT),
    ):
        replay.main(trial, "tourist")
