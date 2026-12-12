"""Time #glance on random, isolated starts and check that each game stays unchanged."""

import argparse
import json
import os
from collections import Counter, defaultdict
from copy import deepcopy
from time import perf_counter

from experiments.round3.compare import timing
from farlook import inspect_cell
from test_real import isolated_game

ROLES = ("archeologist", "valkyrie")
GROUPS = ("first_pet", "repeat_pet", "distant", "plus", "gold", "other")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def targets(start):
    check(start.mode == "play" and "turn" in start.stats, "missing_start_map")
    check(len(start.pets or []) == 1, "expected_one_starting_pet")
    x, y = start.pets[0]
    check(max(abs(x - start.x), abs(y - start.y)) == 1, "pet_not_adjacent")
    yield "first_pet", x, y
    yield "repeat_pet", x, y

    # The opening room can be dark. Prefer distant terrain, then another
    # displayed distant symbol. Never move or roll a new map to create one.
    cells = [
        (x, y, glyph)
        for y in range(1, 22)
        for x, glyph in enumerate(start.at(y)[:79])
        if glyph.strip() and (x, y) != (start.x, start.y)
    ]
    far = []
    for x, y, glyph in cells:
        distance = max(abs(x - start.x), abs(y - start.y))
        if distance >= 2:
            far.append((glyph in ".|-", distance, x, y))
    if far:
        _, _, x, y = max(far)
        yield "distant", x, y
    for x, y, glyph in cells:
        if glyph in "+$%?!(*<>={_#":
            yield {"+": "plus", "$": "gold"}.get(glyph, "other"), x, y


def unchanged(game, start):
    frame = game.frame
    check(frame.mode == "play" and not game.pending, "not_back_in_play")
    check(frame.stats.get("turn") == start.stats["turn"], "turn_changed")
    check((frame.x, frame.y) == (start.x, start.y), "hero_moved")
    check(frame.stats == start.stats and frame.rows[1:] == start.rows[1:], "map_or_status_changed")
    check(frame.pets == start.pets, "pet_highlight_changed")


def run(games):
    # A sample counts only after a fresh inventory read passes for that game.
    roles, failures = Counter(), []
    details, measurements = defaultdict(Counter), {group: [] for group in GROUPS}
    attempted = 0
    for index in range(games):
        role = ROLES[index % len(ROLES)]
        context = dict(game=index + 1, role=role, stage="start")
        samples = []
        try:
            with isolated_game(role) as game:
                start, items = game.frame, deepcopy(game.items)
                check(items, "missing_start_inventory")
                first = None
                for group, x, y in targets(start):
                    glyph = start.cell(x, y)
                    context.update(stage=group, x=x, y=y, glyph=glyph)
                    game.steps = []
                    attempted += 1
                    tick = perf_counter()
                    result = inspect_cell(game, x, y)
                    elapsed = (perf_counter() - tick) * 1000
                    check(result.ok, result.reason)
                    unchanged(game, start)
                    check(result.glyph == glyph and result.detail in result.message, "wrong_description")
                    if group == "first_pet":
                        check(result.detail in ("tame kitten", "tame little dog"), "unexpected_pet")
                        check(
                            [s["after"]["mode"] for s in game.steps[:2]] == ["more", "menu"], "no_first_tip"
                        )
                        first = result
                    elif group == "repeat_pet":
                        check(result == first, "pet_description_changed")
                        check(len(game.steps) == 3, "unexpected_repeat_prompt")
                    samples.append((group, glyph, result.detail, elapsed))
                    context = dict(game=index + 1, role=role, stage="targets")
                context["stage"] = "inventory"
                check(game.refresh(), "inventory_read_failed")
                check(game.items == items, "inventory_changed")
                unchanged(game, start)
        except Exception as exc:
            failures.append(dict(**context, reason=f"{type(exc).__name__}: {str(exc)[:160]}"))
            continue
        roles[role] += 1
        for group, glyph, detail, elapsed in samples:
            measurements[group].append(elapsed)
            details[glyph][detail] += 1
    return dict(
        games=games,
        verified_games=sum(roles.values()),
        verified_by_role=roles,
        attempted=attempted,
        verified_inspections=sum(map(len, measurements.values())),
        unavailable={"distant": sum(roles.values()) - len(measurements["distant"])},
        driver_ms={group: timing(values) for group, values in measurements.items()},
        details=details,
        failures=failures,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=30, help="Total starts, alternating roles")
    args = parser.parse_args()
    if args.games < 1:
        parser.error("--games must be positive")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
