"""Replay 5,771 previous cases without a floor list or pending pickup."""

import json
import os
from collections import Counter

from adventure import Adviser
from experiments.round15 import evaluate as steps
from experiments.round15.head import load_light as step_head
from experiments.round16 import evaluate as pickups
from experiments.round16.history import audit
from experiments.round17 import head


def run(*, toggle=None):
    if toggle is None:
        editing = head.load_light()
        stepping = step_head()

        def configure(game, enabled):
            game.route_steps = game.ground_pickups = True
            game.step_filter = stepping
            game.pickup_filter = None
            game.pending = game.ground_snapshot = game.ground_info = None
            game.ground_followups = enabled
            game.ground_edit_filter = editing if enabled else None

        toggle = configure

    # R16's shared audit covers 4,711 rows. Replay the R15 route sets separately
    # as in R16, leaving named pickups enabled in both arms this time.
    report = audit(toggle)
    counts = report["counts"]
    report["pickups"] = {}

    def compare(suite, index, old, new, *, ground=False):
        if old["text"] != new["text"] or old["target"] != new["target"]:
            raise ValueError(f"Mismatched pair {suite}[{index}]")
        before, after = old["prediction"], new["prediction"]
        target = old["target"]
        # In R16 the benchmark label is [object id, requested count]. A null
        # count means a whole stack. Compare these *and* the public actions, so
        # a different non-pickup command cannot disappear behind a null label.
        if ground:
            label = target
            prior, current = old["actual"], new["actual"]
        else:
            label = {"op": "route_step"} if target == "step" else None
            prior, current = before, after
        counts["checked"] += 1
        counts["unlabeled"] += label is None
        counts["steps"] += after["op"] == "route_step"
        if before == after and prior == current:
            return
        counts["changed"] += 1
        counts["regressed"] += label is not None and prior == label != current
        counts["improved"] += label is not None and prior != label == current
        change = dict(
            suite=suite,
            index=index,
            text=old["text"],
            label=label,
            before=before,
            after=after,
        )
        if ground:
            change.update(before_pickup=prior, after_pickup=current)
        report["findings"].append(change)

    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        game = steps.client("light", {"mini14": adviser})
        for name, rows in steps.suites().items():
            toggle(game, False)
            old = steps.measure(game, rows, 1, "light")["rows"]
            toggle(game, True)
            new = steps.measure(game, rows, 1, "light")["rows"]
            for index, (a, b) in enumerate(zip(old, new, strict=True)):
                compare("round15/" + name, index, a, b)
        if counts["checked"] != 5191 or counts["unlabeled"] != 1238:
            raise ValueError(counts)

        game = pickups.client(adviser, {}, "rules")
        for name, rows in pickups.suites().items():
            arms = {}
            summary = {}
            for arm, enabled in (("before", False), ("after", True)):
                toggle(game, enabled)
                result = pickups.measure(game, "rules", name, rows, 1)
                arms[arm] = result["rows"]
                stats = result["stats"]
                summary[arm] = dict(
                    hits=stats["hits"],
                    wrong=stats["wrong"],
                    false_accept=stats["false_accept"],
                    generic=len(stats["generic_indices"]),
                    operations=Counter(r["prediction"]["op"] for r in result["rows"]),
                )
            report["pickups"][name] = summary
            for index, (a, b) in enumerate(
                zip(arms["before"], arms["after"], strict=True)
            ):
                compare("round16/" + name, index, a, b, ground=True)
    finally:
        adviser.pool.shutdown()
    if counts["checked"] != 5771 or counts["unlabeled"] != 1618:
        raise ValueError(counts)
    return report


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(run(), ensure_ascii=False, indent=2))
