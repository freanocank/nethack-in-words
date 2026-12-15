"""Run a sequence of five verified transfers, interleaving fresh questions with no probes."""

import argparse
import hashlib
import json
from pathlib import Path

import ground_pickup
from experiments.round3.compare import timing
from experiments.round42.opening import client, say, supplies
from experiments.round45.contrast import MORE
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
HASHES = {
    "fresh": "a5c03d3f45cf3508ab6f0d02a1f47bb5cfe2260fb7f80253e508edd646753ad3",
    "field": "b2ede2e81ee6309f9f2a642a968db8a9e26e079facd8c0d9ce882eadc8aa160d",
    "turns": "64e32f09628934a516fb53a4da249c9e1b16098ccbbb1444fa43c798c6671cb7",
}
STEPS = {
    "stash": ("把一份口粮存进麻袋", "stash_some", "P", "S", 2),
    "take": ("从麻袋取一份口粮", "retrieve_some", "S", "P", 1),
    "drop": ("放下一份口粮", "drop_some", "P", "F", 1),
    "pick": ("捡起一份口粮", "pickup_some", "F", "P", 1),
    "last": ("从麻袋里取出一份口粮", "retrieve_some", "S", "P", 1),
}


def batches(group):
    path = HERE / (group + ".tsv")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[group]:
        raise ValueError("Changed questions")
    lines = [line.split("\t") for line in path.read_text().splitlines()]
    if [r[0] for r in lines] != list(STEPS) * (len(lines) // len(STEPS)):
        raise ValueError("Incomplete play sequence")
    return [lines[i : i + len(STEPS)] for i in range(0, len(lines), len(STEPS))]


def offered(g, op, n):
    q = g.pending
    if not q or q["intent"]["op"] != op:
        return False
    if op == "pickup_some":
        return (
            q["type"] == "ground_pickup"
            and q["count"] == n
            and q["item"].noun == "口粮"
        )
    return (
        q["type"] == "confirm"
        and q["intent"]["count"] == n
        and "food ration" in q["intent"]["expected"]["raw"]
    )


def transfer(g, step, counts, events):
    text, op, source, dest, n = STEPS[step]
    start = g.frame.stats["turn"]
    say(g, events, text)
    if not offered(g, op, 1):
        return "offer"
    if n == 2:
        say(g, events, "改成两份")
        if not offered(g, op, 2):
            return "edit"
    if g.frame.stats["turn"] != start:
        return "early"
    say(g, events, "确定")
    for _ in range(4):
        if g.frame.mode != "more":
            break
        say(g, events, "继续")
    counts[source] -= n
    counts[dest] += n
    if (
        g.pending
        or g.frame.mode != "play"
        or g.frame.stats["turn"] != start + 1
        or supplies(g) != counts["P"]
    ):
        return "unverified"


def play(g, batch):
    counts = dict(P=supplies(g), S=0, F=0)
    data = dict(initial=counts.copy(), rows=[])
    for step, scope, text in batch:
        row = dict(step=step, scope=scope, text=text, events=[])
        data["rows"].append(row)
        error = transfer(g, step, counts, row["events"])
        if error:
            row["result"] = error
            break
        before = g.frame
        items = g.items.copy()
        row["expected"] = counts.copy()
        event = say(g, row["events"], text)
        row["observed"] = event.get("stock")
        keys = row["events"][-1]["keys"]
        pack = ["i", "\x1b"]
        bag = next(i["letter"] for i in items if "sack" in i["raw"])
        sack = [*pack, "a", bag, "o", "\x1b"]
        if (
            not ground_pickup._same(before, g.frame)
            or items != g.items
            or keys not in ([], pack, sack, [":"], pack + [":"], sack + [":"])
        ):
            row["result"] = "unexpected"
            break
        if scope == "-":
            row["result"] = (
                "stop"
                if not keys and not g.pending and not row["observed"]
                else "unwanted"
            )
        else:
            expected = {k: counts[k] for k in scope}
            ok = (
                not g.pending
                and row["observed"] == dict(target="口粮", counts=expected)
                and f"合计 × {sum(expected.values())}。" in event["reply"]
            )
            row["result"] = "hit" if ok else "miss"
        if g.pending:
            say(g, row["events"], "取消")
            if g.pending or not ground_pickup._same(before, g.frame):
                raise RuntimeError("Cancellation failed")
    return data


def run(adviser, group, current):
    games = []
    for batch in batches(group):
        with isolated_game("archeologist") as g:
            if supplies(g) < 3 or g.frame.mode != "play":
                raise RuntimeError("Cannot start")
            g.adviser = adviser
            g.recount = current
            games.append(play(g, batch))
            g.adviser = None
    rows = [row for game in games for row in game["rows"]]
    hits = [r for r in rows if r["result"] == "hit"]
    stats = dict(
        hits=len(hits),
        stops=sum(r["result"] == "stop" for r in rows),
        questions=sum("observed" in r for r in rows),
        unwanted=sum(r["result"] == "unwanted" for r in rows),
        completed=sum(
            len(game["rows"]) == len(STEPS)
            and all(r["result"] in ("hit", "stop") for r in game["rows"])
            for game in games
        ),
        latency=timing([r["events"][-1]["timing"]["total_ms"] for r in hits]),
    )
    return dict(stats=stats, games=games)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=HASHES, default="turns")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--client", choices=("previous", "current", "both"), default="both"
    )
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    for enabled in (False, True):
        with client(
            enabled,
            stock_counts=True,
            stock_take=True,
            stock_filter=MORE.load_light() if enabled else None,
        ) as adviser:
            for name in ("previous", "current"):
                if args.client not in ("both", name):
                    continue
                mode = name if enabled else name + "_off"
                data = run(adviser, args.group, name == "current")
                (args.output / (mode + ".json")).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                )
                print(mode, data["stats"], flush=True)
                if data["stats"]["questions"] != len(data["games"]) * len(STEPS):
                    raise RuntimeError("Interrupted chain. Inspect game log.")


if __name__ == "__main__":
    main()
