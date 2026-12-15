"""Compare frozen, fine-tuned and character gates inside the real review dispatch."""

import argparse
import json
from functools import partial
from pathlib import Path
from unittest.mock import patch

import torch

from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round22.evaluate import Meter
from experiments.round24.data import key
from experiments.round33 import evaluate as measure
from experiments.round36 import evaluate as previous
from experiments.round37 import tune
from experiments.round37.head import HEAD, OUT
from experiments.round37.policy import classify
from experiments.round37.train import skeleton

HERE = Path(__file__).resolve().parent
HASHES = {
    "voice": "cf0758a378480fcddb6d487aaabd9b1bcabf3c95b6b1bf7e3051ca2ba3fd3bc3",
    "live": "4ddefe8792079e25af5eeb6fe8849936c5a96ebe25dee2ee1146fb23127078d3",
    "talk": "0f7b24b7d47a57f7c05e08e1a4db0715282cf4a245f17c1b52d6abf474e38203",
    "contrast": "d605ee361e9fbe3589061639721940d587febc57c73136a151eaaf4f5bad76d3",
}
SIZES = dict(voice=40, live=40, talk=40, contrast=32)
MODES = (
    "base",
    "base_off",
    "slots_open",
    "slots",
    "char",
    "cues",
    "frozen",
    "tuned",
    "frozen_open",
    "tuned_open",
    "frozen_off",
)
SELECTION = (*MODES, "spoken", "spoken_off", "spoken_frozen")


def suites():
    history = previous.suites()
    with patch.multiple(previous, HERE=HERE, HASHES=HASHES, SIZES=SIZES):
        groups = previous.suites()
    old = {key(r["text"]) for rows in history.values() for r in rows}
    seen = set()
    for split in ("train", "dev"):
        for line in (OUT / (split + ".jsonl")).read_text().splitlines():
            s = skeleton(json.loads(line)["text"])
            if s in seen:
                raise ValueError("Duplicate in training or development")
            seen.add(s)
    for rows in groups.values():
        for row in rows:
            if key(row["text"]) in old or skeleton(row["text"]) in seen:
                raise ValueError(row["text"])
    return groups


def models():
    for name in ("training.json", "tuning.json"):
        expected = json.loads((HERE / name).read_text())["sha256"]
        if name == "tuning.json":
            expected = {tune.TUNED.name: expected}
        for artifact, sha in expected.items():
            if digest(OUT / artifact) != sha:
                raise ValueError(f"Different local artifact: {artifact}")
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    frozen = HEAD.load(encoder)
    tuned = tune.load()
    return dict(
        slots_open=True,
        slots=True,
        char=HEAD.load_light(OUT / "char.json"),
        cues=HEAD.load_light(OUT / "char_cues.json"),
        frozen=frozen,
        tuned=tuned,
        frozen_open=frozen,
        tuned_open=tuned,
        frozen_off=frozen,
        spoken=True,
        spoken_off=True,
        spoken_frozen=frozen,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--old", action="store_true")
    args = p.parse_args()
    tests = suites()
    if args.old:
        tests.update(previous.suites())
    torch.set_num_threads(1)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        candidates = models()
        args.output.mkdir(parents=True, exist_ok=False)
        with (
            patch("adventure.Clock", Meter),
            patch.object(previous, "classify", classify),
            patch.object(measure, "run", partial(previous.run, models=candidates)),
        ):
            for mode in SELECTION:
                data = {
                    k: measure.measure(v, mode, adviser, args.repeats)
                    for k, v in tests.items()
                }
                for group in data.values():
                    group["stats"]["wrong_count"] = sum(
                        r["target"] != "none"
                        and r["clear"]["actual"] not in ("none", r["target"])
                        for r in group["rows"]
                    )
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(
                    mode,
                    {
                        k: [
                            r["stats"][s]
                            for s in ("hits", "wrong_count", "negative_errors", "calls")
                        ]
                        for k, r in data.items()
                    },
                    flush=True,
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
