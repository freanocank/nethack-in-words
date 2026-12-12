"""Compare changes on prior pending pickup tests, including negative prompts."""

import json
from collections import Counter

from experiments.round17 import evaluate as previous
from experiments.round19.evaluate import heads, measure, SCENES


def run():
    models = heads()
    result = {}
    groups = {
        name: [r for r in rows if r["text"] != "确定"]
        for name, rows in previous.suites().items()
        if name in previous.PENDING
    }
    for scene, old in previous.PENDING.items():
        SCENES["prior_" + scene] = (old, previous.SCENES[scene])

    def predict(name, m):
        return measure(m, models, "prior_" + name, groups[name], 1)["rows"]

    baseline = {name: predict(name, "round18") for name in groups}
    for mode in ("round18", "offline", "rules", "light", "mini"):
        counts = Counter()
        findings = []
        for name in groups:
            for a, b in zip(baseline[name], predict(name, mode), strict=True):
                counts["total"] += 1
                y = a["target"]
                counts["positives"] += y is not None
                counts["correct"] += b["actual"] == y and y is not None
                counts["false_accept"] += b["actual"] is not None and y is None
                counts["wrong"] += (
                    b["actual"] is not None and y is not None and b["actual"] != y
                )
                if a["actual"] != b["actual"]:
                    counts["gained"] += b["actual"] == y
                    counts["lost"] += a["actual"] == y
                    findings.append(
                        dict(
                            name=name,
                            index=a["index"],
                            text=a["text"],
                            expected=y,
                            before=a["actual"],
                            after=b["actual"],
                        )
                    )
        result[mode] = dict(counts=counts, changes=findings)
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
