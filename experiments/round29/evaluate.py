"""Run independently labeled utterances through the live dispatch with a blocked TTY."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import howto
from experiments.round28 import evaluate as prev
from experiments.round29 import data, model, positions

HERE = Path(__file__).resolve().parent
HASHES = {
    "bearings": "80b4c382763d9128854e5c6b711f55d9c71eb586cdb856e9b951fd6e9ba340eb",
    "shift": "292d8360e587caaf4442e6875e8e377d8e345776cae0937f3047fe772db70711",
    "camp": "83593a88451eb2cf0a9c92bf42f42bc7a386d97851de8116d6a153b1266ac147",
    "field": "5c4eaf21d528535df436881c2fbd02e0025b7199746fffe7369724fec75196d2",
}
SIZES = {"field": 84, "camp": 56, "shift": 56, "bearings": 48}
MODES = (
    "round28",
    "offline28",
    "rules",
    "loose",
    "weights",
    "filtered28",
    "full",
    "context",
    "only_context",
    "reviewed",
    "only_reviewed",
    "backup",
    "only_backup",
    "single",
    "only_single",
    "positions",
    "only_positions",
)
base = prev.base


def suites():
    seen = {data.key(t) for split in data.splits() for t, _ in split}
    for old in (prev.suites(), prev.prev.suites()):
        seen.update(data.key(r["text"]) for rows in old.values() for r in rows)
    with patch.multiple(prev.prev, HERE=HERE, SIZES=SIZES, HASHES=HASHES):
        groups = prev.prev.suites()
    for rows in groups.values():
        for r in rows:
            if data.key(r["text"]) in seen:
                raise ValueError(r["text"])
    return groups


def classifiers():
    old = model.old.load(mode="checked")
    context = model.load()
    return dict(
        round28=old,
        offline28=old,
        rules=howto.rules,
        loose=model.old.load(mode="checked", cutoffs={"scope": 0.70}),
        weights=model.old.load(model.WEIGHTS, mode="checked"),
        filtered28=model.load(model.old.WEIGHTS),
        full=model.load(use_focus=False),
        context=context,
        only_context=context,
        reviewed=model.reviewed(),
        only_reviewed=model.reviewed(),
        backup=model.reviewed(fallback=True),
        only_backup=model.reviewed(fallback=True),
        single=model.single(),
        only_single=model.single(),
        positions=positions.load(),
        only_positions=positions.load(),
    )


def measure(rows, mode, adviser, repeats, name, guides):
    arm = (
        "offline26"
        if mode
        in (
            "offline28",
            "rules",
            "only_context",
            "only_reviewed",
            "only_backup",
            "only_single",
            "only_positions",
        )
        else "round26"
    )
    return prev.prev.measure(rows, arm, adviser, repeats, name, {arm: guides[mode]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    groups = {**prev.suites(), **prev.prev.suites()} if args.history else suites()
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
