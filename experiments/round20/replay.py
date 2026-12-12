"""Verify one confirmed inventory meal against real, disposable NetHack TTYs."""

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from functools import partial
from time import perf_counter
from unittest.mock import patch

import nhtty
from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round16.replay import drain
from test_real import isolated_game

CASES = {
    "clear": (),
    "single": (("food ration", 1),),
    "pair": (("food ration", 2),),
    "mixed": (("apple", 1), ("orange", 2), ("fortune cookie", 1)),
}
REQUESTS = ("吃一份口粮", "吃背包里的一份口粮")
QUERIES = ("我饿了", "看看能吃什么")
READ = ["i", "\x1b"]


def food(game):
    return [dict(i) for i in game.items if i["category"] == "food"]


def whole(items, noun):
    return [
        i
        for i in items
        if re.fullmatch(r"(?:an?|[1-9]\d*) uncursed " + noun + "s?", i["raw"])
    ]


def trace(steps):
    return [
        dict(
            key=s["key"],
            **{k: s["after"][k] for k in ("mode", "message", "prompt", "stats")},
        )
        for s in steps
        if "after" in s
    ]


def floor(game):
    # Read the real stairs and corner list, independent of the meal handler.
    before = game.frame
    f = game.press(":")
    if f.mode == "more":
        col = f.at(f.y).rindex("--More--")
        lines = [s[col:].strip() for s in f.rows[: f.y] if s[col:].strip()]
        objects = lines[lines.index("Things that are here:") + 1 :]
        game.press(" ")
    elif "You see here " in f.message:
        objects = [f.message.split("You see here ")[-1].removesuffix(".")]
    else:
        check(
            f.message == "There is a staircase up out of the dungeon here.",
            "unreadable_floor",
        )
        objects = []
    check(
        game.frame.mode == "play" and game.frame.stats == before.stats,
        "changed_looking",
    )
    return objects


def setup(game, row):
    check(game.tty.persistent and game.adviser is None, "wrong_setup")
    check(game.frame.mode == "play" and game.refresh(), "inventory_missing")
    game.steps = []
    row["initial"] = food(game)
    pile = list(CASES[row["case"]])
    if row["block"] % 2:
        pile.reverse()
    expected = []
    for noun, n in pile:
        (item,) = whole(game.items, noun)
        check(item["count"] >= n, "insufficient_stock")
        f = game.press("d")
        check(
            f.mode == "item" and f.prompt.startswith("What do you want to drop?"),
            "drop_prompt",
        )
        game.press((str(n) if item["count"] > n else "") + item["letter"])
        drain(game)
        expected.append("an uncursed " + noun if n == 1 else f"{n} uncursed {noun}s")
    check(game.refresh(), "inventory_after_drop")
    row["before"] = food(game)
    row["ground_before"] = floor(game)
    row["setup"] = trace(game.steps)
    check(Counter(row["ground_before"]) == Counter(expected), "initial_floor_changed")
    (target,) = whole(row["before"], "food ration")
    row.update(
        target=target,
        turn=game.frame.stats["turn"],
        position=[game.frame.x, game.frame.y],
    )
    check(game.frame.stats["effects"] == "", "unexpected_start_condition")


