"""Build a deterministic, synthetic pilot corpus. No player logs or remote calls."""

import hashlib
import json
import random
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / ".local/pilot"
VIEWS = {
    "inventory": "看背包 看一下我的包裹 翻翻包 看看都带了什么 身上有什么 查一下行囊 打开物品栏 看一下带的东西 我的包里都有啥 都有哪些物品 列出携带的物品 盘点随身物品",
    "look": "看脚下 察看脚底 查查地上有什么 脚下有啥 看一眼地面 看看我站的位置 查看当前格子 低头看一看 看这格的东西 查看脚下物品 地上有东西吗",
    "around": "看周围 观察附近 环顾四周 查看周边环境 附近有什么 周围有啥东西 看看身边 打量四周 查看附近地形 四周是什么情况 描述身边环境",
    "gear": "看我的装备 查看身上装备 看看身上穿了啥 现在穿着什么 检查装备 我都戴了什么 看看穿戴情况 查装备栏 我的装备有哪些 显示穿戴的装备",
    "status": "看血量 查看状态 看看角色属性 目前生命值还有多少 看下我的属性 角色状态怎么样 我的血还有多少 打开人物面板 显示人物状态 查一下生命和魔力",
    "ascend": "上楼 往上爬楼梯 到上一层 去楼上 爬上去一层 朝上走楼梯 走上台阶 上一层 走楼梯上去 回到上层",
    "descend": "下楼 下楼梯 去下一层 到楼下 往下爬楼梯 下去一层 走下台阶 到下层 下到下一层 顺着楼梯下去",
    "pickup": "捡东西 捡起来 拾取 拾取地上的东西 捡起脚下的物品 收起地上的东西 把东西捡起来 拿起脚下的东西 拾起地上物品 把地面物品拿起来",
    "save": "存档 保存退出 保存进度 存盘 保存游戏 存个档 存档退出 存一下进度 把游戏存下来 保存当前进度",
}
DIRECTIONS = dict(
    zip(
        "上 下 左 右 左上 左下 右上 右下 北 南 西 东 西北 西南 东北 东南".split(),
        "n s w e nw sw ne se n s w e nw sw ne se".split(),
    )
)
QUANTITIES = dict(zip("一 二 两 三 四 五 1 2 3 4 5".split(), [1, 2, 2, 3, 4, 5, 1, 2, 3, 4, 5]))
ARMOR = "盔甲 皮甲 手套 帽子 皮靴 斗篷 头盔 小盾牌 盾牌 披风 靴子 锁子甲 护甲 铁甲 衣服"
ITEMS = {
    "wear": (ARMOR, "穿上{} 把{}穿上 装备{} 把{}装备好 穿戴{} 穿好{}"),
    "takeoff": (ARMOR, "脱下{} 卸下{} 把{}脱下来 取下{} 脱掉{} 把{}卸掉"),
    "eat": (
        "口粮 苹果 面包 橘子 胡萝卜 食物 干粮 香蕉 煎饼 饼干 梨 鸡蛋",
        "吃{} 吃掉{} 把{}吃了 吃点{} 啃个{} 把{}吃下去",
    ),
    "drink": (
        "水 药水 红色药水 蓝色药水 透明药水 治疗药水 黑色药水 绿色药水 药剂 橙色药水 圣水",
        "喝{} 喝下{} 喝掉{} 把{}喝掉 饮用{} 喝一口{}",
    ),
    "read": (
        "卷轴 鉴定卷轴 魔法书 法术书 传送卷轴 书 空白卷轴 地图卷轴 咒语书",
        "读{} 阅读{} 念一下{} 把{}读了 读一读{} 念{}",
    ),
    "drop": (
        "匕首 石头 苹果 口粮 皮甲 头盔 盾牌 宝石 钥匙 魔杖 戒指 金币 卷轴 绳子",
        "丢下{} 把{}放下 放下{} 把{}丢掉 扔掉{} 丢弃{}",
    ),
}
NEG = """别{} 不能{} 不要{} 先别{} 暂时不想{} 取消{} 如果{}会怎样 我能{}吗 该怎么{} {}会怎么样 要是{}的话 {}还是等等 {}然后往左走 {}再捡东西 {}，算了 {}，不对，改成看背包"""


def key(s):
    return re.sub(r"[\s。!！?？,，]", "", unicodedata.normalize("NFKC", s).casefold())


