"""Compare scoring a guarded relative request with and without its position."""

import argparse
import json
import re
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import door_position
from experiments.round30 import evaluate as last

prev = last.prev
HERE = Path(__file__).resolve().parent
HASHES = {
    "latch": "624d19e421911ddc282e6e97a1517f4f53b94833bb11a7f920d72f562e65b207",
    "hinge": "dd5e731675e5c8eef04ac4f4ab09b69b0613158836698e09557bb2d2087f5a1f",
    "porch": "0e39d2e0ca0e6f9872918e983e2894e9dd7788db63719f5e23a7f8bad57c0120",
}
SCENES = {
    "latch": last.AXES,
    "hinge": last.SCENES["corners"],
    "porch": last.SCENES["landing"],
}
SIZES = {"latch": 48, "hinge": 48, "porch": 64}
MODES = (
    "only_light",
    "rules",
    "light",
    "mini",
    "all",
    "tail",
    "object",
    "previous",
    "previous_off",
)


def original(text, candidate):
    candidate.pop("score_text", None)
    return text


def measure(rows, mode, adviser, repeats, name, models):
    with ExitStack() as stack:
        if mode in ("previous", "previous_off"):
            old_target = re.compile(door_position.TARGET.pattern.removeprefix("有?"))
            stack.enter_context(patch.object(door_position, "TARGET", old_target))
        if mode not in ("object", "only_light"):
            stack.enter_context(patch.object(door_position, "model_input", original))
        use = {"previous": "light", "previous_off": "rules", "object": "light"}.get(
            mode, mode
        )
        return last.measure(rows, use, adviser, repeats, name, models)


def suites():
    key = prev.data.key
    used = {key(r["text"]) for group in last.suites().values() for r in group}
    used.update(
        key(s.split("\t")[1]) for s in (last.HERE / "look.tsv").read_text().splitlines()
    )
    with patch.multiple(last, HERE=HERE, HASHES=HASHES, SIZES=SIZES, SCENES=SCENES):
        groups = last.suites()
    for group in groups.values():
        for r in group:
            if key(r["text"]) in used:
                raise ValueError(r["text"])
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    groups = {**prev.suites(), **last.suites()} if args.history else suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = prev.Adviser("mini14")
    try:
        adviser.loader.result()
        models = prev.classifiers()
        models.update(
            tail=last.normalized(models["light"], ""),
        )
        with patch("adventure.Clock", prev.Meter), patch.dict(last.SCENES, SCENES):
            for mode in MODES:
                report = {
                    name: measure(rows, mode, adviser, args.repeats, name, models)
                    for name, rows in groups.items()
                }
                for name, r in report.items():
                    print(mode, name, r["stats"], flush=True)
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
