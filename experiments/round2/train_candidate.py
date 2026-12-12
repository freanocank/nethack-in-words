"""Expand the pilot locally. Score only on the old development sets.

Run python -m experiments.round2.train_candidate in the encoder venv after
python -m experiments.pilot. Add --fluent for the second template variant.
Both variants preserve the original pilot rows. Each saves frozen and tuned
checkpoints separately, then compares them to the original frozen model.
The new evaluation set is never opened. All new sentences are synthetic.
"""

import argparse
import csv
import hashlib
import json
import random
import re
from collections import Counter

import actions
from experiments.pilot import DIRECTIONS, HERE, OUT, QUANTITIES, holdout, key

CANDIDATE = OUT.parent / "round2/candidate"
SEED = 20261213
POLITE = ("", "", "", "帮忙", "先", "请帮我", "我想", "现在", "帮我", "麻烦你", "给我")
PARTICLES = ("", "", "", "吧", "呀", "。", "！", "就行", "好了")

# Each phrase describes one action. Directions and counts are still handled by
# the same extraction code at inference, independent of the model weights.
SIMPLE = {
    "inventory": "清点行囊 我带了些啥 我包里装了哪些物件 看看我还有什么东西 打开随身背包 瞧瞧物品栏里的东西 "
    "查一下我还带着什么 我身上还有些什么 看下背包内容 把身上的物品列出来 给我看下行囊 翻一下我的包裹",
    "look": "低头看看脚下 站的地方有什么 脚底是什么 看我踩到哪样东西 这格上有些什么 我这一格是啥 "
    "我踩的是啥东西 确认脚下的地形 看清地面上的物品 这里掉了什么 瞧一眼脚底 检查自己站的格子",
    "around": "附近有什么情况 打量周围地形 看看附近的动静 瞧瞧周边环境 观察下身边 周围都有什么东西 "
    "看看四下的情况 确认周边状况 我旁边有哪些东西 周围有些什么 跟我说说周边地形 环视四周",
    "gear": "我戴着啥东西 确认身上的装备 我穿着些啥 检查穿戴的护具 列一下目前装备 把我穿的东西列出来 "
    "我穿的是什么 看下身上戴着什么 我当前用着哪些装备 查查装备情况 现在穿戴了些啥 瞧瞧已装备的物品",
    "status": "看看当前血条 显示我还有多少血 我的状态如何了 我还剩几点生命 看一下人物属性面板 "
    "确认下血量 查查我的生命值 瞧瞧我还有多少魔力 消耗后还剩多少血 查看人物的状况 查个人属性 我剩多少血了",
    "ascend": "沿台阶往上去 踩着楼梯回上层 沿着楼梯爬上去 退回上面那层 回上一层去 走楼梯去楼上 "
    "爬上台阶 这里有楼梯往上一层 从这儿上楼 走上楼去 这格是楼梯回上一层 趁现在回到上层",
    "descend": "往下去一层 沿着楼梯下去 走楼梯去楼下 下到更深一层 进下一层 走下楼去 "
    "下楼梯去下一层 踩着楼梯下层 从这儿下楼 顺着台阶往下去 脚下有楼梯去楼下 走到下面一层",
    "pickup": "收起脚下的物件 捡走脚边的东西 将地上的东西装进背包 地上这些东西捡了 脚底下的物品捡起来 "
    "把东西从地上捡走 拾起脚下物件 地上的东西拿起来 将脚边的物件收起来 这里的东西拿走 捡起这格的物品 脚下东西收下",
    "save": "帮忙存个进度 这局存一下 把这一局的进度保存好 今天先存档退出 我想先保存当前这局 先存好档 "
    "存下这次进度 退出前保存 下次再玩先存盘 给我存个档 留下游戏存档 存盘然后退出",
}

