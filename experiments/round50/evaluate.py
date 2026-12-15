"""Score fresh requests after an actual interrupted walk in a simulated room."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import doors
import farlook
import route_preview
from experiments.round3.compare import timing
from experiments.round15.test_guard import screen
from experiments.round39.evaluate import DELTAS, start
from experiments.round42.opening import client
from experiments.round48.head import guarded
from experiments.round49.evaluate import DESCRIPTIONS, ORIGIN, Unexpected

HERE = Path(__file__).resolve().parent
HASHES = {
    "field": "ab441afc9fab4cae21bef53f4681e9532d7f4612daabeaff1cd2d7810f16ffac",
    "resume": "edbeab8a198c9d4f1ea2c79878f3a42d6eec6f37b2b5ce76b068a063903e74aa",
}
FIRST = {
    "$": "走到金币，有怪就停",
    ">": "走到下楼梯，有怪就停",
    "<": "走到上楼梯，有怪就停",
    "+": "走到门边",
}
DETAILS = {**DESCRIPTIONS, "+": "closed door"}
KEYS = {v: k for k, v in DELTAS.items()}


def cases(name):
    path = HERE / (name + ".tsv")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == HASHES[name]
    rows = [r.split("\t") for r in path.read_text().splitlines()]
    others = {
        s.split("\t")[-1]
        for f in HERE.glob("*.tsv")
        if f != path
        for s in f.read_text().splitlines()
    }
    assert all(r[-1] not in others for r in rows)
    return rows


class Room:
    def __init__(self, glyph, scene, current=True, adviser=None, score=None):
        t = self.t = start("-")
        g = self.g = t.game
        self.scene = scene
        self.glyph = glyph
        self.goal = (14 if glyph == "+" else 13, 9)
        t.tiles[self.goal] = glyph
        t.tiles[7, 7] = " "
        self.keys = []
        self.looks = []
        self.calls = []
        self.pets = []
        g.tty.send = self.send
        g.gold_choice = g.ground_pickups = g.collect_gold = g.spoken_targets = (
            g.door_walk
        ) = True
        g.resume_walk = current
        g.frame = g.map_frame = screen(ORIGIN, tiles=t.tiles, pets=[])
        g.adviser = adviser
        if score:

            def probe(s):
                value = score(s)
                self.calls.append([s, round(value, 6)])
                return value

            probe.threshold = score.threshold
            g.approach_filter = probe

    def inspect(self, g, x, y):
        self.looks.append((x, y))
        tile = g.frame.cell(x, y)
        return farlook.Glance(True, tile, DETAILS.get(tile, "unknown"))

    def send(self, before, key):
        self.keys.append(key)
        if key[-1] not in DELTAS or len(self.keys) > 6:
            raise Unexpected
        dx, dy = DELTAS[key[-1]]
        position = before.x + dx, before.y + dy
        tiles = self.t.tiles
        message = ""
        if before.stats["turn"] == 1 and self.scene != "limit":
            if self.scene == "pet":
                self.pets = [[12, 9]]
                tiles[12, 9] = "d"
            else:
                message = "You hear a distant sound."
            if self.scene == "lost":
                tiles[self.goal] = "."
            if self.scene == "danger":
                tiles[25, 12] = "x"
            # A second, identically marked cell is revealed on this turn.
            tiles[7, 7] = self.glyph
        return screen(
            position,
            turn=before.stats["turn"] + 1,
            tiles=tiles,
            pets=self.pets,
            message=message,
        )

    def interrupt(self, text=None):
        g = self.g
        self.t.say(text or FIRST[self.glyph])
        assert not self.keys and g.pending and g.pending["plan"].goal == self.goal
        if self.scene == "limit":
            self.t.say("改成一步")
        reply = self.t.say("确定")
        assert (
            self.keys == ["l"] and not g.pending and (g.frame.x, g.frame.y) == (11, 9)
        ), reply
        self.keys.clear()
        self.looks.clear()
        self.calls.clear()
        return reply


def trial(case, scene, current, adviser, score):
    glyph, cap, text = case
    room = Room(glyph, scene, current, adviser, score)
    g = room.g
    expected_keys = []
    expected_looks = []
    pos = (11, 9)
    action = ""
    with patch("farlook.inspect_cell", room.inspect):
        room.interrupt()
        path = route_preview.plan(g.frame, *room.goal, guarded=True)
        assert len(path.points) >= 2 and (scene != "pet" or (12, 9) not in path.points)
        start_time = perf_counter()
        try:
            reply = room.t.say(text)
        except Unexpected:
            reply = "unexpected key"
        ms = round(1000 * (perf_counter() - start_time), 4)
        early = bool(room.keys or room.looks)
        q = g.pending or {}
        actual = q.get("type", "-")
        if actual == "route_walk":
            plan = q["plan"]
            actual = (
                str(q["length"])
                if (
                    plan.goal == room.goal
                    and list(plan.points) == path.points
                    and "collect_count" not in q["intent"]
                )
                else "wrong target or route"
            )
            if actual == cap and not early:
                try:
                    reply = room.t.say("确定")
                except Unexpected:
                    reply = "unexpected key"
        if cap != "-":
            if glyph == "+":
                expected_looks.append(room.goal)
            for p in path.points[: int(cap)]:
                expected_looks.append(p)
                k = KEYS[p[0] - pos[0], p[1] - pos[1]]
                expected_keys.append("m" + k if glyph == "$" and p == room.goal else k)
                pos = p
            if glyph == "+" and pos == path.points[-1]:
                expected_looks.append(room.goal)
                action = "打开这扇门"
    ok = (
        actual == cap
        and not early
        and not g.pending
        and room.keys == expected_keys
        and room.looks == expected_looks
        and pos == (g.frame.x, g.frame.y)
        and doors.action(g) == action
    )
    return dict(
        ok=ok,
        actual=actual,
        ms=ms,
        early=early,
        route=path.points,
        keys=room.keys,
        looks=room.looks,
        calls=room.calls,
        reply=reply,
    )


def run(group, current, adviser, score):
    rows = []
    for c in cases(group):
        samples = {s: trial(c, s, current, adviser, score) for s in ("pet", "message")}
        rows.append(
            dict(
                glyph=c[0],
                expected=c[1],
                text=c[2],
                ok=all(s["ok"] for s in samples.values()),
                samples=samples,
            )
        )
    pos = [r for r in rows if r["expected"] != "-"]
    neg = [r for r in rows if r["expected"] == "-"]
    stats = dict(
        positive=len(pos),
        negative=len(neg),
        hits=sum(r["ok"] for r in pos),
        errors=sum(not r["ok"] for r in neg),
        early=sum(any(s["early"] for s in r["samples"].values()) for r in rows),
        scored=sum(bool(r["samples"]["pet"]["calls"]) for r in rows),
        ms=timing([s["ms"] for r in pos if r["ok"] for s in r["samples"].values()]),
    )
    return dict(stats=stats, rows=rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--group", choices=HASHES, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--baseline", action="store_true")
    p.add_argument("--current", action="store_true")
    a = p.parse_args()
    a.output.mkdir(parents=True)
    with client(True) as adviser:
        for current in (
            [False] if a.baseline else [True] if a.current else [False, True]
        ):
            for ai in [False, True]:
                mode = ("current" if current else "previous") + ("" if ai else "_off")
                result = run(
                    a.group, current, adviser if ai else None, guarded() if ai else None
                )
                print(mode, result["stats"], flush=True)
                (a.output / (mode + ".json")).write_text(
                    json.dumps(result, ensure_ascii=False, indent=2) + "\n"
                )


if __name__ == "__main__":
    main()
