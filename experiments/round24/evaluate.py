"""Compare bounded door requests with identical scenes, with and without scoring."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from adventure import Adviser
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY, digest
from experiments.round21.evaluate import accept_all
from experiments.round22.evaluate import Meter
from experiments.round23 import evaluate as prior
from experiments.round24 import data, head

HERE = Path(__file__).resolve().parent
HASHES = {
    "voices": "5bb5eca9babd7c9cab9e035fe92058a6fa05a0029fdc98430d3cc45051c3887a",
    "street": "5a9c5a4429042280fab330441faef1b31d412c4f4f1e4363c73a2523173d6880",
    "pressure": "10cca792dc2a761240da4354ecfd8021d1c34eb78281eb5d020e459bd9117e5d",
    "field": "93e8ebc2a02d6b21d83d94fcc5ad76f447e33664397286c3ff0444a2d24db3f6",
    "lobby": "a2ccd2ac14183920543f25d81c1ecb4fd68ec69a824a2c740fd69236bf053c77",
}
SIZES = dict(voices=160, street=160, pressure=120, field=160, lobby=160)
MODES = ("round23", "offline", "unscored", "char", "light", "only_light", "mini")
SHUT = ("+", "closed door")
OPEN = ("|", "open door")
BOOK = ("+", "a spellbook")
WALL = ("-", "wall")
MULTI = {
    (6, 3): SHUT,
    (8, 5): SHUT,
    (8, 4): OPEN,
    (7, 3): OPEN,
    (6, 4): WALL,
    (7, 5): BOOK,
    (10, 3): SHUT,
}
STREET = {(6, 4): SHUT, (8, 3): OPEN, (7, 3): BOOK, (8, 4): WALL, (10, 3): SHUT}
FIELD = {(6, 5): SHUT, (7, 3): OPEN, (8, 3): BOOK, (6, 4): WALL, (10, 3): SHUT}
SCENES = {"voices": MULTI, "street": STREET, "pressure": STREET, "field": FIELD}
SCENES["lobby"] = {
    (7, 5): SHUT,
    (6, 3): OPEN,
    (8, 4): BOOK,
    (7, 3): WALL,
    (10, 3): SHUT,
}
ACTIONS = {
    "nw": "open",
    "se": "open",
    "sw": "open",
    "e": "close",
    "n": "close",
    "w": "open",
    "ne": "close",
}


def suites():
    train = {
        data.key(text) for split in ("train", "dev") for text, _ in data.generate(split)
    }
    used = {data.key(r["text"]) for group in prior.suites().values() for r in group}
    result = {}
    for name, sha in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != sha:
            raise ValueError(name)
        rows = []
        counts = Counter()
        for i, row in enumerate(json.loads(path.read_bytes())):
            text, op, d = row["text"], row["op"], row["direction"]
            if (
                not text.isprintable()
                or not text.strip()
                or (op is None) != (d is None)
                or op
                != ({"nw": "close", "s": "open"} if name == "lobby" else ACTIONS).get(d)
            ):
                raise ValueError((name, i))
            counts[d] += 1
            k = data.key(text)
            rows.append(
                dict(
                    index=i,
                    text=text,
                    target=f"{op}:{prior.NAMES[d]}" if op else "",
                    novel=k not in train,
                    unique=k not in used,
                )
            )
            used.add(k)
        expected = (
            Counter({None: 80, "nw": 20, "se": 20, "e": 20, "n": 20})
            if name == "voices"
            else Counter({None: 80, "w": 40, "ne": 40})
        )
        if name == "lobby":
            expected = Counter({None: 80, "s": 40, "nw": 40})
        if name == "field":
            expected = Counter({None: 80, "sw": 40, "n": 40})
        if name == "pressure":
            expected = Counter({None: 120})
        if len(rows) != SIZES[name] or counts != expected:
            raise ValueError((name, counts))
        result[name] = rows
    return result


def classifiers():
    light = head.load_light()
    return dict(
        unscored=accept_all,
        char=head.load_light(head.OUT / "char.json"),
        light=light,
        only_light=light,
        mini=head.load(load_model(LEGACY, BASE).requires_grad_(False).eval()),
    )


def measure(rows, mode, adviser, repeat, name, models):
    base = "offline" if mode in ("offline", "only_light") else "current"
    result = prior.measure(
        rows,
        base,
        adviser,
        repeat,
        name,
        tiles=SCENES[name],
        door_filter=models.get(mode),
    )
    clean = [a for a in result["rows"] if a["novel"] and a["unique"]]
    result["stats"].update(
        scored=sum(a["scored"] for a in result["rows"]),
        clean=len(clean),
        clean_positive=sum(bool(a["target"]) for a in clean),
        clean_hits=sum(bool(a["target"]) and a["actual"] == a["target"] for a in clean),
        clean_misses=sum(
            bool(a["actual"]) and a["actual"] != a["target"] for a in clean
        ),
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        models = classifiers()
        with patch("adventure.Clock", Meter):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n, models)
                    for n, rows in groups.items()
                }
                for n, r in report.items():
                    print(
                        mode,
                        n,
                        {k: v for k, v in r["stats"].items() if k != "by_state"},
                        flush=True,
                    )
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