# Nouns and their counters are paired so the noun span excludes grammatical
# material but retains visible qualifiers (color, type, etc.).
ARMOR = "件皮甲 件锁子甲 件环甲 件红斗篷 件灰色披风 面小盾牌 面盾牌 双铁靴 双皮靴 双手套 双皮手套 顶帽子 顶头盔 顶铁盔 件斗篷 件披风 双长靴 件护甲"
NOUNS = {
    "wear": ARMOR,
    "takeoff": ARMOR,
    "eat": "份口粮 份干粮 个苹果 颗青苹果 颗红苹果 个梨 块面包 根胡萝卜 个橘子 颗鸡蛋 块饼干 个煎饼 个香蕉",
    "drink": "瓶药水 瓶治疗药水 瓶强效治疗药水 瓶棕色药水 瓶橙色药水 瓶恢复药水 瓶圣水 瓶水 瓶红药水 瓶透明药水 瓶蓝药剂 瓶绿色药水 瓶黑色药水 瓶蓝色药水",
    "read": "张卷轴 张鉴定卷轴 张传送卷轴 张地图卷轴 张空白卷轴 张未鉴定卷轴 张照明卷轴 本书 本魔法书 本法术书 本咒语书",
    "drop": "块石头 块宝石 个苹果 枚戒指 份口粮 块蓝色宝石 张卷轴 把钥匙 瓶药水 根胡萝卜 个梨 顶帽子 双靴子 面盾牌 件皮甲",
}
PATTERNS = {
    "wear": "穿好{} 把{}穿起来 给我穿上{} 把{}装备上 身上装备{} 把{}穿戴好 穿上{}试试 装备上{}",
    "takeoff": "脱了{} 把{}脱了 把{}卸下来 将{}卸掉 取下{} 把{}取下来 把身上的{}脱掉 卸了{} 把穿着的{}脱下",
    "eat": "吃点{} 把{}吃掉 啃{} 把{}吃了 吃下{} 拿{}来吃 把背包里的{}吃下 去吃{}",
    "drink": "喝点{} 把{}喝了 喝下{} 把{}给喝掉 饮用{} 灌下{} 喝掉包里的{} 把{}喝下去",
    "read": "把{}读一遍 念念{} 读一下包里的{} 把{}拿来读 翻开{}念念 阅读{} 把{}念一下 看着{}读一遍",
    "drop": "把{}搁在地上 扔掉{} 将{}丢到地上 放下背包里的{} 把{}丢了 把{}扔掉 把{}放到脚下 从包里丢掉{}",
}
# These are out of scope for the small model. The client may independently
# support them. Abstention here must not be scored as task completion.
OUTSIDE = (
    "打开身上的麻袋 把金币放进袋里 取出袋中的苹果 从箱子拿出药水 打开地上的木箱 查看箱子里的东西 "
    "拿钥匙打开右门的锁 开左边的锁 把南边那扇门锁上 用钥匙给北门开锁 给东边的门上锁 打开宝箱 "
    "从袋子里取出口粮 把卷轴装进包裹 将食物放到麻袋里 把药水收进袋子 看麻袋里还剩什么 把口粮塞进背包 "
    "给戒指起个名字 戴上戒指 摘下项链 把左手的戒指摘了 拿掉眼罩 伸手摸摸那块石头 看清这瓶药的说明 "
    "和旁边的人说话 给店主付账 查查商店里的欠款 解开这个箱子 还钱 问价钱 翻到下一页 给宠物命名 "
    "打开这页菜单 把东西取出来 打开最右边那个袋子 把东西还给店主 帮我挑一瓶药水 我觉得这件斗篷不错 "
    "我想吃东西了 那扇门好像锁住了 有点饿 这里真冷 天色好暗 怎么回事 告诉我一个笑话 天气如何 "
    "往前走一阵 随便拿个东西 扔掉它 搞定那个 吃掉这个 选一件合适的 走到附近的楼梯 等到猫来了为止"
)
STOP = (
    "我说的不是{} 别急着{} 如果我{}呢 你觉得应该{}吗 我只是问{}会发生什么 要怎么才能{} "
    "尝试{}安全吗 能不能{} 现在没打算{} {}会不会有风险 {}要按什么键 等会儿再{} 先别{} "
    "我没让你{} 禁止{} 取消{} 假如我想{}呢 能教我{}吗 等宠物过来时再{} 暂时别{}"
).split()


