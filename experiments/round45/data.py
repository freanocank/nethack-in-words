"""Synthetic current-count requests paired with non-requests about the same stack."""

import random
import re
from pathlib import Path

from experiments.binary_head import BinaryHead
from experiments.round15.head import normalize

OUT = Path(__file__).resolve().parents[2] / ".local/round45/model"
SEED = 4501
CUES = tuple(
    re.compile(r)
    for r in (
        r"不|没|别|勿|取消|算了|甭",
        r"过去|以前|昨天|之前|上次|刚才|当时|刚刚|原来|最初",
        r"要是|假如|如果|一会|稍后|以后|明天|之后|等到|下次|再说",
        r"能|该|够|需要|最多|起码|至少|建议|才能|值|价格|重|钱|回合|几天",
        r"说过|复述|重复|这句|听说|提过|刚说|翻译|问过|举例|示范|告诉他",
        r"吃|喝|扔|存进|拿出|取出|放入|捡|丢|卖|买",
    )
)
HEAD = BinaryHead(
    "stock-now-v1", OUT / "light.json", OUT / "count.safetensors", CUES, 5
)

TRAIN = (
    "钥匙 香蕉 梨 甜瓜 蜡烛 面包 戒指 毛巾 书 眼罩 牛奶 罐头 煎饼 靴子",
    "背包里 我身上 物品栏 地上 脚下 脚边 麻袋里 麻袋里面 背包和地上 地上跟麻袋里",
    "请 帮忙 帮我 先 麻烦 我想知道 能告诉我 查下 来看看 说下 看一下 跟我讲下",
    (
        "{p}的{x}还剩多少",
        "{x}在{p}还有几个",
        "{p}有几个{x}",
        "{p}的{x}数量",
        "{p}存着多少{x}",
        "{x}，{p}现在剩几个",
        "{p}的{x}到底有多少",
        "{p}一共带了多少{x}",
        "{p}的{x}总数是多少",
        "数数{p}的{x}",
        "报一下{p}的{x}数量",
        "{x}还有多少在{p}",
    ),
    (
        "不要{q} 别问{q} 不用{q} 我不想知道{q} {q}算了 不需要你告诉我{q}",
        "上次问{q} 昨天{q} 还记得之前{q} 刚进来时{q} 当时{q} 我原来问的{q}",
        "等我回来再看{q} 以后再问{q} {q}晚点再看 如果有人问{q} 明天{q} 下次才看{q}",
        "{p}的{x}最多能有几个 {p}要几个{x}才够 {p}应该有多少{x} {p}的{x}值多少钱 {p}的{x}够用几回 {p}能放多少{x}",
        "朋友说{q} 他说{q} 我说过{q} 翻译一下{q} 她提过{q} 复述{q} 什么叫{q}",
        "{p}的{x}有多少就拿多少 {p}放几个{x} 吃几个{p}的{x} {q}就捡几个 {p}再存几个{x} {p}的{x}有几个就卖几个",
    ),
)
DEV = (
    "糖果棒 镜子 眼镜 橙子 灯",
    "行囊里 身上 随身麻袋中 地面上 脚底下 背包与脚边 麻袋和背包里",
    "劳驾 我想问问 给我讲讲 赶紧确认 我想了解 查询 告诉我",
    (
        "现在{p}有多少个{x}",
        "算一下{p}的{x}共有多少",
        "{p}的{x}剩下几个了",
        "{x}在{p}的数量是多少",
        "{p}放了多少个{x}",
        "清点清点{p}的{x}",
        "我还有几个{x}在{p}",
        "{p}的{x}有多少来着",
    ),
    (
        "先别看{q} 没让你查{q} 甭管{q} {q}不用查了",
        "以前{q} 刚才{q} 之前问过{q} 最初{q}",
        "稍后再查{q} {q}一会再说 假如他问{q} 等到明天再数{q}",
        "{p}需要多少{x} {p}的{x}至少要有几个 {p}的{x}有多重 {p}的{x}能撑几天",
        "听说你问{q} 重复一下{q} 谁说过{q} {q}这句话啥意思",
        "从{p}取出几个{x} {p}的{x}丢几个 要买多少{x}放到{p} {p}的{x}捡几个",
    ),
)


def generate():
    rng = random.Random(SEED)
    used = set()

    def make(source, n):
        names, places, lead, queries, negatives = source
        rows = []
        while len(rows) < 2 * n:
            p, x = (rng.choice(v.split()) for v in (places, names))
            q = rng.choice(queries).format(p=p, x=x)
            group = rng.randrange(len(negatives))
            bad = rng.choice(negatives[group].split()).format(q=q, p=p, x=x)
            prefix = rng.choice(["", "", rng.choice(lead.split())])
            end = rng.choice(["", "？", "呀", "呢", "啊", "。"])
            pair = [prefix + s + end for s in (q, bad)]
            if any(normalize(t) in used for t in pair):
                continue
            used.update(map(normalize, pair))
            for i, text in enumerate(pair):
                rows.append(
                    dict(text=text, label=1 - i, group=str(group + 1 if i else 0))
                )
        rng.shuffle(rows)
        return rows

    return make(TRAIN, 1500), make(DEV, 360)
