"""Train local character and frozen MiniLM scorers for a single route step."""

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
from torch import nn
from torch.nn import functional as F

from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round15.head import (
    LIGHT,
    OUT,
    VERSION,
    WEIGHTS,
    embed,
    load,
    load_light,
    metadata,
    ngrams,
)

SEED = 15031
CUTS = (
    0.50,
    0.6,
    0.65,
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
COST = 25
POSITIVE = ("first", "path", "resume", "limit")
PATHS = (
    "这条路",
    "刚才的路线",
    "那条线路",
    "刚画的路",
    "预览的路径",
    "图上的路线",
    "这条路径",
    "刚规划的路",
    "预览路线",
    "刚才的走法",
    "你给的路线",
    "这条路线",
    "标出来的路",
)
ONE = ("一步", "一格", "1步", "1格", "一小步", "一个格子")
ORDINAL = ("第一步", "第1步", "第一格", "第1格", "头一步", "第一小步")
DIRECTION = (
    "东",
    "西",
    "南",
    "北",
    "左",
    "右",
    "上",
    "下",
    "东南",
    "西北",
    "东北",
    "西南",
    "右上",
    "左下",
)
MORE = (
    "两步",
    "三格",
    "2格",
    "3步",
    "五步",
    "六格",
    "七步",
    "8步",
    "八格",
    "十一步",
    "好几步",
    "一两步",
)
VERBS = ("走", "迈", "移动", "挪", "前进", "跨")
PREFIX = ("", "", "", "", "请", "帮我", "麻烦你", "现在", "先", "请你", "这回", "给我")
SUFFIX = ("", "", "", "", "吧", "。", "啊", "呀", "就行", "好了")

TRAIN = {
    "first": (
        "走{f}",
        "先迈出{f}",
        "执行{f}",
        "照着{p}走{f}",
        "走出{f}",
        "按{p}迈{f}",
        "先动起来，走{f}",
        "只执行{p}的{f}",
        "先走{p}里的{f}",
        "迈开{f}",
    ),
    "path": (
        "沿着{p}{v}{n}",
        "按{p}{v}{n}",
        "顺着{p}{v}{n}",
        "跟着{p}走{n}",
        "按照{p}移动{n}",
        "照{p}迈出{n}",
        "按预览走{n}",
        "沿{p}朝前挪{n}",
        "循着{p}前进{n}",
        "照导航走{n}",
    ),
    "resume": (
        "接着{v}{n}",
        "继续{v}{n}",
        "往下接着走{n}",
        "跟着{p}继续{v}{n}",
        "往下继续挪{n}",
        "继续沿{p}走{n}",
        "按{p}走下一步",
        "照着{p}执行下一步",
        "沿原路再走{n}",
        "接着按刚才的路挪{n}",
    ),
    "limit": (
        "按{p}只走{n}",
        "照着{p}走{n}就停",
        "沿{p}先{v}{n}",
        "顺着{p}仅{v}{n}",
        "按{p}走{n}就好",
        "继续走{n}就停下",
        "接着只挪{n}",
        "只走{p}的第一格",
        "沿{p}走{n}为止",
        "照{p}只执行第一步",
    ),
    "direction": (
        "往{d}{v}{n}",
        "向{d}走{n}",
        "朝{d}挪{n}",
        "沿{p}往{d}走{n}",
        "继续朝{d}迈{n}",
        "先向{d}{v}{n}",
        "接着往{d}走{n}",
        "往{d}走第一步",
    ),
    "ambiguous": (
        "{v}{n}",
        "先{v}{n}",
        "只走{n}",
        "走{n}就停",
        "往前{v}{n}",
        "向前走{n}",
        "迈出{n}",
        "就动{n}",
        "直接{v}{n}",
        "试着{v}{n}",
    ),
    "incomplete": (
        "继续",
        "沿着{p}走",
        "接着走",
        "按{p}移动",
        "跟着{p}前进",
        "{p}的{f}",
        "{f}",
        "往下继续",
        "执行{p}",
        "照导航走",
        "沿{p}走一点",
    ),
    "multiple": (
        "按{p}{v}{m}",
        "接着{v}{m}",
        "继续{v}{m}",
        "先走第一步再走一步",
        "照着{p}走{m}就停",
        "从第一步开始走{m}",
        "沿着{p}走一步再走一格",
        "按{p}走一步，重复三次",
        "执行第二步",
        "沿{p}走几步",
    ),
    "entire": (
        "自动走完{p}",
        "从第一步开始沿{p}走到底",
        "照{p}一步一步走到终点",
        "继续把{p}走完",
        "按{p}一直走",
        "按{p}走到目的地",
        "帮我代走全程",
        "接着自动走完剩下的路",
        "走第一步后别停，跑完全程",
    ),
    "question": (
        "{q}吗",
        "能不能{q}",
        "怎么{q}",
        "可以{q}吗",
        "为什么要{q}",
        "{q}会怎样",
        "{q}安全吗",
        "该不该{q}",
        "{q}？",
        "{p}的{f}往哪走",
    ),
    "preview": (
        "只看看{p}的{f}",
        "标出{p}的{f}",
        "看一下{f}",
        "预览一下{p}",
        "高亮{p}的第一格",
        "告诉我{p}的{f}",
        "显示{p}下一步",
        "只演示怎么{q}",
        "模拟{q}",
    ),
    "cancel": (
        "别{q}",
        "不要{q}",
        "不用{q}了",
        "取消{q}",
        "{q}，算了",
        "先不{q}",
        "我没让你{q}",
        "禁止{q}",
        "不必{q}",
    ),
    "condition": (
        "等我说好再{q}",
        "如果安全就{q}",
        "要是没怪物再{q}",
        "稍后再{q}",
        "下次再{q}",
        "假如能回头就{q}",
        "晚点{q}",
        "以后再{q}",
    ),
    "mixed": (
        "{q}，然后捡东西",
        "打开门再{q}",
        "{q}并搜索",
        "{q}，接着打开背包",
        "{q}还是等一回合",
        "{q}，同时喝药水",
        "先休息，再{q}",
        "{q}再往{d}走",
        "{q}，之后关门",
    ),
    "reported": (
        "有人说{q}",
        "他让我{q}",
        "刚才她说{q}",
        "重复这句话「{q}」",
        "听说可以{q}",
        "举例来说，{q}",
        "复述一下{q}",
        "帮我翻译“{q}”",
    ),
    "unclear": (
        "按{p}走一下",
        "沿{p}挪一点",
        "顺着{p}走一段",
        "接着走一会儿",
        "照着{p}走半步",
        "按{p}走一步或两步",
        "继续动一下",
        "沿着{p}走一步半",
        "按{p}走多远都行",
        "走{f}，不对，走三步",
    ),
}

DEV = {
    "first": (
        "先走出{f}",
        "把{f}走了",
        "就先执行{f}",
        "把{p}开头那一步迈出去",
        "走{p}的{f}",
        "现在踏出{f}",
        "按刚才的预览迈出{f}",
    ),
    "path": (
        "照着{p}{v}{n}",
        "按刚才的指引走{n}",
        "就顺{p}挪动{n}",
        "沿这条规划好的路{v}{n}",
        "跟随{p}走上{n}",
        "按图前进{n}",
        "依照{p}往前走{n}",
    ),
    "resume": (
        "接着往下走{n}",
        "继续顺{p}{v}{n}",
        "接着迈出{n}",
        "沿{p}接着走{n}",
        "继续走出{n}",
        "接着照{p}前进{n}",
        "按照{p}踏出下一步",
    ),
    "limit": (
        "沿着{p}就走{n}",
        "仅按{p}{v}{n}",
        "跟着{p}走{n}就停下来",
        "接着走{n}就停",
        "继续只走{n}",
        "沿{p}限走{n}",
        "就迈{p}的{f}",
    ),
    "direction": (
        "接着向{d}{v}{n}",
        "继续往{d}{v}{n}",
        "朝{d}踏出{f}",
        "照{p}向{d}挪{n}",
        "走{n}，方向是{d}",
    ),
    "ambiguous": (
        "我想{v}{n}",
        "给我迈出{n}",
        "动身走{n}",
        "先往前走{n}",
        "只挪动{n}就好",
    ),
    "incomplete": (
        "照这条路接着走",
        "按{p}继续",
        "顺着{p}往前移动",
        "{p}上的{f}",
        "下一步",
        "照刚刚画的路出发",
    ),
    "multiple": (
        "沿{p}继续走{m}",
        "执行{p}前{m}",
        "再接着挪{m}",
        "按{p}走一步再来一次",
        "照着{p}走完第二格",
        "先走{f}，然后再走一格",
    ),
    "entire": (
        "跟着{p}一步一步走完",
        "把{p}全走掉",
        "沿{p}从第一步一直走下去",
        "自动执行整条路线",
        "按{p}直接跑到终点",
        "走完{f}就自动把余下的路也走了",
    ),
    "question": (
        "是否要{q}",
        "请问{q}可以吗",
        "如何才能{q}",
        "{q}会不会出事",
        "{q}好不好",
        "{q}是什么意思",
    ),
    "preview": (
        "把{p}的{f}画出来",
        "给我看看怎么{q}",
        "只想知道{p}的{f}",
        "查看这次导航的下一步",
        "提前展示一下{f}",
        "说明一下{q}",
    ),
    "cancel": ("先别{q}了", "撤销{q}", "{q}，取消吧", "甭{q}了", "不想{q}", "不许{q}"),
    "condition": (
        "万一没问题就{q}",
        "等到下回合再{q}",
        "倘若附近没人就{q}",
        "过会儿再{q}",
        "待会才{q}",
    ),
    "mixed": (
        "先开门，接着{q}",
        "{q}，顺便存档",
        "{q}之后再搜索",
        "{q}，还要捡起金币",
        "{q}或者继续休息",
    ),
    "reported": (
        "别人让我{q}",
        "原话是“{q}”",
        "请转述{q}",
        "下面是个例子，{q}",
        "他刚才说要{q}",
    ),
    "unclear": (
        "照{p}先走一小段",
        "继续挪几格",
        "按{p}前进一会",
        "沿{p}走个一两步",
        "跟着{p}动一下",
        "跟着{p}先走一步，改成两步吧",
    ),
}


def generate():
    rng, seen = random.Random(SEED), set()
    splits = []
    for frames, count in ((TRAIN, 240), (DEV, 60)):
        rows = []
        for group, templates in frames.items():
            label = int(group in POSITIVE)
            n = count * (3 if label else 1)
            for _ in range(n * 100):
                t = rng.choice(templates)
                fields = {
                    k: rng.choice(values)
                    for k, values in (
                        ("v", VERBS),
                        ("d", DIRECTION),
                        ("p", PATHS),
                        ("n", ONE),
                        ("f", ORDINAL),
                        ("m", MORE),
                    )
                }
                if "{q}" in t:
                    fields["q"] = rng.choice(frames[rng.choice(POSITIVE)]).format(
                        **fields
                    )
                text = rng.choice(PREFIX) + t.format(**fields)
                if group != "question":
                    text += rng.choice(SUFFIX)
                canonical = key(text)
                if canonical in seen:
                    continue
                seen.add(canonical)
                rows.append({"text": text, "label": label, "group": group})
                n -= 1
                if not n:
                    break
            if n:
                raise ValueError(f"Too few examples for {group}")
        rng.shuffle(rows)
        splits.append(rows)
    return splits


def calibrate(scores, labels):
    pos = labels.bool()
    grid = {}
    for cut in CUTS:
        decisions = scores >= cut
        hits = int((decisions & pos).sum())
        wrong = int((decisions & ~pos).sum())
        grid[cut] = {"hits": hits, "wrong": wrong, "benefit": hits - COST * wrong}
    threshold = max(CUTS, key=lambda c: (grid[c]["benefit"], -grid[c]["wrong"], c))
    return threshold, grid


class CharacterModel(nn.Module):
    """Logistic regression on a sequence of active binary features. Zero pads rows."""

    def __init__(self, size):
        super().__init__()
        self.weights = nn.Parameter(torch.zeros(size + 1))
        self.bias = nn.Parameter(torch.zeros(1))

    def forward(self, x):
        return self.bias + (self.weights[x] * (x != 0)).sum(dim=1)


def character_features(train, dev, use_cues):
    sample = [ngrams(r["text"], use_cues) for r in train]
    counts = Counter(g for grams in sample for g in grams)
    alphabet = {
        g: i + 1 for i, g in enumerate(sorted(g for g, n in counts.items() if n >= 3))
    }

    def build(rows):
        indices = []
        for grams in rows:
            ids = [alphabet[g] for g in grams if g in alphabet]
            # Repetition here is a fixed feature scale, folded into the exported weights.
            ids.extend(
                alphabet[g]
                for g in grams
                if g.startswith("cue:") and g in alphabet
                for _ in range(5)
            )
            indices.append(torch.tensor(ids, dtype=torch.long))
        return nn.utils.rnn.pad_sequence(indices, batch_first=True)

    x = build(sample)
    xd = build(ngrams(r["text"], use_cues) for r in dev)
    return alphabet, x, xd


def fit(model, x, y, xd, yd, dev, lr):
    torch.manual_seed(SEED)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
    best = None
    for epoch in range(1, 21):
        model.train()
        for idx in torch.randperm(len(y)).split(64):
            optimizer.zero_grad(set_to_none=True)
            logits = model(x[idx]).flatten()
            loss = F.binary_cross_entropy_with_logits(logits, y[idx])
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            scores = model.eval()(xd).flatten().sigmoid()
        threshold, grid = calibrate(scores, yd)
        metric = grid[threshold]
        rank = (metric["benefit"], -metric["wrong"], threshold, -epoch)
        if best is None or rank > best[0]:
            failures = Counter(
                r["group"]
                for r, score in zip(dev, scores.tolist())
                if (score >= threshold) != bool(r["label"])
            )
            summary = {
                "epoch": epoch,
                "threshold": threshold,
                **metric,
                "grid": grid,
                "errors": failures,
            }
            best = (rank, summary, deepcopy(model.state_dict()))
    return best[1:]


def train_light(out, train, dev, y, yd, use_cues):
    start = perf_counter()
    alphabet, x, xd = character_features(train, dev, use_cues)
    summary, state = fit(CharacterModel(len(alphabet)), x, y, xd, yd, dev, 0.015)
    doc = {
        "version": VERSION,
        "threshold": summary["threshold"],
        "bias": float(state["bias"][0]),
        "use_cues": use_cues,
        "weights": {
            g: float(state["weights"][idx]) * (6 if g.startswith("cue:") else 1)
            for g, idx in alphabet.items()
        },
    }
    path = out / ("char_cues.json" if use_cues else "char.json")
    path.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    summary.update(
        file=path.name,
        parameters=len(alphabet) + 1,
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


def train_mini(out, train, dev, y, yd):
    start = perf_counter()
    encoder = load_model(LEGACY, BASE).requires_grad_(False).eval()
    x, xd = encode(encoder, train), encode(encoder, dev)
    torch.manual_seed(SEED)
    layer = nn.Linear(x.shape[1], 1)
    summary, state = fit(layer, x, y, xd, yd, dev, 0.003)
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


def train(out):
    torch.set_num_threads(2)
    out.mkdir(exist_ok=True, parents=True)
    train_rows, dev = generate()
    for split, rows in (("train", train_rows), ("dev", dev)):
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
            encoding="utf-8",
        )
    y, yd = (
        torch.tensor([r["label"] for r in rows], dtype=torch.float32)
        for rows in (train_rows, dev)
    )
    models = {}
    for name, features in (("char", False), ("char_cues", True)):
        models[name] = train_light(out, train_rows, dev, y, yd, features)
    light = max(models, key=lambda k: (models[k]["benefit"], -models[k]["wrong"]))
    (out / LIGHT.name).write_bytes((out / models[light]["file"]).read_bytes())
    models["minilm"] = train_mini(out, train_rows, dev, y, yd)
    winner = max(models, key=lambda k: (models[k]["benefit"], -models[k]["wrong"]))
    report = {
        "seed": SEED,
        "cost": COST,
        "train": len(y),
        "dev": len(yd),
        "light": light,
        "default": winner,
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
    print("light", light, "default", winner)


def benchmark(out):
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
        hits = wrong = 0
        for row in dev:
            start = perf_counter()
            score = predict(row["text"])
            times.append((perf_counter() - start) * 1000)
            if score >= predict.threshold:
                hits += row["label"]
                wrong += 1 - row["label"]
        if (hits, wrong) != (model["hits"], model["wrong"]):
            raise RuntimeError(f"{name} export drift on dev")
        report["models"][name] = {
            "hits": hits,
            "wrong": wrong,
            "median_ms": median(times),
            "p95_ms": sorted(times)[ceil(0.95 * len(times)) - 1],
        }
    (out / "latency.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--latency",
        action="store_true",
        help="Benchmark saved classifiers without training",
    )
    args = parser.parse_args()
    if args.latency:
        benchmark(args.out)
    else:
        train(args.out)
