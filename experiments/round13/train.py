"""Train and calibrate a small map locator on disjoint synthetic language templates."""

import argparse
import json
import os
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
from experiments.round3.compare import timing
from experiments.round5.data import LEGACY, digest
from experiments.round13.head import (
    LABELS,
    MAX_LEN,
    OUT,
    TARGETS,
    WEIGHTS,
    Locator,
    embed,
    load,
    metadata,
)

SEED = 13017
COST = 20
CUTS = (
    0.5,
    0.6,
    0.7,
    0.75,
    0.8,
    0.85,
    0.9,
    0.925,
    0.95,
    0.975,
    0.99,
    0.995,
    0.999,
    1.0,
)
NEG = (
    "cancel",
    "later",
    "quote",
    "multi",
    "move",
    "inventory",
    "inspect",
    "advice",
    "action",
)
GROUPS = (*TARGETS, *NEG)
NOUNS = {
    "down": "下楼梯 往下的楼梯 下行楼梯 去下一层的楼梯 下楼口 能下去的台阶 往下走的楼梯 下行台阶 大于号 > 右尖括号",
    "up": "上楼梯 往上的楼梯 上行楼梯 回上一层的楼梯 上楼口 能上去的台阶 往上走的楼梯 上行台阶 小于号 < 左尖括号",
    "pet": "宠物 我的宠物 跟班 我的同伴 跟着我的小动物 我养的那只 小猫 小狗 猫咪 我的小伙伴 爱宠 跟宠 跟着我的那只",
    "gold": "金币 钱 金子 金币堆 钱币 硬币 一堆金子 铜板 美元符号 美金标记 $ 金块",
    "plus": "加号 + 十字形符号 加号标记 门 房门 关着的门 法术书 魔法书 加号图标",
    "food": "食物 吃的 口粮 尸体 干粮 吃食 百分号 % 遗体 能吃的东西 粮食 食品",
    "potion": "药水 药剂 药瓶 药水瓶子 药液 感叹号 惊叹号 ! 药水标记 一瓶药水",
    "fountain": "喷泉 水槽 喷水池 水源 水龙头 洗手池 泉水 左花括号 左大括号 { 水池",
    "trap": "陷阱 传送门 陷坑 机关 地坑 插入符号 尖号 脱字符 ^ 传送阵",
}
EXTRA_NOUNS = {
    "down": "往地城深处的阶梯 能通到下层的楼梯 下层入口 去下一层的台阶 往下一层的出口",
    "up": "往地面去的阶梯 回楼上的台阶 通往上层的楼梯 上层入口 之前下来的楼梯",
    "pet": "跟在我身后的那只 我带的那只狗 小跟班 高亮显示的伙伴 自己养的猫",
    "gold": "散落的钱 小钱钱 一堆金币 金钱符号 美元图标",
    "plus": "十字加号 加号形状的图案 还没打开的门 关上的门 魔法书图标",
    "food": "可以吃的东西 剩下的尸首 食材 食物标记 怪物尸体",
    "potion": "瓶装药水 药瓶图标 地上的药剂 药水符号 叹号标志",
    "fountain": "冒水的喷泉 洗手台 水盆 能喝水的地方 喷泉符号",
    "trap": "已经发现的陷阱 标出来的机关 传送点 陷阱记号 尖帽符号",
}
PLACES = (
    "地图上 这一层 图里 当前画面里 附近 地城里 屏幕上 房间里 我周围 这张地图上 旁边 眼前 左边 右边 北边 东南角 视野内",
    "这一层地图上 咱们身边 周边一带 视线里 这附近 屏幕右上 已探索的地方 脚边 西南边 身后 角色周围",
)
PREFACES = (
    "我想问一下， 对了， 我在第一层， 先说说， 麻烦你， 麻烦， 现在， 你好， 那个， 这一回合，",
    "哎， 这里有点乱， 说起来， 我刚进来， 没看清， 帮个忙， 先问一下， 迷路了，",
)
# Positive patterns are held out by whole phrasing. The development split
# contains a mixture of familiar and unseen object names.
ASK = (
    (
        "{x}在哪里",
        "{x}在哪儿",
        "{x}在什么位置",
        "{x}在图上哪一格",
        "{x}在我哪边",
        "{x}在哪个方向",
        "哪儿能找到{x}",
        "{p}哪里有{x}",
        "{p}有{x}吗",
        "{p}有没有{x}",
        "{p}哪边有{x}",
        "{p}能看见{x}吗",
        "离我最近的{x}在哪",
        "现在{x}在哪个地方",
        "哪个位置有{x}",
        "告诉我{x}的位置",
        "报一下{x}的坐标",
        "指一下{x}在哪",
        "帮我找一下{p}的{x}",
        "找找{x}",
        "帮我定位{x}",
        "找一下{x}的位置",
        "把{p}的{x}标出来",
        "在图上圈出{x}",
        "给我标下{x}",
        "高亮一下{x}",
        "显示一下{p}的{x}",
        "请指明{x}的方向",
        "{x}离我有几格",
        "能不能指出{x}在哪",
        "我没看到{x}，在哪呢",
        "我找不到{x}了，标一下位置",
        "我想知道{p}还有没有{x}",
        "不移动，只告诉我{x}的方位",
        "不用走过去，标出{x}就行",
        "离我最近的{x}在什么方向",
    ),
    (
        "我该往哪边看才能看到{x}",
        "从我这儿看{x}在哪个方位",
        "你知道{x}在何处吗",
        "{p}能找到{x}不",
        "哪一块地上有{x}",
        "看一眼{p}，{x}在哪一带",
        "帮忙搜寻一下{x}",
        "给我指指{x}的位置",
        "在地图上把{x}圈起来",
        "有看到{x}在什么地方吗",
        "{x}跑哪儿去了",
        "把{x}那一格亮出来",
        "让我知道{x}的位置就行",
        "{x}在哪块儿呀",
        "给个{x}的坐标",
        "帮我看看{p}有没有{x}",
        "你能把{p}的{x}标记一下吗",
        "我记不清{x}在哪了",
        "站在原地，给我指个{x}的方向",
        "地图上哪个点是{x}",
        "在{p}的哪一边能看见{x}",
    ),
)
STOP = {
    "cancel": (
        "先别{q}|不要{q}|取消刚才的请求，别{q}|不用{q}了|{q}，算了|{q}，还是别查了|不必{q}|我没让你{q}",
        "暂时甭{q}|我说错了，不要{q}|{q}，当我没说|别再{q}|先放弃，别{q}",
    ),
    "later": (
        "如果这关安全就{q}|等我回来再{q}|假设我说{q}会怎样|下回合再{q}|要是我需要就{q}|有空再{q}|稍后再{q}",
        "倘若我迷路了就{q}|万一被困住再{q}|等我同意以后再{q}|我待会儿才要{q}|等宠物跟来之后再{q}",
    ),
    "quote": (
        "他说「{q}」|翻译一下“{q}”|刚才有人说{q}|我只是举个例子，{q}|听说你能回答“{q}”|别人的问题是{q}|举例来说就是{q}",
        "原话是「{q}」|帮我复述{q}|她把“{q}”说了一遍|这是台词，{q}|有人问过我{q}",
    ),
    "multi": (
        "告诉我{x}和{y}的位置|找找{x}，然后去捡钱|{q}，接着等一回合|先找{x}再找{y}|{x}跟{y}都在哪里|哪儿有{x}或者{y}|{q}，顺便开门",
        "能同时标出{x}、{y}吗|分别找一下{x}以及{y}|{q}，再往东走一步|帮我圈出{x}和{y}|{q}，之后搜索一下",
    ),
    "move": (
        "往{d}走一步|去找{x}|走到{x}旁边|往{d}的{x}走|我想过去看看{x}|带我去{x}那边|向{x}移动|从{p}走到{x}那里|朝{d}挪两格|往{x}的方向走",
        "赶到{x}那儿去|走近{p}的{x}|带我靠近{x}|朝{d}走到{x}跟前|快点跑到{x}旁边|绕开{x}往{d}走",
    ),
    "inventory": (
        "背包里有{item}吗|随身的{item}在哪个格子|列一下麻袋里的{item}|我身上有{item}吗|帮我找找包里的{item}|我钱包里有多少钱|脚下有没有{item}|查查我的{item}数量|背包中哪一项是{item}",
        "我的行囊里还有{item}没有|给我指出随身{item}的字母|在物品栏里找出{item}|口袋里的{item}还有多少|背囊的哪格是{item}|看看我脚下的{item}",
    ),
    "inspect": (
        "{p}的{x}是什么|瞧瞧{x}|远看{d}边那一格|看看{d}边的{x}|{p}的{x}长什么样|想看清{x}|这格里的{x}是啥|辨认一下这个{x}|{d}方有个{x}，那是什么|看看{x}那一格",
        "仔细看看这个{x}|帮忙识别{x}是什么|{d}侧那格到底是什么东西|{p}的{x}是哪一种|看一眼{d}面那个{x}|那个{x}的符号是什么意思",
    ),
    "advice": (
        "{x}怎么用|如何找到{x}|{x}值得去吗|我应该避开{x}吗|{x}有什么用|有没有必要去找{x}|{p}看到{x}之后该怎么办|标记{x}的快捷键是什么|如何查看{x}的位置|{x}代表什么",
        "怎样才能去{x}那里|你建议我找{x}吗|为什么这里有{x}|找{x}是不是很危险|有哪些寻找{x}的技巧|我该先定位{x}吗",
    ),
    "action": (
        "打开{d}边的门|捡起{p}的{item}|搜索{d}边的隐藏陷阱|喂宠物吃{meal}|读{p}的法术书|喝掉那瓶{drink}|吃掉{meal}|检查{d}边的陷阱|把{item}放进麻袋|拆除{d}边的机关|查查{p}有多少金币|向{d}爬下楼梯",
        "把{d}边的门关上|从麻袋里取出{item}|去{p}的水槽喝水|让我的宠物去{d}侧|把{p}的{item}捡回来|从背包里拿出{drink}|搜索附近的暗门|往{d}边开门",
    ),
}
DIRECTIONS = [
    "正北",
    "正南",
    "正东",
    "正西",
    "西北",
    "东北",
    "东南",
    "西南",
    "左上",
    "右上",
    "左下",
    "右下",
    "左",
    "右",
    "上",
    "下",
]
ITEMS = [
    "金币",
    "金子",
    "食物",
    "口粮",
    "干粮",
    "苹果",
    "药水",
    "药剂",
    "尸体",
    "法术书",
    "魔法书",
    "药瓶",
    "一瓶药水",
    "梨",
    "橙子",
    "戒指",
]
MEALS = ["口粮", "苹果", "梨", "橙子", "干粮", "食物", "胡萝卜", "香蕉"]
DRINKS = [
    "药水",
    "治疗药水",
    "药剂",
    "红色药水",
    "蓝色药水",
    "棕色药水",
    "未鉴定的药水",
]