def holdout():
    for line in (HERE / "holdout.tsv").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        spec, text = line.split("\t")
        op, *args = spec.split()
        label = {"op": op}
        if op in ("move", "open", "close"):
            label["direction"] = args.pop(0)
        if op in ("move", "wait", "search"):
            label["count"] = int(args.pop(0))
        if op in ITEMS:
            label["target"] = args.pop(0)
            assert label["target"] in text
        assert not args
        yield dict(text=text, label=label)


def generate(exclude):
    rng = random.Random(20261212)
    pool = defaultdict(dict)

    def add(text, op, **kwargs):
        if key(text) not in exclude:
            pool[op][text] = dict(op=op, **kwargs)

    for op, forms in VIEWS.items():
        for phrase in forms.split():
            for pattern in "{} 请{} 帮我{} 麻烦{} {}吧 我想{} 给我{} 先{}".split():
                add(pattern.format(phrase), op)
    for d, code in DIRECTIONS.items():
        for op, verb, alt in [("open", "打开", "开"), ("close", "关上", "关")]:
            for pattern in (
                "{v}{d}边的门",
                "把{d}方的门{v}",
                "{a}{d}门",
                "帮我{v}{d}面的门",
                "请{a}{d}边的房门",
                "{d}边的门{v}",
                "将{d}侧的门{v}",
            ):
                add(pattern.format(d=d, v=verb, a=alt), op, direction=code)
        for pattern in ["往{}走", "向{}挪一步", "朝{}移动", "{}", "去{}边"]:
            add(pattern.format(d), "move", direction=code, count=1)
        for n, count in QUANTITIES.items():
            for t in (
                "向{}走{}步",
                "往{}移{}格",
                "朝{}移动{}步",
                "{}边走{}格",
                "请往{}挪{}格",
                "向{}前进{}步",
            ):
                add(t.format(d, n), "move", direction=code, count=count)
    for op, forms in [
        (
            "search",
            "搜索{}次 搜寻{}回合 原地搜{}次 在附近搜索{}次 找暗门{}次 连搜{}遍 搜{}下 找陷阱{}次",
        ),
        (
            "wait",
            "等{}轮 等待{}回合 原地休息{}个回合 歇{}轮 发呆{}回合 跳过{}回合 停{}轮 等{}个回合",
        ),
    ]:
        for n, count in QUANTITIES.items():
            for t in forms.split():
                add(t.format(n), op, count=count)
        for t in (
            "找暗门 搜索 搜四周 搜一下 仔细搜寻 找找陷阱".split()
            if op == "search"
            else "等一下 歇一歇 休息 等待 原地不动 原地等".split()
        ):
            for p in ("", "帮我", "请"):
                add(p + t, op, count=1)
    for op, (names, forms) in ITEMS.items():
        for name in names.split():
            for t in forms.split():
                for p in ("", "请", "我想", "帮我"):
                    add(p + t.format(name), op, target=name)
    for op in list(pool):
        if op in ("look", "inventory", "status", "around", "gear"):
            continue
        for t in NEG.split():
            add(t.format(rng.choice(list(pool[op]))), "unknown")
    weird = "看看那个 弄一下 过来 走过去 可以吗 打开它 做任务 随便动动 选最好的 都扔了 往前走到头 来点吃的 我饿了 好危险 我该怎么办 用刚才那个 等到天亮 教我玩游戏 救命 右边还是左边 向北走50步 等三十回合 你好 给我点建议"
    for t in weird.split():
        for p in ("", "请", "帮忙"):
            add(p + t, "unknown")
    rows = []
    used = set()
    for op, choices in sorted(pool.items()):
        n = dict(move=160, open=62, close=62, wait=65, search=65, unknown=190).get(
            op, 42 if op in VIEWS else 60
        )
        sample = list(choices)
        rng.shuffle(sample)
        for s in sample:
            if key(s) in used:
                continue
            used.add(key(s))
            rows.append(dict(text=s, label=choices[s]))
            n -= 1
            if not n:
                break
        assert n == 0, op
    rng.shuffle(rows)
    return rows


def main():
    test = list(holdout())
    excluded = {key(r["text"]) for r in test}
    assert len(excluded) == len(test)
    for name in ("cases", "fallback"):
        prior = json.loads((HERE.parent / "eval" / (name + ".json")).read_text())
        excluded.update(key(r[1]) for r in prior)
    train = generate(excluded)
    OUT.mkdir(exist_ok=True, parents=True)
    for name, rows in [("train", train), ("test", test)]:
        payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()
        (OUT / (name + ".jsonl")).write_bytes(payload)
        print(
            name,
            len(rows),
            hashlib.sha256(payload).hexdigest(),
            Counter(r["label"]["op"] for r in rows),
        )


if __name__ == "__main__":
    main()
