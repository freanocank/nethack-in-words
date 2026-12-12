"""Train a binary CPU head on generated inspection requests with independent dev phrasing."""

import argparse
import json
import random
from collections import Counter
from copy import deepcopy
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round11.head import OUT, WEIGHTS, Classifier, embed, metadata

SEED = 11017
CUTS = (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.925, 0.95, 0.975, 0.99, 0.995, 0.999, 1.0)
GROUPS = (
    "adjacent",
    "pet",
    "plus",
    "gold",
    "cancel",
    "conditional",
    "quote",
    "combined",
    "action",
    "advice",
    "hidden",
    "range",
)
DIRECTIONS = "正北 正南 正东 正西 西北 东北 东南 西南 左上 右上 左下 右下 左 右 上 下".split()
PLACES = ("这格", "那一格", "相邻一格", "方一格", "边那格", "面的一格", "方紧挨我的格子")
PETS = ("我的宠物", "我带的宠物", "跟着我的那只", "身边的伙伴", "我的小跟班", "我养的那只", "高亮的同伴")
PLUS = ("那个加号", "这个 +", "加号那格", "符号+", "画面里的加号", "这个十字形的标记", "地图上的+")
GOLD = ("美元符号", "地图上的$", "这个美金符号", "那个钱币符", "符号 $", "$ 那格", "那个金钱符号")
PREFIXES = ("", "请", "能不能帮我", "现在", "我想", "先给我", "替我", "麻烦你", "帮忙", "先", "请你")
BACKGROUNDS = (
    "",
    "现在，",
    "对了，",
    "这个回合，",
    "在这层，",
    "这次，",
    "等一下，",
    "在这儿，",
    "嗯，",
    "先等一下，",
)
LOOKS = ("查看", "看清楚", "看下", "观察", "认一认", "看看", "瞧瞧", "辨认下", "仔细看", "查一下")
TEMPLATES = {
    "adjacent": (
        "{v}{cell}",
        "{d}方贴着我的是什么",
        "我{cell}有啥东西",
        "{cell}是个什么",
        "我旁边{cell}的符号是什么",
        "{d}边挨着我的那格能{v}吗",
        "{v}我{cell}的东西",
        "弄清{cell}是墙还是门",
        "辨别一下{cell}的东西",
        "{v}紧挨着我的{d}方的格子",
    ),
    "pet": (
        "{v}{pet}",
        "{pet}是猫还是狗",
        "{pet}到底是什么",
        "认一下{pet}是啥动物",
        "帮我看看{pet}长什么样",
        "我想知道{pet}是哪一种动物",
        "确认{pet}的种类",
        "观察{pet}的模样",
    ),
    "plus": (
        "{v}{plus}",
        "{plus}究竟是门还是书",
        "{plus}那里有什么东西",
        "{plus}是不是房门",
        "帮我辨认{plus}上的东西",
        "弄明白{plus}是啥",
        "告诉我{plus}是扇门吗",
        "{v}{plus}是不是法术书",
    ),
    "gold": (
        "{v}{gold}",
        "{gold}是金币吗",
        "{gold}那边有多少钱",
        "看清{gold}的数量",
        "{v}{gold}是什么东西",
        "我想知道{gold}的金币有几枚",
        "{gold}究竟是什么",
        "数一下{gold}有多少金子",
    ),
    "cancel": ("不要{q}", "先不{q}", "算了，别{q}", "{q}，算了", "不用{q}", "放弃{q}", "不许{q}"),
    "conditional": ("如果有时间就{q}", "看不清的话再{q}", "假设我想{q}", "要是发现了再{q}", "等到天亮再{q}"),
    "quote": ("他刚说“{q}”", "你听说过{q}吗", "翻译一下：{q}", "例如{q}", "刚才有人说{q}", "举个例子，{q}"),
    "combined": (
        "{q}，然后往回走",
        "{q}，顺便开门",
        "同时看看{cell}和{pet}",
        "{q}再捡起来",
        "看完{pet}接着看{plus}",
        "分别{v}{plus}和{gold}",
        "{q}，再{v}周围",
    ),
    "action": (
        "走到{cell}",
        "朝{d}开门",
        "捡起{gold}的东西",
        "往{cell}走",
        "搜索{cell}",
        "把{plus}打开",
        "把{pet}叫回来",
        "拿上{plus}的书",
        "给{pet}喂口粮",
        "往{d}走两步",
    ),
    "advice": (
        "{plus}一般代表什么",
        "怎么养{pet}",
        "{gold}在游戏里有什么用",
        "靠近{cell}安全吗",
        "如何打开{plus}",
        "能教我{q}的按键吗",
        "我应该往{d}走吗",
        "有{pet}的攻略吗",
    ),
    "hidden": (
        "{v}{cell}有没有隐藏的陷阱",
        "{v}{pet}的血量",
        "查一下{plus}后面有什么",
        "背包里有多少金币",
        "{v}身上有多少钱",
        "{v}{pet}的等级",
        "看看{cell}藏着什么",
        "{plus}卖多少钱",
    ),
    "range": (
        "{v}{d}边第三格",
        "看看{d}方最远的格子",
        "确认{d}边隔着两个格子的是什么",
        "{d}面所有符号都是什么",
        "地图{d}角最远处有啥",
        "仔细瞧{d}方五步外的东西",
        "{v}{d}边三格里的东西",
    ),
}
DEV = {
    "adjacent": (
        "在我{d}边紧挨着的那一格是啥",
        "{v}紧贴角色{d}边的那一格",
        "{cell}上到底是啥",
        "给我认认{cell}显示的图标",
        "想知道{cell}那个图案是什么",
        "{v}一下{d}面紧挨的地方",
    ),
    "pet": (
        "{pet}究竟啥品种",
        "{v}{pet}的长相",
        "{pet}是小狗吗",
        "我这局带的宠物是什么动物",
        "{pet}能看出是小猫还是狗狗吗",
        "那只{pet}，{v}它",
    ),
    "plus": (
        "{plus}，我想瞧清它",
        "帮我分清{plus}是书还是门",
        "那个{plus}是本书吗",
        "我问的是{plus}位置的物品，到底是啥",
        "{plus}那儿是一扇门吗",
    ),
    "gold": (
        "{gold}标记的那堆有几枚钱",
        "那格{gold}是不是金币",
        "辨识{gold}指的是什么",
        "能数数{gold}这笔钱吗",
        "我想瞅瞅{gold}那一格",
        "{gold}有多少枚",
    ),
    "cancel": ("不想{q}了", "甭{q}了", "{q}，取消吧", "我没让你{q}", "别再{q}了", "{q}还是算了吧"),
    "conditional": ("万一走错了就{q}", "等我同意以后再{q}", "倘若前面有怪物就{q}", "要是能回去就{q}"),
    "quote": ("有人跟我说过{q}", "这是个例子，{q}", "她说要{q}", "照着复述「{q}」", "听说有人会{q}"),
    "combined": (
        "先{q}随后搜索",
        "{q}，顺便拾取钱币",
        "一起看看{gold}和{pet}吧",
        "看清{plus}之后还要{v}{cell}",
    ),
    "action": (
        "把{cell}的东西放进袋子",
        "向{d}跑",
        "关上{cell}的门",
        "走过去摸摸{pet}",
        "去把{gold}捡回来",
        "读读{plus}上的字",
    ),
    "advice": (
        "告诉我{q}要怎么操作",
        "{pet}该怎么养",
        "怎样才能走到{cell}",
        "{gold}值得去捡吗",
        "碰到{plus}时应该怎么办",
    ),
    "hidden": (
        "我想知道{pet}的好感",
        "判断{cell}是不是密门",
        "{v}{pet}的隐藏属性",
        "{v}{plus}背后是什么",
        "{v}我的钱包里有几枚金币",
    ),
    "range": (
        "告诉我在{d}边隔了三格的是啥",
        "瞧瞧{d}侧最远处是什么",
        "{v}离我{d}方两格的物品",
        "{v}{d}边第二个格子",
        "{d}方四格远的位置上是什么",
    ),
}


