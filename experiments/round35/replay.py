"""Walk out and request the exposed upstairs in isolated vanilla dungeons."""

import argparse
import json
import os
import re
from collections import Counter
from functools import partial
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round15.replay import act, direction, preview, quiet
from experiments.round32.replay import visible
from nhtty import DIRECTIONS
from test_real import isolated_game

WALK = "沿路线走到终点，有怪就停"
BACK = "沿路线走到上楼梯，遇到怪就停"
LIMIT = "沿路线走两步，有怪就停"


def confirm(g, row, path, limit, *, gold=False, collect=False):
    start = g.frame
    channel = g.tty.control()
    send = channel.send
    sent = []
    floor_keys = []
    looks = []
    points = list(map(tuple, path["points"][:limit]))
    step = None
    record = dict(path=points, keys=sent, details=looks, turn=start.stats["turn"])
    row["walks"].append(record)

    def guard(value):
        nonlocal step
        i, phase = divmod(len(sent), 4)
        f = g.frame
        if collect and i == len(points):
            check(not g.pending and g.walk_plan is None, "unexpected_approval")
            if not floor_keys:
                check(
                    value == ":"
                    and (f.x, f.y) == tuple(path["goal"])
                    and f.mode == "play"
                    and not f.message
                    and not visible(f)
                    and f.stats == {**start.stats, "turn": start.stats["turn"] + i}
                    and g.tty.read().snapshot() == f.snapshot(),
                    "unsafe_floor_read",
                )
            else:
                check(
                    floor_keys == [":"]
                    and value == " "
                    and f.mode == "more"
                    and "Things that are here:" in f.view,
                    "unexpected_floor_page",
                )
            floor_keys.append(value)
            record["floor_keys"] = floor_keys
            send(value)
            return
        check(i < len(points) and not g.pending and g.walk_plan is None, "overrun")
        p = points[i]
        origin = (start.x, start.y) if not i else points[i - 1]
        if phase == 0:
            step = f
            check(not i or not f.message, "new_message")
            check(not visible(f) and not f.dead and f.mode == "play", "unsafe_start")
            check(
                f.stats == {**start.stats, "turn": start.stats["turn"] + i},
                "status_changed",
            )
            check(
                (f.x, f.y) == origin and p not in set(map(tuple, f.pets or [])),
                "blocked",
            )
        key = DIRECTIONS[direction(step, p)]
        pile = gold and p == tuple(path["goal"]) and i == len(points) - 1
        move = "m" + key if pile else key
        check(value == (";", key, ";", move)[phase], "unexpected_key")
        check(
            f.stats == step.stats
            and f.rows[1:] == step.rows[1:]
            and f.pets == step.pets,
            "changed",
        )
        check((f.x, f.y) == (p if phase == 2 else origin), "cursor")
        if phase == 1:
            check(f.mode == "prompt", "not_glance")
        if phase == 2:
            looks.append(f.message)
        if phase == 3:
            check(f.mode == "play" and g.tty.read().snapshot() == f.snapshot(), "stale")
            expected = {
                ".": {"floor of a room"},
                "<": {"staircase up", "branch staircase up"},
                ">": {"staircase down", "branch staircase down"},
                "#": {"corridor", "lit corridor", "dark corridor"},
            }
            if pile:
                check(
                    f.cell(*p) == "$"
                    and re.fullmatch(
                        r"(a gold piece|([1-9][0-9]*|some) gold pieces)", looks[-1]
                    ),
                    "invalid_pile",
                )
                expected["$"] = {looks[-1]}
            check(
                looks[-1] in expected.get(f.cell(*p), ()) and looks[-1] in f.message,
                "unverified_tile",
            )
            check(
                not visible(f) and (f.cell(*p) not in "<>" or p == tuple(path["goal"])),
                "not_safe",
            )
        sent.append(value)
        send(value)

    with patch.object(channel, "send", guard):
        state, event = act(g, row, "confirm", "确定")
    end = g.frame
    record.update(
        reply=event["reply"],
        message=end.message,
        end=[end.x, end.y],
        turn_after=end.stats.get("turn"),
    )
    check(
        sent + floor_keys == [s["key"] for s in g.steps]
        and (
            not state["pending"]
            or (collect and floor_keys and state["pending"] == "ground_pickup")
        )
        and not event["reviewable"],
        "trace",
    )
    check(sent and len(sent) <= len(points) * 4 and not set(sent) & set("<>"), "limit")
    if end.mode != "play" or end.dead:
        return "prompt"
    count, phase = divmod(len(sent), 4)
    check(end.stats["depth"] == start.stats["depth"], "level_changed")
    check(end.stats["turn"] == start.stats["turn"] + count, "turns")
    if count:
        check((end.x, end.y) == points[count - 1], "wrong_destination")
    if collect and state["pending"]:
        check(
            quiet(g, row, "duplicate", "确定")[0]["pending"] == "ground_pickup",
            "duplicate_pickup",
        )
    else:
        check(not quiet(g, row, "duplicate", "确定")[0]["pending"], "duplicate")
    if phase:
        return "inspection"
    if count == len(path["points"]):
        return "arrived"
    if visible(end):
        return "creature"
    if end.message:
        return "message"
    if count == limit:
        return "limit"
    check(
        "停" in record["reply"]
        or "宠物" in record["reply"]
        or "变化" in record["reply"]
        or "危险" in record["reply"],
        "unexpected_stop",
    )
    return "obstructed"


