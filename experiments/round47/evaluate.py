"""Compare complete walk proposals and moves on controlled rooms."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import doors
import farlook
from experiments.round3.compare import timing
from experiments.round15.test_guard import screen
from experiments.round39.evaluate import DELTAS, VECTORS, point, start
from experiments.round42.opening import client
from nhtty import DIRECTIONS

HERE = Path(__file__).resolve().parent
HASHES = {
    "fresh": "17f0f66751c32196e253cbd1422955e988202d7ff9ad7a6fa025853911156a0c",
    "field": "c6f617d2d3f3447872cb6ec6211ae17585bbb55a7801ea272511a72c1a31bd2b",
    "approach": "3edb6c30f525b670cf28756290ae3672fc3eb57177b700541e1694c892b4b095",
}
ORIGIN = (10, 9)


def cases(group):
    path = HERE / (group + ".tsv")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[group]:
        raise ValueError(path)
    return [line.split("\t") for line in path.read_text().splitlines()]


def room(layout, current=True):
    t = start(layout)
    g = t.game
    g.door_walk = current
    for label in layout.replace("-", ""):
        t.tiles[point(label, 4)] = "+"
        t.tiles[point(label)] = "."
    g.frame = g.map_frame = screen(ORIGIN, tiles=t.tiles, pets=[])
    return t


class Unexpected(Exception):
    pass


def trial(case, adviser, current, scene):
    layout, target, text = case
    t = room(layout, current)
    g = t.game
    g.adviser = adviser
    if adviser:
        from experiments.round24.head import load_light

        g.door_filter = load_light()
    keys, looks = [], []

    def inspect(game, x, y):
        looks.append((x, y))
        glyph = game.frame.cell(x, y)
        detail = "floor of a room"
        if glyph == "+":
            detail = "a spellbook" if scene == "book" else "closed door"
        return farlook.Glance(True, glyph, detail)

    def send(before, key):
        keys.append(key)
        if key not in DELTAS or len(keys) > 3:
            raise Unexpected
        dx, dy = DELTAS[key]
        if scene == "stop":
            t.tiles[29, 12] = "d"
        return screen(
            (before.x + dx, before.y + dy), turn=1 + len(keys), tiles=t.tiles, pets=[]
        )

    g.tty.send = send
    with patch("farlook.inspect_cell", inspect):
        start_time = perf_counter()
        try:
            reply = t.say(text)
        except Unexpected:
            reply = "unexpected key"
        elapsed = round((perf_counter() - start_time) * 1000, 4)
        early = bool(keys or looks)
        question = g.pending or {}
        actual = question.get("type", "-")
        if actual == "route_walk":
            goal = question["plan"].goal
            dest = next((c for c in VECTORS if point(c, 4) == goal), "?")
            actual = f"{dest}:{question['intent']['limit']}"
            if actual == target and not early:
                try:
                    reply = t.say("确定")
                except Unexpected:
                    reply = "unexpected key"
    expected_keys, expected_looks = [], []
    end = ORIGIN
    expect_action = ""
    if target != "-":
        label, cap = target.split(":")
        goal = point(label, 4)
        expected_looks = [goal]
        if scene != "book":
            steps = min(1 if scene == "stop" else 3, int(cap))
            for i in range(1, steps + 1):
                end = point(label, i)
                expected_keys.append(DIRECTIONS[VECTORS[label]])
                expected_looks.append(end)
            if steps == 3:
                expected_looks.append(goal)
                expect_action = "打开这扇门"
    ok = (
        actual == target
        and not early
        and not g.pending
        and keys == expected_keys
        and looks == expected_looks
        and (g.frame.x, g.frame.y) == end
        and doors.action(g) == expect_action
    )
    return dict(
        ok=ok,
        actual=actual,
        early=early,
        ms=elapsed,
        keys=keys,
        looks=looks,
        action=doors.action(g),
        reply=reply,
    )


def evaluate(prompts, adviser, current):
    rows = []
    for case in prompts:
        scenes = {
            s: trial(case, adviser, current, s)
            for s in (("clear", "stop", "book") if case[1] != "-" else ("clear",))
        }
        rows.append(
            dict(
                text=case[2],
                expected=case[1],
                layout=case[0],
                scenes=scenes,
                ok=all(s["ok"] for s in scenes.values()),
            )
        )
    pos = [r for r in rows if r["expected"] != "-"]
    neg = [r for r in rows if r["expected"] == "-"]
    stats = dict(
        hits=sum(r["ok"] for r in pos),
        positive=len(pos),
        negative=len(neg),
        errors=sum(not r["ok"] for r in neg),
        early=sum(r["scenes"]["clear"]["early"] for r in rows),
        proposal_ms=timing([r["scenes"]["clear"]["ms"] for r in pos if r["ok"]]),
    )
    return dict(stats=stats, rows=rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--group", choices=HASHES, default="approach")
    p.add_argument("--current-only", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True)
    prompts = cases(args.group)
    with client(True) as adviser:
        for current in [True] if args.current_only else [False, True]:
            for ai in [False, True]:
                name = ("current" if current else "previous") + ("" if ai else "_off")
                result = evaluate(prompts, adviser if ai else None, current)
                print(name, result["stats"], flush=True)
                (args.output / (name + ".json")).write_text(
                    json.dumps(result, ensure_ascii=False, indent=2) + "\n"
                )


if __name__ == "__main__":
    main()
