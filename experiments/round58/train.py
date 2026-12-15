"""Train on rephrased corrections, with amounts, units and objects removed."""

import argparse
import json
from itertools import product
from pathlib import Path

import torch

from experiments.encoder import branch
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from paired_edit import mask

LABELS = ("stop", "first", "last")
SEED = 5821
TRAIN = (
    (
        "存数份 装数份 放数份进麻袋 存进去数份 塞数份进去",
        "取数份 拿数份 取出数份 拿数份出来 从麻袋取数份",
        "放下数份 扔数份 丢掉数份 扔掉数份 放数份到地上",
    ),
    "留数份 保留数份 留下数份",
    (
        "A还是B A然后B 如果A就B A和B都不要 先A再B 到底是A还是B 别A也别B 我没说过A改成B 为什么不A而要B 要A还是要B A跟B都错了 A,B A之后B A,B好不好 A不要了,B也算了",
        "A,不是B 是A,不是要B 我要A而不是B A才对,B不对 只A,别B A,B说错了 应该A,刚才说B是我错了 A就行,B作废 我说A,没说B A吧,不要按B算 A才是对的,刚才B讲错了 A,之前说的B不算",
        "不是A,是B 别A了,改成B 把A改为B A不对,我要B A说错了,B 原来要A,现在要B 之前说A,换成B A作废,改B 不要A了,还是B A不算了,只B 刚才说A有误,应该B A我说反了,是B A改成B A那句算了,我想B",
    ),
)
EXTRA = (
    (
        "装数份进去 存数份 装数份进麻袋",
        "取数份 拿出数份 拿数份出来",
        "放下数份 丢数份 扔掉数份",
    ),
    "留数份 给我留数份",
    (
        "把A改成B可以吗 A改成B对吗 从A换到B怎么样 是要A还是应该B 应该A还是应该B A和B哪个划算 A和B哪个好呢 先A,然后再B A再去B A,B都不对 A改B不对 别把A换成B 不要从A改成B A作废,B也作废 A说错了,B也不对 不要A也不要B A不对,B也错了 不是A也不是B",
        "A吧,B那句是口误 我想A,刚才B我搞错了 A才对,原来说B是我口误 改为A,刚才B说反了 A,我说B不对 A就好,之前的B撤回 A吧,刚才说的B作废 我是想A不是要B 我要的是A,之前说的B有误",
        "A说反了,改成B A是口误,实际是B 前面说A搞错了,B 之前的A取消,应该B A那句作废,我想要B 刚刚的A不对,改为B 现在不要A,我要B A这个数错了,是B 把A换到B",
    ),
)
REPEATED = (
    (
        "存数份 塞数份进去 装数份 放数份进麻袋",
        "取数份 取出数份 拿数份出来 拿数份",
        "扔数份 放下数份 丢数份 扔掉数份",
    ),
    "留数份 保留数份 留下数份",
    (
        "A说错了,B也说错了 A改成B以后再说 也不是A也不是B 别照A改为B A不对,B也不对 A不是B吗 A和B先都撤回 不应该把A改为B A还是B说错了 说错了别把A改成B",
        "就A吧,B是我口误 A才是对的,原来B讲反了 A就够了,刚才B是我搞错了 应该是A,前面说B是错的 只要A,B那话撤回吧 我想A,原来B那句撤销 先A,我说的B不算了 我是说A,刚才要B是说错了 我要A,不是刚刚说的B A才对,我之前说B是口误",
        "A是我口误,请改成B 之前要A说错了,B才对 刚才说A的那句不算了,改B A报错了,我要B 之前说的A不对,应该是B A是我讲错了,请B A的要求撤回,现在要B 原先说A那个数搞错了,是B A我报错了,请改B A是我说反了,给我B吧",
    ),
)
DEV = (
    ("收数份进麻袋 存入数份", "拿出数份 掏数份出来", "丢数份 放下数份"),
    "只留数份 给我留数份",
    (
        "是A还是B A跟B哪个好 A和B都不行 如果是A那B呢 A再B A换成B行吗",
        "是要A不是B A,刚才说B搞错了 先A吧,B不算数 A,不该B A就够了,B是口误",
        "A换成B A是错的,应该B 说A是我口误,改B 不是要A,我想B A那句撤回,B",
    ),
)


def build(spec, blocked, repeat=False):
    moves, keeps, groups = spec
    rows = {}
    for i, m in enumerate(moves):
        subject = "麻袋里" if i == 1 else "身上"
        verbs = m.split() + keeps.split() + [subject + "留数份"]
        for a, b in product(verbs, repeat=2):
            if repeat and a != b and not a.startswith("留") and not b.startswith("留"):
                continue
            for name, forms in zip(LABELS, groups, strict=True):
                for fmt in forms.split():
                    s = fmt.replace("A", a).replace("B", b)
                    if key(s) not in blocked:
                        assert rows.setdefault(s, name) == name
    return sorted(rows.items(), key=lambda r: len(r[0]))


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--extra", action="store_true")
    p.add_argument("--repeat", action="store_true")
    args = p.parse_args()
    out = args.out
    out.mkdir()
    reserved = {
        key(mask(phrase))
        for group in (
            ("edits", "transfer", "play", "native")
            if args.repeat
            else ("edits", "transfer")
        )
        for line in Path(__file__).with_name(group + ".tsv").read_text().splitlines()
        for phrase in line.split("\t")[-2:]
    }
    dev = build(DEV, reserved)
    train = build(TRAIN, reserved | {key(s) for s, _ in dev})
    if args.extra or args.repeat:
        extra = build(EXTRA, reserved | {key(s) for s, _ in dev + train})
        train = sorted(train + extra, key=lambda r: len(r[0]))
    if args.repeat:
        more = build(REPEATED, reserved | {key(s) for s, _ in dev + train}, repeat=True)
        train = sorted(train + more, key=lambda r: len(r[0]))
    info = dict(
        base=digest(LEGACY),
        seed=SEED,
        labels=LABELS,
        extra=args.extra or args.repeat,
        repeat=args.repeat,
    )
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
    x, d = [list(branch.batches(enc, rows, LABELS)) for rows in (train, dev)]
    for mode in ("frozen", "tuned"):
        info[mode] = branch.fit(
            out, mode, enc, x, d, labels=LABELS, seed=SEED, costly_from=1
        )
    (out / "training.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
