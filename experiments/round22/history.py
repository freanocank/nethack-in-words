"""Exercise previous inputs with no active food listing."""

import json
import os
from unittest.mock import patch

from adventure import Adventure, Adviser
from experiments.round15.head import load_light as step_head
from experiments.round17 import history
from experiments.round17.head import load_light as edit_head
from experiments.round19.slots import load_light as role_head
from experiments.round20 import evaluate as previous
from experiments.round21 import evaluate as current
from experiments.round21.head import load_light


def run():
    step, edit, role, meal = step_head(), edit_head(), role_head(), load_light()

    def toggle(g, enabled):
        g.route_steps = g.ground_pickups = g.ground_followups = True
        g.reuse_floor = g.ground_roles = g.meal_review = g.fast_meals = True
        g.step_filter = step
        g.pickup_filter = None
        g.ground_edit_filter = edit
        g.ground_slot_filter = role
        g.meal_filter = meal
        g.meal_list = enabled
        g.pending = g.ground_snapshot = g.ground_info = g.meal_snapshot = None

    result = history.run(toggle=toggle)
    result.update(meals={}, meal_changes=[])
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        for module in (previous, current):
            for name, rows in module.suites().items():
                pack = (
                    previous.items(name) if module is previous else current.pack(name)
                )
                runs = {}
                for mode in ("round21", "current"):
                    with patch.object(Adventure, "meal_list", mode == "current"):
                        runs[mode] = current.measure(
                            adviser, {"fast": meal}, "fast", name, rows, 1, pack
                        )
                result["meals"][name] = {
                    mode: {
                        k: d["stats"][k]
                        for k in ("hits", "wrong", "false_accept", "calls")
                    }
                    for mode, d in runs.items()
                }
                for a, b in zip(
                    runs["round21"]["rows"], runs["current"]["rows"], strict=True
                ):
                    if a["actual"] != b["actual"] or a["prediction"] != b["prediction"]:
                        result["meal_changes"].append(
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
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(run(), ensure_ascii=False, indent=2))
