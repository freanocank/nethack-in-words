"""Use the Tourist fixture, with no intervening map click or route request."""

import os
from functools import partial
from unittest.mock import patch

import nhtty
from experiments.round11.replay import check
from experiments.round15.replay import quiet
from experiments.round35.replay import confirm
from experiments.round36 import replay, terrain
from experiments.round38.replay import DOWN


def review(g, row):
    check(not g.pending and not g.walk_plan and not g.path_info, "existing_path")
    if not row["setup"]:
        # The independent byte guard expects the one-time tutorial to be dismissed.
        return "no_setup"
    state, event = quiet(g, row, "request", DOWN)
    row["preview"] = event["reply"]
    if not state["pending"]:
        return "refused"
    shown = event["path"]
    check(
        state["pending"] == "route_walk"
        and not event["reviewable"]
        and shown["goal"] == list(row["goal"]) == shown["points"][-1]
        and "下楼梯" in event["reply"]
        and 1 <= len(shown["points"]) <= 3,
        "wrong_destination",
    )
    if len(shown["points"]) > 1:
        replay.revise(g, row, shown, "先走一格看看", 1)
        replay.revise(g, row, shown, "整段都走完吧", len(shown["points"]))
    return confirm(g, row, shown, 20)


if __name__ == "__main__":
    options = nhtty.OPT
    if os.getenv("NH_TEST_NO_PET") == "1":
        options += ",pettype:none"
    with (
        patch.object(nhtty, "OPT", options),
        patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}),
        patch.object(
            replay, "CLIENT", partial(replay.CLIENT, spoken_walk=True, stair_walk=True)
        ),
    ):
        replay.main(partial(terrain.trial, target=">", review=review), "tourist")
