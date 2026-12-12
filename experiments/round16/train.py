"""Compare named pickup classifiers on held-out subjects and request patterns."""

import argparse
import json
import random
from collections import Counter
from math import ceil
from statistics import median
from time import perf_counter

import torch
from safetensors.torch import save_file
from torch import nn

from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round15.train import COST, CharacterModel, fit
from experiments.round16.head import (
    LIGHT,
    OUT,
    SCALE,
    VERSION,
    WEIGHTS,
    embed,
    load,
    load_light,
    metadata,
    ngrams,
)

# R15's shared optimizer fixes minibatch order and compares 20 epochs on
# TP - 25*FP. This seed governs the R16 corpus and linear initialization.
SEED = 16021
POSITIVE = ("pick", "take", "collect", "pack")
TRAIN_ITEMS = (
    ("个", "苹果"),
    ("根", "香蕉"),
    ("个", "橙子"),
    ("根", "胡萝卜"),
    ("块", "石头"),
    ("颗", "红宝石"),
    ("枚", "金币"),
    ("瓶", "绿色药水"),
    ("张", "卷轴"),
    ("本", "旧书"),
    ("双", "靴子"),
    ("条", "毛巾"),
    ("件", "衬衫"),
    ("枚", "银戒指"),
    ("把", "钥匙"),
    ("个", "罐头"),
    ("张", "魔法地图卷轴"),
    ("个", "鸡蛋"),
    ("顶", "帽子"),
    ("颗", "糖果"),
)
DEV_ITEMS = (
    ("块", "幸运饼干"),
    ("个", "梨"),
    ("片", "薄饼"),
    ("颗", "钻石"),
    ("条", "项链"),
    ("双", "手套"),
    ("件", "斗篷"),
    ("根", "蜡烛"),
)
NUMBERS = "一 两 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十".split()
PREFIX = (
    "",
    "",
    "",
    "",
    "现在",
    "请",
    "给我",
    "帮我",
    "先",
    "替我",
    "请帮我",
    "麻烦你",
)
SUFFIX = ("", "", "", "", "吧", "。", "啊", "就行", "就好", "！")
HERE = ("地上", "脚下", "脚边", "地板上", "脚底下", "这格", "地面上")
BAG = ("背包", "我的背包", "背包里", "包里", "行囊", "物品栏", "口袋里")
TRAIN = {
    "pick": (
        "捡起{x}",
        "拾取{x}",
        "捡{x}",
        "拾起{x}",
        "只捡{x}",
        "捡走{x}",
        "把{x}捡起来",
        "把{x}拾起来",
        "把{x}捡了",
        "只要把{x}捡起",
        "捡起{p}的{x}",
        "把{p}的{x}拾取",
        "{p}的{x}捡走",
        "{x}捡起来",
        "就捡{p}的{x}",
        "捡一下{p}的{x}",
        "把{x}从{p}捡起来",
        "从{p}捡起{x}",
        "捡回{x}",
        "{x}捡了",
    ),
    "take": (
        "拿走{p}的{x}",
        "把{p}的{x}拿走",
        "从{p}拿起{x}",
        "从{p}拿走{x}",
        "把{p}的{x}拿上",
        "拿起{p}的{x}",
        "{p}的{x}拿走",
        "带走{p}的{x}",
        "把{p}的{x}带上",
        "只带走{p}的{x}",
        "把{p}的{x}捎上",
        "{p}的{x}拿起来",
        "就拿{p}的{x}",
        "把{x}从{p}拿起来",
        "将{p}的{x}带走",
    ),
    "collect": (
        "收下{x}",
        "收起{p}的{x}",
        "{p}的{x}收下",
        "把{p}的{x}收起来",
        "收走{p}的{x}",
        "把{x}收下",
        "{p}的{x}我要了",
        "我收下{p}的{x}",
        "收了{p}的{x}",
        "只收下{p}的{x}",
        "把{p}的{x}收了",
        "将{p}的{x}收好",
        "把{p}的{x}收走",
        "把{x}从{p}收起来",
        "收下{p}的{x}",
    ),
    "pack": (
        "把{p}的{x}装进{b}",
        "将{p}的{x}收进{b}",
        "把{p}的{x}放到{b}",
        "把{p}的{x}捡进{b}",
        "{p}的{x}装进{b}",
        "把{p}的{x}塞进{b}",
        "把{x}从{p}捡回{b}",
        "把{x}从{p}拿到{b}",
        "把{p}的{x}放进{b}",
        "把{x}捡进{b}",
        "{p}的{x}收进{b}",
        "将{p}的{x}装入{b}",
        "把{p}的{x}拿回{b}",
        "把{x}捡起来放进{b}",
    ),
    "question": (
        "怎么{q}",
        "{q}吗",
        "{q}会怎样",
        "有必要{q}吗",
        "为什么要{q}",
        "能不能{q}",
        "我该{q}吗",
        "{q}？",
        "是否应该{q}",
    ),
    "cancel": (
        "别{q}",
        "不想{q}",
        "不用{q}",
        "不要{q}",
        "不许{q}",
        "不必{q}",
        "取消{q}",
        "没有让你{q}",
        "{q}，算了",
        "禁止{q}",
        "{q}先等下",
    ),
    "future": (
        "安全的话就{q}",
        "等我说好再{q}",
        "如果不超重就{q}",
        "能装下才{q}",
        "以后再{q}",
        "下次再{q}",
        "假如有空位就{q}",
        "要是没怪物就{q}",
        "万一缺钱就{q}",
        "稍后再{q}",
        "晚点{q}",
    ),
    "inspect": (
        "看看{p}的{x}",
        "告诉我怎样{q}",
        "预览{q}",
        "只看{p}的{x}",
        "只看一下{p}有没有{x}",
        "列出{p}可捡的{x}",
        "检查一下{p}的{x}",
        "演示{q}",
        "我想知道怎么{q}",
        "看一眼刚捡的{x}",
    ),
    "compound": (
        "先开门再{q}",
        "{q}，顺便搜索",
        "{q}以后打开背包",
        "{q}然后存档",
        "{q}并使用",
        "{q}，同时等一回合",
        "先往左再{q}",
        "{q}接着往前走",
        "{q}还是放下{y}",
        "等一回合再{q}",
    ),
    "many": (
        "捡起{x}和{y}",
        "把{p}的{x}跟{y}一起拿走",
        "收下{x}、{y}",
        "捡{x}或者{y}",
        "{p}的{x}和{y}都装进{b}",
        "拾取{x}还是{y}",
        "把{x}连同{y}捡起来",
        "{q}，也带上{y}",
        "只拿{n}和{y}",
    ),
    "reported": (
        "听说要{q}",
        "队友让我{q}",
        "我刚才说{q}",
        "我没说过{q}",
        "复述一下“{q}”",
        "翻译这句话「{q}」",
        "别人说{q}",
        "{x}已经捡过了",
        "刚刚把{p}的{x}捡起来了",
        "举个例子，{q}",
    ),
    "inventory": (
        "拿起背包里的{x}",
        "收起手上的{x}",
        "放下刚捡的{x}",
        "把身上的{x}扔到{p}",
        "把刚捡起来的{x}放进箱子",
        "从背包里取出{x}",
        "拿出刚才捡的{x}",
        "把{x}放回{p}",
        "从箱子里拿走{x}",
        "把背包里的{x}放在{p}",
        "把{p}的{x}扔掉",
        "放下{x}",
    ),
    "location": (
        "捡起左边的{x}",
        "去右边捡{x}",
        "去找{n}",
        "标出能捡的{n}",
        "带我去捡{x}",
        "找找哪里有{x}",
        "朝北去拿{n}",
        "去隔壁收下{x}",
        "{n}在地上哪里",
        "到能捡{x}的地方怎么走",
        "远看{n}",
    ),
    "unclear": (
        "捡起{p}的东西",
        "随便捡点{n}",
        "拾取{p}的物品",
        "把它拿起来",
        "收下那件东西",
        "把{p}的东西装进{b}",
        "捡起几个{n}",
        "捡一半{n}",
        "拿走{p}的全部东西",
        "捡起剩下的{n}",
        "捡第一个{n}",
        "先捡{n}，改成{y}",
    ),
    "other": (
        "鉴定{p}的{n}",
        "卖掉刚捡的{n}",
        "买下{p}的{n}",
        "用一下{x}",
        "看看背包",
        "打开包裹",
        "站在{p}",
        "读刚捡的卷轴",
        "向左走",
        "把{x}递给店主",
        "等三回合",
        "打开{p}的箱子",
    ),
    "fragments": (
        "{p}的{x}",
        "我有{x}",
        "{x}在{p}",
        "{p}有{x}",
        "{x}",
        "刚捡的{x}",
        "还能装下{x}",
        "打算以后捡{x}",
        "想捡的{n}",
        "{p}的{x}很重",
        "捡过的{n}",
    ),
}
DEV = {
    "pick": (
        "拾起{p}的{x}",
        "把{x}给我捡上来",
        "拣起{x}",
        "只拾取{x}",
        "在{p}捡{x}",
        "{p}的{x}给我捡起来",
        "从{p}把{x}捡走",
    ),
    "take": (
        "{p}的{x}带走",
        "从{p}把{x}拿上",
        "将{p}的{x}拿起来",
        "捎走{p}的{x}",
        "把{p}的{x}拿回来",
        "直接带上{p}的{x}",
    ),
    "collect": (
        "{p}的{x}收起来",
        "把{p}的{x}收下",
        "收拢{p}的{x}",
        "{x}我收下了",
        "收下{p}放着的{x}",
        "就收{p}的{x}",
    ),
    "pack": (
        "{p}的{x}放进{b}",
        "把{p}的{x}收到{b}",
        "将{p}的{x}纳入{b}",
        "从{p}捡{x}放到{b}",
        "把{p}的{x}拿进{b}",
        "捡{x}到{b}",
    ),
    "question": ("{q}好不好", "可否{q}", "请问如何{q}", "{q}会不会超重", "我能{q}么"),
    "cancel": ("先别{q}了", "撤销{q}", "不准{q}", "甭{q}了", "{q}，不对，取消"),
    "future": (
        "倘若能带就{q}",
        "等到明天再{q}",
        "过会儿再{q}",
        "除非安全才{q}",
        "待会{q}",
    ),
    "inspect": (
        "只想看看如何{q}",
        "说明一下{q}",
        "检查能捡的{n}",
        "显示{p}放的{x}",
        "看下{p}的{n}",
    ),
    "compound": (
        "{q}，还要关门",
        "先看背包然后{q}",
        "{q}之后再休息",
        "{q}顺便存个档",
        "先搜索一遍再{q}",
    ),
    "many": (
        "收起{p}的{x}以及{y}",
        "把{p}的{x}还有{y}都带走",
        "拿走{x}和{y}",
        "{q}，再捡{y}",
        "拾起{x}或{y}",
    ),
    "reported": (
        "他让我{q}",
        "原话是“{q}”",
        "有人建议{q}",
        "我已经捡完{x}了",
        "刚捡走的{x}",
    ),
    "inventory": (
        "取出背包中的{x}",
        "从包里拿出刚捡到的{x}",
        "把{x}丢到{p}",
        "将手上的{x}收进{b}",
        "把{p}的{x}塞进箱子",
    ),
    "location": (
        "看看远处的{x}",
        "去左边拿{x}",
        "靠近{n}再捡",
        "到那边去捡{x}",
        "右边的{x}捡起来",
    ),
    "unclear": (
        "把{p}的物件拿走",
        "把它捡起来",
        "拿走一点{n}",
        "随意捡一件{n}",
        "捡个{n}，不对，换成{y}",
    ),
    "other": (
        "丢掉刚捡到的{x}",
        "打开背包看看{x}",
        "把{p}的{x}交给宠物",
        "使用刚捡来的{n}",
        "出售捡来的{x}",
    ),
    "fragments": (
        "{p}放着{x}",
        "{p}有能捡的{n}",
        "捡起来的{x}",
        "原来有{x}",
        "{n}还在{p}",
    ),
}


