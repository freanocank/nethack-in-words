"""Score route previews. No game, web client or model-selected coordinates."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import route_words
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.evaluate import Meter, forbidden
from test_surroundings import scene

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / ".local/round14/model"
HASHES = {
    "final": "6460f433f8d7508b024770f59d0fbff2381f01b80031c16fb30455e980a62176",
    "open": "7db89e8617276e096f9795ad21bdfa0c43dddaf95189f3de8e6a9282e76e40a3",
    "transfer": "14e3209b06b0c2b895884e358f81df9d75f3139fed535a4fd4d270b5f564c2c7",
    "unsupported": "2de8a6b15de5654f58ba764f487a4f8bb4502ed0e3d00ac06036eda5fa31f247",
    "blind": "31e2880c092b1e38949479fce7a25af84eeb33f54edef748e0872294b874bb6b",
    "field": "c11c341a975160d1f337960dcc492ccf69f29c1598c2adb52986f2d56a242de8",
}
MODES = ("round13", "strict", "wide", "model", "recover", "offline")
EXPECTED = {**dict.fromkeys(sorted(route_words.TARGETS), 10), "stop": 70}


def suites():
    seen = set()
    for split in ("train", "dev"):
        for line in (DATA / (split + ".jsonl")).read_text().splitlines():
            seen.add(key(json.loads(line)["text"]))
    result = {}
    for name, sha in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != sha:
            raise ValueError(f"Changed suite {name}")
        rows = json.loads(path.read_bytes())
        counts = {"stop": 100} if name in ("unsupported", "open") else EXPECTED
        if Counter(row["target"] for row in rows) != counts:
            raise ValueError(f"Unexpected target counts in {name}")
        for i, row in enumerate(rows):
            text = row["text"]
            if (
                not isinstance(text, str)
                or not text.isprintable()
                or not text.strip()
                or len(text) > 160
            ):
                raise ValueError(f"Invalid input in {name} at {i}")
            canonical = key(text)
            if canonical in seen:
                raise ValueError(f"Overlapping input in {name} at {i}")
            seen.add(canonical)
        result[name] = rows
    return result


def client(mode):
    if mode not in MODES:
        raise ValueError(mode)
    game = Adventure.__new__(Adventure)
    game.dialogue_mode = game.review_context = game.portions = game.reserves = (
        game.revisions
    ) = True
    game.glances = True
    game.locates = True
    game.routes = mode != "round13"
    game.broad_routes = mode != "strict"
    game.check_routes = mode == "model"
    game.focus = game.pending = None
    tiles = {(x, y): "." for x in range(2, 13) for y in range(1, 10)}
    tiles.update({(2, y): symbol for y, symbol in enumerate("><$+%!{", 2)})
    game.frame = game.map_frame = scene(tiles)
    game.items, game.steps = [], []
    game.native_menu = False
    game.map_focus = (route_words.stamp(game.frame), (12, 6))
    game.press = game.execute = forbidden
    model = "mini14" if mode in ("model", "recover") else "mini7"
    game.adviser = None if mode == "offline" else Adviser(model)
    if game.adviser:
        try:
            game.adviser.loader.result()
        except BaseException:
            game.adviser.pool.shutdown()
            raise
    return game


def measure(game, rows, repeats, standalone=False):
    records, times, model_times = [], [], []
    if standalone:
        head = game.adviser.loader.result().path

    def one(text):
        if standalone:
            t = perf_counter()
            confidence = head(text)
            elapsed = 1000 * (perf_counter() - t)
            return (
                {
                    "actual": "path" if confidence >= head.threshold else "stop",
                    "calls": 1,
                },
                elapsed,
                elapsed,
            )
        clock = Meter()
        start = perf_counter()
        intent, source = game.understand(text, clock)
        elapsed = 1000 * (perf_counter() - start)
        if intent.get("error") or game.pending or game.steps:
            raise RuntimeError(f"Invalid result {intent}")
        actual = intent["target"] if intent["op"] == "path" else "stop"
        result = dict(source=source, calls=clock.calls, actual=actual, intent=intent)
        return result, elapsed, clock.ms["model_ms"]

    for row in rows[:3]:
        one(row["text"])
    for rep in range(repeats):
        for i, row in enumerate(rows):
            result, elapsed, ms = one(row["text"])
            times.append(elapsed)
            if result["calls"]:
                model_times.append(ms)
            current = {**row, **result, "index": i}
            if not rep:
                records.append(current)
            elif current != records[i]:
                raise ValueError(f"Unstable output at {i}")
    # The standalone binary head cannot choose any destination. Keep these
    # detection counts distinct from complete path intents in the other modes.
    if standalone:
        return {
            "stats": {
                "detected": sum(
                    r["actual"] == "path" and r["target"] != "stop" for r in records
                ),
                "false_accept": sum(
                    r["actual"] == "path" and r["target"] == "stop" for r in records
                ),
                "ms": timing(times),
            },
            "rows": records,
        }
    hits = Counter(r["target"] for r in records if r["actual"] == r["target"])
    wrong = [r["index"] for r in records if r["actual"] not in ("stop", r["target"])]
    other = [
        r["index"]
        for r in records
        if r["target"] != "stop"
        and r.get("intent", {}).get("op")
        not in (None, "path", "unknown", "unsafe", "info")
    ]
    misfires = sum(row["target"] == "stop" for row in rows) - hits["stop"]
    stats = {
        "commands": sum(hits.values()) - hits["stop"],
        "stop": hits["stop"],
        "wrong_target": len(wrong) - misfires,
        "false_accept": misfires,
        "wrong_indices": wrong,
        "other_action": other,
        "hits": {k: hits[k] for k in EXPECTED},
        "model_requests": sum(r["calls"] > 0 for r in records),
        "ms": timing(times),
        "model_ms": timing(model_times),
    }
    return {"stats": stats, "rows": records}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("Expected a positive repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        game = client(mode)
        try:
            for name in [mode, "classifier"] if mode == "model" else [mode]:
                data = {
                    k: measure(game, rows, args.repeats, name == "classifier")
                    for k, rows in groups.items()
                }
                for k, summary in data.items():
                    print(name, k, summary["stats"], flush=True)
                (args.output / (name + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
        finally:
            if game.adviser:
                game.adviser.pool.shutdown()


if __name__ == "__main__":
    main()
