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


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    out = p.parse_args().out
    out.mkdir()
    reserved = {
        key(s)
        for f in ("questions", "holdout")
        for line in Path(__file__).with_name(f + ".tsv").read_text().splitlines()
        for s in line.split("\t")[1:]
    }
    dev = corpus(DEV, reserved)
    train = corpus(TRAIN, reserved | {key(s) for s, _ in dev})
    info = dict(labels=LABELS, seed=SEED, base=digest(LEGACY))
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
