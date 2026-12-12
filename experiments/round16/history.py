"""Replay earlier Chinese labels with and without the named ground pickup layer."""

import json

from adventure import Adviser
from experiments.round15 import evaluate as steps
from experiments.round15.history import audit
from experiments.round16.head import load_light


def run():
    head = load_light()

    def toggle(game, enabled):
        game.route_steps = True
        game.pickup_filter = head if enabled else None
        game.ground_pickups = enabled

    report = audit(toggle)
    stats = report["counts"]
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        game = steps.client("light", {"mini14": adviser})
        for name, rows in steps.suites().items():
            toggle(game, False)
            old = steps.measure(game, rows, 1, "light")["rows"]
            toggle(game, True)
            new = steps.measure(game, rows, 1, "light")["rows"]
            for i, (a, b) in enumerate(zip(old, new, strict=True)):
                prior = a["prediction"]
                after = b["prediction"]
                label = {"op": "route_step"} if a["target"] == "step" else None
                stats["checked"] += 1
                stats["unlabeled"] += label is None
                stats["steps"] += after["op"] == "route_step"
                if prior != after:
                    stats["changed"] += 1
                    stats["regressed"] += label == prior
                    stats["improved"] += label == after
                    report["findings"].append(
                        dict(
                            suite="round15/" + name,
                            index=i,
                            text=a["text"],
                            label=label,
                            before=prior,
                            after=after,
                        )
                    )
    finally:
        adviser.pool.shutdown()
    return report


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
