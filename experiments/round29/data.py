"""Counterfactual pairs share a preamble. No test text is used as training input."""

from pathlib import Path
from random import Random

from experiments.round28 import data as old

key = old.earlier.key

# Draw prefixes independently of the label. Some mention other possible actions.
SCENES = (
    "这游戏挺难 我是萌新 刚进来 我好不容易走到这了 我捡了点东西 挡住我了 我要出门了 今天没空了 我很久没玩了 宠物就在附近 现在我很饿 快被追上了 这里有路 我看到钱了 有怪物来了 我走过来了 刚才选错了 刚才拿多了 现在就剩我了 门已经开了 现在站在楼梯上 我身上有吃的 我刚才搜过了 我刚看了背包 我现在靠墙 这层我走完了 这局玩了好久 怎么也想不起来 那个我忘记了 我之前没玩过",
    "刚开新局 又回来了 我身上东西太多了 我好像饿了 看见地上有物品 门就在旁边 我准备走了 我刚进地图 我站到地方了",
)
ASK = (
    "咋{}啊 {}要怎么整 我要学{}应该咋弄 {}是咋弄来着 如何才能{}呢 {}要输啥 想{}该怎么弄呀 {}怎么操作来着 请指教如何{} 能不能教我{} 怎么才能{}呀 教我下怎么{} {}到底怎么用 想请问{}用什么命令 想{}该怎样操作 要{}怎么做 忘了{}用啥指令 怎么{}来着 麻烦教教我{}",
    "怎么才能{}呢 我该咋{}啊 {}应该输入什么来着 教我一下如何{} 想知道怎样{}",
)
NONREQUEST = (
    "我是怎么{}的 {}怎么突然出问题了 怎么{}才划算 如何让猫咪{} {}怎么出错了 我刚学会如何{} 教宠物怎么{} 怎么能让它{} 如何不让自己{} 如何才能防止{} 怎样确定可以{} 你知道他怎么{}吗 怎么{}比较安全 如何{}才比较好 {}完了怎么继续 怎么才能不{} 我还记得怎么{} {}怎么失败了 你刚说了怎么{} 怎么判断该不该{} 你看我刚才如何{}",
    "我刚刚弄懂了怎么{} {}是怎么回事 他们教我如何{} 怎样判断是否应该{} 他是咋{}的",
)
EXTRA = {
    "inventory": "看清单 显示物品清单 看我拿了啥 列出背着的东西 看我身上都有啥 看所有携带物品 查看带了些什么 显示物品栏 查背着的东西",
    "look": "看看踩着的这格 查人物所在的格子 看脚下格 看身下的东西 检查自己所在位置 查看脚下写的字 看看自己站的格子",
    "glance": "看别的方格 用光标看看其他东西 在地图上查另一格 移动光标检查地形 隔几格认东西 远看别的位置 看远方的字母",
    "search": "找暗门 搜搜 搜一回 搜索墙面 搜附近的密门 主动查找陷阱 搜周围的格子",
    "wait": "耗一回合 在原地等一轮 空过当前回合 这轮什么都不做 等上一个回合 跳过一轮 什么也不干一回合",
    "pickup": "把脚下东西拿到包里 收起地上的苹果 把钱捡进背包 捡个吃的 把东西捡到口袋里 拾取脚边的东西 把地上东西收起来",
    "drop": "把食物扔到地上 把东西扔在脚底下 丢一份口粮 丢一件东西 丢点吃的 放下物品 放掉一件身上的东西 丢下一个苹果",
    "eat": "吃点东西 吃吃的东西 把苹果吃了 让自己吃口粮 把面包吃掉 吃背包里的干粮 把它吃掉",
    "ascend": "沿台阶上去 走楼梯回到上层 回上一层 沿着楼梯爬上去 从这里上楼",
    "descend": "从楼梯下去 沿台阶往下走 下到下一层地牢 进入下一层楼 下楼到更深一层",
    "save": "存档退出 保存游戏退出 保存完再退出 把游戏存好再退出 保存一下现在的进度 先存盘 保存好这局 存盘离开",
    "open": "往{}开门 打开{}那一扇门 开{}面的门 把{}门打开",
    "close": "往{}关门 关{}面的门 把{}门关上 合上{}的门",
    "move": "向{}移动一步 {}走一格 朝{}挪一个格子",
}

OTHER = (
    "察看物品信息 了解背包的剩余空间 查每个物品的说明 拆掉陷阱 用钥匙开门 给商店付款 从袋里取出口粮 读背包里的卷轴 打开物品的说明 看物品的详细信息 确认食物的种类 确认地上的东西能不能吃 估算食物会不会变质 查看自己还剩多少血 捡一部分钱 只捡半组东西 从包里分出一份给猫 喂猫吃东西 等到天黑 等到怪走开 辨认背包里的药水 判断自己饿不饿 知道门有没有锁住 找到去下层的路 移动石块 拖动物品 朝右一直走 改变走路方向 给队友开门 带狗上楼 不存盘退出 删除存档 继续上次的进度 继续上回游戏 开启自动拾取 用魔法开门 踹开木门 敲开门 撬门 读地图 让狗捡东西 看游戏里经过的时间 查看地图状态 查看目前身体情况 看角色的状态 检查人物状态 打开状态栏",
    "拿走一半东西 暂停拾取 从袋子里拿吃的 查看物品描述 用工具推门 等到有人来 判断脚底下有没有危险 重新载入存档 穿过门口 检查身体状况",
)


def splits():
    original = old.splits()
    seen = {key(t) for rows in original for t, _ in rows}
    for path in Path(old.__file__).parent.glob("*.tsv"):
        seen.update(key(line.split("\t")[1]) for line in path.read_text().splitlines())
    for i, rows in enumerate(original):
        rng = Random(29013 + i)

        def add(t, y):
            cleaned = key(t)
            if cleaned not in seen and len(t) <= 80:
                rows.append((t, y))
                seen.add(cleaned)

        scenes = SCENES[i].split()
        yes = ASK[i].split()
        no = NONREQUEST[i].split()
        for label, parts in old.earlier.PHRASES.items():
            actions = parts.split("|")[i].split()
            if not i:
                actions.extend(old.EXTRA[label].split())
                for extra in EXTRA[label].split():
                    if "{}" in extra:
                        actions.extend(
                            extra.format(d)
                            for d in (
                                "左",
                                "右",
                                "上",
                                "下",
                                "西",
                                "北",
                                "东北",
                                "右下",
                            )
                        )
                    else:
                        actions.append(extra)
            for action in actions:
                for template in yes:
                    prefix = rng.choice(scenes) + rng.choice(("，", ",", "。", "，"))
                    add(prefix + template.format(action), label)
                    add(prefix + rng.choice(no).format(action), "none")
                    add(template.format(action), label)
        for action in OTHER[i].split():
            for template in yes:
                add(template.format(action), "none")
                add(rng.choice(scenes) + "，" + template.format(action), "none")
        # Quantities require more than the generic pickup or drop binding.
        if not i:
            for verb in ("拾取", "捡", "拿", "捡起", "放下", "扔掉", "丢"):
                for amount in (
                    "一小部分",
                    "半数",
                    "一半的",
                    "其中一半",
                    "一部分",
                    "半堆",
                    "其中几份",
                    "指定数量的",
                ):
                    for template in rng.sample(yes, 6):
                        action = (
                            verb
                            + amount
                            + rng.choice(("苹果", "钱", "口粮", "物品", "金币"))
                        )
                        add(template.format(action), "none")
        rng.shuffle(rows)
    return original
