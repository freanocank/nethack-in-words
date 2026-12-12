"""Test fixed previews one Chinese step at a time, only in disposable vanilla games."""

import argparse
import json
import os
from collections import Counter
from copy import deepcopy
from functools import partial
from statistics import median
from unittest.mock import patch

from adventure import Adventure
from experiments.round11.replay import ROLES, check
from experiments.round14.replay import (
    LAST,
    inspect_floor,
    read_only,
    reference,
    verify_path,
)
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from test_real import isolated_game

DIRECTION = {delta: name for name, delta in OFFSET.items()}


def status(game, initial):
    """Allow ordinary motion and changes in the displayed turn only."""
    frame = game.frame
    if frame.dead or frame.mode != "play" or game.pending or game.native_menu:
        return "prompt_or_ended"
    if game.tty.read().snapshot() != frame.snapshot():
        return "screen_changed"
    if frame.stats.get("effects") or frame.stats.get("hp") != initial.stats["hp"]:
        return "health_or_effect"
    if any(frame.stats.get(k) != v for k, v in initial.stats.items() if k != "turn"):
        return "status_changed"
    pets = {tuple(p) for p in frame.pets or ()}
    for dx, dy in OFFSET.values():
        p = frame.x + dx, frame.y + dy
        if p in pets or not (0 <= p[0] < 79 and 1 <= p[1] <= 21):
            continue
        glyph = frame.cell(*p)
        if glyph.isalpha() or glyph in {"@", "&", ":", ";", ",", "'", "^", "~", "}"}:
            return "nearby_danger"
    return None


def obstruction(frame, point):
    """Stop even for a new obstruction on a diagonal's flanking square."""
    x, y = point
    pets = {tuple(p) for p in frame.pets or ()}
    if point in pets:
        return "pet_in_path"
    if frame.cell(x, y) != ".":
        return "not_empty_floor"
    if x != frame.x and y != frame.y:
        corners = {(x, frame.y), (frame.x, y)}
        if corners & pets:
            return "pet_at_corner"
        if any(frame.cell(*p) != "." for p in corners):
            return "corner_blocked"
    return None


def one_step(game, point):
    """Fail closed at the tty boundary if the interpreter asks for any other input."""
    before = game.frame
    direction = DIRECTION[point[0] - before.x, point[1] - before.y]
    channel = game.tty.control()
    send = channel.send

    def guarded(key):
        check(writer.call_count == 1 and key == DIRECTIONS[direction], "unexpected_key")
        check(game.tty.read().snapshot() == before.snapshot(), "stale_before_send")
        check(not obstruction(before, point), "blocked_before_send")
        send(key)

    with patch.object(channel, "send", side_effect=guarded) as writer:
        state = game.act(f"往{DIR_CN[direction]}走一步", typed=True)
        writer.assert_called_once()
    event = state["events"][-1]
    check(
        event["prediction"] == {"op": "move", "direction": direction, "count": 1}
        and len(game.steps) == 1,
        "not_one_step",
    )


