"""Balanced synthetic requests for one door action now, independent of any map.

A positive is a request. Actually identifying a single reachable door, resolving
a reference and securing consent belong to the caller. Negatives deliberately
reuse the same commands, including their targets and polite fillers.
"""

import random
import unicodedata
from functools import lru_cache

DIRECTIONS = "左 右 上 下 左上 右上 左下 右下 东 南 西 北 东南 西南 东北 西北".split()
REFERENCE = (
    "它 刚看的那扇 刚指的那扇门 刚选的那道门 我点的那扇门 这扇 那扇 "
    "刚才选中的门 这道门 刚点过的门 我刚查看的这扇 刚标出来的门"
).split()
PROXIMATE = "这边的门 附近的门 旁边的门 身边的房门 紧邻我的门 跟前的门 近旁的门".split()
PREFIX = "请 帮我 麻烦你 给我 快点 劳驾 赶紧 我来 我要 咱们 替我 帮个忙 先 立刻 现在 直接 试着".split()
ENDING = "吧 嘛 呗 啊 呀 啦 好了 就行了 就成 就好 试试 试一下".split()
SCENE = "好冷 光太暗 风真大 屋里好吵 已经到地方了 周围没人 这里很闷 走廊太窄 路被挡住了 外面有声音 天花板在漏水 我在屋里 到路口了".split()
NEXT = "等一回合 往前走 去楼梯 休息 探路 走进去 捡起苹果 查背包 吃饭 存档".split()
BAN = "别 别再 不要 不用 不许 禁止 先别 千万别 不准 暂时别 我没让你 不想".split()
PAST = "刚刚 刚才 先前 前几轮 昨天 前一层 上局 早就".split()
LATER = "过一会 等我回来 待会儿 捡完东西 走到跟前 明天 看完地图 下个回合".split()
QUESTION = "合适吗 好不好 行不行 可以么 有用吗 安全吗 会怎样 要多久 要按啥键".split()
SPEAKER = "店主 朋友 游戏里的角色 同伴 另一个玩家 邻居 路人".split()
ITEM = "背包 木箱 选项 菜单 地图 提示栏 物品栏 聊天框 窗户".split()

# The different frames for dev avoid evaluating the exact train templates
# with only their names or compass points changed. V = verb, T = target.
_TRAIN = """
{V}{T}
{P}{V}{T}
{V}{T}{E}
{P}{V}{T}{E}
把{T}{V}{E}
{P}把{T}{V}
{P}把{T}{V}{E}
{T}，{P}{V}
{T}，{V}{E}
{T}给我{V}
{P}{V}一下{T}
{P}把{T}{V}一下
我想{V}{T}
我就要{V}{T}{E}
只要把{T}{V}就行
这回{P}{V}{T}
{S}，{V}{T}
{S}，{P}把{T}{V}
{S}，{T}先{V}
{V}{T}，{S}
{P}{V}{T}，谢谢
就{T}，{V}一下
{T}，{P}给我{V}
现在就{V}{T}{E}
""".strip().splitlines()
_DEV = """
麻烦把{T}给{V}{E}
{T}，现在{V}吧
我这回想{V}{T}
就把{T}{V}好了
{V}一下{T}{E}
{P}{V}{T}看看
{T}，{V}就行了
{P}试一试{V}{T}
给我把{T}{V}一次
{S}，这就{V}{T}
{S}，能动手了，把{T}{V}
{S}，{P}{V}一下{T}
{P}将{T}{V}吧
{T}，试着{V}一下
就选{T}，帮忙{V}
""".strip().splitlines()