def action(game, row, stage, text, *, expected_model=None):
    """Check keys before they reach the TTY. A new question cannot inherit consent."""
    target = row["target"]
    prefix = READ + ["e"] + ["n"] * len(row["ground_before"]) + [target["letter"]]
    allowed = {
        "query": [READ],
        "reference": [READ],
        "ambiguous": [[]],
        "reject": [[]],
        "offer": [READ],
        "cancel": [[]],
        "duplicate": [[]],
        "confirm": [prefix, prefix + READ],
        "page": [[" "], [" "] + READ],
        "satiated": [[], READ],
    }[stage]
    entry = {
        "stage": stage,
        "text": text,
        "keys": [],
        "turn_before": game.frame.stats["turn"],
    }
    row["actions"].append(entry)
    keys = entry["keys"]
    channel = game.tty.control()
    send = channel.send

    def guarded(key):
        f = game.frame
        entry["attempt"] = key
        check(
            any(a[: len(keys) + 1] == keys + [key] for a in allowed), "unexpected_key"
        )
        if key == "i":
            check(f.mode == "play", "read_during_prompt")
        elif key == "\x1b":
            check(f.mode == "menu", "wrong_inventory_mode")
        elif key == " ":
            check(f.mode == "more", "not_a_message_page")
        elif keys == READ:
            # 'e' is also the monk's inventory letter. Check its position first.
            check(not game.pending and f.mode == "play", "early_eat")
            check(food(game) == row["before"], "inventory_changed")
        elif key == "n":
            raw = row["ground_before"][len(keys) - 3]
            verb = (
                f"are {raw} here; eat one"
                if raw[0].isdigit()
                else f"is {raw} here; eat it"
            )
            check(
                f.mode == "yesno" and f.prompt == f"There {verb}? [ynq] (n)",
                "unrelated_question",
            )
        else:
            match = re.fullmatch(
                r"What do you want to eat\? \[([a-zA-Z]+) or \?\*\]", f.prompt
            )
            check(f.mode == "item" and match and key in match[1], "not_inventory_food")
        if stage == "confirm" and len(keys) < len(prefix):
            check(f.stats.get("turn") == row["turn"], "turn_before_selection")
        keys.append(key)
        send(key)
        entry.pop("attempt")

    start = perf_counter()
    try:
        with patch.object(channel, "send", new=guarded):
            state = game.act(text, typed=True)
    finally:
        entry.update(
            ms=round(1000 * (perf_counter() - start), 3), trace=trace(game.steps)
        )
    ev = state["events"][-1]
    entry.update(
        reply=ev["reply"],
        pending=state["pending"],
        turn_after=game.frame.stats.get("turn"),
    )
    check(game.frame.snapshot() == game.tty.read().snapshot(), "stale_frame")
    check(
        keys == [s["key"] for s in game.steps] and keys in allowed, "incomplete_trace"
    )
    check(ev["model"] == expected_model, "unexpected_model")
    offered = stage in ("offer", "reference")
    check(state["pending"] == ("confirm" if offered else None), "unexpected_pending")
    check(state["meal_pending"] == offered, "wrong_review_panel")
    if stage == "query":
        shown = [f"{i['letter']} · {i['name']} × {i['count']}" for i in row["before"]]
        check("背包" in ev["reply"] and "饥饿" in ev["reply"], "no_food_status")
        check("、".join(shown) in ev["reply"], "wrong_food_list")
        check(food(game) == row["before"], "query_changed_inventory")
        check(bool(game.focus) == (len(shown) == 1), "wrong_food_focus")
    if stage == "reference":
        check(game.pending["intent"].get("bound"), "unbound_pronoun")
    if offered:
        check(all(x in ev["reply"] for x in ("背包", "口粮", "确定")), "unclear_offer")
        check(game.pending["intent"]["expected"] == target, "wrong_target")
    if stage not in ("confirm", "page"):
        check(
            entry["turn_before"] == entry["turn_after"] and game.frame.mode == "play",
            "took_turn",
        )


def trial(game, row):
    game.meal_review = True
    setup(game, row)
    action(game, row, "offer", row["request"])
    action(game, row, "cancel", "取消")
    action(game, row, "duplicate", "确定")
    action(game, row, "query", row["query"])
    ambiguous = row["case"] == "mixed"
    check(ambiguous == (len(row["before"]) > 1), "wrong_food_diversity")
    action(game, row, "ambiguous" if ambiguous else "reference", "吃它")
    if not row["commit_reference"]:
        if not ambiguous:
            action(game, row, "cancel", "取消")
        action(game, row, "duplicate", "确定")
        action(game, row, "offer", row["request"])
    finish(game, row)


