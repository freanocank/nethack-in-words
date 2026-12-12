"""Compare read-only route queries on the same disposable vanilla starts."""

import argparse
import json
import os
from collections import Counter, defaultdict, deque
from copy import deepcopy
from functools import partial
from itertools import permutations, product
from time import perf_counter
from unittest.mock import patch

from adventure import Adventure, Adviser
from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check, unchanged
from test_real import isolated_game

MODES = ("offline", "mini7")
REQUESTS = {
    "gold": ("$", "到金币怎么走"),
    "down": (">", "到下楼梯怎么走"),
    "up": ("<", "到上楼梯怎么走"),
    "plus": ("+", "到加号怎么走"),
    "food": ("%", "到食物怎么走"),
    "potion": ("!", "到药水怎么走"),
    "fountain": ("{", "到喷泉怎么走"),
}
LAST = "到刚才那格怎么走"
PROBE = "到金币怎么过去呀"


def legal_step(start, end, floor):
    x, y = start
    u, v = end
    return max(abs(x - u), abs(y - v)) == 1 and (
        x == u or y == v or ((x, v) in floor and (u, y) in floor)
    )


def reference(frame):
    """Independently flood the visible room. Objects can end but never extend a path."""
    pets = {tuple(p) for p in frame.pets or ()}
    tiles = {
        (x, y): char
        for y, line in enumerate(frame.view.splitlines()[1:22], 1)
        for x, char in enumerate(line[:79])
        if char != " " and (x, y) not in pets
    }
    hero = (frame.x, frame.y)
    check(tiles.get(hero) == "@", "missing_hero")
    floor = {point for point, char in tiles.items() if char in ".#"}
    distance = {hero: 0}
    queue = deque([hero])
    while queue:
        origin = queue.popleft()
        x, y = origin
        for dx, dy in product(range(-1, 2), repeat=2):
            point = x + dx, y + dy
            if point in distance or not legal_step(origin, point, floor):
                continue
            if point in floor:
                queue.append(point)
            elif tiles.get(point) not in {"$", "<", ">", "!", "%"}:
                continue
            distance[point] = distance[origin] + 1
    # Prefer a long reachable route. Keep dark starts even if none is available.
    selected = max(
        (p for p in distance if tiles[p] == "."),
        key=distance.get,
        default=None,
    )
    return tiles, floor, distance, selected


def verify_path(event, hero, goal, adjacent, floor, distance):
    if goal is None:
        check("path" not in event, "path_without_unique_goal")
        return "unavailable"
    if adjacent:
        x, y = goal
        ends = {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)}
        ends &= floor | {hero}
    else:
        ends = {goal}
    length = min((distance[p] for p in ends if p in distance), default=None)
    if length is None:
        check("path" not in event, "unexpected_path")
        return "unreachable"
    path = event.get("path")
    check(path and path["goal"] == list(goal), "wrong_goal")
    check(path["adjacent"] is adjacent, "wrong_approach")
    check(
        all(
            isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p)
            for p in path["points"]
        ),
        "invalid_coordinates",
    )
    points = [tuple(p) for p in path["points"]]
    check(len(points) == length, "not_shortest")
    prev = hero
    for point in points:
        check(legal_step(prev, point, floor), "illegal_step")
        check(point in floor or point in ends, "crossed_obstacle")
        prev = point
    check(prev in ends, "wrong_endpoint")
    return "drawn" if length else "already_adjacent"


def read_only(game, original, text, op):
    before = game.frame.snapshot()
    with patch.object(
        game.tty.control(), "send", side_effect=AssertionError("query_sent_a_key")
    ) as send:
        tick = perf_counter()
        state = game.act(text, typed=True)
        elapsed = 1000 * (perf_counter() - tick)
        send.assert_not_called()
    event = state["events"][-1]
    check(event["op"] == op, f"{text}: unexpected {event['op']}")
    check(not game.steps, "unexpected_action")
    check(state["frame"] == state["map"] == before, "screen_changed")
    check(game.tty.read().snapshot() == before, "tty_changed")
    unchanged(game, original)
    return event, elapsed


def inspect_floor(game, original, point):
    """Use the same command as a map click, allowing native cursor input only here."""
    x, y = point
    state = game.act(f"远看坐标 {x},{y}")
    event = state["events"][-1]
    detail = event.get("glance")
    check(detail and detail["glyph"] == "." and detail["detail"], "not_floor")
    check((detail["x"], detail["y"]) == point, "wrong_inspection_cell")
    check(game.steps[0]["key"] == game.steps[-1]["key"] == ";", "not_glance")
    check(game.map_focus is not None, "missing_map_focus")
    unchanged(game, original)


