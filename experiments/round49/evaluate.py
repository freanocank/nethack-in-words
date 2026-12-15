"""Compare destination binding, per-square inspections and actual move keys."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import farlook
from experiments.round3.compare import timing
from experiments.round15.test_guard import screen
from experiments.round39.evaluate import DELTAS, VECTORS, point, start
from experiments.round42.opening import client
from experiments.round48.head import SECOND, guarded
from nhtty import DIRECTIONS

HERE = Path(__file__).resolve().parent
HASHES = {
    "fresh": "57b1e8729f5e81416a3c29a799d5d7a0646d044a8f19690199704223af15f43a",
    "field": "845f47eeb5f3a9a0eec19dcfefbc93728bcf5c357919abbad997b2be9d48ea6d",
    "transfer": "234b92bd317f30f7211ac9df1fcc0fd8f95b8fb7e4275e001730b4b5bc3dd095",
}
TILES = {"L": "$", "R": "$", "U": "<", "S": ">"}
DESCRIPTIONS = {
    ".": "floor of a room",
    "$": "5 gold pieces",
    "<": "staircase up",
    ">": "staircase down",
}
ORIGIN = (10, 9)


def prompts(name):
    path = HERE / (name + ".tsv")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[name]:
        raise ValueError(path)
    cases = [s.split("\t") for s in path.read_text().splitlines()]
    seen = {
        s.split("\t")[-1]
        for p in HERE.glob("*.tsv")
        if p != path
        for s in p.read_text().splitlines()
    }
    for target, text in cases:
        if text in seen:
            raise ValueError(text)
        seen.add(text)
    return cases


def room():
    t = start("-")
    t.tiles.update({point(c): glyph for c, glyph in TILES.items()})
    g = t.game
    g.door_walk = g.gold_choice = g.collect_gold = g.ground_pickups = True
    g.frame = g.map_frame = screen(ORIGIN, tiles=t.tiles, pets=[])
    return t


def slots(text):
    return 1.0


slots.threshold = 1.0


def rules(text):
    return float(not any(SECOND.cues(text)[3:-1]))


rules.threshold = 1.0


class Unexpected(Exception):
    pass


def trial(target, text, scene, mode, adviser, score):
    t = room()
    g = t.game
    g.adviser = adviser
    g.spoken_targets = mode not in ("previous", "previous_off")
    calls = []
    if score:

        def probe(s):
            value = score(s)
            calls.append([s, round(value, 6)])
            return value

        probe.threshold = score.threshold
        g.approach_filter = probe
    keys, looks = [], []

    def look(game, x, y):
        looks.append((x, y))
        glyph = game.frame.cell(x, y)
        detail = DESCRIPTIONS.get(glyph, "unknown")
        if scene == "mismatch" and glyph != ".":
            detail = "a mimic"
        return farlook.Glance(True, glyph, detail)

    def send(before, key):
        keys.append(key)
        if key[-1] not in DELTAS or len(keys) > 3:
            raise Unexpected
        dx, dy = DELTAS[key[-1]]
        if scene == "stop":
            t.tiles[28, 13] = "x"
        return screen(
            (before.x + dx, before.y + dy), turn=1 + len(keys), tiles=t.tiles, pets=[]
        )

    g.tty.send = send
    with patch("farlook.inspect_cell", look):
        then = perf_counter()
        try:
            reply = t.say(text)
        except Unexpected:
            reply = "unexpected key"
        ms = round((perf_counter() - then) * 1000, 4)
        early = bool(keys or looks)
        q = g.pending or {}
        actual = q.get("type", "-")
        if actual == "route_walk":
            p = q["plan"]
            label = next((c for c in TILES if point(c) == p.goal), "?")
            actual = f"{'D' if label == 'S' else label}:{q['intent']['limit']}"
            if "collect_count" in q["intent"] or p.adjacent:
                actual = "wrong action"
            if actual == target and not early:
                try:
                    reply = t.say("确定")
                except Unexpected:
                    reply = "unexpected key"
    expected_keys, expected_looks = [], []
    dest = ORIGIN
    if target != "-":
        c, limit = target.split(":")
        if c == "D":
            c = "S"
        for i in range(1, min(1 if scene == "stop" else 3, int(limit)) + 1):
            expected_looks.append(point(c, i))
            if scene == "mismatch" and i == 3:
                break
            dest = point(c, i)
            prefix = "m" if i == 3 and TILES[c] == "$" else ""
            expected_keys.append(prefix + DIRECTIONS[VECTORS[c]])
    ok = (
        not early
        and actual == target
        and not g.pending
        and keys == expected_keys
        and looks == expected_looks
        and (g.frame.x, g.frame.y) == dest
    )
    return dict(
        ok=ok,
        actual=actual,
        early=early,
        keys=keys,
        looks=looks,
        ms=ms,
        calls=calls,
        reply=reply,
    )


def run(cases, mode, adviser, score, seen):
    rows = []
    for target, text in cases:
        scenes = {
            s: trial(target, text, s, mode, adviser, score)
            for s in (["clear"] if target == "-" else ["clear", "stop", "mismatch"])
        }
        clear = scenes["clear"]
        overlap = any(s in seen for s, _ in clear["calls"])
        rows.append(
            dict(
                target=target,
                text=text,
                ok=all(x["ok"] for x in scenes.values()),
                scenes=scenes,
                overlap=overlap,
            )
        )
    pos = [r for r in rows if r["target"] != "-"]
    neg = [r for r in rows if r["target"] == "-"]
    stats = dict(
        hits=sum(r["ok"] for r in pos),
        stairs=sum(r["ok"] and r["target"][0] in "UD" for r in pos),
        positive=len(pos),
        negative=len(neg),
        errors=sum(not r["ok"] for r in neg),
        wrong=sum(
            r["scenes"]["clear"]["actual"] not in ("-", r["target"]) for r in pos
        ),
        early=sum(r["scenes"]["clear"]["early"] for r in rows),
        overlap=sum(r["overlap"] for r in rows),
        scored=sum(bool(r["scenes"]["clear"]["calls"]) for r in rows),
        ms=timing([r["scenes"]["clear"]["ms"] for r in pos if r["ok"]]),
    )
    return dict(stats=stats, rows=rows)


def main():
    from experiments.round48.contrast import pairs

    p = argparse.ArgumentParser()
    p.add_argument("--group", choices=HASHES, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--baseline", action="store_true")
    p.add_argument("--current", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True)
    cases = prompts(args.group)
    seen = {r["text"] for split in pairs() for r in split}
    with client(True) as adviser:
        before = {"previous_off": None, "previous": guarded()}
        after = {
            "current_off": None,
            "slots": slots,
            "rules": rules,
            "current": guarded(),
        }
        for mode, score in (
            before if args.baseline else after if args.current else before | after
        ).items():
            d = run(
                cases, mode, None if mode.endswith("_off") else adviser, score, seen
            )
            print(mode, d["stats"], flush=True)
            (args.output / (mode + ".json")).write_text(
                json.dumps(d, ensure_ascii=False, indent=2) + "\n"
            )


if __name__ == "__main__":
    main()