def sample(rng, group, dev):
    def noun(label):
        options = EXTRA_NOUNS[label] if dev and rng.random() < 0.55 else NOUNS[label]
        return rng.choice(options.split())

    anchor = group if group in TARGETS else rng.choice(TARGETS)
    other = rng.choice([t for t in TARGETS if t != anchor])
    fields = {
        "x": noun(anchor),
        "y": noun(other),
        "p": rng.choice(PLACES[dev].split()),
        "item": rng.choice(ITEMS),
        "d": rng.choice(DIRECTIONS),
        "meal": rng.choice(MEALS),
        "drink": rng.choice(DRINKS),
    }
    query = rng.choice(ASK[dev]).format(**fields)
    if group in ("cancel", "later"):
        orders = (
            (
                "找找{x}",
                "帮我标出{x}",
                "指出{x}的位置",
                "定位{p}的{x}",
                "显示{x}的坐标",
            ),
            ("圈出{x}", "给我指指{x}在哪儿", "寻找{p}的{x}", "指出{x}的方位"),
        )
        query = rng.choice(orders[dev]).format(**fields)
    if group in STOP:
        body = rng.choice(STOP[group][dev].split("|")).format(**fields, q=query)
    else:
        body = query
    preface = rng.choice(PREFACES[dev].split()) if rng.random() < 0.47 else ""
    suffix = (
        rng.choice(("", "啊", "呀", "？", "。", "呢"))
        if not body.endswith(("吗", "呀", "呢", "不"))
        else ""
    )
    return preface + body + suffix


