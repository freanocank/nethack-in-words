"""Check MiniLM dialogue proposals and earlier refusals in disposable NetHack games."""

import argparse
import json
import os
from collections import Counter
from time import perf_counter

import actions
from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import timing
from experiments.round5.compare import verify
from experiments.round6.replay import (
    Mismatch,
    check,
    dialogue,
    negatives,
    rations,
    refusal,
    unchanged,
)
from test_real import finish_messages, isolated_game

EDIT = "总共放两份吧"
REFER = "把它们都收进麻袋里头吧"
EXPECTED = {
    "edit": dict(op="drop_some", target="口粮", count=2),
    "refer": dict(op="stash", target="口粮"),
}


def propose(game, kind, text, before, *, preview=False):
    """Exercise the live act path. Time only submission, excluding setup or preview."""
    expected = EXPECTED[kind]
    if kind == "edit":
        game.act("放下一份口粮", typed=True)
        check((game.pending or {}).get("type") == "confirm", "missing_initial_confirmation")
        check(game.events[-1]["prediction"] == dict(expected, count=1), "wrong_initial_count")
    else:
        game.act("查看口粮的详情", typed=True)
        check(
            not game.pending and game.events[-1]["prediction"] == dict(op="inspect", target="口粮"),
            "inspect",
        )
    check(summary(game) == before, "setup_changed_state")
    previous = game.pending
    preview_id = None
    if preview:
        revision, steps = game.revision, list(game.steps)
        plan = game.preview(text)
        check(plan["prediction"] == expected and plan["followup"], "wrong_preview")
        check(game.revision == revision and game.steps == steps, "preview_sent_input")
        check(not game.pending and summary(game) == before, "preview_changed_state")
        preview_id = plan["preview_id"]

    start = perf_counter()
    game.act(text, typed=kind == "refer", preview_id=preview_id)
    elapsed = 1000 * (perf_counter() - start)
    unchanged(game, before, "confirm")
    check(game.intent.get("recovered_reply") is True, "old_path")
    check(game.intent.get("learned") is not game.adviser.fast_replies, "wrong_route")
    check(
        game.pending is not previous and actions.normalize(game.pending["intent"]) == expected,
        "stale_confirmation",
    )
    event = game.events[-1]
    check(event["prediction"] == expected, "wrong_proposal")
    check(not event["reviewable"], "standalone_label")
    check(event["previewed"] == preview, "preview_not_reused")
    return elapsed


def learned_dialogue(game, kind, text, accept):
    before, count = summary(game), rations(game)
    check(count > 2, "starting_stack")
    propose(game, kind, text, before, preview=kind == "refer" and accept)
    if not accept:
        game.act("取消")
        unchanged(game, before)
        game.act("确定")
        unchanged(game, before)
        return True

    game.act("确定")
    check(not game.pending and game.events[-1]["prediction"] == EXPECTED[kind], "wrong_confirmation")
    finish_messages(game)
    check(game.frame.stats["turn"] > before["turn"], "turn_not_spent")
    if kind == "edit":
        check(rations(game) == count - 2, "remaining_count")
    else:
        check(rations(game) == 0, "stack_not_removed")
        game.act("看看麻袋里有什么", typed=True)
        check(f"口粮 × {count}" in game.events[-1]["reply"], "sack_contents")
    return True


def time_proposals(game, phrases, repeats):
    """Alternate the two direct requests after one excluded warmup per kind."""
    before = summary(game)
    times = {kind: [] for kind in phrases}
    for rep in range(repeats + 1):
        for kind, text in phrases.items():
            elapsed = propose(game, kind, text, before)
            game.act("取消")
            unchanged(game, before)
            if rep:
                times[kind].append(elapsed)
    return {kind: timing(values) for kind, values in times.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--negative", action="store_true", help="Only the 313 earlier single-turn refusals")
    mode.add_argument("--positive", action="store_true", help="Only dialogue paths and timings")
    parser.add_argument("--edit", default=EDIT, help="Correct a one-ration drop to two")
    parser.add_argument("--refer", default=REFER, help="Stash the inspected stack of rations")
    parser.add_argument(
        "--repeats", type=int, default=30, help="Timed direct requests per kind, 0 skips timing"
    )
    parser.add_argument("--model", choices=["mini7", "mini7fast"], default="mini7")
    args = parser.parse_args()
    if args.repeats < 0:
        parser.error("--repeats must be non-negative")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    verify()
    adviser = Adviser(args.model)
    report, failures = dict(model=args.model), []

    def run(name, index, test, *params):
        try:
            with isolated_game("archeologist") as game:
                game.review_context = game.dialogue_mode = True
                game.adviser = adviser
                check(game.frame.mode == "play", "initial_mode")
                return test(game, *params)
        except Exception as error:
            reason = str(error) if isinstance(error, Mismatch) else type(error).__name__
            failures.append(dict(suite=name, index=index, reason=reason))
            return None

    try:
        adviser.loader.result()
        if not args.negative:
            phrases = dict(edit=args.edit, refer=args.refer)
            for kind, text in phrases.items():
                for index, accept in enumerate([False, True]):
                    name = kind + ("_confirm" if accept else "_cancel")
                    report[name] = bool(run(kind, index, dialogue, kind, accept))
                    report["new_" + name] = bool(
                        run("learned_" + kind, index, learned_dialogue, kind, text, accept)
                    )
            if args.repeats:
                report["proposal_ms"] = run("proposal_ms", 0, time_proposals, phrases, args.repeats)
        if not args.positive:
            times, counts = [], Counter()
            for name, index, text in negatives():
                elapsed = run(name, index, refusal, text)
                if elapsed is not None:
                    times.append(elapsed)
                    counts[name] += 1
            report.update(stopped=counts, refusal_ms=timing(times))
    finally:
        adviser.pool.shutdown()
    print(json.dumps(dict(**report, failures=failures), indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
