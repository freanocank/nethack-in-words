"""Synthetic standalone requests to keep part of a stack. No play data or saved tests."""

import json
import random
from pathlib import Path

from experiments.pilot import key

OUT = Path(__file__).resolve().parents[2] / ".local/round9/model"
SEED = 9021
CLASSES = ("stop", "stash_keep", "retrieve_keep", "drop_keep")

# Use different nouns and sentence frames across splits. Avoid common starting rations.
TRAIN_ITEMS = (
    ("药水", "瓶"),
    ("石头", "块"),
    ("卷轴", "张"),
    ("金币", "枚"),
    ("鸡蛋", "个"),
    ("煎饼", "块"),
    ("蜡烛", "根"),
    ("宝石", "颗"),
    ("面包", "个"),
    ("饼干", "块"),
    ("绿宝石", "颗"),
    ("空白卷轴", "张"),
)
DEV_ITEMS = (("橘子", "个"), ("糖果", "颗"), ("蓝色药水", "瓶"), ("干粮", "份"))

# Fields: i item, q quantified unit, b sack, s source on person, r remainder,
# k reserve verb, p put into, t take out, d drop at feet.
TRAIN = {
    "stash_keep": (
        "{s}{k}{q}{i}，{r}{p}{b}",
        "{i}{k}{q}在{s}，{r}都{p}{b}里",
        "{i}随身带{q}，{r}全部装到{b}里",
        "把{i}除了{s}留下的{q}全{p}{b}",
        "{i}{k}{q}，{r}往{b}里放",
        "{r}的{i}收进{b}，自己只留{q}",
        "{s}的{i}只留{q}就行，别的都{p}{b}里面",
        "给自己{k}{q}{i}，多出来的塞进{b}",
        "{i}全部{p}{b}，只留{q}在{s}",
        "{s}{k}{q}{i}备用，{r}存进{b}",
    ),
    "retrieve_keep": (
        "{b}里{k}{q}{i}，{r}{t}",
        "{i}留{q}在{b}里，{r}全{t}",
        "从{b}里{t}{r}的{i}，里面只留{q}",
        "{b}里的{i}除了{q}都{t}",
        "{b}中只留{q}{i}，{r}拿回{s}",
        "把{b}里的{i}拿出来，给里面留{q}",
        "{b}的{i}{k}{q}备用，{r}都取出来",
        "{i}在{b}里留{q}就好，{r}带身上",
        "{b}里保留{q}{i}，多的{t}",
        "{b}里的{i}只留{q}，{r}全都掏出来",
    ),
    "drop_keep": (
        "{s}{k}{q}{i}，{r}{d}",
        "{i}{k}{q}在{s}，{r}都{d}",
        "{i}随身带{q}，{r}全部放到地面上",
        "把{i}除了{s}留下的{q}全{d}",
        "{i}{k}{q}，{r}就扔在脚下",
        "{r}的{i}{d}，自己只留{q}",
        "{s}的{i}只留{q}就行，别的全放地上",
        "给自己{k}{q}{i}，多出来的丢掉",
        "{i}全部{d}，只留{q}在{s}",
        "{s}{k}{q}{i}备用，{r}扔地上",
    ),
}
DEV = {
    "stash_keep": (
        "把{i}留{q}随身用，其它的全给我{p}{b}",
        "{i}先在{s}放{q}，剩余的{p}{b}里头",
        "随身只带{q}{i}，多的统统收进{b}",
        "把{i}都装在{b}里，只给我在{s}留出{q}",
        "{s}的{i}留够{q}后，余下的统统{p}{b}",
    ),
    "retrieve_keep": (
        "{b}只需要留{q}{i}，余下的都给我{t}",
        "就让{q}{i}待在{b}里，剩下的拿到身上",
        "把{i}从{b}里往外拿，里面留下{q}就行",
        "在{b}里给我留出{q}{i}，其余的都拿回背包",
        "{b}里这堆{i}只保留{q}，多的给我{t}",
    ),
    "drop_keep": (
        "把{i}留{q}随身用，其它的全给我{d}",
        "{i}先在{s}放{q}，剩余的丢在脚边",
        "随身只带{q}{i}，多的统统{d}",
        "把{i}放在地上，只给我在{s}留出{q}",
        "{s}的{i}留够{q}后，余下的统统{d}",
    ),
}

