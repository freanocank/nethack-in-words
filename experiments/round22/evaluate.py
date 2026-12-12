"""Compare complete two- and three-turn meal selections on scripted terminal frames."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import actions
import inventory
from adventure import Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round15.head import load_light as step
from experiments.round16.test_pile import page
from experiments.round17.head import load_light as edit
from experiments.round18.test_reuse import Session
from experiments.round19.slots import load_light as role
from experiments.round20.test_meal import ESC, frame
from experiments.round20.test_meal import inventory as menu
from experiments.round21.head import load_light as meal
from study import Clock

HERE = Path(__file__).resolve().parent
HASHES = {
    "pantry": "a7d499e200674d849b17ec649a0d73fc3d68deb64c6e07aeec2bb8264b0c9f7f",
    "supper": "22414d1d331d191157937045f8594a13c07e10f8bfbef704c2b89c07c429a7c2",
    "order": "1c14634b7820ecd08139502bf02084dd167f3e71ed8c53ee0fa65b227e662bbd",
    "blind": "82ababb785272780ae3aed4ce8a61de8379f245353ca5a65493ca9b5be6731ac",
}
SIZES = dict.fromkeys(HASHES, 120)
MODES = ("round21", "offline", "current")


def suites():
    groups = {}
    seen = set()
    for name, value in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != value:
            raise ValueError(f"Modified {name}")
        rows = []
        for i, row in enumerate(json.loads(path.read_bytes())):
            state, text, label = row["state"], row["text"], row["index"]
            if (
                state not in ("list", "pending", "empty")
                or type(label) is not int
                or not 0 <= label <= 4
                or not text.isprintable()
                or not text.strip()
                or (state, key(text)) in seen
            ):
                raise ValueError((name, i))
            rows.append(dict(index=i, state=state, text=text, target=label))
            seen.add((state, key(text)))
        if len(rows) != SIZES[name] or sum(bool(r["target"]) for r in rows) != 60:
            raise ValueError(name)
        groups[name] = rows
    return groups


class Meter(Clock):
    def __init__(self, *args):
        super().__init__(*args)
        self.calls = 0

    def measure(self, stage, fn, *args):
        if stage == "model_ms":
            self.calls += 1
        return super().measure(stage, fn, *args)


class Attempt(Exception):
    """Stop before sending anything except a read-only inventory request."""


def measure(rows, mode, adviser, repeat, name):
    screen = frame()
    bag = menu("e", 4)
    start = 1
    if name == "supper":
        start = 2
        bag = page(
            "Comestibles",
            "f - 4 uncursed food rations",
            "g - 6 uncursed apples",
            "h - 7 uncursed oranges",
            "i - 3 uncursed fortune cookies",
        )
    if name == "pantry":
        bag = page(
            "Comestibles",
            "b - 3 uncursed carrots",
            "c - 2 uncursed bananas",
            "q - 4 uncursed food rations",
            "a - 3 uncursed pears",
        )
    if name == "order":
        start = 2
        bag = page(
            "Comestibles",
            "u - 2 uncursed fortune cookies",
            "x - 5 uncursed oranges",
            "v - 4 uncursed food rations",
            "r - 5 uncursed apples",
        )
    items = inventory.parse_inventory(bag.view)
    heads = (None,) * 4 if mode == "offline" else (step(), edit(), role(), meal())

    def run(row):
        script = Session()
        game = script.game
        game.route_steps = game.glances = game.locates = game.portions = (
            game.reserves
        ) = game.review_context = game.revisions = True
        game.ground_roles = game.meal_review = True
        game.meal_list = mode != "round21"
        game.adviser = None if mode == "offline" else adviser
        (
            game.step_filter,
            game.ground_edit_filter,
            game.ground_slot_filter,
            game.meal_filter,
        ) = heads
        game.fast_meals = bool(game.meal_filter)
        game.items = [i.copy() for i in items]
        game.frame = game.map_frame = screen
        keys = []

        def send(before, ch):
            keys.append(ch)
            if ch == "i" and before == screen:
                return bag
            if ch == ESC and before == bag:
                return screen
            raise Attempt

        game.tty.send = send
        if row["state"] != "empty":
            script.say("看看能吃什么")
            if keys != ["i", ESC] or game.pending:
                raise AssertionError("No listing")
            if row["state"] == "pending":
                script.say("吃" + items[start]["name"].removeprefix("未诅咒 "))
                if (
                    not game.pending
                    or game.pending["intent"].get("expected") != items[start]
                ):
                    raise AssertionError("Missing starting proposal")
        keys.clear()
        other = False
        t = perf_counter()
        try:
            script.say(row["text"])
        except Attempt:
            other = True
        ms = 1000 * (perf_counter() - t)
        if "error" in game.intent:
            raise AssertionError((row["index"], game.intent))
        pending = game.pending or {}
        intent = pending.get("intent", {})
        actual = 0
        if pending.get("type") == "confirm" and intent.get("op") == "eat":
            actual = items.index(intent["expected"]) + 1
            if intent.get("count", 1) != 1:
                raise AssertionError("Wrong quantity")
        return dict(
            **row,
            actual=actual,
            keys=keys,
            attempt=other,
            source=game.source,
            prediction=actions.normalize(game.intent),
            calls=game.clock.calls,
            pending=pending.get("type"),
        ), ms

    data, times = [], []
    for row in rows[:3]:
        run(row)
    for r in range(repeat):
        for i, row in enumerate(rows):
            entry, ms = run(row)
            if not r:
                data.append(entry)
            elif data[i] != entry:
                raise AssertionError(i)
            times.append(ms)

    def counts(group):
        return dict(
            positive=sum(bool(a["target"]) for a in group),
            negative=sum(not a["target"] for a in group),
            hits=sum(bool(a["target"]) and a["target"] == a["actual"] for a in group),
            wrong=sum(
                bool(a["actual"] and a["target"]) and a["actual"] != a["target"]
                for a in group
            ),
            false_accept=sum(bool(a["actual"]) and not a["target"] for a in group),
            keys=sum(len(a["keys"]) for a in group),
            silent_hits=sum(
                bool(a["target"]) and a["target"] == a["actual"] and not a["keys"]
                for a in group
            ),
            attempted=sum(a["attempt"] for a in group),
            calls=sum(a["calls"] for a in group),
        )

    return dict(
        rows=data,
        stats=dict(
            **counts(data),
            by_state={
                s: counts([a for a in data if a["state"] == s])
                for s in ("empty", "list", "pending")
            },
            ms=timing(times),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", Meter):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n)
                    for n, rows in groups.items()
                }
                for n, r in report.items():
                    print(
                        mode,
                        n,
                        {k: v for k, v in r["stats"].items() if k != "by_state"},
                        flush=True,
                    )
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
