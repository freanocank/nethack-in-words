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
DIGEST = {"mixed": "e90eafff69b41b7839c2bc38dec1a91f49437315ff822fa38916157688157f59"}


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


def rules(text):
    args = shared.typed(text)
    if args:
        valid = [k for k in shared.LABELS if shared.bind(k, args)]
        if len(valid) == 1:
            return valid[0], 1
    return "reject", 0


rules.threshold = 1


def modes(g, adviser):
    filters = {
        k: v
        for k, v in vars(g).items()
        if k.endswith("_filter") and k != "action_filter"
    }
    model = shared.load()
    for name in ("off", "previous", "rules", "shared", "current"):
        on = name in ("previous", "rules", "current")
        g.adviser = adviser if on else None
        for k, v in filters.items():
            setattr(g, k, v if on else None)
        g.action_filter = model if name in ("current", "shared") else None
        if name == "rules":
            recover = shared.recover

            def baseline(text, prior, clock, model):
                def predict(_):
                    return rules(text)

                predict.threshold = 1
                return recover(text, prior, clock, predict)

            g.action_filter = rules
            with patch.object(shared, "recover", baseline):
                yield name
        else:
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
    p.add_argument("group", choices=DIGEST)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    with args.output.open("x") as out:
        json.dump(run(args.group), out, ensure_ascii=False, indent=2)
        out.write("\n")
