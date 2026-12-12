"""Compare direct one-item meal proposals on fixed inventories, without any TTY."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import actions
import inventory
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.evaluate import Meter
from experiments.round16.evaluate import client
from experiments.round17.head import load_light as edit_head
from experiments.round19.slots import load_light as role_head

HERE = Path(__file__).resolve().parent
MODES = ("round19", "offline", "mini14")
HASHES = {
    "monk": "6e24f056683120be8fa420d09c5cbfe5f583c8e07de09e6961985a7a2cfa240d",
    "stress": "57b0083a9debda71ded67132d335de3de854bef67aab6610fed8957aa5bf23c2",
    "last": "e661fc2dc4935ded99485d5a2ea52426288130b19d915da789954e636babfd65",
    "produce": "9be337eaffda057619499842e43d4329ccd7ae049502e4eb6c8132bcd3c81b93",
    "food": "3ebd4856f9b4c4921faccfe33a115ec44a0711998a5169bcced55f9986aaadee",
}
SIZES = {"monk": 120, "stress": 120, "last": 120, "food": 100, "produce": 120}
PACKS = {
    "monk": "e - 4 uncursed food rations\nf - 5 uncursed apples\ng - 5 uncursed oranges\nh - 2 uncursed fortune cookies",
    "stress": "d - 2 uncursed food rations",
    "last": "d - an apple\ne - 3 uncursed oranges\nf - 2 uncursed fortune cookies\ng - 3 uncursed food rations",
    "produce": "d - 3 uncursed carrots\ne - 2 uncursed oranges\nf - an apple",
    "food": "d - 2 uncursed food rations\ne - an apple",
}


def suites():
    seen = set()
    result = {}
    for name, sha in HASHES.items():
        f = HERE / f"{name}.json"
        if digest(f) != sha:
            raise ValueError(name)
        rows = []
        pack = items(name)
        for index, (text, target) in enumerate(json.loads(f.read_bytes())):
            if (
                not text.isprintable()
                or not text.strip()
                or key(text) in seen
                or target is not None
                and len(inventory.candidates(pack, "eat", target)) != 1
            ):
                raise ValueError((name, index))
            seen.add(key(text))
            rows.append(dict(index=index, text=text, target=target))
        if len(rows) != SIZES[name] or sum(r["target"] is not None for r in rows) != (
            0 if name == "stress" else len(rows) // 2
        ):
            raise ValueError(name)
        result[name] = rows
    return result


def items(name):
    return inventory.parse_inventory("Comestibles\n" + PACKS[name] + "\n(end)")


def measure(
    mode,
    adviser,
    name,
    rows,
    repeats,
    *,
    pack=None,
    scorer=None,
    check_spans=False,
    fast=False,
    words=False,
):
    game = client(adviser, {}, "offline" if mode == "offline" else "rules")
    game.ground_followups = game.reuse_floor = game.ground_roles = True
    game.meal_review = mode != "round19"
    if mode != "offline":
        game.ground_edit_filter = edit_head()
        game.ground_slot_filter = role_head()
    game.items = items(name) if pack is None else pack
    game.meal_filter = scorer
    game.check_meal_spans = check_spans
    game.fast_meals = fast
    game.meal_words = words
    game.refresh = lambda: True
    game.execute = Adventure.execute.__get__(game)

    def run(row):
        game.clock = clock = Meter()
        game.focus = game.pending = None
        game.source = "中文"
        start = perf_counter()
        intent, source = game.understand(row["text"], clock)
        ms = 1000 * (perf_counter() - start)
        if "error" in intent or game.steps or game.pending:
            raise AssertionError((name, row["index"]))
        actual = None
        if intent["op"] == "eat":
            game.interpret(row["text"], dict(intent=intent, source=source))
            if game.pending and game.pending["type"] == "confirm":
                item = game.pending["intent"]["expected"]
                actual = item["name"].removeprefix("未诅咒 ")
        entry = dict(
            **row,
            actual=actual,
            prediction=actions.normalize(intent),
            source=source,
            calls=clock.calls,
            pending=game.pending["type"] if game.pending else None,
        )
        if scorer or words:
            entry["selected"] = bool(intent.get("meal_model") or intent.get("meal_words"))
        return entry, ms, clock.ms["model_ms"]

    data, times, positive, model = [], [], [], []
    for row in rows[:4]:
        run(row)
    for r in range(repeats):
        for i, row in enumerate(rows):
            entry, ms, cost = run(row)
            if not r:
                data.append(entry)
            elif data[i] != entry:
                raise AssertionError((name, i))
            times.append(ms)
            if row["target"]:
                positive.append(ms)
            if entry["calls"]:
                model.append(cost)
    hits = [a for a in data if a["target"] and a["actual"] == a["target"]]
    false = [a["index"] for a in data if a["actual"] and not a["target"]]
    wrong = [
        a["index"]
        for a in data
        if a["actual"] and a["target"] and a["actual"] != a["target"]
    ]
    return dict(
        rows=data,
        stats=dict(
            hits=len(hits),
            false_accept=len(false),
            wrong=len(wrong),
            false_indices=false,
            wrong_indices=wrong,
            calls=sum(a["calls"] for a in data),
            ms=timing(times),
            model_ms=timing(model),
            positive_ms=timing(positive),
        ),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("repeats must be positive")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        for mode in MODES:
            report = {
                name: measure(mode, adviser, name, rows, args.repeats)
                for name, rows in tests.items()
            }
            for name, d in report.items():
                print(mode, name, d["stats"], flush=True)
            (args.output / f"{mode}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
