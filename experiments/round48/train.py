"""Generate contrast pairs from abstract destinations. No evaluation files are read."""

import argparse
import random
from pathlib import Path

from experiments.binary_train import Trainer
from experiments.round48.head import HEAD, OUT, SEED

TRAIN = (
    "请 帮忙 先 现在 我想 麻烦你 咱们 帮我 直接 快点 只 我要 我们 赶紧 这次 这回 给我 你 这就",
    "去@ 走到@ 到@去 朝@走 往@走 带我到@ 领我走到@ 走去@ 挪到@ 靠近@ 到达@ 移动到@ 往@靠 过去停在@ 靠到@ 往@挪 走过去到@ 去@站住 带我去@ 向@前进 朝@移动 到@停下 走到@为止 朝@靠近 过去站在@",
    "旁 旁边 前 边 跟前 那里 那儿 前面 边上 口",
    "啦 吧 就好 就行啦 啊 就行 便好 吧！ 就停 就停下 停下 就停住 好了 去吧 吧谢谢 就可以了",
    (
        "别% 先不% 没叫你% 没让你% 不能% 甭% 取消% %算了 不用% 别再% 不想% 禁止% %作废",
        "%吗 %要多久 %要几步 %会不会受伤 %有什么用 谁能% 怎么% 为何% 该不该% 能否% %好不好 %安全吗 %能行吗",
        "他说% 复述% 上次我说% %是她的原话 有人喊% 写下% 翻译% %是例子 我刚才让你% 你听到%了",
        "如果% 要是%就好 %的话 假如% 等会再% 以后再% 明天% 稍后% 万一% 刚刚已经%",
        "%然后回来 %再走进去 %顺便看看 %之后返回 %再找找 %接着穿过 %然后掉头 %改成原地 %还是算了",
        "我在想要不要% 显示如何% %很危险 先考虑% 查一下怎么% 想知道% 画出去那的路再% 建议% 你觉得% %不是我的要求",
    ),
)
DEV = (
    "劳驾 只要 帮咱 我要你 我想先 替我 咱 快帮我 麻烦 先给我",
    "移到@ 向@挪动 带我靠近@ 出发去@ 领我去@ 朝@靠过去 送我到@ 往@走过去 停在@ 走过去停到@",
    "近处 边上 旁 前头 那儿 旁边",
    "就成 即可 好啦 就站住 就行了 停住 就够了 先停住",
    (
        "不准% %取消 我没说要% %还是免了",
        "%需要多少回合 %可以吗 %有多远 %值得吗",
        "别人让我% 我提过% %是他的话 听见有人说%",
        "若是% 下次再% 等我回来再% 晚点%也行",
        "%然后离开 %顺便检查 %接着退回去 %再回来",
        "我怕%有危险 问问如何% %有点危险 %听着就危险",
    ),
)


def generate():
    rng = random.Random(SEED)
    used = set()
    result = []
    for spec, n in ((TRAIN, 2100), (DEV, 420)):
        leads, verbs, sides, endings, contrasts = spec
        rows = []

        def choose(s):
            return rng.choice(s.split())

        for i in range(n):
            group = i % len(contrasts)
            while True:
                left = choose(leads) if rng.random() < 0.8 else ""
                end = choose(endings) if rng.random() < 0.75 else ""
                text = left + choose(verbs).replace("@", "地标" + choose(sides)) + end
                negative = choose(contrasts[group]).replace("%", text)
                if text not in used and negative not in used:
                    break
            used.update((text, negative))
            rows.extend(
                [
                    dict(text=text, label=1, group="walk"),
                    dict(text=negative, label=0, group=str(group)),
                ]
            )
        rng.shuffle(rows)
        result.append(rows)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, default=OUT)
    out = p.parse_args().output
    out.mkdir(parents=True)
    trainer = Trainer(HEAD, SEED)
    trainer.train(out, generate)
    trainer.benchmark(out)
