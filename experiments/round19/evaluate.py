"""Frozen ordinal and amount roles on a pending proposal, without a TTY."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import actions
import ground_pickup as pile
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round11.evaluate import Meter
from experiments.round16.evaluate import client
from experiments.round17 import evaluate as prior
from experiments.round19 import slots

HERE = Path(__file__).resolve().parent
SCENES = {
    "final": (4, ("10 uncursed apples", "a key")),
    "pressure": (5, ("9 uncursed apples", "an oil lamp")),
    "carrot": (2, ("6 uncursed carrots", "an oil lamp")),
    "field": (3, ("7 uncursed food rations", "an empty uncursed sack")),
    "extra": (5, ("9 uncursed apples", "an oil lamp")),
}
HASHES = {
    "final": "aa687758c884a241d5968d03a921fe5e9c0298004a5ca993622386044ae48237",
    "pressure": "bf9441f19fae552233055bd037f84c958070f989b91b71000967760ba61f4581",
    "carrot": "4d2b0df7199ee9a76ddc765aef1f03d844e5e8c840c653dfbc56aff16d246fdb",
    "field": "40a8ec57f436175b26ffdbc2b69c6d6f5331aef4519dd91c67e0a533558f583c",
    "extra": "f8ec84c423910d8ffef13e455895d9f1676e831fe6b0f2e4328dd564042e110b",
}
SIZES = {"final": 120, "pressure": 120, "carrot": 100, "field": 120, "extra": 120}
MODES = ("round18", "offline", "rules", "char", "light", "mini")


def suites():
    known = {key(row["text"]) for suite in prior.suites().values() for row in suite}
    for folder in (slots.OUT, prior.head.OUT):
        for split in ("train", "dev"):
            known.update(
                key(json.loads(r)["text"])
                for r in (folder / f"{split}.jsonl").read_text().splitlines()
            )
    result = {}
    for name, sha in HASHES.items():
        f = HERE / f"{name}.json"
        if digest(f) != sha:
            raise ValueError(name)
        rows = []
        total = pile.stack(SCENES[name][1][0]).count
        for i, (text, n) in enumerate(json.loads(f.read_bytes())):
            if (
                not text.strip()
                or text.strip() == "确定"
                or not text.isprintable()
                or key(text) in known
                or n is not None
                and (type(n) != int or not 1 <= n <= total)
            ):
                raise ValueError((name, i))
            known.add(key(text))
            rows.append(dict(index=i, text=text, target=n))
        if len(rows) != SIZES[name] or sum(r["target"] is not None for r in rows) != (
            0 if name == "pressure" else len(rows) // 2
        ):
            raise ValueError(name)
        result[name] = rows
    return result


def heads():
    return dict(
        char=slots.load_light(slots.OUT / "char.json"),
        light=slots.load_light(),
        mini=slots.load(load_model(LEGACY, BASE).requires_grad_(False).eval()),
    )


def measure(mode, models, name, rows, repeats):
    game = client(None, {}, "offline")
    game.ground_followups = game.reuse_floor = True
    game.ground_roles = mode != "round18"
    game.ground_slot_filter = models.get(mode)
    game.ground_edit_filter = None if mode == "offline" else prior.head.load_light()
    count, scene = SCENES[name]
    obj = pile.stack(scene[0])

    def run(row):
        game.clock = clock = Meter()
        game.source = "中文"
        pile.ask(
            game,
            dict(op="pickup_some", target=obj.noun, count=count, ground=True),
            scene,
            obj,
        )
        start = perf_counter()
        game.interpret(row["text"])
        ms = 1000 * (perf_counter() - start)
        if (
            game.steps
            or "error" in game.intent
            or game.pending
            and (
                game.pending["type"] != "ground_pickup"
                or game.pending["item"] != obj
                or game.pending["rows"] != scene
            )
        ):
            raise AssertionError((name, row["index"]))
        entry = dict(
            **row,
            actual=(game.pending or {}).get("count"),
            prediction=actions.normalize(game.intent),
            source=game.source,
            calls=clock.calls,
            slot=bool(game.intent.get("slot_model")),
            role=game.intent.get("edit"),
        )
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
                raise AssertionError(i)
            times.append(ms)
            if row["target"]:
                positive.append(ms)
            if entry["slot"]:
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
            slot_hits=sum(a["slot"] for a in hits),
            slot_calls=sum(a["slot"] for a in data),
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
    models = heads()
    for mode in MODES:
        report = {
            name: measure(mode, models, name, rows, args.repeats)
            for name, rows in tests.items()
        }
        for name, d in report.items():
            print(mode, name, d["stats"], flush=True)
        (args.output / f"{mode}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
