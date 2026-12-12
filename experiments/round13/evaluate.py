"""Score read-only map queries. No game, web client or model-selected coordinates."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import locate
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.evaluate import forbidden, predict

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / ".local/round13/model"
HASHES = {
    "transfer": "060b0cb40ba0709f993a5af42d0ee63b8eb82961017bae4b85ee6837337cb37a",
    "blind": "322fccde5236598f514fffc14bcee36eabc115baf0c13191628e8f22789aa567",
    "field": "91532e2b93782273b8f1de474ae2e76cc88af2d92f94c95fdff86fe10c8c775a",
}
MODES = ("round12", "strict", "wide", "model", "recover", "offline")
EXPECTED = {**dict.fromkeys(locate.TARGETS, 10), "stop": 60}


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
        if Counter(row["target"] for row in rows) != EXPECTED:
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
    game.locates = mode != "round12"
    game.broad_locates = mode != "strict"
    game.check_locates = mode == "model"
    game.focus = game.pending = None
    game.press = game.execute = forbidden
    model = "mini13" if mode in ("model", "recover") else "mini7"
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
        head = game.adviser.loader.result().locate

    def one(text):
        if standalone:
            t = perf_counter()
            label, confidence = head(text)
            elapsed = 1000 * (perf_counter() - t)
            return (
                {
                    "actual": label if confidence >= head.threshold else "stop",
                    "calls": 1,
                },
                elapsed,
                elapsed,
            )
        result, elapsed, ms = predict(game, text)
        intent = result.pop("predicted")
        result.pop("glance_target")
        actual = intent["target"] if intent["op"] == "locate" else "stop"
        return {**result, "actual": actual, "intent": intent}, elapsed, ms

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
    hits = Counter(r["target"] for r in records if r["actual"] == r["target"])
    wrong = [r["index"] for r in records if r["actual"] not in ("stop", r["target"])]
    other = [
        r["index"]
        for r in records
        if r["target"] != "stop"
        and r.get("intent", {}).get("op")
        not in (None, "locate", "unknown", "unsafe", "info")
    ]
    misfires = EXPECTED["stop"] - hits["stop"]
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
