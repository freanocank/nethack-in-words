"""Run independently labeled utterances through the live dispatch with a blocked TTY."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import howto
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY
from experiments.round25 import evaluate as base
from experiments.round26 import evaluate as routes
from experiments.round27 import data, head

HERE = Path(__file__).resolve().parent
HASHES = {
    "newcomer": "c8e9035cadf0e3a25ebf323f5971983ad22dca2f262c22733a5bd992459beba2",
    "chat": "b4376be1c2c978aae062a1736f073cdefa71824db8c48a38300f36b29b366cdd",
    "lounge": "74be3114a110be1269aa71f8ae86eaf4dc73482ea84bdc676c8eb159665b9ea1",
    "desk": "73fbfdcb7d9e6734620182c8e680c86ca1f3ca1a71098a65224e6fd9aebd32e5",
}
SIZES = {"newcomer": 112, "chat": 84, "lounge": 56, "desk": 56}
MODES = (
    "round26",
    "offline26",
    "rules",
    "offline",
    "char",
    "mini",
    "topic",
    "only_topic",
    "combined",
    "only_combined",
    "consensus",
    "only_consensus",
    "contrast",
    "guarded",
    "only_guarded",
)


def suites():
    seen = {data.key(t) for split in data.contrasts() for t, _ in split}
    for group in (base.suites(), routes.suites()):
        seen.update(data.key(row["text"]) for rows in group.values() for row in rows)
    groups = {}
    for name, sha in HASHES.items():
        path = HERE / f"{name}.tsv"
        if base.digest(path) != sha:
            raise ValueError(name)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            label, text = line.split("\t")
            topic, _, side = label.partition(":")
            topic = None if topic == "none" else topic
            d = side or None
            k = data.key(text)
            if (
                not k
                or k in seen
                or not text.isprintable()
                or (d and topic not in ("move", "close", "open"))
            ):
                raise ValueError((name, text))
            seen.add(k)
            rows.append(
                dict(
                    index=i,
                    text=text,
                    topic=topic,
                    direction=d,
                    expected=base.sequence(topic, d) if topic else None,
                )
            )
        if len(rows) != SIZES[name] or sum(bool(r["topic"]) for r in rows) * 2 != len(
            rows
        ):
            raise ValueError(name)
        groups[name] = rows
    return groups


def classifiers():
    enc = load_model(LEGACY, BASE).requires_grad_(False).eval()
    topic = head.load("topic")
    contrast = head.load("contrast")
    return dict(
        rules=howto.rules,
        offline=howto.rules,
        char=head.load(),
        mini=head.load("mini", encoder=enc),
        topic=topic,
        only_topic=topic,
        combined=howto.combine(topic),
        only_combined=howto.combine(topic),
        consensus=howto.consensus(topic),
        only_consensus=howto.consensus(topic),
        contrast=contrast,
        guarded=howto.consensus(contrast),
        only_guarded=howto.consensus(contrast),
    )


def measure(rows, mode, adviser, repeats, name, guides):
    original = base.Trial

    def trial():
        t = original()
        t.game.guide = guides.get(mode)
        return t

    config = (
        "offline"
        if mode
        in (
            "offline26",
            "offline",
            "only_topic",
            "only_combined",
            "only_consensus",
            "only_guarded",
        )
        else "current"
    )
    with patch.object(base, "Trial", trial):
        result = base.measure(rows, config, adviser, repeats, name)
    result["stats"]["handled"] = sum(
        bool(r["topic"]) and r["prediction"]["op"] == "help" for r in result["rows"]
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    groups = suites()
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
