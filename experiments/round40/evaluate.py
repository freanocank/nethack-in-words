"""Measure a full request, walk, separate pickup review, and gold delta."""

import argparse
import json
import re
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import collect_gold
import farlook
from adventure import Adviser
from experiments.round16.test_pile import bag
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round33 import evaluate as timing
from experiments.round35 import evaluate as walk
from experiments.round39.evaluate import start
from experiments.round40.train import DEV, TRAIN
from nhtty import DIRECTIONS, OFFSET, Frame

HERE = Path(__file__).resolve().parent
HASHES = {
    "client": "7c2fd593e1e3d106c46a087bcc201f0026f7fb041bfc2976f48859f8f8d556e4",
    "stress": "dce76dffcfb2a18142e621f028bee623aecd59e8e74588b8b89076796d9a2e85",
    "holdout": "f96c4d540021fefbe1f1b16221d5fe9d419ae122cd79137b2be6868ea999c6c5",
    "field": "995f7d7e52b77d75c688cc7af661ba33b30b4f38cfaf5b62900ad9b83a20c71f",
    "collect": "d3a188fb407d3392b59b323a108cdd63b6bbb2bd9b9a9e32d46071d515a2f837",
}
SIZES = {"client": 24, "stress": 32, "collect": 48, "field": 40, "holdout": 40}
MODES = (
    "previous",
    "previous_off",
    "current",
    "current_off",
    "loose",
    "char",
    "light",
    "mini",
    "new_char",
    "new_cues",
    "new_mini",
    "safe_char",
    "safe_cues",
    "safe_mini",
    "safe_loose",
    "words",
    "words_off",
    "live",
    "live_off",
)
VECTORS = dict(L="w", R="e", U="n", S="s", A="nw", B="ne", C="sw", D="se")
DELTAS = {DIRECTIONS[name]: delta for name, delta in OFFSET.items()}


def point(label, n=3):
    dx, dy = OFFSET[VECTORS[label]]
    return (10 + n * dx, 9 + n * dy)


def suites():
    seen = set(map(key, walk.samples()))
    for i in range(32, 40):
        for path in (HERE.parent / f"round{i}").glob("*.tsv"):
            seen.update(
                key(line.split("\t")[-1]) for line in path.read_text().splitlines()
            )
    groups = {}
    for group, digest in HASHES.items():
        path = HERE / (group + ".tsv")
        if walk.digest(path) != digest:
            raise ValueError(path)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            layout, target, text = line.split("\t")
            if key(text) in seen or not key(text) or set(layout) - set(VECTORS) - {"-"}:
                raise ValueError(line)
            seen.add(key(text))
            if target != "none":
                label, limit = target.split(":")
                if label not in layout or limit not in ("1", "2", "3", "all"):
                    raise ValueError(line)
            rows.append(dict(index=i, text=text, target=target, layout=layout))
        if len(rows) != SIZES[group] or 2 * sum(
            r["target"] == "none" for r in rows
        ) != len(rows):
            raise ValueError(group)
        groups[group] = rows
    return groups


STRICT = collect_gold.parse


# These cues were selected after the second set. Do not accept arbitrary
# prefaces that could encode a denial, quote, condition or a prior action.
PREFACE = re.compile(
    r"不|没|别|勿|莫|甭|无|并非|无需|说|问|叫|让|听|告诉|话|刚|曾|前|过去|已经|原本|昨日|昨天|上次|早|他|她|人|朋友"
    r"|好像|大概|可能|也许|似乎|或许|看起来|可以|怕|会|若|如|假|要是|等|再|待|稍|以后|明天|下次|晚|例|引用|翻译|记|建议|能|谁|哪|怎么|该|是否|吗|呢|难道"
)


LEADS = sorted(set((TRAIN[0] + " " + DEV[0]).split()) - {"让我来", "顺手"})
KNOWN = re.compile("(?:" + "|".join(LEADS) + ")[,，]?")


def extended(text, model, guarded=False):
    """Offline only. Test transfer to requests containing an unfamiliar preface."""
    proposal = STRICT(text)
    if not proposal or proposal["op"] == "route_walk":
        return proposal
    m = re.fullmatch(
        r"([^上下左右去走零一二三四五六七八九十两0-9]{1,8}?)(去.+|过去.+|走到.+)", text
    )
    if not m:
        return proposal
    if guarded and (PREFACE.search(m[1]) or not re.fullmatch(r"[一-鿿，,]+", m[1])):
        return proposal
    relaxed = STRICT(m[2])
    if not relaxed or relaxed["op"] != "route_walk":
        return proposal
    if model and model(text) < model.threshold:
        return proposal
    return relaxed


