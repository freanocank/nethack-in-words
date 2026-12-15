"""Replay each held-out pair in a fresh private native game."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from experiments.round6.replay import rations
from experiments.round8.replay import contents, label, stale_confirm
from experiments.round9.replay import MOVE_ONE, REQUEST, confirm, prepare
from experiments.round10.replay import preview
from experiments.round55.replay import say
from experiments.round57.compare import session
from test_real import isolated_game

NATIVE = "efedc329fc2a5d258a06020ca3c340448f1373d020a2b24117d477433ffab957"
HASH = "6aeb6db0bc4d9549ac15905f5a110196bff9b82e19cce8ff9e25656aa7ddc1c2"


def intention(verb, code):
    return label(verb + ("_some" if code[0] == "m" else "_keep"), int(code[1:]))


def trial(g, row, line, adviser, heads):
    verb, old, new, pos, neg = line.split("\t")
    action = verb + "_keep"
    start = (MOVE_ONE if old == "m1" else REQUEST)[action]
    initial = rations(g)
    row.update(
        initial=initial,
        direction=verb,
        prior=intention(verb, old),
        goal=intention(verb, new),
    )
    assert initial >= 3 and g.revisions
    g.adviser = adviser
    prepare(g, initial, action)
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    undo = ["\x1b"] if verb == "retrieve" else []
    for mode in ("previous", "off", "rules", *heads):
        g.paired_edits = mode != "previous"
        g.adviser = adviser if mode != "off" else None
        for key, value in filters.items():
            setattr(g, key, value if mode != "off" else None)
        g.pair_filter = heads.get(mode)
        for ok, text in ((False, neg), (True, pos)):
            check = dict(mode=mode, positive=ok, events=[])
            row["checks"].append(check)
            say(g, check, start)
            preview(g, row["prior"], initial)
            frame = g.frame.snapshot()
            prior = g.pending["intent"]
            result = say(g, check, text)
            check.update(
                source=g.source,
                accepted=bool(g.pending),
                ms=g.events[-1]["timing"]["total_ms"],
            )
            if not g.pending:
                assert result["keys"] == undo
                stale_confirm(g)
                continue
            assert ok and not result["keys"] and not g.events[-1]["reviewable"]
            preview(g, row["goal"], initial)
            assert g.frame.snapshot() == frame
            for k in ("expected", "bag", "target"):
                assert prior.get(k) == g.pending["intent"].get(k)
            if mode != "current":
                assert say(g, check, "取消")["keys"] == undo and not g.pending
                continue
            confirm(g, row["goal"])
            moved = initial - int(new[1:]) if new[0] == "k" else int(new[1:])
            bag = {"stash": moved, "retrieve": initial - moved, "drop": 0}[verb]
            contents(g, initial - moved if verb == "drop" else initial, bag)
            row["verified"] = dict(
                moved=moved, carried=rations(g), stored=bag, turn=g.frame.stats["turn"]
            )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--native", action="store_true")
    p.add_argument("--candidate", type=Path)
    args = p.parse_args()
    src = Path(__file__).with_name("native.tsv" if args.native else "play.tsv")
    assert sha256(src.read_bytes()).hexdigest() == (NATIVE if args.native else HASH)
    args.out.mkdir()
    with session() as adviser:
        # Use the same shared encoder and worker as the desktop launcher.
        f = adviser.pair_classifier()
        adviser.pickup_classifier()("查看自动拾取状态")
        assert f("不是留数份,是存数份")[0] == "last"
        heads = {"current": f}
        if args.candidate:
            from experiments.round58.train import load

            heads = {
                "extra": f,
                "frozen": load(args.candidate, "frozen"),
                "current": load(args.candidate, "tuned"),
            }
        for i, line in enumerate(src.read_text().splitlines()):
            row = dict(checks=[])
            with isolated_game("archeologist") as g:
                try:
                    trial(g, row, line, adviser, heads)
                    print(i, row.get("verified"), flush=True)
                finally:
                    (args.out / f"{i:02d}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )


if __name__ == "__main__":
    main()
