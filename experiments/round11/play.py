"""Run Chinese queries in isolated games. Never execute a non-inspection prediction."""

import argparse
import json
import os
from collections import Counter, defaultdict
from copy import deepcopy
from time import perf_counter

from adventure import Adviser
from experiments.round3.compare import timing
from experiments.round11.evaluate import suites
from experiments.round11.replay import ROLES, check, unchanged
from nhtty import OFFSET
from test_real import isolated_game


def locations(start, target):
    if target in OFFSET:
        dx, dy = OFFSET[target]
        x, y = start.x + dx, start.y + dy
        return (
            [(x, y)]
            if 0 <= x < 79 and 1 <= y <= 21 and start.cell(x, y).strip()
            else []
        )
    if target == "pet":
        return [tuple(pair) for pair in start.pets]
    return [
        (x, y)
        for y, line in enumerate(start.rows[1:22], 1)
        for x, c in enumerate(line[:79])
        if c == target
    ]


def trial(game, original, row):
    text = row["text"]
    target = row["target"]
    expected = locations(original, target)
    start = perf_counter()
    preview = game.preview(text)
    if preview["prediction"] != {"op": "glance", "target": target}:
        return "unresolved", None
    state = game.act(text, typed=True, preview_id=preview["preview_id"])
    ms = 1000 * (perf_counter() - start)
    result = state["events"][-1].get("glance")
    unchanged(game, original)
    if len(expected) != 1:
        check(not game.steps and not result, "ambiguous_or_invisible_cell")
        return "ambiguous" if expected else "invisible", ms
    x, y = expected[0]
    check(result and (result["x"], result["y"]) == (x, y), "wrong_coordinates")
    check(
        result["glyph"] == original.cell(x, y) and result["detail"] in game.native,
        "wrong_glyph",
    )
    if target == "pet":
        check(result["detail"] in ("tame kitten", "tame little dog"), "invalid_pet")
    return "verified", ms


def run(games, model, quick=False):
    groups = suites()
    rows = [
        (k, i, r)
        for k, items in groups.items()
        for i, r in enumerate(items)
        if r["target"]
    ]
    counts, symbols = Counter(), Counter()
    durations = defaultdict(list)
    by_suite = {name: Counter() for name in groups}
    misses = []
    adviser = Adviser("mini7") if model else None
    try:
        if adviser:
            adviser.loader.result()
        for j in range(games):
            with isolated_game(ROLES[j % 2]) as game:
                game.glances = game.dialogue_mode = game.portions = game.reserves = (
                    game.revisions
                ) = True
                game.quick_cursor = quick
                game.adviser = adviser
                original, pack = game.frame, deepcopy(game.items)
                try:
                    for suite, i, row in rows[j::games]:
                        outcome, ms = trial(game, original, row)
                        counts[outcome] += 1
                        by_suite[suite][outcome] += 1
                        if ms is None:
                            misses.append([suite, i])
                        else:
                            durations[outcome].append(ms)
                        if outcome == "verified":
                            symbols[row["target"]] += 1
                    check(game.refresh() and game.items == pack, "inventory_changed")
                    unchanged(game, original)
                finally:
                    game.adviser = None
    finally:
        if adviser:
            adviser.pool.shutdown()
    return {
        "games": games,
        "inputs": len(rows),
        "model": model,
        "quick_cursor": quick,
        "counts": counts,
        "by_suite": by_suite,
        "targets": symbols,
        "unresolved": misses,
        "preview_and_execution_ms": {k: timing(v) for k, v in durations.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=18)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--no-ai", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.games <= 68:
        parser.error("Choose 1 to 68 starts")
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    print(json.dumps(run(args.games, not args.no_ai, args.quick), ensure_ascii=False, indent=2))
