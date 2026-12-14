"""Compare intended directions with actual farlook keys on two-sided maps."""

import json
import re
from contextlib import nullcontext
from unittest.mock import patch

import door_position
from experiments.round30.evaluate import HERE, prev, suites
from nhtty import DIRECTIONS, OFFSET


def run():
    path = HERE / "look.tsv"
    if (
        prev.digest(path)
        != "526309c851dc48a971bb284f684736fd9803a35f0c8e963226d935b9a537a2e0"
    ):
        raise ValueError(path)
    key = prev.data.key
    used = {key(r["text"]) for g in suites().values() for r in g}
    used.update(key(t) for s in ("train", "dev") for t, _ in prev.data.generate(s))
    groups = (prev.suites(), prev.prior.suites())
    used.update(key(r["text"]) for gs in groups for g in gs.values() for r in g)
    rows = []
    for i, line in enumerate(path.read_text().splitlines()):
        direction, text = line.split("\t")
        if key(text) in used:
            raise ValueError(text)
        used.add(key(text))
        rows.append(
            dict(index=i, text=text, target="" if direction == "-" else direction)
        )
    tiles = {(7 + x, 4 + y): prev.SHUT for x, y in OFFSET.values()}
    adviser = prev.Adviser("mini14")
    try:
        adviser.loader.result()
        light = prev.head.load_light()
        for label in ("previous", "previous_off", "rules", "light"):
            baseline = label.startswith("previous")
            off = label in ("previous_off", "rules")
            with (
                patch("adventure.Clock", prev.Meter),
                (
                    patch.object(door_position, "_OBSERVE", re.compile("(?!)"))
                    if baseline
                    else nullcontext()
                ),
            ):
                report = prev.prior.measure(
                    rows,
                    "offline" if off else "current",
                    adviser,
                    3,
                    "look",
                    tiles=tiles,
                    door_filter=None if off else light,
                )
            rs = report["rows"]
            for r in rs:
                t = r["target"]
                expected = [";", DIRECTIONS[t], ";"] if t else []
                r["correct"] = (
                    r["keys"] == expected
                    and not (r["pending"] or r["writes"] or r["attempt"])
                    and (not t or r["prediction"] == dict(op="glance", target=t))
                )
            yield (
                label,
                dict(
                    rows=rs,
                    stats=dict(
                        hits=sum(bool(r["target"]) and r["correct"] for r in rs),
                        incorrect_look=sum(
                            bool(r["target"] and r["keys"]) and not r["correct"]
                            for r in rs
                        ),
                        negative_errors=sum(
                            not r["target"] and not r["correct"] for r in rs
                        ),
                        proposals=sum(bool(r["pending"]) for r in rs),
                        calls=sum(r["calls"] for r in rs),
                        ms=report["stats"]["ms"],
                    ),
                ),
            )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    print(json.dumps(dict(run()), ensure_ascii=False, indent=2))
