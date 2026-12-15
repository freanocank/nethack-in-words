"""Compare on each live frame, then verify the exact change and restored armor."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import gear_dialogue
from experiments.checkpoint53.preview import options
from experiments.round42.opening import client
from test_real import isolated_game

DIGEST = {"story": "1effc8170eb00773e47784216b2d11aabd05ac03e0685983e73b20dc2c6fe897"}


def say(g, row, text, ticket=None):
    event = g.act(text, typed=True, preview_id=ticket)["events"][-1]
    row["events"].append(
        dict(
            text=text,
            op=event["op"],
            reply=event["reply"],
            turn=event["turn"],
            keys=[s["key"] for s in g.steps],
            message=event["message"],
        )
    )
    return row["events"][-1]


def compare(g, row, adviser, op, positive, negative, letter):
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    view = g.frame.snapshot()
    for name in ("previous", "off", "current"):
        g.gear_dialogue = name != "previous"
        g.adviser = adviser if name != "off" else None
        for key, v in filters.items():
            setattr(g, key, v if name != "off" else None)
        for pos, text in ((False, negative), (True, positive)):
            start = perf_counter()
            preview = g.preview(text)
            ms = round((perf_counter() - start) * 1000, 4)
            p = g.preview_cache["intent"]
            if not pos:
                ok = p["op"] in ("unknown", "unsafe", "help", "info", "cancel", "no")
            elif op == "adjust":
                ok = (
                    p["op"] == op
                    and p.get("destination") == letter
                    and p.get("subject") == "软呢帽"
                )
            else:
                ok = p["op"] == op and p.get("target") == "软呢帽"
            row["checks"].append(
                dict(
                    mode=name,
                    stage=op,
                    positive=pos,
                    text=text,
                    ok=ok,
                    ms=ms,
                    op=p["op"],
                    label=preview["prediction"],
                )
            )
            assert not g.pending and view == g.frame.snapshot()
    if not ok:
        return False
    say(g, row, positive, preview["preview_id"])
    if not g.pending:
        return False
    plan = g.pending["intent"]
    assert g.pending["type"] == "confirm" and plan["op"] == op
    assert plan["expected"] == row["before_" + op]
    assert not plan["expected"]["equipped"] and g.frame.stats == view["stats"]
    return True


def run(g, row, adviser, case):
    dest, change, wear, nochange, nowear = case
    row["letter"] = dest
    g.adviser = adviser
    say(g, row, "摘下软呢帽")
    if g.pending:
        assert g.pending["intent"]["op"] == "takeoff"
        say(g, row, "确定")
    item = gear_dialogue.active(g)
    if not item or item["equipped"]:
        return "no anchor"
    row["before_adjust"] = item
    turn = g.frame.stats["turn"]
    if not compare(g, row, adviser, "adjust", change, nochange, dest):
        return "adjust declined"
    event = say(g, row, "确定")
    expected = dict(item, letter=dest)
    if not gear_dialogue.active(g):
        return "unverified adjustment"
    assert gear_dialogue.active(g) == expected and event["turn"] == turn
    assert event["keys"] == [
        "i",
        "\x1b",
        "#adjust\r",
        item["letter"],
        dest,
        "i",
        "\x1b",
    ]
    row["before_wear"] = expected
    if not compare(g, row, adviser, "wear", wear, nowear, dest):
        return "wear declined"
    event = say(g, row, "确定")
    after = gear_dialogue.active(g)
    if not after:
        return "unverified wear"
    assert (
        after["letter"] == dest and after["equipped"] and after["name"] == item["name"]
    )
    assert event["turn"] == turn + 1 and event["keys"] == [
        "i",
        "\x1b",
        "W",
        dest,
        "i",
        "\x1b",
    ]
    row["after"] = after
    return "ok"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("group", choices=DIGEST)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    source = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(source.read_bytes()).hexdigest() == DIGEST[args.group]
    args.output.mkdir()
    with client(
        True, **options(53, True), spoken_commands=True, gear_dialogue=True
    ) as adviser:
        for i, line in enumerate(source.read_text().splitlines()):
            row = dict(events=[], checks=[])
            with isolated_game("archeologist") as g:
                try:
                    row["result"] = run(g, row, adviser, line.split("\t"))
                finally:
                    (args.output / f"{i:02}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )
            print(i, row["result"], row["events"][-1]["reply"], flush=True)


if __name__ == "__main__":
    main()
