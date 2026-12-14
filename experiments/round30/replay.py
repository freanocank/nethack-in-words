"""Real adjacent doors, walls and books, with independently expected tty input."""

import argparse
import json
import os
from collections import Counter
from unittest.mock import patch

from experiments.round24 import replay as old

# Expected player position for a target direction. Independent of the parser.
PLAYER = dict(
    w="东", e="西", n="南", s="北", nw="东南", ne="西南", sw="东北", se="西北"
)


def request(direction, verb):
    action_word = {"打开": "开", "关上": "关"}[verb]
    return f"我站在门的{PLAYER[direction]}方，帮忙{action_word}一下吧"


def action(game, row, stage, text, target=None, detail=None):
    if stage == "adjacent":
        # Keep the independently computed target, cursor path and native detail.
        dx, dy = target[0] - game.frame.x, target[1] - game.frame.y
        side = PLAYER[old.native.DIRECTION[dx, dy]]
        text = f"我站在门的{side}方，先看看门"
    if stage not in old.SURFACE:
        return old.ACTION(game, row, stage, text, target, detail)
    scene, tail = text.split("，")
    side = scene.removeprefix("我站在门的").removesuffix("方")
    for name, negative in (
        ("conflict", scene + "，往" + side + ("开门" if "开" in tail else "关门")),
        ("distance", scene + "两格，" + tail),
        ("negated", scene + "，别" + tail),
        ("conditional", "要是" + scene + "，" + tail),
        ("compound", text + "再往前走一步"),
        ("quoted", "他说" + text),
        ("question", text + "可以吗"),
    ):
        old.guarded(game, row, stage, negative, rejected=name)
    return old.guarded(game, row, stage, text, target, detail)


def run(games, books):
    with patch.object(old, "request", request), patch.object(old, "action", action):
        report = old.run(games, books)
    report["relative_confirmed"] = Counter(
        a["outcome"]
        for r in report["trials"]
        for a in r["actions"]
        if a.get("via") == "direct" and "outcome" in a
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=48)
    parser.add_argument("--books", type=int, default=12)
    args = parser.parse_args()
    os.environ["NH_FAST_TTY"] = "1"
    report = run(args.games, args.books)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if (
        report["failures"]
        or not report["relative_confirmed"]
        or (args.books and not report["cases"]["book"])
    ):
        raise SystemExit(1)