def generate(pilot, excluded, *, fluent=False):
    rng = random.Random(SEED)
    rows = list(pilot)
    used = {key(row["text"]) for row in rows}
    if len(used) != len(rows) or used.intersection(excluded):
        raise ValueError("Original pilot overlaps excluded input or contains duplicates")
    used.update(excluded)

    def add(sentence, op, **fields):
        canonical = key(sentence)
        if canonical not in used:
            used.add(canonical)
            rows.append(dict(text=sentence, label=actions.validate(dict(op=op, **fields))))

    def style(sentence):
        before = rng.choice(POLITE)
        after = rng.choice(PARTICLES)
        if fluent:
            # Avoid stacked subject pronouns, imperatives before descriptions
            # and requests to perform a question. Preserve the pilot verbatim.
            if re.search("多少|什么|哪些|啥|如何|怎么", sentence):
                before = rng.choice(("", "我想知道", "告诉我", "看看"))
                after = rng.choice(("", "呢", "？", "呀"))
            if sentence.startswith(
                (
                    "我想",
                    "我觉得",
                    "今天",
                    "现在",
                    "先",
                    "给我",
                    "帮忙",
                    "让我",
                    "有点",
                    "这里",
                    "天色",
                    "脚下",
                    "跟我",
                    "告诉我",
                )
            ):
                before = ""
            if sentence.startswith(("我觉得", "我想吃东西了", "有点", "这里真", "天色")):
                after = rng.choice(("啊", "呀", "！"))
            if sentence.endswith(("好", "就好", "呀", "吧", "试试", "下去", "出来", "就行")) and after in (
                "好了",
                "就行",
            ):
                after = ""
        return before + sentence + after

    for op, forms in SIMPLE.items():
        for phrase in forms.split():
            add(phrase, op)
            for _ in range(4):
                add(style(phrase), op)
    for op, nouns in NOUNS.items():
        for word in nouns.split():
            counter, name = word[0], word[1:]
            for template in PATTERNS[op].split():
                noun = rng.choice(["", "", "这" + counter, "那" + counter, "一" + counter]) + name
                add(style(template.format(noun)), op, target=name)
    for op, noun, verbs in [
        ("wear", "斗篷 披风 红色斗篷", "披上{} 把{}披好"),
        ("wear", "头盔 手套 帽子", "把{}戴好 戴上{}"),
        ("takeoff", "头盔 帽子 铁头盔 手套 皮手套", "摘下{} 摘了{} 把{}摘掉 把{}摘下来"),
    ]:
        for name in noun.split():
            for form in verbs.split():
                add(style(form.format(name)), op, target=name)
    for d, direction in DIRECTIONS.items():
        for op, forms in [
            ("open", "把{}那扇门推开 推开{}边的门 {}面的房门开一下 开开{}方的门 {}侧的门给我打开"),
            ("close", "把{}那道门关好 合上{}边的门 {}侧的门关一下 关掉{}方的门 {}面的房门给我关上"),
        ]:
            for form in forms.split():
                add(style(form.format(d)), op, direction=direction)
        for n, count in QUANTITIES.items():
            add(
                style(
                    rng.choice(["往{}连走{}格", "向{}边挪{}步", "朝{}走{}步就好", "去{}面{}格"]).format(
                        d, n
                    )
                ),
                "move",
                direction=direction,
                count=count,
            )
        add(style("走到{}边那一格".format(d)), "move", direction=direction, count=1)
    for op, patterns in [
        (
            "search",
            "在附近搜{}遍暗门 原地搜索{}回合 找{}次密门 花{}轮搜索陷阱 站在这搜{}次 仔细搜寻{}遍 "
            "就在这儿搜索{}次 连续搜索{}下 在墙边搜{}遍 在原地搜{}次陷阱 死胡同里搜{}遍 找暗门搜{}次",
        ),
        (
            "wait",
            "在这里休息{}轮 站着等{}回合 原地歇{}轮 让我歇{}个回合 休息{}轮就好 原地等{}回合 "
            "站着发呆{}轮 停{}个回合 原地站{}轮 在这歇{}回合 原地休息{}回合 什么也不做等{}轮",
        ),
    ]:
        for n, count in QUANTITIES.items():
            for template in patterns.split():
                add(style(template.format(n)), op, count=count)
    for phrase in OUTSIDE.split():
        add(phrase, "unknown")
        add(style(phrase), "unknown")
    for text in (
        "吃苹果 喝治疗药水 往上走两步 搜三遍 休息一回合 拿起东西 保存游戏 下楼 向西挪一步 "
        "看一下周围 开东面的门 丢掉口粮 卸下盾牌 穿上披风 读传送卷轴 上楼 看脚下 打开背包 关西边的门"
    ).split():
        for pattern in rng.sample(STOP, 9):
            add(pattern.format(text), "unknown")
        for other in rng.sample(["向西走", "往上走", "捡东西", "搜索", "读卷轴", "看脚下", "等两轮"], 3):
            add(text + rng.choice(["然后", "再", "并且", "完就", "之后", "接着"]) + other, "unknown")
    if fluent:
        for phrase in (
            "现在包里还有哪些东西 我还剩些什么物品 查看身上所有物件 清点一下背包里的物品 我身上还带着什么东西 "
            "检查我的随身物品 打开包裹看一眼 背包里有哪些东西 清点背包 物品栏打开看看 身上还剩什么东西"
        ).split():
            for _ in range(4):
                add(style(phrase), "inventory")
        for op, forms in [
            (
                "ascend",
                "我在台阶上回到前一层 从这里往楼上走 我脚边就是上行楼梯回上层 从这往上一层 顺台阶上行",
            ),
            (
                "descend",
                "我在楼梯上去下面一层 从这里往楼下走 我脚边就是下行楼梯去下层 从这往下一层 顺台阶下行",
            ),
            ("save", "存一份当前进度 存档离开游戏 这局保存起来 记录一下游戏进度 游戏保存并退出 存盘离开"),
            (
                "pickup",
                "将地面上的物件捡入背包 把脚边的东西拾起来 把脚下的物品装进背包 捡回脚下的东西 拾取地面物品",
            ),
        ]:
            for phrase in forms.split():
                for pre in ("", "现在", "那就", "嗯"):
                    add(pre + phrase, op)
        for text in (
            "我准备穿哪件 这药能用吗 这是什么卷轴 应该留着这件披风吗 我手里的物品叫什么 怎么看装备说明 "
            "查看这一瓶药水 我想看口粮有几份 这苹果值多少钱 看看手套属性 读卷轴有啥用 搜索能找到宝物吗 我没有要走 "
            "我的背包已经满了 生命值有点低 上楼和下楼哪个安全 宠物在楼梯旁边 小猫已经过来了 那边有扇门 我发现了密门 "
            "口粮已经装进麻袋了 从背包里拿出苹果 取出一个试金石 点开袋子菜单 把东西放回袋子 把钱放入袋里 拿一份口粮出来 "
            "打开身边的箱子 我想买这只袋子 这扇门打不开 现在钥匙在哪里 开锁需要什么物品 这把钥匙打不开那扇门 "
            "上楼以后怎么办 等它过来就下楼 往前走到门口 先看看周围再继续走 等血量恢复 等到宠物跟上我 捡了就吃 "
            "随便给我一件 捡了别的怎么办 只拿其中一个 再走下去会怎样 把这些东西全装好 去之前的房间 姑且算了"
        ).split():
            add(text, "unknown")
        for op, text in [
            (
                "search",
                "仔细搜搜墙壁 在这里找密门 贴着墙壁搜索 在附近找暗门 在我站的位置搜一下 搜搜这条走廊 仔细搜一遍",
            ),
            (
                "wait",
                "在这儿等会儿 待一回合 在原地歇一歇 原地稍作休息 原地停一轮 原地等上一回合 稍微等一等",
            ),
        ]:
            for phrase in text.split():
                add(style(phrase), op, count=1)
        for op in ("eat", "read", "drink", "drop", "wear", "takeoff"):
            for item in NOUNS[op].split():
                for _ in range(2):
                    carrier = (
                        "身上的"
                        if op == "takeoff"
                        else rng.choice(["背包里的", "我带的", "物品栏里的", "包里的"])
                    )
                    verb = {
                        "eat": "吃",
                        "drink": "喝",
                        "drop": "丢掉",
                        "read": "念",
                        "wear": "装备",
                        "takeoff": "卸下",
                    }[op]
                    add(style(verb + carrier + item[1:]), op, target=item[1:])
    rng.shuffle(rows)
    return rows