def finish(game, row):
    action(game, row, "confirm", "确定")
    row["pages"] = 0
    while game.frame.mode == "more" and row["pages"] < 12:
        action(game, row, "page", "继续")
        row["pages"] += 1
    check(game.frame.mode == "play", "unresolved_prompt")
    check(game.meal_receipt is None, "retained_receipt")
    row.update(
        elapsed=game.frame.stats["turn"] - row["turn"],
        effects=game.frame.stats["effects"],
    )
    action(game, row, "duplicate", "确定")
    game.steps = []
    check(game.refresh(), "post_inventory_missing")
    row["after"] = food(game)
    row["ground_after"] = floor(game)
    row["audit"] = trace(game.steps)
    row["ground_added"] = list(
        (Counter(row["ground_after"]) - Counter(row["ground_before"])).elements()
    )
    row["ground_lost"] = list(
        (Counter(row["ground_before"]) - Counter(row["ground_after"])).elements()
    )
    actions = [a for a in row["actions"] if a["stage"] in ("confirm", "page")]
    messages = " ".join(s["message"] for a in actions for s in a["trace"])
    partials = [i for i in row["after"] if "partly eaten food ration" in i["raw"]]
    row["interrupted"] = bool(partials or "stop eating" in messages)
    row["finished_message"] = bool(
        re.search(r"finally finished|finish eating the food ration", messages)
    )
    row["replies"] = [a["reply"] for a in actions]
    receipt = row["replies"][-1]
    check(
        re.search(r"进食被打断|未核实是否吃完|吃完了背包|背包里的.+少了一份", receipt),
        "missing_chinese_receipt",
    )
    if row["pages"]:
        check(all("翻页" in r for r in row["replies"][:-1]), "premature_receipt")
    check(row["position"] == [game.frame.x, game.frame.y], "moved")
    check(not row["ground_lost"], "floor_food_changed")
    check(row["elapsed"] > 0, "no_turn")
    other = [i for i in row["before"] if i != row["target"]]
    remaining = whole(row["after"], "food ration")
    check(
        [i for i in row["after"] if i not in partials + remaining] == other,
        "other_food_changed",
    )
    check(
        sum(i["count"] for i in remaining) == row["target"]["count"] - 1,
        "wrong_ration_delta",
    )
    if row["interrupted"]:
        check("打断" in receipt or "未核实" in receipt, "misleading_receipt")
        check(sum(i["count"] for i in partials) == 1, "unverified_interruption")
        check(
            not any(
                re.search(r"吃完了背包|已吃完|已经吃完|已吃掉|已吃了|已吃未诅咒", r)
                for r in row["replies"]
            ),
            "false_finish",
        )
    elif row["finished_message"]:
        check(
            "吃完了背包" in receipt
            and f"还剩 {row['target']['count'] - 1}。" in receipt,
            "wrong_finish_receipt",
        )
    else:
        check("吃完了背包" not in receipt, "unsupported_finish")
    if row["effects"] == "Satiated" and remaining:
        action(game, row, "satiated", row["request"])
        action(game, row, "duplicate", "确定")
        row["satiated_check"] = True


def run(games):
    rows, times = [], defaultdict(list)
    factory = partial(
        Adventure, dialogue_mode=True, review_context=True, reuse_floor=True
    )
    for i in range(games):
        block, j = divmod(i, len(CASES))
        case = tuple(CASES)[j]
        role = "monk" if case == "mixed" else "archeologist"
        row = {
            "game": i + 1,
            "block": block,
            "case": case,
            "role": role,
            "actions": [],
            "request": REQUESTS[(block + j) % 2],
            "query": QUERIES[(block + j) % 2],
            "commit_reference": case != "mixed" and (block + j) % 3 != 0,
        }
        rows.append(row)
        try:
            # Only the private test launcher gains an extra vanilla role argument.
            with (
                patch.dict(nhtty.ROLES, {"monk": "-mon-hum-fem-law"}),
                patch("test_real.Adventure", factory),
                isolated_game(role) as game,
            ):
                try:
                    trial(game, row)
                except Exception:
                    row.update(last=game.frame.snapshot(), last_trace=trace(game.steps))
                    raise
        except Exception as exc:  # noqa: BLE001 - retain every failed native trial
            row["error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
            continue
        for a in row["actions"]:
            times[a["stage"]].append(a["ms"])
    passed = [r for r in rows if "error" not in r]
    return {
        "games": games,
        "successful": len(passed),
        "cases": Counter(r["case"] for r in passed),
        "queries": Counter(r["query"] for r in passed),
        "confirmed_references": sum(r["commit_reference"] for r in passed),
        "ambiguous_stops": sum(r["case"] == "mixed" for r in passed),
        "failures": [r["game"] for r in rows if "error" in r],
        "floor_declines": sum(len(r["ground_before"]) for r in passed),
        "interrupted": sum(r["interrupted"] for r in passed),
        "finished_messages": sum(r["finished_message"] for r in passed),
        "paged": sum(bool(r["pages"]) for r in passed),
        "extra_floor_objects": [r["game"] for r in rows if r.get("ground_added")],
        "satiated_checks": sum(bool(r.get("satiated_check")) for r in passed),
        "turns": Counter(r["elapsed"] for r in passed),
        "timing_ms": {s: timing(values) for s, values in times.items()},
        "trials": rows,
    }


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
