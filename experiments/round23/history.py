"""Compare the last client with and without verified adjacent doors."""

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
from experiments.round22 import evaluate as listing


def _list_rows(adviser, rows, name, enabled, door_filter):
    with (
        patch.object(Adventure, "door_review", enabled or door_filter is not None),
        patch.object(
            Adventure,
            "door_filter",
            staticmethod(door_filter) if enabled and door_filter else None,
        ),
        patch("adventure.Clock", listing.Meter),
    ):
        return listing.measure(rows, "current", adviser, 1, name)["rows"]


def run(*, door_filter=None):
    base = "round23" if door_filter is not None else "round22"
    step, edit, role, meal = step_head(), edit_head(), role_head(), load_light()

    def toggle(g, enabled):
        g.route_steps = g.ground_pickups = g.ground_followups = True
        g.reuse_floor = g.ground_roles = g.meal_review = g.fast_meals = True
        g.step_filter = step
        g.pickup_filter = None
        g.ground_edit_filter = edit
        g.ground_slot_filter = role
        g.meal_filter = meal
        g.meal_list = True
        g.door_review = enabled or door_filter is not None
        g.door_filter = door_filter if enabled else None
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
                for mode in (base, "current"):
                    with (
                        patch.object(Adventure, "meal_list", True),
                        patch.object(
                            Adventure,
                            "door_review",
                            mode == "current" or door_filter is not None,
                        ),
                        patch.object(
                            Adventure,
                            "door_filter",
                            staticmethod(door_filter)
                            if mode == "current" and door_filter
                            else None,
                        ),
                    ):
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
                    runs[base]["rows"], runs["current"]["rows"], strict=True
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
        result["list_changes"] = []
        result["list_checked"] = 0
        for name, rows in listing.suites().items():
            old, new = (
                _list_rows(adviser, rows, name, enabled, door_filter)
                for enabled in (False, True)
            )
            for a, b in zip(old, new, strict=True):
                result["list_checked"] += 1
                if a != b:
                    result["list_changes"].append(dict(name=name, old=a, new=b))
    finally:
        adviser.pool.shutdown()
    return result


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(run(), ensure_ascii=False, indent=2))
