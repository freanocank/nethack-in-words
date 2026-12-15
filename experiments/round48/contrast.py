"""Expose commentary and indirect commands to a light classifier, with unseen wording on dev."""

import argparse
import json
from pathlib import Path
from random import Random
from time import perf_counter

from experiments.round48.head import SECOND, SEED
from experiments.round48.train import generate

EXTRA = (
    (
        "麻烦咱 直接 请你 我们 现在 只需 你就 我想先 就 劳驾 帮我 帮忙 给咱 赶紧 请",
        "到@停住 朝@走近点 往@移动 走去@站着 挪过去,停在@ 过去,在@停住 走到@就行 带到@ 到@停一下 走到@去 过去靠近@ 送我到@ 移到@ 往@靠一靠 @是终点,带我过去 到@就站住",
        "就可以 就停下 先停住 好啦 行啦 就好啦 就行了 就成啦 呀 吧 便可 先停 停住",
        (
            "好像要% 该%了 估计% 似乎该% 我以为要% 感觉应该% 打算明天% 我猜你想% 应当% 或许要% 建议% 有人想%",
            "%有风险 %有点悬 %太慢了 %比较省事 %有好处 %还挺难的 %可能会出事 %很容易 %蛮安全的 %有意思么 %真有用么 %大概很快 %并不划算 %好像有问题",
            "%是我的想法 %是队友提的 %是个主意 %是计划 %是你的意思 %是个例子 %是个好办法 %只是建议 %是我之前的想法 %只是个假设 %是句命令 %是玩家要求",
            "%先放一放 %缓缓 %待定 %等等吧 %可行么 %好么 %对么 %行么 %可以么 %还来得及么 %真的行 %取消吧",
        ),
    ),
    (
        "麻烦帮我 你先 只想 现在就 咱们 领着我 请帮忙 我只想 替我 请先",
        "往@挪挪 把我带到@ 走过去,停在@ 出发到@ 靠到@站定 往@去 到@为止",
        "就够啦 就可以啦 停一下 站稳了 就好吧 就停在那里 停住吧 就行吧",
        (
            "看起来该% 我推测% 也许该% 我以为你要% 好像应该%",
            "%好像挺危险 %有些吃力 %应该可行 %可能不行 %靠谱么",
            "%是朋友的建议 %是个办法 %只是主意 %是别人想的",
            "%能行么 %有用么 %先缓缓 %以后再议",
        ),
    ),
)


def pairs():
    rng = Random(SEED + 1)
    splits = generate()
    used = {r["text"] for rows in splits for r in rows}
    for rows, (starts, bases, ends, groups), n in zip(
        splits, EXTRA, (1600, 320), strict=True
    ):

        def choice(s):
            return rng.choice(s.split())

        for i in range(n):
            j = i % len(groups)
            while True:
                text = choice(bases).replace(
                    "@", "地标" + choice("旁 旁边 前 边 那里 前面 跟前 口 边上")
                )
                if rng.random() < 0.76:
                    text = choice(starts) + text
                if rng.random() < 0.6:
                    text += choice(ends)
                neg = choice(groups[j]).replace("%", text)
                if text not in used and neg not in used:
                    break
            used.update([text, neg])
            rows.extend(
                [
                    dict(text=text, label=1, group="walk"),
                    dict(text=neg, label=0, group=str(6 + j)),
                ]
            )
        rng.shuffle(rows)
    return splits


def main():
    import torch

    from experiments.binary_train import Trainer
    from experiments.round3.compare import timing
    from experiments.round5.data import digest

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=SECOND.light.parent)
    out = parser.parse_args().output
    out.mkdir(parents=True)
    torch.set_num_threads(1)
    train, dev = pairs()
    y, yd = [
        torch.tensor([r["label"] for r in rows], dtype=torch.float32)
        for rows in (train, dev)
    ]
    report = Trainer(SECOND, SEED).train_light(out, train, dev, y, yd, True)
    path = out / report["file"]
    score = SECOND.load_light(path)
    for r in dev[:20]:
        score(r["text"])
    times = []
    results = [0, 0]
    for r in dev:
        start = perf_counter()
        v = score(r["text"])
        times.append((perf_counter() - start) * 1000)
        if v >= score.threshold:
            results[r["label"]] += 1
    assert results == [report["wrong"], report["hits"]]
    report.update(
        sha256=digest(path), train=len(train), dev=len(dev), latency_ms=timing(times)
    )
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "grid"})


if __name__ == "__main__":
    main()
