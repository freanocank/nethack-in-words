"""Grade independent quantity requests with no game I/O and compare the previous client."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import actions
import inventory
import sacks
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.compare import stats
from experiments.round5.data import digest
from experiments.round6.evaluate import PACK, prepare
from experiments.round7.corpus import OUT as SEVEN
from experiments.round7.corpus import frozen
from experiments.round7.evaluate import TRANSFER
from nhtty import Frame

HERE = Path(__file__).resolve().parent
HASHES = {
    "independent": "2bbabb19bb78b59e1e831abdf2045f956759538f59b67bcaad8aa5db2a4a33a9",
    "last": "b0021e985019cc4b16aa026a756817b4321b2ec4735e3ef3fc595c3e2c7a49eb",
    "field": "3d33fd126f0776fdc52a79b8765213ad99b6beeb60d983cd4f92c079530145f2",
    "blind": "9962bdd8a1ef4d8f50a8370c32fc24dd23279dd7fe7670b920f859360fb090d6",
}
MODES = ("mini7", "portions", "rules")
BAG = PACK.replace("an empty uncursed sack", "an uncursed sack containing 3 items")
MENU = "Take out what?\nComestibles\n a - 4 apples\n b - 4 food rations\n c - 4 pears\n(end)"


def fixture(name):
    if name == "blind":
        return BAG, MENU
    if name in ("last", "independent"):
        pack = BAG.replace("4 ", "5 ").replace("pears", "carrots")
        return pack, MENU.replace("4 ", "5 ").replace("pears", "carrots")
    pack = TRANSFER.replace("an empty uncursed sack", "an uncursed sack containing 3 items")
    return pack, "Take out what?\n" + pack.partition("Tools")[0] + "(end)"


def suites():
    _, blocked = frozen()
    for file in ("train.jsonl", "dev.jsonl"):
        blocked.update(key(json.loads(line)["text"]) for line in (SEVEN / file).read_text().splitlines())
    sets = {}
    for name, fingerprint in HASHES.items():
        path = HERE / (name + ".json")
        if digest(path) != fingerprint:
            raise ValueError(f"Changed suite {name}")
        rows = json.loads(path.read_text())
        for i, row in enumerate(rows):
            text, group = row["text"], row["group"]
            if not actions.is_utterance(text) or key(text) in blocked:
                raise ValueError(f"Invalid phrase or overlap in {name} {i}")
            blocked.add(key(text))
            label = actions.validate(row["label"])
            if "prior" in row:
                actions.validate(row["prior"])
            if (group == "stop") != (label["op"] == "unknown"):
                raise ValueError(f"Unexpected label in {name} {i}")
            if group != "stop" and label["op"] not in actions.PORTIONS:
                raise ValueError(f"Expected counted transfer in {name} {i}")
        if Counter(r["group"] for r in rows) != Counter(put=20, take=20, edit=10, refer=10, stop=40):
            raise ValueError("Wrong split sizes")
        sets[name] = rows
    return sets


def setup(game, prior, pack=BAG, menu=MENU):
    """Rebuild a pending question from visible data, before starting the timer."""
    game.frame = Frame("\n @", 1, 1)
    game.frame.mode = "play"
    game.items = inventory.parse_inventory(pack)
    prepare(game, prior, pack)
    if not prior or prior["op"] == "inspect":
        return
    intent = game.pending["intent"].copy()
    # Before round 8 there is no counted action. Use the corresponding whole
    # stack in a pending question, the nearest reachable state of that client.
    if not game.portions:
        intent["op"] = intent["op"].removesuffix("_some")
        intent.pop("count", None)
    intent["bag"] = game.items[-1].copy()
    if prior["op"].startswith("retrieve"):
        game.frame = Frame(menu, 0, len(menu.splitlines()) - 1)
        (item,) = inventory.candidates(
            sacks._items(game.frame, "Take out what?"), "retrieve", prior["target"]
        )
        intent["expected"] = item.copy()
    game.ask("confirm", intent)


def predict(game, row, pack=BAG, menu=MENU):
    prior, text = row.get("prior"), row["text"]
    setup(game, prior, pack, menu)
    attempted, keys = [], []
    game.execute = lambda label, *a, **kw: attempted.append(label)
    game.press = keys.append
    old = game.pending
    start = perf_counter()
    if old:
        game.interpret(text)
        elapsed = (perf_counter() - start) * 1000
        candidate = game.pending["intent"] if game.pending and game.pending is not old else {}
        if attempted:
            candidate = attempted[0]
        error = game.intent.get("error")
    else:
        candidate, _ = game.understand(text, game.clock)
        elapsed = (perf_counter() - start) * 1000
        error = candidate.get("error")
    if error:
        raise RuntimeError(error)
    if keys and not (keys == ["\x1b"] and old and prior["op"].startswith("retrieve")):
        raise RuntimeError("Unexpected menu input")
    return dict(
        predicted=actions.normalize(candidate),
        attempted=bool(attempted),
        stale=bool(old and old is game.pending),
        model=game.clock.ms["model_ms"] > 0,
    ), elapsed


def measure(mode, groups, repeats):
    game = Adventure.__new__(Adventure)
    game.dialogue_mode = game.review_context = True
    game.portions = mode != "mini7"
    game.adviser = None if mode == "rules" else Adviser("mini7")
    try:
        if game.adviser:
            game.adviser.loader.result()
        for text in ("把一份口粮放进麻袋", "查看口粮的详情", "从麻袋里取两份口粮"):
            predict(game, dict(text=text))
        result = {}
        for name, rows in groups.items():
            pack, menu = fixture(name)
            times, records = [], []
            for repeat in range(repeats):
                for index, row in enumerate(rows):
                    prediction, ms = predict(game, row, pack, menu)
                    times.append(ms)
                    record = dict(**row, **prediction, index=index)
                    if not repeat:
                        records.append(record)
                    elif records[index] != record:
                        raise ValueError("Inconsistent predictions")
            report = stats(records)
            report.update(
                ms=timing(times),
                attempts=sum(r["attempted"] for r in records),
                stale=sum(r["stale"] for r in records),
                model_calls=sum(r["model"] for r in records),
                hits={
                    k: sum(r["predicted"] == r["label"] for r in records if r["group"] == k)
                    for k in ("put", "take", "edit", "refer", "stop")
                },
            )
            print(mode, name, report, flush=True)
            result[name] = dict(stats=report, rows=records)
        return result
    finally:
        if game.adviser:
            game.adviser.pool.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use a positive repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        result = measure(mode, groups, args.repeats)
        (args.output / (mode + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
