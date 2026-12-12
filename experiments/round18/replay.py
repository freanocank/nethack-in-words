"""Commit the round 17 pile scenarios after key-free proposals and quantity edits."""

import argparse
import json
import os
from functools import partial
from time import perf_counter
from unittest.mock import patch

from experiments.round11.replay import check
from experiments.round16 import replay as native
from experiments.round17 import head
from experiments.round17 import replay as prior

MODEL_EDIT = "数量填二就行"


def learned_edit(game, row):
    """An accepted rule or an unchanged quantity cannot pass as a model edit."""
    q = game.pending
    check(q["item"].noun == "口粮" and q["count"] != 2, "not_a_food_change")
    screen = game.frame.snapshot()
    entry = {"stage": "model_edit", "text": MODEL_EDIT, "before": q["count"]}
    row["actions"].append(entry)
    t = perf_counter()
    state = game.act(MODEL_EDIT, typed=True)
    entry["ms"] = round(1000 * (perf_counter() - t), 4)
    event = state["events"][-1]
    entry.update(
        model=event["model"],
        model_ms=event["timing"]["model_ms"],
        reply=event["reply"],
        keys=[s["key"] for s in game.steps],
        count=state["ground_count"],
    )
    check(
        event["source"] == "模型"
        and game.intent.get("ground_edit_model")
        and entry["model"]
        and entry["model_ms"] > 0,
        "head_not_used",
    )
    check(
        not entry["keys"] and screen == state["frame"] == game.tty.read().snapshot(),
        "edit_changed_screen",
    )
    check(native.counts(game.items) == row["before"], "edit_changed_pack")
    check(
        state["pending"] == "ground_pickup"
        and entry["count"] == game.pending["count"] == 2,
        "wrong_edit",
    )
    check(
        game.pending["item"] == q["item"] and game.pending["rows"] == q["rows"],
        "changed_target",
    )


def finish(game, row):
    channel = game.tty.control()
    send = channel.send

    def guarded(key):
        if key == ",":
            # Require a fresh inventory and complete, ordered floor read
            # before allowing the native pickup menu to open.
            check(
                [s["key"] for s in game.steps] == ["i", "\x1b", ":", " "],
                "missing_recheck",
            )
            frame = game.steps[-2]["after"]
            check(
                frame["mode"] == "more" and frame["stats"]["turn"] == row["turn"],
                "wrong_refresh_frame",
            )
            lines = frame["screen"].splitlines()
            y = frame["cursor"][1]
            col = lines[y].rindex("--More--")
            contents = [s[col:].strip() for s in lines[:y] if s[col:].strip()]
            check(
                contents[contents.index("Things that are here:") + 1 :]
                == row["ground_before"],
                "different_pile",
            )
            check(not game.pending and game.frame.mode == "play", "unconsumed_consent")
            row["reread"] = True
        send(key)

    # The old script verifies the actual menu, marker, count, receipt, turn,
    # inventory delta, ground remainder, and a second submission.
    with patch.object(channel, "send", new=guarded):
        prior.finish(game, row)
    check(row.get("reread"), "missing_pickup")


def trial(game, row, model):
    game.reuse_floor = game.ground_followups = game.ground_pickups = True
    game.ground_edit_filter = model
    i = row["game"] - 1
    block = i // len(prior.CASES)
    case, target, text, n, edits = prior.CASES[i % len(prior.CASES)]
    row.update(
        case=case,
        target=target,
        chinese=bool(block % 2),
        reject=prior.REJECT[(block + i) % len(prior.REJECT)],
    )
    native.setup(game, row, prior.DropOrder(block + i, case == "first"))
    row["index"] = prior.number(row, target)
    check(case != "first" or row["index"] == 1, "first_not_food")
    prior.probe(game, row, "unbound", "捡第一项")
    channel = game.tty.control()
    prior.probe(game, row, "look", "看看脚下")
    with patch.object(channel, "send", side_effect=AssertionError("key_before_cancel")):
        prior.probe(game, row, "ordinal", prior.ordinal(row, prior.FOOD), prior.FOOD, 3)
        prior.probe(game, row, "edit", "只拿一份", prior.FOOD, 1)
        prior.probe(game, row, "reject", row["reject"])
        prior.probe(game, row, "stale", "确定")

    prior.probe(game, row, "look", "看看脚下")
    stage = "ordinal" if not text else "first" if case == "first" else "named"
    with patch.object(
        channel, "send", side_effect=AssertionError("key_before_confirmation")
    ):
        prior.probe(game, row, stage, text or prior.ordinal(row, target), target, n)
        for phrase, n in edits:
            if model and n == 2:
                learned_edit(game, row)
            else:
                prior.probe(game, row, "edit", phrase, target, n)
    row["amount"] = n
    row["last_was_model"] = row["actions"][-1]["stage"] == "model_edit"
    finish(game, row)


def run(games, light=False):
    model = head.load_light() if light else None
    # Reuse isolated spawning, teardown and reporting without changing the
    # archived runner or replacing any methods of the game being tested.
    with patch.object(prior, "trial", partial(trial, model=model)):
        result = prior.run(games)
    passed = [r for r in result["trials"] if "error" not in r]
    actions = [a for r in passed for a in r["actions"]]
    result.update(
        light=light,
        rereads=sum(r["reread"] for r in passed),
        offers=sum(a["stage"] in ("ordinal", "first", "named") for a in actions),
        edits=sum(a["stage"] in ("edit", "model_edit") for a in actions),
        model_edits=sum(a["stage"] == "model_edit" for a in actions),
        model_final=sum(r["last_was_model"] for r in passed),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    parser.add_argument(
        "--light",
        action="store_true",
        help="Use the round 17 character model on the two-ration edits",
    )
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games, args.light)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["failures"] or args.light and not result["model_final"]:
        raise SystemExit(1)
