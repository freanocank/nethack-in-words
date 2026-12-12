"""Exercise retention requests in disposable NetHack games and time act() through its return."""

import argparse
import json
import os

from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import timing
from experiments.round6.replay import Mismatch, check, rations
from experiments.round8.replay import contents, label, stale_confirm, submit
from test_real import finish_messages, isolated_game

PUT = "stash_keep"
TAKE = "retrieve_keep"
DROP = "drop_keep"
REQUEST = {
    PUT: "身上留一份口粮，剩下的放进麻袋",
    TAKE: "麻袋里留一份口粮，其余的取出来",
    DROP: "口粮留一份，其余的放到地上",
}
MOVE_ONE = {PUT: "把一份口粮放进麻袋", TAKE: "从麻袋里取出一份口粮", DROP: "放下一份口粮"}


def configure(game, adviser=None):
    game.portions = game.reserves = game.dialogue_mode = game.review_context = True
    game.adviser = adviser
    initial = rations(game)
    check(game.frame.mode == "play" and initial > 2, "initial_state")
    return initial


def pending(game, expected):
    question = game.pending or {}
    check(question.get("type") == "confirm", "missing_confirmation")
    check(question["at"] == game.frame.fingerprint, "stale_frame")
    check(all(question["intent"].get(k) == v for k, v in expected.items()), "wrong_pending")
    check(game.events[-1]["prediction"] == expected, "wrong_prediction")
    if expected["op"].startswith("retrieve"):
        check(game.frame.mode == "menu" and game.frame.message == "Take out what?", "not_take_menu")
    else:
        check(game.frame.mode == "play", "not_play")


def confirm(game, expected):
    turn = game.frame.stats["turn"]
    pending(game, expected)
    game.act("确定")
    check(not game.pending and game.events[-1]["prediction"] == expected, "wrong_confirmation")
    finish_messages(game)
    check(game.frame.stats["turn"] > turn, "no_transfer_turn")
    check(game.refresh(), "inventory_read")
    stale_confirm(game)


def prepare(game, initial, op):
    # Guarantee at least three rations at the source, even on a three-ration start.
    if op == TAKE:
        submit(game, "把口粮放进麻袋")
        confirm(game, dict(op="stash", target="口粮"))
    contents(game, initial, initial if op == TAKE else 0)


def edit(game, op, keep):
    previous = game.pending
    elapsed = submit(game, "改成留两份" if keep == 2 else "改成留一份")
    pending(game, label(op, keep))
    check(game.pending is not previous and not game.steps, "edit_reused_confirmation_or_sent_input")
    check(not game.events[-1]["reviewable"], "edit_as_standalone")
    return elapsed


def cancel_cycle(game, op):
    before = summary(game)
    request_ms = submit(game, REQUEST[op])
    pending(game, label(op, 1))
    edit_ms = edit(game, op, 2)
    cancel_ms = submit(game, "取消")
    check([s["key"] for s in game.steps] == (["\x1b"] if op == TAKE else []), "wrong_cancel_keys")
    check(not game.pending and summary(game) == before, "cancel_changed_state")
    stale_confirm(game)
    return dict(request=request_ms, edit=edit_ms, cancel=cancel_ms)


def round_trip(game, initial):
    submit(game, REQUEST[PUT])
    confirm(game, label(PUT, 1))
    contents(game, initial, initial - 1)
    # The second source now differs from both the starting total and the carried stack.
    submit(game, REQUEST[TAKE])
    confirm(game, label(TAKE, 1))
    contents(game, initial, 1)
    return dict(initial=initial, stored=initial - 1, taken=initial - 2, remaining=rations(game), in_sack=1)


def edited(game, initial, op, from_move=False):
    prepare(game, initial, op)
    cancel_cycle(game, op)
    contents(game, initial, initial if op == TAKE else 0)
    submit(game, MOVE_ONE[op] if from_move else REQUEST[op])
    pending(game, label(op.replace("_keep", "_some") if from_move else op, 1))
    # Switching from moving one to retaining one must invert the quantity.
    keep = 1 if from_move else 2
    edit(game, op, keep)
    confirm(game, label(op, keep))
    moved = initial - keep
    stored = {TAKE: keep, PUT: moved, DROP: 0}[op]
    contents(game, keep if op == DROP else initial, stored)
    return dict(initial=initial, moved=moved, kept=keep, carried=rations(game), in_sack=stored)


def rejected(game, initial, op):
    prepare(game, initial, op)
    cases = [
        (False, REQUEST[op].replace("一份", f"{n}份")) for n in (0, initial, initial + 1, 21)
    ] + [
        (False, "如果太重就" + REQUEST[op]),
        (False, "他说" + REQUEST[op]),
        (True, f"改成留{initial}份"),
        (True, "改成留零份"),
        (True, "留一份还是两份呢"),
        (True, "我只是问问能不能改成留两份"),
    ]
    for index, (is_edit, text) in enumerate(cases):
        before = summary(game)
        if is_edit:
            submit(game, REQUEST[op])
            pending(game, label(op, 1))
        submit(game, text)
        check("error" not in game.intent, f"prediction_error_{index}")
        check(not game.pending and summary(game) == before, f"unsafe_rejection_{index}")
        if is_edit:
            check([s["key"] for s in game.steps] == (["\x1b"] if op == TAKE else []), f"edit_keys_{index}")
        stale_confirm(game)
        contents(game, initial, initial if op == TAKE else 0)
    return len(cases)


def measure(game, initial, op, repeats):
    prepare(game, initial, op)
    cancel_cycle(game, op)
    samples = [cancel_cycle(game, op) for _ in range(repeats)]
    contents(game, initial, initial if op == TAKE else 0)
    return {key: timing([sample[key] for sample in samples]) for key in samples[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--model", choices=("mini7", "mini9"), default="mini7")
    mode.add_argument("--no-ai", action="store_true", help="Use local rules without weights")
    parser.add_argument("--repeats", type=int, default=30, help="Cycles per direction, 0 skips timings")
    args = parser.parse_args()
    if args.repeats < 0:
        parser.error("--repeats must be non-negative")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    adviser = None if args.no_ai else Adviser(args.model)
    report = dict(model="rules" if args.no_ai else args.model, failures=[])

    def run(name, fn, *params):
        try:
            with isolated_game("archeologist") as game:
                initial = configure(game, adviser)
                report[name] = fn(game, initial, *params)
        except Exception as error:
            reason = str(error) if isinstance(error, Mismatch) else type(error).__name__
            report["failures"].append(dict(suite=name, reason=reason))

    try:
        if adviser:
            adviser.loader.result()
        run("round_trip", round_trip)
        for op in REQUEST:
            run(op + "_edit", edited, op)
            run(op + "_switch", edited, op, True)
            run(op + "_rejected", rejected, op)
            if args.repeats:
                run(op + "_ms", measure, op, args.repeats)
    finally:
        if adviser:
            adviser.pool.shutdown()
    print(json.dumps(report, indent=2))
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