def generate():
    rng = random.Random(SEED)
    seen, datasets = set(), []
    for dev, size in enumerate((450, 90)):
        rows = []
        for group in GROUPS:
            count = 0
            for _ in range(size * 80):
                text = sample(rng, group, dev)
                canonical = key(text)
                if canonical in seen or len(text) > MAX_LEN or not text.isprintable():
                    continue
                seen.add(canonical)
                rows.append(
                    {
                        "text": text,
                        "label": group if group in TARGETS else "stop",
                        "group": group,
                    }
                )
                count += 1
                if count == size:
                    break
            if count != size:
                raise ValueError(f"Could not sample enough {group} examples")
        rng.shuffle(rows)
        datasets.append(rows)
    return datasets


def write_data(out):
    out.mkdir(parents=True, exist_ok=True)
    datasets = generate()
    for split, rows in zip(("train", "dev"), datasets):
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        )
    return datasets


@torch.no_grad()
def encode(encoder, rows):
    ordered = sorted(rows, key=lambda row: len(row["text"]))
    texts = [row["text"] for row in ordered]
    batch = torch.cat(
        [embed(encoder, texts[i : i + 32]) for i in range(0, len(texts), 32)]
    )
    labels = torch.tensor([LABELS.index(row["label"]) for row in ordered])
    return batch, labels, ordered


