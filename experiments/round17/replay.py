"""Exercise ground-list references and quantity corrections in private vanilla games."""

import argparse
import json
import os
from collections import Counter, defaultdict
from functools import partial
from itertools import permutations
from time import perf_counter
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round16 import replay as native
from test_real import isolated_game

FOOD = "food ration"
PILE = {FOOD: 3, "sack": 1, "pick-axe": 1}
# Case, target, initial text (None means just the row number), initial quantity,
# and the expected selection *after each* edit. The final quantity is committed.
CASES = (
    ("ordinal", FOOD, None, 3, (("只拿一份", 1), ("再多拿一份", 2))),
    ("first", FOOD, "第一项只拿一份", 1, ()),
    ("sack", "sack", None, 1, ()),
    ("tool", "pick-axe", None, 1, ()),
    (
        "keep",
        FOOD,
        "捡起一份口粮",
        1,
        (("全拿走", 3), ("只拿一份", 1), ("地上留一份", 2)),
    ),
    ("all", FOOD, "捡起口粮", 3, (("改成两份", 2), ("只拿一份", 1), ("全拿走", 3))),
)
REJECT = ("取消", "改成四份", "改成一两份")


class DropOrder:
    """Replace the previous round's random shuffle with balanced permutations."""

    def __init__(self, index, first):
        orders = [o for o in permutations(PILE) if not first or o[-1] == FOOD]
        self.order = orders[index % len(orders)]

    def shuffle(self, items):
        items[:] = self.order


def number(row, target):
    return [native.name(raw) for raw in row["ground_before"]].index(target) + 1


def ordinal(row, target):
    index = number(row, target)
    digit = "一二三"[index - 1] if row["chinese"] else str(index)
    return f"捡第{digit}项"


def probe(game, row, stage, text, target=None, quantity=None):
    """Only a verified description may reach the terminal before confirmation."""
    start = game.frame.snapshot()
    channel = game.tty.control()
    send = channel.send
    keys = []
    entry = {"stage": stage, "text": text, "keys": keys, "expected": quantity}
    row["actions"].append(entry)

    def guard(value):
        check(stage in ("look", "ordinal", "first", "named"), "unexpected_key")
        frame = game.frame
        if not keys:
            check(value == ":" and frame.mode == "play", "unexpected_command")
        else:
            check(
                keys == [":"] and value == " " and frame.mode == "more",
                "unexpected_page",
            )
            col = frame.at(frame.y).rfind("--More--")
            lines = [s[col:].strip() for s in frame.rows[: frame.y]]
            check(
                col >= 0
                and lines[-4:] == ["Things that are here:", *row["ground_before"]],
                "changed_pile",
            )
        keys.append(value)
        send(value)

    with patch.object(channel, "send", new=guard):
        t = perf_counter()
        state = game.act(text, typed=True)
        entry["ms"] = round(1000 * (perf_counter() - t), 4)
    event = state["events"][-1]
    entry.update(
        op=event["op"],
        reply=event["reply"],
        pending=state["pending"],
        turn=event["turn"],
    )
    check(event["model"] is None and "error" not in game.intent, "model_or_error")
    check(keys == [s["key"] for s in game.steps], "missing_trace")
    check(state["frame"] == start == game.tty.read().snapshot(), "changed_frame")
    check(native.counts(game.items) == row["before"], "changed_inventory")
    if quantity is None:
        check(not game.pending and not state["pending"], "unexpected_pending")
    else:
        check(state["pending"] == "ground_pickup", "missing_proposal")
        q = game.pending
        entry.update(count=q["count"], item=q["item"].raw)
        check(list(q["rows"]) == row["ground_before"], "wrong_bound_list")
        check(
            q["item"].raw == row["ground_before"][number(row, target) - 1], "wrong_row"
        )
        check(q["count"] == quantity, "wrong_count")
        check(
            native.LABELS[target] in state["ground_summary"]
            and state["ground_summary"].endswith(f"× {quantity}"),
            "wrong_summary",
        )
    if stage == "look":
        items = entry["ground"] = event.get("ground", [])
        check(keys == [":", " "] and len(items) == len(PILE), "incomplete_listing")
        for item, raw in zip(items, row["ground_before"]):
            noun = native.name(raw)
            check(
                native.LABELS[noun] in item["name"] and item["count"] == PILE[noun],
                "wrong_listing",
            )


