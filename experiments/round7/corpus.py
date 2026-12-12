"""Synthetic dialogue acts. Never read player logs. Keep blind inputs out by normalized hash."""

import json
import random
from collections import Counter
from pathlib import Path

import actions
from experiments.pilot import key
from experiments.round5.data import OUT as PREVIOUS
from experiments.round5.data import digest, reserved
from experiments.round6.evaluate import datasets

HERE = Path(__file__).resolve().parent
OUT = PREVIOUS.parent / "round7"
SEED = 7119
CLASSES = ("stop", "count", "direction", "target", "eat", "drop", "drop_some", "stash")
CONTEXTS = {
    "move": "移动",
    "wait": "等待",
    "search": "搜索",
    "open": "开门",
    "close": "关门",
    "talk": "说话",
    "eat": "吃东西",
    "drop": "放下整组",
    "drop_some": "按数量放下",
    "inspect": "刚查看物品",
}
HASHES = {
    "field": "03c6399d39b17b968695fa6b0d8a92789ca1199aee4be1fe30daf38648751f8c",
    "blind": "9d828a43d76d3ed951d3d4379e2b8c5dbfc63d03c0235429f57a134826e3754f",
    "transfer": "aba1bdfdfcf354cab21560b828a593d71b56466dcc3a8cd5524d43b912e379e4",
    "caution": "7d5f84d0c512a18b787b61f5a1c3fcb619a52e70002a3adc8c89217e25e48434",
}


def prompt(op, text):
    # Only the public operation name enters the prefix. No inventory, letter, or map.
    return CONTEXTS[op] + "。" + text


def historical():
    return datasets(validation=True)


def frozen():
    old = historical()
    blocked = reserved() | {key(r["text"]) for rows in old.values() for r in rows}
    blocked.update(
        key(json.loads(line)["text"]) for line in (PREVIOUS / "train.jsonl").read_text().splitlines()
    )
    result = {}
    for name, expected in HASHES.items():
        path = HERE / (name + ".json")
        if digest(path) != expected:
            raise ValueError("Evaluation file changed: " + name)
        rows = json.loads(path.read_bytes())
        for i, r in enumerate(rows):
            actions.validate(r["prior"])
            actions.validate(r["label"])
            if not actions.is_utterance(r["text"]) or key(r["text"]) in blocked:
                raise ValueError(f"Duplicate or invalid input {name} {i}")
            if (r["group"] == "stop") != (r["label"]["op"] == "unknown"):
                raise ValueError(f"Wrong group {name} {i}")
            blocked.add(key(r["text"]))
        result[name] = rows
    return result, blocked


