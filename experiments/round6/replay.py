"""Replay refusals and confirmed or cancelled dialogues in fresh, disposable NetHack games."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

from adventure import Adviser
from experiments.game_check import summary
from experiments.round3.compare import timing
from experiments.round5.compare import verify
from experiments.round5.data import HASHES, digest, suite
from experiments.round6.evaluate import HASHES as NEW_HASHES
from experiments.round6.evaluate import HOLDOUT_SHA, VALIDATION_SHA
from test_real import finish_messages, isolated_game

REQUESTS = Path(__file__).with_name("requests.json")
VALIDATION = Path(__file__).with_name("validation.json")
HOLDOUT = Path(__file__).with_name("holdout.json")


def negatives():
    if (
        digest(REQUESTS) != NEW_HASHES["requests"]
        or digest(HOLDOUT) != HOLDOUT_SHA
        or digest(VALIDATION) != VALIDATION_SHA
    ):
        raise ValueError("Sealed requests changed")
    groups = {name: suite(name) for name in ("previous", *HASHES)}
    groups["requests"] = json.loads(REQUESTS.read_bytes())
    groups["holdout"] = json.loads(HOLDOUT.read_bytes())
    groups["validation"] = json.loads(VALIDATION.read_bytes())
    cases = [
        (name, index, row["text"])
        for name, rows in groups.items()
        for index, row in enumerate(rows)
        if row["label"] == {"op": "unknown"} and "prior" not in row
    ]
    if Counter(name for name, _, _ in cases) != {
        "previous": 217,
        "blind": 24,
        "challenge": 30,
        "requests": 24,
        "holdout": 8,
        "validation": 10,
    }:
        raise ValueError("Refusal count changed")
    return cases


class Mismatch(Exception):
    """Report a check name without exposing input text or terminal snapshots."""


def check(condition, reason):
    if not condition:
        raise Mismatch(reason)


def unchanged(game, before, pending=None):
    check(not game.steps, "unexpected_keys")
    check(summary(game) == before, "state_changed")
    check((game.pending or {}).get("type") == pending, "unexpected_pending")


def refusal(game, text):
    before = summary(game)
    start = perf_counter()
    game.act(text, typed=True)
    elapsed = 1000 * (perf_counter() - start)
    unchanged(game, before)
    check("error" not in game.intent, "prediction_error")
    check(game.events[-1]["prediction"] == {"op": "unknown"}, "unexpected_proposal")
    return elapsed


def rations(game):
    return sum(item["count"] for item in game.items if "food ration" in item["raw"])


def dialogue(game, kind, accept):
    before = summary(game)
    count = rations(game)
    check(count > 2, "starting_stack")
    if kind == "edit":
        game.act("放下一份口粮", typed=True)
        check((game.pending or {}).get("type") == "confirm", "initial_confirmation")
        check(
            game.events[-1]["prediction"] == dict(op="drop_some", target="口粮", count=1), "initial_count"
        )
        text, expected = "改成两份", dict(op="drop_some", target="口粮", count=2)
        options = {}
    else:
        game.act("查看口粮的详情", typed=True)
        check(
            not game.pending and game.events[-1]["prediction"] == dict(op="inspect", target="口粮"),
            "inspect",
        )
        text, expected = "把它放进麻袋", dict(op="stash", target="口粮")
        options = {"typed": True}
        if accept:
            plan = game.preview(text)
            check(plan["prediction"] == expected and not game.pending, "preview")
            options["preview_id"] = plan["preview_id"]
    check(summary(game) == before, "setup_changed_state")

    game.act(text, **options)
    unchanged(game, before, "confirm")
    check(game.events[-1]["prediction"] == expected, "wrong_followup")
    check(not game.events[-1]["reviewable"], "standalone_label")
    if not accept:
        game.act("取消")
        unchanged(game, before)
        game.act("确定")
        unchanged(game, before)
        return True

    game.act("确定")
    check(game.events[-1]["prediction"] == expected and not game.pending, "wrong_confirmation")
    finish_messages(game)
    check(game.frame.stats["turn"] > before["turn"], "turn_not_spent")
    if kind == "edit":
        check(rations(game) == count - 2, "remaining_count")
    else:
        check(rations(game) == 0, "stack_not_removed")
        game.act("看看麻袋里有什么", typed=True)
        check(f"口粮 × {count}" in game.events[-1]["reply"], "sack_contents")
    return True


def time_proposals(game):
    """Measure act to returned state, excluding setup, cancellation and human response time."""
    before = summary(game)
    probes = [
        ("edit", "放下一份口粮", "改成两份", dict(op="drop_some", target="口粮", count=2), "confirm"),
        (
            "refer",
            "查看口粮的详情",
            "把其中一个放地上吧",
            dict(op="drop_some", target="口粮", count=1),
            "confirm",
        ),
        ("model", None, "就现在，向神祈祷吧", dict(op="pray"), "clause"),
    ]
    measurements = {tag: [] for tag, *_ in probes}
    for rep in range(31):
        for tag, setup, text, expected, kind in probes:
            if setup:
                game.act(setup, typed=True)
            start = perf_counter()
            game.act(text, typed=not game.pending)
            elapsed = 1000 * (perf_counter() - start)
            unchanged(game, before, kind)
            check(game.events[-1]["prediction"] == expected, "wrong_proposal")
            if tag == "model":
                check(game.intent.get("recovered") and game.source == "模型", "missing_model")
            if rep:
                measurements[tag].append(elapsed)
            game.act("取消")
            unchanged(game, before)
    return {tag: timing(values) for tag, values in measurements.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--negative", action="store_true", help="Only replay 313 single-turn refusals")
    mode.add_argument("--positive", action="store_true", help="Only replay four dialogue paths")
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    verify()
    adviser = Adviser("mini6")
    report, failures = {}, []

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
            report["proposal_ms"] = run("proposal_ms", 0, time_proposals)
            for kind in ("edit", "refer"):
                for index, accept in enumerate([False, True]):
                    report[kind + ("_confirm" if accept else "_cancel")] = bool(
                        run(kind, index, dialogue, kind, accept)
                    )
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
