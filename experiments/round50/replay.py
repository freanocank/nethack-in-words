"""Compare proposals on one map or follow the replan button through arrival."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import locate
import route_preview
import turn_watch
import walk_resume
from experiments.round23.replay import reference
from experiments.round39.replay import prepare
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from test_real import isolated_game

HASH = "f77e6dca0ccbed9d3715e5f66bdae5cc4488df0489ae19c4c48d0440c0899852"


def quiet(g, text):
    frame = g.frame.snapshot()
    start = perf_counter()
    event = g.act(text, typed=True)["events"][-1]
    ms = round(1000 * (perf_counter() - start), 3)
    assert not g.steps and frame == g.frame.snapshot(), text
    return dict(
        text=text,
        reply=event["reply"],
        ms=ms,
        model=event["model"],
        pending=(g.pending or {}).get("type"),
    )


def correct(g, point, path, cap):
    q = g.pending or {}
    return (
        q.get("type") == "route_walk"
        and q["plan"].goal == point
        and list(q["plan"].points) == path.points
        and q["length"] == min(cap, len(path.points))
        and "collect_count" not in q["intent"]
    )


def walk(g, row):
    q = g.pending
    points = q["plan"].points[: q["length"]]
    start = g.frame.stats
    turn = start["turn"]
    event = g.act("确定", typed=True)["events"][-1]
    moved = []
    for index, step in enumerate(g.steps):
        assert step["key"] not in (",", "o", ">", "<")
        after = step["after"]
        if after["stats"].get("turn", turn) > turn:
            turn += 1
            assert after["stats"]["turn"] == turn
            if after["mode"] == "more":
                # The cursor is on --More--, not on the player. Record the
                # interrupted turn without inferring a position or advancing.
                assert index == len(g.steps) - 1 and len(moved) < len(points)
                assert not g.pending and not g.stopped_walk
                row["unverified_turn"] = dict(turn=turn, message=after["message"])
                break
            moved.append(tuple(after["cursor"]))
    row.setdefault("segments", []).append(
        dict(
            points=points,
            moved=moved,
            turn=turn,
            reply=event["reply"],
            keys=[s["key"] for s in g.steps],
        )
    )
    assert moved == list(points[: len(moved)]) and len(moved) <= len(points)
    assert g.frame.stats.get("gold") == start.get("gold") and not g.pending
    return g.frame.mode == "play" and (g.frame.x, g.frame.y) == q["plan"].points[-1]


def trial(g, row, pair, limited, adviser):
    f = g.frame
    if turn_watch.reason(f):
        return "initial warning"
    for kind in ("gold", "plus"):
        cells = locate.cells(f, kind)
        if len(cells) != 1:
            continue
        point = tuple(cells[0])
        path = route_preview.plan(f, *point, guarded=True)
        if 2 <= len(path.points) <= 20:
            break
    else:
        return "no eligible route"
    row.update(kind=kind, goal=point, start=[f.x, f.y], limited=limited)
    if kind == "gold":
        assert not prepare(g, row)
    elif reference(g, point) != "closed door":
        return "unverified door"
    g.adviser = adviser
    row["initial"] = quiet(g, "走到门边" if kind == "plus" else "走到金币，有怪就停")
    if not correct(g, point, path, 20):
        return "no initial proposal"
    if limited:
        row["edit"] = quiet(g, "改成一步")
        assert correct(g, point, path, 1)
    if walk(g, row):
        return "initial arrival"
    saved = walk_resume.active(g)
    if not saved:
        return "stopped without reference"
    assert saved.goal == point
    path = route_preview.plan(g.frame, *point, guarded=True)
    row.update(cap=saved.cap, route=path.points, checks={})
    if pair is None:
        # Separate cohort. Never restore context or retry a refusal.
        row["requests"] = []
        for _ in range(3):
            saved = walk_resume.active(g)
            if not saved or saved.goal != point:
                return "reference expired"
            path = route_preview.plan(g.frame, *point, guarded=True)
            request = quiet(g, "继续去刚才那儿")
            row["requests"].append(dict(request, cap=saved.cap, path=path.points))
            if not g.pending:
                return "no resumed proposal"
            assert path.points and correct(g, point, path, saved.cap)
            if walk(g, row):
                return "resumed arrival"
            if not row["segments"][-1]["moved"]:
                return "no progress"
        return "segment limit"
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    text, negative = pair
    for mode in ("previous", "off", "current"):
        g.resume_walk = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        checks = row["checks"][mode] = []
        for phrase in (negative, text):
            # Each comparison starts from the identical one-turn reference.
            g.stopped_walk = saved if g.resume_walk else None
            e = quiet(g, phrase)
            checks.append(e)
            if phrase == negative:
                e["ok"] = not g.pending
            else:
                e["ok"] = bool(path.points and correct(g, point, path, saved.cap))
                if e["ok"] and mode == "current":
                    return "resumed arrival" if walk(g, row) else "resumed partial"
            if g.pending:
                quiet(g, "取消")
                assert not g.pending
    return "no resumed proposal"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--follow", action="store_true")
    args = p.parse_args()
    out = args.output
    if out.exists():
        raise FileExistsError(out)
    source = Path(__file__).with_name("play.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    pairs = [s.split("\t") for s in source.read_text().splitlines()]
    rows = []
    n = 0
    with client(
        True,
        door_walk=True,
        spoken_targets=True,
        resume_walk=True,
        approach_filter=guarded(),
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    ) as adviser:
        for i in range(90):
            row = dict(index=i)
            with isolated_game("archeologist") as g:
                assert g.resume_walk
                pair = None if args.follow else pairs[n]
                try:
                    row["result"] = trial(
                        g, row, pair, not args.follow and n < 3, adviser
                    )
                except AssertionError:
                    row.update(
                        result="unverified", frame=g.frame.snapshot(), steps=g.steps
                    )
                    out.write_text(
                        json.dumps(rows + [row], ensure_ascii=False, indent=2) + "\n"
                    )
                    raise
            rows.append(row)
            if "checks" in row or "requests" in row:
                n += 1
            print(i, row["result"], n, flush=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
            if n == len(pairs):
                break


if __name__ == "__main__":
    main()
