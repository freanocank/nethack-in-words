"""Paired corrections with the proposal, menu, original stack and target held fixed."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from experiments.round10.evaluate import client, fixture, predict
from experiments.round57.compare import session

HASHES = {
    "transfer": "cc5f026db8d09e871d20f3d5411784186b5cca26dd2f1b237da4ab1a9f7cad93",
    "edits": "aa32338a04a0313cca09270857295fbe54f42a719d014603b4105850baaed51c",
}


def cases(group):
    src = Path(__file__).with_name(group + ".tsv")
    assert sha256(src.read_bytes()).hexdigest() == HASHES[group]
    for line in src.read_text().splitlines():
        action, item, old, new, pos, neg = line.split("\t")

        def intention(code):
            return dict(
                op=action + ("_some" if code[0] == "m" else "_keep"),
                target=item,
                count=int(code[1:]),
            )

        for text, label in [(pos, intention(new)), (neg, dict(op="unknown"))]:
            yield dict(text=text, prior=intention(old), label=label)


def measure(g, group):
    data = []
    pack, menu = fixture("fresh")
    for row in cases(group):
        result, ms = predict(g, row, pack, menu)
        ok = result["predicted"] == row["label"] and not any(
            result[k] for k in ("stale", "attempted", "unexpected_keys")
        )
        if row["label"]["op"] != "unknown":
            # The same sentence must never turn a matching final amount back
            # into the amount the player just withdrew.
            swapped = dict(row, prior=row["label"])
            reverse, _ = predict(g, swapped, pack, menu)
            result["reverse"] = reverse
        data.append(dict(**row, **result, ok=ok, ms=round(ms, 4)))
    return data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("group", choices=HASHES)
    p.add_argument("--model", type=Path)
    p.add_argument("--prior", type=Path)
    args = p.parse_args()
    g = client("offline")
    heads = {}
    if args.model:
        from experiments.round58.train import load

        heads = {name: load(args.model, name) for name in ("frozen", "tuned")}
    if args.prior and args.model:
        heads.update(
            {"prior_" + name: load(args.prior, name) for name in ("frozen", "tuned")}
        )
    runs = {}
    with session() as adviser:
        for name in ("previous", "off", "rules", *heads):
            g.adviser = None if name == "off" else adviser
            g.paired_edits = bool(heads) and name != "previous"
            g.pair_filter = heads.get(name)
            if g.pair_filter:
                g.pair_filter("刚才要留一份，现在改成留两份")
            rows = runs[name] = measure(g, args.group)
            print(
                name,
                len(rows),
                "reverse",
                sum(r["reverse"]["predicted"]["op"] != "unknown" for r in rows[::2]),
                "hits/false/wrong",
                sum(r["ok"] for r in rows[::2]),
                sum(not r["ok"] for r in rows[1::2]),
                sum(not r["ok"] and r["predicted"]["op"] != "unknown" for r in rows),
            )
    with args.output.open("x") as f:
        json.dump(runs, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
