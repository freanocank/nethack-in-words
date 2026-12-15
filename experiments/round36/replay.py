"""Check edits before a single-use walk in fresh, unmodified NetHack sessions."""

import argparse
import json
import os
from collections import Counter
from functools import partial
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round15.replay import preview, quiet
from experiments.round35.replay import WALK, confirm
from test_real import isolated_game

CLIENT = partial(
    Adventure, route_steps=True, watch_turns=True, walk_edits=True, dialogue_mode=True
)


def revise(g, row, path, text, n):
    before = g.pending["length"]
    plan = g.walk_plan
    state, event = quiet(g, row, "edit", text)
    x, y = path["points"][n - 1]
    label = f"最多 {n} 步至 ({x},{y})"
    check(
        state["pending"] == "route_walk"
        and state["walk_length"] == n
        and state["walk_summary"] == label
        and label in event["reply"]
        and not event["reviewable"]
        and event["path"] == path
        and g.walk_plan == plan,
        "wrong_revision",
    )
    row.setdefault("edits", []).append(
        dict(
            text=text,
            before=before,
            after=n,
            endpoint=[x, y],
            turn=g.frame.stats["turn"],
        )
    )


def trial(g, row):
    path = preview(g, row)
    if not path or len(path["points"]) < 3:
        return "short"
    state, event = quiet(g, row, "offer", WALK)
    if not state["pending"]:
        row["reason"] = event["reply"]
        return "refused"
    row["path"] = path
    bad = ("上一步走多了", "步数增加到了三步", "改成两步，确定", "少走一步然后下楼")
    text = bad[row["index"] % len(bad)]
    state, event = quiet(g, row, "reject", text)
    check(
        not state["pending"] and not g.walk_plan and not event["reviewable"],
        "accept_report",
    )
    check(not quiet(g, row, "stale", "确定")[0]["pending"], "reuse")
    path = preview(g, row, tuple(path["goal"]))
    check(
        path == row["path"]
        and quiet(g, row, "offer", WALK)[0]["pending"] == "route_walk",
        "reoffer",
    )
    revise(g, row, path, "把这段缩到一步", 1)
    revise(g, row, path, "把步数加到三步", 3)
    revise(g, row, path, "比刚才少走一步", 2)
    limit = 2
    if row["index"] % 2:
        limit = 3
        revise(g, row, path, "再走多一格", limit)
    return confirm(g, row, path, limit)


def run(n, play=trial, role="valkyrie"):
    rows = []
    for i in range(n):
        row = dict(index=i, ms={}, inspections=[], walks=[])
        rows.append(row)
        try:
            with patch("test_real.Adventure", CLIENT), isolated_game(role) as g:
                row["result"] = play(g, row)
        except Exception as e:
            row.update(result="failure", error=repr(e)[:220])
    times = [x for row in rows for x in row["ms"].get("edit", [])]
    return dict(
        results=Counter(row["result"] for row in rows),
        confirmed=sum(len(r["walks"]) for r in rows),
        moves=sum(len(w["keys"]) // 4 for row in rows for w in row["walks"]),
        edit_ms=timing(times) if times else {},
        trials=rows,
    )


def main(play=trial, role="valkyrie"):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=48)
    os.environ["NH_FAST_TTY"] = "1"
    data = run(p.parse_args().games, play, role)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if not data["moves"] or data["results"]["failure"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
