"""Replay previous actions with the latest door scorer as the only difference."""

import json
from unittest.mock import patch

from adventure import Adviser
from experiments.round23 import evaluate, history
from experiments.round24.head import load_light


def run():
    score = load_light()
    result = history.run(door_filter=score)
    result["doors"] = {}
    result["door_changes"] = []
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", evaluate.Meter):
            for name, rows in evaluate.suites().items():
                arms = {
                    k: evaluate.measure(
                        rows, "current", adviser, 1, name, door_filter=m
                    )
                    for k, m in (("prior", None), ("light", score))
                }
                result["doors"][name] = {k: v["stats"] for k, v in arms.items()}
                for a, b in zip(
                    arms["prior"]["rows"], arms["light"]["rows"], strict=True
                ):
                    if a["actual"] != b["actual"] or a["prediction"] != b["prediction"]:
                        result["door_changes"].append(
                            dict(
                                name=name,
                                index=a["index"],
                                text=a["text"],
                                target=a["target"],
                                before=a["actual"],
                                after=b["actual"],
                                prior=a["prediction"],
                                current=b["prediction"],
                            )
                        )
    finally:
        adviser.pool.shutdown()
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
