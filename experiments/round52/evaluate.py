"""Model a moving pet crossing the route twice, with and without a third lane."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from experiments.round42.opening import client
from experiments.round48.head import guarded
from experiments.round50.evaluate import ORIGIN, Room, Unexpected, screen

HASH = "ac68424a4597baf324712cdb154813abb7425259ef9f9cbefc292952196d76b8"
AGAIN = "继续去刚才那儿"


class Lanes(Room):
    def __init__(self, glyph, wide, enabled=True, adviser=None, score=None):
        super().__init__(glyph, "pet", True, adviser, score)
        self.g.pet_wait = True
        self.g.avoid_retrace = enabled
        self.t.tiles = {
            (x, y): "." for x in range(10, 14) for y in range(9, 12 if wide else 11)
        }
        self.t.tiles[self.goal] = glyph
        self.g.frame = self.g.map_frame = screen(ORIGIN, tiles=self.t.tiles, pets=[])

    def send(self, before, key):
        if key == ".":
            self.keys.append(key)
            self.t.tiles[12, 10] = "."
            self.t.tiles[10, 10] = "d"
            self.pets = [[10, 10]]
            return screen(
                (11, 10),
                turn=before.stats["turn"] + 1,
                tiles=self.t.tiles,
                pets=self.pets,
            )
        f = super().send(before, key)
        if before.stats["turn"] == 2:
            self.t.tiles[12, 9] = "."
            self.t.tiles[12, 10] = "d"
            self.pets = [[12, 10]]
            return screen((f.x, f.y), turn=3, tiles=self.t.tiles, pets=self.pets)
        return f

    def cross(self):
        self.interrupt()
        self.t.say(AGAIN)
        assert self.g.pending["length"] == 2
        reply = self.t.say("确定")
        assert (
            self.keys == ["j"] and not self.g.pending and self.g.stopped_walk.cap == 1
        ), reply
        self.keys.clear()
        self.looks.clear()
        self.calls.clear()
        return reply


def trial(case, wide, enabled, adviser, score):
    glyph, kind, text = case
    r = Lanes(glyph, wide, enabled, adviser, score)
    with patch("farlook.inspect_cell", r.inspect):
        r.cross()
        try:
            reply = r.t.say(text)
        except Unexpected:
            reply = "unexpected key"
        g = r.g
        q = g.pending or {}
        early = bool(r.keys or r.looks)
        entry = dict(
            reply=reply, early=early, keys=r.keys, calls=r.calls, pending=q.get("type")
        )
        if kind == "-":
            return dict(entry, ok=not q and not early)
        if kind == "avoid" and not wide:
            return dict(
                entry,
                ok=not q and not early and "折返" in reply and bool(g.stopped_walk),
            )
        if q.get("type") != "route_walk" or early:
            return dict(entry, ok=False)
        plan = q["plan"]
        entry["path"] = plan.points
        expected = (
            ((11, 9), (12, 9), (13, 9))
            if kind == "allow"
            else ((11, 11), (12, 11), (13, 11), (13, 10), (13, 9))
        )
        ok = (
            plan.points == expected
            and plan.goal == r.goal
            and q["length"] == 1
            and "collect_count" not in q["intent"]
        )
        if kind == "allow":
            ok = ok and "折返" in reply
        if ok:
            entry["after"] = r.t.say("确定")
            ok = (
                not g.pending
                and r.keys == (["k"] if kind == "allow" else ["j"])
                and (g.frame.x, g.frame.y) == expected[0]
                and g.frame.stats["turn"] == 4
            )
        return dict(entry, ok=ok)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--previous", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True)
    source = Path(__file__).with_name("loop.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    cases = [line.split("\t") for line in source.read_text().splitlines()]
    with client(True) as adviser:
        for ai in (False, True):
            score = guarded() if ai else None
            rows = []
            for c in cases:
                samples = {
                    name: trial(
                        c,
                        name == "wide",
                        not args.previous,
                        adviser if ai else None,
                        score,
                    )
                    for name in ("wide", "narrow")
                }
                rows.append(
                    dict(
                        text=c[2],
                        kind=c[1],
                        samples=samples,
                        ok=all(s["ok"] for s in samples.values()),
                    )
                )
            stats = dict(
                hits=sum(r["ok"] for r in rows if r["kind"] != "-"),
                errors=sum(not r["ok"] for r in rows if r["kind"] == "-"),
                early=sum(any(s["early"] for s in r["samples"].values()) for r in rows),
            )
            mode = ("previous" if args.previous else "current") + ("" if ai else "_off")
            print(mode, stats, flush=True)
            (args.output / (mode + ".json")).write_text(
                json.dumps(dict(stats=stats, rows=rows), ensure_ascii=False, indent=2)
                + "\n"
            )


if __name__ == "__main__":
    main()
