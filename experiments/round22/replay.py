"""Bind meal ordinals and corrections to a single live list in private NetHack games."""

import argparse
import json
import os
import re
from collections import Counter
from time import perf_counter
from unittest.mock import patch

from experiments.round11.replay import check
from experiments.round20 import replay as native

ORDINARY_FLOOR = native.floor
BLIND_STAIRS = (
    "You try to feel what is lying here on the stairs.  "
    "There is a staircase up out of the dungeon here.--More--"
)
MIXED = (
    (("吃第二项", 2), ("换第三项", 3), ("还是吃第一项", 1)),
    (("吃第三项", 3), ("换第二项", 2)),
    (("吃第二项", 2), ("换第三项", 3)),
)


def audit_floor(game):
    """A blind look can lead with a message page, not the pile itself."""
    before = game.frame
    if "Blind" not in before.stats.get("effects", "").split():
        return ORDINARY_FLOOR(game)
    check(before.mode == "play", "blind_look_not_ready")
    view = game.press(":")
    if view.mode == "more" and view.y == 0:
        check(
            view.prompt == view.message == BLIND_STAIRS and view.stats == before.stats,
            "unknown_blind_message",
        )
        view = game.press(" ")
    if view.mode == "more" and view.y > 0 and view.prompt.endswith("--More--"):
        col = view.at(view.y).rindex("--More--")
        lines = [s[col:].strip() for s in view.rows[: view.y] if s[col:].strip()]
        check("Things that are here:" in lines, "unreadable_blind_list")
        objects = lines[lines.index("Things that are here:") + 1 :]
        check(bool(objects), "missing_blind_items")
        game.press(" ")
    else:
        found = re.fullmatch(r"You feel here (.+)\.", view.message)
        check(view.mode == "play" and found, "unverified_blind_floor")
        objects = [found[1]]
    check(
        game.frame.mode == "play"
        and game.frame.stats == before.stats
        and (game.frame.x, game.frame.y) == (before.x, before.y),
        "changed_during_blind_look",
    )
    return objects


def listing(items):
    return [
        {
            "index": n,
            "letter": item["letter"],
            "name": item["name"],
            "count": item["count"],
            "request": f"吃第{n}项",
        }
        for n, item in enumerate(items, 1)
    ]


def probe(game, row, stage, text, index=None):
    """Read once for a query. Enforce a completely silent wire for every proposal."""
    before = game.frame.snapshot()
    channel = game.tty.control()
    send = channel.send
    keys = []
    allowed = native.READ if stage == "query" else []
    entry = {"stage": stage, "text": text, "index": index, "keys": keys}
    row["actions"].append(entry)

    def guard(key):
        entry["attempt"] = key
        check(allowed[: len(keys) + 1] == keys + [key], "unexpected_proposal_key")
        check(game.frame.mode == ("play" if key == "i" else "menu"), "unexpected_mode")
        keys.append(key)
        send(key)
        entry.pop("attempt")

    start = perf_counter()
    try:
        with patch.object(channel, "send", new=guard):
            state = game.act(text, typed=True)
    finally:
        entry.update(
            ms=round(1000 * (perf_counter() - start), 3), trace=native.trace(game.steps)
        )
    event = state["events"][-1]
    entry.update(
        reply=event["reply"],
        pending=state["pending"],
        rows=state["meal_rows"],
        summary=state["meal_summary"],
        turn=game.frame.stats.get("turn"),
    )
    check(keys == allowed == [s["key"] for s in game.steps], "wrong_read_count")
    check(
        game.frame.mode == "play" and state["frame"] == game.tty.read().snapshot(),
        "stale_map",
    )
    check(not event["model"] and not event["timing"]["model_ms"], "unexpected_model")
    check(
        game.frame.stats == before["stats"] and entry["turn"] == row["turn"],
        "turn_during_review",
    )
    check(native.food(game) == row["before"], "inventory_changed")
    check(state["meal_rows"] == listing(row["before"]), "wrong_order_or_labels")
    if stage == "query":
        check(not state["pending"] and not state["meal_pending"], "query_executed")
        check("背包" in event["reply"] and "饥饿" in event["reply"], "no_food_status")
        numbered = "、".join(
            f"{n}. {i['letter']} · {i['name']} × {i['count']}"
            for n, i in enumerate(row["before"], 1)
        )
        check(numbered in event["reply"], "wrong_numbered_reply")
        return
    check(before == state["frame"], "changed_during_proposal")
    check(state["pending"] == "confirm" and state["meal_pending"], "no_review")
    intent = game.pending["intent"]
    target = row["before"][index - 1]
    check(
        intent.get("meal_index") == index and intent.get("expected") == target,
        "wrong_item",
    )
    check(intent["op"] == "eat" and intent.get("count", 1) == 1, "wrong_action")
    label = f"{target['letter']} · {target['name']} × 1"
    check(label in entry["summary"] and "背包" in entry["summary"], "wrong_summary")


