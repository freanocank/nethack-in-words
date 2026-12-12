"""Audit far-look interception against 2,891 earlier requests with no terminal I/O."""

import json
import os
from collections import Counter

import actions
import glance
import inventory
from experiments.round6.evaluate import PACK
from experiments.round6.evaluate import predict as original
from experiments.round7.evaluate import TRANSFER, build, verify
from experiments.round8.evaluate import fixture, predict, suites
from experiments.round9.evaluate import inventory_for
from experiments.round9.evaluate import suites as ninth
from experiments.round10.evaluate import fixture as proposal
from experiments.round10.evaluate import predict as edit
from experiments.round10.evaluate import suites as tenth


def groups():
    for name, rows in verify().items():
        yield (
            "prior/" + name,
            rows,
            original,
            (TRANSFER if name == "transfer" else PACK,),
        )
    for name, rows in suites().items():
        yield "round8/" + name, rows, predict, fixture(name)
    for name, rows in ninth().items():
        yield "round9/" + name, rows, predict, inventory_for(name)
    for name, rows in tenth().items():
        yield "round10/" + name, rows, edit, proposal(name)


def audit():
    # Keep the same model on both sides to isolate the effect of turning on glances.
    game = build("mini7")
    game.portions = game.reserves = game.revisions = game.broad_glances = True
    understand = game.understand
    fields = (
        "predicted",
        "attempted",
        "stale",
        "unexpected_keys",
        "review",
        "followup",
    )
    counts = Counter(
        checked=0,
        called_understand=0,
        matched=0,
        routed=0,
        false_glances=0,
        blocked_commands=0,
        changed=0,
        regressed=0,
        improved=0,
    )
    rows_by_suite, findings = {}, []

    def replay(row, evaluate, args, enabled):
        outcome = {}

        def trace(text, clock):
            intent, source = understand(text, clock)
            outcome["understand"] = {
                "op": intent["op"],
                "action": actions.normalize(intent),
                "source": source,
            }
            return intent, source

        game.glances = enabled
        game.understand = trace
        if evaluate is original:
            game.items = inventory.parse_inventory(args[0])
        result = evaluate(game, row, *args)[0]
        outcome.update({k: result[k] for k in fields if k in result})
        return outcome

    try:
        for suite, rows, evaluate, args in groups():
            rows_by_suite[suite] = len(rows)
            for index, row in enumerate(rows):
                # A raw match on a pending confirmation need not reach understand().
                plan = glance.parse(row["text"], True)
                before = replay(row, evaluate, args, False)
                after = replay(row, evaluate, args, True)
                counts["checked"] += 1
                counts["called_understand"] += "understand" in after
                if plan is None and before == after:
                    continue
                label = row["label"]
                routed = plan is not None and "understand" in after
                was_correct = before["predicted"] == label
                correct = after["predicted"] == label
                counts["matched"] += plan is not None
                counts["routed"] += routed
                counts["false_glances"] += after.get("understand", {}).get("op") == "glance"
                counts["blocked_commands"] += routed and plan["op"] != "glance" and label["op"] != "unknown"
                counts["changed"] += before != after
                counts["regressed"] += was_correct and not correct
                counts["improved"] += correct and not was_correct
                findings.append(
                    {
                        "suite": suite,
                        "index": index,
                        "text": row["text"],
                        "prior": row.get("prior"),
                        "label": label,
                        "plan": plan,
                        "routed": routed,
                        "before": before,
                        "after": after,
                    }
                )
    finally:
        game.adviser.pool.shutdown()
    if counts["checked"] != 2891:
        raise ValueError("Historical suite size changed")
    return {"counts": counts, "suites": rows_by_suite, "findings": findings}


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
