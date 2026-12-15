"""Compare previews on one arrival frame, then verify the selected native pickup."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import arrival_gold
import route_preview
from experiments.round39.replay import prepare
from experiments.round40.replay import pickup
from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from experiments.round50.replay import correct, quiet, walk
from test_real import isolated_game

HASH = "6a4c0bc57ad8f46d8d8f698f030f2ea95e96d47df78ce26545678feffe8973f2"
EXPECTED = {"one": ("move", 1, 0), "keep": ("keep", 1, 0), "all": ("all", 0, 0)}


def setup(g, row, adviser):
    if reason := prepare(g, row):
        return reason
    point = tuple(row["goal"])
    path = route_preview.plan(g.frame, *point, guarded=True)
    if not 1 <= len(path.points) <= 20:
        return "no route"
    g.adviser = adviser
    row["offer"] = quiet(g, "走到金币，有怪就停")
    if not correct(g, point, path, 20):
        return "declined walk"
    if not walk(g, row):
        return "interrupted"
    assert g.frame.stats["gold"] == row["money"]
    if not arrival_gold.active(g):
        return "arrival with warning"
    return ""


def compare(g, row, pair, adviser):
    kind, text, negative = pair
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    row.update(checks={}, ms={}, expected=kind)
    frame = g.frame.snapshot()
    for mode in ("previous", "off", "current"):
        g.arrival_gold = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        checks = row["checks"][mode] = []
        for phrase in (negative, text):
            p = g.preview(phrase)
            intent = g.preview_cache["intent"]
            ok = (
                intent["op"] in ("unsafe", "unknown", "cancel", "help", "no")
                if phrase == negative
                else intent.get("after_walk")
                and intent.get("target") == "金币"
                and intent.get("arrival_amount") == EXPECTED[kind]
            )
            checks.append(
                dict(
                    text=phrase,
                    op=intent["op"],
                    source=p["source"],
                    amount=p["arrival_amount"],
                    ok=bool(ok),
                )
            )
            assert g.frame.snapshot() == frame and not g.pending
    if not checks[1]["ok"]:
        return "declined preview"
    start = perf_counter()
    event = g.act(text, typed=True, preview_id=p["preview_id"])["events"][-1]
    row["read_ms"] = round(1000 * (perf_counter() - start), 3)
    row["proposal"] = event["reply"]
    row["read_keys"] = [s["key"] for s in g.steps]
    assert row["read_keys"] in [[":"], [":", " "]]
    assert frame["stats"] == g.frame.stats and (g.frame.x, g.frame.y) == tuple(
        row["goal"]
    )
    if not g.pending:
        return "no pickup proposal"
    q = g.pending
    total = row["total"] = q["item"].count
    want = {"one": 1, "keep": total - 1, "all": total}[kind]
    assert (
        q["type"] == "ground_pickup"
        and q["intent"]["after_walk"]
        and q["count"] == want
    )
    assert q["item"].noun == "金币" and len(q["rows"]) == 1
    row["generic_confirm"] = quiet(g, "确定")
    assert g.pending == q and g.frame.stats == frame["stats"]
    return pickup(g, row)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    out = p.parse_args().output
    if out.exists():
        raise FileExistsError(out)
    source = Path(__file__).with_name("play.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    pairs = [s.split("\t") for s in source.read_text().splitlines()]
    n = 0
    rows = []
    with client(
        True,
        arrival_gold=True,
        door_walk=True,
        spoken_targets=True,
        resume_walk=True,
        avoid_retrace=True,
        pet_wait=True,
        approach_filter=guarded(),
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    ) as adviser:
        for i in range(110):
            row = dict(index=i)
            with isolated_game("archeologist") as g:
                assert g.arrival_gold
                try:
                    row["result"] = setup(g, row, adviser) or compare(
                        g, row, pairs[n], adviser
                    )
                except Exception:
                    row.update(
                        result="unverified", frame=g.frame.snapshot(), steps=g.steps
                    )
                    out.write_text(
                        json.dumps(rows + [row], ensure_ascii=False, indent=2) + "\n"
                    )
                    raise
            rows.append(row)
            if "checks" in row:
                n += 1
            print(i, row["result"], n, flush=True)
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
            if n == len(pairs):
                break


if __name__ == "__main__":
    main()