def cleared(game, row, stage, text):
    native.action(game, row, stage, text)
    check(not game.state()["meal_rows"], "retained_list")


FRUIT_MESSAGES = {
    "apple": "Delicious!  Must be a Macintosh!",
    "orange": "This orange is delicious!",
}


def exact_start(message, noun):
    # Check the exact native sentence before any later turn messages.
    prefix, marker, rest = message.partition(FRUIT_MESSAGES[noun])
    return (
        bool(marker)
        and not prefix
        and (not rest or rest.startswith(("  ", "--More--")))
    )


def fruit(game, row):
    """Round 20's wire guard is generic, but its postcondition is ration-specific."""
    cleared(game, row, "confirm", "确定")
    row["pages"] = 0
    while game.frame.mode == "more" and row["pages"] < 12:
        cleared(game, row, "page", "继续")
        row["pages"] += 1
    check(game.frame.mode == "play" and not game.meal_receipt, "unresolved_meal")
    row.update(
        elapsed=game.frame.stats["turn"] - row["turn"],
        effects=game.frame.stats["effects"],
    )
    cleared(game, row, "duplicate", "确定")
    game.steps = []
    check(game.refresh(), "missing_inventory")
    row["after"] = native.food(game)
    row["ground_after"] = native.floor(game)
    row["audit"] = native.trace(game.steps)
    row["ground_added"] = list(
        (Counter(row["ground_after"]) - Counter(row["ground_before"])).elements()
    )
    row["ground_lost"] = list(
        (Counter(row["ground_before"]) - Counter(row["ground_after"])).elements()
    )
    row["end_position"] = [game.frame.x, game.frame.y]
    remaining = audit_fruit(row)
    if row["effects"] == "Satiated" and remaining:
        cleared(game, row, "satiated", row["request"])
        cleared(game, row, "duplicate", "确定")
        row["satiated_check"] = True


def audit_fruit(row):
    """Evaluate the observed game independently of the client's Chinese receipt."""
    target, noun = row["target"], row["noun"]
    remaining = native.whole(row["after"], noun)
    actions = [a for a in row["actions"] if a["stage"] in ("confirm", "page")]
    # Ignore pre-meal prompts and the post-meal inventory menu. Only the
    # selected food letter and explicit page advances can produce evidence.
    selected = actions[0]["trace"][3 + len(row["ground_before"])]
    check(selected["key"] == target["letter"], "wrong_letter")
    frames = [selected] + [a["trace"][0] for a in actions[1:]]
    messages = [f["message"] for f in frames]
    row["macintosh"] = any(exact_start(m, "apple") for m in messages)
    row["macintosh_more"] = any(
        f["mode"] == "more" and exact_start(f["message"], "apple") for f in frames
    )
    check(not row["macintosh"] or noun == "apple", "unexpected_apple_message")
    row["replies"] = [a["reply"] for a in actions]
    partials = [i for i in row["after"] if "partly eaten " + noun in i["raw"]]
    row["interrupted"] = bool(partials) or any("stop eating" in m for m in messages)
    row["finished_message"] = not row["interrupted"] and (
        row["macintosh"]
        or any(
            re.search(
                rf"You finish eating|You're finally finished|You consume|This {noun} is delicious",
                m,
            )
            for m in messages
        )
    )
    check(row["elapsed"] >= 0, "turn_regressed")
    check(row["position"] == row["end_position"], "changed_tile")
    check(
        row["audit"][-1]["stats"]["turn"] == row["turn"] + row["elapsed"],
        "turn_changed_during_audit",
    )
    if row["elapsed"] == 0:
        check(
            any(exact_start(m, noun) for m in messages),
            "same_turn_without_exact_message",
        )
        check(not row["interrupted"], "same_turn_interrupted")
    check(not row["ground_lost"], "ground_changed")
    check(
        [i for i in row["after"] if i not in remaining + partials]
        == [i for i in row["before"] if i != target],
        "other_food_changed",
    )
    left = target["count"] - 1
    check(sum(i["count"] for i in remaining) == left, "wrong_consumption")
    check(
        len(remaining) == int(left > 0)
        and all(
            i["letter"] == target["letter"] and i["name"] == target["name"]
            for i in remaining
        ),
        "changed_food_stack",
    )
    row["same_turn_meal"] = row["elapsed"] == 0
    check(all("翻页" in r for r in row["replies"][:-1]), "premature_receipt")
    receipt = row["replies"][-1]
    if row["interrupted"]:
        check(sum(i["count"] for i in partials) == 1, "missing_partial")
        check(
            ("打断" in receipt or "未核实" in receipt) and "吃完了" not in receipt,
            "false_finish",
        )
    else:
        check(
            target["name"] in receipt and f"还剩 {left}。" in receipt, "wrong_receipt"
        )
        check(
            ("吃完了背包" in receipt) == row["finished_message"], "unsupported_finish"
        )
    return remaining


