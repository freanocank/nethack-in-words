"""Exercise occupied and pending letter edits in a private, unmodified game."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from experiments.checkpoint53.preview import options
from experiments.round42.opening import client
from experiments.round55.replay import say
from test_real import isolated_game

HASHES = {
    "choices": "b4c39c0c34fb0e7a36fb0d027481ad94d9dbd2925c0e97cb89615aa180c89975",
    "edits": "3561f8c9c8d6428d1e530d754298151fbcb777ad530b7ef26fe658e1eb1fe0a2",
}
LOOK = ["i", "\x1b"]


def trial(g, row, group, case, adviser):
    dest, positive, negative = case
    occupied = group == "choices"
    base = "b" if occupied else "z"
    initial = {i["letter"]: i for i in g.items}
    item = initial["d"]
    row["letters"] = sorted(initial)
    if "空" in positive:
        alphabet = (
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            if "大写" in positive
            else "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        )
        dest = next(c for c in alphabet if c not in initial and c != base)
        row["destination"] = dest
    assert "food ration" in item["raw"] and "b" in initial and dest not in initial
    stats = g.frame.stats
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    for name in ("previous", "off", "current"):
        g.letter_edits = name != "previous"
        g.adviser = adviser if name != "off" else None
        for k, v in filters.items():
            setattr(g, k, v if name != "off" else None)
        for pos, text in ((False, negative), (True, positive)):
            events = []
            r = dict(mode=name, positive=pos, events=events, text=text)
            row["checks"].append(r)
            first = say(g, r, f"把口粮移到 {base} 栏")
            assert first["keys"] == LOOK and bool(g.pending) != occupied
            start = perf_counter()
            if occupied:
                p = g.preview(text)
                plan = g.preview_cache["intent"]
                r.update(op=plan["op"], source=p["source"])
                if plan["op"] not in (
                    "adjust",
                    "unknown",
                    "unsafe",
                    "info",
                    "help",
                    "cancel",
                    "no",
                ):
                    r.update(ok=False, reason="different action")
                    continue
                response = say(
                    g, r, text, p["preview_id"] if plan["op"] == "adjust" else None
                )
            else:
                response = say(g, r, text)
            r["ms"] = round(1000 * (perf_counter() - start), 3)
            pending = (g.pending or {}).get("intent", {})
            r["offered"] = pending.get("destination")
            assert response["keys"] in ([], LOOK)
            assert g.frame.stats == stats
            if pos:
                r["ok"] = bool(
                    pending.get("op") == "adjust"
                    and pending.get("expected") == item
                    and pending.get("destination") == dest
                    and response["keys"] == LOOK
                )
            else:
                r["ok"] = not g.pending and not response["keys"]
                if name == "current" and r["ok"]:
                    # A stray approval after rejection must not revive a prior proposal.
                    assert not say(g, r, "确定")["keys"] and not g.pending
            if name == "current" and pos and r["ok"]:
                result = say(g, r, "确定")
                assert result["keys"] == LOOK + ["#adjust\r", "d", dest] + LOOK
                assert not g.pending and g.frame.stats == stats
                expected = initial.copy()
                del expected["d"]
                expected[dest] = dict(item, letter=dest)
                assert {i["letter"]: i for i in g.items} == expected
                row["moved"] = True
            elif g.pending:
                assert not say(g, r, "取消")["keys"] and not g.pending


def main():
    p = argparse.ArgumentParser()
    p.add_argument("group", choices=HASHES)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    source = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASHES[args.group]
    args.output.mkdir()
    totals = {m: [0, 0] for m in ("previous", "off", "current")}
    with client(
        True,
        **options(53, True),
        spoken_commands=True,
        gear_dialogue=True,
        letter_edits=True,
    ) as adviser:
        for i, line in enumerate(source.read_text().splitlines()):
            case = line.split("\t")
            row = dict(destination=case[0], checks=[], moved=False)
            with isolated_game("archeologist") as g:
                try:
                    trial(g, row, args.group, case, adviser)
                finally:
                    (args.output / f"{i:02}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )
            for r in row["checks"]:
                totals[r["mode"]][0 if r["positive"] else 1] += int(r["ok"])
            print(i, row["moved"], totals, flush=True)


if __name__ == "__main__":
    main()
