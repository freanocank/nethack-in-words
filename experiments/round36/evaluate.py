"""Measure only edits to a live walk proposal. Verify subsequent user confirmation."""

import argparse
import json
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import farlook
from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round17 import head
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round32.history import samples
from experiments.round33 import evaluate as old
from experiments.round35.evaluate import preview, scene
from experiments.round36.transfer import classify

HERE = Path(__file__).resolve().parent
HASHES = {
    "assessment": "8d56c53d065d8789080aaa5e413afc7e1c1f0a0a913427d177c90d2e1ee855d6",
    "shorten": "023114c1bcb7078d8ab79ac52bd353bf79ac24bb420e83aa2feee4103e4cfe34",
    "stretch": "edb67928518b1ccf064564b5104c20733efc49df5ed13edc2906606e3426b106",
    "revise": "f784ed332a781e326c4b5e3b8178e66950a84337daeb19ae6303c7e40f0b2ea3",
}
SIZES = {"assessment": 24, "shorten": 32, "revise": 48, "stretch": 40}
MODES = (
    "previous",
    "previous_off",
    "current",
    "current_off",
    "raw",
    "mapped",
    "mini",
    "hybrid",
)


def suites():
    seen = set(map(key, samples()))
    for i in range(32, 36):
        for path in (HERE.parent / f"round{i}").glob("*.tsv"):
            seen.update(key(t.split("\t")[-1]) for t in path.read_text().splitlines())
    for split in ("train", "dev"):
        seen.update(
            key(json.loads(line)["text"])
            for line in (head.OUT / f"{split}.jsonl").read_text().splitlines()
        )
    groups = {}
    for name, sha in HASHES.items():
        path = HERE / (name + ".tsv")
        if digest(path) != sha:
            raise ValueError(path)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            initial, goal, text = line.split("\t")
            if not key(text):
                raise ValueError(text)
            if key(text) in seen:
                raise ValueError(f"Old utterance {text}")
            seen.add(key(text))
            if not (1 <= int(initial) <= 4 and 0 <= int(goal) <= 4):
                raise ValueError(text)
            rows.append(
                dict(
                    index=i,
                    text=text,
                    initial=int(initial),
                    target=goal if int(goal) else "none",
                )
            )
        if len(rows) != SIZES[name] or 2 * sum(
            r["target"] == "none" for r in rows
        ) != len(rows):
            raise ValueError(name)
        groups[name] = rows
    return groups


def trial(row, mode, adviser, interrupted, models):
    up = bool(row["index"] % 2)
    t = preview(up)
    g = t.game
    g.walk_edits = not mode.startswith("previous")
    stair = "上" if up else "下"
    t.say(f"沿路线走到{stair}楼梯，最多{row['initial']}步，有怪就停")
    if not g.pending or g.pending["length"] != row["initial"]:
        raise AssertionError("No initial proposal")
    original = g.walk_plan
    g.adviser = None if mode.endswith("_off") else adviser
    keys = []
    looks = []

    def read(game, x, y):
        looks.append([x, y])
        glyph = game.frame.cell(x, y)
        detail = {
            ".": "floor of a room",
            ">": "staircase down",
            "<": "staircase up",
        }.get(glyph, "unknown")
        return farlook.Glance(True, glyph, detail)

    def send(before, ch):
        keys.append(ch)
        if ch != "l" or len(keys) > 4:
            raise old.Attempt
        return scene(len(keys), up, interrupted and len(keys) >= 2)

    def say(text):
        try:
            t.say(text)
        except old.Attempt:
            pass

    g.tty.send = send
    model = models.get(mode)

    def decide(text):
        return classify(text, model, g.clock, mode)

    with (
        patch("farlook.inspect_cell", read),
        patch("walk_edits.parse", decide) if model else nullcontext(),
    ):
        start = perf_counter()
        say(row["text"])
        elapsed = (perf_counter() - start) * 1000
        calls = g.clock.calls
        pending = g.pending or {}
        plan = pending.get("intent", {})
        actual = "none"
        if pending.get("type") == "route_walk":
            actual = str(plan["limit"])
            if (
                plan["stairs"] != stair
                or pending["plan"] != original
                or pending["length"] != plan["limit"]
                or g.walk_plan != original
                or g.path_info != original.display()
            ):
                actual = "changed"
        elif pending:
            actual = pending["type"]
        early = bool(keys or looks)
        if (
            pending
            and not early
            and pending.get("type") in ("route_walk", "route_step")
        ):
            say("确定")
    n = (
        0
        if row["target"] == "none"
        else min(2 if interrupted else 4, int(row["target"]))
    )
    ok = (
        not early
        and row["target"] == actual
        and not g.pending
        and keys == ["l"] * n
        and looks == [[8 + i, 4] for i in range(n)]
        and (g.frame.x, g.frame.y) == (7 + n, 4)
    )
    return dict(
        actual=actual, early=early, calls=calls, keys=keys, looks=looks, correct=ok
    ), elapsed


def run(row, mode, adviser, *, models):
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
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        light = head.load_light()
        mini = head.load(load_model(LEGACY, BASE).requires_grad_(False).eval())
        models = dict(raw=light, mapped=light, mini=mini, hybrid=light)
        with (
            patch("adventure.Clock", Meter),
            patch.object(old, "run", partial(run, models=models)),
        ):
            for mode in MODES:
                data = {
                    k: old.measure(v, mode, adviser, args.repeats)
                    for k, v in tests.items()
                }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {k: r["stats"] for k, r in data.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
