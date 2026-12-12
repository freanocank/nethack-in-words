"""Offline comparison of five-way pickup edit classifiers on synthetic speech."""

import argparse
import json
import random
from collections import Counter
from copy import deepcopy
from math import ceil
from statistics import median
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch import nn

from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round15.train import COST, CUTS
from experiments.round17.head import (
    LABELS,
    LIGHT,
    OUT,
    SCALE,
    VERSION,
    WEIGHTS,
    embed,
    load,
    load_light,
    masked,
    metadata,
    ngrams,
)

SEED = 17019
EDIT = LABELS[1:]
NUMBERS = "七八九789７８９"
UNITS = (
    "",
    "",
    "",
    "",
    "份",
    "份",
    "个",
    "个",
    "件",
    "枚",
    "根",
    "张",
    "瓶",
    "块",
    "颗",
    "条",
    "片",
)
PREFIXES = (
    "",
    "",
    "",
    "",
    "",
    "",
    "现在",
    "那就",
    "请",
    "帮我",
    "给我",
    "麻烦",
    "先",
    "这次",
    "那",
)
SUFFIXES = ("", "", "", "", "", "吧", "啊", "好了", "就行", "就好", "！")

# x denotes a count with optional measure word. q denotes an edit clause
# drawn from the four positive families on the same side of the split.
TRAIN = {
    "move": [
        "改成{x}",
        "换成{x}",
        "改为{x}",
        "调到{x}",
        "数量改成{x}",
        "总数换成{x}",
        "只拿{x}",
        "拿{x}",
        "带走{x}",
        "我要{x}",
        "捡{x}",
        "拾取{x}",
        "收下{x}",
        "拿走{x}",
        "就{x}",
        "只要{x}",
        "就要{x}",
        "{x}就够了",
        "{x}就行",
        "总共拿{x}",
        "只带{x}",
        "按{x}算",
        "改拿{x}",
        "换成捡{x}",
        "改成只取{x}",
        "数量定为{x}",
        "只捡{x}",
        "加到{x}",
        "减到{x}",
        "增至{x}",
        "减至{x}",
        "增加到{x}",
        "减少到{x}",
        "一共拿{x}",
        "不对，拿{x}",
        "说错了，改成{x}",
        "等等，换成{x}",
        "改主意了，就{x}",
    ],
    "keep": [
        "留{x}",
        "留下{x}",
        "剩下{x}",
        "剩{x}",
        "留出{x}",
        "只留{x}",
        "只剩{x}",
        "地上留{x}",
        "地面剩{x}",
        "原地留下{x}",
        "脚下留着{x}",
        "留{x}在地上",
        "留下{x}在原地",
        "把{x}留在地上",
        "{x}留在脚下",
        "地上给我留{x}",
        "{x}留着",
        "留{x}别拿",
        "{x}不拿",
        "留{x}不动",
        "留着{x}",
        "留下{x}别捡",
        "拿到剩{x}",
        "捡到还剩{x}",
        "让地上剩{x}",
        "给地上留{x}",
        "{x}留在原地",
    ],
    "more": [
        "多拿{x}",
        "追加{x}",
        "加{x}",
        "加上{x}",
        "再多{x}",
        "加拿{x}",
        "多带{x}",
        "多捡{x}",
        "多要{x}",
        "多取{x}",
        "再拿{x}",
        "再来{x}",
        "再捡{x}",
        "再带上{x}",
        "额外拿{x}",
        "另外捡{x}",
        "再加{x}",
        "增加{x}",
        "再补{x}",
        "往上加{x}",
        "再多拿{x}",
        "还要{x}",
        "捡多{x}",
        "多收{x}",
        "补上{x}",
        "拿多{x}",
        "比原来多拿{x}",
        "在原来基础上加{x}",
        "比刚才多{x}",
        "改成多拿{x}",
    ],
    "less": [
        "少拿{x}",
        "少带{x}",
        "少取{x}",
        "少要{x}",
        "少收{x}",
        "少捡{x}",
        "少拾{x}",
        "减{x}",
        "减掉{x}",
        "减少{x}",
        "去掉{x}",
        "扣掉{x}",
        "扣{x}",
        "再减{x}",
        "再少拿{x}",
        "再少{x}",
        "捡少{x}",
        "拿少{x}",
        "少带走{x}",
        "少捡起{x}",
        "往下减{x}",
        "从里面扣{x}",
        "比原来少拿{x}",
        "比刚才少{x}",
        "改成少拿{x}",
        "在原来基础上减{x}",
        "缩减{x}",
        "数量减少{x}",
        "数量减去{x}",
    ],
    "question": [
        "能不能{q}",
        "{q}吗",
        "{q}行吗",
        "为什么要{q}",
        "我该{q}吗",
        "{q}好不好",
        "如何{q}",
        "{q}会怎么样",
        "{q}呢",
        "{q}可以么",
        "{q}？",
        "是否要{q}",
        "要不要{q}",
    ],
    "negative": [
        "别{q}",
        "先别{q}",
        "不要{q}",
        "不必{q}",
        "不用{q}",
        "没让你{q}",
        "不想{q}",
        "{q}，算了",
        "取消{q}",
        "{q}，不对",
        "{q}，先等等",
        "禁止{q}",
        "不准{q}",
    ],
    "conditional": [
        "如果能装下就{q}",
        "没事的话就{q}",
        "等我确认再{q}",
        "要是安全就{q}",
        "下次再{q}",
        "晚点再{q}",
        "稍后{q}",
        "假如够用就{q}",
        "有空再{q}",
        "除非能放下才{q}",
        "万一不够就{q}",
        "回头再{q}",
    ],
    "reported": [
        "他说{q}",
        "有人要我{q}",
        "我刚才说{q}",
        "听说要{q}",
        "队友让我{q}",
        "原话是“{q}”",
        "当时说的是{q}",
        "复述{q}",
        "她叫我{q}",
        "翻译「{q}」",
        "别人建议{q}",
        "举个例子，{q}",
    ],
    "uncertain": [
        "可能{q}",
        "也许{q}",
        "考虑{q}",
        "{q}左右",
        "大概{q}",
        "我在想要不要{q}",
        "还没决定要不要{q}",
        "差不多{q}",
        "至少{q}",
        "最多{q}",
        "{q}以上",
        "{q}还是算了",
        "{q}或者不动",
        "{q}，没想好",
    ],
    "compound": [
        "{q}然后存档",
        "先开门再{q}",
        "{q}，接着休息",
        "{q}同时搜索",
        "{q}顺便看看背包",
        "先往北再{q}",
        "{q}再喝掉",
        "{q}再丢掉",
        "{q}，也要吃掉",
        "关门后再{q}",
        "{q}，再拿剩下的",
        "{q}再全捡了",
    ],
    "inspect": [
        "看看怎么{q}",
        "解释下{q}",
        "演示{q}",
        "预览{q}",
        "只想知道怎么{q}",
        "检查能不能{q}",
        "告诉我怎样{q}",
        "模拟{q}",
        "看能否{q}",
        "说说{q}的后果",
    ],
    "other": [
        "放下{x}",
        "拿出{x}",
        "扔掉{x}",
        "吃掉{x}",
        "卖掉{x}",
        "交给他{x}",
        "放回地上{x}",
        "往左走{x}",
        "背包里留{x}",
        "从包里多拿{x}",
        "从箱里少拿{x}",
        "喝掉{x}",
        "走{x}步",
        "等{x}回合",
        "搜索{x}次",
        "把{x}放在地上",
        "读{x}",
        "丢掉{x}",
        "从身上拿走{x}",
        "给他留下{x}",
        "去旁边拿{x}",
        "右边留{x}",
    ],
    "description": [
        "{x}",
        "地上有{x}",
        "我有{x}",
        "少了{x}",
        "多了{x}",
        "还剩{x}",
        "只剩下{x}了",
        "已经拿了{x}",
        "刚才捡了{x}",
        "上次留了{x}",
        "刚刚少拿了{x}",
        "原本要拿{x}",
        "包里还有{x}",
        "以前多捡过{x}",
        "说好拿{x}的",
        "地上还剩{x}",
    ],
}
DEV = {
    "move": [
        "换为{x}",
        "捡走{x}",
        "总计{x}",
        "只取{x}",
        "调成{x}",
        "数目改为{x}",
        "改到{x}",
        "就拿{x}",
        "改捡{x}",
        "{x}就好",
        "只收{x}",
        "拿够{x}",
        "总数减到{x}",
        "加至{x}",
        "数量增加到{x}",
        "不对，改为{x}",
        "说错了，我要{x}",
    ],
    "keep": [
        "留着{x}在原地",
        "地面上留下{x}",
        "{x}留在地面",
        "脚边剩{x}",
        "{x}别动",
        "地上只剩{x}",
        "拿到还剩{x}",
        "{x}不捡",
        "留下{x}别拿",
        "让脚下留{x}",
        "捡到剩下{x}",
        "留{x}在这格",
    ],
    "more": [
        "多拿走{x}",
        "另加{x}",
        "加上去{x}",
        "再额外拿{x}",
        "再多捡{x}",
        "多带上{x}",
        "增添{x}",
        "加捡{x}",
        "另取{x}",
        "多收下{x}",
        "比刚才多捡{x}",
        "再补上{x}",
    ],
    "less": [
        "少拿走{x}",
        "减去{x}",
        "除掉{x}",
        "再扣{x}",
        "再少捡{x}",
        "比之前少拿{x}",
        "少收下{x}",
        "数目减{x}",
        "少带上{x}",
        "刨掉{x}",
        "原来的数扣掉{x}",
    ],
    "question": [
        "{q}行不行",
        "可否{q}",
        "{q}会不会超重",
        "请问怎么{q}",
        "真的要{q}吗",
        "{q}能行么",
        "为啥{q}",
        "{q}合适吗",
        "你觉得{q}如何",
    ],
    "negative": [
        "甭{q}",
        "不许{q}",
        "{q}，撤销",
        "不是让你{q}",
        "{q}，先停下",
        "不打算{q}",
        "不需要{q}",
        "{q}，还是别了",
    ],
    "conditional": [
        "倘若没事就{q}",
        "放得下才{q}",
        "下回{q}",
        "等到安全再{q}",
        "明天再{q}",
        "假设足够就{q}",
        "等会儿再{q}",
        "没有危险的话{q}",
    ],
    "reported": [
        "有人说要{q}",
        "他建议{q}",
        "我之前讲过{q}",
        "别人叫我{q}",
        "她想{q}",
        "转述“{q}”",
        "提示写着{q}",
        "引用「{q}」",
    ],
    "uncertain": [
        "或许{q}",
        "起码{q}",
        "{q}上下",
        "最少{q}",
        "{q}以内",
        "看情况{q}",
        "{q}吧，还不确定",
        "{q}还是全拿",
        "我犹豫要不要{q}",
    ],
    "compound": [
        "{q}并且关门",
        "{q}再搜索",
        "先休息然后{q}",
        "{q}顺便吃掉",
        "{q}之后往右",
        "{q}，接着开门",
        "{q}再把其他的带走",
    ],
    "inspect": [
        "示范怎么{q}",
        "让我看看{q}",
        "想知道{q}的结果",
        "说明如何{q}",
        "查看{q}的提示",
        "解释一下为什么要{q}",
    ],
    "other": [
        "丢下{x}",
        "买下{x}",
        "从背包取出{x}",
        "箱里留{x}",
        "给他多拿{x}",
        "到远处拿{x}",
        "向北{x}步",
        "休息{x}回合",
        "放回{x}",
        "扔到地上{x}",
        "从包里少捡{x}",
        "手里留{x}",
        "拿{x}去卖",
    ],
    "description": [
        "脚下还有{x}",
        "之前拿过{x}",
        "刚多拿了{x}",
        "原来只剩{x}",
        "昨天少捡了{x}",
        "已经留了{x}",
        "我手里有{x}",
        "刚捡走{x}",
        "还差{x}",
        "刚才说好留{x}",
    ],
}


