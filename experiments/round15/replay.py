"""Exercise explicit, single-use route confirmations in disposable offline games."""

import argparse
import json
import os
from collections import Counter, defaultdict, deque
from copy import deepcopy
from functools import partial
from time import perf_counter
from unittest.mock import patch

import route_guard
from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check
from experiments.round14.replay import LAST, inspect_floor, reference, verify_path
from experiments.round14.walk import DIRECTION, obstruction
from nhtty import DIR_CN, DIRECTIONS
from test_real import isolated_game

STEP = "沿路线走一步"
FLOOR = "floor of a room"
CANCEL = ("取消", "确认", "好", "确定走两步", "往右走一步")


def direction(frame, point):
    return DIRECTION[point[0] - frame.x, point[1] - frame.y]


def act(game, row, stage, text):
    start = perf_counter()
    state = game.act(text, typed=True)
    elapsed = (perf_counter() - start) * 1000
    row["ms"].setdefault(stage, []).append(round(elapsed, 4))
    event = state["events"][-1]
    check(event["model"] is None, "model_used")
    check(state["frame"] == game.tty.read().snapshot(), "stale_frame")
    return state, event


def quiet(game, row, stage, text):
    before = deepcopy(game.frame.snapshot())
    with patch.object(
        game.tty.control(), "send", side_effect=AssertionError(f"key_in_{stage}")
    ) as writer:
        state, event = act(game, row, stage, text)
        writer.assert_not_called()
    check(not game.steps and state["frame"] == state["map"] == before, stage)
    return state, event


def cleared(state, event):
    check(not state["step_direction"] and "path" not in event, "stale_preview")
    check(state["pending"] is None, "pending_not_cleared")


def preview(game, row, goal=None):
    original = deepcopy(game.frame)
    tiles, floor, distance, _ = reference(original)
    options = sorted(
        (p for p in distance if tiles[p] == "." and (not goal or p == goal)),
        key=distance.get,
        reverse=True,
    )
    for point in options:
        inspect_floor(game, original, point)
        detail = game.events[-1]["glance"]["detail"]
        row["inspections"].append(detail)
        if detail == FLOOR:
            break
    else:
        return None
    state, event = quiet(game, row, "preview", LAST)
    check(event["prediction"] == {"op": "path", "target": "last"}, "wrong_target")
    start = (original.x, original.y)
    verify_path(event, start, point, False, floor, distance)
    path = event["path"]
    first = path["points"][0]
    label = (
        ""
        if route_guard.before(original, first)
        else DIR_CN[direction(original, first)]
    )
    check(
        state["step_direction"] == label and not state["pending"], "preview_direction"
    )
    return path


def propose(game, row, path):
    state, event = quiet(game, row, "propose", STEP)
    point = path["points"][0]
    check(event["op"] == "route_step", "wrong_proposal")
    if reason := route_guard.before(game.frame, point):
        cleared(state, event)
        check(reason in event["reply"], "missing_refusal_reason")
        return reason
    name = DIR_CN[direction(game.frame, point)]
    check(state["pending"] == "route_step", "missing_consent")
    check(state["step_direction"] == name and name in event["reply"], "wrong_direction")
    check(event.get("path") == path, "proposal_changed_path")
    return ""


