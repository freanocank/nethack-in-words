"""Run the selected branch through the real adviser and a private vanilla TTY."""

import argparse
import json
from pathlib import Path

from experiments.round55.replay import say
from experiments.round57.compare import cases, session
from pickup_setting import LABEL
from test_real import isolated_game

READ = ["O", "\x1b"]
SWITCH = READ + ["@"] + READ


def change(g, row, text, on):
    before = g.frame.stats
    r = say(g, row, text)
    assert r["keys"] == READ and g.pending and g.pending["intent"]["was"] is not on
    assert g.pending["intent"]["target"] == LABEL["on" if on else "off"]
    r = say(g, row, "确定")
    assert r["keys"] == SWITCH and g.setting_focus["on"] is on and not g.pending
    assert g.frame.stats == before and g.native.startswith(
        "Autopickup: " + ("ON" if on else "OFF")
    )


def run(g, row, expected, text):
    p = g.preview(text)
    plan = g.preview_cache["intent"]
    row.update(source=p["source"], op=plan["op"], target=plan.get("target"))
    before = g.frame.stats
    if plan["op"] != "autopickup":
        assert plan["op"] == "unsafe"
        assert not say(g, row, text)["keys"] and not g.pending
        return "reject" if expected == "stop" else "miss"
    assert expected != "stop" and row["target"] == LABEL[expected]
    if expected == "query":
        r = say(g, row, text, p["preview_id"])
        assert r["keys"] == READ and not g.pending and g.setting_focus["on"] is False
        return "read"
    on = expected == "on"
    if not on:
        change(g, row, "开启自动拾取", True)
    assert (
        say(g, row, text, p["preview_id"] if on else None)["keys"] == READ and g.pending
    )
    assert not say(g, row, "取消")["keys"] and not g.pending
    assert not say(g, row, "确定")["keys"] and not g.pending
    change(g, row, text, on)
    assert say(g, row, text)["keys"] == READ and not g.pending
    assert say(g, row, "现在开着吗？")["keys"] == READ and not g.pending
    change(g, row, "恢复刚才的设置", not on)
    assert g.frame.stats == before
    return "restored"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    out = p.parse_args().out
    out.mkdir()
    with session() as adviser:
        f = adviser.pickup_classifier()
        assert f("查看自动拾取状态")[0] == "query"
        for i, (y, text) in enumerate(cases("final")):
            row = dict(text=text, want=y, events=[])
            with isolated_game("archeologist") as g:
                g.adviser = adviser
                g.setting_filter = f
                stats = g.frame.stats
                try:
                    row["result"] = run(g, row, y, text)
                    assert g.frame.stats == stats and not g.pending
                    print(i, row["result"], flush=True)
                finally:
                    (out / f"{i:02d}.json").write_text(
                        json.dumps(row, ensure_ascii=False, indent=2) + "\n"
                    )


if __name__ == "__main__":
    main()
