"""Measure the real dispatch on maps with matching doors on opposite sides."""

import argparse
import json
import unicodedata
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import door_position
from experiments.round24 import evaluate as prev

HERE = Path(__file__).parent.resolve()
HASHES = {
    "landing": "72e5b219e9c6f824b693af1edefc6309c85e03cfde94da9608bc576938ad5120",
    "corners": "da74307b568fa7e0f69587685c12a89679fb0d8d1cd310c71e48cc2611a5ab21",
    "opposite": "e2f063b075d5a8c2c62385cc3d45c2f252ee329a7cd01e89855f2806681f5e30",
}
SIZES = {"opposite": 64, "corners": 64, "landing": 48}
MODES = (
    "legacy",
    "legacy_off",
    "rules",
    "all",
    "light",
    "only_light",
    "mini",
    "tail",
    "object",
)
AXES = {(7, 3): prev.SHUT, (7, 5): prev.SHUT, (6, 4): prev.OPEN, (8, 4): prev.OPEN}
SCENES = {
    "landing": {
        (7, 3): prev.OPEN,
        (7, 5): prev.OPEN,
        (6, 4): prev.SHUT,
        (8, 4): prev.SHUT,
    },
    "opposite": AXES,
    "corners": {
        (6, 3): prev.OPEN,
        (8, 5): prev.OPEN,
        (8, 3): prev.SHUT,
        (6, 5): prev.SHUT,
    },
}
POINTS = dict(
    n=(7, 3), s=(7, 5), w=(6, 4), e=(8, 4), nw=(6, 3), ne=(8, 3), sw=(6, 5), se=(8, 5)
)


def suites():
    key = prev.data.key
    seen = {key(t) for split in ("train", "dev") for t, _ in prev.data.generate(split)}
    for gs in (prev.suites(), prev.prior.suites()):
        seen.update(key(r["text"]) for group in gs.values() for r in group)
    seen.update(
        key(s.split("\t")[1])
        for n in (27, 28, 29)
        for path in (HERE.parent / f"round{n}").glob("*.tsv")
        for s in path.read_text().splitlines()
    )
    result = {}
    for name, digest in HASHES.items():
        path = HERE / f"{name}.tsv"
        if prev.digest(path) != digest:
            raise ValueError(name)
        rows = []
        for i, line in enumerate(path.read_text().splitlines()):
            label, text = line.split("\t")
            k = key(text)
            if not k or k in seen or not text.isprintable():
                raise ValueError((name, text))
            seen.add(k)
            target = ""
            if label != "none":
                op, side = label.split(":")
                if (
                    SCENES[name][POINTS[side]]
                    != {"open": prev.SHUT, "close": prev.OPEN}[op]
                ):
                    raise ValueError(line)
                target = f"{op}:{prev.prior.NAMES[side]}"
            rows.append(dict(index=i, text=text, target=target))
        if len(rows) != SIZES[name] or 2 * sum(bool(r["target"]) for r in rows) != len(
            rows
        ):
            raise ValueError(name)
        result[name] = rows
    return result


def normalized(scorer, prefix):
    """Ablation only. Score the imperative after removing a valid relation."""

    def predict(text):
        pair = door_position.read(text)
        if not pair or not pair[1]:
            return scorer(text)
        s = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!~")
        match = next(
            m
            for pat in (door_position.HERO, door_position.TARGET, door_position.EXISTS)
            if (m := pat.match(s))
        )
        return scorer(prefix + s[match.end() :].removeprefix(","))

    predict.threshold = scorer.threshold
    return predict


def measure(rows, mode, adviser, repeats, name, models):
    offline = mode in ("legacy_off", "rules", "only_light")
    model = {"legacy": "light", "all": "unscored"}.get(mode, mode)
    baseline = mode.startswith("legacy")
    with (
        patch.object(door_position, "read", lambda _: None)
        if baseline
        else nullcontext()
    ):
        result = prev.prior.measure(
            rows,
            "offline" if offline else "current",
            adviser,
            repeats,
            name,
            tiles={**prev.SCENES, **SCENES}[name],
            door_filter=models.get(model),
        )
    rs = result["rows"]
    result["stats"].update(
        scored=sum(r["scored"] for r in rs),
        negative_keys=sum(bool(r["keys"]) and not r["target"] for r in rs),
        non_door_pending=sum(r["pending"] not in (None, "door") for r in rs),
    )
    return result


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
    adviser = prev.Adviser("mini14")
    try:
        adviser.loader.result()
        models = prev.classifiers()
        models.update(
            tail=normalized(models["light"], ""),
            object=normalized(models["light"], "门，"),
        )
        # These historical comparisons build their own inputs in normalized().
        # Supply the original sentence to every arm, even on a newer client.
        def whole(text, candidate):
            candidate.pop("score_text", None)
            return text

        with (
            patch("adventure.Clock", prev.Meter),
            patch.object(door_position, "model_input", whole),
        ):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n, models)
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
