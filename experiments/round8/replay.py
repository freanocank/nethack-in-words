"""Verify counted sack transfers and measure direct requests in disposable NetHack games."""

import argparse
import json
import os
import re
from time import perf_counter

import actions
from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import timing
from experiments.round6.replay import Mismatch, check, rations, unchanged
from test_real import finish_messages, isolated_game

PUT = ("把一份口粮放进麻袋", "改成两份", "stash_some", 1, 2)
TAKE = ("从麻袋取出两份口粮", "改成一份", "retrieve_some", 2, 1)
REFERENCE = "把其中一份放进麻袋"


def label(op, count):
    return dict(op=op, target="口粮", count=count)


def submit(game, text):
    """Time act through the returned state. Keep test assertions out of the sample."""
    start = perf_counter()
    game.act(text, typed=True)
    return 1000 * (perf_counter() - start)


def check_pending(game, op, amount):
    expected = label(op, amount)
    question = game.pending or {}
    check(question.get("type") == "confirm", "missing_confirmation")
    check(question["at"] == game.frame.fingerprint, "stale_frame")
    check(actions.normalize(question["intent"]) == expected, "wrong_pending")
    check(game.events[-1]["prediction"] == expected, "wrong_prediction")
    if op == "retrieve_some":
        check(game.frame.mode == "menu" and game.frame.message == "Take out what?", "not_take_menu")
    else:
        check(game.frame.mode == "play", "not_play")


def request_and_edit(game, case):
    request, edit, op, first, second = case
    request_ms = submit(game, request)
    check_pending(game, op, first)
    previous = game.pending
    edit_ms = submit(game, edit)
    check_pending(game, op, second)
    check(game.pending is not previous and not game.steps, "edit_sent_input_or_reused_confirmation")
    check(not game.events[-1]["reviewable"], "edit_as_single")
    return request_ms, edit_ms


def cancel_cycle(game, case):
    before = summary(game)
    request_ms, edit_ms = request_and_edit(game, case)
    cancel_ms = submit(game, "取消")
    # Taking out starts in the sack's native menu. Only Escape should reach it here.
    keys = [step["key"] for step in game.steps]
    check(keys == (["\x1b"] if case == TAKE else []), "wrong_cancel_keys")
    check(not game.pending and summary(game) == before, "cancel_changed_state")
    return dict(request=request_ms, edit=edit_ms, cancel=cancel_ms, total=request_ms + edit_ms + cancel_ms)


def stale_confirm(game):
    before = summary(game)
    game.act("确定")
    unchanged(game, before)


def contents(game, initial, stored):
    """Re-read the game instead of relying on the proposed or cached quantity."""
    turn = game.frame.stats["turn"]
    game.act("看看麻袋里有什么", typed=True)
    check(game.frame.mode == "play" and not game.pending, "sack_view")
    check(game.events[-1]["prediction"] == {"op": "sack_contents"}, "wrong_view")
    reply = game.events[-1]["reply"]
    if stored:
        check(re.findall(r"口粮 × (\d+)", reply) == [str(stored)], "wrong_sack_quantity")
    else:
        check("麻袋是空的" in reply, "sack_not_empty")
    check(rations(game) == initial - stored, "wrong_inventory_quantity")
    check(game.frame.stats["turn"] == turn, "read_spent_turn")


def confirmed(game, case):
    before = game.frame.stats["turn"]
    request_and_edit(game, case)
    game.act("确定")
    check(not game.pending and game.events[-1]["prediction"] == label(case[2], case[4]), "wrong_confirm")
    finish_messages(game)
    check(game.frame.stats["turn"] > before, "missing_transfer_turn")


def round_trip(game, initial):
    cancel_cycle(game, PUT)
    stale_confirm(game)
    contents(game, initial, 0)
    confirmed(game, PUT)
    contents(game, initial, 2)
    cancel_cycle(game, TAKE)
    stale_confirm(game)
    contents(game, initial, 2)
    confirmed(game, TAKE)
    contents(game, initial, 1)
    stale_confirm(game)
    return dict(initial=initial, stored=2, taken=1, remaining=rations(game), in_sack=1)


def reference(game, initial):
    before = summary(game)
    game.act("查看口粮的详情", typed=True)
    check(game.focus and game.focus["target"] == "口粮", "missing_focus")
    revision, steps = game.revision, list(game.steps)
    plan = game.preview(REFERENCE)
    check(plan["followup"] and plan["prediction"] == label("stash_some", 1), "wrong_preview")
    check(revision == game.revision and steps == game.steps, "preview_sent_input")
    check(not game.pending and summary(game) == before, "preview_changed_state")
    game.act(REFERENCE, typed=True, preview_id=plan["preview_id"])
    check_pending(game, "stash_some", 1)
    check(game.events[-1]["previewed"] and not game.events[-1]["reviewable"], "preview_not_reused")
    unchanged(game, before, "confirm")
    game.act("取消")
    unchanged(game, before)
    stale_confirm(game)
    contents(game, initial, 0)
    return True


def rejected(game, initial):
    for text in (f"把{initial + 1}份口粮放进麻袋", "他说把一份口粮放进麻袋"):
        before = summary(game)
        submit(game, text)
        check(not game.pending and summary(game) == before, "bad_stash_request")
        check("error" not in game.intent, "prediction_error")
        stale_confirm(game)
    contents(game, initial, 0)
    confirmed(game, PUT)
    contents(game, initial, 2)
    for prefix, text in (
        (None, "从麻袋取出三份口粮"),
        (None, "听说有人从麻袋取出一份口粮"),
        (TAKE[0], "改成三份"),
        (TAKE[0], "我只是问问能不能改成一份"),
    ):
        before = summary(game)
        if prefix:
            submit(game, prefix)
            check_pending(game, "retrieve_some", 2)
        submit(game, text)
        check(not game.pending and summary(game) == before, "bad_retrieval_or_edit")
        check("error" not in game.intent, "prediction_error")
        stale_confirm(game)
        contents(game, initial, 2)
    return True


def measure(game, initial, case, repeats):
    stored = 2 if case == TAKE else 0
    if stored:
        confirmed(game, PUT)
    contents(game, initial, stored)
    cancel_cycle(game, case)
    rows = [cancel_cycle(game, case) for _ in range(repeats)]
    contents(game, initial, stored)
    return {k: timing([row[k] for row in rows]) for k in rows[0]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--no-ai", action="store_true", help="Use local rules only")
    p.add_argument("--repeats", type=int, default=15, help="Timed cycles per direction, 0 skips timing")
    args = p.parse_args()
    if args.repeats < 0:
        p.error("--repeats must be non-negative")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    adviser = None if args.no_ai else Adviser("mini7")
    report = dict(model="rules" if args.no_ai else "mini7", failures=[])

    def run(name, fn, *params):
        try:
            with isolated_game("archeologist") as game:
                game.dialogue_mode = game.review_context = game.portions = True
                game.adviser = adviser
                initial = rations(game)
                check(game.frame.mode == "play" and initial > 2, "initial_state")
                report[name] = fn(game, initial, *params)
        except Exception as error:
            reason = str(error) if isinstance(error, Mismatch) else type(error).__name__
            report["failures"].append(dict(suite=name, reason=reason))

    try:
        if adviser:
            adviser.loader.result()
        run("round_trip", round_trip)
        run("reference_preview", reference)
        run("rejected", rejected)
        if args.repeats:
            run("put_ms", measure, PUT, args.repeats)
            run("take_ms", measure, TAKE, args.repeats)
    finally:
        if adviser:
            adviser.pool.shutdown()
    print(json.dumps(report, indent=2))
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
