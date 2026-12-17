"""Learn a final stock request versus an increment, observation, or question."""

import argparse
import json
from pathlib import Path

import torch

from experiments.encoder import branch
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from stock_goal import mask

LABELS = ("stop", "total")
HERE = Path(__file__).parent
SEED = 6051

TRAIN = (
    ("麻袋里 袋内 袋子里", "存完 装好 放进去后"),
    ("身上 背包里 手头", "取出来后 拿完 取完"),
    ("地上 脚下 地面上", "丢完 放下后 扔完"),
)
DEV = (
    ("袋里", "存好以后 存进去之后"),
    ("手里", "拿出来之后 取好后"),
    ("地面", "放完后 丢下以后"),
)


def corpus(dev, blocked):
    if dev:
        starts = ("就按这个", "那请", "改成", "现在", "这次我要")
        forms = (
            "P最后要有Q P正好要Q P给我凑齐Q P加上本来的合计Q 让P最后有Q P总数变成Q 把P的补够Q P算上现有的总共Q",
            "P以前有Q P正好还差Q P原先都是Q P总数会是Q吗 P总共再加Q P一共能有Q吗 P最少也要Q P已经是Q",
        )
    else:
        starts = ("", "我要", "麻烦", "请你", "那就", "我想", "给我", "帮我", "这回")
        forms = (
            "P凑够Q P补到Q P合计要Q P总数要到Q P总共要有Q P最后得是Q P加起来是Q就行 P算上原来的要Q P最后有Q就好 算上原来的P要有Q 把P的口粮补足Q P合起来要到Q P总共是Q就好 P正好有Q就够了 让P有Q为止 P一共要Q",
            "P再多Q P还少Q P现在有Q P原本有Q P合计需要再加Q P加起来是Q吗 P有Q就吃掉 P已经有Q了 P再放Q P多取Q P总数够Q吗 P别补到Q P大概有Q P再加Q P少了Q P之前是Q P合计还缺Q P加起来能有Q吗",
        )
    rows = {}
    for places, verbs in DEV if dev else TRAIN:
        for place in places.split():
            for start in starts:
                for verb in ["", *verbs.split()]:
                    for label, options in zip(("total", "stop"), forms, strict=True):
                        for fmt in options.split():
                            s = mask(
                                start
                                + verb
                                + fmt.replace("P", place).replace("Q", "两份")
                            )
                            if key(s) not in blocked:
                                assert rows.setdefault(s, label) == label
    return sorted(rows.items(), key=lambda r: len(r[0]))


def contrast(blocked):
    rows = {}
    forms = (
        "P正好有Q 让P一共有Q就好 P一共要到Q才行 P要正好Q P要有Q为止 算上现在的,P总计Q 算上现有的,P要Q P加上原先的要到Q P算上原来的正好Q P最后加起来要有Q P一共是Q就行 P总数改到Q",
        "P起码要Q P最少得有Q P至多要Q P大致有Q P至少也得Q P最多只要Q P要有Q以上 P总共再补Q P还要加Q P合计再添Q P先前是Q P之前总共是Q P原来总共就有Q P一共有Q对吗 P总数正好是Q吗",
    )
    for places, verbs in TRAIN:
        for place in places.split():
            for start in ("", "那我", "这次", "帮忙", "麻烦你"):
                for verb in ["", *verbs.split()]:
                    for label, options in zip(("total", "stop"), forms, strict=True):
                        for fmt in options.split():
                            text = mask(
                                start
                                + verb
                                + fmt.replace("P", place).replace("Q", "两份")
                            )
                            if key(text) not in blocked:
                                assert rows.setdefault(text, label) == label
    return list(rows.items())


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--contrast", action="store_true")
    args = p.parse_args()
    out = args.out
    out.mkdir()
    reserved = {
        key(mask(t))
        for src in HERE.glob("*.tsv")
        for line in src.read_text().splitlines()
        for t in line.split("\t")[-2:]
    }
    dev = corpus(True, reserved)
    train = corpus(False, reserved | {key(s) for s, _ in dev})
    info = dict(labels=LABELS, seed=SEED, base=digest(LEGACY))
    if args.contrast:
        extra = contrast(reserved | {key(s) for s, _ in dev + train})
        train = sorted(train + extra, key=lambda r: len(r[0]))
        info["contrast"] = True
    for name, rows in (("train", train), ("dev", dev)):
        path = out / (name + ".json")
        path.write_text(json.dumps(rows, ensure_ascii=False))
        info[name] = dict(
            rows=len(rows),
            positive=sum(y == "total" for _, y in rows),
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
