"""Replay earlier actions and check when key help would intercept later cohorts."""

import json

import key_help
from experiments.round17 import history
from experiments.round20 import evaluate as food
from experiments.round21 import evaluate as meals
from experiments.round22 import evaluate as lists
from experiments.round23 import evaluate as doors
from experiments.round24 import evaluate as phrases
from experiments.round25.evaluate import edit, load_light, meal, role, step


def run():
    heads = (step(), edit(), role(), meal(), load_light())

    def toggle(game, enabled):
        game.route_steps = game.ground_pickups = game.ground_followups = (
            game.reuse_floor
        ) = True
        game.ground_roles = game.meal_review = game.fast_meals = game.meal_list = (
            game.door_review
        ) = True
        (
            game.step_filter,
            game.ground_edit_filter,
            game.ground_slot_filter,
            game.meal_filter,
            game.door_filter,
        ) = heads
        game.pickup_filter = game.pending = game.ground_snapshot = game.ground_info = (
            game.meal_snapshot
        ) = None
        game.key_help = enabled

    report = history.run(toggle=toggle)
    report.update(screened=0, intercepted=[])
    # All later paths take the original branch unless a key question parses.
    for module in (food, meals, lists, doors, phrases):
        for name, rows in module.suites().items():
            for row in rows:
                report["screened"] += 1
                if request := key_help.parse(row["text"]):
                    report["intercepted"].append(
                        dict(
                            suite=name,
                            text=row["text"],
                            target=row.get("target"),
                            request=request,
                        )
                    )
    return report


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
