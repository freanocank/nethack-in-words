"""Use the same pending state per comparison and count actual rations afterwards."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import actions
from experiments.round6.replay import rations
from experiments.round8.replay import contents, label, stale_confirm
from experiments.round9.replay import MOVE_ONE, confirm
from experiments.round55.replay import say
from experiments.round57.compare import session
from experiments.round60.train import load
from test_real import finish_messages, isolated_game

HASHES = {
    "stock": "0028e8514ad8cfe04e45bcefc4e24f32653c9ae3338c181121efb73c334f3f9f",
    "field": "84b9ad774d56c0e7eeaf4ceeb269448d649aa7181035ef1528ace3957a72e0e2",
}


def seed(g, row, action):
    n = row["total"] - 1 if action == "retrieve" else 1
    text = "放下一份口粮" if action == "drop" else f"把{n}份口粮放进麻袋"
    say(g, row, text)
    confirm(g, label("drop_some" if action == "drop" else "stash_some", n))
    assert rations(g) == row["total"] - n
    row["turn"] = g.frame.stats["turn"]


def trial(g, row, action, pos, neg, adviser, heads):
    take = action == "retrieve"
    undo = ["\x1b"] if take else []
    g.adviser = adviser
    g.paired_edits = g.transfer_previews = True
    total = row["total"] = rations(g)
    assert total >= 3
    seed(g, row, action)
    before = [total - 1, 1]
    after = [total - 3, 3]
    wanted = dict(
        places={"stash": "PS", "retrieve": "SP", "drop": "PF"}[action],
        before=before,
        after=after,
        target="口粮",
        moved=2,
    )
    filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
    for mode in ("previous", "off", "rules", *heads):
        g.adviser = None if mode == "off" else adviser
        g.stock_goals = mode != "previous"
        for k, v in filters.items():
            setattr(g, k, None if mode == "off" else v)
        g.total_filter = heads.get(mode)
        for positive, text in ((False, neg), (True, pos)):
            entry = dict(mode=mode, positive=positive, events=[])
            row["checks"].append(entry)
            say(g, entry, MOVE_ONE[action + "_keep"])
            expected = label(action + "_some", 1)
            plan = g.pending["intent"].copy()
            assert actions.normalize(plan) == expected
            frame = g.frame
            event = say(g, entry, text)
            panel = g.state()["followup"] or {}
            view = panel.get("projection")
            entry.update(
                view=view,
                source=g.source,
                timing=g.events[-1]["timing"],
                pending=bool(g.pending),
            )
            expected = label(action + "_some", 2)
            proposal = actions.normalize(g.pending["intent"]) if g.pending else None
            entry["proposal"] = proposal
            assert g.frame.stats == frame.stats
            if not view:
                if g.pending:
                    assert mode == "previous"
                    say(g, entry, "取消")
                assert event["keys"] in ([], undo) and not g.pending
                stale_confirm(g)
                continue
            assert proposal == expected and g.pending["at"] == g.frame.fingerprint
            assert (
                view == wanted
                and g.frame.stats == frame.stats
                and g.frame.mode == frame.mode
            )
            assert (
                event["keys"]
                == {
                    "stash": ["a", plan.get("bag", {}).get("letter"), "o", "\x1b"],
                    "retrieve": [],
                    "drop": [":"],
                }[action]
            )
            assert not g.events[-1]["reviewable"]
            if not positive or mode != "current":
                assert say(g, entry, "取消")["keys"] == undo and not g.pending
                stale_confirm(g)
                continue
            assert g.events[-1]["prediction"] == expected
            say(g, entry, "确定")
            assert not g.pending and g.events[-1]["prediction"] == expected
            finish_messages(g)
            assert g.refresh()
            stale_confirm(g)
            contents(
                g,
                total - 3 if action == "drop" else total,
                3 if action == "stash" else total - 3 if take else 0,
            )
            if action == "drop":
                result = g.press(":")
                assert "3 " in result.message and "food rations" in result.message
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
    p.add_argument("--prior", type=Path)
    p.add_argument("--deployed", action="store_true")
    args = p.parse_args()
    src = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(src.read_bytes()).hexdigest() == HASHES[args.group]
    args.out.mkdir()
    with session() as adviser:
        previews = adviser.forecast_classifier()
        pairs = adviser.pair_classifier()
        settings = adviser.pickup_classifier()
        heads = {}
        if args.prior:
            heads["prior"] = load(args.prior, "tuned")
        heads.update(
            frozen=load(args.model, "frozen"),
            current=adviser.total_classifier()
            if args.deployed
            else load(args.model, "tuned"),
        )
        for f in heads.values():
            f("背包里补到两份")
        for i, line in enumerate(src.read_text().splitlines()):
            action, pos, neg = line.split("\t")
            row = dict(action=action, checks=[], events=[], verified=False)
            with isolated_game("archeologist") as g:
                g.preview_filter = previews
                g.pair_filter = pairs
                g.setting_filter = settings
                try:
                    trial(g, row, action, pos, neg, adviser, heads)
                    print(
                        i,
                        [
                            (r["mode"], r["positive"])
                            for r in row["checks"]
                            if r["view"]
                        ],
                        flush=True,
                    )
                finally:
                    (args.out / f"{i:02d}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )


if __name__ == "__main__":
    main()
