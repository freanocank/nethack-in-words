"""Hold the native game screen fixed for paired comparisons. Never submit a preview."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import torch

import pickup_setting as setting
from experiments.checkpoint53.preview import options
from experiments.round42.opening import client
from experiments.round55.replay import say
from experiments.round57.train import load
from test_real import isolated_game

HASHES = {
    "final": "1bfff5dcab2d3cb9331ea0306c31f0f716a8988446542279894dc045f11efad5",
    "transfer": "2562fe326e8ec74e5a1deed81a0c206eec2be934fd96b921095b05f1b178f415",
    "commands": "1f6030ec469854316e0dede3aefb183c370d63eaf5809d9eb82087166e37c519",
    "field": "c4fdceb828defb6990a5a674e1f6fade00fcd523542b99aee96b34b9651e6523",
    "dialogue": "b8264b27eef002a75c1219d391fc88adeab08206985b9f36c0f273de2caf8cbd",
}


def cases(name):
    src = Path(__file__).with_name(name + ".tsv")
    assert sha256(src.read_bytes()).hexdigest() == HASHES[name]
    for line in src.read_text().splitlines():
        y, pos, neg = line.split("\t")
        yield y, pos
        yield "stop", neg


def session():
    return client(
        True,
        **options(53, True),
        spoken_commands=True,
        gear_dialogue=True,
        letter_edits=True,
        pickup_settings=True,
    )


def score(g, adviser, heads, name):
    base = {
        k: v
        for k, v in vars(g).items()
        if k.endswith("_filter") and k != "setting_filter"
    }
    frame = g.frame.snapshot()
    rows = []
    for mode in ("previous", "off", "rules", *heads):
        g.pickup_settings = mode != "previous"
        g.adviser = adviser if mode != "off" else None
        for k, v in base.items():
            setattr(g, k, v if mode != "off" else None)
        g.setting_filter = heads.get(mode)
        if g.setting_filter:
            g.setting_filter("查一下自动拾取")
        for expected, text in cases(name):
            t = perf_counter()
            p = g.preview(text)
            ms = round(1000 * (perf_counter() - t), 3)
            plan = g.preview_cache["intent"]
            op = plan["op"]
            target = plan.get("target")
            positive = expected != "stop"
            match = op == "autopickup" and target == setting.LABEL.get(
                "off" if expected == "restore" else expected
            )
            row = dict(
                text=text,
                want=expected,
                op=op,
                target=target,
                source=p["source"],
                ms=ms,
                model=mode,
                hit=match if positive else op != "autopickup",
            )
            if g.setting_filter and name != "dialogue":
                raw, prob = g.setting_filter(text.replace(" ", "").rstrip("。！!"))
                row.update(
                    raw=raw,
                    prob=round(prob, 7),
                    accepted=raw if prob >= g.setting_filter.threshold else "stop",
                )
            rows.append(row)
        assert g.frame.snapshot() == frame and not g.pending
    g.setting_filter = None
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--prior", type=Path)
    args = p.parse_args()
    torch.set_num_threads(1)
    heads = {k: load(args.model, k) for k in ("frozen", "tuned")}
    if args.prior:
        heads.update({"prior_" + k: load(args.prior, k) for k in ("frozen", "tuned")})
    with session() as adviser, isolated_game("archeologist") as g:
        data = dict(setup={"events": []}, checks={})
        for name in HASHES:
            if name == "dialogue":
                say(g, data["setup"], "开启自动拾取")
                say(g, data["setup"], "确定")
                assert g.setting_focus["undo"] is False and g.setting_focus["on"]
            with patch.object(
                g.tty, "send", side_effect=AssertionError("preview sent keys")
            ):
                rows = score(g, adviser, heads, name)
            data["checks"][name] = rows
            for mode in dict.fromkeys(r["model"] for r in rows):
                subset = [r for r in rows if r["model"] == mode]
                print(
                    name,
                    mode,
                    sum(r["hit"] and r["want"] != "stop" for r in subset),
                    sum(not r["hit"] and r["want"] == "stop" for r in subset),
                    [
                        r["text"]
                        for r in subset
                        if r["source"] == "模型" and r["op"] == "autopickup"
                    ],
                )
        with args.output.open("x") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
