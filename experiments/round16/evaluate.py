"""Compare named, single-pile proposals. No live TTY or gameplay commands."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import actions
import ground_pickup
from adventure import Adventure, Adviser
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round11.evaluate import Meter, fixture, forbidden
from experiments.round15 import head as step
from experiments.round16 import head

HERE = Path(__file__).resolve().parent
HASHES = {
    "caution": "ce2ab80a876317d1714626594b63f25a152cabdad761c7c51d3c92f4b0e912d3",
    "pile": "0ca8ad59bff7b90e76a761b377b2f4cee85d4c90670e8dbdddd8098ac8c38716",
    "transfer": "9123ea1d14c3c49e0866b7292be963172f06565970bf7cc1a03ecedb7dde0d2c",
    "field": "30619b073e2d2fd68d4f077853807cdcb686fb93bf830e0992d715d119888813",
    "counts": "a48fd5a7ea3244d379a9c67a47935e89bbd1613d02c3b62309d0677146fd5f9f",
}
SCENES = {
    "caution": {
        "food ration": "4 uncursed food rations",
        "sack": "an empty uncursed sack",
        "apple": "an apple",
        "pick-axe": "a +0 pick-axe",
    },
    "pile": {
        "ration_1": "2 uncursed food rations",
        "ration_2": "3 blessed food rations",
        "oil lamp": "an oil lamp",
        "magic lamp": "a magic lamp",
        "carrot": "2 uncursed carrots",
        "skeleton key": "a skeleton key",
    },
    "transfer": {
        "apple": "3 uncursed apples",
        "stethoscope": "a stethoscope",
        "leather jacket": "an uncursed +0 leather jacket",
    },
    "field": {
        "food ration": "an uncursed food ration",
        "pick-axe": "a +0 pick-axe",
        "oil lamp": "an oil lamp",
    },
    "counts": {
        "food ration": "4 uncursed food rations",
        "sack": "an empty uncursed sack",
        "touchstone": "an uncursed touchstone",
    },
}
MODES = (
    "round15",
    "offline",
    "rules",
    "char",
    "light",
    "mini",
    "raw_light",
    "raw_mini",
)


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
            if label and isinstance(label, str):
                label = [label, None]
            if label:
                entity, n = label
                obj = ground_pickup.stack(SCENES[name][entity])
                if not obj or (
                    n is not None and (type(n) != int or not 1 <= n <= obj.count)
                ):
                    raise ValueError(f"Bad target in {name}[{i}]")
            rows.append(dict(index=i, text=text, target=label))
        expected = {False: 100} if name == "caution" else {True: 50, False: 70}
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


def client(adviser, models, mode):
    game = Adventure.__new__(Adventure)
    game.dialogue_mode = game.review_context = game.portions = game.reserves = (
        game.revisions
    ) = True
    game.glances = game.locates = game.routes = game.route_steps = True
    game.ground_pickups = mode != "round15"
    game.adviser = None if mode == "offline" else adviser
    game.step_filter = None if mode == "offline" else step.load_light()
    game.pickup_filter = models.get(mode.removeprefix("raw_"))
    game.frame = game.map_frame = fixture()
    game.items, game.steps = [], []
    game.native_menu = False
    game.pending = None
    game.execute = game.press = forbidden
    return game


def measure(game, mode, name, rows, repeats):
    scene = SCENES[name]
    raw = mode.startswith("raw_")

    def query(row):
        clock = Meter()
        start = perf_counter()
        if raw:
            h = game.pickup_filter
            accepted = clock.measure("model_ms", h, row["text"]) >= h.threshold
            intent, source = {"op": "pickup" if accepted else "unknown"}, "模型"
        else:
            intent, source = game.understand(row["text"], clock)
        elapsed = 1000 * (perf_counter() - start)
        if "error" in intent or game.steps or game.pending:
            raise AssertionError(row["index"])
        actual = None
        if raw:
            actual = "requested" if accepted else None
        elif intent.get("ground") and intent["op"] in ("pickup", "pickup_some"):
            item = ground_pickup.resolve(
                tuple(scene.values()), intent["target"], intent.get("count")
            )
            if item:
                actual = [
                    next(k for k, v in scene.items() if v == item.raw),
                    intent.get("count"),
                ]
        return (
            dict(
                **row,
                actual=actual,
                prediction=actions.normalize(intent),
                source=source,
                calls=clock.calls,
                supplement=bool(intent.get("pickup_filter_used")),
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

    hits = select(
        lambda a: (
            a["target"] and (bool(a["actual"]) if raw else a["actual"] == a["target"])
        )
    )
    false = select(lambda a: a["actual"] and not a["target"])
    wrong = select(
        lambda a: not raw and a["actual"] and a["target"] and a["actual"] != a["target"]
    )
    generic = select(lambda a: not raw and a["prediction"] == {"op": "pickup"})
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
            game = client(adviser, models, mode)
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
