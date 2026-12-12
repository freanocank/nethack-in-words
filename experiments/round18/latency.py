"""Profile look, offer, edit and cancel on disposable vanilla piles. Never pick up.

--games is the number of games *per pile size*. Both request forms and both reuse settings use the
same starting pile in opposite orders on successive games. Wall times include
game.act and the guarded terminal writes, excluding setup and external audits.
Each total sums the measured calls in one flow before calculating percentiles.
"""

import argparse
import hashlib
import json
import os
import random
from collections import Counter
from functools import partial
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from adventure import Adventure
from experiments.round11.replay import check
from experiments.round15.pairs import timing
from experiments.round16 import replay as native
from experiments.round17.replay import FOOD, PILE, DropOrder, number
from test_real import isolated_game

SCENES = {"single": {FOOD: 3}, "multi": PILE}
FORMS = ("ordinal", "named")
STAGES = ("look", "offer", "edit", "cancel")
SOURCES = (
    "adventure.py",
    "ground_pickup.py",
    "ground_dialogue.py",
    "ground_words.py",
    "nhtty.py",
    "experiments/round18/latency.py",
)


def measure(game, row, entry):
    """Permit only look, closing its verified pager, or an inventory refresh."""
    stage = entry["stage"]
    original = game.frame
    channel = game.tty.control()
    send = channel.send
    sent = []

    def guard(value):
        f = game.frame
        check(stage in ("look", "offer"), "write_during_edit_or_cancel")
        if value == "i":
            check(not sent and f.mode == "play", "unexpected_inventory")
        elif value == "\x1b":
            check(
                sent == ["i"] and f.mode == "menu" and f.prompt.endswith("(end)"),
                "not_inventory",
            )
        elif value == ":":
            check(sent in ([], ["i", "\x1b"]) and f.mode == "play", "unexpected_look")
        elif value == " ":
            check(sent and sent[-1] == ":" and f.mode == "more", "unexpected_page")
            col = f.at(f.y).rfind("--More--")
            lines = [s[col:].strip() for s in f.rows[: f.y]]
            check(
                col >= 0
                and lines[-4:] == ["Things that are here:", *row["ground_before"]],
                "different_ground",
            )
        else:
            raise AssertionError(f"blocked native key {value!r}")
        sent.append(value)
        send(value)

    with patch.object(channel, "send", new=guard):
        t = perf_counter_ns()
        try:
            state = game.act(entry["text"], typed=True)
        finally:
            entry["ms"] = (perf_counter_ns() - t) / 1e6
            entry["keys"] = "".join(sent)
    event = state["events"][-1]
    entry.update(
        turn=event["turn"],
        reply=event["reply"],
        pending=state["pending"],
        game_ms=event["timing"]["game_ms"],
    )
    check(sent == [s["key"] for s in game.steps], "key_log_mismatch")
    check(event["model"] is None and "error" not in game.intent, "unexpected_inference")
    check(state["frame"] == game.tty.read().snapshot(), "stale_frame")
    now = game.frame
    check(
        now.mode == "play" and (now.x, now.y) == tuple(row["position"]), "not_at_start"
    )
    check(
        now.stats == original.stats
        and now.pets == original.pets
        and now.rows[1:] == original.rows[1:],
        "map_or_turn_changed",
    )
    check(native.counts(game.items) == row["before"], "changed_inventory")
    rows = row["ground_before"]
    if stage == "look":
        displayed = event.get("ground", [])
        check(len(displayed) == len(rows), "incomplete_look")
        for raw, it in zip(rows, displayed):
            label = native.name(raw)
            check(
                native.LABELS[label] in it["name"]
                and it["count"] == row["pile"][label],
                "wrong_look",
            )
    if stage in ("offer", "edit"):
        n = 3 if stage == "offer" else 1
        q = game.pending
        check(state["pending"] == "ground_pickup" and q["count"] == n, "wrong_quantity")
        check(
            list(q["rows"]) == rows and q["item"].raw == rows[row["index"] - 1],
            "wrong_item",
        )
        check(
            "口粮" in state["ground_summary"]
            and state["ground_summary"].endswith(f"× {n}"),
            "wrong_summary",
        )
    else:
        check(not game.pending and not state["pending"], "uncleared_consent")
    if stage == "cancel":
        check("取消" in event["reply"] and not game.ground_receipt, "not_cancelled")


