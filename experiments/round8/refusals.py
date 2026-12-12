"""Check rejected requests in disposable games, including a second, stale confirmation."""

import json
import os
from collections import Counter

from adventure import Adviser
from experiments.game_check import summary
from experiments.round6.replay import Mismatch, check, rations, unchanged
from experiments.round8.evaluate import suites
from experiments.round8.replay import PUT, confirmed, contents, stale_confirm
from test_real import isolated_game


def exercise(game, row):
    # Only rations are guaranteed in an Archeologist start. Keep the original
    # utterance and preceding action type, but use an attainable stack of two.
    previous = row.get("prior", {}).get("op", "none")
    taking = previous in ("retrieve", "retrieve_some")
    initial = rations(game)
    check(initial > 2 and game.frame.mode == "play", "initial_state")
    if taking:
        confirmed(game, PUT)
    before = summary(game)
    if previous == "inspect":
        game.act("查看口粮的详情", typed=True)
        check(game.focus and game.focus["target"] == "口粮", "no_focus")
    elif previous != "none":
        amount = "两份" if previous.endswith("_some") else ""
        prompt = f"从麻袋取出{amount}口粮" if taking else f"把{amount}口粮放进麻袋"
        if previous == "drop_some":
            prompt = "放下两份口粮"
        game.act(prompt, typed=True)
        pending = game.pending or {}
        check(pending.get("type") == "confirm" and pending["intent"]["op"] == previous, "wrong_prior")
        if taking:
            check(game.frame.message == "Take out what?", "not_take_menu")
    game.act(row["text"], typed=True)
    check("error" not in game.intent, "recognition_error")
    check(game.events[-1]["prediction"] == {"op": "unknown"}, "unexpected_proposal")
    if taking:
        check([step["key"] for step in game.steps] == ["\x1b"], "wrong_escape")
        check(not game.pending and summary(game) == before, "changed_after_escape")
    else:
        unchanged(game, before)
    stale_confirm(game)
    contents(game, initial, 2 if taking else 0)
    return previous


def run(groups, *, reserves=False):
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    adviser = Adviser("mini7")
    counts, failures = {}, []
    try:
        adviser.loader.result()
        for name, rows in groups.items():
            counts[name] = Counter()
            for index, row in enumerate(rows):
                if row["group"] != "stop":
                    continue
                try:
                    with isolated_game("archeologist") as game:
                        game.portions = game.dialogue_mode = game.review_context = True
                        game.reserves = reserves
                        game.adviser = adviser
                        counts[name][exercise(game, row)] += 1
                except Exception as exc:
                    reason = str(exc) if isinstance(exc, Mismatch) else type(exc).__name__
                    failures.append(dict(suite=name, index=index, reason=reason))
    finally:
        adviser.pool.shutdown()
    print(json.dumps(dict(passed=counts, failures=failures), indent=2))
    if failures:
        raise SystemExit(1)


def main():
    run(suites())


if __name__ == "__main__":
    main()
