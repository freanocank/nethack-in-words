"""Train a binary CPU head on generated route preview requests with independent dev phrasing."""

import argparse
import json
import random
from collections import Counter
from copy import deepcopy
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round14.head import OUT, WEIGHTS, Classifier, embed, load, metadata

SEED = 14023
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
POSITIVE = ("how", "path", "guide", "preview")
TARGETS = (
    ("下楼梯", "朝下的楼梯", "通往下层的楼梯", "楼梯向下的地方", "大于号", ">"),
    ("上楼梯", "往上走的楼梯", "通往上层的台阶", "上行楼梯", "小于号", "<"),
    ("金币", "钱堆", "金子", "地图上的钱", "那个美元符号", "$"),
    ("加号边上", "那个加号旁边", "+ 旁", "这个十字旁", "门边", "门前", "门口", "门旁"),
    ("食物", "干粮", "地上的口粮", "那份吃的", "食物那一格", "%"),
    ("药水", "地上那瓶药", "那瓶药水", "药瓶", "药水标记", "!"),
    ("喷泉", "那眼喷泉", "喷水池", "水泉", "那个喷泉", "{"),
    (
        "刚才点的格子",
        "刚选中的位置",
        "我点的那格",
        "上次点的位置",
        "选中格",
        "我刚刚点的地方",
    ),
)
INTRO = (
    "",
    "",
    "",
    "请问，",
    "现在，",
    "在这层，",
    "劳驾，",
    "我想问下，",
    "帮个忙，",
    "麻烦你，",
)
ENDING = ("", "", "", "？", "。", "啊", "呀", "呢")
TRAIN = {
    "how": (
        "去{t}怎么走",
        "咋走到{t}",
        "怎样才能到{t}",
        "怎么过去{t}那边",
        "我如何走到{t}",
        "到{t}该往哪里走",
        "从这儿要怎么到{t}",
        "怎么去{t}",
        "{t}要怎么走过去",
        "怎样到达{t}",
    ),
    "path": (
        "显示通往{t}的路线",
        "从脚下到{t}的路径",
        "画出到{t}的最短路线",
        "去{t}的路在哪",
        "想看看去{t}的路",
        "找一条去{t}的路",
        "规划前往{t}的路径",
        "有通往{t}的路吗",
        "标出到{t}的线路",
        "给我到{t}的走法",
    ),
    "guide": (
        "去{t}该往哪边拐",
        "到{t}还要走几步",
        "告诉我去{t}该走哪几格",
        "去{t}请指路",
        "指一条到{t}的路",
        "从这里到{t}往哪个方向走",
        "哪条路通到{t}",
        "我该朝哪走才能到{t}",
        "去{t}得绕哪边",
        "说说走到{t}的具体步骤",
    ),
    "preview": (
        "预览去{t}的路径",
        "只给我看通向{t}的路",
        "到{t}的路线画一下，别移动",
        "不要动，看看去{t}的最短路径",
        "我站在原地，怎么去{t}",
        "只问路，如何抵达{t}",
        "到{t}先不走，只看路线",
        "预览一下怎么到{t}",
        "只看去{t}的走法，别走",
        "别动，先算算到{t}要走几格",
    ),
    "cancel": (
        "别管{q}了",
        "取消，{q}这件事算了",
        "不用回答{q}",
        "先不要说{q}",
        "{q}，算了",
        "甭管{q}",
        "不必告诉我{q}",
    ),
    "conditional": (
        "如果我问你{q}呢",
        "要是有机会就{q}",
        "等我说好再回答{q}",
        "晚点再看{q}",
        "下次再问{q}",
        "假如有人想知道{q}",
    ),
    "quote": (
        "别人问过我{q}",
        "复述一下「{q}」",
        "举例来说，{q}",
        "刚才他说{q}",
        "有人问{q}",
        "这句怎么翻译，{q}",
    ),
    "combined": (
        "{q}，接着去{u}",
        "从这里去{t}和{u}怎么走",
        "去{t}还是去{u}怎么选",
        "先到{t}再去{u}的路线",
        "同时画到{t}和{u}的路径",
        "分别显示去{t}、{u}的路线",
        "{q}，顺便搜索一下",
        "{q}，然后帮我走过去",
    ),
    "execute": (
        "带我去{t}",
        "走到{t}",
        "移动到{t}",
        "去{t}",
        "自动寻路到{t}",
        "沿最短路线走到{t}",
        "帮我走去{t}",
        "按路线跑到{t}",
        "能走到{t}去吗",
        "直接去{t}",
    ),
    "location": (
        "找到{t}",
        "{t}在哪里",
        "哪儿有{t}",
        "有{t}吗",
        "在图上标出{t}",
        "高亮{t}",
        "标记{t}的位置",
        "帮我找一下{t}",
        "我想知道{t}的坐标",
    ),
    "inspect": (
        "看一下{t}",
        "看看{t}有什么",
        "检查{t}的东西",
        "这格是{t}吗",
        "{t}是什么意思",
        "{t}那格画的是什么",
        "辨认{t}",
        "看清楚{t}是什么",
    ),
    "advice": (
        "怎么用自动寻路去{t}",
        "去{t}的路线安全吗",
        "走到{t}有危险吗",
        "为什么要走到{t}",
        "要不要去{t}",
        "怎么操作才能去{t}",
        "去{t}的攻略",
        "按哪个键看去{t}的路线",
        "走到{t}有什么好处",
    ),
}
DEV = {
    "how": (
        "去往{t}要咋走",
        "从我这到{t}应当怎么走",
        "怎么才能抵达{t}",
        "如何过去{t}那儿",
        "我得怎么走才到{t}",
    ),
    "path": (
        "求一个到{t}的走法",
        "给条通向{t}的路线",
        "帮我算条去{t}的路",
        "哪条线路能到{t}",
        "我想瞧瞧通到{t}的路径",
    ),
    "guide": (
        "到{t}往哪边走",
        "去{t}要走哪些格子",
        "请给去{t}指个路",
        "我离{t}还有几步路",
        "去{t}要朝什么方向走",
    ),
    "preview": (
        "光看看怎么走去{t}",
        "我不移动，只想知道怎么到{t}",
        "先看前往{t}的路线图",
        "去{t}的路能预览吗",
        "我原地不动，给我画条路到{t}",
    ),
    "cancel": (
        "不需要知道{q}",
        "我没让你回答{q}",
        "{q}，撤回",
        "别回答{q}",
        "{q}，取消吧",
    ),
    "conditional": (
        "倘若有时间就{q}",
        "过会再告诉我{q}",
        "等到明天再说{q}",
        "稍后再问你{q}",
        "万一我想问{q}",
    ),
    "quote": (
        "她说过{q}",
        "例子是{q}",
        "请转述{q}",
        "他的原话是“{q}”",
        "听说有人想问{q}",
    ),
    "combined": (
        "{q}并走过去",
        "给我到{t}以及{u}的走法",
        "从这去{t}再到{u}该怎么走",
        "{q}，还要去{u}",
        "去{t}或者{u}的路线",
    ),
    "execute": (
        "直接把我带到{t}",
        "照着规划的路线去{t}",
        "自动走过去{t}那边",
        "赶到{t}",
        "替我走到{t}",
        "能帮我按路径去{t}吗",
    ),
    "location": (
        "在哪能找到{t}",
        "能标一下{t}吗",
        "告诉我{t}的方位",
        "画面上有没有{t}",
        "{t}在什么地方",
    ),
    "inspect": (
        "解释{t}这个符号",
        "看清{t}那一格",
        "我想瞅瞅{t}",
        "{t}上有啥东西",
        "{t}这格代表什么",
    ),
    "advice": (
        "如何开启去{t}的自动寻路",
        "我值得绕路去{t}吗",
        "去{t}的推荐策略",
        "教教我去{t}用什么快捷键",
        "去{t}的路有风险吗",
    ),
}
GROUPS = tuple(TRAIN)


