"""Audit old client inputs, including novel negative proposals for carried food."""

import argparse
import json
import os

from adventure import Adviser
from experiments.round15.head import load_light as step_head
from experiments.round17 import history
from experiments.round17.head import load_light as edit_head
from experiments.round19.slots import load_light as role_head
from experiments.round20 import evaluate as prior
from experiments.round21 import evaluate as current
from experiments.round21.head import load_light


def run(mode="fast"):
    step, edit, role, meal = step_head(), edit_head(), role_head(), load_light()

    def toggle(game, enabled):
        game.route_steps = game.ground_pickups = game.ground_followups = True
        game.reuse_floor = game.ground_roles = game.meal_review = True
        game.step_filter = step
        game.pickup_filter = None
        game.ground_edit_filter = edit
        game.ground_slot_filter = role
        game.pending = game.ground_snapshot = game.ground_info = None
        game.meal_filter = meal if enabled and mode != "words" else None
        game.meal_words = enabled and mode == "words"
        game.fast_meals = enabled and mode in ("fast", "words")

    report = history.run(toggle=toggle)
    report["meals"] = {}
    report["meal_changes"] = []
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        for name, rows in prior.suites().items():
            results = {
                arm: current.measure(
                    adviser,
                    {} if mode == "words" else {mode: meal},
                    arm,
                    name,
                    rows,
                    1,
                    prior.items(name),
                )
                for arm in ("round20", mode)
            }
            report["meals"][name] = {
                arm: result["stats"] for arm, result in results.items()
            }
            for a, b in zip(
                results["round20"]["rows"], results[mode]["rows"], strict=True
            ):
                if a["actual"] != b["actual"]:
                    report["meal_changes"].append(
                        dict(
                            suite=name,
                            index=a["index"],
                            text=a["text"],
                            target=a["target"],
                            before=a["actual"],
                            after=b["actual"],
                        )
                    )
    finally:
        adviser.pool.shutdown()
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["fast", "light", "words"], default="fast")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(run(p.parse_args().mode), ensure_ascii=False, indent=2))