def generate(seed, blocked, *, dev=False):
    rng = random.Random(seed)

    def pick(words):
        return rng.choice(words.split() if isinstance(words, str) else words)

    def form(words, **kw):
        return pick(words).format(**kw)

    def make(kind):
        head = (
            pick(
                [
                    "",
                    "嗯，",
                    "哎呀，",
                    "不好意思，",
                    "先停一下，",
                    "我想了想，",
                    "对了，",
                    "说快了，",
                    "这样吧，",
                ]
            )
            if not dev
            else pick(["唔，", "那个，", "哎哟，", "我琢磨了下，", ""])
        )
        ending = (
            pick(["", "吧", "好了", "呀", "就行啦", "才对", "就成", "就可以了"])
            if not dev
            else pick(["", "啦", "就够了", "就好嘛"])
        )
        direction = (
            pick("上边 下边 左侧 右边 西南方 东北角 正北 西面 南侧 正东 左上角 右下方 西北 东南边")
            if not dev
            else pick("右上 左下角 南面 正西")
        )
        n = pick("一 两 三 四 五 六 七 八 九 十 十二 二十 1 2 4 5") if not dev else pick("二 十一 十五 3 6")
        food = pick("苹果 梨 口粮 面包 松饼 鸡蛋 甜瓜 干粮") if not dev else pick("奶油派 罐头 饼干")
        thing = (
            pick(
                "它 刚才那件 刚看的这堆 那些 这个 这东西 刚查的那个 刚瞧过的 这个东西 它们 那个 刚看到的那一堆"
            )
            if not dev
            else pick("刚才看过那样 这些 这几件 这玩意儿")
        )
        z = pick("个 份 块 颗")
        if kind == "count":
            op = pick("move wait search drop_some")
            unit = pick(
                dict(move="格 步 格子", wait="回合 轮 个回合", search="次 遍 下", drop_some="个 份 颗 块")[
                    op
                ]
            )
            v = pick(
                dict(move="走 挪 移动", wait="等 休息 待", search="搜 搜索 找", drop_some="放下 丢 扔")[op]
            )
            body = form(
                "还是{n}{u} 算错了改到{n}{u} 我说{n}{u} 刚才说多了，{v}{n}{u} 只{v}{n}{u} 改为{n}{u} 减到{n}{u} 把数量换成{n}{u} 太多了，{n}{u} 我指的是{n}{u} 就按{n}{u}算 加到{n}{u} 让我{v}上{n}{u} 数错了，应该是{n}{u}"
                if not dev
                else "次数重新定成{n}{u} 稍微多了些，{v}{n}{u} 得改，{n}{u} 我其实只想{v}{n}{u}",
                n=n,
                v=v,
                u=unit,
            )
        elif kind == "direction":
            op = pick("move open close talk")
            v = pick(dict(move="走 朝 往 向", open="打开 开", close="关 关上", talk="找 跟")[op])
            noun = dict(move="", open="那扇", close="的门", talk="那位")[op]
            body = form(
                "方向反了，该是{d} 换个方向往{d} 搞错了，{v}{d}{a} 我本来想说的是{d} 那就{d} 挑{d}{a} 我讲的是{d}{a} 改到{d} 换{d}{a} 就要{d} 重新选{d}{a} 实际上是{d}"
                if not dev
                else "选反啦，{d}{a} 我是想{v}{d}{a} 请修正到{d} 正确方向是{d}",
                d=direction,
                v=v,
                a=noun,
            )
        elif kind == "target":
            op = pick("eat drop drop_some")
            v = "吃" if op == "eat" else "放下"
            body = form(
                "我要的是{f}啊 说错物品了，是{f} 还是{v}{f} 改选{f} 换成包里的{f} 就{f} 数量不变，换成{f} 拿错了，应该是{f} 重新选{f} 换个东西，用{f} 我要{v}的是{f} 改为{f} 我想选{f}"
                if not dev
                else "弄岔了，换{f} 行了，就{f} 我想把物品改为{f} 得换成{f}",
                f=food,
                v=v,
            )
        else:
            op = "inspect"
            if kind == "eat":
                t = (
                    pick("它 这个 刚看的那个 那个 刚才查的这份")
                    if not dev
                    else pick("这一个 先前看的 刚才那样")
                )
                body = form(
                    "把{t}吃掉 让我吃了{t} 肚子饿了，吃{t} 先吃一{z}{t} {t}拿一个吃 {t}啃掉 那就吃下{t} 直接吃{t} {t}吃一个垫垫肚子 拿{t}充饥 就吃{t}"
                    if not dev
                    else "{t}看着挺香，吃了 我决定吃{t} 拿{t}来吃 用{t}填饱肚子",
                    t=t,
                    z=z,
                )
            elif kind == "stash":
                body = form(
                    "把{t}统统装进麻袋 {t}放麻袋里面 给我把{t}收进随身麻袋 {t}整个塞回麻袋里 全把{t}放进麻袋 {t}转到我带着的麻袋中 {t}全存麻袋里 将{t}塞进麻袋里去 帮我把{t}收麻袋里 {t}全部收进我的麻袋"
                    if not dev
                    else "把{t}全搁进我背的麻袋 {t}整组装入那个麻袋 麻袋还空，给我把{t}放进去",
                    t=thing,
                )
            elif kind == "drop":
                body = form(
                    "{t}统统扔地上 把{t}放下 {t}都丢在我脚边 给我扔掉{t} {t}整组丢地上 就地放下{t} 把{t}全撂在地上 {t}全扔掉 {t}这堆全放脚下 {t}整个放地上"
                    if not dev
                    else "{t}全部搁脚底下 {t}给我丢在这里 把{t}丢下来",
                    t=thing,
                )
            else:
                body = form(
                    "从{t}里丢{n}{z} 把{t}扔{n}{z} {t}里面挑{n}{z}放下 {t}只放{n}{z}在地上 只丢{n}{z}{t} {t}里拿出{n}{z}扔到地上 {t}丢下{n}{z} {t}给我放下{n}{z} 脚下放{n}{z}{t} {t}，扔掉{n}{z}"
                    if not dev
                    else "{t}当中就丢{n}{z} 把{n}{z}{t}放地上 {t}留{n}{z}在脚下",
                    n=pick("一 两 三 四 1 2 3"),
                    t=thing,
                    z=z,
                )
        return op, head + body + ending

    seen = set(blocked)
    rows = []
    size = 60 if dev else 500
    for kind in CLASSES[1:]:
        for _ in range(size):
            for attempt in range(500):
                op, text = make(kind)
                if key(text) not in seen:
                    break
            else:
                raise ValueError("Exhausted class " + kind)
            rows.append(dict(prior=op, text=text, kind=kind))
            seen.add(key(text))
    pool = rows.copy()
    while len(rows) < size * 10:
        row = rng.choice(pool)
        op = row["prior"]
        text = pick(
            "别{} 我没说{} 假设{} 如果{}会怎么样 你确定{}吗 先等等，别{} 想问一下{}好不好 {}，算了 {}，或者算了 有人建议{} 我记得之前{} 教我怎么{} 万一{}呢 他说过{} 纸条上写着{} {}，接着往西走 只是举个例子，{} {}，顺带看看包"
            if not dev
            else "要是{}呢 谁说要{} 还没决定{} 可别{} {}，再去别处 我只是随口问问{}"
        ).format(row["text"])
        if key(text) not in seen:
            rows.append(dict(prior=op, text=text, kind="stop"))
            seen.add(key(text))
    rng.shuffle(rows)
    return rows


def prepare(out=OUT):
    _, blocked = frozen()
    out.mkdir(exist_ok=True, parents=True)
    train = generate(SEED, blocked)
    dev = generate(SEED + 1, blocked | {key(r["text"]) for r in train}, dev=True)
    for name, rows in (("train", train), ("dev", dev)):
        (out / (name + ".jsonl")).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        )
        print(name, Counter(r["kind"] for r in rows))
    return train, dev
