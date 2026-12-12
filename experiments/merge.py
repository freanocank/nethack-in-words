"""Create a separate training set from explicitly reviewed examples. Never touch the fixed test file."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import actions
from experiments.pilot import ITEMS, OUT, VIEWS, key

INPUTS = set(ITEMS) | set(VIEWS) | {"open", "close", "search", "wait", "move", "unknown"}


def eligible(text, label):
    op = label["op"]
    return (
        op in INPUTS
        and label.get("count", 1) <= 5
        and (op not in ("open", "close") or "direction" in label)
        and (op not in ITEMS or "target" in label)
        and ("target" not in label or op in ITEMS and label["target"] in text)
        and len(text) <= 60
    )


def merge(train, test, examples):
    blocked = {key(r["text"]) for r in test}
    counts = Counter()
    groups = defaultdict(list)
    output = {key(r["text"]): r for r in train}
    if blocked.intersection(output):
        raise ValueError("基础训练集和测试集有重叠。")
    for row in examples:
        try:
            if row["schema"] != actions.SCHEMA or row["review"] not in ("accepted", "corrected"):
                raise ValueError()
            text = row["text"]
            if not isinstance(text, str) or not actions.is_utterance(text):
                raise ValueError()
            label = actions.validate(row["label"])
        except (TypeError, KeyError, ValueError):
            counts["invalid"] += 1
            continue
        k = key(text)
        if k in blocked:
            counts["held_out"] += 1
        elif not eligible(text, label):
            counts["outside_pilot"] += 1
        else:
            groups[k].append(dict(text=text, label=label))
    for k, rows in groups.items():
        if any(r["label"] != rows[0]["label"] for r in rows) or (
            k in output and output[k]["label"] != rows[0]["label"]
        ):
            counts["conflicts"] += len(rows)
            continue
        if k in output:
            counts["duplicates"] += len(rows)
            continue
        output[k] = rows[0]
        counts["added"] += 1
        counts["duplicates"] += len(rows) - 1
    return list(output.values()), dict(counts)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reviews", type=Path)
    source = ap.parse_args().reviews
    merged, stats = merge(read(OUT / "train.jsonl"), read(OUT / "test.jsonl"), read(source))
    path = OUT / "augmented.jsonl"
    if source.resolve() == path.resolve():
        ap.error("请指定导出的标注文件。")
    import random

    random.Random(721).shuffle(merged)
    with path.open("w", encoding="utf-8") as dest:
        for row in merged:
            dest.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(stats, len(merged), path)
