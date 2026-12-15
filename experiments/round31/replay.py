"""Verify the transformed input, one model call, native keys and acknowledgements."""

import argparse
import json
import os
from unittest.mock import patch

from experiments.round30 import replay as prior

original_launch = prior.old.launch


def request(direction, verb):
    action = "帮我开一开" if verb == "打开" else "帮忙合起来"
    return f"我站在门的{prior.PLAYER[direction]}方，{action}"


def launch(*args, **kwargs):
    game = original_launch(*args, **kwargs)
    head = game.door_filter

    def check_input(text):
        prior.old.check(
            text in ("门，帮我开一开", "门，帮忙合起来"), "wrong_scoring_text"
        )
        game.score_inputs.append(text)
        return head(text)

    game.score_inputs = []
    check_input.threshold = head.threshold
    game.door_filter = check_input
    return game


def run(games, books):
    original = prior.action

    def checked(game, row, stage, text, target=None, detail=None):
        before = len(game.score_inputs)
        result = original(game, row, stage, text, target, detail)
        expected = ["门，" + text.split("，")[1]] if stage in prior.old.SURFACE else []
        prior.old.check(game.score_inputs[before:] == expected, "scoring_count_or_text")
        if expected:
            result["scoring_input"] = expected[0]
        return result

    with (
        patch.object(prior, "request", request),
        patch.object(prior.old, "launch", launch),
        patch.object(prior, "action", checked),
    ):
        return prior.run(games, books)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=64)
    parser.add_argument("--books", type=int, default=16)
    args = parser.parse_args()
    os.environ["NH_FAST_TTY"] = "1"
    report = run(args.games, args.books)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if (
        report["failures"]
        or not report["relative_confirmed"]
        or (args.books and not report["cases"]["book"])
    ):
        raise SystemExit(1)
