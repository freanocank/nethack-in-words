"""Fit a sparse three-way linear classifier on independently generated corrections."""

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from time import perf_counter

from experiments.round10 import micro

SEED = 10507
TRAIN = (("石头", "块"), ("药水", "瓶"), ("金币", "枚"), ("卷轴", "张"), ("蜡烛", "支"), ("宝石", "颗"))
DEV = (("饼干", "块"), ("鸡蛋", "个"), ("煎饼", "份"), ("糖果", "颗"))
ACTIONS = {
    "stash": ("装进麻袋", "塞到袋子里", "放进麻袋", "存进去", "收进袋子", "放进去", "装入袋中", "装袋"),
    "retrieve": ("取出来", "拿出来", "从麻袋取出", "掏出来", "拿回身上", "从袋子里拿出", "取回", "拿出"),
    "drop": ("放在地上", "扔掉", "丢在脚边", "放下", "丢地上", "扔到脚下", "扔下", "丢下"),
}
VERBS = {"stash": ("装", "收", "存", "塞"), "retrieve": ("拿", "取", "掏"), "drop": ("丢", "放", "扔")}
PERSON = ("身上", "背包里", "手里", "包里", "外面")
SACK = ("麻袋里", "袋子里", "里面", "袋内", "袋里", "麻袋里面")
LEADS = (
    (
        "",
        "改成",
        "还是",
        "不对，改成",
        "等等，",
        "换成",
        "改为",
        "我说的是",
        "算了，",
        "就",
        "我要",
        "那就",
        "我想改为",
        "抱歉，刚才说错了，",
        "这次",
        "等会儿，",
        "确认前再改一下，",
        "刚刚说反了，",
        "我重新说，",
    ),
    ("", "慢着，", "请换成", "改一下，", "我改主意了，", "我想要", "说错了，", "嗯，改成", "更正一下，"),
)
TAILS = (
    ("", "吧", "就好", "就行了", "好了", "就够了", "就可以", "就对了", "就好了啊"),
    ("", "啊", "才对", "就可以了", "就行"),
)
KEEP = (
    (
        "{k}{q}",
        "{s}{k}{q}{i}",
        "{i}{k}{q}",
        "{k}{q}{i}在{s}",
        "只{k}{q}在{s}",
        "{k}{q}，{r}{a}",
        "{s}{k}{q}，{r}都{a}",
        "{i}{k}{q}，{r}全部{a}",
        "{a}{i}，{s}{k}{q}",
        "给我在{s}{k}{q}",
        "{s}只剩{q}",
        "给我{k}{q}{i}",
        "{k}{q}{i}，{r}照旧{a}",
        "{r}照常{a}，{s}{k}{q}",
        "{q}留在{s}，{r}{a}",
    ),
    (
        "只{k}{q}{i}",
        "给{s}{k}{q}",
        "在{s}就{k}{q}",
        "把{i}改成{k}{q}",
        "{i}要{k}{q}在{s}",
        "请{k}{q}，{r}还是{a}",
        "{s}应该{k}{q}，{r}{a}",
        "{i}照样{a}，{s}{k}{q}",
        "帮我{k}{q}{i}，{r}才{a}",
        "{s}改成只剩{q}",
    ),
)
MOVE = (
    (
        "{v}{q}",
        "{v}{q}{i}",
        "{a}{q}",
        "{a}{q}{i}",
        "把{q}{i}{a}",
        "只{v}{q}",
        "{i}只{v}{q}",
        "就{a}{q}",
        "{i}{a}{q}",
        "总共{v}{q}",
        "改为{v}{q}{i}",
        "{a}{q}，{r}留着",
        "{v}{q}，{r}留在{s}",
        "把{i}的{q}{a}",
        "帮我{a}{q}",
    ),
    (
        "请{v}{q}",
        "{i}就{a}{q}",
        "只要{a}{q}",
        "帮我把{q}{i}{a}",
        "一共{v}{q}",
        "要{a}的只有{q}",
        "{v}{q}{i}就够",
        "这次{v}{q}，{r}照旧留着",
        "只{v}{q}，{r}别动",
    ),
)
BARE = (("{q}", "{q}{i}", "改成{q}", "数量改为{q}"), ("就{q}", "数量换到{q}", "换成{q}{i}"))
REJECT = (
    (
        "不要{}",
        "要是{}呢",
        "如果{}",
        "别{}",
        "他说{}",
        "{}吗？",
        "能不能{}",
        "{}或者取消",
        "{}再等一轮",
        "比如{}",
        "万一{}",
        "她说{}",
        "可能{}",
        "{}接着走",
        "不想{}",
        "问问{}能行吗",
        "{}，然后看一下",
    ),
    ("暂时别{}", "先不{}", "假如{}", "有人说{}", "我只想问{}", "{}行不行？", "{}然后查看背包", "{}也许吧"),
)


