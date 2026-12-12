"""Compare public predictions on 5,771 historical cases with meal review off and on."""

import json
import os

from experiments.round15.head import load_light as step_head
from experiments.round17 import history
from experiments.round17.head import load_light as edit_head
from experiments.round19.slots import load_light as slot_head


def run():
    # Match the R19 trial launcher on both sides. This replay has no live TTY.
    stepping, editing, slots = step_head(), edit_head(), slot_head()

    def toggle(game, enabled):
        game.route_steps = game.ground_pickups = True
        game.ground_followups = game.reuse_floor = game.ground_roles = True
        game.step_filter = stepping
        game.pickup_filter = None
        game.ground_edit_filter = editing
        game.ground_slot_filter = slots
        game.pending = game.ground_snapshot = game.ground_info = None
        game.meal_review = enabled

    return history.run(toggle=toggle)


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(run(), ensure_ascii=False, indent=2))