def trial(game, row):
    game.meal_list = game.meal_review = True
    native.setup(game, row)
    mixed = row["case"] == "mixed"
    check(len(row["before"]) == (4 if mixed else 1), "wrong_food_count")
    cleared(game, row, "reject", "吃第一项")

    def query():
        probe(game, row, "query", row["query"])

    query()
    cleared(game, row, "ambiguous", "吃它" if mixed else "吃第二项")
    cleared(game, row, "duplicate", "确定")

    query()
    probe(game, row, "ordinal", "吃第4项" if mixed else "吃第1项", 4 if mixed else 1)
    cleared(game, row, "cancel", "取消")
    cleared(game, row, "duplicate", "确定")
    cleared(game, row, "reject", "吃第一项")

    query()
    probe(game, row, "ordinal", "吃第一项", 1)
    cleared(game, row, "reject", "换第一项还是第二项")
    cleared(game, row, "duplicate", "确定")

    query()
    sequence = MIXED[row["block"] % len(MIXED)] if mixed else (("吃它", 1),)
    row["commit_reference"] = not mixed
    for n, (text, index) in enumerate(sequence):
        probe(
            game, row, "edit" if n else "ordinal" if mixed else "reference", text, index
        )
    row["index"] = sequence[-1][1]
    row["target"] = row["before"][row["index"] - 1]
    noun = ("food ration", "apple", "orange")[row["index"] - 1]
    row["noun"] = noun
    check(
        native.whole(row["before"], noun) == [row["target"]], "unexpected_native_order"
    )
    if noun == "food ration":
        native.finish(game, row)
    else:
        fruit(game, row)
    check(not game.state()["meal_rows"], "retained_after_meal")


def run(games):
    with (
        patch.object(native, "trial", trial),
        patch.object(native, "floor", audit_floor),
    ):
        result = native.run(games)
    passed = [r for r in result["trials"] if "error" not in r]
    actions = [a for r in passed for a in r["actions"]]
    result.update(
        consumed=Counter(r["noun"] for r in passed),
        macintosh=sum(bool(r.get("macintosh")) for r in passed),
        macintosh_more=sum(bool(r.get("macintosh_more")) for r in passed),
        same_turn_meals=sum(bool(r.get("same_turn_meal")) for r in passed),
        final_indices=Counter(r["index"] for r in passed),
        queries=Counter(a["text"] for a in actions if a["stage"] == "query"),
        zero_key=Counter(a["stage"] for a in actions if not a["keys"]),
        ambiguous_stops=sum(a["stage"] == "ambiguous" for a in actions),
        duplicates=sum(a["stage"] == "duplicate" for a in actions),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"]:
        raise SystemExit(1)
