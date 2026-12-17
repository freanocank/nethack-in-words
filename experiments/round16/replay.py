"""Check named, confirmed pile pickups in disposable, model-free vanilla games."""

import argparse
import json
import os
import random
import re
from collections import Counter, defaultdict
from functools import partial
from time import perf_counter
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from test_real import isolated_game

CASES = (
    ("one", "捡起一份口粮", "food ration"),
    ("stack", "捡起口粮", "food ration"),
    ("sack", "捡起麻袋", "sack"),
    ("tool", "捡起镐", "pick-axe"),
)
CANCEL = ("取消", "确认", "好", "确定拿两份")
LABELS = {"food ration": "口粮", "sack": "麻袋", "pick-axe": "镐"}
SEED = 16
NOUN = re.compile(r"\b(food ration|sack|pick-axe)s?\b")


def name(raw):
    match = NOUN.search(raw)
    return match[1] if match else raw


def counts(items):
    result = Counter()
    for item in items:
        result[name(item["raw"])] += item["count"]
    return result


def floor_counts(names):
    result = Counter()
    for raw in names:
        n = raw.split()[0]
        result[name(raw)] += int(n) if n.isdecimal() else 1
    return result


def drain(game):
    # More pages can be caused by other creatures during an actual turn.
    for _ in range(5):
        if game.frame.mode != "more":
            break
        game.press(" ")
    check(game.frame.mode == "play", "unexpected_prompt")


def inspect(game):
    """Independent reference for just the three known items at the starting stairs."""
    before = game.frame
    current = game.press(":")
    if current.mode == "more":
        lines = current.rows[: current.y]
        offset = current.at(current.y).rindex("--More--")
        lines = [line[offset:].strip() for line in lines]
        objects = lines[lines.index("Things that are here:") + 1 :]
        game.press(" ")
    else:
        check(
            current.mode == "play" and "You see here " in current.message,
            "missing_floor",
        )
        objects = [current.message.split("You see here ")[-1].removesuffix(".")]
    check(
        game.frame.mode == "play" and game.frame.stats == before.stats,
        "changed_in_inspection",
    )
    return objects


def setup(game, row, rng):
    check(
        game.adviser is None and game.tty.persistent and game.dialogue_mode,
        "wrong_setup",
    )
    game.ground_pickups = True
    check(game.frame.mode == "play" and game.refresh(), "no_initial_inventory")
    game.steps = []
    stock = counts(game.items)
    row["initial"] = stock
    row["position"] = [game.frame.x, game.frame.y]
    order = list(row["pile"])
    rng.shuffle(order)
    row["drop_order"] = order
    for target in order:
        (item,) = [item for item in game.items if name(item["raw"]) == target]
        n = row["pile"][target]
        check(item["count"] >= n, "insufficient_stock")
        turn = game.frame.stats["turn"]
        prompt = game.press("d")
        check(
            prompt.mode == "item" and "What do you want to drop?" in prompt.message,
            "drop_prompt",
        )
        game.press((str(n) if n < item["count"] else "") + item["letter"])
        drain(game)
        check(game.frame.stats["turn"] == turn + 1, "wrong_drop_turn")
    check(game.refresh(), "inventory_after_drop")
    check(counts(game.items) == stock - row["pile"], "wrong_drop_count")
    row["ground_before"] = inspect(game)
    check(floor_counts(row["ground_before"]) == row["pile"], "wrong_initial_pile")
    row["setup_keys"] = [s["key"] for s in game.steps]
    row["before"] = counts(game.items)
    row["turn"] = game.frame.stats["turn"]


def audit_menu(row, steps, *, explicit_count=False):
    """Read the native labels and check marks independently of application parsing."""
    keys = [s["key"] for s in steps]
    check(keys.count(",") == keys.count("\r") == 1, "missing_or_repeated_submit")
    start = keys.index(",")
    check(keys.index("\r") == start + 2, "unexpected_menu_sequence")
    target, n = row["target"], row["amount"]
    for index in (start, start + 1):
        frame = steps[index]["after"]
        check(
            frame["mode"] == "menu" and frame["message"] == "Pick up what?",
            "wrong_menu",
        )
        check(frame["prompt"].endswith("(end)"), "incomplete_menu")
        check(frame["stats"]["turn"] == row["turn"], "advanced_in_menu")
        labels = re.findall(r"([a-zA-Z]) ([-#+*]) ([^\n]+)", frame["screen"])
        check(len(labels) == len(row["pile"]), "wrong_menu_size")
        check(
            floor_counts(raw for _, _, raw in labels) == row["pile"], "wrong_menu_items"
        )
        selected = [
            (letter, mark, name(raw)) for letter, mark, raw in labels if mark != "-"
        ]
        if index == start:
            check(not selected, "preselected_items")
            continue
        ((letter, mark, actual),) = selected
        check(actual == target, "wrong_object")
        prefix = str(n) if explicit_count or n < row["pile"][target] else ""
        check(
            keys[index] == prefix + letter and mark == ("#" if prefix else "+"),
            "wrong_quantity",
        )
        row.update(letter=letter, mark=mark)