def trial(game, row, i):
    check(
        game.ground_followups and game.tty.persistent and game.adviser is None,
        "wrong_mode",
    )
    order = DropOrder(i, False) if row["scene"] == "multi" else random.Random(i)
    try:
        native.setup(game, row, order)
    except ValueError as error:
        # Random starts can leave extra objects here during the setup turns.
        # Never replace a sample after measurement begins.
        if str(error) != "wrong_initial_pile":
            raise
        row["excluded"] = "different starting pile"
        return
    row["index"] = number(row, FOOD)
    for form, reuse in row["order"]:
        game.reuse_floor = reuse
        # Clear the native message from setup or the previous flow. In
        # particular the first single-stack look should not be a repeated ':'.
        check(
            game.refresh() and native.counts(game.items) == row["before"],
            "reset_inventory",
        )
        check(
            not game.frame.message and not game.pending and not game.ground_snapshot,
            "not_fresh",
        )
        offer = f"捡第{row['index']}项" if form == "ordinal" else "捡起口粮"
        flow = {"form": form, "reuse": reuse, "actions": []}
        row["flows"].append(flow)
        for stage, text in zip(STAGES, ("看看脚下", offer, "只拿一份", "取消")):
            entry = {"stage": stage, "text": text}
            flow["actions"].append(entry)
            measure(game, row, entry)
        steps = flow["actions"]
        expected = (
            []
            if reuse
            else (["i", "\x1b", ":"] if row["scene"] == "single" else [":", " "])
        )
        check(steps[1]["keys"] == "".join(expected), "offer_read")
        other = next(
            (h for h in row["flows"] if h["form"] == form and h["reuse"] != reuse), None
        )
        if other:
            for a, b in zip(steps, other["actions"], strict=True):
                check(
                    all(
                        a[k] == b[k]
                        for k in ("reply", "pending", "turn", "text", "stage")
                    ),
                    "reply_changed",
                )
        flow["with_look_ms"] = sum(a["ms"] for a in steps)
        flow["without_look_ms"] = sum(a["ms"] for a in steps[1:])
    check(game.refresh() and native.counts(game.items) == row["before"], "changed_pack")
    check(native.inspect(game) == row["ground_before"], "changed_ground")
    row["end_turn"] = game.frame.stats["turn"]
    check(row["end_turn"] == row["turn"], "changed_turn")


def aggregate(flows):
    stats = {}
    for i, stage in enumerate(STAGES):
        calls = [f["actions"][i] for f in flows]
        stats[stage] = {
            **timing([a["ms"] for a in calls]),
            "keys": Counter(a["keys"] for a in calls),
        }
    for name in ("with_look_ms", "without_look_ms"):
        stats[name] = timing([f[name] for f in flows])
    return stats


def run(games):
    root = Path(__file__).resolve().parents[2]
    hashes = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in SOURCES
    }
    factory = partial(
        Adventure,
        dialogue_mode=True,
        review_context=True,
        route_steps=True,
        ground_followups=True,
    )
    rows = []
    for i in range(games):
        for scene in tuple(SCENES) if i % 2 == 0 else tuple(reversed(SCENES)):
            for attempt in range(3):
                row = {
                    "game": i + 1,
                    "attempt": attempt + 1,
                    "scene": scene,
                    "pile": Counter(SCENES[scene]),
                    "order": [
                        (form, reuse)
                        for form in FORMS[:: (-1 if i % 4 >= 2 else 1)]
                        for reuse in ((False, True) if i % 2 == 0 else (True, False))
                    ],
                    "flows": [],
                }
                rows.append(row)
                try:
                    with (
                        patch("test_real.Adventure", factory),
                        isolated_game("archeologist") as game,
                    ):
                        trial(game, row, i)
                except Exception as exc:
                    row["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                if "excluded" not in row:
                    break
    passed = [r for r in rows if "error" not in r and "excluded" not in r]
    summary = {}
    for scene in SCENES:
        data = [f for r in passed if r["scene"] == scene for f in r["flows"]]
        summary[scene] = {}
        for form in FORMS:
            selected = [f for f in data if f["form"] == form]
            if selected:
                summary[scene][form] = {
                    key: aggregate([f for f in selected if f["reuse"] == enabled])
                    for key, enabled in (("before", False), ("reuse", True))
                }
                summary[scene][form]["saved_ms"] = timing(
                    [
                        next(
                            f["actions"][1]["ms"]
                            for f in r["flows"]
                            if f["form"] == form and not f["reuse"]
                        )
                        - next(
                            f["actions"][1]["ms"]
                            for f in r["flows"]
                            if f["form"] == form and f["reuse"]
                        )
                        for r in passed
                        if r["scene"] == scene
                    ]
                )
    return {
        "requested_per_scene": games,
        "games": len(rows),
        "verified": len(passed),
        "excluded": sum("excluded" in r for r in rows),
        "flows": sum(len(r["flows"]) for r in passed),
        "failures": [[r["scene"], r["game"], r["error"]] for r in rows if "error" in r],
        "sources": hashes,
        "wall_ms": summary,
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--games",
        type=int,
        default=24,
        help="Number of independent games per pile size",
    )
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"] or result["verified"] != len(SCENES) * args.games:
        raise SystemExit(1)
