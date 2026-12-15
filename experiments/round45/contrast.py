"""Retrain only the character model with change, qualification and purpose contrasts."""

import argparse
import json
import random
from pathlib import Path
from time import perf_counter

from experiments.binary_head import BinaryHead
from experiments.round3.compare import timing
from experiments.round15.head import normalize
from experiments.round45.data import CUES, DEV, OUT, SEED, TRAIN, generate

MORE = BinaryHead("stock-contrast-v2", OUT / "contrast.json", None, CUES, 5)
PAIRS = (
    (
        "现在{p}还能找到几个{x} {x}在{p}现有多少个 {p}的{x}有多少个了 {p}还存了几个{x} {p}里面还有多少{x}来着 {p}有多少{x}了呀",
        "{p}比原来多了几个{x} {p}减少了多少{x} {p}少了几个{x} {x}在{p}多出多少 {p}的{x}比之前少多少 {p}的{x}增加了几个 {p}丢了几个{x}",
    ),
    (
        "请给个{p}的{x}总数 {p}现在的{x}数量是几 {p}的{x}数量告诉我 现在{p}那几个{x}有多少个 帮我看下{p}剩余{x}数量",
        "{p}的几个{x}是不是一样的 {p}的几个{x}哪个更好 {p}的几个{x}都是什么颜色 {p}有几个{x}是坏的 {p}有多少{x}是好用的 {p}有几个{x}是上一层掉的 {p}有多少{x}是别人给的",
    ),
    (
        "{p}有几个{x}能告诉我吗 麻烦你点点{p}有几个{x} {p}的{x}请帮我盘点一下 数数{p}的{x}还剩多少个 核实下{p}还有多少{x}",
        "{p}有几个{x}才够用 {p}放几个{x}比较好 {p}能装下多少{x} {p}有多少{x}才算正常 {p}要留几个{x}才行 {p}的{x}有几个就行了",
    ),
    (
        "我问的是{p}有多少{x} 想知道{p}有多少{x} {p}的{x}一共几个来着 {p}的{x}给我数数 能查一下{p}有几个{x}吗",
        "他问{p}有几个{x} 有人说{p}有几个{x} 你记不记得{p}之前有几个{x} 为啥要看{p}的{x}数量 谁让你数{p}的{x} 稍等再盘点{p}的{x} 待会儿再数{p}的{x}",
    ),
)
VALIDATION = (
    ("{p}有多少个{x}了呢", "{p}的{x}多了多少个 {p}新添几个{x}"),
    ("盘点一下{p}还有多少个{x}", "{p}有几个{x}是捡到的 {p}有多少{x}是旧的"),
    ("{p}有多少{x}可以报个数吗", "{p}有多少个{x}才好 {p}要几个{x}合适"),
    ("我想了解一下{p}的{x}数量", "谁要你查{p}有几个{x} 他问你{p}有多少{x}"),
)


def augmented():
    splits = generate()
    used = {normalize(r["text"]) for rows in splits for r in rows}
    rng = random.Random(SEED + 1)
    for rows, domain, groups, count in zip(
        splits, (TRAIN, DEV), (PAIRS, VALIDATION), (1600, 240), strict=True
    ):
        left = count
        while left:
            idx = left % len(groups)
            x, p = [rng.choice(field.split()) for field in domain[:2]]
            end = rng.choice(["", "？", "啊", "呢", "。"])
            pair = [rng.choice(t.split()).format(p=p, x=x) + end for t in groups[idx]]
            if any(normalize(t) in used for t in pair):
                continue
            used.update(map(normalize, pair))
            rows.extend(
                dict(text=t, label=1 - i, group=str(idx + 7 if i else 0))
                for i, t in enumerate(pair)
            )
            left -= 1
        rng.shuffle(rows)
    return splits


def main():
    import torch

    from experiments.binary_train import Trainer
    from experiments.round5.data import digest

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUT)
    out = parser.parse_args().output
    path = out / MORE.light.name
    if path.exists():
        raise FileExistsError(path)
    torch.set_num_threads(1)
    train, dev = augmented()
    y, yd = [
        torch.tensor([r["label"] for r in rows], dtype=torch.float32)
        for rows in (train, dev)
    ]
    folder = out / "more"
    folder.mkdir(parents=True)
    report = Trainer(MORE, SEED).train_light(folder, train, dev, y, yd, True)
    path.write_bytes((folder / report["file"]).read_bytes())
    score = MORE.load_light(path)
    for row in dev[:20]:
        score(row["text"])
    counts = [0, 0]
    times = []
    for row in dev:
        start = perf_counter()
        value = score(row["text"])
        times.append((perf_counter() - start) * 1000)
        if value >= score.threshold:
            counts[row["label"]] += 1
    if counts != [report["wrong"], report["hits"]]:
        raise RuntimeError(counts)
    report.update(
        file=path.name,
        sha256=digest(path),
        train=len(y),
        dev=len(yd),
        latency_ms=timing(times),
    )
    (out / "more.json").write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "grid"})


if __name__ == "__main__":
    main()