def trial(row, mode, adviser, interrupted, models):
    t = start(row["layout"])
    g = t.game
    g.collect_gold = not mode.startswith("previous")
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []
    looks = []
    moved = 0
    picked = 0
    scored = 0

    def parse(text):
        def score(s):
            nonlocal scored
            scored += 1
            return models[mode](s)

        if mode.startswith("words"):
            proposal = STRICT(text)
            if proposal and proposal["op"] != "route_walk":
                if match := KNOWN.match(text):
                    relaxed = STRICT(text[match.end() :])
                    if relaxed and relaxed["op"] == "route_walk":
                        return relaxed
            return proposal
        if mode in models:
            score.threshold = models[mode].threshold
            return extended(text, score, mode.startswith("safe_"))
        if mode in ("loose", "safe_loose"):
            return extended(text, None, mode == "safe_loose")
        return STRICT(text)

    def read(game, x, y):
        looks.append([x, y])
        glyph = game.frame.cell(x, y)
        return farlook.Glance(
            True,
            glyph,
            {"$": "4 gold pieces", ".": "floor of a room"}.get(glyph, "unknown"),
        )

    def send(before, ch):
        nonlocal moved, picked
        keys.append(ch)
        if len(keys) > 12:
            raise timing.Attempt
        x, y = g.frame.x, g.frame.y
        msg = ""
        if ch == ":":
            msg = (
                "You see here 4 gold pieces."
                if moved == 3
                else "You see no objects here."
            )
        elif ch == "i":
            return bag(2)
        elif ch == "\x1b":
            x, y = g.map_frame.x, g.map_frame.y
        elif ch in (",", "1,", "2,", "3,"):
            picked = int(ch[:-1] or "4")
        elif ch[-1] in DELTAS:
            dx, dy = DELTAS[ch[-1]]
            x += dx
            y += dy
            moved += 1
            if interrupted:
                t.tiles[29, 12] = "x"
        else:
            raise timing.Attempt
        board = walk.screen(
            (x, y), turn=1 + moved + bool(picked), tiles=t.tiles, pets=[], message=msg
        )
        g.map_frame = Frame(
            board.view.replace("$:50", f"$:{50 + picked}"), x, y, pets=[]
        )
        return g.map_frame

    def say(text):
        try:
            return t.say(text)
        except timing.Attempt:
            return ""

    g.tty.send = send
    # The live modes take the complete application path with no parser patches.
    override = (
        nullcontext()
        if mode.startswith("live")
        else patch(
            "collect_gold.recognize",
            lambda text, clock, _: clock.measure("parse_ms", parse, text),
        )
    )
    with patch("farlook.inspect_cell", read), override:
        begin = perf_counter()
        say(row["text"])
        ms = (perf_counter() - begin) * 1000
        calls = g.clock.calls + scored
        early = bool(keys or looks)
        pending = g.pending or {}
        actual = pending.get("type", "none")
        if actual == "route_walk":
            dest = next((c for c in VECTORS if point(c) == pending["plan"].goal), "?")
            count = pending["intent"].get("collect_count", "walk")
            actual = f"{dest}:{count or 'all'}"
            if not early:
                say("确定")
        review = g.pending or {}
        reserved = (
            review.get("count")
            if review.get("type") == "ground_pickup"
            and review["intent"].get("after_walk")
            else None
        )
        early = early or any("," in k for k in keys)
        reply = say("确认拾取") if reserved and not early else ""

    expected = []
    positions = []
    end = (10, 9)
    amount = 0
    if row["target"] != "none":
        label, n = row["target"].split(":")
        for i in range(1, 2 if interrupted else 4):
            end = point(label, i)
            positions.append(list(end))
            expected.append(("m" if i == 3 else "") + DIRECTIONS[VECTORS[label]])
        if not interrupted:
            amount = int(n) if n != "all" else 4
            expected.extend(
                [":", "i", "\x1b", ":", "," if n == "all" else n + ",", "i", "\x1b"]
            )
    ok = (
        not early
        and actual == row["target"]
        and not g.pending
        and keys == expected
        and looks == positions
        and (g.frame.x, g.frame.y) == end
        and (reserved or 0) == amount
        and g.frame.stats.get("gold") == 50 + amount
        and (not amount or f"已捡起金币 × {amount}" in reply)
    )
    return dict(
        actual=actual,
        early=early,
        calls=calls,
        keys=keys,
        looks=looks,
        offered=reserved,
        correct=ok,
    ), ms


def run(row, mode, adviser, models):
    clear, ms = trial(row, mode, adviser, False, models)
    stop, _ = trial(row, mode, adviser, True, models)
    return dict(
        **row,
        clear=clear,
        stop=stop,
        early=clear["early"] or stop["early"],
        calls=clear["calls"] + stop["calls"],
        correct=clear["correct"] and stop["correct"],
    ), ms


def main():
    from experiments.round16.evaluate import BASE, LEGACY, heads, load_model
    from experiments.round40.train import HEAD, OUT

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument(
        "--client-only",
        action="store_true",
        help="Replay the two deployed modes without loading the experimental baselines",
    )
    args = p.parse_args()
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14", collect_gold=True)
    try:
        adviser.loader.result()
        if not adviser.has_fetch():
            raise RuntimeError("Local fetch weights required")
        models = {}
        if not args.client_only:
            models = heads()
            models.update(
                new_char=HEAD.load_light(OUT / "char.json"),
                new_cues=HEAD.load_light(OUT / "char_cues.json"),
                new_mini=HEAD.load(
                    load_model(LEGACY, BASE).requires_grad_(False).eval()
                ),
            )
            models.update(
                {"safe_" + k: models["new_" + k] for k in ("char", "cues", "mini")}
            )
        with (
            patch("adventure.Clock", Meter),
            patch.object(timing, "run", lambda *args: run(*args, models)),
        ):
            for mode in ("live", "live_off") if args.client_only else MODES:
                data = {
                    k: timing.measure(v, mode, adviser, args.repeats)
                    for k, v in tests.items()
                }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {k: g["stats"] for k, g in data.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
