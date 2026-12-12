"""Matched one-step latency probes in private games. Never confirm or send a movement key.

The uncertain phrase was chosen because both heads accept it. These measurements
test routing and timing, and cannot be used to estimate language accuracy.
"""

import argparse
import json
import os
from collections import Counter
from copy import deepcopy
from functools import partial
from itertools import permutations
from math import ceil
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

import route_guard
import route_steps
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round11.replay import ROLES, check, unchanged
from experiments.round14.replay import LAST, inspect_floor, read_only
from experiments.round15.head import OUT, load_light
from experiments.round15.replay import FLOOR, STEP, cleared, preview
from test_real import isolated_game

LIGHT = "mini14+light"
MODES = ("offline", "mini14", LIGHT, "mini15")
REQUESTS = {"uncertain": "继续顺着标线走一格", "exact": STEP}


def timing(samples):
    return {
        "n": len(samples),
        "median": round(median(samples), 6),
        "p95": round(sorted(samples)[ceil(len(samples) * 0.95) - 1], 6),
    }


def preflight():
    seen = {
        key(json.loads(line)["text"])
        for split in ("train", "dev")
        for line in (OUT / f"{split}.jsonl").read_text().splitlines()
    }
    for branch, text in REQUESTS.items():
        check(key(text) not in seen, "seen_phrase")
        check(route_steps.parse(text, active=True) == branch, "step_branch_changed")


def raw_scores(head, repeats):
    """Time within the caller's thread, excluding model loading and queue dispatch."""
    scores, samples = {}, {key: [] for key in REQUESTS}
    for i in range(10 + repeats):
        for branch, text in REQUESTS.items():
            start = perf_counter_ns()
            score = head(text)
            elapsed = (perf_counter_ns() - start) / 1e6
            if branch == "uncertain":
                check(score >= head.threshold, "model_probe_not_accepted")
            if i >= 10:
                samples[branch].append(elapsed)
                scores[branch] = score
    return {
        "threshold": head.threshold,
        "scores": scores,
        "warmup_per_phrase": 10,
        "ms": {branch: timing(values) for branch, values in samples.items()},
    }


def no_keys(game, text):
    before = deepcopy(game.frame.snapshot())
    with patch.object(
        game.tty.control(),
        "send",
        side_effect=AssertionError("unexpected_native_input"),
    ) as writer:
        start = perf_counter_ns()
        state = game.act(text, typed=True)
        elapsed = (perf_counter_ns() - start) / 1e6
        writer.assert_not_called()
    event = state["events"][-1]
    check(event["text"] == text and not game.steps, "unexpected_effect")
    check(
        before == state["frame"] == state["map"] == game.tty.read().snapshot(),
        "screen_changed",
    )
    return state, event, elapsed


def sample(game, original, path, mode, branch):
    # A previous preview or cancellation clears map focus. Repeat the same
    # native cursor inspection before every query, outside the proposal timer.
    inspect_floor(game, original, tuple(path["goal"]))
    check(game.events[-1]["glance"]["detail"] == FLOOR, "changed_floor")
    event, preview_ms = read_only(game, original, LAST, "path")
    check(event.get("path") == path and game.walk_plan, "changed_route")
    check(event["model"] is None, "preview_called_model")
    state, event, wall = no_keys(game, REQUESTS[branch])
    use_model = branch == "uncertain" and mode in (LIGHT, "mini15")
    accepted = use_model or branch == "exact"
    expected_model = None
    if use_model:
        expected_model = "本地单步分类器" if mode == LIGHT else game.adviser.model
    check(event["model"] == expected_model, "wrong_model_entry")
    check((event["timing"]["model_ms"] > 0) == use_model, "wrong_model_timer")
    check(event["source"] == ("模型" if use_model else "中文"), "wrong_source")
    check(event["op"] == ("route_step" if accepted else "unsafe"), "wrong_intent")
    check(
        event["prediction"] == {"op": "route_step" if accepted else "unknown"},
        "wrong_prediction",
    )
    check(
        state["pending"] == ("route_step" if accepted else None), "wrong_pending_state"
    )
    if accepted:
        check(game.pending["plan"] == game.walk_plan, "consent_not_bound")
        check(
            event.get("path") == path and state["step_direction"], "wrong_pending_path"
        )
        check(state["step_direction"] in event["reply"], "direction_missing")
    else:
        cleared(state, event)
    result = {
        "mode": mode,
        "branch": branch,
        "op": event["op"],
        "prediction": event["prediction"],
        "pending": state["pending"],
        "direction": state["step_direction"],
        "model": event["model"],
        "source": event["source"],
        "timing": event["timing"],
        "act_ms": round(wall, 6),
        "preview_ms": round(preview_ms, 6),
    }
    cancelled, reply, cancel_ms = no_keys(game, "取消")
    cleared(cancelled, reply)
    if accepted:
        check(
            reply["op"] == "cancel" and "取消" in reply["reply"], "cancel_not_consumed"
        )
    check(not game.pending and not game.walk_plan, "stale_consent")
    unchanged(game, original)
    result.update(cancel_op=reply["op"], cancel_ms=round(cancel_ms, 6))
    return result