def generate():
    rng = random.Random(SEED)
    seen, splits = set(), []
    for frames, size in ((TRAIN, 180), (DEV, 50)):
        rows = []
        for group, templates in frames.items():
            label = group if group in EDIT else "stop"
            missing = size * (3 if group in EDIT else 1)
            for _ in range(100 * missing):
                x = rng.choice(NUMBERS) + rng.choice(UNITS)
                fmt = rng.choice(templates)
                if "{q}" in fmt:
                    fmt = fmt.format(q=rng.choice(frames[rng.choice(EDIT)]))
                text = fmt.format(x=x)
                if group in EDIT or group == "other":
                    text = rng.choice(PREFIXES) + text + rng.choice(SUFFIXES)
                identity = key(masked(text))
                if identity in seen:
                    continue
                seen.add(identity)
                rows.append({"text": text, "label": label, "group": group})
                missing -= 1
                if not missing:
                    break
            if missing:
                raise ValueError(f"Not enough unique rows for {group}")
        rng.shuffle(rows)
        splits.append(rows)
    return splits


def calibrate(prob, predicted, target):
    """An accepted wrong edit costs 25 even when an edit really was requested."""
    correct = predicted == target
    grid = {}
    for cut in CUTS:
        accept = (predicted != 0) & (prob >= cut)
        hits = int((accept & correct).sum())
        wrong = int((accept & ~correct).sum())
        grid[cut] = {
            "hits": hits,
            "wrong": wrong,
            "wrong_direction": int((accept & ~correct & (target != 0)).sum()),
            "benefit": hits - COST * wrong,
        }
    cut = max(CUTS, key=lambda c: (grid[c]["benefit"], -grid[c]["wrong"], c))
    return cut, grid


