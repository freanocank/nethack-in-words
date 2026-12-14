"""Verify direction labels against independent routes in isolated vanilla games."""

import argparse
import json
import os
import re
from collections import Counter
from copy import deepcopy
from functools import partial
from itertools import groupby
from unittest.mock import patch

from adventure import Adventure, Adviser
from experiments.round3.compare import timing
from experiments.round11.replay import ROLES, check
from experiments.round14.replay import inspect_floor, read_only, reference, verify_path
from test_real import isolated_game

KEYS = dict(
    zip(
        ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)),
        "kulnjbhy",
        strict=True,
    )
)
LAST = "就上一个我选的位置，走过去都要按哪些键？"


def trial(game, advisers):
    start = deepcopy(game.frame)
    hero = start.x, start.y
    tiles, floor, distances, selected = reference(start)
    stats, times = Counter(), []
    coins = [p for p in tiles if tiles[p] == "$"]
    coin = coins[0] if len(coins) == 1 else None

    for adviser in advisers:
        game.adviser = adviser
        for prompt, keys in (
            ("已经站到楼梯上面了，往上一层按哪个键", ["<"]),
            ("用字母键怎么走左上那一格", ["y"]),
        ):
            _, ms = read_only(game, start, prompt, "help")
            check(game.key_tip and game.key_tip["keys"] == keys, "wrong_binding")
            times.append(ms)
            stats["tip"] += 1
        for target, goal, question in (
            ("gold", coin, "去拿金币的话，方向键依次按什么"),
            ("last", selected, LAST),
        ):
            if target == "last":
                if not selected:
                    stats["no_floor"] += 1
                    continue
                inspect_floor(game, start, selected)
            event, ms = read_only(game, start, question, "path")
            times.append(ms)
            check(
                not game.key_tip and event["prediction"]["target"] == target,
                "wrong_query",
            )
            outcome = verify_path(event, hero, goal, False, floor, distances)
            stats[target + "_" + outcome] += 1
            if outcome == "drawn":
                points = event["path"]["points"]
                keys = [
                    KEYS[u - x, v - y]
                    for (x, y), (u, v) in zip([hero, *points], points)
                ]
                expected = [(k, str(len(list(group)))) for k, group in groupby(keys)]
                actual = re.findall(r"（([a-z])）\s*(\d+) 步", event["reply"])
                check(actual == expected[:6], "wrong_key_or_count")
                stats["segments"] += len(actual)
        if selected:
            event, ms = read_only(game, start, LAST, "unsafe")
            check("path" not in event and not game.key_tip, "stale_target")
            times.append(ms)
            stats["expired"] += 1
    return stats, times


def run(games):
    adviser = Adviser("mini14")
    factory = partial(
        Adventure, routes=True, route_steps=True, key_help=True, dialogue_mode=True
    )
    stats, times = Counter(), []
    try:
        adviser.loader.result()
        for i in range(games):
            order = [None, adviser] if i % 4 < 2 else [adviser, None]
            with (
                patch("test_real.Adventure", factory),
                isolated_game(ROLES[i % 2]) as game,
            ):
                part, samples = trial(game, order)
                stats.update(part)
                times.extend(samples)
    finally:
        adviser.pool.shutdown()
    return dict(
        games=games, modes=["offline", "mini14"], counts=stats, ms=timing(times)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=8)
    args = parser.parse_args()
    os.environ.update(
        NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    print(json.dumps(run(args.games), indent=2))
