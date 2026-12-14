"""Run independently labeled utterances through the live dispatch with a blocked TTY."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import howto
from experiments.round27 import evaluate as prev
from experiments.round27 import head
from experiments.round28 import data, model

HERE = Path(__file__).resolve().parent
HASHES = {
    "returning": "10bda28b715eb1845924b427a127f5bb2d8f13214f897b0a38babd9f30d704bf",
    "short": "0c898c4fb34851f84ebbfff8a2fdc9035c822a8d47d0c3e466c558b5ce00061c",
    "lost": "8f3539a6486ec4a8fb41cd5068f04b5b874ec3dd516a7054b246b2aacc8e3b64",
    "tickets": "feb8c6a2cddc0c40570c50e76f58dd469a3e5dc69a5e6c98edafbc27b7eed4d4",
}
SIZES = {"lost": 84, "tickets": 56, "short": 56, "returning": 56}
MODES = (
    "round27",
    "offline27",
    "rules",
    "plain",
    "raw",
    "agree",
    "dual",
    "only_dual",
    "safe",
    "only_safe",
    "checked",
    "only_checked",
)
base = prev.base


def suites():
    seen = {data.earlier.key(t) for split in data.splits() for t, _ in split}
    history = prev.suites()
    seen.update(data.earlier.key(r["text"]) for rows in history.values() for r in rows)
    with patch.multiple(prev, HERE=HERE, SIZES=SIZES, HASHES=HASHES):
        groups = prev.suites()
    for rows in groups.values():
        for r in rows:
            if data.earlier.key(r["text"]) in seen:
                raise ValueError(r["text"])
    return groups


def classifiers():
    old = howto.consensus(head.load("contrast"))
    dual = model.load()
    return dict(
        round27=old,
        offline27=old,
        rules=howto.rules,
        plain=model.load(model.OUT.parent / "plain" / "dual.json"),
        raw=model.load(mode="raw"),
        agree=model.load(mode="agree"),
        dual=dual,
        only_dual=dual,
        safe=model.load(mode="safe"),
        only_safe=model.load(mode="safe"),
        checked=model.load(mode="checked"),
        only_checked=model.load(mode="checked"),
    )


def measure(rows, mode, adviser, repeats, name, guides):
    arm = (
        "offline26"
        if mode in ("offline27", "rules", "only_dual", "only_safe", "only_checked")
        else "round26"
    )
    return prev.measure(rows, arm, adviser, repeats, name, {arm: guides[mode]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    groups = prev.suites() if args.history else suites()
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    adviser = base.Adviser("mini14")
    try:
        adviser.loader.result()
        guides = classifiers()
        with patch("adventure.Clock", base.Meter):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n, guides)
                    for n, rows in groups.items()
                }
                for n, r in report.items():
                    print(mode, n, r["stats"], flush=True)
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
