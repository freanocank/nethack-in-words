"""Compare location counts over the same real inventory, sack and floor in each mode."""

import argparse
import hashlib
import json
from pathlib import Path

import ground_pickup
from experiments.round3.compare import timing
from experiments.round42.opening import client, supplies
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
HASHES = {
    "fresh": "3a9d82c7239f77c1d8853bd667d2c33863d33ed29ae83d296a5228666096d668",
    "field": "2cb8173bbf9bd89f15a11c63073d9078d6f74ba872be093fc6fdeee5eadd0826",
    "stock": "7cddfbc640c1058ad9a7cd01b8945d49ba8491b1dec808842ca2be04a45d20d5",
}


def cases(group):
    source = HERE / f"{group}.tsv"
    if hashlib.sha256(source.read_bytes()).hexdigest() != HASHES[group]:
        raise ValueError("Prompts changed")
    return [line.split("\t") for line in source.read_text().splitlines()]


def setup(g):
    n = supplies(g)
    if n < 3:
        return None
    for text, op in (
        ("把一份口粮放进麻袋", "stash_some"),
        ("放下一份口粮", "drop_some"),
    ):
        g.act(text, typed=True)
        if (
            not g.pending
            or g.pending["intent"]["op"] != op
            or g.pending["intent"]["count"] != 1
        ):
            return None
        g.act("确定")
        if g.frame.mode != "play":
            return None
    bag = g.act("看看麻袋里有什么")["events"][-1]["reply"]
    look = g.act("看脚下")["events"][-1].get("ground", [])
    if supplies(g) != n - 2 or "口粮 × 1" not in bag or len(look) != 1:
        return None
    if "口粮" not in look[0]["name"] or look[0]["count"] != 1:
        return None
    stone = sum(i["count"] for i in g.items if "touchstone" in i["raw"])
    if not stone:
        return None
    return {
        "口粮": dict(P=n - 2, S=1, F=1),
        "试金石": dict(P=stone, S=0, F=0),
        "苹果": dict(P=0, S=0, F=0),
    }


def ask(g, case, truth):
    noun, places, text = case
    if places.startswith("+"):
        g.act(f"背包里有多少份{noun}？", typed=True)
    else:
        g.act("查看状态")
    places = places.removeprefix("+")
    before = g.frame
    items = g.items.copy()
    state = g.act(text, typed=True)
    event = state["events"][-1]
    keys = [s["key"] for s in g.steps]
    bag = next(i["letter"] for i in items if "sack containing" in i["raw"])
    # With a single kind in the sack and only one floor stack, each probe
    # has an exact transcript. There is no selection in the take-out menu.
    pack = ["i", "\x1b"]
    sack = [*pack, "a", bag, "o", "\x1b"]
    if (
        not ground_pickup._same(before, g.frame)
        or items != g.items
        or keys not in ([], pack, sack, [":"], pack + [":"], sack + [":"])
    ):
        raise RuntimeError((text, event["reply"], keys))
    counts = event.get("stock", {}).get("counts")
    if places == "-":
        ok = not counts and not state["pending"] and not keys
    else:
        expected = {k: truth[noun][k] for k in places}
        ok = (
            counts == expected
            and f"合计 × {sum(expected.values())}。" in event["reply"]
        )
        # Give the previous client credit for a complete single-source list.
        if not counts and places in ("S", "F") and sum(expected.values()) > 0:
            ok = (
                event["op"] == {"S": "sack_contents", "F": "look"}[places]
                and f"{noun} × {sum(expected.values())}" in event["reply"]
            )
        ok = ok and not state["pending"]
    result = dict(
        text=text,
        target=noun,
        scope=places,
        ok=ok,
        keys=keys,
        pending=state["pending"],
        op=event["op"],
        reply=event["reply"],
        model=event["model"],
        ms=event["timing"]["total_ms"],
    )
    if state["pending"]:
        g.act("取消")
        if g.pending or not ground_pickup._same(before, g.frame):
            raise RuntimeError("Cancellation failed")
    return result


def measure(g, group, truth):
    rows = [ask(g, c, truth) for c in cases(group)]
    pos = [r for r in rows if r["scope"] != "-"]
    neg = [r for r in rows if r["scope"] == "-"]
    return dict(
        rows=rows,
        stats=dict(
            hits=sum(r["ok"] for r in pos),
            positive=len(pos),
            errors=sum(not r["ok"] for r in neg),
            negative=len(neg),
            calls=sum(bool(r["model"]) for r in rows),
            queries=timing([r["ms"] for r in pos if r["ok"]]),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=HASHES, default="stock")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    with client(True) as adviser:
        for i in range(12):
            with isolated_game("archeologist") as g:
                truth = setup(g)
                if not truth:
                    continue
                report = dict(truth=truth, turn=g.frame.stats["turn"], skipped=i)
                filters = {
                    k: getattr(g, k)
                    for k in (
                        "step_filter",
                        "ground_edit_filter",
                        "ground_slot_filter",
                        "meal_filter",
                        "door_filter",
                    )
                }
                for mode in ("previous_off", "previous", "current_off", "current"):
                    enabled = not mode.endswith("_off")
                    g.adviser = adviser if enabled else None
                    for k, v in filters.items():
                        setattr(g, k, v if enabled else None)
                    g.fast_meals = enabled
                    g.stock_counts = mode.startswith("current")
                    data = measure(g, args.group, truth)
                    print(mode, data["stats"], flush=True)
                    report[mode] = data
                    (args.output / "runs.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                    )
                g.adviser = None
                return
    raise RuntimeError("No verified split on the starting stairs")


if __name__ == "__main__":
    main()
