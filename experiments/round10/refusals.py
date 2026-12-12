"""Replay stop phrases and a stale confirmation in disposable vanilla starts."""

import json
import os
from collections import Counter

from adventure import Adviser
from experiments.game_check import summary
from experiments.round6.replay import Mismatch, check
from experiments.round8.replay import contents, label, stale_confirm, submit
from experiments.round9.replay import TAKE, pending, prepare
from experiments.round10.evaluate import suites
from experiments.round10.replay import begin
from test_real import isolated_game

TEMPLATES = {
    "stash_some": "把{}份口粮放进麻袋",
    "retrieve_some": "从麻袋取出{}份口粮",
    "drop_some": "放下{}份口粮",
    "stash_keep": "身上留{}份口粮，其余放进麻袋",
    "retrieve_keep": "麻袋里留{}份口粮，其余取出来",
    "drop_keep": "口粮留{}份，其余放到地上",
}


def rebind(row):
    """Use a bijection: a different item must remain different after rebinding."""
    name = row["prior"]["target"]
    return row["text"].replace("口粮", "{R}").replace(name, "口粮").replace("{R}", name)


def exercise(game, adviser, row):
    initial = begin(game, adviser)
    prior = row["prior"]
    op = prior["op"]
    # Only rations are guaranteed. Preserve the relation of named items
    # to the current selection, direction and quantity role.
    n = min(prior["count"], initial - 1)
    direction = op.split("_")[0] + "_keep"
    prepare(game, initial, direction)
    before = summary(game)
    submit(game, TEMPLATES[op].format(n))
    pending(game, label(op, n))
    submit(game, rebind(row))
    check("error" not in game.intent, "recognition_error")
    check(game.events[-1]["prediction"] == {"op": "unknown"}, "unexpected_proposal")
    keys = [step["key"] for step in game.steps]
    check(keys == (["\x1b"] if direction == TAKE else []), "unexpected_input")
    check(not game.pending and summary(game) == before, "unexpected_state")
    stale_confirm(game)
    contents(game, initial, initial if direction == TAKE else 0)
    return n != prior["count"]


def run():
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", NH_FAST_TTY="1")
    groups, passed, adjusted, rebound, failures = suites(), {}, Counter(), Counter(), []
    adviser = Adviser("mini7")
    try:
        adviser.loader.result()
        for name, rows in groups.items():
            passed[name] = Counter()
            for i, row in enumerate(rows):
                if row["group"] != "stop":
                    continue
                try:
                    with isolated_game("archeologist") as game:
                        adjusted[name] += int(exercise(game, adviser, row))
                        rebound[name] += int(rebind(row) != row["text"])
                        passed[name][row["prior"]["op"]] += 1
                except Exception as exc:
                    reason = str(exc) if isinstance(exc, Mismatch) else type(exc).__name__
                    failures.append(dict(suite=name, index=i, reason=reason))
    finally:
        adviser.pool.shutdown()
    print(json.dumps(dict(passed=passed, adjusted=adjusted, rebound=rebound, failures=failures), indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    run()
