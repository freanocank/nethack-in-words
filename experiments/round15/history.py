"""Compare earlier inputs with step support off and on, including unlabelled cases."""

import json
from collections import Counter

import actions
from adventure import Adviser
from experiments.round7.evaluate import build
from experiments.round13.history import replay
from experiments.round14 import evaluate as routes
from experiments.round14.history import groups
from experiments.round15.head import load_light


def switch(game, enabled):
    game.route_steps = enabled


def audit(toggle=switch):
    counts = Counter(
        checked=0, unlabeled=0, changed=0, regressed=0, improved=0, steps=0
    )
    findings = []

    def record(suite, index, text, label, before, after):
        counts["checked"] += 1
        counts["unlabeled"] += label is None
        counts["steps"] += after["op"] == "route_step"
        if before != after:
            counts["changed"] += 1
            counts["regressed"] += before == label
            counts["improved"] += after == label
            findings.append(
                dict(
                    suite=suite,
                    index=index,
                    text=text,
                    label=label,
                    before=before,
                    after=after,
                )
            )

    game = build("mini7")
    game.adviser.pool.shutdown()
    game.adviser = Adviser("mini14")
    game.step_filter = load_light()
    try:
        game.adviser.loader.result()
        game.portions = game.reserves = game.revisions = game.glances = game.routes = (
            True
        )
        for suite, rows, evaluate, args in groups():
            for i, row in enumerate(rows):
                toggle(game, False)
                old = replay(game, row, evaluate, args, True)
                toggle(game, True)
                new = replay(game, row, evaluate, args, True)
                record(
                    suite,
                    i,
                    row["text"],
                    row["label"],
                    old["predicted"],
                    new["predicted"],
                )
    finally:
        game.adviser.pool.shutdown()

    game = routes.client("recover")
    game.step_filter = load_light()
    try:
        for suite, rows in routes.suites().items():
            toggle(game, False)
            old = routes.measure(game, rows, 1)["rows"]
            toggle(game, True)
            new = routes.measure(game, rows, 1)["rows"]
            for i, (a, b) in enumerate(zip(old, new)):
                label = (
                    dict(op="path", target=a["target"])
                    if a["target"] != "stop"
                    else None
                )
                record(
                    "round14/" + suite,
                    i,
                    a["text"],
                    label,
                    actions.normalize(a["intent"]),
                    actions.normalize(b["intent"]),
                )
    finally:
        game.adviser.pool.shutdown()
    if counts["checked"] != 4711 or counts["unlabeled"] != 958:
        raise ValueError(counts)
    return dict(counts=counts, findings=findings)


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