# Stop means do not interpret the request as a keep-count action. Some requests
# (direct transfers, querying a sack) may legitimately belong to another route.
TRAIN_STOP = (
    "别{}",
    "不要{}",
    "不要再{}",
    "先不{}",
    "我没说要{}",
    "我没打算{}",
    "{}，算了",
    "{}，等一下别动",
    "{}，其实不用了",
    "先等等，别{}",
    "如果{}会怎样",
    "万一{}呢",
    "要是需要再{}",
    "等负重了就{}",
    "能不能{}？",
    "怎么才能{}？",
    "要不要{}？",
    "是不是要{}？",
    "有人说要{}",
    "听说可以{}",
    "上次我{}",
    "你刚刚是不是{}",
    "{}再吃一个",
    "{}然后去楼下",
    "{}，另外把麻袋丢了",
    "{}再看看背包",
)
DEV_STOP = (
    "暂时别去{}",
    "我不想{}",
    "{}，当我没说",
    "要是太重的话就{}",
    "假如{}会有什么影响",
    "什么时候应该{}",
    "我要怎么{}呢",
    "他说过{}",
    "昨天已经{}了",
    "{}再往东走两步",
    "{}，顺便把地上的捡起来",
    "先{}再看地图",
)
OTHER = (
    "把{q}{i}{p}{b}",
    "从{b}里{t}{q}{i}",
    "把{q}{i}{d}",
    "{b}里还有{q}{i}",
    "帮我留{q}{i}",
    "给我数数{b}里的{i}",
    "给我留些{i}，{r}{p}{b}",
    "{b}里留点{i}，{r}{t}",
    "给我留几件{i}，{r}{d}",
    "把{q}{i}留在地上，{r}捡起来",
    "{s}留{q}{i}，{r}送给店主",
    "将{q}{i}放进{b}，其余的留下",
    "{b}留{q}{i}，{r}{d}",
    "从地上的{b}里拿出{i}只留{q}",
    "除了{q}{i}全部给宠物",
    "{i}留{q}，{r}吃掉",
    "拿{q}{i}出来，{r}留在{b}里",
    "只留{q}，{r}{d}",
)
OTHER_DEV = (
    "从{b}往外拿{q}{i}就好",
    "帮忙往{b}里装上{q}{i}",
    "往地上扔{q}{i}",
    "看看{b}还有多少{i}",
    "给我预留{q}{i}就行",
    "我只想问问{b}里还剩{q}{i}吗",
    "{s}留一些{i}，其他{p}{b}",
    "{b}里的{i}拿出来一些，留下点",
    "就留点{i}，多的{d}",
    "{s}只剩{q}{i}了",
    "把剩余的{i}吃光就留{q}",
    "{s}留{q}{i}，多的卖掉",
)


def example(rng, kind, dev):
    item, unit = rng.choice(DEV_ITEMS if dev else TRAIN_ITEMS)
    keep = rng.choice("一 两 二 三 四 五 六 七 八 十 1 2 3 4 5 6 8 10".split())
    fields = dict(
        i=item,
        q=keep + unit,
        b=rng.choice(("麻袋", "麻袋", "袋子", "随身麻袋")),
        s=rng.choice(("身上", "背包里", "包里", "手上")),
        r=rng.choice(("其余的", "剩下的", "剩余的", "其他的", "余下的", "多的")),
        k=rng.choice(("留", "留着", "只留", "留下", "保留", "留出")),
        p=rng.choice(("装进", "塞到", "放入", "丢进", "存进", "收进", "移到", "放回")),
        t=rng.choice(("取出来", "拿出来", "取出", "掏出来", "取回", "拿回背包", "挪出来")),
        d=rng.choice(("放在脚下", "放下", "丢掉", "扔下", "丢地上", "扔到地上", "放在地面上")),
    )
    if kind == "stop" and rng.random() < 0.4:
        template = rng.choice(OTHER_DEV if dev else OTHER)
    else:
        action = rng.choice(CLASSES[1:]) if kind == "stop" else kind
        template = rng.choice((DEV if dev else TRAIN)[action])
        if kind == "stop":
            template = rng.choice(DEV_STOP if dev else TRAIN_STOP).format(template)
    prefix = rng.choice(("", "", "", "请", "麻烦", "帮我", "先", "给我"))
    suffix = rng.choice(("", "", "", "吧", "。", "就好"))
    text = prefix + template.format(**fields) + suffix
    if rng.random() < 0.3:
        text = text.replace("，", "")
    return text


def vary(rows, seen, rng):
    """Widen the training frames without regenerating or touching dev."""
    for row in rows:
        text = row["text"]
        if "，" not in text or row["kind"] == "stop":
            continue
        first, rest = text.split("，", 1)
        first += rng.choice(("", "", "", "就够", "应急", "自用", "就行", "随时用"))
        rest = (
            rng.choice(("", "", "把", "请把")) + rest
            if rest.startswith(("其余", "剩", "余", "多", "其他"))
            else rest
        )
        for word in ("其余的", "剩下的", "剩余的", "其他的", "余下的", "多的"):
            if word in rest:
                rest = rest.replace(
                    word, word + rng.choice(("", "", "给我", "麻烦", "统统", "全给我", "帮我")), 1
                )
                break
        changed = first + "，" + rest
        if key(changed) not in seen:
            seen.add(key(changed))
            row["text"] = changed


def generate():
    rng, seen = random.Random(SEED), set()
    groups = []
    for dev, n in ((False, 1200), (True, 240)):
        rows = []
        for kind in CLASSES:
            target = n * (3 if kind == "stop" else 1)
            for _ in range(target * 10):
                text = example(rng, kind, dev)
                canonical = key(text)
                if canonical in seen:
                    continue
                seen.add(canonical)
                rows.append({"kind": kind, "text": text})
                target -= 1
                if not target:
                    break
            if target:
                raise RuntimeError("Ran out of unique generated requests")
        rng.shuffle(rows)
        groups.append(rows)
    vary(groups[0], seen, rng)
    return groups


def prepare(out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    groups = generate()
    for split, rows in zip(("train", "dev"), groups):
        with (out / f"{split}.jsonl").open("w", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return groups
