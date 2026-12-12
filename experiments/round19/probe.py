"""Frozen R17 pickup edits. Run from repo root with the local encoder Python.

    .local/encoder/venv/bin/python -B -m experiments.round19.probe

No terminal, training or threshold search. Gold counts are used for scoring only.
"current" follows Adventure.interpret on a pending proposal through the R17 light
filter. "raw_false_accept" counts every thresholded non-stop prediction on a
negative. "thresholded" and "top1" convert a direction to a proposal only when
the unedited text yields one usable QUANTITY and an in-range result. "top1"
ignores confidence but still respects stop. "unique" means only one operation
could reproduce the target count, not that human direction labels were supplied.
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")

import torch

import ground_dialogue as gd
import ground_pickup as pile
from experiments.round17 import evaluate as ref
from experiments.round17 import head

SUITES = ("field", "carrot", "apple", "caution")
OUT = head.OUT.parents[1] / "round19"
BUCKETS = ("none", "multiple", "single_unusable", "single")
DIRECTIONS = ("move", "keep", "more", "less")


def quantities(text):
    matches = list(gd.QUANTITY.finditer(gd.clean(text)))
    values = [gd.number(m[1]) for m in matches]
    if not matches:
        group = "none"
    elif len(matches) > 1:
        group = "multiple"
    else:
        group = "single" if values[0] > 0 else "single_unusable"
    return group, values


def choices(values, old, total):
    if len(values) != 1 or not values[0]:
        return {}
    n = values[0]
    return {"move": n, "keep": total - n, "more": old + n, "less": old - n}


def raw(model, text, candidates, total):
    label, score = model(text)
    n = candidates.get(label)
    valid = n if n is not None and 1 <= n <= min(20, total) else None
    accepted = label in DIRECTIONS and model.threshold <= score <= 1
    return {
        "label": label,
        "score": score,
        "accepted": accepted,
        "out_of_range": n is not None and valid is None,
        "top1": valid,
        "thresholded": valid if accepted else None,
    }


class Meter(ref.Meter):
    """Observe actual parser returns without replacing any decision branch."""

    outcome = None
    line = None
    gate = "control"
    explicit_failed = False

    def observe(self, frame, event, result):
        if event != "return":
            return
        if frame.f_code is gd.explicit.__code__:
            self.explicit_failed = result is None
        if frame.f_code is not gd._edit.__code__:
            return
        self.line = frame.f_lineno
        self.outcome = result
        state = frame.f_locals
        if result:
            self.gate = result[0]
        elif "amounts" in state:
            amounts = state["amounts"]
            if len(amounts) != 1 or not state.get("n"):
                self.gate = "quantity_unusable"
            else:
                self.gate = "pattern_or_direction_rejected"
        elif self.explicit_failed:
            self.gate = "unresolved_multiple"
        else:
            self.gate = "early_guard"

    def measure(self, stage, fn, *args):
        if fn is not gd._edit:
            return super().measure(stage, fn, *args)
        previous = sys.getprofile()
        try:
            sys.setprofile(self.observe)
            return super().measure(stage, fn, *args)
        finally:
            sys.setprofile(previous)


def live_path(scene, old, text, light, prediction):
    game = ref.client(None, {}, "offline")
    game.ground_followups = True
    game.ground_edit_filter = light
    game.clock = meter = Meter()
    game.refresh = lambda: False
    item = pile.stack(scene[0])
    plan = {"op": "pickup_some", "target": item.noun, "ground": True, "count": old}
    pile.ask(game, plan, scene, item)
    game.interpret(text)
    assert not game.steps and "error" not in game.intent
    actual = None
    gate = meter.gate
    if game.pending:
        assert game.pending["item"] == item and game.pending["type"] == "ground_pickup"
        actual = game.pending["count"]
        gate = "model_offer" if meter.calls else "rule_offer"
    elif meter.calls:
        assert meter.calls == 1 and meter.gate == "uncertain"
        if prediction["label"] == "stop":
            gate = "model_stop"
        elif not prediction["accepted"]:
            gate = "model_threshold"
        elif prediction["label"] == "keep" and not any(
            w in text.replace("，", ",").split(",")[0] for w in ("留", "剩")
        ):
            gate = "model_direction_guard"
        else:
            gate = "model_range"
    elif meter.outcome:
        gate = "rule_range"
    return {
        "count": actual,
        "gate": gate,
        "line": meter.line,
        "edit": meter.outcome,
        "calls": meter.calls,
    }


def collect(models):
    for name in SUITES:
        path = ref.HERE / f"{name}.json"
        if ref.digest(path) != ref.HASHES[name]:
            raise ValueError(f"Suite changed: {name}")
        scene = ref.SCENES[name]
        old, total = ref.PENDING[name], pile.stack(scene[0]).count
        rows = json.loads(path.read_bytes())
        assert len(rows) == 120
        assert sum(t is not None for _, t in rows) == ref.POSITIVES[name]
        for i, (text, gold) in enumerate(rows):
            group, values = quantities(text)
            candidates = choices(values, old, total)
            heads = {m: raw(h, text, candidates, total) for m, h in models.items()}
            live = live_path(scene, old, text, models["light"], heads["light"])
            # Some labels follow from two different arithmetic operations. Never
            # feed this diagnostic into either model or use it to select a number.
            compatible = [k for k, value in candidates.items() if value == gold]
            yield dict(
                suite=name,
                index=i,
                text=text,
                old=old,
                total=total,
                target=gold,
                group=group,
                numbers=values,
                compatible=compatible,
                current=live,
                **heads,
            )


def scores(rows, predict):
    pos = [r for r in rows if r["target"] is not None]
    neg = [r for r in rows if r["target"] is None]
    return {
        "hit": sum(predict(r) == r["target"] for r in pos),
        "missed": sum(predict(r) is None for r in pos),
        "wrong_count": sum(predict(r) not in (None, r["target"]) for r in pos),
        "false_accept": sum(predict(r) is not None for r in neg),
    }


def summarize(rows, models):
    pos = [r for r in rows if r["target"] is not None]
    neg = [r for r in rows if r["target"] is None]
    gaps = [r for r in pos if r["current"]["count"] is None]
    result = {
        "positive": len(pos),
        "negative": len(neg),
        "current": scores(rows, lambda r: r["current"]["count"]),
        "current_positive_calls": sum(r["current"]["calls"] for r in pos),
        "current_positive_gates": Counter(r["current"]["gate"] for r in pos),
        "current_miss_lines": Counter(r["current"]["line"] for r in gaps),
        "oracle_single_reachable": sum(bool(r["compatible"]) for r in pos),
        "oracle_single_unique": sum(len(r["compatible"]) == 1 for r in pos),
        "oracle_single_ambiguous": sum(len(r["compatible"]) > 1 for r in pos),
        "oracle_on_misses": sum(bool(r["compatible"]) for r in gaps),
    }
    for name in models:
        unique = [r for r in pos if len(r["compatible"]) == 1]
        wrong = [
            r
            for r in unique
            if r[name]["accepted"] and r[name]["label"] not in r["compatible"]
        ]
        result[name] = {
            "thresholded": scores(rows, lambda r, name=name: r[name]["thresholded"]),
            "top1": scores(rows, lambda r, name=name: r[name]["top1"]),
            "missed_recovered": sum(
                r[name]["thresholded"] == r["target"] for r in gaps
            ),
            "missed_wrong_count": sum(
                r[name]["thresholded"] not in (None, r["target"]) for r in gaps
            ),
            "raw_false_accept": sum(r[name]["accepted"] for r in neg),
            "out_of_range_positive": sum(
                r[name]["accepted"] and r[name]["out_of_range"] for r in pos
            ),
            "out_of_range_negative": sum(
                r[name]["accepted"] and r[name]["out_of_range"] for r in neg
            ),
            "raw_positive_stops": sum(r[name]["label"] == "stop" for r in pos),
            "raw_positive_below_threshold": sum(
                r[name]["label"] != "stop" and not r[name]["accepted"] for r in pos
            ),
            "unique_correct_direction": sum(
                r[name]["accepted"] and r[name]["label"] in r["compatible"]
                for r in unique
            ),
            "unique_wrong_direction": len(wrong),
            "unique_wrong_in_range": sum(
                r[name]["thresholded"] is not None for r in wrong
            ),
            "unique_rejected": sum(not r[name]["accepted"] for r in unique),
            "direction_confusion": Counter(
                f"{r['compatible'][0]}->{r[name]['label'] if r[name]['accepted'] else 'reject'}"
                for r in unique
            ),
        }
    return result


def main():
    torch.set_num_threads(1)
    source = ref.digest(Path(gd.__file__))
    models = {
        "light": head.load_light(),
        "mini": head.load(
            ref.load_model(ref.LEGACY, ref.BASE).requires_grad_(False).eval()
        ),
    }
    rows = list(collect(models))
    report = {
        "thresholds": {k: h.threshold for k, h in models.items()},
        "sha256": {
            p.name: ref.digest(p)
            for p in [
                Path(gd.__file__),
                head.LIGHT,
                head.WEIGHTS,
                ref.LEGACY,
                Path(__file__),
                *(ref.HERE / f"{name}.json" for name in SUITES),
            ]
        },
        "all": summarize(rows, models),
        "by_quantities": {
            g: summarize([r for r in rows if r["group"] == g], models) for g in BUCKETS
        },
        "by_suite": {
            s: summarize([r for r in rows if r["suite"] == s], models) for s in SUITES
        },
    }
    assert report["sha256"]["ground_dialogue.py"] == source, (
        "Parser changed during probe"
    )
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "probe.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    (OUT / "probe.rows.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    )
    print(json.dumps(report["all"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
