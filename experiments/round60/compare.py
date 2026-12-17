"""Hold the observed rows fixed. Exercise proposal replacement without sending keys."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import torch

import inventory
from experiments.pilot import key
from experiments.round5.data import digest
from experiments.round60.replay import HASHES
from experiments.round60.test_totals import pending
from experiments.round60.train import HERE, load
from stock_goal import mask

MIXED = "5f23a4695662e0231b9957d2fcd957125b69c35b3cef57d1f26bdb289e81784c"
FOOD = {
    "口粮": "food ration",
    "苹果": "apple",
    "胡萝卜": "carrot",
    "梨": "pear",
    "香蕉": "banana",
    "橙子": "orange",
}


def stack(n, item):
    if not n:
        return []
    form = f"{n} uncursed {FOOD[item]}s" if n > 1 else f"an uncursed {FOOD[item]}"
    return inventory.parse_inventory(f"Comestibles\n d - {form}\n (end)")


def rows():
    for name, sha in {**HASHES, "mixed": MIXED}.items():
        path = HERE / (name + ".tsv")
        assert digest(path) == sha
        for line in path.read_text().splitlines():
            op, *condition, pos, neg = line.split("\t")
            item, n, goal = condition or ("口粮", "1", "3")
            for text, valid in ((pos, True), (neg, False)):
                yield name, op, item, int(n), int(goal), text, valid


def run(data, f):
    results = {}
    for name, op, item, n, goal, text, valid in data:
        stats = results.setdefault(
            name, dict(raw=[0, 0], guarded=[0, 0], misses=[], wrong=[])
        )
        if f:
            label, p = f(mask(text))
            stats["raw"][int(not valid)] += int(label == "total" and p >= f.threshold)
        s = pending(op + "_some")
        g = s.game
        g.total_filter = f
        src, dest = stack(6, item), stack(n, item)
        assert inventory.candidates(src, "inspect", item) == src and src
        assert sum(x["count"] for x in inventory.candidates(dest, "inspect", item)) == n
        g.pending["intent"].update(target=item, expected=src[0])
        with patch("transfer_preview.rows", return_value=(src, dest)):
            s.say(text)
        view = (g.pending or {}).get("projection")
        if g.pending:
            assert (
                view
                and view["before"] == [6, n]
                and view["after"] == [6 - goal + n, goal]
            )
            assert g.pending["intent"]["count"] == goal - n
        stats["guarded"][int(not valid)] += int(bool(view))
        if bool(view) != valid:
            stats["misses" if valid else "wrong"].append(text)
    return results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("models", type=Path, nargs="+")
    args = p.parse_args()
    torch.set_num_threads(1)
    data = list(rows())
    reserved = {key(mask(r[-2])) for r in data}
    results = {"rules": run(data, None)}
    for path in args.models:
        for split in ("train", "dev"):
            src = json.loads((path / (split + ".json")).read_text())
            assert not reserved.intersection(key(s) for s, _ in src)
        results[path.name] = run(data, load(path, "tuned"))
    with args.out.open("x") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