def confirm(game, row, path):
    """Check every native byte before forwarding it. Cursor and move keys coincide."""
    start = deepcopy(game.frame)
    point, *tail = path["points"]
    dest = tuple(point)
    name = direction(start, point)
    key = DIRECTIONS[name]
    channel = game.tty.control()
    send = channel.send
    sent = []
    record = {"point": point, "keys": sent, "turn_before": start.stats["turn"]}
    row["steps"].append(record)

    def guard(value):
        # The initial goal inspection already dismissed the native tutorial.
        i = len(sent)
        check(i < 4 and value == (";", key, ";", key)[i], "unexpected_key")
        check(not game.pending and game.walk_plan is None, "consent_not_consumed")
        f = game.frame
        check(f.rows[1:] == start.rows[1:] and f.pets == start.pets, "changed_in_look")
        check(f.stats == start.stats, "turn_or_status_changed_in_look")
        if i == 0:
            check(f.mode == "play" and f.fingerprint == start.fingerprint, "bad_start")
        elif i == 1:
            check(f.mode == "prompt" and (f.x, f.y) == (start.x, start.y), "not_cursor")
        elif i == 2:
            check((f.x, f.y) == dest and f.cell(*dest) == ".", "wrong_look_point")
            record["detail"] = f.message
        else:
            check(not row.get("doorway_only"), "movement_in_doorway_probe")
            check(record["detail"] == FLOOR and FLOOR in f.message, "not_floor")
            check(f.mode == "play" and (f.x, f.y) == (start.x, start.y), "not_back")
            check(
                not obstruction(f, dest) and not route_guard.before(f, dest), "blocked"
            )
        sent.append(value)
        send(value)

    with patch.object(channel, "send", side_effect=guard):
        state, event = act(game, row, "confirm", "确定")
    check(sent == [s["key"] for s in game.steps], "key_log_mismatch")
    check(event["op"] == "route_step" and not state["pending"], "not_confirmed")
    new = game.frame
    record.update(
        turn_after=new.stats.get("turn"),
        cursor=[new.x, new.y],
        reply=event["reply"],
        message=new.message,
    )
    if record.get("detail") != FLOOR:
        check(len(sent) == 3 and new.stats == start.stats, "moved_without_floor")
        check((new.x, new.y) == (start.x, start.y), "moved_without_floor")
        cleared(state, event)
        return "not_floor"
    check(len(sent) == 4, "missing_movement_key")
    row["moves"] += 1
    moved = new.mode == "play" and (new.x, new.y) == dest
    if moved:
        row["actual_steps"] += 1
    reason = route_guard.after(start, new, point)
    if not reason:
        check(moved and new.stats["turn"] == start.stats["turn"] + 1, "bad_motion")
        if tail:
            reason = route_guard.before(new, tail[0])
    if reason or not tail:
        cleared(state, event)
        check((reason or "已到达目标") in event["reply"], "wrong_stop_reason")
        return reason or "arrived"
    check(event.get("path") == {**path, "points": tail}, "wrong_remainder")
    label = DIR_CN[direction(new, tail[0])]
    check(state["step_direction"] == label, "wrong_next_direction")
    return ""


def try_doorway(game, row, inspected=None):
    """Look for one natural counterexample to treating every adjacent dot as floor."""
    f = game.frame
    for dx, dy in DIRECTION:
        point = x, y = f.x + dx, f.y + dy
        if route_guard.before(f, point):
            continue
        if inspected is None and not (
            f.cell(x - 1, y) == f.cell(x + 1, y) == "-"
            or f.cell(x, y - 1) == f.cell(x, y + 1) == "|"
        ):
            continue
        inspect_floor(game, f, point)
        detail = game.events[-1]["glance"]["detail"]
        if inspected is not None:
            inspected[detail] += 1
        if detail != "doorway":
            continue
        probe = row["doorway_probe"] = {
            "ms": {},
            "steps": [],
            "doorway_only": True,
            "role": row["role"],
            "hero": [f.x, f.y],
        }
        _, event = quiet(game, probe, "preview", LAST)
        path = event["path"]
        check(path["points"] == [list(point)], "not_adjacent_doorway")
        check(not propose(game, probe, path), "no_doorway_prompt")
        check(confirm(game, probe, path) == "not_floor", "accepted_doorway")
        check(probe["steps"][0]["detail"] == "doorway", "wrong_doorway_inspection")
        cleared(*quiet(game, probe, "repeat_at_stop", "确定"))
        return True
    return False


def doorway_only(games):
    """Separately scan adjacent dots without walking or adding to the main cohort."""
    inspected = Counter()
    row = {}
    for i in range(games):
        row = {"role": ROLES[i % len(ROLES)]}
        factory = partial(Adventure, route_steps=True)
        with patch("test_real.Adventure", factory), isolated_game(row["role"]) as game:
            check(game.adviser is None and game.step_filter is None, "not_offline")
            if try_doorway(game, row, inspected):
                break
    return {
        "games_scanned": i + 1,
        "inspections": inspected,
        "refusal": row.get("doorway_probe"),
    }