def generate():
    rng, seen = random.Random(SEED), set()
    splits = []
    for frames, objects, size in ((TRAIN, TRAIN_ITEMS, 240), (DEV, DEV_ITEMS, 60)):
        rows = []
        for group, templates in frames.items():
            label = int(group in POSITIVE)
            missing = size * (3 if label else 1)
            for _ in range(missing * 100):
                (unit, noun), (_, other) = rng.sample(objects, 2)
                number = rng.choice((str(rng.randint(1, 20)), rng.choice(NUMBERS)))
                target = rng.choice(
                    (
                        noun,
                        noun,
                        noun,
                        "那" + unit + noun,
                        "这" + unit + noun,
                        number + unit + noun,
                        number + unit + noun,
                    )
                )
                fields = dict(
                    x=target, n=noun, y=other, p=rng.choice(HERE), b=rng.choice(BAG)
                )
                template = rng.choice(templates)
                if "{q}" in template:
                    fields["q"] = rng.choice(frames[rng.choice(POSITIVE)]).format(
                        **fields
                    )
                text = template.format(**fields)
                if group not in ("question", "reported", "fragments"):
                    text = rng.choice(PREFIX) + text + rng.choice(SUFFIX)
                identity = key(text)
                if identity in seen:
                    continue
                seen.add(identity)
                rows.append(dict(text=text, label=label, group=group))
                missing -= 1
                if not missing:
                    break
            if missing:
                raise ValueError(f"Not enough examples in {group}")
        rng.shuffle(rows)
        splits.append(rows)
    return splits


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
                for _ in range(SCALE - 1)
            )
            indices.append(torch.tensor(ids, dtype=torch.long))
        return nn.utils.rnn.pad_sequence(indices, batch_first=True)

    x = build(sample)
    xd = build(ngrams(r["text"], use_cues) for r in dev)
    return alphabet, x, xd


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
            g: float(state["weights"][idx]) * (SCALE if g.startswith("cue:") else 1)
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


def train(out=OUT):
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
    parser.add_argument(
        "--latency",
        action="store_true",
        help="Benchmark saved classifiers without training",
    )
    args = parser.parse_args()
    if args.latency:
        benchmark(OUT)
    else:
        train(OUT)
