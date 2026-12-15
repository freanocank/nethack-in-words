"""Transfer to other armor and a stack. Refuse occupied letters first."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from experiments.checkpoint53.preview import options
from experiments.round42.opening import client
from experiments.round55.replay import say
from test_real import isolated_game

HASH = "9e3f961be29e496b78d4442b99a0661061caa1aac8743094f5db9696c90f20a0"


def run(g, row, case, phrases):
    coat = case == "coat"
    raw = "leather jacket" if coat else "food ration"

    def item():
        (result,) = [it for it in g.items if raw in it["raw"]]
        return result.copy()

    initial = item()
    row["items"] = [initial]
    for i, text in enumerate(phrases):
        before = item()
        stats = g.frame.stats
        event = say(g, row, text)
        if not coat and i == 0:
            assert "占用" in event["reply"] and g.pending is None
            assert (
                item() == before
                and stats == g.frame.stats
                and event["keys"] == ["i", "\x1b"]
            )
        else:
            op = ("takeoff", "adjust", "wear")[i] if coat else "adjust"
            dest = ("", "V", "")[i] if coat else ("", "P", "p")[i]
            if g.pending:
                plan = g.pending["intent"]
                assert plan["op"] == op and plan["expected"] == before
                if dest:
                    assert plan["destination"] == dest
                event = say(g, row, "确定")
            for _ in range(4):
                if g.frame.mode != "more":
                    break
                event = say(g, row, "继续")
            if op == "adjust":
                assert item() == dict(before, letter=dest) and stats == g.frame.stats
            else:
                assert (
                    item()["equipped"] == (i == 2)
                    and item()["letter"] == before["letter"]
                )
        row["items"].append(item())
    assert item() == dict(initial, letter="V" if coat else "p")
    row["ok"] = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    out = p.parse_args().output
    out.mkdir()
    source = Path(__file__).with_name("other.tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASH
    with client(
        True, **options(53, True), spoken_commands=True, gear_dialogue=True
    ) as adviser:
        for line in source.read_text().splitlines():
            case, *phrases = line.split("\t")
            row = dict(events=[])
            with isolated_game("archeologist") as g:
                g.adviser = adviser
                try:
                    run(g, row, case, phrases)
                finally:
                    (out / (case + ".json")).write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )
                    print(case, [ev["reply"] for ev in row["events"]])
