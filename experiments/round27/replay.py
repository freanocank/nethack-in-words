"""Send every procedural question to an isolated client. Block all game writes."""

import argparse
import json
import os
from collections import Counter
from copy import deepcopy
from functools import partial
from time import perf_counter
from unittest.mock import patch

import howto
from adventure import Adventure, Adviser
from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check, unchanged
from experiments.round27 import evaluate, head
from test_real import isolated_game


def run(games, *, guide=None, groups=None):
    if games < 2:
        raise ValueError("Use both roles")
    groups = evaluate.suites() if groups is None else groups
    questions = [r for rows in groups.values() for r in rows if r["topic"]]
    if guide is None:
        guide = howto.consensus(head.load("contrast"))
    factory = partial(Adventure, guide=guide, routes=True)
    counts, times = Counter(), []
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        for i in range(games):
            with (
                patch("test_real.Adventure", factory),
                isolated_game(ROLES[i % 2]) as game,
            ):
                start = deepcopy(game.frame)
                check(
                    start.mode == "play" and start.stats.get("turn") is not None,
                    "bad_start",
                )
                original = game.tty.read().snapshot()
                with patch.object(
                    game.tty, "send", side_effect=AssertionError("game input")
                ) as send:
                    for r in questions[i::games]:
                        previous = None
                        for model in (
                            (adviser, None) if r["index"] % 2 else (None, adviser)
                        ):
                            game.adviser = model
                            t = perf_counter()
                            state = game.act(r["text"], typed=True)
                            times.append((perf_counter() - t) * 1000)
                            check(
                                not game.steps
                                and not game.pending
                                and not game.intent.get("error"),
                                r["text"],
                            )
                            check(game.tty.read().snapshot() == original, "tty changed")
                            unchanged(game, start)
                            tip = state["key_tip"]
                            if tip:
                                check(
                                    tip["topic"] == r["topic"]
                                    and tip["keys"] == r["expected"]
                                    and game.intent.get("key_direction")
                                    == r["direction"],
                                    r["text"],
                                )
                            if previous is not None:
                                check(previous == [tip], "mismatched cards")
                            previous = [tip]
                            counts["correct" if tip else "missed"] += 1
                    send.assert_not_called()
    finally:
        adviser.pool.shutdown()
    return dict(games=games, questions=len(questions), counts=counts, ms=timing(times))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=8)
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    print(json.dumps(run(parser.parse_args().games), indent=2))