# For each base request produce a negative about the same event. Most
# negatives keep the whole request C verbatim, others switch its scope.
_NEG_TRAIN = """
{B}{V}{T}
{T}，{B}{V}
{C}，算了
我没说过要{V}{T}
要是安全就{C}
如果没人就{C}
{L}再{V}{T}
{C}，然后{N}
先{V}{T}再{N}
{C}，不对，改成{N}
{C}，还是算了吧
{A}说，{C}
把「{C}」翻译一下
纸条上写着{C}
听说{A}想{V}{T}
{H}我想{V}{T}
我{H}已经把{T}{V}了
{V}{T}{Q}
能不能{V}{T}
检查一下{T}有没有{V}
{P}{V}{I}
{V}{T}还是{N}
{P}把所有门都{V}
去{T}那边看看
""".strip().splitlines()
_NEG_DEV = """
{B}把{T}{V}
{C}，先停一下
除非确定安全，否则别{V}{T}
{L}才{V}{T}
{C}，接着{N}
{C}，说错了，先{N}
{A}刚才让我{V}{T}
我只是在复述『{C}』
屏幕里显示的是{C}
我记得{H}{V}过{T}
{V}{T}会消耗回合吗
{P}告诉我{T}是否已经{V}
把{I}{V}{E}
{T}，{V}两次吧
{P}看看{T}是什么样的
""".strip().splitlines()


def key(text):
    """Ignore punctuation and spacing for cross-split and held-out overlap checks."""
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()
    )


def _slots(rng, opening):
    pick = rng.choice
    verb = pick(
        ("开", "打开", "推开", "拉开", "开启", "开一开")
        if opening
        else ("关", "关上", "关闭", "带上", "合上", "关严", "关一关")
    )
    direction = pick(DIRECTIONS)
    side = direction + pick(("边", "面", "方", "侧"))
    state = pick(("关着的", "紧闭的") if opening else ("开着的", "敞着的"))
    target = pick(
        (
            "门",
            "房门",
            pick(REFERENCE),
            pick(REFERENCE),
            pick(PROXIMATE),
            direction + "门",
            side + "的门",
            side + "那扇门",
            side + "这扇",
            side + "的那道门",
            "那扇" + state + "门",
            side + state + "门",
        )
    )
    return dict(
        V=verb,
        T=target,
        P=pick(PREFIX),
        E=pick(ENDING),
        S=pick(SCENE),
        B=pick(BAN),
        L=pick(LATER),
        N=pick(NEXT),
        A=pick(SPEAKER),
        H=pick(PAST),
        Q=pick(QUESTION),
        I=pick(ITEM),
    )


def _draw(positives, negatives, pairs_per_frame, seed, seen):
    rng = random.Random(seed)
    rows = []
    # Rotate the negative frame independently of the positive. Balance each
    # frame across open/close requests and both labels across punctuation.
    for k in range(pairs_per_frame):
        for i, pos in enumerate(positives):
            neg = negatives[(i + k // 2) % len(negatives)]
            for _ in range(500):
                slots = _slots(rng, k % 2 == 0)
                yes = pos.format(**slots)
                no = neg.format(C=yes, **slots)
                if "一" in slots["V"] and any(
                    s in yes + no for s in ("一下", "一次", "两次", "有没有", "过")
                ):
                    continue
                if any(
                    s in yes + no
                    for s in (
                        "给我给我",
                        "先给我给我",
                        "试着试一试",
                        "试试试",
                        "给我给它",
                    )
                ):
                    continue
                a, b = key(yes), key(no)
                if a != b and a not in seen and b not in seen:
                    seen.update((a, b))
                    break
            else:
                raise ValueError((pos, neg))
            comma = rng.choice(("，", "，", "，", " ", ",", ""))
            stop = rng.choice(("", "", "", "", "", "。", "！"))
            rows.extend(
                (phrase.replace("，", comma) + stop, label)
                for phrase, label in ((yes, 1), (no, 0))
            )
    rng.shuffle(rows)
    return tuple(rows)


@lru_cache(maxsize=1)
def _datasets():
    seen = set()
    train = _draw(_TRAIN, _NEG_TRAIN, 100, 24001, seen)
    dev = _draw(_DEV, _NEG_DEV, 40, 24002, seen)
    return {"train": train, "dev": dev}


def generate(split):
    """A fresh list of 4,800 training or 1,200 development (text, label) pairs."""
    if split not in ("train", "dev"):
        raise ValueError("split must be train or dev")
    return list(_datasets()[split])
