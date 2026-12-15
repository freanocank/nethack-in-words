"""Transfer from other objects to movement-plus-pickup. No game logs or gold."""

import random
from pathlib import Path

from experiments.binary_head import BinaryHead
from experiments.round16.head import CUES
from experiments.round24.data import key

OUT = Path(__file__).resolve().parents[2] / ".local/round40/model"
HEAD = BinaryHead(
    "fetch-intent-v1", OUT / "light.json", OUT / "fetch.safetensors", CUES, 6
)
SEED = 4088
TRAIN = (
    "请 帮我 麻烦 劳驾 快点 立刻 替我 给我 请帮忙 咱们 我想 带我 干脆 先 马上 现在 我们 赶快 让我来 拜托 好嘞 直接 麻烦帮忙 帮帮我",
    "别 不必 不想 勿 千万别 你别 决不 先别 不用 我不让你 不准 别着急 别急着 禁止",
    "他说 她说 我以为 之前说过 有人让我 刚才说 刚才想 昨天想 曾经 想过 原来要 朋友想 他说要 我早就想 当时让你 刚才让你",
    "如果 假如 要是 假设 等一下 等我 回头 晚些再 之后再 稍后 考虑一下 可能要 明天再 下次要",
    "能否 能不能 可否 是否需要 为什么 如何 怎么 告诉我怎么 要不要 我该不该 建议我 打算什么时候 该不该",
)
DEV = (
    "马上就 请你 快 快些 这就 这回 赶忙 麻烦您 请替我 有劳了 好的 好啊 立马 顺手",
    "甭 不要 先不 不能 没让你 不打算 我不想",
    "昨天说 以为你 想起你 之前想 刚刚想 同伴要 听说你",
    "一会儿再 以后再 假若 万一 稍等再 下回想 等会再",
    "可不可以 需不需要 干嘛 谁要 是否应该 我能不能 何时",
)


def generate():
    rng = random.Random(SEED)

    def make(n, groups, items):
        rows = []
        used = set()
        while len(rows) < 2 * n:
            item = rng.choice(items)
            side = rng.choice(
                ["", "左侧的", "右边的", "地上的", "下面的", "前面的", "那边的"]
            )
            body = rng.choice(
                [
                    f"去捡{side}{item}",
                    f"去把{side}{item}捡起来",
                    f"过去把{side}{item}拿走",
                    f"走过去拾取{side}{item}",
                    f"去把{side}{item}收起来",
                ]
            ) + rng.choice(["", "吧", "啊", ""])
            part = rng.randrange(1, len(groups))
            pair = []
            for group in (0, part):
                text = (
                    rng.choice(groups[group].split())
                    + rng.choice(["", "", "，"])
                    + body
                )
                pair.append(dict(text=text, label=int(group == 0), group=str(group)))
            if any(key(row["text"]) in used for row in pair):
                continue
            used.update(key(row["text"]) for row in pair)
            rows.extend(pair)
        rng.shuffle(rows)
        return rows

    return (
        make(
            1600,
            TRAIN,
            [
                "苹果",
                "面包",
                "灯",
                "口粮",
                "书",
                "毛巾",
                "橙子",
                "宝石",
                "三颗糖果",
                "两支蜡烛",
            ],
        ),
        make(320, DEV, ["钥匙", "梨", "背包", "帽子", "两卷纸"]),
    )


if __name__ == "__main__":
    import torch

    from experiments.binary_train import Trainer

    if OUT.exists():
        raise FileExistsError(OUT)
    trainer = Trainer(HEAD, SEED)
    torch.manual_seed(SEED)
    trainer.train(OUT, generate)
    trainer.benchmark(OUT)