def trial(game, row, probes):
    check(game.route_steps and game.tty.persistent, "wrong_setup")
    check(game.adviser is None and game.step_filter is None, "not_offline")
    row["start"] = [game.frame.x, game.frame.y]
    cleared(*quiet(game, row, "no_preview", STEP))
    if probes["doorway"] and try_doorway(game, row):
        probes["doorway"] = False
    path = preview(game, row)
    if not path:
        return "no_reachable_floor"
    goal = tuple(path["goal"])
    row.update(goal=goal, planned_steps=len(path["points"]), path=path["points"])
    if probes["cancel"] and not route_guard.before(game.frame, path["points"][0]):
        text = probes["cancel"].popleft()
        check(not propose(game, row, path), "no_cancel_prompt")
        state, event = quiet(game, row, "cancel", text)
        cleared(state, event)
        check("取消" in event["reply"], "missing_cancel_reply")
        row["cancelled_with"] = text
        cleared(*quiet(game, row, "stale_consent", "确定"))
        cleared(*quiet(game, row, "cancelled_plan", STEP))
        check(preview(game, row, goal) == path, "cancel_changed_route")

    while path["points"]:
        if reason := propose(game, row, path):
            return reason
        reason = confirm(game, row, path)
        if reason:
            if game.frame.mode == "play":
                cleared(*quiet(game, row, "repeat_at_stop", "确定"))
            return reason
        path = {**path, "points": path["points"][1:]}
        if probes["mid"]:
            # Exercise a double submit with a live remaining path once. Do not
            # silently follow a different route if the new preview has changed.
            probes["mid"] = False
            cleared(*quiet(game, row, "repeat_mid_route", "确定"))
            if preview(game, row, goal) != path:
                return "repreview_changed"
    raise AssertionError("missing_stop")


def run(games):
    rows = []
    times = defaultdict(list)
    probes = {"cancel": deque(CANCEL), "mid": True, "doorway": True}
    factory = partial(Adventure, route_steps=True)
    for i in range(games):
        role = ROLES[i % len(ROLES)]
        row = {
            "game": i + 1,
            "role": role,
            "ms": {},
            "steps": [],
            "moves": 0,
            "actual_steps": 0,
            "inspections": [],
        }
        try:
            with patch("test_real.Adventure", factory), isolated_game(role) as game:
                row["outcome"] = trial(game, row, probes)
                row["reached"] = game.frame.mode == "play" and (
                    game.frame.x,
                    game.frame.y,
                ) == row.get("goal")
        except Exception as exc:  # noqa: BLE001 - preserve failures and partial traces
            row.update(outcome="error", error=f"{type(exc).__name__}: {str(exc)[:180]}")
        rows.append(row)
        for stage, durations in row["ms"].items():
            times[stage].extend(durations)
    return {
        "games": games,
        "planned": sum("goal" in r for r in rows),
        "reached": sum(bool(r.get("reached")) for r in rows),
        "stopped_on_arrival": Counter(
            r["outcome"] for r in rows if r.get("reached") and r["outcome"] != "arrived"
        ),
        "doorway_refusals": sum(
            "doorway_probe" in r and "error" not in r for r in rows
        ),
        "outcomes": Counter(r["outcome"] for r in rows),
        "by_role": {
            role: Counter(r["outcome"] for r in rows if r["role"] == role)
            for role in ROLES
        },
        "cancelled_with": [r["cancelled_with"] for r in rows if "cancelled_with" in r],
        "inspections": Counter(d for r in rows for d in r["inspections"]),
        "confirmed_inspections": Counter(
            s.get("detail") for r in rows for s in r["steps"]
        ),
        "planned_steps": sum(r.get("planned_steps", 0) for r in rows),
        "movement_keys": sum(r["moves"] for r in rows),
        "actual_steps": sum(r["actual_steps"] for r in rows),
        "timing_ms": {stage: timing(values) for stage, values in times.items()},
        "failures": [r["game"] for r in rows if "error" in r],
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    parser.add_argument(
        "--doorway-only",
        action="store_true",
        help="Stop at the first adjacent doorway, without walking",
    )
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = doorway_only(args.games) if args.doorway_only else run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("failures"):
        raise SystemExit(1)
