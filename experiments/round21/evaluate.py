"""Check direct meal proposals, including unseen wording after food-name masking."""

import argparse
import json
import os
from pathlib import Path

import inventory
from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round20 import evaluate as prior
from experiments.round21 import data, head
from meal_words import NAME

HERE = Path(__file__).resolve().parent
HASHES = {
    "voice": "f6451e1c603d3c56aca89697ee67417a321d43a753ff5a1814a70807e7dcb127",
    "intent": "838bb5265aacbb8f8a431f882d931eb9baf01f63b9a13a9e12c0bec9c758d6dc",
    "field": "c53aea679aa1ad852937eb052ebe68542f7dad220f1470bad5a1b395445da899",
    "transfer": "80319d892510ccdee54f4b284a3d71e199217829122765b99ecb148e91a0c5c9",
    "pressure": "fce9dcbc25dd83610b17b392496556ad0bb3db98e14f3d1315d07a8d4af87a15",
    "blind": "3f1b2984973ca68699fa84b533ee7900186e942b7ee6a5dd9e6fb2f57b1d8319",
    "challenge": "d9644206364fbe68f9f8f47d354fc33b2463f49a57d4e39760d2404db78bffca",
}
PACKS = {
    "voice": "d - 3 uncursed food rations\ne - 2 uncursed pears\nf - 2 uncursed bananas",
    "intent": "d - 2 uncursed food rations\ne - 2 uncursed apples\nf - 2 uncursed carrots",
    "field": "d - 3 uncursed food rations\ne - 2 uncursed fortune cookies\nf - 2 uncursed bananas",
    "transfer": "d - 3 uncursed carrots\ne - 2 uncursed oranges\nf - an uncursed pear",
    "pressure": "d - 2 uncursed food rations\ne - an apple\nf - 4 uncursed carrots",
    "blind": "d - 3 uncursed pears\ne - 2 uncursed bananas\nf - 3 uncursed food rations",
    "challenge": "d - 2 uncursed apples\ne - 3 uncursed food rations\nf - 2 uncursed fortune cookies",
}
SIZES = dict.fromkeys(HASHES, 120)
MODES = (
    "round20",
    "offline",
    "guarded",
    "unscored",
    "char",
    "light",
    "mini",
    "only_light",
    "fast",
    "words",
    "only_words",
)


def pack(name):
    return inventory.parse_inventory("Comestibles\n" + PACKS[name] + "\n(end)")


def suites():
    seen = {key(r["text"]) for group in prior.suites().values() for r in group}
    train = {
        data._key(text)
        for split in ("train", "dev")
        for text, _ in data.generate(split)
    }
    result = {}
    for name, sha in HASHES.items():
        f = HERE / f"{name}.json"
        if digest(f) != sha:
            raise ValueError(name)
        items = pack(name)
        if any("uncursed" in i["name"] for i in items):
            raise ValueError(name)
        rows = []
        for i, (text, target) in enumerate(json.loads(f.read_bytes())):
            if (
                key(text) in seen
                or not text.isprintable()
                or not text.strip()
                or target is not None
                and len(inventory.candidates(items, "eat", target)) != 1
            ):
                raise ValueError((name, i))
            seen.add(key(text))
            masked = data._key(NAME.sub("食材", text))
            rows.append(
                dict(index=i, text=text, target=target, novel=masked not in train)
            )
        if len(rows) != SIZES[name] or sum(bool(r["target"]) for r in rows) != (
            0 if name == "pressure" else 60
        ):
            raise ValueError(name)
        result[name] = rows
    return result


def accept_all(_text):
    """Rules alone on bounded candidates, with no classifier discrimination."""
    return 1.0


accept_all.threshold = 1.0


def heads():
    light = head.load_light()
    return dict(
        unscored=accept_all,
        char=head.load_light(head.OUT / "char.json"),
        light=light,
        only_light=light,
        fast=light,
        mini=head.load(load_model(LEGACY, BASE).requires_grad_(False).eval()),
    )


def measure(adviser, models, mode, name, rows, repeats, items=None):
    offline = mode in ("offline", "only_light", "only_words")
    report = prior.measure(
        "offline" if offline else "mini14",
        adviser,
        name,
        rows,
        repeats,
        pack=items if items is not None else pack(name),
        scorer=models.get(mode),
        check_spans=mode == "guarded",
        fast=mode in ("fast", "words", "only_words"),
        words=mode in ("words", "only_words"),
    )
    records = report["rows"]
    fresh = [r for r in records if r.get("novel")]
    report["stats"].update(
        selected=sum(bool(r.get("selected")) for r in records),
        novel_positive=sum(bool(r["target"]) for r in fresh),
        novel_negative=sum(not r["target"] for r in fresh),
        novel_hit=sum(bool(r["target"]) and r["target"] == r["actual"] for r in fresh),
        novel_error=sum(
            bool(r["actual"]) and r["target"] != r["actual"] for r in fresh
        ),
    )
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("positive repeats required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        models = heads()
        for mode in MODES:
            report = {
                name: measure(adviser, models, mode, name, rows, args.repeats)
                for name, rows in tests.items()
            }
            for name, r in report.items():
                print(
                    mode,
                    name,
                    *[
                        r["stats"][k]
                        for k in (
                            "hits",
                            "false_accept",
                            "wrong",
                            "selected",
                            "novel_positive",
                            "novel_hit",
                            "novel_error",
                            "ms",
                        )
                    ],
                    flush=True,
                )
            (args.output / f"{mode}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