def example(rng, label, dev):
    direction = rng.choice(tuple(ACTIONS))
    mode = rng.choice(("some", "keep"))
    unit = "keep" if mode == "keep" else "move"
    target, classifier = rng.choice(DEV if dev else TRAIN)
    n = rng.randint(1, 6)
    # Assume a stack of 13. Both absolute amounts are feasible and different.
    count = rng.choice([k for k in range(1, 7) if k != n])
    prior = dict(op=direction + "_" + mode, target=target, count=count)
    amount = rng.choice((str(n), "一两三四五六"[n - 1])) + classifier
    other = rng.choice([x for x in ACTIONS if x != direction])
    source, opposite = (SACK, PERSON) if direction == "retrieve" else (PERSON, SACK)
    fields = dict(
        i=target,
        q=amount,
        n=str(count) + classifier,
        s=rng.choice(source),
        a=rng.choice(ACTIONS[direction]),
        v=rng.choice(VERBS[direction]),
        k=rng.choice(("留", "留下", "保留", "留着", "留出", "留住")),
        r=rng.choice(("其他的", "其余", "剩下的", "多的", "别的", "余下的")),
    )
    kind = rng.choice(("keep", "move")) if label == "stop" else label
    template = rng.choice((KEEP if kind == "keep" else MOVE)[dev])
    if kind == unit and rng.random() < 0.32:
        template = rng.choice(BARE[dev])
    if label == "stop":
        reason = rng.randrange(10)
        if reason <= 2:
            template = rng.choice(REJECT[dev]).format(template)
        elif reason == 3:
            template = rng.choice(("再{v}{q}", "再{k}{q}", "多{v}{q}", "少{v}{q}", "多留{q}", "少留{q}"))
        elif reason == 4:
            template = rng.choice(("{a}{q}", "把{q}{i}{a}", "{k}{q}，{r}{a}"))
            fields["a"] = rng.choice(ACTIONS[other])
        elif reason == 5:
            template = rng.choice(("{s}{k}{q}", "{k}{q}{i}在{s}", "{i}只{k}{q}在{s}"))
            fields["s"] = rng.choice(opposite)
        elif reason == 6:
            fields["i"], word = rng.choice([t for t in (DEV if dev else TRAIN) if t[0] != target])
            fields["q"] = str(n) + word
            template = rng.choice(("{a}{q}{i}", "{k}{q}{i}", "{i}{v}{q}", "{i}{k}{q}"))
        elif reason == 7:
            template = rng.choice(("{k}{q}还是{n}", "{a}{q}或{n}", "{v}{q}再留{n}", "{q}到{n}"))
        elif reason == 8:
            template = rng.choice(("{k}几件", "{a}一些", "随便", "取消", "先等等", "没想好", "{v}多少"))
        else:
            template = rng.choice(("{q}不够", "{q}太多了", "还剩{q}", "可能有{q}", "还有{q}{i}", "有{q}吗"))
    lead = rng.choice(LEADS[dev])
    body = template.format(**fields)
    if lead and not lead.endswith("，") and body.startswith(("请", "帮我", "改为", "改成", "就", "数量")):
        lead = "等等，" if not dev else "我改变主意了，"
    tail = rng.choice(TAILS[dev])
    if body.endswith(("？", "吗", "了", "吧", "呢", "就够", "看一下")):
        tail = ""
    text = lead + body + tail
    return dict(text=text, prior=prior, kind=label)


def generate():
    rng = random.Random(SEED)
    groups, seen = [], set()
    for dev, size in ((0, 1800), (1, 300)):
        rows = []
        for label in micro.CLASSES:
            needed = size * (2 if label == "stop" else 1)
            for _ in range(needed * 50):
                row = example(rng, label, dev)
                shape = micro.surface(row["text"], row["prior"]["target"])
                if shape in seen:
                    continue
                seen.add(shape)
                rows.append(row)
                needed -= 1
                if not needed:
                    break
            if needed:
                raise RuntimeError("Insufficient unique sentence forms")
        rng.shuffle(rows)
        groups.append(rows)
    return groups


