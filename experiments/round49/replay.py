"""Use one disposable map per pair. Only approve a checked walk from the new client."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import locate
import nhtty
import route_preview
import turn_watch
from experiments.round15.replay import direction
from experiments.round23.replay import reference
from experiments.round35.replay import confirm
from experiments.round36 import terrain
from experiments.round39.replay import prepare as gold_start
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from test_real import isolated_game

HASH = "60fcace16c3b64ef4432b98014ac44cd681e5856b9a5c276b6467e9b9e420c89"


def prepare_up(g, row):
    f = g.frame
    if turn_watch.reason(f):
        return "initial warning"
    row["goal"] = [f.x, f.y]
    for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        dest = f.x + dx, f.y + dy
        if f.cell(*dest) != "." or list(dest) in (f.pets or []):
            continue
        if reference(g, dest) != "floor of a room":
            continue
        current = g.press(nhtty.DIRECTIONS[direction(f, dest)])
        if (
            current.mode != "play"
            or current.message
            or current.cell(f.x, f.y) != "<"
            or (current.x, current.y) != dest
            or turn_watch.reason(current)
        ):
            return "setup interrupted"
        return ""
    return "no initial step"


def compare(g, row, pair, adviser, score):
    kind, text, negative = pair
    point = tuple(row["goal"])
    f = g.frame
    path = route_preview.plan(f, *point, guarded=True)
    if not 1 <= len(path.points) <= 20 or locate.cells(f, kind) != [list(point)]:
        return "no route"
    if kind == "down":
        row["detail"] = reference(g, point)
        if row["detail"] not in ("staircase down", "branch staircase down"):
            return "unknown stairs"
    row.update(start=[f.x, f.y], path=path.points, events=[], walks=[], ms={})
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}

    def submit(txt):
        start = perf_counter()
        e = g.act(txt, typed=True)["events"][-1]
        q = g.pending or {}
        record = dict(
            mode=mode,
            text=txt,
            reply=e["reply"],
            pending=q.get("type"),
            model=e["model"],
            keys=[s["key"] for s in g.steps],
            ms=round(1000 * (perf_counter() - start), 3),
        )
        row["events"].append(record)
        return record

    for mode in ("previous", "off", "current"):
        for k, v in filters.items():
            setattr(g, k, v if mode != "off" else None)
        g.adviser = adviser if mode != "off" else None
        g.approach_filter = score if mode != "off" else None
        g.spoken_targets = mode != "previous"
        before = g.frame
        for phrase in (negative, text):
            e = submit(phrase)
            if e["keys"] or g.frame.fingerprint != before.fingerprint:
                return "early input"
            q = g.pending or {}
            right = (
                q.get("type") == "route_walk"
                and q["plan"].goal == point
                and list(q["plan"].points) == path.points
                and q["length"] == len(path.points)
                and "collect_count" not in q["intent"]
            )
            e["ok"] = bool(not q if phrase == negative else right)
            if right and phrase == text and mode == "current":
                break
            if q:
                assert not submit("取消")["keys"] and not g.pending
    if not g.pending:
        return "declined"
    shown = g.events[-1]["path"]
    result = confirm(g, row, shown, 20, gold=kind == "gold")
    assert not g.pending
    if kind == "gold":
        row["after"] = g.frame.stats.get("gold")
        assert row["after"] == row["money"]
        if result == "arrived":
            floor = g.press(":")
            row["floor"] = floor.message
            assert "gold piece" in floor.message
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--kind", choices=["up", "down", "gold"], required=True)
    args = p.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    source = Path(__file__).with_name("play.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    kind = args.kind
    pairs = [
        s.split("\t")
        for s in source.read_text().splitlines()
        if s.startswith(kind + "\t")
    ]
    n = 0
    rows = []
    score = guarded()
    role = "tourist" if kind == "down" else "archeologist"
    opts = nhtty.OPT + (",pettype:none" if kind == "down" else "")
    with (
        client(
            True,
            spoken_targets=True,
            door_walk=True,
            stock_counts=True,
            stock_take=True,
            recount=True,
            stock_filter=MORE.load_light(),
        ) as adviser,
        patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}),
        patch.object(nhtty, "OPT", opts),
    ):
        for i in range(96):
            with isolated_game(role) as game:
                row = dict(index=i, kind=kind)
                rows.append(row)

                def measure(g, row):
                    return compare(g, row, pairs[n], adviser, score)

                try:
                    if kind == "down":
                        result = terrain.trial(game, row, target=">", review=measure)
                    else:
                        result = (gold_start if kind == "gold" else prepare_up)(
                            game, row
                        ) or measure(game, row)
                    row["result"] = result
                    if "events" in row:
                        print(
                            i,
                            n,
                            result,
                            [r.get("ok") for r in row["events"] if "ok" in r],
                            flush=True,
                        )
                        n += 1
                finally:
                    game.adviser = None
                    args.output.write_text(
                        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
                    )
            if n == len(pairs):
                break
    print(n, len(rows), flush=True)


if __name__ == "__main__":
    main()