def fit(model, x, y, xd, yd, lr):
    torch.manual_seed(SEED)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    best = None
    for epoch in range(1, 21):
        model.train()
        for idx in torch.randperm(len(y)).split(64):
            optimizer.zero_grad(set_to_none=True)
            nn.functional.cross_entropy(model(x[idx]), y[idx]).backward()
            optimizer.step()
        with torch.no_grad():
            prob, predicted = model.eval()(xd).double().softmax(1).max(1)
        cut, grid = calibrate(prob, predicted, yd)
        metric = grid[cut]
        rank = (metric["benefit"], -metric["wrong"], cut, -epoch)
        if best is None or rank > best[0]:
            summary = {"epoch": epoch, "threshold": cut, **metric, "grid": grid}
            best = (rank, summary, deepcopy(model.state_dict()))
    return best[1:]


class CharacterModel(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.weights = nn.Parameter(torch.zeros(size + 1, len(LABELS)))
        self.bias = nn.Parameter(torch.zeros(len(LABELS)))

    def forward(self, indices):
        return self.bias + (self.weights[indices] * (indices != 0).unsqueeze(-1)).sum(1)


def train_light(out, rows, dev, y, yd, use_cues):
    start = perf_counter()
    sample = [ngrams(r["text"], use_cues) for r in rows]
    counts = Counter(g for grams in sample for g in grams)
    vocab = {
        g: i + 1 for i, g in enumerate(sorted(g for g, n in counts.items() if n >= 3))
    }

    def scale(g):
        return SCALE if g.startswith("cue:") else 1

    def build(samples):
        indices = [
            torch.tensor(
                [vocab[g] for g in grams if g in vocab for _ in range(scale(g))]
            )
            for grams in samples
        ]
        return nn.utils.rnn.pad_sequence(indices, batch_first=True)

    x = build(sample)
    xd = build(ngrams(r["text"], use_cues) for r in dev)
    summary, state = fit(CharacterModel(len(vocab)), x, y, xd, yd, 0.015)
    doc = {
        "version": VERSION,
        "labels": LABELS,
        "threshold": summary["threshold"],
        "bias": state["bias"].tolist(),
        "use_cues": use_cues,
        "weights": {
            g: (state["weights"][i] * scale(g)).tolist() for g, i in vocab.items()
        },
    }
    path = out / ("char_cues.json" if use_cues else "char.json")
    path.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    summary.update(
        file=path.name,
        parameters=(len(vocab) + 1) * len(LABELS),
        bytes=path.stat().st_size,
        seconds=round(perf_counter() - start, 3),
    )
    return summary


@torch.no_grad()
def encode(encoder, rows):
    ordered = sorted(range(len(rows)), key=lambda i: len(rows[i]["text"]))
    texts = [rows[i]["text"] for i in ordered]
    matrix = torch.cat(
        [embed(encoder, texts[i : i + 32]) for i in range(0, len(texts), 32)]
    )
    return matrix[torch.tensor(ordered).argsort()]


def train_mini(out, rows, dev, y, yd):
    start = perf_counter()
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    x, xd = encode(encoder, rows), encode(encoder, dev)
    torch.manual_seed(SEED)
    summary, state = fit(nn.Linear(x.shape[1], len(LABELS)), x, y, xd, yd, 0.003)
    path = out / WEIGHTS.name
    save_file(
        state, path, metadata={**metadata(), "threshold": str(summary["threshold"])}
    )
    summary.update(
        file=path.name,
        parameters=sum(t.numel() for t in state.values()),
        bytes=path.stat().st_size,
        seconds=round(perf_counter() - start, 3),
    )
    return summary


def train(out=OUT):
    torch.set_num_threads(2)
    out.mkdir(exist_ok=True, parents=True)
    rows, dev = generate()
    for split, data in (("train", rows), ("dev", dev)):
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data),
            encoding="utf-8",
        )
    y, yd = (
        torch.tensor([LABELS.index(r["label"]) for r in data]) for data in (rows, dev)
    )
    models = {}
    for name, features in (("char", False), ("char_cues", True)):
        models[name] = train_light(out, rows, dev, y, yd, features)

    def rank(k):
        return models[k]["benefit"], -models[k]["wrong"]

    light = max(models, key=rank)
    (out / LIGHT.name).write_bytes((out / models[light]["file"]).read_bytes())
    models["minilm"] = train_mini(out, rows, dev, y, yd)
    report = {
        "seed": SEED,
        "cost": COST,
        "train": len(y),
        "dev": len(yd),
        "train_counts": Counter(r["label"] for r in rows),
        "dev_counts": Counter(r["label"] for r in dev),
        "light": light,
        "default": max(models, key=rank),
        "models": models,
        "sha256": {
            name: digest(out / name)
            for name in (
                "train.jsonl",
                "dev.jsonl",
                LIGHT.name,
                *(v["file"] for v in models.values()),
            )
        },
    }
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, model in models.items():
        print(name, {k: v for k, v in model.items() if k != "grid"})
    print("light", light, "default", report["default"])
    print(report["sha256"])


