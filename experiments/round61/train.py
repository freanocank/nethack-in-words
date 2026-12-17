"""Distinguish a requested destination total from a move, count or report."""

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
SEED = 6103
HERE = Path(__file__).parent
TRAIN = (
    ("从背包 从身上 用身上的 拿背包里的", "麻袋里 袋子里 袋内", "存点口粮"),
    ("从麻袋 从麻袋里 从袋子里 用袋里的", "身上 背包里 手里", "取点口粮"),
    ("从背包 从身上 用背包里的 拿身上的", "地上 脚下 地面上", "放些口粮"),
)
DEV = (
    ("从背包里 拿手上的", "袋里", "装些口粮"),
    ("从袋里 拿麻袋里的", "手头", "拿点口粮"),
    ("从背包里 从手上", "地面", "丢些口粮"),
)


def corpus(dev, blocked):
    if dev:
        prefixes = ("现在", "我想要", "帮忙")
        forms = (
            "S把P的口粮凑足Q SV,P合计要Q 口粮S补到P总共Q S口粮让P有Q就好 SV让P最后是Q S把P口粮添到Q SV,P凑齐Q",
            "S把P口粮取走Q SV,P总共还有Q吗 口粮S再往P加Q SV看P是否有Q SV,P还缺Q S把P口粮补到Q以上 SV,P现在是Q",
        )
    else:
        prefixes = ("", "请", "给我", "帮我", "那就", "麻烦你", "这次", "先")
        forms = (
            "S把P的口粮补到Q S将P的口粮凑到Q S把P口粮补够Q S口粮凑够P的Q S口粮往P补到Q SV,P最后得有Q SV,P总共要有Q SV,算上原来的P合计Q 口粮S拿到P一共Q为止 S口粮把P补足Q SV让P正好有Q SV到P一共Q就行 SV,P加起来是Q就好 把P的口粮加到Q,S拿 口粮S拿,P最后Q就够了 S把P的口粮补成Q P的口粮凑到Q P要有Q口粮才行 P口粮算上已有的补到Q",
            "S把P的口粮补到Q吗 S把P的口粮补到Q左右 SV,P最少也要Q SV,P现在还有Q S往P再放Q口粮 S把P的口粮增加Q S别往P补到Q口粮 SV,P合计要Q吗 SV,P总共还少Q S把P的口粮补到Q再吃掉 SV,P之前就有Q S拿Q口粮放P S把P的口粮至少补到Q P的口粮算上已有的还有Q吗 S口粮往P补到Q或者更多 SV让P多出Q SV,P正好有Q吗 P口粮总共Q P的口粮原本就有Q",
        )
    data = {}
    for sources, places, verb in DEV if dev else TRAIN:
        for src in sources.split():
            for dest in places.split():
                for prefix in prefixes:
                    for label, patterns in zip(("total", "stop"), forms, strict=True):
                        for pat in patterns.split():
                            s = mask(
                                prefix
                                + pat.replace("S", src)
                                .replace("P", dest)
                                .replace("V", verb)
                                .replace("Q", "两份")
                            )
                            if key(s) not in blocked:
                                assert data.setdefault(s, label) == label
    return sorted(data.items(), key=lambda r: len(r[0]))


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    out = p.parse_args().out
    out.mkdir()
    reserved = {
        key(mask(s))
        for path in HERE.glob("*.tsv")
        for l in path.read_text().splitlines()
        for s in l.split("\t")[-2:]
    }
    dev = corpus(True, reserved)
    train = corpus(False, reserved | {key(s) for s, _ in dev})
    info = dict(labels=LABELS, seed=SEED, base=digest(LEGACY))
    for split, rows in (("train", train), ("dev", dev)):
        path = out / (split + ".json")
        path.write_text(json.dumps(rows, ensure_ascii=False))
        info[split] = dict(
            rows=len(rows),
            positive=sum(y == "total" for _, y in rows),
            sha256=digest(path),
        )
    torch.set_num_threads(2)
    enc = load_model(LEGACY, BASE).requires_grad_(False)
    training, validation = [
        list(branch.batches(enc, rows, LABELS)) for rows in (train, dev)
    ]
    for mode in ("frozen", "tuned"):
        info[mode] = branch.fit(
            out,
            mode,
            enc,
            training,
            validation,
            labels=LABELS,
            seed=SEED,
            costly_from=1,
        )
    (out / "training.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