def paired_game(game, advisers, order):
    check(game.tty.persistent and game.routes, "route_setup")
    original, pack = deepcopy(game.frame), deepcopy(game.items)
    check(pack and original.mode == "play" and "turn" in original.stats, "bad_start")
    hero = (original.x, original.y)
    tiles, floor, distance, selected = reference(original)
    cases = {}
    outcomes = {}
    for name, (glyph, text) in REQUESTS.items():
        matches = [p for p, tile in tiles.items() if tile == glyph]
        goal = matches[0] if len(matches) == 1 else None
        if goal is None:
            outcomes[name] = "multiple" if matches else "missing"
        cases[name] = (text, goal, goal is not None and glyph in "+{")
    if selected:
        cases["last"] = (LAST, selected, False)
    else:
        outcomes["last"] = "no_reachable_floor"

    samples, paths, probes = [], {}, {}
    try:
        for mode in order:
            game.adviser = advisers[mode]
            game.check_routes = False
            for name, (text, goal, adjacent) in cases.items():
                if name == "last":
                    inspect_floor(game, original, selected)
                event, ms = read_only(game, original, text, "path")
                check(
                    event["prediction"] == {"op": "path", "target": name},
                    "wrong_target",
                )
                check(event["model"] is None, "model_used_for_direct_query")
                check("glance" not in event, "unexpected_inspection")
                result = verify_path(event, hero, goal, adjacent, floor, distance)
                outcomes.setdefault(name, result)
                path = event.get("path")
                check(paths.setdefault(name, path) == path, "different_paths_by_mode")
                samples.append((mode, name, ms))
            if mode == "mini14":
                event, ms = read_only(game, original, PROBE, "path")
                check(event.get("path") == paths["gold"], "different_gold_probe")
                check(event["model"] is not None, "missing_rescue")
            else:
                event, ms = read_only(game, original, PROBE, "unsafe")
                check("path" not in event, "unexpected_rescue")
            probes[mode] = (ms, event["model"] is not None)
            check(game.items == pack, "cached_inventory_changed")
        game.adviser = None
        game.check_routes = False
        if selected:
            # A new click, then an unrelated read must invalidate the reference.
            inspect_floor(game, original, selected)
            read_only(game, original, "查看状态", "status")
            check(game.map_focus is None, "focus_not_cleared")
            event, _ = read_only(game, original, LAST, "unsafe")
            check("path" not in event, "stale_route")
        check(game.refresh() and game.items == pack, "inventory_changed")
        unchanged(game, original)
    finally:
        game.adviser = None
    return outcomes, samples, probes


def run(games, modes=MODES):
    advisers, failures = {}, []
    roles, calls = Counter(), Counter()
    outcomes = {name: Counter() for name in (*REQUESTS, "last")}
    times, drawn, after_click = defaultdict(list), defaultdict(list), defaultdict(list)
    probes = defaultdict(list)
    orders = tuple(permutations(modes))
    # Keep the same private HOME, game files, tmux server and cleanup as test_real.
    factory = partial(Adventure, routes=True)
    try:
        for mode in modes:
            advisers[mode] = None if mode == "offline" else Adviser(mode)
            if advisers[mode]:
                advisers[mode].loader.result()
        for index in range(games):
            role = ROLES[index % len(ROLES)]
            order = orders[(index // len(ROLES)) % len(orders)]
            try:
                with patch("test_real.Adventure", factory), isolated_game(role) as game:
                    results, samples, probe = paired_game(game, advisers, order)
            except Exception as exc:  # noqa: BLE001 - report every failed start
                failures.append(
                    {
                        "game": index + 1,
                        "role": role,
                        "error": f"{type(exc).__name__}: {str(exc)[:150]}",
                    }
                )
                continue
            roles[role] += 1
            for name, result in results.items():
                outcomes[name][result] += 1
            for mode, (ms, used) in probe.items():
                probes[mode].append(ms)
                calls[mode] += int(used)
            for mode, name, ms in samples:
                times[mode].append(ms)
                if name == "last":
                    after_click[mode].append(ms)
                elif results[name] == "drawn":
                    drawn[mode].append(ms)
    finally:
        for adviser in advisers.values():
            if adviser:
                adviser.pool.shutdown()
    clears = outcomes["last"]["drawn"]
    return {
        "games": games,
        "verified_games": sum(roles.values()),
        "roles": roles,
        "per_target_maps": outcomes,
        "direct_queries": sum(map(len, times.values())),
        "extra_gold_queries": sum(map(len, probes.values())),
        "stale_reference_queries": clears,
        "route_keys_sent_in_verified_games": 0,
        "native_floor_inspections": sum(map(len, after_click.values())) + clears,
        "extra_gold_queries_using_model": calls,
        "direct_query_ms": {m: timing(times[m]) for m in modes},
        "drawn_symbol_route_ms": {m: timing(drawn[m]) for m in modes},
        "after_click_route_ms": {m: timing(after_click[m]) for m in modes},
        "extra_gold_query_ms": {m: timing(probes[m]) for m in modes},
        "failures": failures,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    parser.add_argument("--modes", nargs="+", choices=(*MODES, "mini14"), default=MODES)
    args = parser.parse_args()
    if args.games < 1 or len(set(args.modes)) != len(args.modes):
        parser.error("Expected a positive game count and distinct modes")
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    result = run(args.games, args.modes)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"]:
        raise SystemExit(1)