def trial(game, row, models, light, index):
    check(game.tty.persistent and game.route_steps and game.broad_steps, "wrong_setup")
    original, pack = deepcopy(game.frame), deepcopy(game.items)
    row.update(start=[original.x, original.y], turn=original.stats["turn"])
    path = preview(game, row)
    if not path:
        return "no_reachable_floor"
    if reason := route_guard.before(game.frame, path["points"][0]):
        row["reason"] = reason
        return "guarded"
    row["path"] = path
    try:
        branches = list(REQUESTS)
        for j, mode in enumerate(row["order"]):
            game.adviser = models[mode]
            game.step_filter = light if mode == LIGHT else None
            order = branches if (index + j) % 2 == 0 else branches[::-1]
            for branch in order:
                row["samples"].append(sample(game, original, path, mode, branch))
        check(game.items == pack, "pack_changed")
        unchanged(game, original)
        row.update(end=[game.frame.x, game.frame.y], end_turn=game.frame.stats["turn"])
        return "verified"
    finally:
        game.adviser = game.step_filter = None


def aggregate(samples):
    if not samples:
        return {}
    return {
        "n": len(samples),
        "intents": Counter(s["op"] for s in samples),
        "pending": sum(s["pending"] == "route_step" for s in samples),
        "models": Counter(s["model"] or "none" for s in samples),
        "cancelled": sum(
            s["pending"] == "route_step" and s["cancel_op"] == "cancel" for s in samples
        ),
        "timing_ms": {
            name: timing([s["timing"][name] for s in samples])
            for name in samples[0]["timing"]
        },
        **{
            name: timing([s[name] for s in samples])
            for name in ("act_ms", "preview_ms", "cancel_ms")
        },
    }


def run(games, repeats):
    preflight()
    factory = partial(Adventure, route_steps=True)
    models = {"offline": None}
    orders = tuple(permutations(MODES))
    rows, done = [], 0
    try:
        for mode in ("mini14", "mini15"):
            models[mode] = Adviser(mode)
            models[mode].loader.result()
        models[LIGHT] = models["mini14"]
        light = load_light()
        mini = models["mini15"]
        raw = {
            "light": raw_scores(light, repeats),
            "mini15": mini.pool.submit(
                raw_scores, mini.loader.result().step, repeats
            ).result(),
        }
        while done < games and len(rows) < games * 2:
            role = ROLES[len(rows) % len(ROLES)]
            row = {
                "game": len(rows) + 1,
                "role": role,
                "order": orders[done % len(orders)],
                "ms": {},
                "inspections": [],
                "samples": [],
            }
            rows.append(row)
            try:
                with patch("test_real.Adventure", factory), isolated_game(role) as game:
                    row["outcome"] = trial(game, row, models, light, done)
            except Exception as exc:  # noqa: BLE001 - retain partial traces for diagnosis
                row.update(
                    outcome="error", error=f"{type(exc).__name__}: {str(exc)[:180]}"
                )
                break
            done += int(row["outcome"] == "verified")
    finally:
        for mode in ("mini14", "mini15"):
            if mode in models:
                models[mode].pool.shutdown()
    samples = [
        s for row in rows if row["outcome"] == "verified" for s in row["samples"]
    ]
    result = {
        "requested": games,
        "games": len(rows),
        "verified": done,
        "outcomes": Counter(r["outcome"] for r in rows),
        "failures": [r["error"] for r in rows if "error" in r],
        "requests": REQUESTS,
        "raw": raw,
        "samples": len(samples),
        "by_branch": {
            branch: {
                mode: aggregate(
                    [s for s in samples if s["mode"] == mode and s["branch"] == branch]
                )
                for mode in MODES
            }
            for branch in REQUESTS
        },
        "trials": rows,
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=24)
    parser.add_argument("--repeats", type=int, default=60)
    args = parser.parse_args()
    if args.games < 1 or args.repeats < 1:
        parser.error("Expected positive counts")
    os.environ["NH_FAST_TTY"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    result = run(args.games, args.repeats)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"] or result["verified"] != args.games:
        raise SystemExit(1)
