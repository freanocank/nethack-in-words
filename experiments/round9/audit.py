"""Report every changed action, including newly supported cases, without changing prior gold."""

import json
import os

import inventory
from experiments.round6.evaluate import PACK
from experiments.round6.evaluate import predict as old_predict
from experiments.round7.evaluate import TRANSFER, build, verify
from experiments.round8.evaluate import fixture, predict, suites


def audit():
    game = build("mini7")
    game.portions = True
    # Give standalone commands the same visible inventory under both policies.
    changed, checked = [], 0

    def compare(name, rows, evaluate, *args):
        nonlocal checked
        for index, row in enumerate(rows):
            outcomes = []
            for enabled in (False, True):
                game.reserves = enabled
                if evaluate is old_predict:
                    game.items = inventory.parse_inventory(args[0])
                result = evaluate(game, row, *args)[0]
                outcomes.append({k: result[k] for k in ("predicted", "attempted", "stale") if k in result})
            checked += 1
            if outcomes[0] != outcomes[1]:
                changed.append(
                    dict(
                        suite=name,
                        index=index,
                        text=row["text"],
                        label=row["label"],
                        before=outcomes[0],
                        after=outcomes[1],
                    )
                )

    try:
        for name, rows in verify().items():
            compare("prior/" + name, rows, old_predict, TRANSFER if name == "transfer" else PACK)
        for name, rows in suites().items():
            compare("round8/" + name, rows, predict, *fixture(name))
    finally:
        game.adviser.pool.shutdown()
    return dict(checked=checked, changes=changed)


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
