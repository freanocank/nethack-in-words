"""Compare pet wait requests on identical interrupted vanilla maps."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import locate
import route_preview
import turn_watch
import walk_resume
from experiments.round23.replay import reference
from experiments.round39.replay import prepare
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from experiments.round50.replay import correct, quiet, walk
from test_real import isolated_game

HASH = "259a7b5b399687c02fabcf5bb43e4b97c5f507025726c5e7592480e465a1f7c2"


def setup(g, row, adviser):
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
    row.update(kind=kind, goal=point, start=[f.x, f.y])
    if kind == "gold":
        assert not prepare(g, row)
    elif reference(g, point) != "closed door":
        return "unverified door"
    g.adviser = adviser
    row["initial"] = quiet(g, "走到门边" if kind == "plus" else "走到金币，有怪就停")
    if not correct(g, point, path, 20):
        return "no initial proposal"
    if walk(g, row):
        return "initial arrival"
    saved = walk_resume.active(g, waiting=True)
    if not saved:
        return "no pet wait"
    assert saved.goal == point
    row.update(cap=saved.cap, covered=point in saved.at[1], pets=g.frame.pets)
    return ""


def compare(g, row, pair, adviser):
    saved = walk_resume.active(g, waiting=True)
    text, negative = pair
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    row["checks"] = {}
    for mode in ("previous", "off", "current"):
        g.pet_wait = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        checks = row["checks"][mode] = []
        for phrase in (negative, text):
            g.stopped_walk = None if mode == "previous" and row["covered"] else saved
            e = quiet(g, phrase)
            checks.append(e)
            q = g.pending or {}
            if phrase == negative:
                e["ok"] = not q
            else:
                e["ok"] = (
                    q.get("type") == "pet_wait"
                    and q["destination"] == saved
                    and q["intent"]["count"] == 1
                    and q["intent"]["next_walk"]["limit"] == saved.cap
                    and q["intent"]["next_walk"]["resume_at"] == saved.goal
                )
                if e["ok"] and mode == "current":
                    return resume(g, row, saved)
            if q:
                quiet(g, "取消")
                assert not g.pending
    return "declined"


def resume(g, row, saved):
    start = g.frame
    e = g.act("确定", typed=True)["events"][-1]
    f = g.frame
    row["wait"] = dict(
        keys=[s["key"] for s in g.steps],
        reply=e["reply"],
        pets=f.pets,
        before=[start.x, start.y],
        after=[f.x, f.y],
        turns=[start.stats["turn"], f.stats.get("turn")],
    )
    assert row["wait"]["keys"] == ["."]
    if not g.pending:
        return "stopped after wait"
    assert (
        (start.x, start.y) == (f.x, f.y) and not turn_watch.reason(f) and not f.message
    )
    assert f.stats == {**start.stats, "turn": start.stats["turn"] + 1}
    assert f.cell(*saved.goal) == saved.glyph and saved.goal not in set(
        map(tuple, f.pets or [])
    )
    path = route_preview.plan(f, *saved.goal, guarded=True)
    assert path.points and correct(g, saved.goal, path, saved.cap)
    return "resumed arrival" if walk(g, row) else "resumed partial"


def follow(g, row):
    """Prefer an available detour. Allow at most one wait in three requests."""
    row["requests"] = []
    point = tuple(row["goal"])
    for _ in range(3):
        saved = walk_resume.active(g) or walk_resume.active(g, waiting=True)
        if not saved:
            return "reference expired"
        assert saved.goal == point
        path = route_preview.plan(g.frame, *point, guarded=True)
        if path.points:
            e = quiet(g, "继续去刚才那儿")
            row["requests"].append(dict(e, cap=saved.cap, path=path.points))
            if not g.pending:
                return "no proposal"
            assert correct(g, point, path, saved.cap)
            if walk(g, row):
                return "detour arrival"
        elif "wait" not in row and walk_resume.active(g, waiting=True):
            e = quiet(g, "等宠物一回合，再重算路线")
            row["requests"].append(dict(e, cap=saved.cap, path=[]))
            assert g.pending["type"] == "pet_wait" and g.pending["destination"] == saved
            result = resume(g, row, saved)
            if result != "resumed partial":
                return result
        else:
            return "unreachable"
        if not row["segments"][-1]["moved"]:
            return "no progress"
    return "segment limit"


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
        pet_wait=True,
        door_walk=True,
        spoken_targets=True,
        resume_walk=True,
        approach_filter=guarded(),
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    ) as adviser:
        for i in range(135):
            row = dict(index=i)
            with isolated_game("archeologist") as g:
                assert g.pet_wait
                try:
                    row["result"] = setup(g, row, adviser) or (
                        follow(g, row)
                        if args.follow
                        else compare(g, row, pairs[n], adviser)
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
