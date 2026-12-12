"""Matched pickup proposal timings on private vanilla piles. No confirmation or pickup.

The shared probe was selected because both heads accept it. The split probe keeps
a near-identical example on which they disagree. Neither estimates accuracy.
"""

import argparse
import json
import os
import random
from collections import Counter
from copy import deepcopy
from functools import partial
from itertools import permutations
from time import perf_counter
from unittest.mock import patch

import ground_words
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round11.replay import check
from experiments.round15 import head as step
from experiments.round15.pairs import timing
from experiments.round16 import evaluate, head, replay
from study import Clock
from test_real import isolated_game

MODES = ("round15", "offline", "light", "mini")
REQUESTS = {
    "counted": "捡起一份口粮",
    "split": "把掉地上的口粮捡回来",
    "shared": "只把掉地上的口粮捡回来",
    "named": "脚底下的口粮捡起来",
}
UNCERTAIN = ("split", "shared")


def orders():
    # All 24 permutations, interleaving each order with its reverse.
    for order in permutations(MODES):
        if order < order[::-1]:
            yield order
            yield order[::-1]


def preflight(adviser, models):
    seen = {
        key(json.loads(line)["text"])
        for split in ("train", "dev")
        for line in (head.OUT / f"{split}.jsonl").read_text().splitlines()
    }
    for branch, text in REQUESTS.items():
        check(key(text) not in seen, "train_or_dev_overlap")
        plan = ground_words.parse(text)
        check(plan and plan.get("target") == "口粮", "changed_noun")
        check(bool(plan.get("uncertain")) == (branch in UNCERTAIN), "changed_branch")
    scores = {}
    for mode in ("light", "mini"):
        model = models[mode]
        scores[mode] = {
            "threshold": model.threshold,
            **{branch: model(REQUESTS[branch]) for branch in UNCERTAIN},
        }
        check(scores[mode]["shared"] >= model.threshold, "not_shared")
        check(
            (scores[mode]["split"] >= model.threshold) == (mode == "light"), "not_split"
        )
    # Warm the actual policy, including any old-model dispatch, before timing.
    for mode in MODES:
        game = evaluate.client(adviser, models, mode)
        for text in REQUESTS.values():
            plan, _ = game.understand(text, Clock())
            check("error" not in plan, "warmup_error")
    return scores


def sample(game, row, mode, branch, start):
    channel = game.tty.control()
    send = channel.send
    keys = []

    def guard(value):
        # No comma, item letter or submission can reach the game. A space is
        # safe only on a verified description of the exact pile made in setup.
        f = game.frame
        if not keys:
            check(value == ":" and f.mode == "play", "forbidden_native_command")
        else:
            check(
                keys == [":"] and value == " " and f.mode == "more",
                "unexpected_followup",
            )
            col = f.at(f.y).rfind("--More--")
            check(col >= 0, "missing_pager")
            lines = [s[col:].strip() for s in f.rows[: f.y]]
            check(
                lines[-4:] == ["Things that are here:", *row["ground_before"]],
                "different_pile",
            )
        keys.append(value)
        send(value)

    check(not game.pending and game.frame.snapshot() == start, "unmatched_start")
    with patch.object(channel, "send", new=guard):
        t = perf_counter()
        state = game.act(REQUESTS[branch], typed=True)
        wall = (perf_counter() - t) * 1000
    event = state["events"][-1]
    data = {
        "mode": mode,
        "branch": branch,
        "keys": keys,
        "act_ms": round(wall, 6),
        "pending": state["pending"],
        **{
            k: event[k]
            for k in ("prediction", "op", "reply", "source", "model", "timing", "turn")
        },
    }
    row["samples"].append(data)
    check(
        "error" not in game.intent and "confirmed" not in game.intent, "invalid_intent"
    )
    check(keys == [s["key"] for s in game.steps], "trace_mismatch")
    check(state["frame"] == start == game.tty.read().snapshot(), "changed_frame")
    used = branch in UNCERTAIN and mode in ("light", "mini")
    check(bool(game.intent.get("pickup_filter_used")) == used, "wrong_head")
    if mode != "round15":
        check((event["timing"]["model_ms"] > 0) == used, "wrong_model_timer")

    if state["pending"] == "ground_pickup":
        data["outcome"] = "named_proposal"
        count = 1 if branch == "counted" else row["pile"]["food ration"]
        question = game.pending
        check(
            keys == [":", " "] and list(question["rows"]) == row["ground_before"],
            "unbound_pile",
        )
        check(
            question["item"].noun == "口粮" and question["count"] == count,
            "wrong_item_or_count",
        )
        check(
            "口粮" in event["reply"] and f"× {count}" in event["reply"],
            "wrong_proposal",
        )
    elif state["pending"] == "confirm":
        data["outcome"] = "generic_proposal"
        check(not keys and event["prediction"] == {"op": "pickup"}, "wrong_generic")
    else:
        data["outcome"] = "stopped"
        check(
            not state["pending"] and not keys and event["op"] in ("unsafe", "unknown"),
            "unexpected_stop",
        )

    if state["pending"]:
        with patch.object(channel, "send", side_effect=AssertionError("key_on_cancel")):
            cancel = game.act("取消", typed=True)
        check(
            not game.steps and not game.pending and cancel["frame"] == start,
            "cancel_failed",
        )
        check("取消" in cancel["events"][-1]["reply"], "missing_cancel")
        data["cancelled"] = True

    expected = "named_proposal"
    if mode == "round15":
        expected = "generic_proposal" if branch == "named" else "stopped"
    elif branch in UNCERTAIN and (
        mode == "offline" or (branch == "split" and mode == "mini")
    ):
        expected = "stopped"
    check(data["outcome"] == expected, f"changed_outcome:{mode}:{branch}")


