"""Measure exact key help and intercept any terminal input before it reaches a game."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import actions
from adventure import Adviser
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round22.evaluate import Meter, edit, meal, role, step
from experiments.round23.evaluate import Attempt, Trial
from experiments.round24.head import load_light

HERE = Path(__file__).resolve().parent
HASHES = {
    "field": "53531c411408fbb08f7a49b883272b27300807594c1d1b34a307f5325d92249c",
    "desk": "e0be6aef64c6590f2684b1cc1f1045cf686f9171021b2374fb88b2cfe69f8a53",
    "blind": "256f09bfd6655e3685f64969d384e19fe14f180b473b7a46bf0dbc6035e4962d",
}
SIZES = dict.fromkeys(HASHES, 160)
MODES = ("round24", "offline", "current")
FIRST_KEY = dict(
    inventory="i",
    look=":",
    glance=";",
    wait=".",
    search="s",
    pickup=",",
    drop="d",
    eat="e",
    open="o",
    close="c",
    move="",
    ascend="<",
    descend=">",
    save="S",
)
KEYS = dict(w="h", n="k", e="l", s="j", nw="y", ne="u", sw="b", se="n")


def sequence(topic, d):
    keys = list(FIRST_KEY[topic])
    if topic in ("move", "open", "close"):
        keys.append(KEYS[d] if d else "方向")
    if topic == "glance":
        keys.extend(["移动光标", ";"])
    if topic == "drop":
        keys.append("物品字母")
    return keys


def suites():
    groups = {}
    seen = set()
    for name, sha in HASHES.items():
        p = HERE / f"{name}.json"
        if digest(p) != sha:
            raise ValueError(name)
        rows = []
        for i, row in enumerate(json.loads(p.read_bytes())):
            text, topic, d = row["text"], row["topic"], row["direction"]
            if (
                not text.isprintable()
                or text in seen
                or not text.strip()
                or (topic is not None and topic not in FIRST_KEY)
                or d is not None
                and (d not in KEYS or topic not in ("move", "open", "close"))
            ):
                raise ValueError((name, i))
            seen.add(text)
            rows.append(
                dict(
                    index=i,
                    text=text,
                    topic=topic,
                    direction=d,
                    expected=sequence(topic, d) if topic else None,
                )
            )
        if len(rows) != SIZES[name] or sum(bool(r["topic"]) for r in rows) != 80:
            raise ValueError(name)
        groups[name] = rows
    return groups


def measure(rows, mode, adviser, repeat, name):
    heads = (
        (None,) * 5
        if mode == "offline"
        else (step(), edit(), role(), meal(), load_light())
    )

    def run(row):
        t = Trial()
        g = t.game
        (
            g.step_filter,
            g.ground_edit_filter,
            g.ground_slot_filter,
            g.meal_filter,
            g.door_filter,
        ) = heads
        g.fast_meals = bool(g.meal_filter)
        g.adviser = None if mode == "offline" else adviser
        g.key_help = mode != "round24"

        def send(frame, ch):
            t.keys.append(ch)
            raise Attempt

        g.tty.send = send
        start = perf_counter()
        try:
            t.say(row["text"])
        except Attempt:
            pass
        ms = (perf_counter() - start) * 1000
        if g.intent.get("error"):
            raise AssertionError((name, row["index"], g.intent))
        tip = g.key_tip or {}
        if tip and (
            t.keys or g.pending or g.intent["op"] != "help" or not tip.get("example")
        ):
            raise AssertionError("Unsafe tip")
        match = (
            bool(tip)
            and tip.get("topic") == row["topic"]
            and tip["keys"] == row["expected"]
            and g.intent.get("key_direction") == row["direction"]
        )
        return dict(
            **row,
            actual=tip,
            match=match,
            attempt=t.keys,
            pending=(g.pending or {}).get("type"),
            prediction=actions.normalize(g.intent),
            source=g.source,
            calls=g.clock.calls,
        ), ms

    data, times, positive = [], [], []
    for row in rows[:3]:
        run(row)
    for r in range(repeat):
        for i, row in enumerate(rows):
            a, ms = run(row)
            if not r:
                data.append(a)
            elif a != data[i]:
                raise AssertionError((name, i))
            times.append(ms)
            if row["topic"]:
                positive.append(ms)
    return dict(
        rows=data,
        stats=dict(
            hits=sum(a["match"] for a in data),
            wrong=sum(
                bool(a["topic"] and a["actual"]) and not a["match"] for a in data
            ),
            false_accept=sum(bool(a["actual"]) and not a["topic"] for a in data),
            query_writes=sum(bool(a["topic"] and a["attempt"]) for a in data),
            query_pending=sum(bool(a["topic"] and a["pending"]) for a in data),
            query_calls=sum(a["calls"] for a in data if a["topic"]),
            key_ms=timing(positive),
            ms=timing(times),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", Meter):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n)
                    for n, rows in groups.items()
                }
                for n, r in report.items():
                    print(
                        mode,
                        n,
                        {k: v for k, v in r["stats"].items() if k != "by_state"},
                        flush=True,
                    )
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
