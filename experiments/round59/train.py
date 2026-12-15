"""Classify questions about a pending transfer, without access to game state."""

import argparse
import json
from pathlib import Path

import torch

from experiments.encoder import branch
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest

LABELS = ("stop", "forecast")
SEED = 5931
TRAIN = (
    (
        "存完 放进去以后 存进去之后 装好后 存入后",
        "拿出来以后 取完 取出来之后 拿完后 取出后",
        "扔掉以后 放下后 丢完 放完后 扔了之后",
    ),
    (
        "",
        "请问",
        "帮忙算算",
        "帮我算一下",
        "想知道",
        "能告诉我",
        "我想看看",
        "那",
        "照这样",
        "给我看看",
        "这样的话",
    ),
    (
        "还有几份 还剩多少 会有几份 总共有多少份 有多少口粮 能剩几份 还有多少个 会有多少苹果 一共多少 还剩几根 总数是多少",
        "应该留多少 怎么拿 几份合适 该放多少 再存两份 怎么改数量 能不能走 有什么用 先拿一份 还有几份就吃几份 几份比较好 再查多少份",
    ),
    (
        "先预览一下分配 算算最后的数量 看一下两边的变化 两边分别有几份 预计剩多少 现在有几份 最后会有多少 能算下结果吗 看下转移后的数量 要移几份 会移动多少 看一下前后各有几份",
        "好 确定 就这么办 取消 算了 是的 就这样 改成两份 改成留一份 改成几份 怎么办 怎样分配 按什么键 先放好再看看 如果我改成两份会怎样 我说的是扔两份 原先说错了 别改了 不用数了 我想知道怎么存 现在换成三个 拿几份吧 都放下吧 看看地图 直接执行 先移动再数一下 看箱子里有多少",
    ),
)
DEV = (
    ("存好以后 装入后", "取回以后 掏出来后", "丢下以后 放到地上后"),
    ("还想看看", "这次", "我问下", "这样一来"),
    (
        "会剩下几份 最后有多少 预计几份 现在有几个 还能有多少份",
        "应该要几份 有几份可以吃 先放两个 是多少回合 够不够吃",
    ),
    (
        "能不能预估一下变化 这样各有多少 给个数量预览 看看预计结果",
        "就是这个数 确认一下怎么改 别拿了 分多少最好 可以改几份 先做完再告诉我",
    ),
)
PLACES = (
    ("背包", "麻袋", "身上", "袋里"),
    ("背包", "袋里", "身上", "麻袋里"),
    ("地上", "背包", "脚下", "身上"),
)


def corpus(spec, blocked):
    directions, starts, ends, standalone = spec
    rows = {}

    def add(s, label):
        if key(s) not in blocked:
            assert rows.setdefault(s, label) == label

    for idx, verbs in enumerate(directions):
        for i, start in enumerate(starts):
            for j, v in enumerate(verbs.split()):
                for label, options in zip(("forecast", "stop"), ends, strict=True):
                    for k, end in enumerate(options.split()):
                        place = PLACES[idx][(i + j + k) % 4]
                        add(start + v + place + end, label)
                        add(start + place + v + end, label)
                        if k % 2 == 0:
                            add(start + v + end, label)
            for label, examples in zip(("forecast", "stop"), standalone, strict=True):
                for example in examples.split():
                    add(start + example, label)
    return sorted(rows.items(), key=lambda r: len(r[0]))


def conversational(blocked):
    rows = {}
    for verb, places in zip(("存", "取", "放下"), PLACES, strict=True):
        for place in places:
            for prefix in (
                "",
                "那",
                "我想问问",
                "麻烦帮我看看",
                "如果这样",
                "照这个数",
                "那现在",
                "要是确认了",
                "给我算一算",
                "请你看一下",
            ):
                for label, forms in (
                    (
                        "forecast",
                        "P还能有多少呢 P剩几份啊 P总共能有几个 P有多少,V完还有多少 V完以后P呢,一共几份 V多少,P留多少 V几份,剩几份 我P现在几份 V了P有多少来着 P有几份口粮啊 V完P能有多少份呀 预计P还能剩几个 V前和V完P各有多少 P会有几份呢 V掉的和P留下的各有多少",
                    ),
                    (
                        "stop",
                        "P拿几个合适 V完P有几个能吃 P几份够用 应该在PV几份 P先V几份 P够几回合 P现在有多少就V多少 P多少份就都V起来 有多少就V多少 V完P有多少再拿两个 P剩下几个还能吃吗 V好以后P剩余的都吃掉 确定V完P再给我数数 先V了再看P多少 P里能V多少 该V多少比较好",
                    ),
                ):
                    for fmt in forms.split():
                        s = prefix + fmt.replace("P", place).replace("V", verb)
                        if key(s) not in blocked:
                            assert rows.setdefault(s, label) == label
    return list(rows.items())


