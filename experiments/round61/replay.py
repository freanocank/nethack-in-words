"""Standalone top-ups in a vanilla game. Never confirm a mismatch."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import actions
from experiments.round6.replay import rations
from experiments.round8.replay import contents, label, stale_confirm
from experiments.round55.replay import say
from experiments.round57.compare import session
from experiments.round60.replay import seed
from experiments.round61.train import load
from test_real import finish_messages, isolated_game

HASHES = {
    "source": "538d5fcbaf38dcd19d3ef75b0c567dc405c5be5d96aad0effe4a861e1d11e6e8",
    "direct": "e48f1b4fd88fd2834f285bdee44a270c06c03671ee0159430707b9425d6c54a6",
    "field": "4ab290b3934809a909fc5173d4ef9e655c81f74ac460bc4f5aca9a60cae9e0e6",
}


def trial(g, row, action, goal, pos, neg, adviser, heads):
    take = action == "retrieve"
    total = row["total"] = rations(g)
    assert total >= goal
    g.adviser = adviser
    g.stock_goals = g.paired_edits = g.transfer_previews = True
    seed(g, row, action)
    wanted = dict(
        places={"stash": "PS", "retrieve": "SP", "drop": "PF"}[action],
        before=[total - 1, 1],
        after=[total - goal, goal],
        target="口粮",
        moved=goal - 1,
    )
    expected = label(action + "_some", goal - 1)
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    for mode in ("previous", "off", "rules", *heads):
        g.direct_goals = mode != "previous"
        g.adviser = None if mode == "off" else adviser
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        g.request_filter = heads.get(mode)
        for positive, text in ((False, neg), (True, pos)):
            entry = dict(mode=mode, positive=positive, events=[])
            row["checks"].append(entry)
            frame = g.frame
            preview = g.preview(text)
            assert g.frame is frame and not g.pending
            event = say(g, entry, text, preview["preview_id"])
            view = (g.state()["followup"] or {}).get("projection")
            proposed = actions.normalize(g.pending["intent"]) if g.pending else None
            entry.update(
                view=view,
                proposal=proposed,
                source=g.source,
                timing=g.events[-1]["timing"],
                pending=bool(g.pending),
                title=preview.get("stock_goal"),
            )
            assert frame.stats == g.frame.stats
            if not view:
                if g.pending:
                    assert mode == "previous"
                    say(g, entry, "取消")
                if mode != "previous":
                    assert not event["keys"]
                assert not g.pending
                stale_confirm(g)
                continue
            assert (
                proposed == expected
                and view == wanted
                and g.pending["at"] == g.frame.fingerprint
            )
            assert preview["stock_goal"] and not g.events[-1]["reviewable"]
            keys = ["i", "\x1b"]
            if action == "drop":
                keys += [":"]
            else:
                keys += ["a", g.pending["intent"]["bag"]["letter"], "o"]
                if not take:
                    keys += ["\x1b"]
            assert event["keys"] == keys, (event["keys"], keys)
            if not positive or mode != "current":
                assert (
                    say(g, entry, "取消")["keys"] == (["\x1b"] if take else [])
                    and not g.pending
                )
                stale_confirm(g)
                continue
            say(g, entry, "确定")
            assert not g.pending and g.events[-1]["prediction"] == expected
            finish_messages(g)
            assert g.refresh()
            stale_confirm(g)
            contents(
                g,
                total - goal if action == "drop" else total,
                goal if action == "stash" else total - goal if take else 0,
            )
            if action == "drop":
                result = g.press(":")
                assert f"{goal} " in result.message and "food rations" in result.message
                row["floor"] = result.message
            row.update(
                verified=True, carried=rations(g), final_turn=g.frame.stats["turn"]
            )
            assert row["final_turn"] == row["turn"] + 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("group", choices=HASHES)
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--deployed", action="store_true")
    args = p.parse_args()
    src = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(src.read_bytes()).hexdigest() == HASHES[args.group]
    args.out.mkdir()
    with session() as adviser:
        preview = adviser.forecast_classifier()
        pairs = adviser.pair_classifier()
        settings = adviser.pickup_classifier()
        totals = adviser.total_classifier()
        heads = dict(
            prior=totals,
            frozen=load(args.model, "frozen"),
            current=adviser.request_classifier()
            if args.deployed
            else load(args.model, "tuned"),
        )
        for f in heads.values():
            f("把麻袋里补到两份")
        for i, line in enumerate(src.read_text().splitlines()):
            action, n, pos, neg = line.split("\t")
            row = dict(action=action, goal=int(n), checks=[], events=[], verified=False)
            with isolated_game("archeologist") as g:
                g.total_filter = totals
                g.preview_filter = preview
                g.pair_filter = pairs
                g.setting_filter = settings
                try:
                    trial(g, row, action, int(n), pos, neg, adviser, heads)
                    print(
                        i, [e["mode"] for e in row["checks"] if e["view"]], flush=True
                    )
                finally:
                    (args.out / f"{i:02d}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )


if __name__ == "__main__":
    main()