def example(rng, group, dev):
    templates = DEV if dev else TRAIN
    target, other = rng.sample(TARGETS, 2)
    fields = {"t": rng.choice(target), "u": rng.choice(other)}
    frame = rng.choice(templates[group])
    if "{q}" in frame:
        fields["q"] = rng.choice(templates[rng.choice(POSITIVE)]).format(**fields)
    return rng.choice(INTRO) + frame.format(**fields) + rng.choice(ENDING)


def generate():
    rng, seen = random.Random(SEED), set()
    datasets = []
    for dev, count in ((False, 300), (True, 60)):
        rows = []
        for group in GROUPS:
            label = int(group in POSITIVE)
            goal = count * (1 + label)
            for _ in range(50 * goal):
                text = example(rng, group, dev)
                canonical = key(text)
                if canonical in seen:
                    continue
                seen.add(canonical)
                rows.append({"text": text, "label": label, "group": group})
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
        grid[cut] = {"hits": hits, "wrong": wrong, "benefit": hits - 10 * wrong}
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
                {
                    "epoch": epoch,
                    "threshold": threshold,
                    "grid": grid,
                    "errors": failures,
                },
                deepcopy(layer.state_dict()),
            )
    return best[1:]


def train(out=OUT):
    start = perf_counter()
    torch.set_num_threads(2)
    out.mkdir(exist_ok=True, parents=True)
    train_rows, dev_rows = generate()
    for split, rows in (("train", train_rows), ("dev", dev_rows)):
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        )
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    x, y, _ = encode(encoder, train_rows)
    xd, yd, dev = encode(encoder, dev_rows)
    width = encoder.bottom.config.hidden_size
    baseline, _ = fit(width, x, y, xd, yd, dev, use_cues=False)
    selected, state = fit(width, x, y, xd, yd, dev, use_cues=True)
    path = out / WEIGHTS.name
    save_file(
        state, path, metadata=dict(metadata(), threshold=str(selected["threshold"]))
    )
    report = {
        "seed": SEED,
        "train": len(y),
        "dev": len(yd),
        "seconds": round(perf_counter() - start, 3),
        "parameters": sum(t.numel() for t in state.values()),
        "bytes": path.stat().st_size,
        "pooled_only": baseline,
        "with_cues": selected,
        "sha256": {
            name: digest(out / name) for name in ("train.jsonl", "dev.jsonl", path.name)
        },
    }
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


def benchmark(out=OUT):
    """Recheck single-sentence dev scores with the saved head, excluding initialization."""
    torch.set_num_threads(1)
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    predict = load(encoder, out / WEIGHTS.name)
    rows = [json.loads(row) for row in (out / "dev.jsonl").read_text().splitlines()]
    for row in rows[:20]:
        predict(row["text"])
    times = []
    tp = fp = 0
    for row in rows:
        start = perf_counter()
        score = predict(row["text"])
        times.append((perf_counter() - start) * 1000)
        if score >= predict.threshold:
            tp += row["label"]
            fp += 1 - row["label"]
    report = {
        "cpu_threads": 1,
        "n": len(rows),
        "warm_up": 20,
        "median_ms": median(times),
        "p95_ms": sorted(times)[ceil(0.95 * len(rows)) - 1],
        "tp": tp,
        "fp": fp,
    }
    (out / "latency.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--latency",
        action="store_true",
        help="Benchmark existing weights without training",
    )
    args = parser.parse_args()
    if args.latency:
        benchmark(args.out)
    else:
        train(args.out)
