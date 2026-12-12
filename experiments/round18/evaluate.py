"""Compare proposed counts and TTY writes after viewing the same scripted pile."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import actions
import ground_pickup
from adventure import Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.evaluate import Meter
from experiments.round15.head import load_light as step
from experiments.round16 import evaluate as pickup
from experiments.round16.test_pile import look, screen
from experiments.round17 import evaluate as edits
from experiments.round17.head import load_light
from experiments.round18.test_reuse import Session

SCENE = ("4 uncursed carrots", "an empty uncursed sack")
MODES = ("round17", "offline", "reuse")
HERE = Path(__file__).resolve().parent


def suites():
    path = HERE / "flow.json"
    if (
        digest(path)
        != "cc6860509b5c080868fafe1325445337dd90a54b03eab7a0d11de1f87ecaa38b"
    ):
        raise ValueError("Changed fixture")
    known = {
        key(row["text"])
        for module in (pickup, edits)
        for group in module.suites().values()
        for row in group
    }
    for module in (pickup, edits):
        for split in ("train", "dev"):
            known.update(
                key(json.loads(r)["text"])
                for r in (module.head.OUT / f"{split}.jsonl").read_text().splitlines()
            )
    result = []
    for i, (text, target) in enumerate(json.loads(path.read_bytes())):
        if not text.strip() or key(text) in known or not text.isprintable():
            raise ValueError(i)
        known.add(key(text))
        if target:
            pos, n = target
            if (
                pos not in (1, 2)
                or not 1 <= n <= ground_pickup.stack(SCENE[pos - 1]).count
            ):
                raise ValueError(i)
        result.append(dict(index=i, text=text, target=target))
    if len(result) != 100 or sum(r["target"] is None for r in result) != 50:
        raise ValueError("Unexpected class counts")
    return {"flow": result}


def measure(rows, mode, adviser, repeats):
    reuse = mode != "round17"
    step_filter, edit_filter = (
        (None, None) if mode == "offline" else (step(), load_light())
    )

    def query(row):
        s = Session(reuse=reuse)
        g = s.game
        g.route_steps = g.glances = g.locates = g.portions = g.reserves = (
            g.review_context
        ) = g.revisions = True
        g.step_filter, g.ground_edit_filter = step_filter, edit_filter
        g.adviser = None if mode == "offline" else adviser
        s.describe(SCENE)
        g.steps = []
        g.clock = Meter()
        t = perf_counter()
        intent, source = g.understand(row["text"], g.clock)
        actual = None
        if intent.get("ground") and intent["op"] in ("pickup", "pickup_some"):
            if not reuse:
                s.expect((":", look(*SCENE)), (" ", screen()))
            ground_pickup.offer(g, intent)
            if g.pending:
                actual = [SCENE.index(g.pending["item"].raw) + 1, g.pending["count"]]
        elapsed = 1000 * (perf_counter() - t)
        if s.queue or "error" in intent or (reuse and g.steps):
            raise AssertionError(row["index"])
        return dict(
            **row,
            actual=actual,
            prediction=actions.normalize(intent),
            source=source,
            keys=[st["key"] for st in g.steps],
            calls=g.clock.calls,
        ), elapsed

    data, times = [], []
    for r in range(repeats):
        for i, row in enumerate(rows):
            entry, ms = query(row)
            if not r:
                data.append(entry)
            elif entry != data[i]:
                raise AssertionError(i)
            times.append(ms)
    return {
        "rows": data,
        "stats": dict(
            hits=sum(
                a["target"] is not None and a["actual"] == a["target"] for a in data
            ),
            false_accept=sum(
                a["target"] is None and a["actual"] is not None for a in data
            ),
            wrong=sum(
                a["actual"] is not None
                and a["target"] is not None
                and a["target"] != a["actual"]
                for a in data
            ),
            keys=sum(len(a["keys"]) for a in data),
            generic=sum(a["prediction"] == {"op": "pickup"} for a in data),
            calls=sum(a["calls"] for a in data),
            ms=timing(times),
        ),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    tests = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        old = None
        for mode in MODES:
            report = {
                k: measure(rows, mode, adviser, args.repeats)
                for k, rows in tests.items()
            }
            data = [
                {k: v for k, v in r.items() if k != "keys"}
                for r in report["flow"]["rows"]
            ]
            if mode == "round17":
                old = data
            elif mode == "reuse" and data != old:
                raise AssertionError("Unexpected change to proposed actions")
            (args.output / f"{mode}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            )
            print(mode, report["flow"]["stats"])
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
