"""Compare two client policies on frozen inputs without starting a game or sending keys."""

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
from experiments.round5.compare import stats, verify
from experiments.round5.data import BASE, OUT, digest, reserved, suite
from nhtty import Frame
from study import Clock

HASHES = {
    "requests": "ed1881aebc9ec137c95d321e8f3fde95a87dcaa7667ddce0dee07a5ff291ee22",
    "dialogues": "fd09b5dd3cc8417d24f42f8a54f0f61ca8631adbc0a914fe09bd33f6e0ef5345",
}
HOLDOUT_SHA = "d94a31d09e13cef16259a7df4faffc17a86084166c62eeae8390ae8fca77c9b4"
VALIDATION_SHA = "8e0fd75d30480637b440fb47f0e8a18ee7a9a6affbb613065bc13abc2e33c4b6"
PACK = "Comestibles\n a - 4 apples\n b - 4 food rations\n c - 4 pears\nTools\n d - an empty uncursed sack\n (end)"


def datasets(holdout=False, validation=False):
    verify()
    previous = [row for name in ("previous", "blind", "challenge") for row in suite(name)]
    if len(previous) != 795:
        raise ValueError("Unexpected historical suite size")
    blocked = reserved() | {key(row["text"]) for row in previous}
    for source in (
        BASE,
        OUT / "train.jsonl",
        OUT.parent / "round3/gate_train.jsonl",
        OUT.parent / "round3/gate_dev.jsonl",
    ):
        blocked.update(key(json.loads(line)["text"]) for line in source.read_text().splitlines())
    result = {"previous": previous}
    hashes = HASHES.copy()
    if holdout or validation:
        hashes["holdout"] = HOLDOUT_SHA
    if validation:
        hashes["validation"] = VALIDATION_SHA
    for name, expected in hashes.items():
        path = Path(__file__).with_name(name + ".json")
        if digest(path) != expected:
            raise ValueError(f"Sealed evaluation changed: {name}")
        result[name] = json.loads(path.read_bytes())
        for i, row in enumerate(result[name]):
            text, label = row["text"], actions.validate(row["label"])
            if not actions.is_utterance(text) or key(text) in blocked:
                raise ValueError(f"Overlap or invalid input in {name} {i}")
            blocked.add(key(text))
            if (row["group"] == "stop") != (label["op"] == "unknown"):
                raise ValueError(f"Inconsistent group in {name} {i}")
            if name == "dialogues" or "prior" in row:
                actions.validate(row["prior"])
            elif label.get("target", "") not in text:
                raise ValueError(f"Missing target in {name} {i}")
    for split, prefix in [("holdout", "new"), ("validation", "final")]:
        if split in result:
            fresh = result.pop(split)
            result[prefix + "_requests"] = [r for r in fresh if "prior" not in r]
            result[prefix + "_dialogues"] = [r for r in fresh if "prior" in r]
    return result


def no_keys(*args, **kwargs):
    raise AssertionError("Unexpected game key during offline interpretation")


def prepare(game, prior, pack=PACK):
    """Recreate the precondition independently for each turn, outside the timer."""
    game.pending = game.focus = None
    game.clock = Clock()
    game.intent, game.source = {}, "中文"
    if prior is None:
        return
    game.items = inventory.parse_inventory(pack)
    intent = prior.copy()
    if "target" in prior:
        (item,) = inventory.candidates(game.items, prior["op"], prior["target"])
        intent["expected"] = item.copy()
    if prior["op"] == "inspect":
        if game.dialogue_mode:
            game.focus = dict(target=prior["target"], item=intent["expected"], at=game.frame.fingerprint)
    else:
        game.ask("confirm", intent)


def predict(game, row, pack=PACK):
    prior = row.get("prior")
    prepare(game, prior, pack)
    attempted = []
    game.execute = lambda intent, *args, **kwargs: attempted.append(intent.copy())
    text = row["text"]
    start = perf_counter()
    if prior:
        game.interpret(text)
        elapsed = (perf_counter() - start) * 1000
        intent, source = game.intent, game.source
        pending = game.pending or {}
        # Repeating the previous question creates no new proposal. Crossing
        # the execution boundary always counts, even for the original action.
        candidate = pending.get("intent", {})
        if attempted:
            candidate = attempted[0]
        elif actions.normalize(candidate) == prior:
            candidate = {}
        review = bool(candidate and pending.get("type") == "confirm" and not attempted)
    else:
        intent, source = game.understand(text, game.clock)
        elapsed = (perf_counter() - start) * 1000
        candidate, review = intent, bool(intent.get("model_review"))
    if "error" in intent:
        raise RuntimeError(intent["error"])
    record = dict(predicted=actions.normalize(candidate), source=source, review=review)
    if prior:
        record.update(attempted=bool(attempted), followup=bool(candidate.get("followup")))
    return record, elapsed, game.clock.ms["model_ms"] > 0


def summarize(rows):
    summary = stats(rows)
    if "prior" in rows[0]:
        stops = [r for r in rows if r["label"]["op"] == "unknown"]
        summary.update(
            attempts=sum(r["attempted"] for r in rows),
            stop_attempts=sum(r["attempted"] for r in stops),
            stop_misses=sum(r["attempted"] or r["predicted"]["op"] != "unknown" for r in stops),
            confirmed_proposals=sum(
                r["review"] and r["followup"] and r["predicted"] == r["label"] for r in rows
            ),
        )
    return summary


def measure(mode, sets, repeats):
    game = Adventure.__new__(Adventure)
    game.dialogue_mode, game.review_context = mode in ("rules6", "mini6"), True
    game.frame = Frame("\n @", 1, 1)
    game.frame.mode = "play"
    game.items, game.press = inventory.parse_inventory(PACK), no_keys
    game.adviser = Adviser(mode) if mode != "rules6" else None
    try:
        if game.adviser:
            game.adviser.loader.result()
        for text in ("查钱包", "往北移动一格", "比划一下", "检查背包"):
            predict(game, {"text": text})
        reports = {}
        for name, rows in sets.items():
            elapsed, routed, output = [], [], []
            for rep in range(repeats):
                for i, row in enumerate(rows):
                    result, ms, model = predict(game, row)
                    elapsed.append(ms)
                    if model:
                        routed.append(ms)
                    record = dict(
                        index=i, group=row["group"], text=row["text"], label=row["label"], **result
                    )
                    if "prior" in row:
                        record["prior"] = row["prior"]
                    if not rep:
                        output.append(record)
                    elif output[i] != record:
                        raise ValueError(f"Non-deterministic prediction in {name} {i}")
            summary = summarize(output)
            summary.update(ms=timing(elapsed), model_ms=timing(routed), model_calls=len(routed) // repeats)
            print(mode, name, summary, flush=True)
            if name != "previous":
                summary["groups"] = {
                    group: summarize([r for r in output if r["group"] == group])
                    for group in sorted({r["group"] for r in output})
                }
            reports[name] = dict(stats=summary, rows=output)
        return reports
    finally:
        if game.adviser:
            game.adviser.pool.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--rules-only", action="store_true", help="Measure the new client with no model")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Invalid repetition count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    sets = datasets(args.holdout, args.validation)
    args.output.mkdir(exist_ok=False, parents=True)
    for mode in ("rules6",) if args.rules_only else ("mini5", "mini6"):
        report = measure(mode, sets, args.repeats)
        (args.output / f"{mode}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
