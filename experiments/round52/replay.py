"""Compare same-frame resumptions and follow the approved route for up to four segments."""

import argparse
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import route_preview
import turn_watch
import walk_resume
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from experiments.round50.replay import correct, quiet, walk
from experiments.round51.replay import setup
from test_real import isolated_game

HASH = "dc617fe4bcc5079b3efa54f5bcaef667117e3ca6dfb476741938824b2ec1a1f1"


def footprints(row):
    visited = [tuple(row["start"])]
    for s in row["segments"]:
        visited.extend(map(tuple, s["moved"]))
    assert len(set(visited)) == len(visited)
    return tuple(visited[:-1])


def compare(g, row, saved, path, pair, adviser):
    text, negative = pair
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    row["checks"] = {}
    for mode in ("previous", "off", "current"):
        g.avoid_retrace = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        checks = row["checks"][mode] = []
        for phrase in (negative, text):
            g.stopped_walk = (
                saved
                if g.avoid_retrace
                else walk_resume.options(
                    g.frame, replace(saved, trail=(), back_steps=0, detour_steps=None)
                )
            )
            e = quiet(g, phrase)
            checks.append(e)
            q = g.pending or {}
            if phrase == negative:
                e["ok"] = not q
            else:
                e["ok"] = correct(g, saved.goal, path, saved.cap)
                if q.get("type") == "route_walk":
                    e["points"] = q["plan"].points
                if e["ok"] and mode == "current":
                    return True
            if q:
                quiet(g, "取消")
                assert not g.pending
    return False


def follow(g, row, pair, adviser):
    row["requests"] = []
    point = tuple(row["goal"])
    for _ in range(4):
        saved = walk_resume.active(g) or walk_resume.active(g, waiting=True)
        if not saved:
            return "reference expired"
        trail = footprints(row)
        assert saved.goal == point and saved.trail == trail
        direct = route_preview.plan(g.frame, *point, guarded=True)
        path = route_preview.plan(g.frame, *point, guarded=True, avoid=trail)
        assert not set(trail).intersection(path.points)
        attempt = dict(
            original=direct.points,
            avoiding=path.points,
            trail=trail,
            cap=saved.cap,
            pets=g.frame.pets,
        )
        row["requests"].append(attempt)
        if path.points:
            if "checks" not in row:
                if not compare(g, row, saved, path, pair, adviser):
                    return "declined"
            else:
                attempt["offer"] = quiet(g, "继续去刚才那儿")
                if not g.pending:
                    return "no proposal"
        elif "wait" not in row and walk_resume.active(g, waiting=True):
            attempt["offer"] = quiet(g, "等宠物一回合，再重算路线")
            assert g.pending["type"] == "pet_wait" and g.pending["destination"] == saved
            start = g.frame
            e = g.act("确定", typed=True)["events"][-1]
            f = g.frame
            row["wait"] = dict(
                keys=[s["key"] for s in g.steps], reply=e["reply"], pets=f.pets
            )
            assert row["wait"]["keys"] == ["."]
            if not g.pending:
                return "stopped after wait"
            assert (
                (start.x, start.y) == (f.x, f.y)
                and not turn_watch.reason(f)
                and not f.message
            )
            assert f.stats == {**start.stats, "turn": start.stats["turn"] + 1}
            assert f.cell(*point) == saved.glyph
            path = route_preview.plan(f, *point, guarded=True, avoid=trail)
            attempt["after_wait"] = path.points
        else:
            return "no forward route"
        assert path.points and correct(g, point, path, saved.cap)
        assert not set(trail).intersection(g.pending["plan"].points)
        arrived = walk(g, row)
        footprints(row)
        if arrived:
            return "resumed arrival"
        if not row["segments"][-1]["moved"]:
            return "no progress"
    return "segment limit"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    out = p.parse_args().output
    if out.exists():
        raise FileExistsError(out)
    source = Path(__file__).with_name("play.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    pairs = [s.split("\t") for s in source.read_text().splitlines()]
    rows = []
    n = 0
    with client(
        True,
        avoid_retrace=True,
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
        for i in range(180):
            row = dict(index=i)
            with isolated_game("archeologist") as g:
                assert g.avoid_retrace
                try:
                    row["result"] = setup(g, row, adviser) or follow(
                        g, row, pairs[n], adviser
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
            if "checks" in row:
                n += 1
            print(i, row["result"], n, flush=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
            if n == len(pairs):
                break


if __name__ == "__main__":
    main()
