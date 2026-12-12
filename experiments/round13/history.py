"""Compare location routing on 3,371 historical prompts without a live game."""

import json
import os
from collections import Counter
from unittest.mock import patch

import actions
import inventory
import locate
from experiments.round6.evaluate import predict as original
from experiments.round7.evaluate import build
from experiments.round11 import evaluate as glances
from experiments.round11.history import groups as previous

FIELDS = ("attempted", "stale", "unexpected_keys", "review", "followup")


def groups():
    yield from previous()
    for name, rows in glances.suites().items():
        # Empty target only meant "not a far look". An explicit location request
        # can be correct on these rows, so do not assign them an unknown label.
        cases = [
            {
                "text": row["text"],
                "label": {"op": "glance", "target": row["target"]} if row["target"] else None,
            }
            for row in rows
        ]
        yield "round11/" + name, cases, glances.predict, ()


def replay(game, row, evaluate, args, enabled):
    outcome = {}
    understand = game.understand

    def trace(text, clock):
        intent, source = understand(text, clock)
        outcome["understand"] = {
            "op": intent["op"],
            "action": actions.normalize(intent),
            "source": source,
        }
        return intent, source

    game.locates = enabled
    with patch.object(game, "understand", trace):
        if evaluate is glances.predict:
            game.press = game.execute = glances.forbidden
            result = evaluate(game, row["text"])[0]
        else:
            if evaluate is original:
                game.items = inventory.parse_inventory(args[0])
            result = evaluate(game, row, *args)[0]
    outcome["predicted"] = actions.normalize(result["predicted"])
    outcome.update({key: result[key] for key in FIELDS if key in result})
    return outcome


def audit():
    game = build("mini7")
    game.portions = game.reserves = game.revisions = True
    game.glances = game.broad_glances = game.broad_locates = True
    counts = Counter(
        checked=0,
        called_understand=0,
        matched=0,
        routed=0,
        blocked=0,
        blocked_commands=0,
        locates=0,
        unlabeled=0,
        unlabeled_locates=0,
        changed=0,
        prediction_changes=0,
        regressed=0,
        improved=0,
    )
    sizes, findings = {}, []
    parse = locate.parse

    def track(*args, **kwargs):
        # A preceding handler or pending confirmation can bypass a raw match.
        plan = parse(*args, **kwargs)
        if plan is not None:
            matches.append(plan)
        return plan

    try:
        for suite, rows, evaluate, args in groups():
            sizes[suite] = len(rows)
            for index, row in enumerate(rows):
                label = row["label"]
                plan = parse(row["text"], True)
                before = replay(game, row, evaluate, args, False)
                matches = []
                with patch.object(locate, "parse", track):
                    after = replay(game, row, evaluate, args, True)
                routed = bool(matches)
                located = after.get("understand", {}).get("op") == "locate"
                blocked = routed and not located
                changed = before["predicted"] != after["predicted"]
                counts["checked"] += 1
                counts["called_understand"] += "understand" in after
                counts["unlabeled"] += label is None
                counts["matched"] += plan is not None
                counts["routed"] += routed
                counts["blocked"] += blocked
                counts["blocked_commands"] += blocked and label is not None and label["op"] != "unknown"
                counts["locates"] += located
                counts["unlabeled_locates"] += located and label is None
                counts["changed"] += before != after
                counts["prediction_changes"] += changed
                if label is not None and changed:
                    counts["regressed"] += before["predicted"] == label
                    counts["improved"] += after["predicted"] == label
                if plan is not None or routed or located or before != after:
                    findings.append(
                        {
                            "suite": suite,
                            "index": index,
                            "text": row["text"],
                            "prior": row.get("prior"),
                            "label": label,
                            "plan": plan,
                            "routed": routed,
                            "blocked": blocked,
                            "located": located,
                            "prediction_changed": changed,
                            "before": before,
                            "after": after,
                        }
                    )
    finally:
        game.adviser.pool.shutdown()
    if counts["checked"] != 3371 or counts["unlabeled"] != 208:
        raise ValueError("Historical suite size or label coverage changed")
    return {"counts": counts, "suites": sizes, "findings": findings}


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