def benchmark(out=OUT):
    torch.set_num_threads(1)
    dev = [json.loads(row) for row in (out / "dev.jsonl").read_text().splitlines()]
    run = json.loads((out / "run.json").read_text())
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    report = {"cpu_threads": 1, "n": len(dev), "warmup": 20, "models": {}}
    for name, model in run["models"].items():
        path = out / model["file"]
        predict = load(encoder, path) if name == "minilm" else load_light(path)
        for row in dev[:20]:
            predict(row["text"])
        times = []
        hits = wrong = direction = 0
        for row in dev:
            start = perf_counter()
            label, score = predict(row["text"])
            times.append((perf_counter() - start) * 1000)
            if label != "stop" and score >= predict.threshold:
                hits += label == row["label"]
                wrong += label != row["label"]
                direction += label != row["label"] and row["label"] != "stop"
        counts = {"hits": hits, "wrong": wrong, "wrong_direction": direction}
        if any(model[k] != v for k, v in counts.items()):
            raise RuntimeError(f"{name} export drift on dev")
        report["models"][name] = {
            **counts,
            "threshold": predict.threshold,
            "median_ms": median(times),
            "p95_ms": sorted(times)[ceil(0.95 * len(times)) - 1],
        }
    (out / "latency.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--latency",
        action="store_true",
        help="Benchmark saved classifiers without training",
    )
    if parser.parse_args().latency:
        benchmark()
    else:
        train()
