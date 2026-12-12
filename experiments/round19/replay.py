"""Verify selected two-number edits and refusals on three real, isolated stacks.

These examples were chosen after scripted trials to exercise distinct routes.
Their pass rate measures integration, not language accuracy.
"""

import argparse
import json
import os
from collections import Counter
from functools import partial
from time import perf_counter
from unittest.mock import patch

from experiments.round11.replay import check
from experiments.round16 import replay as native
from experiments.round17 import replay as prior
from experiments.round18.replay import finish
from experiments.round19 import slots

# Starting count, utterance, expected final count, operation, model slot (zero
# based, or None when the new two-number rule should resolve it directly).
CASES = (
    (1, "刚才说一份，现在拿两份", 2, "move", None),
    (2, "先前说的两份，现在只捡一份", 1, "move", None),
    (1, "原先想捡一份，再多拿一份", 2, "more", None),
    (2, "原来准备两份，少拿一份", 1, "less", None),
    (1, "地上共有三份，只留一份", 2, "keep", 1),
    (2, "脚下共有三份，只留两份", 1, "keep", 1),
    (1, "前面说一份有点少，还是拿两份吧", 2, "move", 1),
    (2, "改到一份吧，刚才说的是两份", 1, "move", 0),
    (1, "比原先的一份多拿一份", 2, "more", 1),
    (2, "比原先的两份少拿一份", 1, "less", 1),
    (1, "地上有三份，帮我留一份", 2, "keep", 1),
    (2, "地上有三份，帮我留两份", 1, "keep", 1),
)


def edit(game, row, stage, text, expected=None, role=None, index=None):
    start = game.frame.snapshot()
    old = game.pending
    check(old["count"] == row["initial_count"], "wrong_initial_count")
    entry = {"stage": stage, "text": text, "from": old["count"], "expected": expected}
    row["actions"].append(entry)
    t = perf_counter()
    state = game.act(text, typed=True)
    entry["ms"] = round(1000 * (perf_counter() - t), 4)
    event = state["events"][-1]
    entry.update(
        count=state["ground_count"],
        role=game.intent.get("edit"),
        model=event["model"],
        model_ms=event["timing"]["model_ms"],
        reply=event["reply"],
        keys=[s["key"] for s in game.steps],
    )
    check(
        not entry["keys"] and start == state["frame"] == game.tty.read().snapshot(),
        "changed_frame",
    )
    check(
        native.counts(game.items) == row["before"] and "error" not in game.intent,
        "state_error",
    )
    model_used = bool(game.intent.get("slot_model"))
    check(
        model_used == bool(entry["model"]) == (entry["model_ms"] > 0),
        "inconsistent_model_log",
    )
    if expected is None:
        check(
            not game.pending and not state["pending"] and not entry["count"],
            "accepted_invalid_edit",
        )
        prior.probe(game, row, "stale_confirm", "确定")
        return
    check(
        model_used == (index is not None) and entry["role"] == role, "wrong_edit_route"
    )
    check(
        state["pending"] == "ground_pickup"
        and entry["count"] == game.pending["count"] == expected,
        "wrong_count",
    )
    check(
        game.pending["rows"] == old["rows"] and game.pending["item"] == old["item"],
        "wrong_item",
    )
    check(
        "口粮" in state["ground_summary"]
        and state["ground_summary"].endswith(f"× {expected}"),
        "wrong_summary",
    )


def trial(game, row, model):
    game.reuse_floor = game.ground_followups = game.ground_pickups = (
        game.ground_roles
    ) = True
    i = row["game"] - 1
    old, text, n, role, index = CASES[i % len(CASES)]
    stage = "rule" if index is None else "model"
    row.update(
        case=stage,
        initial_count=old,
        target=prior.FOOD,
        amount=n,
        role=role,
        slot=index,
        reject="stale_and_ambiguous",
    )
    native.setup(game, row, prior.DropOrder(i + i // len(CASES), False))
    row["index"] = prior.number(row, prior.FOOD)
    calls = []

    def score(text):
        result = model(text)
        calls.append(result)
        return result

    score.threshold = model.threshold
    game.ground_slot_filter = score
    request = "捡起一份口粮" if old == 1 else "捡起两份口粮"
    stale = "原来说要两份，改拿三份" if old == 1 else "原来说要一份，改拿三份"
    for probe, phrase in (
        ("stale_count", stale),
        ("ambiguous", "拿一份或者两份"),
        (stage, text),
    ):
        prior.probe(game, row, "look", "看看脚下")
        calls.clear()
        with patch.object(
            game.tty.control(),
            "send",
            side_effect=AssertionError("key_before_confirmation"),
        ):
            prior.probe(game, row, "named", request, prior.FOOD, old)
            check(not calls, "early_inference")
            if probe == stage:
                edit(game, row, probe, phrase, n, role, index)
            else:
                edit(game, row, probe, phrase)
        row.setdefault("calls", {})[probe] = list(calls)
        if probe == stage:
            if index is None:
                check(not calls, "rule_used_model")
            else:
                check(
                    len(calls) == 1
                    and calls[0][:2] == (index, role)
                    and calls[0][2] >= model.threshold,
                    "wrong_model_slot",
                )
    finish(game, row)


def run(games):
    model = slots.load_light()
    with patch.object(prior, "trial", partial(trial, model=model)):
        result = prior.run(games)
    # These requests use literal names, not ordinal references.
    result.pop("ordinal_menu_pairs")
    result.pop("rejected")
    success = [r for r in result["trials"] if "error" not in r]
    result.update(
        threshold=model.threshold,
        rereads=sum(r["reread"] for r in success),
        roles=Counter(r["role"] for r in success),
        changes=Counter(f"{r['initial_count']}→{r['amount']}" for r in success),
        slots=Counter(r["slot"] for r in success if r["slot"] is not None),
        rejected=Counter(
            a["stage"]
            for r in success
            for a in r["actions"]
            if a["stage"] in ("stale_count", "ambiguous")
        ),
        stale_above_threshold=sum(
            bool(r["calls"]["stale_count"])
            and r["calls"]["stale_count"][0][2] >= model.threshold
            for r in success
        ),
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