def trial(g, row):
    check(not quiet(g, row, "no_path", WALK)[0]["pending"], "missing_path")
    path = preview(g, row)
    if not path:
        return "no_path"
    row["path"] = path
    check(not quiet(g, row, "opposite", BACK)[0]["pending"], "wrong_endpoint")
    path = preview(g, row, tuple(path["goal"]))
    limited = row["index"] % 3 == 0
    request = LIMIT if limited else WALK
    state, event = quiet(g, row, "offer", request)
    row["offer"] = event["reply"]
    if not state["pending"]:
        return "refused"
    check(
        state["pending"] == "route_walk"
        and event["path"] == path
        and not event["reviewable"],
        "proposal",
    )
    check(not quiet(g, row, "cancel", "取消")[0]["pending"], "cancel")
    check(not quiet(g, row, "duplicate", "确定")[0]["pending"], "reused")
    path = preview(g, row, tuple(path["goal"]))
    check(quiet(g, row, "offer", request)[0]["pending"] == "route_walk", "new_offer")
    outcome = confirm(g, row, path, 2 if limited else 20)
    if outcome not in ("arrived", "limit"):
        return outcome
    state, event = quiet(g, row, "up_preview", "到上楼梯怎么走")
    if "path" not in event:
        return outcome
    back = event["path"]
    check(g.frame.cell(*back["goal"]) == "<", "not_stairs")
    capped = row["index"] % 2 == 1
    request = "顺着这条路径走到上楼梯，遇怪就停，最多两步" if capped else BACK
    row["return_request"] = request
    state, event = quiet(g, row, "up_offer", request)
    if state["pending"] == "route_walk":
        row["back"] = confirm(g, row, back, 2 if capped else 20)
    else:
        row["back"] = "refused"
    return outcome


def run(n):
    rows = []
    for i in range(n):
        row = dict(index=i, ms={}, inspections=[], walks=[])
        rows.append(row)
        try:
            with (
                patch(
                    "test_real.Adventure",
                    partial(
                        Adventure,
                        route_steps=True,
                        watch_turns=True,
                        dialogue_mode=True,
                    ),
                ),
                isolated_game() as g,
            ):
                row["result"] = trial(g, row)
        except Exception as e:
            row.update(result="failure", error=repr(e)[:220])
    times = [x for row in rows for x in row["ms"].get("confirm", [])]
    return dict(
        results=Counter(row["result"] for row in rows),
        back=Counter(row["back"] for row in rows if "back" in row),
        moves=sum(len(w["keys"]) // 4 for row in rows for w in row["walks"]),
        ms=timing(times) if times else {},
        trials=rows,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=48)
    os.environ["NH_FAST_TTY"] = "1"
    data = run(p.parse_args().games)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if not data["moves"] or data["results"]["failure"]:
        raise SystemExit(1)
