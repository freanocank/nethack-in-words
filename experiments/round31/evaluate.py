"""Compare scoring a guarded relative request with and without its position."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from experiments.round30 import evaluate as last

prev = last.prev
HERE = Path(__file__).resolve().parent
HASHES = {
    "latch": "624d19e421911ddc282e6e97a1517f4f53b94833bb11a7f920d72f562e65b207",
    "hinge": "dd5e731675e5c8eef04ac4f4ab09b69b0613158836698e09557bb2d2087f5a1f",
}
SCENES = {"latch": last.AXES, "hinge": last.SCENES["corners"]}
SIZES = {"latch": 48, "hinge": 48}
MODES = ("only_light", "rules", "light", "mini", "all", "tail", "object")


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
    args = parser.parse_args()
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = prev.Adviser("mini14")
    try:
        adviser.loader.result()
        models = prev.classifiers()
        models.update(
            tail=last.normalized(models["light"], ""),
            object=last.normalized(models["light"], "门，"),
        )
        with patch("adventure.Clock", prev.Meter), patch.dict(last.SCENES, SCENES):
            for mode in MODES:
                report = {
                    name: last.measure(rows, mode, adviser, args.repeats, name, models)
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