def example(rng, group, dev):
    templates = DEV if dev else TEMPLATES
    d = rng.choice(DIRECTIONS)
    fields = dict(
        d=d,
        cell=d + rng.choice(PLACES),
        v=rng.choice(LOOKS),
        pet=rng.choice(PETS),
        plus=rng.choice(PLUS),
        gold=rng.choice(GOLD),
    )
    frame = rng.choice(templates[group])
    if "{q}" in frame:
        fields["q"] = rng.choice(templates[rng.choice(GROUPS[:4])]).format(**fields)
    text = frame.format(**fields)
    imperative = text.startswith(
        LOOKS
        + (
            "想知道",
            "认一下",
            "弄",
            "观察",
            "确认",
            "告诉",
            "数",
            "辨",
            "捡",
            "拿",
            "去",
            "关",
            "往",
            "走",
            "向",
            "给",
            "把",
            "朝",
            "判断",
        )
    )
    question = any(
        word in text for word in ("啥", "什么", "哪", "多少", "几枚", "怎么", "还是", "如何", "吗")
    )
    if imperative and rng.random() < 0.8:
        prefix = rng.choice(PREFIXES)
    elif question and group in ("adjacent", "pet", "plus", "gold", "advice", "hidden", "range"):
        prefix = rng.choice(("", "请问，", "能告诉我，", "说说看，", "我想问一下，", "帮我确认下，"))
    else:
        prefix = rng.choice(BACKGROUNDS)
    if text.endswith("吗"):
        suffix = rng.choice(("", "？"))
    elif question:
        suffix = rng.choice(("", "？", "呀", "呢", "啊"))
    else:
        suffix = rng.choice(("", "。", "吧", "呀", "啊"))
    return prefix + text + suffix


