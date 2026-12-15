"""In one room, step onto the same gold square with auto pickup off, then on."""

import argparse
import json
from pathlib import Path

import locate
import route_preview
import turn_watch
from experiments.round55.replay import say
from experiments.round57.compare import session
from experiments.round57.replay import change
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from test_real import isolated_game


def step(g, row, point):
    f = g.frame
    if (
        turn_watch.reason(f)
        or list(point) in (f.pets or [])
        or f.cell(*point) not in ".$<"
    ):
        return False
    d = next(k for k, (dx, dy) in OFFSET.items() if (f.x + dx, f.y + dy) == point)
    result = say(g, row, "向" + DIR_CN[d] + "走一步")
    assert result["keys"] == [DIRECTIONS[d]]
    return g.frame.mode == "play" and (g.frame.x, g.frame.y) == point


def trial(g, row):
    cells = locate.cells(g.frame, "gold")
    if len(cells) != 1:
        return "not_unique"
    path = route_preview.plan(g.frame, *cells[0], guarded=True).points
    if not 1 <= len(path) <= 8:
        return "no_short_route"
    row["path"] = path
    row["before"] = g.frame.stats["gold"]
    for pt in path:
        previous = (g.frame.x, g.frame.y)
        if not step(g, row, pt):
            return "interrupted"
    row["off"] = g.frame.stats["gold"]
    assert row["off"] == row["before"]
    floor = g.press(":")
    row["floor"] = floor.message
    if (
        floor.mode != "play"
        or "gold piece" not in floor.message
        or not step(g, row, previous)
    ):
        return "cannot_return"
    change(g, row, "请把自动捡东西这个选项开启", True)
    if not step(g, row, path[-1]):
        return "interrupted_on"
    row["on"] = g.frame.stats["gold"]
    assert row["on"] > row["off"]
    return "picked_up"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    out = p.parse_args().out
    rows = []
    with session() as adviser, out.open("x") as handle:
        classify = adviser.pickup_classifier()
        try:
            for _ in range(100):
                with isolated_game("archeologist") as g:
                    g.adviser = adviser
                    g.setting_filter = classify
                    row = dict(events=[])
                    rows.append(row)
                    row["result"] = trial(g, row)
                    print(len(rows), row["result"], flush=True)
                    if row["result"] == "picked_up":
                        return
        finally:
            json.dump(rows, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    raise RuntimeError("No complete pair")


if __name__ == "__main__":
    main()