def trial(game, row, rng, adviser, models, light_step):
    replay.setup(game, row, rng)
    start, pack = game.frame.snapshot(), deepcopy(game.items)
    try:
        for mode in row["order"]:
            game.ground_pickups = mode != "round15"
            game.adviser = None if mode == "offline" else adviser
            game.step_filter = None if mode == "offline" else light_step
            game.pickup_filter = models.get(mode)
            for branch in row["branches"]:
                sample(game, row, mode, branch, start)
    finally:
        game.adviser = game.step_filter = game.pickup_filter = None
    check(
        game.items == pack and game.refresh() and game.items == pack,
        "changed_inventory",
    )
    check(replay.inspect(game) == row["ground_before"], "changed_pile")
    check(game.frame.snapshot() == start and not game.pending, "changed_at_end")
    row["end_turn"] = game.frame.stats["turn"]


def aggregate(samples):
    if not samples:
        return {}
    return {
        "n": len(samples),
        "outcomes": Counter(s["outcome"] for s in samples),
        "cancelled": sum(bool(s.get("cancelled")) for s in samples),
        "models": Counter(s["model"] or "none" for s in samples),
        "act_ms": timing([s["act_ms"] for s in samples]),
        "timing_ms": {
            k: timing([s["timing"][k] for s in samples])
            for k in ("parse_ms", "model_ms", "game_ms")
        },
    }


def run(games):
    rows = []
    rng = random.Random(replay.SEED)
    schedule = tuple(orders())
    factory = partial(
        Adventure, dialogue_mode=True, route_steps=True, review_context=True
    )
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        models, light_step = evaluate.heads(), step.load_light()
        scores = preflight(adviser, models)
        for i in range(games):
            branches = list(REQUESTS)
            offset = (i // 2) % len(branches)
            branches = branches[offset:] + branches[:offset]
            row = {
                "game": i + 1,
                "pile": Counter(
                    {"food ration": 2 + (i // 2) % 2, "sack": 1, "pick-axe": 1}
                ),
                "order": schedule[i % len(schedule)],
                "branches": branches[::-1] if i % 2 else branches,
                "samples": [],
            }
            rows.append(row)
            try:
                with (
                    patch("test_real.Adventure", factory),
                    isolated_game("archeologist") as game,
                ):
                    trial(game, row, rng, adviser, models, light_step)
            except Exception as exc:
                row["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
                break
    finally:
        adviser.pool.shutdown()
    complete = [row for row in rows if "error" not in row]
    samples = [s for r in complete for s in r["samples"]]
    return {
        "requested": games,
        "verified": len(complete),
        "requests": REQUESTS,
        "scores": scores,
        "samples": len(samples),
        "outcomes": Counter(s["outcome"] for s in samples),
        "cancelled": sum(bool(s.get("cancelled")) for s in samples),
        "failures": [r["error"] for r in rows if "error" in r],
        "by_branch": {
            branch: {
                mode: aggregate(
                    [s for s in samples if s["branch"] == branch and s["mode"] == mode]
                )
                for mode in MODES
            }
            for branch in REQUESTS
        },
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=24)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["verified"] != args.games:
        raise SystemExit(1)