def generate():
    rng, seen = random.Random(SEED), set()
    datasets = []
    for dev, count in ((False, 300), (True, 60)):
        rows = []
        for group in GROUPS:
            label = int(group in GROUPS[:4])
            goal = count * (1 + label)
            for _ in range(50 * goal):
                text = example(rng, group, dev)
                canonical = key(text)
                if canonical in seen:
                    continue
                seen.add(canonical)
                rows.append(dict(text=text, label=label, group=group))
                goal -= 1
                if not goal:
                    break
            if goal:
                raise ValueError(f"Insufficient samples for {group}")
        rng.shuffle(rows)
        datasets.append(rows)
    return datasets


@torch.no_grad()
def encode(encoder, rows):
    rows = sorted(rows, key=lambda r: len(r["text"]))
    texts = [row["text"] for row in rows]
    x = torch.cat([embed(encoder, texts[i : i + 32]) for i in range(0, len(texts), 32)])
    return x, torch.tensor([row["label"] for row in rows], dtype=torch.float32), rows


def calibrate(scores, labels):
    pos = labels.bool()
    grid = {}
    for cut in CUTS:
        decisions = scores >= cut
        hits = int((decisions & pos).sum())
        wrong = int((decisions & ~pos).sum())
        grid[cut] = dict(hits=hits, wrong=wrong, benefit=hits - 10 * wrong)
    return max(CUTS, key=lambda c: (grid[c]["benefit"], c)), grid


def fit(width, x, y, xd, yd, dev, use_cues):
    torch.manual_seed(SEED)
    layer = Classifier(width, use_cues)
    optimizer = torch.optim.AdamW(layer.parameters(), lr=0.003)
    best = None
    for epoch in range(1, 21):
        layer.train()
        for idx in torch.randperm(len(y)).split(64):
            optimizer.zero_grad(set_to_none=True)
            loss = F.binary_cross_entropy_with_logits(layer(x[idx]), y[idx])
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            scores = layer.eval()(xd).sigmoid()
        threshold, grid = calibrate(scores, yd)
        rank = (grid[threshold]["benefit"], threshold, -epoch)
        if best is None or rank > best[0]:
            failures = Counter(
                r["group"]
                for r, score in zip(dev, scores.tolist())
                if (score >= threshold) != bool(r["label"])
            )
            best = (
                rank,
                dict(epoch=epoch, threshold=threshold, grid=grid, errors=failures),
                deepcopy(layer.state_dict()),
            )
    return best[1:]


def train(out=OUT):
    start = perf_counter()
    torch.set_num_threads(2)
    out.mkdir(exist_ok=True, parents=True)
    train_rows, dev_rows = generate()
    for split, rows in (("train", train_rows), ("dev", dev_rows)):
        (out / f"{split}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    x, y, _ = encode(encoder, train_rows)
    xd, yd, dev = encode(encoder, dev_rows)
    width = encoder.bottom.config.hidden_size
    baseline, _ = fit(width, x, y, xd, yd, dev, use_cues=False)
    selected, state = fit(width, x, y, xd, yd, dev, use_cues=True)
    path = out / WEIGHTS.name
    save_file(state, path, metadata=dict(metadata(), threshold=str(selected["threshold"])))
    report = dict(
        seed=SEED,
        train=len(y),
        dev=len(yd),
        seconds=round(perf_counter() - start, 3),
        parameters=sum(t.numel() for t in state.values()),
        bytes=path.stat().st_size,
        pooled_only=baseline,
        with_cues=selected,
        sha256={name: digest(out / name) for name in ("train.jsonl", "dev.jsonl", path.name)},
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    train(parser.parse_args().out)