def action(game, row, stage, text, pending=False, **options):
    before = game.frame
    stock = counts(game.items)
    entry = {"stage": stage, "text": text, "turn_before": before.stats["turn"]}
    row["actions"].append(entry)
    channel = game.tty.control()
    with patch.object(channel, "send", wraps=channel.send) as wire:
        t = perf_counter()
        try:
            if stage == "preview":
                state = game.preview(text)
            else:
                state = game.act(text, typed=True, **options)
        finally:
            entry["ms"] = round(1000 * (perf_counter() - t), 4)
            entry["keys"] = [call.args[0] for call in wire.call_args_list]
    keys = entry["keys"]
    entry.update(turn_after=game.frame.stats.get("turn"), mode=game.frame.mode)
    check(game.frame.snapshot() == game.tty.read().snapshot(), "stale_frame")
    if stage == "preview":
        check(
            not keys and not game.pending and game.frame is before, "executed_preview"
        )
        return state["preview_id"]
    event = state["events"][-1]
    entry.update(pending=state["pending"], reply=event["reply"], op=event["op"])
    entry["modes"] = [s["after"]["mode"] for s in game.steps]
    check(event["model"] is None, "used_model")
    check(keys == [s["key"] for s in game.steps], "incomplete_trace")
    check(
        state["pending"] == ("ground_pickup" if pending else None), "unexpected_consent"
    )
    label = LABELS[row["target"]]
    if pending:
        check(
            label in event["reply"]
            and f"× {row['amount']}" in event["reply"]
            and "确定" in event["reply"],
            "wrong_question",
        )
    if stage == "confirm":
        check(
            keys.count(":") == 1 and keys.index(":") < keys.index(","),
            "did_not_recheck_ground",
        )
        audit_menu(row, game.steps)
        entry["message"] = event["message"]
        return
    if pending or stage in ("absent", "too_many"):
        check(keys == [":", " "], "not_read_only")
    else:
        check(not keys, "unexpected_keys")
    after = game.frame
    check(
        after.mode == "play"
        and after.stats == before.stats
        and after.pets == before.pets,
        "changed_status",
    )
    check(
        after.rows[1:] == before.rows[1:]
        and (after.x, after.y) == (before.x, before.y),
        "changed_map",
    )
    check(counts(game.items) == stock, "changed_inventory")


def trial(game, row, rng):
    setup(game, row, rng)
    text = row["request"]
    preview = action(game, row, "preview", text)
    action(game, row, "review_only", text, preview_id=preview, review_only=True)
    action(game, row, "absent", "捡起苹果")
    action(game, row, "too_many", "捡起四份口粮")
    action(game, row, "offer_cancel", text, pending=True)
    action(game, row, "cancel", row["cancel"])
    action(game, row, "stale", "确定")
    action(game, row, "offer", text, pending=True)
    action(game, row, "confirm", "确定")

    # If the game itself paged during the turn, explicitly finish its messages.
    row["pages"] = []
    for _ in range(5):
        if game.frame.mode != "more":
            break
        frame = game.frame
        state = game.act("继续", typed=True)
        keys = [s["key"] for s in game.steps]
        modes = [s["after"]["mode"] for s in game.steps]
        row["pages"].append(
            {
                "message": frame.message,
                "keys": keys,
                "modes": modes,
                "reply": state["events"][-1]["reply"],
                "turn_before": frame.stats.get("turn"),
                "turn_after": game.frame.stats.get("turn"),
            }
        )
        # On the last message the client may refresh inventory to report what changed.
        refresh = keys == [" ", "i", "\x1b"] and modes == ["play", "menu", "play"]
        check(
            (keys == [" "] or refresh) and not state["pending"],
            "unexpected_page_action",
        )
    check(game.frame.mode == "play", "unexpected_prompt")
    check(game.frame.stats["turn"] == row["turn"] + 1, "pickup_turn")
    receipt = game.events[-1]["reply"]
    check(
        receipt.startswith("已捡起")
        and LABELS[row["target"]] in receipt
        and receipt.endswith(f"× {row['amount']}。")
        and not game.ground_receipt,
        "wrong_receipt",
    )
    # A double submit is tested before any inventory probes can reset state.
    action(game, row, "repeat", "确定")
    expected = Counter({row["target"]: row["amount"]})
    check(game.refresh(), "inventory_after_pickup")
    row["after"] = counts(game.items)
    check(row["after"] == row["before"] + expected, "wrong_inventory_delta")
    row["ground_after"] = inspect(game)
    check(
        floor_counts(row["ground_after"]) == row["pile"] - expected,
        "wrong_remaining_pile",
    )
    check([game.frame.x, game.frame.y] == row["position"], "hero_moved")
    check(game.frame.stats["turn"] == row["turn"] + 1, "unexpected_extra_turn")


def run(games):
    rows = []
    rng = random.Random(SEED)
    times = defaultdict(list)
    factory = partial(
        Adventure, dialogue_mode=True, route_steps=True, review_context=True
    )
    for i in range(games):
        case, text, target = CASES[i % len(CASES)]
        n = 2 + (i + i // len(CASES)) % 2
        pile = Counter({"food ration": n, "sack": 1, "pick-axe": 1})
        row = {
            "game": i + 1,
            "case": case,
            "request": text,
            "target": target,
            "pile": pile,
            "amount": n if case == "stack" else 1,
            "cancel": CANCEL[(i + i // len(CASES)) % len(CANCEL)],
            "actions": [],
        }
        rows.append(row)
        try:
            with (
                patch("test_real.Adventure", factory),
                isolated_game("archeologist") as game,
            ):
                trial(game, row, rng)
        except Exception as exc:  # preserve incomplete runs and fail the command below
            row["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            continue
        for action_entry in row["actions"]:
            times[action_entry["stage"]].append(action_entry["ms"])
    complete = [r for r in rows if "error" not in r]
    return {
        "games": games,
        "seed": SEED,
        "successful": len(complete),
        "cases": Counter(r["case"] for r in complete),
        "marked": Counter(r["mark"] for r in complete),
        "letters": Counter(r["letter"] for r in complete),
        "cancel": Counter(r["cancel"] for r in complete),
        "paged": sum(bool(r["pages"]) for r in complete),
        "timing_ms": {k: timing(v) for k, v in times.items()},
        "failures": [r["game"] for r in rows if "error" in r],
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=24)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"]:
        raise SystemExit(1)