def trial(game, row):
    check(game.tty.persistent and game.routes and game.adviser is None, "wrong_setup")
    initial = deepcopy(game.frame)
    hero = (initial.x, initial.y)
    tiles, floor, distance, _ = reference(initial)
    candidates = sorted(
        (p for p in distance if tiles[p] == "."), key=distance.get, reverse=True
    )
    row.update(start=hero, turns=[initial.stats["turn"]], excluded=[])
    if not candidates:
        return "no_reachable_floor"
    # A '.' may actually be a doorway. Select the farthest confirmed room floor
    # before asking for a route. No reselection once any walk has begun.
    for goal in candidates:
        inspect_floor(game, initial, goal)
        detail = game.events[-1]["glance"]["detail"]
        if detail == "floor of a room":
            row.update(goal=goal, inspection=detail)
            break
        row["excluded"].append({"point": goal, "detail": detail})
    else:
        return "not_room_floor"
    event, _ = read_only(game, initial, LAST, "path")
    check(event["prediction"] == {"op": "path", "target": "last"}, "wrong_target")
    verify_path(event, hero, goal, False, floor, distance)
    points = [tuple(p) for p in event["path"]["points"]]
    row.update(path=points, planned_steps=len(points))
    if reason := status(game, initial):
        return reason

    for point in points:
        before = game.frame
        if reason := obstruction(before, point):
            row["blocked_at"] = point
            return reason
        # Confirm even an apparently clear dot immediately before stepping.
        inspect_floor(game, before, point)
        detail = game.events[-1]["glance"]["detail"]
        if detail != "floor of a room":
            row.update(blocked_at=point, detail=detail)
            return "not_room_floor_on_path"
        one_step(game, point)
        row["commands"] += 1
        after = game.frame
        row["turns"].append(after.stats.get("turn"))
        row["last_cursor"] = (after.x, after.y)
        reason = status(game, initial)
        if after.mode == "play" and row["last_cursor"] == point:
            row["actual_steps"] += 1
        if after.message:
            row["message"] = after.message
        if reason:
            return reason
        if row["last_cursor"] != point:
            return "position_mismatch"
        # A fast character can take another step within the same displayed turn.
        delta = after.stats["turn"] - before.stats["turn"]
        if delta != 1 and not (delta == 0 and row["role"] == "archeologist"):
            return "unexpected_turn_delta"
        if after.message:
            return "game_message"
    check(row["last_cursor"] == goal, "wrong_finish")
    return "arrived"


def reached(row):
    """A safety stop can coincide with the final step. Keep both observations."""
    return (
        bool(row.get("planned_steps"))
        and row["actual_steps"] == row["planned_steps"]
        and row.get("last_cursor") == row["goal"]
    )


def summarize(rows):
    routes = [r for r in rows if r.get("planned_steps")]
    lengths = [r["planned_steps"] for r in routes]
    arrivals = sum(reached(r) for r in routes)
    return {
        "games": len(rows),
        "planned": len(routes),
        "arrived": arrivals,
        "arrival_rate_all_starts": arrivals / len(rows) if rows else None,
        "arrival_rate_planned": arrivals / len(routes) if routes else None,
        "clean_arrivals": sum(r["outcome"] == "arrived" for r in rows),
        "stopped_on_arrival": Counter(
            r["outcome"] for r in routes if reached(r) and r["outcome"] != "arrived"
        ),
        "stopped_before_arrival": Counter(
            r["outcome"] for r in routes if not reached(r)
        ),
        "outcomes": Counter(r["outcome"] for r in rows),
        "excluded_candidates": Counter(
            p["detail"] for r in rows for p in r.get("excluded", [])
        ),
        "planned_steps": sum(lengths),
        "median_planned_steps": median(lengths) if lengths else None,
        "range_planned_steps": [min(lengths), max(lengths)] if lengths else None,
        "commands": sum(r["commands"] for r in rows),
        "actual_steps": sum(r["actual_steps"] for r in rows),
        "same_turn_steps": sum(
            a == b for r in routes for a, b in zip(r["turns"], r["turns"][1:])
        ),
    }


def report(rows):
    return {
        **summarize(rows),
        "by_role": {
            role: summarize([r for r in rows if r["role"] == role]) for role in ROLES
        },
        "trials": [{**row, "reached_goal": reached(row)} for row in rows],
    }


def run(games):
    rows = []
    factory = partial(Adventure, routes=True)
    for i in range(games):
        role = ROLES[i % len(ROLES)]
        row = {"game": i + 1, "role": role, "commands": 0, "actual_steps": 0}
        try:
            with patch("test_real.Adventure", factory), isolated_game(role) as game:
                row["outcome"] = trial(game, row)
        except Exception as exc:  # noqa: BLE001 - keep all failed starts in the report
            row.update(outcome="error", error=f"{type(exc).__name__}: {str(exc)[:180]}")
        rows.append(row)
    return report(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["outcomes"]["error"]:
        raise SystemExit(1)
