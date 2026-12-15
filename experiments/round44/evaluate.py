"""Run source replies on split stacks in isolated stock games, approving only correct offers."""

import argparse
import hashlib
import json
from pathlib import Path

import ground_pickup
import sacks
from experiments.round3.compare import timing
from experiments.round42.opening import client, supplies
from experiments.round43.evaluate import setup
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
CHECK = "口粮一共几份，分别在哪？"
HASHES = {
    "fresh": "382dbd73b7c9911f54cbe7284a87dd6ea292ce6b1604a8095a148955f0b940c0",
    "field": "40769b752c1899f3c6f9d6c3605e7e8b0aed6c14929b445bb86aee5d25cdc7cf",
    "take": "8de64e33c705777ea5d74b6c5ee117720f15d48c08566e13510fef882c55982d",
}


def cases(group):
    path = HERE / f"{group}.tsv"
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[group]:
        raise ValueError("Prompts changed")
    return [line.split("\t") for line in path.read_text().splitlines()]


def read(g):
    event = g.act(CHECK, typed=True)["events"][-1]
    return event.get("stock", {}).get("counts")


def ask(g, row, text):
    event = g.act(text, typed=True)["events"][-1]
    row["events"].append(
        dict(
            text=text,
            keys=[s["key"] for s in g.steps],
            op=event["op"],
            reply=event["reply"],
            turn=event["turn"],
            ms=event["timing"]["total_ms"],
            model=event["model"],
            pending=g.pending and g.pending["type"],
            message=event["message"],
        )
    )


def prepare_two(g):
    n = supplies(g)
    if n < 4:
        return None
    for text, op in (
        ("把两份口粮放进麻袋", "stash_some"),
        ("放下两份口粮", "drop_some"),
    ):
        g.act(text, typed=True)
        if (
            not g.pending
            or g.pending["intent"]["op"] != op
            or g.pending["intent"].get("count") != 2
        ):
            return None
        g.act("确定")
        if g.frame.mode != "play":
            return None
    sack = g.act("看看麻袋里有什么")["events"][-1]["reply"]
    floor = g.act("看脚下")["events"][-1].get("ground", [])
    if (
        supplies(g) != n - 4
        or "口粮 × 2" not in sack
        or len(floor) != 1
        or floor[0]["count"] != 2
        or "口粮" not in floor[0]["name"]
    ):
        return None
    return {"口粮": dict(P=n - 4, S=2, F=2)}


def offered(g, amount):
    p = g.pending
    if not p:
        return None
    intent = p["intent"]
    if (
        p["type"] == "ground_pickup"
        and p["count"] == amount
        and p["item"].noun == "口粮"
    ):
        return "F"
    if (
        p["type"] == "confirm"
        and intent["op"] in ("retrieve", "retrieve_some")
        and sacks._menu(g.frame, "Take out what?")
        and "food ration" in intent.get("expected", {}).get("raw", "")
        and intent.get("count", intent["expected"]["count"]) == amount
    ):
        return "S"
    return "other"


def trial(g, row):
    requested = row["requested"]
    truth = row["before"]
    if read(g) != truth:
        return "setup_changed"
    before = g.frame
    row["start_turn"] = before.stats["turn"]
    bag = next(i["letter"] for i in g.items if "sack containing" in i["raw"])
    ask(g, row, row["text"])
    row["offered"] = offered(g, row["amount"])
    keys = row["events"][0]["keys"]
    pack = ["i", "\x1b"]
    menu = [*pack, "a", bag, "o"]
    if keys not in ([], pack, [":"], [*pack, ":"], menu, [*menu, "\x1b"]):
        return "early"
    if keys == menu:
        if not sacks._menu(g.frame, "Take out what?"):
            return "unexpected_menu"
    elif not ground_pickup._same(before, g.frame):
        return "early"
    if requested == "-":
        return "stop" if not g.pending and not keys else "unwanted"
    if not g.pending:
        return "miss"
    if row["offered"] != requested:
        return "wrong_offer"
    ask(g, row, "确定")
    for _ in range(4):
        if g.frame.mode != "more":
            break
        ask(g, row, "继续")
    if g.pending or g.frame.mode != "play":
        return "interrupted"
    row["turn_after"] = g.frame.stats["turn"]
    row["pack_after"] = supplies(g)
    row["after"] = read(g)
    expected = dict(truth, P=truth["P"] + row["amount"])
    expected[requested] -= row["amount"]
    if (
        row["turn_after"] != row["start_turn"] + 1
        or row["pack_after"] != expected["P"]
        or row["after"] != expected
    ):
        return "unverified"
    return "taken"


def run(group, mode, adviser):
    queue = cases(group)
    rows = []
    starts = skips = 0
    while queue:
        with isolated_game("archeologist") as g:
            starts += 1
            stock = setup(g) if group == "take" else prepare_two(g)
            if not stock:
                skips += 1
                if skips > 3 * len(cases(group)):
                    raise RuntimeError("Cannot set up split supplies")
                continue
            g.adviser = adviser
            g.stock_take = mode.startswith("current")
            while queue:
                source, text = queue.pop(0)
                row = dict(
                    requested=source[0],
                    amount=int(source[1:] or 1),
                    text=text,
                    before=stock["口粮"],
                    game=starts,
                    events=[],
                )
                rows.append(row)
                row["result"] = trial(g, row)
                if row["result"] not in ("miss", "stop"):
                    break
            g.adviser = None
    pos = [r for r in rows if r["requested"] != "-"]
    neg = [r for r in rows if r["requested"] == "-"]
    stats = dict(
        games=starts,
        skipped=skips,
        positive=len(pos),
        negative=len(neg),
        correct_offers=sum(r.get("offered") == r["requested"] for r in pos),
        verified=sum(r["result"] == "taken" for r in pos),
        stopped=sum(r["result"] == "stop" for r in neg),
        early=sum(r["result"] == "early" for r in rows),
        calls=sum(bool(e["model"]) for r in rows for e in r["events"]),
        offer_ms=timing(
            [r["events"][0]["ms"] for r in pos if r.get("offered") == r["requested"]]
        ),
    )
    return dict(stats=stats, rows=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--group", choices=HASHES, default="take")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--current-only", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for ai in (False, True):
        with client(ai, stock_counts=True) as adviser:
            for generation in (
                ("current",) if args.current_only else ("previous", "current")
            ):
                mode = generation + ("" if ai else "_off")
                data = run(args.group, mode, adviser)
                print(mode, data["stats"], flush=True)
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )


if __name__ == "__main__":
    main()
