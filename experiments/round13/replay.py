"""Paired read-only map queries, then native inspections in disposable vanilla games."""

import argparse
import json
import os
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from time import perf_counter
from unittest.mock import patch

from adventure import Adviser
from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check, unchanged
from test_real import isolated_game

# Kept independent of the application vocabulary and cell matcher.
REQUESTS = {
    "down": (">", "下楼梯在哪"),
    "up": ("<", "上楼梯在哪"),
    "pet": (None, "宠物在哪"),
    "gold": ("$", "地上的金币在哪"),
    "plus": ("+", "加号在哪"),
    "food": ("%", "食物在哪"),
    "potion": ("!", "药水在哪"),
    "fountain": ("{", "喷泉在哪"),
    "trap": ("^", "陷阱在哪"),
}
PROBE = "这层地图上我的宠物在哪个方向"
MODES = ("offline", "mini7", "mini13")
ORDERS = tuple(permutations(MODES))


def expected(frame, target):
    """Reference positions from visible characters and highlights only."""
    glyph = REQUESTS[target][0]
    lines = frame.view.splitlines()
    pets = {tuple(p) for p in frame.pets or []}
    positions = set()
    for x in range(79):
        for y in range(1, 22):
            if (x, y) == (frame.x, frame.y):
                continue
            mark = lines[y][x : x + 1] if y < len(lines) else ""
            if not mark.strip():
                continue
            matches = (x, y) in pets if glyph is None else glyph == mark
            if matches:
                positions.add((x, y))
    return positions


def query(game, original, target, text, positions):
    """No action, even an inventory refresh, may send a byte while locating."""
    before = game.frame.snapshot()
    tick = perf_counter()
    state = game.act(text, typed=True)
    elapsed = 1000 * (perf_counter() - tick)
    event = state["events"][-1]
    check(state["locates"] and state["glances"], "missing_map_features")
    check(event["prediction"] == {"op": "locate", "target": target}, "wrong_action")
    check("glance" not in event and not game.steps, "unexpected_action")
    result = event.get("locate")
    check(result and result["target"] == target, "wrong_target")
    cells = [tuple(p) for p in result["cells"]]
    check(len(cells) == len(positions) and set(cells) == positions, "wrong_cells")
    distances = [max(abs(x - original.x), abs(y - original.y)) for x, y in cells]
    check(distances == sorted(distances), "wrong_distance_order")
    check(state["frame"] == before == state["map"], "screen_changed")
    unchanged(game, original)
    return cells, elapsed, event["model"] is not None


def inspect(game, original, point, target):
    x, y = point
    state = game.act(f"远看坐标 {x},{y}")
    event = state["events"][-1]
    detail = event.get("glance")
    check(detail and "locate" not in event, "inspection_did_not_replace_marker")
    check((detail["x"], detail["y"]) == point, "wrong_inspection_cell")
    check(detail["glyph"] == original.cell(x, y), "wrong_inspection_symbol")
    check(
        detail["detail"] and detail["detail"] in event["message"], "unverified_detail"
    )
    check(game.steps[0]["key"] == game.steps[-1]["key"] == ";", "wrong_native_mode")
    if target == "pet":
        check(detail["detail"] in ("tame kitten", "tame little dog"), "unexpected_pet")
    unchanged(game, original)


def paired_game(game, index, advisers):
    game.locates = game.glances = game.quick_cursor = True
    game.dialogue_mode = game.portions = game.reserves = game.revisions = True
    original = deepcopy(game.frame)
    pack = deepcopy(game.items)
    references = {kind: expected(original, kind) for kind in REQUESTS}
    check(pack and len(references["pet"]) == 1, "missing_start_inventory_or_pet")
    order = ORDERS[(index // len(ROLES)) % len(ORDERS)]
    durations, probes, model_uses = defaultdict(list), {}, Counter()
    markers = {}
    try:
        with patch.object(
            game.tty.control(), "send", side_effect=AssertionError("locator_sent_a_key")
        ) as send:
            for mode in order:
                game.adviser = advisers[mode]
                game.check_locates = mode == "mini13"
                for target, (_, text) in REQUESTS.items():
                    result, ms, used = query(
                        game, original, target, text, references[target]
                    )
                    check(not used, "model_used_for_direct_request")
                    check(
                        result == markers.setdefault(target, result),
                        "different_locations_by_mode",
                    )
                    durations[mode].append(ms)
                _, probes[mode], used = query(
                    game, original, "pet", PROBE, references["pet"]
                )
                model_uses[mode] += int(used)
                check(game.tty.read().snapshot() == original.snapshot(), "tty_changed")
                check(game.items == pack, "cached_inventory_changed")
            send.assert_not_called()
        # Only after proving all three modes agreed do we send actual cursor
        # keys, once per verified coordinate. Include every match in a tie.
        game.adviser = None
        for target, points in markers.items():
            for point in points:
                inspect(game, original, point, target)
        check(game.refresh() and game.items == pack, "inventory_changed")
        unchanged(game, original)
    finally:
        game.adviser = None
    return markers, durations, probes, model_uses


def run(games):
    advisers = {"offline": None}
    totals = {t: Counter(missing=0, single=0, multiple=0, cells=0) for t in REQUESTS}
    roles, calls = Counter(), Counter()
    times, probes = defaultdict(list), defaultdict(list)
    failures = []
    try:
        for mode in MODES[1:]:
            advisers[mode] = Adviser(mode)
            advisers[mode].loader.result()
        for index in range(games):
            role = ROLES[index % len(ROLES)]
            try:
                with isolated_game(role) as game:
                    points, elapsed, probe_ms, uses = paired_game(game, index, advisers)
            except Exception as exc:
                failures.append(
                    {
                        "game": index + 1,
                        "role": role,
                        "error": f"{type(exc).__name__}: {str(exc)[:150]}",
                    }
                )
                continue
            roles[role] += 1
            for target, found in points.items():
                totals[target]["cells"] += len(found)
                totals[target][
                    "missing"
                    if not found
                    else "single"
                    if len(found) == 1
                    else "multiple"
                ] += 1
            calls.update(uses)
            for mode in MODES:
                times[mode].extend(elapsed[mode])
                probes[mode].append(probe_ms[mode])
    finally:
        for adviser in advisers.values():
            if adviser:
                adviser.pool.shutdown()
    return {
        "games": games,
        "verified_games": sum(roles.values()),
        "roles": roles,
        "direct_queries": sum(map(len, times.values())),
        "extra_pet_queries": sum(map(len, probes.values())),
        "locate_keys_sent_in_verified_games": 0,
        "direct_query_ms": {m: timing(times[m]) for m in MODES},
        "extra_pet_query_ms": {m: timing(probes[m]) for m in MODES},
        "extra_pet_queries_using_model": calls,
        "per_target_maps": totals,
        "native_inspections": sum(v["cells"] for v in totals.values()),
        "failures": failures,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--games",
        type=int,
        default=36,
        help="Number of paired games, alternating roles",
    )
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"]:
        raise SystemExit(1)