def finish(game, row):
    # This checks the live menu's actual labels, the sole + or # marker and
    # the native quantity prefix. Never assume a list row is a menu letter.
    native.action(game, row, "confirm", "确定")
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
                "turn": game.frame.stats.get("turn"),
            }
        )
        refresh = keys == [" ", "i", "\x1b"] and modes == ["play", "menu", "play"]
        check(
            (keys == [" "] or refresh) and not state["pending"],
            "unexpected_page_action",
        )
    check(
        game.frame.mode == "play" and game.frame.stats["turn"] == row["turn"] + 1,
        "wrong_turn",
    )
    row["receipt"] = reply = game.events[-1]["reply"]
    check(
        reply.startswith("已捡起")
        and native.LABELS[row["target"]] in reply
        and reply.endswith(f"× {row['amount']}。")
        and not game.ground_receipt,
        "wrong_receipt",
    )
    native.action(game, row, "repeat", "确定")
    expected = Counter({row["target"]: row["amount"]})
    check(game.refresh(), "inventory_after_pickup")
    row["after"] = native.counts(game.items)
    check(row["after"] == row["before"] + expected, "wrong_delta")
    row["ground_after"] = native.inspect(game)
    check(
        native.floor_counts(row["ground_after"]) == row["pile"] - expected,
        "wrong_remaining",
    )
    check(
        [game.frame.x, game.frame.y] == row["position"]
        and game.frame.stats["turn"] == row["turn"] + 1,
        "extra_move",
    )


def trial(game, row):
    i = row["game"] - 1
    block = i // len(CASES)
    case, target, text, count, edits = CASES[i % len(CASES)]
    row.update(
        case=case,
        target=target,
        chinese=bool(block % 2),
        reject=REJECT[(block + i) % len(REJECT)],
    )
    game.ground_followups = True
    native.setup(game, row, DropOrder(block + i, case == "first"))
    row["index"] = number(row, target)
    check(case != "first" or row["index"] == 1, "first_not_food")
    probe(game, row, "unbound", "捡第一项")
    probe(game, row, "look", "看看脚下")
    probe(game, row, "ordinal", ordinal(row, FOOD), FOOD, 3)
    probe(game, row, "edit", "只拿一份", FOOD, 1)
    probe(game, row, "reject", row["reject"])
    probe(game, row, "stale", "确定")
    probe(game, row, "look", "看看脚下")
    stage = "ordinal" if not text else "first" if case == "first" else "named"
    probe(game, row, stage, text or ordinal(row, target), target, count)
    for phrase, count in edits:
        probe(game, row, "edit", phrase, target, count)
    row["amount"] = count
    finish(game, row)


def run(games):
    rows = []
    times = defaultdict(list)
    factory = partial(
        Adventure, dialogue_mode=True, route_steps=True, review_context=True
    )
    for i in range(games):
        row = {"game": i + 1, "pile": Counter(PILE), "actions": []}
        rows.append(row)
        try:
            with (
                patch("test_real.Adventure", factory),
                isolated_game("archeologist") as game,
            ):
                trial(game, row)
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            continue
        for a in row["actions"]:
            times[a["stage"]].append(a["ms"])
    passed = [r for r in rows if "error" not in r]
    return {
        "games": games,
        "successful": len(passed),
        "cases": Counter(r["case"] for r in passed),
        "rejected": Counter(r["reject"] for r in passed),
        "letters": Counter(r["letter"] for r in passed),
        "marked": Counter(r["mark"] for r in passed),
        "ordinal_menu_pairs": Counter(
            f"{r['index']}→{r['letter']}"
            for r in passed
            if r["case"] not in ("all", "keep")
        ),
        "paged": sum(bool(r["pages"]) for r in passed),
        "timing_ms": {stage: timing(values) for stage, values in times.items()},
        "failures": [r["game"] for r in rows if "error" in r],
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
