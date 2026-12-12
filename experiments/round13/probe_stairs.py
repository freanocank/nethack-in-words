"""Check stairs after exactly one setup step onto a verified empty room floor."""

import argparse
import json
import os
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

from experiments.round11.replay import ROLES, check, unchanged
from experiments.round13.replay import REQUESTS, expected, inspect, query
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from test_real import isolated_game


def floor_step(game, start):
    # Never walk into an occupant, item, door, unknown square or diagonal.
    for direction in ("w", "e", "n", "s"):
        dx, dy = OFFSET[direction]
        x, y = start.x + dx, start.y + dy
        if start.cell(x, y) != "." or [x, y] in start.pets:
            continue
        inspect(game, start, (x, y), "floor")
        if game.events[-1]["glance"]["detail"] != "floor of a room":
            continue
        live = game.tty.read()
        check(live.snapshot() == game.frame.snapshot(), "changed_after_inspection")
        unchanged(game, start)
        check(
            live.cell(x, y) == "." and [x, y] not in live.pets, "occupied_destination"
        )
        text = f"往{DIR_CN[direction]}走一步"
        ticket = game.preview(text)
        check(
            ticket["prediction"] == {"op": "move", "direction": direction, "count": 1},
            "wrong_preview",
        )
        game.act(text, typed=True, preview_id=ticket["preview_id"])
        check(
            [s["key"] for s in game.steps] == [DIRECTIONS[direction]], "unexpected_keys"
        )
        if game.frame.mode != "play":
            return "native_prompt"
        check((game.frame.x, game.frame.y) == (x, y), "missed_floor")
        check(game.frame.stats["turn"] == start.stats["turn"] + 1, "unexpected_turn")
        return "moved"
    return "no_verified_floor"


def locate_stairs(game, frame):
    found = {}
    with patch.object(
        game.tty.control(), "send", side_effect=AssertionError("sent_during_locate")
    ) as send:
        for target in ("up", "down"):
            positions = expected(frame, target)
            points, _, _ = query(game, frame, target, REQUESTS[target][1], positions)
            found[target] = points
        send.assert_not_called()
    check(game.tty.read().snapshot() == frame.snapshot(), "changed_during_locate")
    return found


def probe(game):
    game.locates = game.glances = game.quick_cursor = True
    game.dialogue_mode = game.portions = game.reserves = game.revisions = True
    start, pack = deepcopy(game.frame), deepcopy(game.items)
    origin = start.x, start.y
    initial = locate_stairs(game, start)
    check(origin not in initial["up"] + initial["down"], "guessed_hidden_stairs")
    status = floor_step(game, start)
    if status != "moved":
        return {"status": status, "origin": origin}
    after = deepcopy(game.frame)
    found = locate_stairs(game, after)
    details = []
    for target, points in found.items():
        for pos in points:
            inspect(game, after, pos, target)
            detail = game.events[-1]["glance"]["detail"]
            check(
                detail
                in {
                    f"{prefix}{noun} {target}"
                    for prefix in ("", "branch ")
                    for noun in ("staircase", "ladder")
                },
                f"unexpected_stairs {detail}",
            )
            details.append(detail)
    check(game.refresh() and game.items == pack, "inventory_changed")
    unchanged(game, after)
    return {
        "status": status,
        "origin": origin,
        "after": [after.x, after.y],
        "turns": [start.stats["turn"], after.stats["turn"]],
        "origin_glyph": after.cell(*origin),
        "origin_is_pet": list(origin) in after.pets,
        "exposed_upstairs": origin in found["up"],
        "initial": initial,
        "found": found,
        "verified_details": details,
    }


def run(games):
    samples, errors = [], []
    for i in range(games):
        role = ROLES[i % len(ROLES)]
        try:
            with isolated_game(role) as game:
                row = probe(game)
            samples.append({"game": i + 1, "role": role, **row})
        except Exception as exc:
            errors.append(
                {
                    "game": i + 1,
                    "role": role,
                    "reason": f"{type(exc).__name__}: {str(exc)[:160]}",
                }
            )
    moved = [r for r in samples if r["status"] == "moved"]
    return {
        "games": games,
        "status": Counter(r["status"] for r in samples),
        "queries": (len(samples) + len(moved)) * 2,
        "origin_glyphs": Counter(r["origin_glyph"] for r in moved),
        "upstairs_on_origin": sum(r["exposed_upstairs"] for r in moved),
        "pet_on_origin": sum(r["origin_is_pet"] for r in moved),
        "verified_details": Counter(d for r in moved for d in r["verified_details"]),
        "failures": errors,
        "samples": samples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=24)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected at least one game")
    os.environ["NH_FAST_TTY"] = "1"
    report = run(args.games)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["failures"]:
        raise SystemExit(1)
