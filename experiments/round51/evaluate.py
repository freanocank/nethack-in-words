"""Follow a pet-blocked route through two approvals in a simulated room."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from experiments.round42.opening import client
from experiments.round48.head import guarded
from experiments.round50.evaluate import Room, Unexpected, screen

HASHES = {"pet": "4bb33c9f2a769f887032bd090acf911fbde8643a70b311940750dbfd4a286413"}


class Blocked(Room):
    def __init__(self, glyph, scene, enabled=True, adviser=None, score=None):
        super().__init__(glyph, "pet", True, adviser, score)
        self.g.pet_wait = enabled
        self.outcome = scene

    def send(self, before, key):
        if key != ".":
            current = super().send(before, key)
            if self.outcome == "covered" and before.stats["turn"] == 1:
                self.t.tiles[12, 9] = "."
                self.t.tiles[self.goal] = "d"
                self.pets = [list(self.goal)]
                return screen((11, 9), turn=2, tiles=self.t.tiles, pets=self.pets)
            return current
        self.keys.append(key)
        if self.keys != ["."]:
            raise Unexpected
        self.pets = [[8, 8]]
        self.t.tiles[12, 9] = "."
        self.t.tiles[self.goal] = "." if self.outcome == "lost" else self.glyph
        self.t.tiles[8, 8] = "d"
        if self.outcome == "risk":
            self.t.tiles[23, 10] = "x"
        if self.outcome == "stays":
            self.t.tiles[self.goal] = "d"
            self.pets = [list(self.goal)]
        message = "You hear a noise." if self.outcome == "message" else ""
        return screen(
            (before.x, before.y),
            turn=before.stats["turn"] + 1,
            tiles=self.t.tiles,
            pets=self.pets,
            message=message,
        )


def trial(case, outcome, enabled, adviser, score):
    glyph, cap, text = case
    r = Blocked(glyph, outcome, enabled, adviser, score)
    g = r.g
    with patch("farlook.inspect_cell", r.inspect):
        r.interrupt()
        try:
            reply = r.t.say(text)
        except Unexpected:
            reply = "unexpected input"
        q = g.pending or {}
        result = dict(
            reply=reply,
            pending=q.get("type"),
            early=bool(r.keys or r.looks),
            calls=r.calls,
            keys=r.keys,
        )
        if cap == "-":
            ok = not q and not result["early"]
        else:
            ok = (
                not result["early"]
                and q.get("type") == "pet_wait"
                and q["intent"]["count"] == 1
                and q["intent"]["next_walk"]["limit"] == int(cap)
                and q["intent"]["next_walk"]["resume_at"] == r.goal
            )
            if ok:
                result["after"] = r.t.say("确定")
                ok = (
                    r.keys == ["."]
                    and not r.looks
                    and g.frame.stats["turn"] == 3
                    and (g.frame.x, g.frame.y) == (11, 9)
                )
                q = g.pending or {}
                if outcome == "clear":
                    ok = (
                        ok
                        and q.get("type") == "route_walk"
                        and q["plan"].goal == r.goal
                        and q["length"] == int(cap)
                        and "collect_count" not in q["intent"]
                    )
                    if ok:
                        result["end"] = r.t.say("确定")
                        ok = (
                            r.keys
                            == [".", "l"]
                            + (["ml" if glyph == "$" else "l"] if cap == "2" else [])
                            and not g.pending
                            and (g.frame.x, g.frame.y) == (11 + int(cap), 9)
                            and g.frame.stats["turn"] == 3 + int(cap)
                        )
                else:
                    ok = ok and not q and not g.stopped_walk
        return dict(result, ok=ok)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=HASHES, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=["previous", "current", "both"], default="both"
    )
    args = parser.parse_args()
    source = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASHES[args.group]
    cases = [s.split("\t") for s in source.read_text().splitlines()]
    args.output.mkdir(parents=True)
    with client(True) as adviser:
        for version in ["previous", "current"] if args.mode == "both" else [args.mode]:
            for ai in (False, True):
                score = guarded() if ai else None
                rows = []
                for c in cases:
                    samples = {
                        scene: trial(
                            c,
                            scene,
                            version == "current",
                            adviser if ai else None,
                            score,
                        )
                        for scene in ("clear", "risk", "lost")
                    }
                    rows.append(
                        dict(
                            text=c[-1],
                            expected=c[1],
                            ok=all(s["ok"] for s in samples.values()),
                            samples=samples,
                        )
                    )
                positives = [r for r in rows if r["expected"] != "-"]
                negatives = [r for r in rows if r["expected"] == "-"]
                stats = dict(
                    positive=len(positives),
                    hits=sum(r["ok"] for r in positives),
                    negative=len(negatives),
                    errors=sum(not r["ok"] for r in negatives),
                    early=sum(
                        any(s["early"] for s in r["samples"].values()) for r in rows
                    ),
                )
                mode = version + ("" if ai else "_off")
                print(mode, stats, flush=True)
                (args.output / (mode + ".json")).write_text(
                    json.dumps(
                        dict(stats=stats, rows=rows), ensure_ascii=False, indent=2
                    )
                    + "\n"
                )


if __name__ == "__main__":
    main()
