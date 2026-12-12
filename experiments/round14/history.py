"""Measure changes on all earlier tasks with the same non-route mini7 weights."""

import json
from collections import Counter

import route_words
from experiments.round7.evaluate import build
from experiments.round11 import evaluate as glances
from experiments.round13 import evaluate as locations
from experiments.round13.history import groups as previous
from experiments.round13.history import replay


def groups():
    yield from previous()
    tests = locations.suites()
    tests["unsupported"] = json.loads(
        (locations.HERE / "unsupported.json").read_bytes()
    )
    for name, rows in tests.items():
        yield (
            "round13/" + name,
            [
                {
                    "text": r["text"],
                    "label": None
                    if r["target"] == "stop"
                    else {"op": "locate", "target": r["target"]},
                }
                for r in rows
            ],
            glances.predict,
            (),
        )


def audit(model="mini7"):
    game = build("mini7")
    if model != "mini7":
        from adventure import Adviser

        game.adviser.pool.shutdown()
        game.adviser = Adviser(model)
        game.adviser.loader.result()
    game.portions = game.reserves = game.revisions = game.glances = True
    counts = Counter(
        checked=0,
        called_understand=0,
        unlabeled=0,
        matched=0,
        paths=0,
        prediction_changes=0,
        regressed=0,
        improved=0,
    )
    findings = []
    try:
        for suite, rows, evaluate, args in groups():
            for index, row in enumerate(rows):
                label = row["label"]
                game.routes = False
                before = replay(game, row, evaluate, args, True)
                game.routes = True
                after = replay(game, row, evaluate, args, True)
                match = route_words.parse(row["text"])
                changed = before["predicted"] != after["predicted"]
                path = after.get("understand", {}).get("op") == "path"
                counts["checked"] += 1
                counts["called_understand"] += "understand" in after
                counts["unlabeled"] += label is None
                counts["matched"] += bool(match)
                counts["paths"] += path
                counts["prediction_changes"] += changed
                if label and changed:
                    counts["regressed"] += before["predicted"] == label
                    counts["improved"] += after["predicted"] == label
                if match or before != after:
                    findings.append(
                        dict(
                            suite=suite,
                            index=index,
                            text=row["text"],
                            label=label,
                            before=before,
                            after=after,
                        )
                    )
    finally:
        game.adviser.pool.shutdown()
    if counts["checked"] != 3911 or counts["unlabeled"] != 478:
        raise ValueError(counts)
    return dict(counts=counts, findings=findings)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=("mini7", "mini14"), default="mini7")
    print(json.dumps(audit(parser.parse_args().model), ensure_ascii=False, indent=2))
