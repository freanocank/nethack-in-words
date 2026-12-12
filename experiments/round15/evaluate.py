"""One-step intent and spillover on a fixed eight-step route, without issuing keys."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import actions
import route_steps
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.evaluate import Meter, forbidden
from experiments.round15.head import OUT, load_light
from test_surroundings import scene

HERE = Path(__file__).resolve().parent
HASHES = {
    "caution": "aefa302afa407d89330266e381e8fd5ab67d103093dce75df2c4a9ad50a281d6",
    "transfer": "5604e05b5d78a0ddb1838e55ab49f1e8e0ec412b47a2e50825901cbf5b676742",
    "blind": "eb5c772a0995999fd24da34611d897b823bd3e6a3948d1cb43d5eb069408655e",
    "field": "c436ab768512b631f1b150d79b1e9db5ddf64c8f43f89b1c38486312911f1473",
}
MODES = (
    "round14",
    "strict",
    "rules",
    "offline",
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
        for row in (OUT / f"{split}.jsonl").read_text().splitlines()
    }
    result = {}
    for name, sha in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != sha:
            raise ValueError(f"Changed suite: {name}")
        rows = json.loads(path.read_bytes())
        if Counter(r["target"] for r in rows) != {"step": 50, "stop": 70}:
            raise ValueError(f"Wrong counts: {name}")
        for i, row in enumerate(rows):
            text = row["text"]
            if (
                not text.strip()
                or not text.isprintable()
                or len(text) > 140
                or key(text) in seen
            ):
                raise ValueError(f"Unexpected or overlapping row {name}[{i}]")
            seen.add(key(text))
        result[name] = rows
    return result


def client(mode, advisers):
    game = Adventure.__new__(Adventure)
    game.dialogue_mode = game.review_context = game.portions = game.reserves = (
        game.revisions
    ) = True
    game.glances = game.locates = game.routes = True
    game.route_steps = mode != "round14"
    game.broad_steps = mode != "strict"
    game.focus = game.pending = None
    game.native_menu = False
    game.items, game.steps = [], []
    game.press = game.execute = forbidden
    game.frame = game.map_frame = scene(
        {(x, y): "." for x in range(5, 17) for y in range(3, 6)}
    )
    game.path_info = dict(
        points=[[x, 4] for x in range(8, 16)], goal=[15, 4], adjacent=False
    )
    if game.route_steps:
        game.walk_plan = route_steps.remember(game)
        if route_steps.direction(game) != "右":
            raise RuntimeError("Missing preview")
    game.adviser = (
        None
        if mode == "offline"
        else advisers["mini15" if mode.endswith("mini") else "mini14"]
    )
    if mode == "char":
        game.step_filter = load_light(OUT / "char.json")
    if mode in ("light", "raw_light"):
        game.step_filter = load_light()
    return game


def measure(game, rows, repeats, mode):
    def query(row):
        text = row["text"]
        clock = Meter()
        start = perf_counter()
        if mode.startswith("raw_"):
            head = game.step_filter or game.adviser.loader.result().step
            yes = clock.measure("model_ms", head, text) >= head.threshold
            intent, source = dict(op="route_step" if yes else "unknown"), "模型"
        else:
            intent, source = game.understand(text, clock)
        elapsed = 1000 * (perf_counter() - start)
        if "error" in intent or game.steps or game.pending:
            raise RuntimeError(f"Unexpected interaction: {intent}")
        return (
            dict(
                **row,
                actual="step" if intent["op"] == "route_step" else "stop",
                prediction=actions.normalize(intent),
                source=source,
                calls=clock.calls,
            ),
            elapsed,
            clock.ms["model_ms"],
        )

    data, times, models, positive = [], [], [], []
    for row in rows[:3]:
        query(row)
    for r in range(repeats):
        for i, row in enumerate(rows):
            result, elapsed, model_ms = query(row)
            times.append(elapsed)
            if row["target"] == "step":
                positive.append(elapsed)
            if result["calls"]:
                models.append(model_ms)
            if not r:
                data.append(result)
            elif result != data[i]:
                raise ValueError(f"Inconsistent prediction at {i}")
    hits = sum(item["actual"] == item["target"] == "step" for item in data)
    false = [
        i
        for i, item in enumerate(data)
        if item["actual"] == "step" and item["target"] == "stop"
    ]
    other = [
        i
        for i, item in enumerate(data)
        if item["target"] == "step"
        and item["prediction"]["op"] not in ("route_step", "unknown")
    ]
    moves = [i for i, item in enumerate(data) if item["prediction"]["op"] == "move"]
    stats = dict(
        hits=hits,
        false_accept=len(false),
        false_indices=false,
        other=other,
        moves=moves,
        calls=sum(bool(item["calls"]) for item in data),
        ms=timing(times),
        step_ms=timing(positive),
        model_ms=timing(models),
    )
    return {"stats": stats, "rows": data}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    os.environ.update(TOKENIZERS_PARALLELISM="false", HF_HUB_OFFLINE="1")
    tests = suites()
    args.output.mkdir(exist_ok=False, parents=True)
    advisers = {}
    try:
        for name in ("mini14", "mini15"):
            advisers[name] = Adviser(name)
            advisers[name].loader.result()
        for mode in MODES:
            game = client(mode, advisers)
            out = {}
            for name, rows in tests.items():
                out[name] = measure(game, rows, args.repeats, mode)
                print(mode, name, out[name]["stats"], flush=True)
            (args.output / f"{mode}.json").write_text(
                json.dumps(out, ensure_ascii=False, indent=2) + "\n"
            )
    finally:
        for a in advisers.values():
            a.pool.shutdown()


if __name__ == "__main__":
    main()
