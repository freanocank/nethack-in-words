"""Compare keep-quantity clients with the previous interpreter without sending game keys."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import actions
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.compare import stats
from experiments.round5.data import digest
from experiments.round7.corpus import OUT as SEVEN
from experiments.round7.corpus import frozen
from experiments.round8.evaluate import fixture, predict
from experiments.round8.evaluate import suites as previous
from experiments.round9.corpus import OUT

HERE = Path(__file__).resolve().parent
HASHES = {
    "final": "346ab5df1a1758fde64bb3bc0fcfec7d5bfb7fdf44090a1b3e9b3bcadc2549a0",
    "player": "2beb9b12923103ab5248e0deb0d268d692ef6bd3e5d728ed84201ffa371ee18e",
    "transfer": "2c16a0eee57e355b1e7b397d2b548b8cc4ece5ef9672fa9e314d2f401a27b7fd",
    "independent": "a421a2e8f7785ba2aabd10eb6c7e828cb7758b7321d3ddf9743e6968099cef72",
    "blind": "3f934f4c87b2c51c46f9966d3496179bf1cca11263505acf97c616675b6263d0",
}
MODES = ("round8", "simple", "checked", "model", "offline")
GROUPS = {"put": "stash_keep", "take": "retrieve_keep", "drop": "drop_keep"}


def inventory_for(name):
    if name not in ("transfer", "final"):
        return fixture("last")
    food = "Comestibles\n a - 5 oranges\n b - 5 pears\n c - 5 bananas\n"
    return (
        food + "Tools\n d - an uncursed sack containing 3 items\n (end)",
        "Take out what?\n" + food + "(end)",
    )


def suites():
    _, seen = frozen()
    seen.update(key(row["text"]) for rows in previous().values() for row in rows)
    for location in (SEVEN, OUT):
        for split in ("train", "dev"):
            lines = (location / (split + ".jsonl")).read_text().splitlines()
            seen.update(key(json.loads(line)["text"]) for line in lines)
    data = {}
    for name, expected in HASHES.items():
        path = HERE / (name + ".json")
        if digest(path) != expected:
            raise ValueError(f"Changed suite {name}")
        rows = json.loads(path.read_text())
        if Counter(r["group"] for r in rows) != Counter(put=20, take=20, drop=20, edit=12, stop=48):
            raise ValueError("Unexpected split")
        for i, row in enumerate(rows):
            text, group = row["text"], row["group"]
            if not actions.is_utterance(text) or key(text) in seen:
                raise ValueError(f"Overlap or invalid phrase {name} {i}")
            seen.add(key(text))
            label = actions.validate(row["label"])
            if "prior" in row:
                actions.validate(row["prior"])
            if group == "stop":
                if label != {"op": "unknown"}:
                    raise ValueError(f"Unexpected negative {name} {i}")
                continue
            available = (
                ("橙子", "梨", "香蕉") if name in ("transfer", "final") else ("口粮", "胡萝卜", "苹果")
            )
            if not 0 < label["count"] < 5 or label["target"] not in available:
                raise ValueError(f"Unexpected stack {name} {i}")
            if group == "edit":
                prior = row["prior"]
                if label["target"] != prior["target"] or label["op"] != prior["op"].replace("_some", "_keep"):
                    raise ValueError("Edit must keep target and direction")
            elif label["op"] != GROUPS[group]:
                raise ValueError(f"Unexpected direction {name} {i}")
        data[name] = rows
    return data


def client(mode):
    g = Adventure.__new__(Adventure)
    g.portions = g.review_context = g.dialogue_mode = True
    g.reserves = mode != "round8"
    g.broad_reserves = mode != "simple"
    g.adviser = None if mode == "offline" else Adviser("mini9" if mode == "model" else "mini7")
    if g.adviser:
        g.adviser.loader.result()
    return g


def measure(g, name, rows, repeats):
    pack, menu = inventory_for(name)
    for text in ("身上留一份口粮，其余放进麻袋", "看看背包", "麻袋里留一份口粮，其他拿出来"):
        predict(g, dict(text=text), pack, menu)
    times, calls, records = [], [], []
    for rep in range(repeats):
        for i, row in enumerate(rows):
            result, ms = predict(g, row, pack, menu)
            times.append(ms)
            if result["model"]:
                calls.append(ms)
            record = dict(**row, **result, index=i)
            if not rep:
                records.append(record)
            elif record != records[i]:
                raise ValueError(f"Changed prediction {i}")
    report = stats(records)
    report.update(
        hits={
            k: sum(r["label"] == r["predicted"] for r in records if r["group"] == k)
            for k in (*GROUPS, "edit", "stop")
        },
        wrong_indices=[
            r["index"] for r in records if r["predicted"]["op"] != "unknown" and r["predicted"] != r["label"]
        ],
        stale=sum(r["stale"] for r in records),
        attempts=sum(r["attempted"] for r in records),
        model_calls=sum(r["model"] for r in records),
        ms=timing(times),
        with_model_ms=timing(calls),
    )
    return dict(stats=report, rows=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Expect a positive repeat count")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        g = client(mode)
        try:
            report = {name: measure(g, name, rows, args.repeats) for name, rows in groups.items()}
            for name, group in report.items():
                print(mode, name, group["stats"], flush=True)
            (args.output / (mode + ".json")).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
        finally:
            if g.adviser:
                g.adviser.pool.shutdown()


if __name__ == "__main__":
    main()