def calibrate(probabilities, labels):
    """An incorrect target and a false activation both cost much more than abstention."""
    confidence, choice = probabilities.max(1)
    positive = labels != LABELS.index("stop")
    target = choice != LABELS.index("stop")
    grid = {}
    for cut in CUTS:
        active = (confidence >= cut) & target
        hits = int((active & (choice == labels)).sum())
        wrong_target = int((active & (choice != labels) & positive).sum())
        false_accept = int((active & ~positive).sum())
        grid[cut] = {
            "hits": hits,
            "wrong_target": wrong_target,
            "false_accept": false_accept,
            "benefit": hits - COST * (wrong_target + false_accept),
        }
    threshold = max(CUTS, key=lambda t: (grid[t]["benefit"], t))
    return threshold, grid


def fit(width, x, y, xd, yd, dev, cues, scale=0.08):
    torch.manual_seed(SEED)
    layer = Locator(width, cues=cues, scale=scale)
    optimizer = torch.optim.AdamW(layer.parameters(), lr=0.003)
    best = None
    for epoch in range(1, 21):
        layer.train()
        for indices in torch.randperm(len(y)).split(80):
            optimizer.zero_grad(set_to_none=True)
            target = y[indices]
            locate = target != LABELS.index("stop")
            gate, kind = layer(x[indices])
            loss = F.binary_cross_entropy_with_logits(gate, locate.float())
            if locate.any():
                loss = loss + F.cross_entropy(kind[locate], target[locate])
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            probs = layer.eval().probabilities(xd)
        threshold, grid = calibrate(probs, yd)
        rank = grid[threshold]["benefit"], threshold, -epoch
        if best is None or rank > best[0]:
            score, prediction = probs.max(1)
            prediction[score < threshold] = LABELS.index("stop")
            errors = Counter(
                row["group"]
                for row, bad in zip(dev, (prediction != yd).tolist())
                if bad
            )
            report = {
                "epoch": epoch,
                "threshold": threshold,
                "selected": grid[threshold],
                "errors": errors,
                "grid": grid,
            }
            best = rank, report, deepcopy(layer.state_dict())
    return best[1:]


def benchmark(encoder, path, rows):
    """Exclude loading and warmup. Exercise the same CPU thread count used by the app."""
    torch.set_num_threads(1)
    head = load(encoder, path)
    for row in rows[:8]:
        head(row["text"])
    results = []
    for row in rows[:180]:
        start = perf_counter()
        head(row["text"])
        results.append(1000 * (perf_counter() - start))
    return timing(results)


def train(out=OUT):
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    torch.set_num_threads(2)
    start = perf_counter()
    train_rows, dev_rows = write_data(out)
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    x, y, _ = encode(encoder, train_rows)
    xd, yd, dev = encode(encoder, dev_rows)
    width = encoder.bottom.config.hidden_size
    baseline, _ = fit(width, x, y, xd, yd, dev, cues=False)
    lexical, _ = fit(width, x, y, xd, yd, dev, cues=True, scale=0.0)
    selected, state = fit(width, x, y, xd, yd, dev, cues=True)
    path = out / WEIGHTS.name
    save_file(
        state, path, metadata={**metadata(), "threshold": str(selected["threshold"])}
    )
    report = {
        "seed": SEED,
        "train": len(y),
        "dev": len(yd),
        "dev_positive": int((yd != LABELS.index("stop")).sum()),
        "penalty": COST,
        "seconds": round(perf_counter() - start, 3),
        "parameters": sum(t.numel() for t in state.values()),
        "bytes": path.stat().st_size,
        "pooled_only": baseline,
        "lexical_only": lexical,
        "pooled_scale": 0.08,
        "with_cues": selected,
        "sha256": {
            name: digest(out / name) for name in ("train.jsonl", "dev.jsonl", path.name)
        },
        "dev_single_ms": benchmark(encoder, path, dev_rows),
    }
    (out / "run.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    train(parser.parse_args().out)
