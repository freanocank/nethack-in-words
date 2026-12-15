"""Synthetic paired training with unseen templates in development. No test file access."""

import argparse
import random
import re

from experiments.binary_train import Trainer
from experiments.round24.data import key
from experiments.round37.head import HEAD, OUT

SEED = 37017
TRAIN = (
    "先走{n}",
    "就定{n}",
    "步数改到{n}",
    "总共走{n}",
    "先只走{n}",
    "最多迈{n}",
    "挪{n}试试",
    "先来{n}",
    "改成走{n}",
    "只要{n}",
    "前进{n}就停",
    "把步数改为{n}",
    "改走{n}",
    "走{n}看看",
    "就走{n}",
    "调整成{n}",
    "再多走{n}",
    "多迈{n}",
    "往前多走{n}",
    "再加{n}",
    "增加{n}",
    "加到{n}",
    "少走{n}",
    "减少{n}",
    "再减{n}",
    "减到{n}",
    "缩短{n}",
    "扣掉{n}",
    "先走一半",
    "走到一半",
    "把步数减半",
    "走完它",
    "走完全程",
    "走到终点",
)
DEV = (
    "定成{n}",
    "先挪{n}",
    "走{n}就收手",
    "改成最多{n}",
    "先迈出{n}",
    "调为{n}",
    "就让角色走{n}",
    "把距离调到{n}",
    "这条路线走{n}",
    "换成{n}",
    "仅走{n}",
    "多往前挪{n}",
    "多加{n}",
    "比原来多走{n}",
    "再加上{n}",
    "加至{n}",
    "减去{n}",
    "少走上{n}",
    "减少到{n}",
    "缩短到{n}",
    "少迈{n}",
    "先走半程",
    "只走一半",
    "走完这条路",
    "全都走完",
    "走到头",
)
OTHER = (
    "不要{c}",
    "暂时别{c}",
    "{c}吗",
    "如果能{c}就好了",
    "{c}会不会太远",
    "{c}合适吗",
    "我以为要{c}",
    "我还没说要{c}",
    "他当时说{c}",
    "刚才我{c}了",
    "上次也是{c}",
    "我记得{c}",
    "我听说要{c}",
    "为什么要{c}",
    "稍后再{c}",
    "等一下再{c}",
    "万一{c}就撞上怪了",
    "要是{c}的话",
    "{c}，然后开门",
    "{c}，确定",
    "{c}，顺便捡东西",
    "明天再{c}",
    "请解释{c}",
    "{c}还是直接往右走",
    "先预览{c}",
    "{c}只是假设",
    "其实{c}也没事",
    "想知道{c}会怎样",
    "{c}，取消",
)
HELD = (
    "我不打算{c}",
    "要不要{c}",
    "能不能{c}",
    "请问{c}行么",
    "下回才{c}",
    "朋友让我{c}",
    "我刚刚{c}了",
    "{c}要花多少回合",
    "昨天我{c}",
    "{c}再搜索",
    "例子是{c}",
    "如果没危险才{c}",
    "{c}有点冒险",
    "{c}，算了",
    "我还在考虑{c}",
    "我担心{c}",
    "{c}还是先喝药",
    "除非安全才{c}",
    "给我显示{c}的路线",
)


def skeleton(s):
    return key(re.sub("[0-9一二两三四五六七八九十]+(?=步|格)", "数", s))


def splits():
    rng = random.Random(SEED)
    seen = set()

    def generate(forms, negatives, pairs):
        rows = []
        for _ in range(50 * pairs):
            pre = rng.choice(
                (
                    "",
                    "",
                    "我想",
                    "给我",
                    "先",
                    "请",
                    "麻烦你",
                    "帮忙",
                    "帮我",
                    "咱们",
                    "替我",
                    "我看",
                    "咱",
                    "劳驾",
                    "我决定",
                )
            )
            when = rng.choice(
                (
                    "",
                    "",
                    "暂时",
                    "这次",
                    "本次",
                    "这回",
                    "现在",
                    "这段",
                    "还是",
                    "眼下",
                    "直接",
                )
            )
            n = rng.choice("五六七八九56789") + rng.choice("步格")
            end = rng.choice(
                (
                    "",
                    "",
                    "吧",
                    "就够了",
                    "就行",
                    "好了",
                    "呗",
                    "啦",
                    "就可以",
                    "试试看",
                    "就好",
                )
            )
            text = pre + when + rng.choice(forms).format(n=n) + end
            other = rng.choice(negatives).format(c=text)
            ids = {skeleton(text), skeleton(other)}
            if len(ids) != 2 or seen & ids:
                continue
            seen.update(ids)
            rows.extend(
                [
                    dict(text=text, label=1, group="request"),
                    dict(text=other, label=0, group="other"),
                ]
            )
            if len(rows) == 2 * pairs:
                rng.shuffle(rows)
                return rows
        raise ValueError("Insufficient distinct training pairs")

    return generate(TRAIN, OTHER, 1800), generate(DEV, HELD, 450)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--latency", action="store_true")
    trainer = Trainer(HEAD, SEED)
    if p.parse_args().latency:
        trainer.benchmark(OUT)
    else:
        if OUT.exists():
            raise FileExistsError(OUT)
        trainer.train(OUT, splits)
