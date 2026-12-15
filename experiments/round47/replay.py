"""Check confirmed paths and separate door actions in disposable games."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import doors
import locate
import route_preview
import turn_watch
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from test_real import isolated_game


def play(game, row, confirm_open):
    f = game.frame
    cells = locate.cells(f, "plus")
    row.update(cells=cells, start=[f.x, f.y], events=[])
    if not cells or turn_watch.reason(f):
        return "no candidate" if not cells else "initial warning"
    for x, y in cells:
        path = route_preview.plan(f, x, y, guarded=True)
        if 1 <= len(path.points) <= 20:
            break
    else:
        return "no walk"
    row.update(goal=[x, y], path=path.points)

    def say(text, quiet=False):
        start = perf_counter()
        e = game.act(text, typed=True)["events"][-1]
        keys = [s["key"] for s in game.steps]
        row["events"].append(
            dict(
                text=text,
                reply=e["reply"],
                turn=e["turn"],
                keys=keys,
                ms=round((perf_counter() - start) * 1000, 3),
            )
        )
        if quiet:
            assert not keys
        return e

    def propose():
        if len(cells) > 1:
            e = say(f"远看坐标{x},{y}")
            if e.get("glance", {}).get("detail") != "closed door":
                return False
            say("走到这扇门旁", True)
        else:
            say("走到门边，有怪就停", True)
        if not game.pending:
            return False
        assert game.pending["type"] == "route_walk"
        plan = game.pending["plan"]
        assert plan.goal == (x, y) and list(plan.points) == list(path.points)
        return True

    if len(cells) > 1:
        e = say("走到门边", True)
        assert not game.pending and e["locate"]["cells"] == cells
    if not propose():
        return "no proposal"
    say("取消", True)
    say("确定", True)
    assert not game.pending
    if not propose():
        return "no repeat"
    e = say("确定")
    assert not game.pending and not ({"o", "c", ","} & set(row["events"][-1]["keys"]))
    turn = f.stats["turn"]
    moved = []
    for s in game.steps:
        after = s["after"]
        if after["stats"].get("turn", turn) > turn:
            turn += 1
            assert turn == after["stats"]["turn"]
            moved.append(tuple(after["cursor"]))
    row.update(moved=moved)
    assert moved == list(map(tuple, path.points[: len(moved)]))
    assert e["turn"] == turn
    if not doors.action(game):
        return "stopped"
    assert moved == list(map(tuple, path.points))
    assert doors.action(game) == "打开这扇门" and game.frame.cell(x, y) == "+"
    say("打开这扇门", True)
    assert game.pending["type"] == "door" and game.pending["viewed"].point == (x, y)
    if confirm_open:
        say("确定")
        assert row["events"][-1]["keys"].count("o") == 1
    else:
        say("取消", True)
        assert game.frame.stats["turn"] == turn
    return "arrived"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--games", type=int, default=24)
    args = p.parse_args()
    rows = []
    with client(
        True,
        door_walk=True,
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    ) as adviser:
        for i in range(args.games):
            with isolated_game("archeologist") as game:
                game.adviser = adviser
                row = {"index": i}
                rows.append(row)
                try:
                    row["result"] = play(
                        game,
                        row,
                        sum(r.get("result") == "arrived" for r in rows) % 2 == 1,
                    )
                    print(
                        i,
                        row["result"],
                        [e["reply"] for e in row["events"][-1:]],
                        flush=True,
                    )
                finally:
                    args.output.write_text(
                        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
                    )
                    game.adviser = None


if __name__ == "__main__":
    main()
