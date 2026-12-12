"""Exercise the local meal classifier in fresh, unmodified NetHack games."""

import argparse
import json
import os
from collections import Counter
from functools import partial
from unittest.mock import patch

from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round20 import replay as native
from experiments.round21 import head

MODEL = "本地进食分类器"
SPOKEN = (
    "好吧，这顿吃份口粮",
    "就现在，拿一份口粮出来吃",
    "就在原地啃一份口粮",
    "肚子空了，先把口粮吃上一份",
)
REJECT = (
    "我刚才吃了一份口粮",
    "等我下楼之后再吃口粮",
    "吃脚边那一份口粮",
    "让小狗吃一份口粮",
    "先别吃这份口粮",
    "现在吃口粮会撑吗？",
)


def offer(game, row):
    """An ordinary parser hit cannot substitute for a learned proposal."""
    text = row["model_request"]
    try:
        native.action(game, row, "offer", text, expected_model=MODEL)
    finally:
        event = game.events[-1]
        if event["text"] == text:
            row["actions"][-1].update(
                source=event["source"],
                model=event["model"],
                model_ms=event["timing"]["model_ms"],
                meal_model=bool(game.intent.get("meal_model")),
            )
    entry = row["actions"][-1]
    check(
        entry["meal_model"]
        and entry["source"] == "模型"
        and entry["model"] == MODEL
        and entry["model_ms"] > 0,
        "missing_classifier",
    )
    intent = game.pending["intent"]
    check(
        intent.get("meal_model")
        and intent["op"] == "eat"
        and intent["target"] == "口粮"
        and intent.get("count", 1) == 1
        and "模型建议" in entry["reply"],
        "wrong_model_request",
    )


def trial(game, row, model):
    game.meal_review = True
    game.meal_filter = model
    game.fast_meals = True
    check(game.adviser is None, "unexpected_general_model")
    # Rotate each phrase across every floor arrangement. Keep the direct
    # request from round 20 for its independent post-meal satiation check.
    i = row["game"] - 1
    row.update(
        model_request=SPOKEN[(i + row["block"]) % len(SPOKEN)],
        commit_reference=False,
    )
    native.setup(game, row)
    for text in REJECT:
        native.action(game, row, "reject", text)
        check(not game.intent.get("meal_model"), "accepted_negative")
        native.action(game, row, "duplicate", "确定")

    offer(game, row)
    native.action(game, row, "cancel", "取消")
    native.action(game, row, "duplicate", "确定")
    native.action(game, row, "query", row["query"])
    ambiguous = row["case"] == "mixed"
    check(ambiguous == (len(row["before"]) > 1), "wrong_food_diversity")
    native.action(game, row, "ambiguous" if ambiguous else "reference", "吃它")
    if not ambiguous:
        native.action(game, row, "cancel", "取消")
    native.action(game, row, "duplicate", "确定")

    offer(game, row)
    # The only execution comes from this second, verified classifier offer.
    # Keep the original wire checks, page receipts and inventory/floor audit.
    native.finish(game, row)


def run(games):
    model = head.load_light()
    with patch.object(native, "trial", partial(trial, model=model)):
        result = native.run(games)
    passed = [r for r in result["trials"] if "error" not in r]
    actions = [a for r in passed for a in r["actions"]]
    offers = [a for a in actions if a["stage"] == "offer"]
    result.update(
        model=MODEL,
        threshold=model.threshold,
        phrases=Counter(r["model_request"] for r in passed),
        model_offers=len(offers),
        classifier_ms=timing([a["model_ms"] for a in offers]),
        rejected=Counter(a["text"] for a in actions if a["stage"] == "reject"),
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
