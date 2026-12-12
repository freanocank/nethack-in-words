"""Score counted corrections and references to the most recent floor list. No live TTY or gameplay commands."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import actions
import ground_dialogue
import ground_pickup
from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round11.evaluate import Meter
from experiments.round16.evaluate import client
from experiments.round17 import head

HERE = Path(__file__).resolve().parent

HASHES = {
    "spot": "d1f82e0fefdcbab830b60f13bcabef41913944f66353b1f6aecd47bd39b98e1e",
    "apple": "76b1dca8955695945852e368114f17bd2b1d8f4cdb46d8c4ded56c9f84c01407",
    "caution": "319de86226268df83b202c82a0e7e6b8c8a3295e0d06ba4e5a81f5cd0b3964ea",
    "rows": "f7b8caa1675d8ac4b02a3739757c414707cf36b377c88c21e8616769325f1091",
    "carrot": "8063f9c9ac9ccaa01152ed2d344663f23145bcfa5c8450db655a4759f13079be",
    "field": "9de2e2a302c648dc20a2c12ed262ee2a69724b2a1be0655ec5d7ac75eedcb622",
    "list": "d9a6316bf2bb76b9117d4a8a1e87c2cf2f0b33ba1da0261795db624a6507db87",
}
SCENES = {
    "spot": ("8 uncursed apples", "a key"),
    "apple": ("8 uncursed apples", "a key"),
    "caution": ("5 uncursed food rations", "an empty uncursed sack"),
    "rows": ("an oil lamp", "4 uncursed carrots", "an empty uncursed sack"),
    "carrot": ("6 uncursed carrots", "an oil lamp"),
    "field": ("5 uncursed food rations", "an empty uncursed sack"),
    "list": ("4 uncursed food rations", "an empty uncursed sack", "a +0 pick-axe"),
}
# Pending proposals always refer to the first row. Others are a fresh list.
PENDING = {"spot": 4, "apple": 4, "caution": 3, "field": 3, "carrot": 2}
POSITIVES = {
    "spot": 60,
    "apple": 60,
    "caution": 0,
    "field": 60,
    "list": 50,
    "carrot": 60,
    "rows": 50,
}
MODES = ("round16", "offline", "rules", "char", "light", "mini")


def suites():
    seen = {
        key(json.loads(row)["text"])
        for split in ("train", "dev")
        for row in (head.OUT / f"{split}.jsonl").read_text().splitlines()
    }
    result = {}
    for name, sha in HASHES.items():
        file = HERE / f"{name}.json"
        if digest(file) != sha:
            raise ValueError(f"Changed suite {name}")
        rows = []
        for i, (text, label) in enumerate(json.loads(file.read_bytes())):
            if (
                not text.isprintable()
                or len(text) > 160
                or not text.strip()
                or key(text) in seen
            ):
                raise ValueError(f"Unexpected or overlapping row {name}[{i}]")
            seen.add(key(text))

            if label is not None:
                pos, n = (1, label) if name in PENDING else label
                if (
                    type(pos) != int
                    or not 1 <= pos <= len(SCENES[name])
                    or type(n) != int
                    or not 1 <= n <= ground_pickup.stack(SCENES[name][pos - 1]).count
                ):
                    raise ValueError(f"Bad target in {name}[{i}]")
            rows.append(dict(index=i, text=text, target=label))
        expected = Counter({True: POSITIVES[name], False: 120 - POSITIVES[name]})
        if Counter(bool(r["target"]) for r in rows) != expected:
            raise ValueError(name)
        result[name] = rows
    return result


def heads():
    return dict(
        light=head.load_light(),
        char=head.load_light(head.OUT / "char.json"),
        mini=head.load(load_model(LEGACY, BASE).requires_grad_(False).eval()),
    )


def measure(game, mode, name, rows, repeats):
    scene = SCENES[name]
    game.ground_followups = mode != "round16"

    def query(row):
        game.clock = clock = Meter()
        game.pending = None
        game.ground_snapshot = None
        game.source = "中文"
        actual = None
        if name in PENDING:
            item = ground_pickup.stack(scene[0])
            ground_pickup.ask(
                game,
                dict(
                    op="pickup_some", target=item.noun, ground=True, count=PENDING[name]
                ),
                scene,
                item,
            )
            start = perf_counter()
            # A literal confirmation consumes the prompt, without proposing an edit.
            # Stop exactly at the mandatory TTY refresh boundary.
            game.refresh = lambda: False
            game.interpret(row["text"])
            if bool(game.intent.get("confirmed")) != (row["text"] == "确定"):
                raise AssertionError(row["index"])
            elapsed = 1000 * (perf_counter() - start)
            intent, source = game.intent, game.source
            if game.pending:
                if (
                    game.pending["type"] != "ground_pickup"
                    or game.pending["item"] != item
                ):
                    raise AssertionError(row["index"])
                actual = game.pending["count"]
        else:
            if game.ground_followups:
                game.ground_snapshot = (ground_dialogue.stamp(game.frame), scene)
            start = perf_counter()
            intent, source = game.understand(row["text"], clock)
            elapsed = 1000 * (perf_counter() - start)
            if intent.get("ground") and intent["op"] in ("pickup", "pickup_some"):
                obj = ground_pickup.resolve(
                    scene, intent["target"], intent.get("count")
                )
                if obj:
                    actual = [scene.index(obj.raw) + 1, intent.get("count", obj.count)]
        if "error" in intent or game.steps:
            raise AssertionError(row["index"])
        return (
            dict(
                **row,
                actual=actual,
                confirmation=bool(intent.get("confirmed")),
                prediction=actions.normalize(intent),
                source=source,
                calls=clock.calls,
                supplement=bool(intent.get("ground_edit_model")),
            ),
            elapsed,
            clock.ms["model_ms"],
        )

    data, times, positive, models = [], [], [], []
    for row in rows[:4]:
        query(row)
    for r in range(repeats):
        for i, row in enumerate(rows):
            entry, elapsed, model = query(row)
            if not r:
                data.append(entry)
            elif data[i] != entry:
                raise AssertionError(i)
            times.append(elapsed)
            if row["target"]:
                positive.append(elapsed)
            if model:
                models.append(model)

    def select(test):
        return [i for i, item in enumerate(data) if test(item)]

    hits = select(lambda a: a["target"] and a["actual"] == a["target"])
    false = select(lambda a: a["actual"] and not a["target"])
    wrong = select(lambda a: a["actual"] and a["target"] and a["actual"] != a["target"])
    generic = select(lambda a: a["prediction"] == {"op": "pickup"})
    other = select(
        lambda a: (
            a["target"]
            and a["prediction"]["op"] not in ("unknown", "pickup", "pickup_some")
        )
    )
    stats = dict(
        hits=len(hits),
        false_accept=len(false),
        wrong=len(wrong),
        false_indices=false,
        wrong_indices=wrong,
        generic_indices=generic,
        other_indices=other,
        pickup_intents=sum(
            a["prediction"]["op"] in ("pickup", "pickup_some") for a in data
        ),
        calls=sum(bool(a["calls"]) for a in data),
        supplements=sum(a["supplement"] for a in data),
        ms=timing(times),
        positive_ms=timing(positive),
        model_ms=timing(models),
    )
    return {"stats": stats, "rows": data}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--repeats", default=3, type=int)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("repeats must be positive")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    tests = suites()
    args.output.mkdir(exist_ok=False, parents=True)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        models = heads()
        for mode in MODES:
            game = client(adviser, {}, "offline" if mode == "offline" else "rules")
            game.ground_edit_filter = models.get(mode)
            out = {}
            for name, rows in tests.items():
                out[name] = measure(game, mode, name, rows, args.repeats)
                print(mode, name, out[name]["stats"], flush=True)
            (args.output / f"{mode}.json").write_text(
                json.dumps(out, ensure_ascii=False, indent=2) + "\n"
            )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
