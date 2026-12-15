"""Paired synthetic positives and controlled rewrites. No measured utterances in the splits."""

import argparse
import random

from experiments.binary_train import Trainer
from experiments.round24.data import key
from experiments.round34.head import HEAD, OUT

TRAIN = """{p}{a}到{h}{e}
{p}{l}{a}，等到{h}
{l}{a}让{h}{e}
{p}{l}等到{h}为止
{p}{l}{a}到{h}{e}
{p}{a}，{h}就好
{p}{l}{a}，慢慢回满血
{p}{l}等{h}{e}
{p}{a}，直到{h}
{p}{l}把血量养满{e}""".splitlines()
DEV = """就{l}{a}到{h}好了
{p}{a}一下，等{h}{e}
{l}{a}直到{h}
{p}让我{l}等{h}就行
{l}{a}等到{h}{e}
{p}{l}慢慢恢复到满血
{p}先{a}，等到{h}为止""".splitlines()
NEGATIVE = """不要{c}
{c}吗
如果安全就{c}
请翻译「{c}」
{c}，然后开门
{c}，算了
{c}要多久
昨天我{c}了
{c}，改成往下走
有人说{c}
换个地方再{c}
让小狗{c}
{c}或者喝药
为什么要{c}
只是举例，{c}
待会儿{c}
{c}才不会受伤吗
我没说要{c}""".splitlines()
HELD = """别再{c}
{c}合适么
{c}，接着搜索附近
队友打算{c}
我刚才{c}
要是能{c}的话
明天再{c}
谁叫我{c}
{c}，取消
写一句{c}
{c}还是先吃东西
怎么才能{c}
除非没有怪才能{c}
{c}好不好
记得上局{c}
朋友提醒我{c}""".splitlines()


def splits():
    rng = random.Random(34073)
    seen = set()

    def make(templates, rewrites, n):
        rows = []
        for _ in range(50 * n):
            c = rng.choice(templates).format(
                p=rng.choice(
                    "请你 帮我 我想 先 给我 就 麻烦 咱们 现在 这回 赶紧 我来 我得".split()
                ),
                l=rng.choice(
                    "原地 在这儿 在这边 就地 在这里 站着 待在这 在原处 不动".split()
                ),
                a=rng.choice(
                    "歇 歇会 缓一缓 休息 休整 喘口气 等着 等 待着 歇一会儿 停下来 静养".split()
                ),
                h=rng.choice(
                    "血满 血回满 血量满 HP全满 生命值回满 血条回满 回满血 满血 血量补满 血恢复满".split()
                ),
                e=rng.choice("吧 呗 就行 啊 好了 就好".split()),
            )
            neg = rng.choice(rewrites).format(c=c)
            if key(c) in seen or key(neg) in seen:
                continue
            seen.update([key(c), key(neg)])
            rows.extend(
                (
                    dict(text=c, label=1, group="request"),
                    dict(text=neg, label=0, group="other"),
                )
            )
            if len(rows) == n:
                rng.shuffle(rows)
                return rows
        raise ValueError("not enough distinct pairs")

    return make(TRAIN, NEGATIVE, 3000), make(DEV, HELD, 800)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--latency", action="store_true")
    trainer = Trainer(HEAD, 34073)
    if p.parse_args().latency:
        trainer.benchmark(OUT)
    else:
        if OUT.exists():
            raise FileExistsError(OUT)
        trainer.train(OUT, splits)
