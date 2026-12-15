"""Compare proposals and actual terminal keys, preserving the round 33 simulator."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import rest_until
from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round24.data import key
from experiments.round33 import evaluate as old
from experiments.round34.head import HEAD, OUT
from experiments.round34.policy import suggest

HERE = Path(__file__).resolve().parent
HASHES = {
    "breath": "96c1f43312d62f33f3c181e2c3081b3c011727620e5d8c4c140f8214204cd158",
    "still": "d124da42df62025c1715d4da01c88a4c9aa65974f4b1a5a464d1deeb9adce424",
    "pause": "8e8336d5eecedc222dc894297a88202f179454e13c6fd21b12c478d449010e40",
}
SIZES = {"breath": 48, "pause": 48, "still": 32}
MODES = (
    "previous",
    "previous_off",
    "gate",
    "char",
    "light",
    "light_off",
    "mini",
    "strict",
    "strict_off",
)


def suites():
    history = old.suites()
    with (
        patch.object(old, "HASHES", HASHES),
        patch.object(old, "HERE", HERE),
        patch.object(old, "SIZES", SIZES),
    ):
        tests = old.suites()
    seen = {key(row["text"]) for rows in history.values() for row in rows}
    report = json.loads((HERE / "training.json").read_text())
    for name, sha in report["sha256"].items():
        path = OUT / name
        if digest(path) != sha:
            raise ValueError(path)
        if path.suffix == ".jsonl":
            seen.update(
                key(json.loads(line)["text"]) for line in path.read_text().splitlines()
            )
    for rows in tests.values():
        for r in rows:
            if key(r["text"]) in seen:
                raise ValueError(r["text"])
    return tests


def accept(_):
    return 1.0


accept.threshold = 1.0


def measure(group, mode, adviser, models, repeats):
    if mode.startswith("strict"):
        return old.measure(group, mode, adviser, repeats)

    # Keep experimental classifiers entirely outside the playable path.
    old_trial = old.Trial
    score = models.get(mode)

    def session(**kwargs):
        nonlocal game
        t = old_trial(**kwargs)
        game = t.game
        return t

    game = None

    def compare(text):
        plan = rest_until.explicit(text)
        if not score or (plan and not plan.get("rest_error")):
            return plan
        return suggest(text, score, game.clock) or plan

    with (
        patch.object(old, "Trial", session),
        patch.object(rest_until, "parse", compare),
    ):
        return old.measure(group, mode, adviser, repeats)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--prior", action="store_true")
    args = p.parse_args()
    tests = suites()
    if args.prior:
        tests.update(old.suites())
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
        light = HEAD.load_light()
        models = dict(
            gate=accept,
            char=HEAD.load_light(OUT / "char.json"),
            light=light,
            light_off=light,
            mini=HEAD.load(encoder),
        )
        with patch("adventure.Clock", old.Meter):
            for mode in MODES:
                report = {
                    name: measure(group, mode, adviser, models, args.repeats)
                    for name, group in tests.items()
                }
                (args.output / (mode + ".json")).write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, {n: r["stats"] for n, r in report.items()}, flush=True)
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