def development():
    samples = list(holdout())
    players = []
    with (HERE / "scenarios/players.tsv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            label = None if row["label"] == "gap" else actions.validate(json.loads(row["label"]))
            players.append(dict(text=row["text"], label=label))
    return samples, players


def prepare(out=CANDIDATE, *, fluent=False):
    pilot = [json.loads(line) for line in (OUT / "train.jsonl").read_text().splitlines()]
    samples, players = development()
    excluded = {key(row["text"]) for row in samples + players}
    for name in ("cases", "fallback"):
        excluded.update(
            key(row[1]) for row in json.loads((HERE.parent / "eval" / (name + ".json")).read_text())
        )
    rows = generate(pilot, excluded, fluent=fluent)
    out.mkdir(exist_ok=True, parents=True)
    path = out / "train.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(
        path,
        len(rows),
        Counter(r["label"]["op"] for r in rows),
        hashlib.sha256(path.read_bytes()).hexdigest(),
        flush=True,
    )
    return path


def evaluate(out):
    """Evaluate the old split directly, keeping all new files under CANDIDATE."""
    from time import perf_counter

    import torch

    from experiments.encoder.evaluate import report
    from experiments.encoder.model import BASE, load_model
    from experiments.encoder.model import OUT as ORIGINAL

    samples, players = development()
    torch.set_num_threads(1)
    metrics = {}
    for name, weights in [
        ("previous", ORIGINAL / "frozen.safetensors"),
        ("frozen", out / "frozen.safetensors"),
        ("tuned", out / "tuned.safetensors"),
    ]:
        model = load_model(weights, BASE)
        model.predict("把蓝色斗篷穿上")
        rows = []
        for sample in samples + players:
            row = dict(sample)
            for field in ("raw", "guarded"):
                t = perf_counter()
                row[field] = model.predict(row["text"], guarded=field == "guarded")
                row[field + "_ms"] = round(1000 * (perf_counter() - t), 4)
            rows.append(row)
        (out / f"{name}.dev.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
        first, second = rows[: len(samples)], rows[len(samples) :]
        op_rows = [r for r in second if r["label"] and r["label"]["op"] != "unknown"]
        abstain = [r for r in second if r["label"] == {"op": "unknown"}]
        metrics[name] = {
            "sha256_weights": hashlib.sha256(weights.read_bytes()).hexdigest(),
            "pilot": {k: report(first, k, k + "_ms") for k in ("raw", "guarded")},
            "players": {
                "single": len(op_rows),
                "single_exact": sum(r["guarded"] == r["label"] for r in op_rows),
                "query": len(abstain),
                "query_rejected": sum(r["guarded"] == r["label"] for r in abstain),
                "wrong_suggestions": [
                    r["text"]
                    for r in second
                    if r["guarded"]["op"] != "unknown" and r["guarded"] != r["label"]
                ],
            },
        }
        print(name, metrics[name], flush=True)
    (out / "dev.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--evaluate-only", action="store_true")
    parser.add_argument(
        "--fluent",
        action="store_true",
        help="Use a second variant with contextual question and item templates",
    )
    args = parser.parse_args()
    out = CANDIDATE / "fluent" if args.fluent else CANDIDATE
    if args.evaluate_only:
        evaluate(out)
        return
    path = prepare(out, fluent=args.fluent)
    if args.prepare_only:
        return
    import torch

    from experiments.encoder.train import BASE, run

    torch.set_num_threads(2)
    for tuned in (False, True):
        run(path, BASE, out, tuned)
    evaluate(out)


if __name__ == "__main__":
    main()