def vectorize(row, mask):
    prior = row["prior"]
    shape = micro.surface(row["text"], prior["target"])
    return micro.features(mask(shape), prior["op"])


def calibrate(predictions):
    grid = {}
    for threshold in (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.98, 0.99, 1.0):
        outcomes = Counter((gold, top if score >= threshold else "stop") for gold, top, score in predictions)
        hits = sum(n for (gold, pred), n in outcomes.items() if gold == pred != "stop")
        wrong = sum(n for (gold, pred), n in outcomes.items() if gold != pred and pred != "stop")
        unsafe = sum(n for (gold, pred), n in outcomes.items() if gold == "stop" and pred != "stop")
        grid[threshold] = dict(hits=hits, wrong=wrong, false_accept=unsafe, benefit=hits - 5 * wrong)
    best = max(grid, key=lambda cut: (grid[cut]["benefit"], cut))
    return best, grid


def fit(train, dev):
    alphabet = "".join(
        sorted(
            {
                c
                for row in train
                if row["kind"] != "stop"
                for c in micro.surface(row["text"], row["prior"]["target"])
            }
        )
    )
    mask = micro.mask_unseen(alphabet)
    vocab = Counter()
    vectors = []
    for row in train:
        grams = list(vectorize(row, mask))
        vocab.update(grams)
        vectors.append((grams, row["kind"]))
    keys = [x for x, n in vocab.items() if n >= 2]
    ids = {k: i for i, k in enumerate(keys)}
    samples = [([ids[k] for k in grams if k in ids], label) for grams, label in vectors]
    validation = [(list(vectorize(row, mask)), row["kind"]) for row in dev]
    keep = [0.0] * len(keys)
    move = [0.0] * len(keys)
    rng = random.Random(SEED)
    best = None
    for epoch in range(1, 13):
        rate = 0.045 / (epoch**0.5)
        rng.shuffle(samples)
        for inds, label in samples:
            a = b = 0.0
            for i in inds:
                a += keep[i]
                b += move[i]
            _, pk, pm = micro.probabilities(a, b)
            dk, dm = rate * ((label == "keep") - pk), rate * ((label == "move") - pm)
            for i in inds:
                keep[i] += dk
                move[i] += dm
        weights = {k: [round(a * micro.SCALE), round(b * micro.SCALE)] for k, a, b in zip(keys, keep, move)}
        predictions = []
        for grams, gold in validation:
            a = b = 0
            for name in grams:
                if pair := weights.get(name):
                    a += pair[0]
                    b += pair[1]
            probs = micro.probabilities(a / micro.SCALE, b / micro.SCALE)
            winner = max(range(3), key=probs.__getitem__)
            if "Q" not in grams:
                winner = 0
            predictions.append((gold, micro.CLASSES[winner], probs[winner]))
        threshold, grid = calibrate(predictions)
        rank = grid[threshold]["benefit"], threshold, -epoch
        if best is None or rank > best[0]:
            best = (rank, epoch, threshold, weights, grid)
    return alphabet, *best[1:]


def train(out=micro.OUT):
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=True)
    training, dev = generate()
    alphabet, epoch, threshold, weights, grid = fit(training, dev)
    files = {}
    for name, rows in (("train.jsonl", training), ("dev.jsonl", dev)):
        files[name] = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    model = dict(version=micro.VERSION, alphabet=alphabet, threshold=threshold, weights=weights)
    files[micro.WEIGHTS.name] = json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n"
    hashes = {}
    for name, content in files.items():
        data = content.encode("utf-8")
        (out / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    checkpoint = out / micro.WEIGHTS.name
    predict = micro.load(checkpoint)
    predictions = []
    times = []
    for row in dev:
        begin = perf_counter()
        kind, probability = predict(row["text"], row["prior"])
        times.append((perf_counter() - begin) * 1000)
        predictions.append((row["kind"], kind, probability))
    if calibrate(predictions) != (threshold, grid):
        raise ValueError("Saved classifier differs from calibrated model")
    times.sort()
    report = dict(
        seed=SEED,
        train=len(training),
        dev=len(dev),
        epoch=epoch,
        threshold=threshold,
        parameters=2 * len(weights),
        bytes=checkpoint.stat().st_size,
        seconds=round(perf_counter() - start, 4),
        dev_grid=grid,
        ms=dict(
            n=len(times), median=round(times[len(times) // 2], 5), p95=round(times[int(len(times) * 0.95)], 5)
        ),
        sha256=hashes,
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=micro.OUT)
    print(json.dumps(train(parser.parse_args().out), indent=2))
