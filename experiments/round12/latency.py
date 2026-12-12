"""Paired timing experiment for single native far-look cursor steps in private games."""

import argparse
import json
import os
from collections import Counter
from copy import deepcopy
from itertools import permutations
from statistics import median
from time import monotonic, perf_counter, sleep
from unittest.mock import patch

from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check, targets, unchanged
from farlook import _MOVE, _PICK, inspect_cell
from nhtty import DIRECTIONS
from test_real import isolated_game

# The baseline and selected half-millisecond mode use the actual Tty methods.
# Only the shortest experimental interval replaces the cursor polling loop.
WAITS_MS = {"stock": (1.5, 3.0), "half": (0.5, 1.0), "short": (0.3, 0.6)}
ORDERS = tuple(permutations(WAITS_MS))


def cursor_settle(read, previous, timeout, delays):
    """Same backoff for unchanged frames. A timeout cannot authorize another key."""
    end = monotonic() + timeout
    delay, confirm = (v / 1000 for v in delays)
    last = None
    while True:
        sleep(delay)
        current = read()
        if current.dead or monotonic() >= end:
            raise TimeoutError("cursor_not_stable")
        changed = current.fingerprint != previous.fingerprint
        identity = current.fingerprint, current.pets
        if changed and last == identity:
            return current
        delay = confirm if changed else min(delay * 2, 0.030)
        last = identity


def measure(game, x, y, variant):
    """Wrap this isolated game's input method. No global timing or tty changes."""
    tty, start = game.tty, game.frame
    check(tty.persistent, "requires_persistent_tty")
    original_press, read, baseline = game.press, tty.read, tty.settle
    timings, polls = [], []
    game.steps = []

    def press(key, *, cursor=False):
        if key not in DIRECTIONS.values():
            check(not cursor, "cursor_outside_direction")
            return original_press(key)
        check(cursor == (variant == "half"), "wrong_cursor_path")
        # Farlook's own exact cursor and map checks run before each invocation.
        # Additionally require a fresh entry prompt before the first direction.
        if not timings:
            check(
                len(game.steps) == 1
                and game.steps[0]["key"] == ";"
                and game.frame.mode == "prompt"
                and game.frame.message in (_PICK, _MOVE),
                "not_in_farlook",
            )
        captured = []

        def capture():
            frame = read()
            captured.append(frame)
            return frame

        def settle(previous, timeout=0.34, *, cursor=False):
            check(previous is game.frame and timeout == 0.34, "unexpected_settle")
            if variant in ("stock", "half"):
                check(cursor == (variant == "half"), "wrong_polling_path")
                return baseline(previous, timeout, cursor=cursor)
            return cursor_settle(capture, previous, timeout, WAITS_MS[variant])

        before = game.frame
        with patch.object(tty, "settle", settle), patch.object(tty, "read", capture):
            tick = perf_counter()
            frame = original_press(key, cursor=cursor)
            timings.append(1000 * (perf_counter() - tick))
        check(
            len(captured) >= 2
            and captured[-1] is frame
            and frame.fingerprint != before.fingerprint
            and captured[-2].fingerprint == frame.fingerprint
            and captured[-2].pets == frame.pets,
            "unstable_cursor",
        )
        polls.append(len(captured))
        return frame

    with (
        patch.object(game, "press", press),
        patch.object(game, "quick_cursor", variant == "half"),
    ):
        tick = perf_counter()
        result = inspect_cell(game, x, y)
        elapsed = 1000 * (perf_counter() - tick)
    check(result.ok, result.reason)
    unchanged(game, start)
    distance = max(abs(x - start.x), abs(y - start.y))
    check(
        len(timings) == distance and len(game.steps) == distance + 2,
        "wrong_number_of_keys",
    )
    check(game.steps[-1]["key"] == ";", "wrong_exit")
    return result, {
        "ms": round(elapsed, 4),
        "step_ms": [round(v, 4) for v in timings],
        "polls": polls,
    }


def summarize(samples):
    summary = {}
    for group in ("repeat_pet", "distant"):
        subset = [s for s in samples if s["group"] == group]
        if not subset:
            continue
        rows = {}
        for mode in WAITS_MS:
            values = [s["runs"][mode] for s in subset]
            polls = [count for v in values for count in v["polls"]]
            rows[mode] = {
                "inspection_ms": timing([v["ms"] for v in values]),
                "step_ms": timing([t for v in values for t in v["step_ms"]]),
                "poll_counts": dict(Counter(polls)),
                "median_paired_saving_ms": round(
                    median(
                        s["runs"]["stock"]["ms"] - s["runs"][mode]["ms"] for s in subset
                    ),
                    3,
                ),
            }
        summary[group] = rows
    return summary


def run(games, repeats):
    samples, failures, by_role = [], [], Counter()
    attempted = references = unavailable = 0
    for index in range(games):
        role = ROLES[index % len(ROLES)]
        context = {"game": index + 1, "role": role}
        local = []
        try:
            with isolated_game(role) as game:
                start, items = game.frame, deepcopy(game.items)
                check(items, "missing_inventory")
                points = [
                    (k, x, y)
                    for k, x, y in targets(start)
                    if k in ("repeat_pet", "distant")
                ]
                for group, x, y in points:
                    context.update(group=group, x=x, y=y, stage="reference")
                    # Establish each answer with no timing patch. This always
                    # handles the one-time tutorial in the original driver.
                    game.steps = []
                    ref = inspect_cell(game, x, y)
                    check(ref.ok, ref.reason)
                    unchanged(game, start)
                    check(
                        ref.glyph == start.cell(x, y) and ref.detail in ref.message,
                        "wrong_reference",
                    )
                    if group == "repeat_pet":
                        check(
                            ref.detail in ("tame kitten", "tame little dog"),
                            "unexpected_pet",
                        )
                        check(
                            [s["after"]["mode"] for s in game.steps[:2]]
                            == ["more", "menu"],
                            "no_tip",
                        )
                    references += 1
                    for rep in range(repeats):
                        # Each role sees all six orders across six starts.
                        order = ORDERS[(index // len(ROLES) + 2 * rep) % len(ORDERS)]
                        runs = {}
                        for variant in order:
                            context.update(stage=variant, repeat=rep + 1)
                            attempted += 1
                            answer, stats = measure(game, x, y, variant)
                            check(answer == ref, "changed_native_answer")
                            unchanged(game, start)
                            runs[variant] = stats
                        local.append(
                            {
                                "game": index + 1,
                                "role": role,
                                "group": group,
                                "target": [x, y],
                                "origin": [start.x, start.y],
                                "detail": ref.detail,
                                "repeat": rep + 1,
                                "order": order,
                                "runs": runs,
                            }
                        )
                context["stage"] = "inventory"
                check(game.refresh() and game.items == items, "inventory_changed")
                unchanged(game, start)
        except Exception as exc:
            failures.append(
                {**context, "reason": f"{type(exc).__name__}: {str(exc)[:150]}"}
            )
            continue
        unavailable += int(len(points) == 1)
        by_role[role] += 1
        samples.extend(local)
    return {
        "games": games,
        "repeats": repeats,
        "waits_ms": WAITS_MS,
        "verified_games": sum(by_role.values()),
        "verified_by_role": by_role,
        "unavailable_distant": unavailable,
        "references": references,
        "attempted_timed": attempted,
        "verified_timed": len(samples) * len(WAITS_MS),
        "summary": summarize(samples),
        "failures": failures,
        "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.games < 1 or args.repeats < 1:
        parser.error("Expect positive games and repeats")
    os.environ["NH_FAST_TTY"] = "1"
    report = run(args.games, args.repeats)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
