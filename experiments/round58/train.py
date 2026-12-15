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
DEV = (
    ("收数份进麻袋 存入数份", "拿出数份 掏数份出来", "丢数份 放下数份"),
    "只留数份 给我留数份",
    (
        "是A还是B A跟B哪个好 A和B都不行 如果是A那B呢 A再B A换成B行吗",
        "是要A不是B A,刚才说B搞错了 先A吧,B不算数 A,不该B A就够了,B是口误",
        "A换成B A是错的,应该B 说A是我口误,改B 不是要A,我想B A那句撤回,B",
    ),
)


def build(spec, blocked):
    moves, keeps, groups = spec
    rows = {}
    for i, m in enumerate(moves):
        subject = "麻袋里" if i == 1 else "身上"
        verbs = m.split() + keeps.split() + [subject + "留数份"]
        for a, b in product(verbs, repeat=2):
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
    out = p.parse_args().out
    out.mkdir()
    reserved = {
        key(mask(phrase))
        for group in ("edits", "transfer")
        for line in Path(__file__).with_name(group + ".tsv").read_text().splitlines()
        for phrase in line.split("\t")[-2:]
    }
    dev = build(DEV, reserved)
    train = build(TRAIN, reserved | {key(s) for s, _ in dev})
    info = dict(base=digest(LEGACY), seed=SEED, labels=LABELS)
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