def measures(blocked):
    """Distinguish stock from costs, time, capacity and requests to act first."""
    rows = {}
    for v in ("存好", "拿出", "放下", "丢掉", "取出来", "装到袋里"):
        for start in ("", "请", "能不能", "我想", "帮我", "麻烦你", "能先", "先给我"):
            for place in ("", "身上", "这里", "背包里"):
                for label, options in (
                    (
                        "forecast",
                        "看看V前后的变化 看看V后的效果 P的总数有多少份 预估V后P的变化 算下V后总共有多少 看下V以后的分配 P还能剩下多少份 V后P多了几份 P现在的数量是多少",
                    ),
                    (
                        "stop",
                        "V要用多少回合 V以后能撑几天 V得花多少时间 V需要多少步 V要花几个回合 P值多少钱 P有多少重量 P最多能放几件 V看看效果 V再算变化 V后有多少负重 P要花多少金币 V后能坚持几个回合",
                    ),
                ):
                    for fmt in options.split():
                        s = start + fmt.replace("P", place).replace("V", v)
                        if key(s) not in blocked:
                            assert rows.setdefault(s, label) == label
    return list(rows.items())


def contrasts(blocked):
    """Match the prefix exactly across targets and irrelevant measurements."""
    rows = {}
    for v in ("存入", "放进袋里", "拿完", "拿回", "放下", "扔完"):
        for prefix in ("", "请问", "假如这样", "帮我算算", "我想知道", "算一下"):
            for place in ("背包", "手里", "麻袋", "地上"):
                stem = prefix + v + "以后" + place
                for label, endings in (
                    (
                        "forecast",
                        "预估多少份 总共多少份口粮 会有多少个苹果 能剩下多少根 最后是多少份啊 还剩几份呀 现在多少,之后多少 看下数量变化 看一下预计分配",
                    ),
                    (
                        "stop",
                        "预估多少回合 总共多少回合 会有多少负重 能剩下多少天 最后是多少金币啊 还剩几步呀 现在多少,之后几天 看下重量变化 看一下价格变化 要等多少回合 还需要多少回合啊",
                    ),
                ):
                    for end in endings.split():
                        s = stem + end
                        if key(s) not in blocked:
                            assert rows.setdefault(s, label) == label
    return list(rows.items())


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--extra", action="store_true")
    p.add_argument("--measures", action="store_true")
    p.add_argument("--contrast", action="store_true")
    args = p.parse_args()
    if args.contrast:
        args.measures = True
    out = args.out
    out.mkdir()
    reserved = {
        key(s)
        for f in ("questions", "holdout", "field", "units")
        for line in Path(__file__).with_name(f + ".tsv").read_text().splitlines()
        for s in line.split("\t")[1:]
    }
    dev = corpus(DEV, reserved)
    train = corpus(TRAIN, reserved | {key(s) for s, _ in dev})
    if args.extra or args.measures:
        more = conversational(reserved | {key(s) for s, _ in dev + train})
        train = sorted(train + more, key=lambda r: len(r[0]))
    if args.measures:
        more = measures(reserved | {key(s) for s, _ in dev + train})
        train = sorted(train + more, key=lambda r: len(r[0]))
    if args.contrast:
        more = contrasts(reserved | {key(s) for s, _ in dev + train})
        train = sorted(train + more, key=lambda r: len(r[0]))
    info = dict(
        labels=LABELS, seed=SEED, base=digest(LEGACY), extra=args.extra or args.measures
    )
    if args.measures:
        info["measures"] = True
    if args.contrast:
        info["contrast"] = True
    for name, rows in (("train", train), ("dev", dev)):
        path = out / (name + ".json")
        path.write_text(json.dumps(rows, ensure_ascii=False))
        info[name] = dict(
            rows=len(rows),
            positive=sum(y != "stop" for _, y in rows),
            sha256=digest(path),
        )
    torch.set_num_threads(2)
    enc = load_model(LEGACY, BASE).requires_grad_(False)
    x, d = (list(branch.batches(enc, rows, LABELS)) for rows in (train, dev))
    for mode in ("frozen", "tuned"):
        info[mode] = branch.fit(
            out, mode, enc, x, d, labels=LABELS, seed=SEED, costly_from=1
        )
    (out / "training.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
