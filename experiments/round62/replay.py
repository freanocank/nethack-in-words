"""Compare final carried counts on mixed piles in isolated vanilla games."""

import argparse
import json
import random
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pack_topup
from experiments.round6.replay import rations
from experiments.round8.replay import stale_confirm
from experiments.round16 import replay as native
from experiments.round55.replay import say
from experiments.round57.compare import session
from experiments.round62.train import load
from test_real import finish_messages, isolated_game

HASHES = {
    "direct": "6c56c66a02394c5ec9ba3c60604859be6c5f900779f543174c6c0b4bc9c6d364",
    "edits": "9efc9ad251ba7abdc1276528046651001be0c78624d6d2db84ad3d2b9666f6cb",
}


def trial(g, row, i, pos, neg, adviser, heads):
    goal = row["goal"]
    floor = rations(g) - 1
    assert floor >= goal - 1
    row.update(
        pile=Counter({"food ration": floor, "pick-axe": 1, "sack": 1}),
        target="food ration",
        amount=goal - 1,
    )
    native.setup(g, row, random.Random(6200 + i))
    g.direct_goals = g.stock_goals = g.paired_edits = g.transfer_previews = True
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    for mode in ("previous", "off", "rules", *heads):
        g.pack_goals = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        g.pack_goal_filter = g.pack_edit_filter = heads.get(mode)
        for positive, text in ((False, neg), (True, pos)):
            entry = dict(mode=mode, positive=positive, events=[], text=text)
            row["checks"].append(entry)
            frame = g.frame
            if row["group"] == "edits":
                say(g, entry, "捡起一份口粮" if goal == 3 else "捡起两份口粮")
                assert g.pending and g.pending["count"] == 4 - goal
                event = say(g, entry, text)
            else:
                preview = g.preview(text)
                assert g.frame is frame and not g.pending
                entry["title"] = preview.get("stock_goal")
                event = say(g, entry, text, preview["preview_id"])
            view = g.state()["pack_projection"]
            proposed = (g.pending or {}).get("count")
            entry.update(
                view=view,
                proposed=proposed,
                source=g.source,
                timing=g.events[-1]["timing"],
                pending=bool(g.pending),
            )
            assert frame.stats == g.frame.stats
            if not view:
                if g.pending:
                    say(g, entry, "取消")
                if mode != "previous":
                    assert not event["keys"], event
                assert not g.pending
                stale_confirm(g)
                continue
            assert (
                proposed == goal - 1
                and view == f"背包 1 → {goal} · 脚下 {floor} → {floor - goal + 1}"
            )
            assert (
                g.pending["at"] == g.frame.fingerprint
                and not g.events[-1]["reviewable"]
            )
            if row["group"] == "direct":
                assert entry["title"]
            assert event["keys"] == ["i", "\x1b", ":", " "], event
            if not positive or mode != "current":
                assert not say(g, entry, "取消")["keys"] and not g.pending
                stale_confirm(g)
                continue
            say(g, entry, "确定")
            assert not g.pending
            native.audit_menu(row, g.steps, explicit_count=True)
            finish_messages(g)
            assert g.refresh()
            stale_confirm(g)
            actual = native.counts(g.items)
            remaining = native.floor_counts(native.inspect(g))
            moved = Counter({"food ration": goal - 1})
            assert actual == row["before"] + moved and remaining == row["pile"] - moved
            assert g.frame.stats["turn"] == row["turn"] + 1
            row.update(
                verified=True,
                carried=actual["food ration"],
                remaining=remaining,
                final_turn=g.frame.stats["turn"],
            )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("group", choices=HASHES)
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--deployed", action="store_true", help="Use the selected models on a replay"
    )
    args = p.parse_args()
    src = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(src.read_bytes()).hexdigest() == HASHES[args.group]
    args.out.mkdir()
    with session() as adviser:
        totals = adviser.total_classifier()
        preview = adviser.forecast_classifier()
        pairs = adviser.pair_classifier()
        settings = adviser.pickup_classifier()
        heads = dict(
            prior=totals,
            frozen=load(args.model, "frozen"),
            tuned=load(args.model, "tuned"),
            current=pack_topup.light(args.model / "light.json"),
        )
        if args.deployed and args.group == "edits":
            heads["current"] = totals
        for f in heads.values():
            f("把背包里补到两份")
        for i, line in enumerate(src.read_text().splitlines()):
            n, pos, neg = line.split("\t")
            row = dict(group=args.group, goal=int(n), checks=[], verified=False)
            with isolated_game("archeologist") as g:
                g.request_filter = g.total_filter = totals
                g.preview_filter = preview
                g.pair_filter = pairs
                g.setting_filter = settings
                try:
                    trial(g, row, i, pos, neg, adviser, heads)
                    print(
                        i, [e["mode"] for e in row["checks"] if e["view"]], flush=True
                    )
                finally:
                    (args.out / f"{i:02d}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )


if __name__ == "__main__":
    main()
