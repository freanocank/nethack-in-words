"""Verify each archive with exactly the comparison arms in its first run."""

import argparse
import json
from pathlib import Path

from experiments.round20.snapshots import INPUTS as EARLIER
from experiments.round21.evaluate import SIZES
from experiments.verify_trials import Trials

FIRST = dict(
    blind="f4d07dd",
    challenge="f4d07dd",
    pressure="85a7fcc",
    transfer="c575ddc",
    field="d9e09f9",
    intent="efa2fde",
    voice="5417914",
)
BASIC = ("round20", "offline", "char", "light", "mini", "only_light")
EXTRA = dict(
    pressure=("guarded",),
    transfer=("guarded", "unscored"),
    field=("guarded", "unscored", "fast"),
    intent=("guarded", "unscored", "fast", "words", "only_words"),
    voice=("guarded", "unscored", "fast", "words", "only_words"),
)
FILES = (
    *EARLIER,
    "round21/model/char.json",
    "round21/model/light.json",
    "round21/model/meal.safetensors",
)
REPORT = Path(__file__).with_name("first.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.record and REPORT.exists():
        parser.error("first.json exists")
    saved = {} if args.record else json.loads(REPORT.read_bytes())["first"]
    if not args.record and set(saved) != set(FIRST):
        raise ValueError("Incomplete suite list")
    n = 0
    for name, revision in FIRST.items():
        modes = BASIC + EXTRA.get(name, ())
        t = Trials("round21", {name: revision}, modes, FILES, SIZES)
        if args.record:
            location = "initial" if name in ("blind", "challenge") else name
            saved[name] = dict(
                revision=revision, stats=t.subset(t.store / location, name)
            )
        t.verify(dict(first={name: saved[name]}))
        n += len(modes) * SIZES[name]
    if args.record:
        with REPORT.open("x") as f:
            f.write(json.dumps(dict(first=saved), ensure_ascii=False, indent=2) + "\n")
    print(f"Verified {n} total predictions.")


if __name__ == "__main__":
    main()
