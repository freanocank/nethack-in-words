"""CPU comparison with identical synthetic batches and head initialization."""

import argparse
import json
from pathlib import Path

import torch

from experiments.encoder import branch
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest

LABELS = ("stop", "query", "on", "off")
SEED = 5715
TRAIN = (
    "自动拾取 自动捡东西 自动捡物品 自动捡起东西 自动捡 自动拾起物品 自动捡取 自动拾取物品",
    (
        "{}现在开着没 {}到底开了吗 看下{}状态 {}还开着吗 目前会{}吗 现在是不是在{} {}的状态是什么 确认一下{}开关 {}是否已启用 {}关了没 走过去会{}吗 {}是开着还是关着 查一下{}有没有开",
        "打开{} 启用{} 把{}开启 打开{}选项 {}打开吧 {}开起来 {}给我开了 让角色{} 恢复{} 走过去就{}吧 把{}的功能打开 以后要{} 让它{}吧",
        "别{}了 关闭{} 关掉{} {}给我关了 停用{} 禁用{} {}关上吧 我不想{}了 先不要{} 把{}功能关掉 不用{}了 走过去别{} 取消{}",
        "怎么打开{} {}好用吗 别开{} 别关{} 先别关闭{} 如果打开{} 等一会儿再{} {}然后走 {}怎么用 只让它{}中的食物 {}是什么意思 我要不要开{} 为什么关了{} 是谁打开了{} 关了{}会怎样 别人说开启{} 如果超重就关{} 打开{}好吗 {}会扣回合吗 我没说要关掉{} {}关掉再打开 {}能用吗 只对钱启用{} {}怎么设成只拿金币",
    ),
    (
        "",
        "你",
        "请",
        "帮忙",
        "现在请",
        "麻烦",
        "先帮我",
        "这会儿",
        "给我",
        "请你",
        "劳驾",
        "麻烦帮我",
        "请帮忙",
        "你来",
        "先",
        "现在",
    ),
)
DEV = (
    "自动拾取 自动捡东西 自动捡物件 自动拾起东西 自动捡",
    (
        "看一眼{}开了没有 {}是不是启用了 {}目前开了么 我会{}吗 {}还在运行吗 看看{}的设置",
        "把{}开起来 我需要{} {}请打开 帮忙开启{}功能 {}这个选项开一下 今后要{}了",
        "把{}关起来 不再需要{} 请关一下{} {}功能关了 暂停{} 之后都不要{}了",
        "怎么能关掉{} 为啥要开{} 能不能打开{} 不要关{} 还没让你开启{} {}划算吗 若是{}呢 想了解{}的功能 只在这里{} 下一局再打开{} 打开{}以后去拿钱 {}有什么用",
    ),
    ("", "能劳烦你", "还请你", "这次请", "帮我", "先给我"),
)


EXTRA = (
    "自动捡起来 自动拾取 自动捡东西 自动拾起 自动捡起物品 自动捡物品",
    (
        "{}这功能现在开着吗 {}这项开没开 现在还有没有{} 看一下{}这个选项开了吗 走过时会{}么 目前{}还有效吗 {}开启没有啊 查看一下{}的状态 现在还会不会{}啊",
        "把{}这个选项启用一下 把{}功能开起来 路过时请{} 开一下{}的功能吧 经过地上的东西时就{} 让它走过去的时候{} {}的选项打开吧 重新开启{} 给我恢复{}吧",
        "把{}这个功能禁用 这个{}选项关掉 走过的时候别{}了 过路时不想再{} 现在不需要{}了 别再{}了 先把{}停掉 暂时关闭{} {}的开关关上",
        "不要把{}开起来 我不想关闭{} 打开{}好不好 暂时不要启用{} 把{}关了没有必要 {}这个功能要不要关 想开启{}吗 现在要{}吗 走到那里不要{} 取消关闭{} 我说过打开{} 如果还开着就关掉{} 说一下{}的用处 {}的开关在哪儿 有必要{}吗",
    ),
    ("", "你先", "就", "现在帮忙", "劳烦", "这回", "麻烦你", "今天", "拜托"),
)


def corpus(spec, objects):
    names, patterns, starters = spec
    rows = {}

    def add(text, kind):
        assert rows.setdefault(text, kind) == kind

    for kind, pats in zip((*LABELS[1:], "stop"), patterns, strict=True):
        for fmt in pats.split():
            for name in names.split():
                for prefix in starters:
                    add(prefix + fmt.format(name), kind)
    for obj in objects.split():
        for fmt in "自动捡{} 别自动捡{}了 打开自动拾取{} 只自动捡{} 关闭自动捡{} 走过去捡{} 自动捡{}吗 不要自动捡{} 先捡{} 自动拾取{}开了吗".split():
            for prefix in starters[:5]:
                add(prefix + fmt.format(obj), "stop")
    return sorted(rows.items(), key=lambda r: len(r[0]))


def load(out, mode, shared=None):
    return branch.load(out, mode, LABELS, shared)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--extra", action="store_true")
    args = p.parse_args()
    out = args.out
    out.mkdir()
    torch.set_num_threads(2)
    train = corpus(TRAIN, "钱 宝石 书 水果 这个 苹果 食物 帽子 地上的钱 卷轴")
    if args.extra:
        more = corpus(
            EXTRA, "金币 石头 这一堆 干粮 烂苹果 这件东西 这格的物品 地上的卷轴"
        )
        assert all(dict(train).get(s, y) == y for s, y in more)
        train = sorted(dict(train + more).items(), key=lambda r: len(r[0]))
    dev = corpus(DEV, "石块 这些 面包 袋子 治疗药水")
    reserved = {
        key(t)
        for name in ("commands", "field", "dialogue", "transfer")
        for line in Path(__file__).with_name(name + ".tsv").read_text().splitlines()
        for t in line.split("\t")[1:]
    }
    train = [(s, y) for s, y in train if key(s) not in reserved]
    dev = [(s, y) for s, y in dev if key(s) not in reserved]
    assert {key(s) for s, y in train}.isdisjoint(key(s) for s, y in dev)
    info = dict(seed=SEED, base=digest(LEGACY), extra=args.extra)
    for name, data in (("train", train), ("dev", dev)):
        path = out / (name + ".json")
        path.write_text(json.dumps(data, ensure_ascii=False))
        info[name] = dict(
            rows=len(data),
            positive=sum(y != "stop" for _, y in data),
            sha256=digest(path),
        )
    enc = load_model(LEGACY, BASE).requires_grad_(False)
    x, d = (
        list(branch.batches(enc, train, LABELS)),
        list(branch.batches(enc, dev, LABELS)),
    )
    for mode in ("frozen", "tuned"):
        info[mode] = branch.fit(
            out, mode, enc, x, d, labels=LABELS, seed=SEED, costly_from=2
        )
    (out / "training.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
