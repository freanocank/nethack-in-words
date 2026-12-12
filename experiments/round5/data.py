"""Frozen splits and the offline action vocabulary for the 36-action experiment."""

import hashlib
import json
from collections import Counter
from pathlib import Path

import actions
from experiments.pilot import key
from experiments.round4 import pairs

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / ".local/round5"
BASE = pairs.BASE
LEGACY = BASE.with_name("frozen.safetensors")
EXTRA = (
    "puton",
    "remove",
    "rub",
    "inspect",
    "stash",
    "retrieve",
    "drop_some",
    "talk",
    "pray",
    "balance",
    "sack_contents",
    "discoveries",
    "wipe",
    "pay",
    "sit",
    "loot",
)
OBJECTS = frozenset(EXTRA) & actions.TARGETED
VIEWS = frozenset(["balance", "sack_contents", "inspect", "discoveries"])
HASHES = {
    "blind": "ece3410b00e3744511a2691daa40b7cb4a0b9c0adb085d00152460a256850c41",
    "challenge": "2a6ce36ca9975a7d654205fdcb82d05d4951528f879af5aa76e98376530a5c05",
}

# These were intentionally out of scope for the old 20-action classifier.
# Audit individual legacy negatives rather than inferring labels from a parser.
REVIEWED = {
    ("puton", "戒指"): ("戴上戒指", "我想戴上戒指就行"),
    ("remove", "项链"): ("摘下项链", "给我摘下项链好了"),
    ("remove", "左手的戒指"): ("帮忙把左手的戒指摘了吧", "把左手的戒指摘了"),
    ("stash", "食物"): ("将食物放到麻袋里", "我想将食物放到麻袋里"),
    ("inspect", "药水"): ("查看这一瓶药水",),
    ("inspect", "口粮"): ("我想看口粮有几份",),
    ("sack_contents", ""): ("看麻袋里还剩什么", "告诉我看麻袋里还剩什么？"),
    ("balance", ""): ("查查商店里的欠款", "给我查查商店里的欠款。"),
    ("pay", ""): ("还钱", "麻烦你还钱就行", "给店主付账"),
    ("loot", ""): ("打开地上的木箱", "先打开地上的木箱就行"),
}


def revise(rows):
    by_text = {row["text"]: row for row in rows}
    for (op, target), examples in REVIEWED.items():
        for text in examples:
            row = by_text[text]
            if row["label"] != {"op": "unknown"} or target not in text:
                raise ValueError("Legacy supervision changed")
            row["label"] = actions.validate(dict(op=op, target=target) if target else dict(op=op))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def suite(name):
    if name == "previous":
        from experiments.round4.public_eval import regression

        return regression()
    path = HERE / (name + ".json")
    if digest(path) != HASHES[name]:
        raise ValueError(f"Sealed evaluation changed: {name}")
    rows = json.loads(path.read_bytes())
    for i, row in enumerate(rows):
        text, group, label = row["text"], row["group"], actions.validate(row["label"])
        op = label["op"]
        if (
            not actions.is_utterance(text)
            or label.get("target", "") not in text
            or group != ("stop" if op == "unknown" else "new" if op in EXTRA else "core")
        ):
            raise ValueError(f"Inconsistent case {name} {i}")
    return rows


def reserved():
    blocked = pairs.exclusions()
    for name in HASHES:
        for i, row in enumerate(suite(name)):
            k = key(row["text"])
            if k in blocked:
                raise ValueError(f"Historical overlap in {name} {i}")
            blocked.add(k)
    return blocked


def prepare(out):
    """Exclude all previous tests and both sealed sets before any gradient update."""
    from experiments.round5.phrases import generate

    meta = json.loads(LEGACY.with_suffix(".json").read_bytes())
    if digest(BASE) != meta["sha256_train"] or digest(LEGACY) != meta["sha256_weights"]:
        raise ValueError("Second-round corpus or weights changed")
    blocked = reserved()
    rows = pairs.read(BASE)
    revise(rows)
    known = {key(row["text"]): row["label"] for row in rows}
    if known.keys() & blocked or len(known) != len(rows):
        raise ValueError("The base corpus contains evaluation data or duplicates")
    counts, omitted = Counter(), Counter()
    for example in generate():
        text, label = example["text"].strip(), actions.validate(example["label"])
        k = key(text)
        op = label["op"]
        if (
            not actions.is_utterance(text)
            or op not in (*EXTRA, "unknown")
            or (op in OBJECTS and (not label.get("target") or label["target"] not in text))
            or (op == "talk" and "direction" not in label)
        ):
            raise ValueError(f"Invalid training row {text}")
        if k in blocked:
            omitted["reserved"] += 1
        elif k in known:
            omitted["duplicate" if known[k] == label else "conflict"] += 1
        else:
            rows.append(dict(text=text, label=label))
            counts[op] += 1
            known[k] = label
    if set(counts) != {*EXTRA, "unknown"} or omitted["conflict"]:
        raise ValueError(f"Missing classes or conflicts: {counts}, {omitted}")
    out.mkdir(exist_ok=True, parents=True)
    path = out / "train.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    report = dict(rows=len(rows), added=dict(counts), omitted=dict(omitted), sha256=digest(path))
    (out / "corpus.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report, flush=True)
    return rows
