"""One native frame per run. Preview all modes without issuing a key."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import spoken_actions as shared
from experiments.checkpoint53.preview import options
from experiments.round42.opening import client
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
DIGEST = {
    "final": "923b39c5cd1dc83107f8b8f1789c171f9a5a727fe8944396af2a45fc0305ba2f",
    "field": "ada9953c34567bf536717ba835e048f04175d0420d08cac77871face072e3114",
    "play": "47b80ab8c685b5b24e1ea6163b2be677f5524e3586911046624cba4c5b952459",
    "mixed": "e90eafff69b41b7839c2bc38dec1a91f49437315ff822fa38916157688157f59",
}


def read(group):
    path = HERE / (group + ".tsv")
    assert sha256(path.read_bytes()).hexdigest() == DIGEST[group]
    return [line.split("\t") for line in path.read_text().splitlines()]


def match(label, plan):
    fields = label.split(":")
    expected = dict(op=fields[0])
    for f in fields[1:]:
        if f.isdecimal():
            expected["count"] = int(f)
        else:
            expected["target"] = f
    actual = {
        k: v
        for k, v in plan.items()
        if k in ("op", "target", "count", "direction") and v != ""
    }
    return actual == expected and not plan.get("watch")


def modes(g, adviser):
    filters = {
        k: v
        for k, v in vars(g).items()
        if k.endswith("_filter") and k != "action_filter"
    }
    model = shared.load()
    for name in ("off", "previous", "rules_off", "rules", "shared", "current"):
        on = name in ("previous", "rules", "current")
        g.adviser = adviser if on else None
        for k, v in filters.items():
            setattr(g, k, v if on else None)
        g.action_filter = model if name in ("current", "shared") else None
        g.spoken_commands = name not in ("off", "previous")
        yield name


def run(group):
    pairs = read(group)
    rows = []
    with (
        client(True, **options(53, True)) as adviser,
        isolated_game("archeologist") as g,
    ):
        frame = g.frame.snapshot()
        with patch.object(
            g.tty, "send", side_effect=AssertionError("unexpected input")
        ) as send:
            for mode in modes(g, adviser):
                g.preview("看看我现在带着些啥")
                for label, positive, negative in pairs:
                    for pos, text in [(False, negative), (True, positive)]:
                        start = perf_counter()
                        p = g.preview(text)
                        ms = round(1000 * (perf_counter() - start), 4)
                        plan = g.preview_cache["intent"]
                        ok = (
                            match(label, plan)
                            if pos
                            else plan["op"]
                            in ("unsafe", "unknown", "info", "cancel", "help", "no")
                        )
                        rows.append(
                            dict(
                                mode=mode,
                                positive=pos,
                                text=text,
                                expected=label if pos else "reject",
                                ok=ok,
                                plan=plan,
                                source=p["source"],
                                ms=ms,
                            )
                        )
                assert g.frame.snapshot() == frame and not g.pending
                send.assert_not_called()
                subset = [r for r in rows if r["mode"] == mode]
                print(
                    mode,
                    sum(r["ok"] and r["positive"] for r in subset),
                    sum(not r["ok"] and not r["positive"] for r in subset),
                )
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("group", choices=["mixed", "field", "final"])
    p.add_argument("output", type=Path)
    args = p.parse_args()
    with args.output.open("x") as out:
        json.dump(run(args.group), out, ensure_ascii=False, indent=2)
        out.write("\n")
