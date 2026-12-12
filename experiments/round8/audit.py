"""Re-run the entire round-seven suite and show every changed prediction without editing gold."""

import json
import os

from experiments.round6.evaluate import PACK, predict
from experiments.round7.evaluate import TRANSFER, build, verify


def audit():
    groups = verify()
    game = build("mini7")
    changed = []
    try:
        for name, rows in groups.items():
            for index, row in enumerate(rows):
                outcomes = []
                for enabled in (False, True):
                    game.portions = enabled
                    result, _, _ = predict(game, row, TRANSFER if name == "transfer" else PACK)
                    outcomes.append(result)
                if outcomes[0] != outcomes[1]:
                    changed.append(
                        dict(
                            suite=name,
                            index=index,
                            text=row["text"],
                            gold=row["label"],
                            before=outcomes[0],
                            after=outcomes[1],
                        )
                    )
    finally:
        game.adviser.pool.shutdown()
    return dict(checked=sum(map(len, groups.values())), changed=changed)


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
