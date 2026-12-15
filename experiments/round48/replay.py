"""Compare the same utterance and original map before authorizing a single walk."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import doors
import locate
import route_preview
import turn_watch
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from test_real import isolated_game

DIGEST = "0bca9078e80acfb99c693ed06fba3cac3a52669f8041b6ab5f8bb8449b3b9049"


def play(g, adviser, model, pair, row):
    f = g.frame
    cells = locate.cells(f, "plus")
    if len(cells) != 1 or turn_watch.reason(f):
        return "no single safe candidate"
    x, y = cells[0]
    route = route_preview.plan(f, x, y, guarded=True)
    if not 1 <= len(route.points) <= 20:
        return "no walk"
    row.update(start=[f.x, f.y], goal=[x, y], path=route.points, events=[])

    def say(text):
        start = perf_counter()
        e = g.act(text, typed=True)["events"][-1]
        q = g.pending or {}
        result = dict(
            mode=mode,
            text=text,
            model=e["model"],
            turn=e["turn"],
            reply=e["reply"],
            pending=q.get("type"),
            ms=round((perf_counter() - start) * 1000, 3),
            keys=[s["key"] for s in g.steps],
        )
        row["events"].append(result)
        return result

    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    for mode in ("off", "previous", "guarded"):
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        g.adviser = None if mode == "off" else adviser
        g.approach_filter = model if mode == "guarded" else None
        for i in (1, 0):
            r = say(pair[i])
            if r["keys"] or f.fingerprint != g.frame.fingerprint:
                return "unexpected action"
            correct = (
                r["pending"] == "route_walk"
                and g.pending["plan"].goal == (x, y)
                and list(g.pending["plan"].points) == route.points
                and g.pending["length"] == len(route.points)
            )
            r["ok"] = bool(not g.pending if i else correct)
            if not i and correct and mode == "guarded":
                break
            if g.pending:
                assert not say("取消")["keys"] and not g.pending
    if not g.pending:
        return "declined"
    result = say("确定")
    assert not g.pending and not set(result["keys"]) & {"o", "c", ","}
    turn = f.stats["turn"]
    moved = []
    for s in g.steps:
        snap = s["after"]
        if snap["stats"].get("turn", turn) > turn:
            turn += 1
            assert snap["stats"]["turn"] == turn
            moved.append(tuple(snap["cursor"]))
    row["moved"] = moved
    assert moved == route.points[: len(moved)] and result["turn"] == turn
    if not doors.action(g):
        return "stopped"
    assert (
        moved == route.points
        and g.door_focus.point == (x, y)
        and doors.action(g) == "打开这扇门"
    )
    return "arrived"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    source = Path(__file__).with_name("play.tsv")
    assert sha256(source.read_bytes()).hexdigest() == DIGEST
    pairs = [s.split("\t") for s in source.read_text().splitlines()]
    rows = []
    n = 0
    model = guarded()
    with client(
        True,
        door_walk=True,
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    ) as adviser:
        for i in range(120):
            with isolated_game("archeologist") as g:
                row = dict(index=i)
                rows.append(row)
                try:
                    row["result"] = play(g, adviser, model, pairs[n], row)
                    if "events" in row:
                        print(
                            i,
                            n,
                            pairs[n][0],
                            row["result"],
                            [e["ok"] for e in row["events"] if "ok" in e],
                            flush=True,
                        )
                        n += 1
                finally:
                    args.output.write_text(
                        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
                    )
                    g.adviser = None
            if n == len(pairs):
                break
    assert n == len(pairs)


if __name__ == "__main__":
    main()
