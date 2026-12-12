"""Fresh synthetic candidates only. No file containing evaluation prompts is read.

Run .local/encoder/venv/bin/python -B -m experiments.round19.train
Use --latency to recheck exported weights on generated development data.
"""

import argparse
import json
import os
import random
from collections import Counter
from copy import deepcopy
from math import ceil
from statistics import median
from time import perf_counter

os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")

import torch
from safetensors.torch import save_file
from torch import nn

import ground_dialogue as gd
from experiments.encoder.model import BASE, load_model
from experiments.pilot import key
from experiments.round5.data import LEGACY, digest
from experiments.round19 import slots

SEED = 19071
COST = 25
CUTS = (
    0.5,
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
ROLES = slots.ROLES
OUT = slots.OUT

# * is the operative quantity, ~ a prior amount, ^ a pile size. @ inserts
# another instruction from the same split in a negative frame. All numeric
# spans, including incidental 一, get indexed by the real pickup parser.
TRAIN = {
    "move": """
    ~就算了，改成* ~太少，拿* ~多了，带*就好 ~不对，换成*
    从~调到* ~改成只拿* 之前说~，还是* 原本要~，现在只要*
    刚刚的~换为* 刚才说的~改为* 之前选~，现在选* ~不够，直接捡*
    原来是~，总共拿* 把~改到* 不要~，捡* 不拿~了，换*
    本来想拿~，我改主意了要* ~说错了，是* ~不合适，改拿*
    想了想~太多，*就行 ~不拿了，改捡* 不对，不是~，是*
    说的是*，不是~ *就够了，不用~ 拿*吧，~太多了
    给我*，刚才说的~不算 改成*，不要~ 捡*，~说错了
    ~说多了，数量减到* ~不够，加到* 这^里我要* 只捡这^里的*
    地上^，捡走* 脚下有^，带上* 从^里就取* 这堆^只拿*
    *归我，地上总共有^ *就好 单拿* 改一下，拿* 稍微改一下，换*
    地上^，原来说~，现在拿* 只拿*，原本要~，这里有^
    """,
    "keep": """
    ~不拿了，改成留* 不按~拿了，地上留* 我刚说拿~，现在要剩*
    脚下^留* ^里留下* ^里面只剩* ^当中留着* 原地^，捡到剩*
    地上有^，只留* 这里^，拿到还剩* ^只留*，其他都拿
    ^除去*都要 脚下^，*不捡 剩*就行，地上有^ 原地留*，总共有^
    留*在地上，这堆有^ *不拿，脚下有^
    ^里*别动 留*就好，之前说的~不算 *留在这儿，刚说拿~是口误
    刚说的~太多了，保留*在原地 ~不够了，改成脚下剩*
    这^除了*全带走 地上这^给我留* 捡完地上有*，原来有^
    拿到剩* 留出*在脚下 地上要剩* ^中留下*，之前的~作废
    """,
    "more": """
    ~之外再加* ~再捡* 原来~，另外带* ~不够，多拿* ~太少，再添*
    在~基础上增加* 比~多拿* 那~之外再捡* 之前说的~加上*
    前面那~再多取* 从~往上调* 刚说要~，再给我多拿* 原来要~，再补*
    ~之外另外收* 原先~，多捡* 刚才定了~，再带上* 说好拿~，再要*
    ~额外拿* ~往上加* 再加*，之前要~ 多拿*，~不够
    加*吧，原来~太少 再添*，刚才只说了~ 多带*，开始那~不够
    多拿*，在原先~的基础上 再拿*，地上有^ ^里再拿* 
    多捎上*，算在~之外 另加* 多收* 再捡* 再多拿*
    先前说~，地上^，再加* 多带*，刚选~，总共有^
    """,
    "less": """
    原来~减* ~太多，少拿* ~有点多，扣掉* 比~少要*
    从~里去掉* 从刚才的~里减去* 先前选~，少带* 说的~减掉*
    那~少捡* 把原来的~扣* 在~基础上少拿* 从~往下调*
    刚说~，再少取* 前面那~刨掉* 之前说拿~，少收*
    ~拿多了，减少* ~太重了，拿少* 原来要~，再减*
    减*，原来是~ 少带*，~太多了 少捡*，刚刚说要~ 
    少拿*吧，先前说的~太重 去掉*，本来打算拿~ 扣掉*，原先定的~
    比刚才少要* 减去* 少取* 少拿* 把刚定的~再减去* 
    原来准备捡~，地上有^，少拿* 从这^里少拿*，之前说的是~
    """,
    "question": "能不能@ @吗 @么 @行不行 @好吗 @呢 @？ 为什么要@ 如何@ 可不可以@ 是不是该@ 该不该@ 你觉得@怎么样".split(),
    "hesitation": "考虑@ 我想知道可否@ 要是够装就@ 如果可以就@ 等会再@ 下次@ @，还没想好 @，先等等 @，算了 @，等我确认 万一不够就@ 过会@ 有空再@".split(),
    "veto": "先别@ 不是让你@ 不准@ 禁止@ 别把~改成* 不能@ 不要再@ 别改成*，原来是~ 不要把~换成* @，取消 @，撤销 @，停下 别再@ @，不拿了".split(),
    "speech": "复述@ 他叫我@ 有人说@ 上次我说过@ 她说@ 昨天想@ 之前说过要@ 翻译「@」 别人让我@ 举例说@ 听说你要@ 记录里写着@ 谁说要@ 解释一下@".split(),
    "compound": "@，然后开门 @，再把东西吃掉 先喝药再@ @，顺便搜一下 @，还要存档 先搜索然后@ @，接着休息 @，再丢~ 先扔~再拿* @，同时看看背包 @，再把剩下的也拿了".split(),
    "ambiguous": "拿~还是* ~和*都行 拿~或拿* 多拿~或者* 大概从~改成* 拿~到* 只留~或* 拿~左右，再来* 至多拿~，至少* 倒数第~个只捡* ~和*随便选 @左右 @，也许吧 可能@".split(),
    "context": "背包里有~，这里有* 地上^，我已拿了~ 我拿了~还剩* 包里留~，手里有* 以前有~，现在只剩* 刚才捡了~，又拿了* 这里~，另一边* 上次留~，这次已经拿了* 手上~，地上* 刚才多拿了~，还剩* 过去~，现在*".split(),
    "elsewhere": "到门口@ 从箱子里@ 从背包里@ 去那边@ 在隔壁@ @，说的是右边的 捡左边~，右边留下* 从楼梯旁边的^里拿* 从袋里拿~再放回* 去楼下@ @，从箱子里取".split(),
}
DEV = {
    "move": """
    刚报了~，这次换成捡* ~哪里够，改成拿* 原先说的是~，改选*
    把准备拿的~改成* 刚才~是口误，实际只需* 不是要~，麻烦捡*
    先说的~不算，数量定为* ~改为带走* 原定的~变成* 捡*就成，不需要~
    定*，刚讲的~是错的 只带*，~拿不下 这儿有^，我只收*
    ^之中取走* 改一下总数，改拿* 地上^，本来选了~，最终选*
    """,
    "keep": """
    地面上有^，留下*就行 这格^，只保留* 把这^拿到剩下*
    ^里边的*别拿 这^除开*都收下 刚报拿~，改为留出*
    留*在脚边，这儿有^ *留着，原先说的~不算 只留*，总共有^
    脚下这^，请让地上剩* 地上^，捡完还得有* 给地上留*
    原来说拿~，现在^里面剩*
    """,
    "more": """
    给之前的~再添上* 刚选~，帮我多捡* ~太少了，再额外拿*
    按~再多带* 在开始那~上补* 比刚刚定的~多收*
    先前说好拿~，追加* 另取*，刚刚~不够用 多拿走*，原本是~
    再捎上*，~少了 多捡*，脚下那堆有^ 这^里再取走*
    原来的数再加* 地面有^，之前要~，额外捡*
    """,
    "less": """
    说的~太沉了，减掉* 跟原来~比少拿* 从之前那~扣除*
    ~嫌多，少捡走* 把~往下调* 按先前的~减少*
    少取*，准备拿的~太多了 再扣*，刚定的是~ 再少拿*，~够多了
    少收*吧，最初选了~ 先前决定要~，刨掉* 原来的数量扣掉*
    地上还有^，从选的~里少拿*
    """,
    "question": "你建议@吗 @好不好 可否@ @划算么 怎么才能@ @会不会超重 有必要@吗 请问@可以吗".split(),
    "hesitation": "假设行得通就@ 待会儿@ @，等我想好再说 要是安全就@ 等我回来再@ @，我没决定 晚点再@ 下回再@".split(),
    "veto": "不许@ 不应该@ @，还是取消吧 我没让你@ 不需要@ @，先停下 不要改~为* 不许把~改为*".split(),
    "speech": "她让我@ 别人说要@ 我记得有人说@ 转述一下@ 请说明@ 之前听说@ 提示写的是@ 他建议我@".split(),
    "compound": "@接着存档 @，同时吃掉食物 关门后再@ @，然后再搜索 @还要往前走 先休息然后@ @，顺便把门打开 @，再去喝水".split(),
    "ambiguous": "捡~或者捡* ~跟*选哪个 在~和*里随便挑 最少~最多* 或许@ @上下 起码@ 差不多@ #号拿*".replace(
        "#", "~"
    ).split(),
    "context": "手里本来有~，只剩* 刚刚拿了~，这里还有* 这堆剩~，背包还有* 地上原有~，如今有* 之前剩~，我已经捡了* 这里有~，门口有* 昨天~，今天*".split(),
    "elsewhere": "从兜里@ 在楼梯边@ 从旁边的箱里@ 换到右边那格@ @，我是指门外 去楼上@ @，拿的是远处那堆".split(),
}

PREFIX = (
    "",
    "",
    "",
    "帮我",
    "现在",
    "那就",
    "麻烦你",
    "请",
    "这次",
    "我想",
    "先",
    "嗯，",
)
SUFFIX = ("", "", "", "吧", "啊", "就好", "好了", "啦", "就行")
UNIT = (
    ("", ""),
    ("个", "苹果"),
    ("份", "口粮"),
    ("根", "胡萝卜"),
    ("颗", "苹果"),
    ("件", ""),
    ("个", ""),
    ("条", ""),
    ("枚", ""),
)
DIGITS = "零一二三四五六七八九"


def synthetic(rng, banks, group):
    role = group if group in ROLES else "stop"
    template = rng.choice(banks[group])
    if "@" in template:
        template = template.replace("@", rng.choice(banks[rng.choice(ROLES)]))
    total = rng.randrange(6, 10)
    old = rng.randint(3, total - 2)
    if role == "less":
        value = rng.randint(1, old - 1)
    elif role == "more":
        value = rng.randint(1, total - old)
    else:
        move = rng.choice([n for n in range(1, total + 1) if n != old])
        if any(
            x in template
            for x in ("太多", "说多", "~多了", "减到", "~拿不下", "~太重", "~有点多")
        ):
            move = rng.randint(1, old - 1)
        if any(x in template for x in ("太少", "不够", "加到", "哪里够")):
            move = rng.randint(old + 1, total)
        value = total - move if role == "keep" else move
        if not value:
            return None
    unit, noun = rng.choice(UNIT)

    def number(n):
        digit = rng.choice((DIGITS[n], DIGITS[n], str(n), chr(n + 0xFF10)))
        return digit + unit + (noun if rng.random() < 0.18 else "")

    start = rng.choice(PREFIX)
    end = (
        rng.choice(SUFFIX)
        if role != "stop" or group in ("ambiguous", "context", "elsewhere")
        else ""
    )
    text = (
        (start + template + end).replace("~", number(old)).replace("^", number(total))
    )
    pos = text.find("*")
    text = text.replace("*", number(value))
    if rng.random() < 0.35:
        text = text.replace("，", "")
        pos -= (start + template).split("*")[0].count("，")
    matches = list(gd.QUANTITY.finditer(gd.clean(text)))
    if not 1 <= len(matches) <= slots.LIMIT or any(len(m[1]) != 1 for m in matches):
        return None
    index = -1
    if role != "stop":
        index = next((i for i, m in enumerate(matches) if m.start(1) == pos), -1)
        if index < 0 or gd.number(matches[index][1]) != value:
            raise ValueError(
                (
                    text,
                    pos,
                    template,
                    value,
                    index,
                    [(m[1], m.start()) for m in matches],
                )
            )
    return {
        "text": text,
        "role": role,
        "index": index,
        "count": len(matches),
        "group": group,
    }


def generate():
    rng = random.Random(SEED)
    splits = []
    seen = set()
    previous = set()
    for source, size in ((TRAIN, 280), (DEV, 70)):
        bank = {g: v.split() if isinstance(v, str) else v for g, v in source.items()}
        frames = {key(t) for group in bank.values() for t in group}
        if previous & frames:
            raise ValueError("Repeated template across splits")
        previous.update(frames)
        rows = []
        for group in bank:
            left = size * 2 if group in ROLES else size
            for _ in range(left * 100):
                entry = synthetic(rng, bank, group)
                if not entry:
                    continue
                identity = key(slots.masked(entry["text"]))
                if identity not in seen:
                    seen.add(identity)
                    rows.append(entry)
                    left -= 1
                if not left:
                    break
            if left:
                raise ValueError(f"Not enough independent {group} templates")
        rng.shuffle(rows)
        splits.append(rows)
    return splits


def labels(rows):
    codes = [
        0
        if r["role"] == "stop"
        else 1 + r["index"] * len(ROLES) + ROLES.index(r["role"])
        for r in rows
    ]
    valid = (
        torch.arange(slots.LIMIT)[None, :]
        < torch.tensor([r["count"] for r in rows])[:, None]
    )
    return torch.tensor(codes), valid


def joint(logits, valid):
    values = logits.masked_fill(~valid.unsqueeze(2), -torch.inf).flatten(start_dim=1)
    return nn.functional.pad(values, (1, 0))


def metrics(accepted, predicted, target):
    right = (predicted == target) & accepted
    mistakes = accepted & (predicted != target)
    wrong = int(mistakes.sum())
    hits = int(right.sum())
    positive = target != 0
    wrong_slot = ((predicted - 1) // len(ROLES)) != ((target - 1) // len(ROLES))
    wrong_role = ((predicted - 1) % len(ROLES)) != ((target - 1) % len(ROLES))
    return {
        "hits": hits,
        "wrong": wrong,
        "benefit": hits - COST * wrong,
        "false_accept": int((mistakes & ~positive).sum()),
        "wrong_index_only": int((mistakes & positive & wrong_slot & ~wrong_role).sum()),
        "wrong_role_only": int((mistakes & positive & ~wrong_slot & wrong_role).sum()),
        "wrong_both": int((mistakes & positive & wrong_slot & wrong_role).sum()),
        "missed": int((positive & ~accepted).sum()),
    }


def calibrate(prob, pred, target):
    grid = {cut: metrics((pred != 0) & (prob >= cut), pred, target) for cut in CUTS}
    cut = max(CUTS, key=lambda c: (grid[c]["benefit"], -grid[c]["wrong"], c))
    return cut, grid


def fit(net, x, xd, y, yd, lr):
    torch.manual_seed(SEED)
    optimizer = torch.optim.AdamW(net.parameters(), lr=lr)
    target, valid = y
    goal, valid_dev = yd
    best = None
    history = []
    for epoch in range(1, 19):
        net.train()
        for ids in torch.randperm(len(target)).split(96):
            optimizer.zero_grad(set_to_none=True)
            logits = joint(net(x[ids]), valid[ids])
            nn.functional.cross_entropy(logits, target[ids]).backward()
            optimizer.step()
        with torch.no_grad():
            prob, pred = joint(net.eval()(xd), valid_dev).double().softmax(1).max(1)
        cut, grid = calibrate(prob, pred, goal)
        metric = grid[cut]
        rank = metric["benefit"], -metric["wrong"], cut, -epoch
        state = {"epoch": epoch, "threshold": cut, **metric}
        history.append(state)
        if best is None or rank > best[0]:
            best = rank, {**state, "grid": grid}, deepcopy(net.state_dict())
    return {**best[1], "history": history}, best[2]


class Character(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.embedding = nn.EmbeddingBag(
            size + 1, len(ROLES), mode="sum", padding_idx=0
        )
        nn.init.zeros_(self.embedding.weight)
        self.bias = nn.Parameter(torch.zeros(len(ROLES)))

    def forward(self, x):
        return (
            self.embedding(x.flatten(0, 1)).reshape(len(x), slots.LIMIT, -1) + self.bias
        )


def train_char(out, train, dev, y, yd, use):
    def features(row):
        s = slots.masked(row["text"])
        return [slots.grams(slots.mark(s, i), use) for i in slots.positions(s)]

    data = [features(r) for r in train]
    counts = Counter(
        g for sentence in data for candidate in sentence for g in candidate
    )
    vocab = {
        g: i + 1 for i, g in enumerate(sorted(g for g, c in counts.items() if c >= 3))
    }

    def scale(g):
        return slots.SCALE if g.startswith("cue:") else 1

    def vectorize(rows):
        values = []
        for candidates in rows:
            for grams in candidates:
                values.append(
                    torch.tensor(
                        [
                            vocab[g]
                            for g in grams
                            if g in vocab
                            for _ in range(scale(g))
                        ],
                        dtype=torch.long,
                    )
                )
            for _ in range(slots.LIMIT - len(candidates)):
                values.append(torch.empty(0, dtype=torch.long))
        return nn.utils.rnn.pad_sequence(values, batch_first=True).reshape(
            -1, slots.LIMIT, max(map(len, values))
        )

    x, xd = vectorize(data), vectorize(features(r) for r in dev)
    summary, state = fit(Character(len(vocab)), x, xd, y, yd, 0.018)
    doc = {
        "version": slots.VERSION,
        "roles": ROLES,
        "use_cues": use,
        "threshold": summary["threshold"],
        "bias": state["bias"].tolist(),
        "weights": {
            g: (state["embedding.weight"][i] * scale(g)).tolist()
            for g, i in vocab.items()
        },
    }
    path = out / ("char_cues.json" if use else "char.json")
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {
        **summary,
        "parameters": (len(vocab) + 1) * len(ROLES),
        "bytes": path.stat().st_size,
        "file": path.name,
    }


def encoder():
    return load_model(LEGACY, BASE).requires_grad_(False).eval()


@torch.no_grad()
def encode(backend, rows):
    order = sorted(range(len(rows)), key=lambda i: len(rows[i]["text"]))
    texts = [rows[i]["text"] for i in order]
    values = [slots.embed(backend, texts[i : i + 32]) for i in range(0, len(texts), 32)]
    return torch.cat(values)[torch.tensor(order).argsort()]


def train_mini(out, train, dev, y, yd):
    backend = encoder()
    x, xd = encode(backend, train), encode(backend, dev)
    torch.manual_seed(SEED)
    summary, state = fit(nn.Linear(x.shape[-1], len(ROLES)), x, xd, y, yd, 0.002)
    path = out / slots.WEIGHTS.name
    save_file(
        state,
        path,
        metadata={**slots.metadata(), "threshold": str(summary["threshold"])},
    )
    return {
        **summary,
        "parameters": sum(t.numel() for t in state.values()),
        "bytes": path.stat().st_size,
        "file": path.name,
    }


def main(out=OUT):
    torch.set_num_threads(2)
    out.mkdir(exist_ok=True, parents=True)
    train, dev = generate()
    stats = {}
    for split, rows in (("train", train), ("dev", dev)):
        stats[split] = {
            k: Counter(r[k] for r in rows) for k in ("role", "count", "index", "group")
        }
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        )
    print("splits", stats, flush=True)
    y, yd = labels(train), labels(dev)
    models = {}
    for name in ("char", "char_cues", "minilm"):
        start = perf_counter()
        if name == "minilm":
            model = train_mini(out, train, dev, y, yd)
        else:
            model = train_char(out, train, dev, y, yd, name == "char_cues")
        model["seconds"] = round(perf_counter() - start, 3)
        models[name] = model
        print(
            name,
            {k: v for k, v in model.items() if k not in ("history", "grid")},
            flush=True,
        )

    def rank(name):
        return models[name]["benefit"], -models[name]["wrong"]

    best = max(("char", "char_cues"), key=rank)
    (out / slots.LIGHT.name).write_bytes((out / models[best]["file"]).read_bytes())
    files = [
        "train.jsonl",
        "dev.jsonl",
        slots.LIGHT.name,
        *(m["file"] for m in models.values()),
    ]
    run = {
        "seed": SEED,
        "cost": COST,
        "train": len(train),
        "dev": len(dev),
        "stats": stats,
        "light": best,
        "default": max(models, key=rank),
        "models": models,
        "sha256": {f: digest(out / f) for f in files},
    }
    (out / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    print("light", best, "best", run["default"], flush=True)


def benchmark(out=OUT):
    """Validate the exported decision on each development row before timing."""
    torch.set_num_threads(1)
    run = json.loads((out / "run.json").read_text())
    for file, expected in run["sha256"].items():
        if digest(out / file) != expected:
            raise ValueError(f"Changed model file {file}")
    dev = [json.loads(line) for line in (out / "dev.jsonl").read_text().splitlines()]
    target, _ = labels(dev)
    report = {"cpu_threads": 1, "n": len(dev), "warmup": 20, "models": {}}
    for name, model in run["models"].items():
        path = out / model["file"]
        predict = (
            slots.load(encoder(), path) if name == "minilm" else slots.load_light(path)
        )
        for row in dev[:20]:
            predict(row["text"])
        times, codes, scores = [], [], []
        for r in dev:
            start = perf_counter()
            i, role, score = predict(r["text"])
            times.append((perf_counter() - start) * 1000)
            if role == "stop":
                if i != -1:
                    raise ValueError("Stop predicted with an index")
                code = 0
            else:
                if not 0 <= i < r["count"]:
                    raise ValueError("Invalid index")
                code = 1 + i * len(ROLES) + ROLES.index(role)
            codes.append(code)
            scores.append(score)
        pred = torch.tensor(codes)
        accepted = (pred != 0) & (
            torch.tensor(scores, dtype=torch.double) >= predict.threshold
        )
        actual = metrics(accepted, pred, target)
        if any(model[k] != v for k, v in actual.items()):
            raise ValueError(
                f"Development metrics changed on reload for {name}: {actual}"
            )
        grouped = {}
        for n in range(1, slots.LIMIT + 1):
            mask = torch.tensor([r["count"] == n for r in dev])
            grouped[n] = {
                "n": int(mask.sum()),
                "positive": int((target[mask] != 0).sum()),
                **metrics(accepted[mask], pred[mask], target[mask]),
            }
        report["models"][name] = {
            **actual,
            "threshold": predict.threshold,
            "median_ms": median(times),
            "p95_ms": sorted(times)[ceil(0.95 * len(times)) - 1],
            "by_count": grouped,
        }
    (out / "latency.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--latency", action="store_true", help="Only verify and time saved models"
    )
    if not parser.parse_args().latency:
        main()
    benchmark()
