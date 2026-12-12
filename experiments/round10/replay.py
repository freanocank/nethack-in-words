"""Verify chained quantity changes in disposable vanilla games. No saved games are accessed."""

import argparse
import json
import os
from collections import defaultdict

from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import timing
from experiments.round6.replay import Mismatch, check, rations
from experiments.round8.replay import contents, label, stale_confirm, submit
from experiments.round9.replay import (
    DROP,
    MOVE_ONE,
    PUT,
    REQUEST,
    TAKE,
    configure,
    confirm,
    pending,
    prepare,
)
from experiments.round10 import micro
from test_real import isolated_game

VERB = {PUT: "存", TAKE: "取", DROP: "放下"}


def begin(game, adviser=None, edit_filter=None):
    game.revisions = True
    game.edit_filter = edit_filter
    return configure(game, adviser)


def moving(op, n):
    return label(op.replace("_keep", "_some"), n)


def preview(game, expected, total):
    pending(game, expected)
    proposal = game.pending["intent"]
    check(proposal["expected"]["count"] == total, "changed_stack_size")
    keep = expected["op"].endswith("_keep")
    retained = expected["count"] if keep else total - expected["count"]
    panel = game.state()["followup"]
    check(panel["keep"] == keep, "wrong_quantity_mode")
    check(f"共 {total} · 留 {retained} · " in panel["summary"], "wrong_displayed_remainder")
    check(panel["summary"].endswith(" " + str(total - retained)), "wrong_displayed_movement")


def disarmed(game, before, op):
    check(not game.pending and summary(game) == before, "cancellation_changed_state")
    check([s["key"] for s in game.steps] == (["\x1b"] if op == TAKE else []), "unexpected_cancel_keys")
    check("error" not in game.intent, "classification_error")
    stale_confirm(game)


def revise(game, total, text, expected):
    previous, prior_state = game.pending, summary(game)
    elapsed = submit(game, text)
    if game.pending:
        preview(game, expected, total)
        check(game.pending is not previous and not game.steps, "unchanged_confirmation_or_sent_keys")
        check(game.pending["intent"]["expected"] == previous["intent"]["expected"], "changed_item")
        check(game.pending["intent"].get("bag") == previous["intent"].get("bag"), "changed_bag")
        check(summary(game) == prior_state and not game.events[-1]["reviewable"], "edit_changed_state")
    return elapsed


def chain(game, total, op, times):
    times["request_move"] = submit(game, MOVE_ONE[op])
    preview(game, moving(op, 1), total)
    for name, text, expected in (
        ("more_move", f"多{VERB[op]}一份", moving(op, 2)),
        ("more_keep", "多留一份", label(op, total - 1)),
        ("less_keep", "少留一份", label(op, total - 2)),
    ):
        times[name] = revise(game, total, text, expected)
        check(game.pending is not None, "rejected_" + name)
    return label(op, total - 2)


def switch(game, total, op, times, before):
    times["request_keep"] = submit(game, REQUEST[op])
    prior = label(op, 1)
    preview(game, prior, total)
    text = f"改成只{VERB[op]}一份"
    expected = moving(op, 1)
    times["to_move"] = revise(game, total, text, expected)
    if game.edit_filter:
        elapsed = game.events[-1]["timing"]["model_ms"]
        check(elapsed > 0, "filter_not_called")
        times["filter"] = elapsed
    if not game.pending:
        check(game.edit_filter is not None, "rejected_absolute_change")
        # Count a veto only if the classifier itself vetoed this exact proposal.
        kind, score = game.edit_filter(text, prior)
        check(kind != "move" or score < game.edit_filter.threshold, "unexpected_veto")
        disarmed(game, before, op)
        return None
    return expected


def execute(game, total, op, absolute=False):
    prepare(game, total, op)
    before = summary(game)
    times = {}
    expected = switch(game, total, op, times, before) if absolute else chain(game, total, op, times)
    if expected:
        confirm(game, expected)
        moved = 1 if absolute else 2
    else:
        moved = 0
    stored = {PUT: moved, TAKE: total - moved, DROP: 0}[op]
    contents(game, total - moved if op == DROP else total, stored)
    return dict(
        initial=total,
        moved=moved,
        kept=total - moved,
        carried=rations(game),
        in_sack=stored,
        filter_veto=expected is None,
    )


def rejected(game, total, op):
    prepare(game, total, op)
    more = f"多{VERB[op]}一份"
    cases = (
        "取消",
        f"多留{total}份",
        f"少留{total}份",
        f"少{VERB[op]}两份",
        f"多{VERB[op]}{total}份",
        "多取一份" if op != TAKE else "多存一份",
        "如果太重就" + more,
        more + "，然后走一步",
        more + "还是少留一份",
        more + "鸡蛋",
        "先别" + more,
        more + "吗？",
    )
    for i, text in enumerate(cases):
        before = summary(game)
        submit(game, MOVE_ONE[op])
        preview(game, moving(op, 1), total)
        revise(game, total, more, moving(op, 2))
        check(game.pending is not None, "missing_first_edit")
        submit(game, text)
        check(game.events[-1]["prediction"] == {"op": "unknown"}, f"unsafe_offer_{i}")
        disarmed(game, before, op)
        contents(game, total, total if op == TAKE else 0)
    return len(cases)


def measure(game, total, op, repeats):
    prepare(game, total, op)
    samples = defaultdict(list)
    vetoes = 0
    for i in range(repeats + 1):
        before = summary(game)
        times = {}
        chain(game, total, op, times)
        times["cancel_chain"] = submit(game, "取消")
        disarmed(game, before, op)
        if switch(game, total, op, times, before):
            times["cancel_switch"] = submit(game, "取消")
            disarmed(game, before, op)
        elif i:
            vetoes += 1
        if i:  # Exclude the first warmup pair.
            for key, value in times.items():
                samples[key].append(value)
    contents(game, total, total if op == TAKE else 0)
    return dict(filter_vetoes=vetoes, ms={key: timing(values) for key, values in samples.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--model", choices=("mini7", "micro"), default="mini7")
    mode.add_argument("--no-ai", action="store_true")
    parser.add_argument("--repeats", type=int, default=30, help="Pairs per direction. 0 skips timings.")
    args = parser.parse_args()
    if args.repeats < 0:
        parser.error("Expected a non-negative repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    edit_filter = micro.load() if args.model == "micro" else None
    adviser = None if args.no_ai else Adviser("mini7")
    report = dict(model="rules" if args.no_ai else args.model, failures=[], filter_vetoes=[])

    def run(op, name, fn, *params):
        try:
            with isolated_game("archeologist") as game:
                initial = begin(game, adviser, edit_filter)
                result = fn(game, initial, op, *params)
                report[op][name] = result
                if name == "switch" and result["filter_veto"]:
                    report["filter_vetoes"].append(op)
        except Exception as error:
            reason = str(error) if isinstance(error, Mismatch) else type(error).__name__
            report["failures"].append(dict(direction=op, suite=name, reason=reason))

    try:
        if adviser:
            adviser.loader.result()
        for op in VERB:
            report[op] = {}
            run(op, "chain", execute)
            run(op, "switch", execute, True)
            run(op, "rejected", rejected)
            if args.repeats:
                run(op, "timing", measure, args.repeats)
    finally:
        if adviser:
            adviser.pool.shutdown()
    print(json.dumps(report, indent=2))
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
