"""Disjoint action phrases and question frames for local guide training."""

from random import Random

from experiments.round24.data import key

# Train and development differ in both question frame and action phrase.
PHRASES = {
    "inventory": "查看背包 打开背包 看物品栏 查看随身物品 看包里有什么 打开物品列表 看身上带着的东西 翻背包 查一下行囊 查看道具栏 | 查看库存 翻出物品栏 看携带的物品 调出背包",
    "look": "查看脚下 看脚底下 看自己所在格 查看地面物品 看站着的地方 查看当前格 看自己脚下的物品 查看脚边的东西 瞧瞧脚底 查看现在站的格子 | 看脚下有什么 检查站的这一格 看当前地面 查看自己脚底",
    "glance": "远看 查看远处的格子 观察地图远处的符号 看别的格子 移动光标观察 远看地图上的怪物 辨认远处的东西 查看隔壁一格 用光标看目标 隔几格看清物品 | 查看很远的目标 远看一个符号 瞧别处的东西 把光标移去看另一格",
    "search": "搜索 搜一下 搜查周围 找隐藏的门 搜暗门 找密门 搜索附近的陷阱 找找暗门 检查身边有没有隐藏的门 发现附近的陷阱 | 搜寻暗门 搜索四周 找隐藏陷阱 检查密门",
    "wait": "等待一回合 原地不动一轮 让时间过去 待在原地 休息一下 消耗一回合 原地等一轮 跳过这轮 啥也不做过一轮 空过一回合 | 留在原地一轮 白过一轮 原地休息 跳过本回合",
    "pickup": "捡东西 拾取 捡起地上的物品 拿走脚下的东西 把脚下的钱收起来 把地上的苹果拿起来 捡起口粮 拾取金币 把地上这堆装进包里 拿起脚边的物品 | 拾起钱币 把东西捡到包里 从脚下拿东西 把地上那瓶药捡起来",
    "drop": "丢东西 放下物品 把背包里的物品放地上 丢下口粮 扔掉一件东西 把东西放到地面 放下背包里的苹果 丢弃物品 从包里拿东西放下 将随身的东西丢掉 | 放下身上的东西 丢了这颗苹果 把物品扔在脚下 将东西从背包丢到地上",
    "eat": "吃东西 吃下口粮 进食 啃苹果 吃一份干粮 吃背包里的食物 食用口粮 吃个面包 吃东西充饥 让角色吃饭 | 从包里吃东西 啃口粮 吃掉苹果 吃点食物",
    "ascend": "上楼 往上一层走 返回楼上 爬上楼梯 回到上一层 上台阶 沿楼梯上去 往上爬 使用上行楼梯 走上楼 | 回上层 走楼梯上楼 从台阶上去 通过楼梯往上",
    "descend": "下楼 进入下一层 下楼梯 去楼下 往下层走 使用下行楼梯 从台阶下去 下台阶 沿楼梯往下 走下楼 | 下到下一层 顺楼梯下去 去更深一层 朝楼下走",
    "save": "存档 保存游戏 保存进度 存盘 保存后退出 存下当前游戏 把这局存起来 存个档 保留游戏进度 存游戏下次继续 | 留下存档 保存这局 把进度保存下来 存盘退出",
    "open": "开门 把门打开 打开旁边的门 推开门 把面前的门推开 打开左边那扇门 开右下的门 打开东面的门 开北边的门 让关着的门打开 | 打开一扇门 把西边的门打开 开右上的门 推开下方的门",
    "close": "关门 关闭旁边的门 把门关上 把门带上 合上门 把开着的门关好 关西边的门 关闭左下那扇门 关上右边的门 合上南边的门 | 关好门 把北边的门合上 关掉东南的门 关左边那扇门",
    "move": "移动 走一步 往左走 朝右走一格 向上挪一步 向下走一格 往东北方向走 斜着走 朝左下走一步 往西迈一步 | 往南走一步 走一格 朝右下移动 向左上挪一格",
}
TRAIN = "怎么{} 如何{} 怎样才能{} 咋才能{} 我要怎么{} 我不会{}能教我吗 教我{} {}用什么指令 {}的操作是什么 {}该怎么弄 {}要输入什么 请教一下怎么{} 怎么才能{} 我想{}怎么操作 {}用哪个命令 忘了怎么{}了 能说下如何{}么 {}要怎么操作啊"
DEV = "请问要怎样{} 我需要{}该输啥 教一下我如何{} 想{}应该怎么办 {}这操作怎么用 在游戏中咋{}呢"
NEG = "帮我{} 请直接{} {}吧 现在就{} {}行吗 {}会怎样 为什么不能{} 要不要{} {}有危险吗 我知道怎么{}了 我没有问怎么{} 他问我如何{} 不要教我{} 我说的是{}不是别的 {}怎么没效果 如果{}会怎么样 怎么又自动{}了 什么时候才能{}"
DEV_NEG = "劳驾替我{} 我已经会{} 怎么老是没法{} 朋友想知道怎么{} {}合适吗 我刚才{}了"
# Unsupported tasks also appear inside genuine how-to questions.
UNSUPPORTED = "回看消息 恢复存档 查看生命值 换名字 设置字体 调整声音 暂停游戏 喝药水 读卷轴 开箱子 给宠物喂食 把东西装进袋子 改自动捡东西的设置 解锁 读档 退出不保存 打开小地图 查看角色属性 鉴定食物 下楼再上来 升级 查看地图 走到楼梯 画到金币的路线 搜索后开门 捡东西再吃"
DEV_OTHER = "载入之前的游戏 打开记录 查看状态栏 关闭游戏音乐 拿出袋里的东西 给猫取名 卖东西 走去喷泉 自动吃东西 更改存档位置"


def split(development, seen):
    rng = Random(27341 + development)
    yes, no = [], []
    how = (DEV if development else TRAIN).split()
    neg = (DEV_NEG if development else NEG).split()
    other = (DEV_OTHER if development else UNSUPPORTED).split()
    for topic, phrase in PHRASES.items():
        for action in phrase.split("|")[development].split():
            for bag, patterns, name in ((yes, how, topic), (no, neg, "none")):
                for pattern in patterns:
                    bag.append((pattern.format(action), name))
    no.extend((p.format(a), "none") for p in how for a in other)
    rng.shuffle(no)
    data = yes + no[: len(yes)]
    rng.shuffle(data)
    for text, _ in data:
        k = key(text)
        if k in seen:
            raise ValueError(f"Overlapping training examples: {text}")
        seen.add(k)
    return data


def splits():
    seen = set()
    return split(False, seen), split(True, seen)


def contrasts():
    """Keep the object and question frame, change the reason for asking."""
    templates = (
        ("怎么{}", "如何{}", "怎样{}", "能教我{}吗", "我想{}要怎么做", "{}用哪个指令"),
        ("我应该如何{}", "请问怎么才能{}", "{}需要什么操作"),
    )
    intents = (
        "查{obj}的重量 判断{obj}是否有毒 查看{obj}的价格 估计{obj}值多少钱 看{obj}是不是被诅咒了 给{obj}命名 给{obj}分类 鉴定{obj} 把{obj}递给小狗 让小猫吃{obj} 让宠物捡{obj} 把{obj}放进箱子 把{obj}装进袋里 把{obj}拿出来卖 把{obj}丢给猫",
        "测量{obj}的价值 看{obj}的新鲜程度 告诉猫咪捡起{obj} 将{obj}放入容器",
    )
    objects = (
        "口粮 苹果 背包里的东西 脚下的食物 地上的物品 随身的东西 干粮 钱",
        "面包 背包里的苹果 这份口粮",
    )
    other = (
        "让狗原地等 让小猫向东走 让宠物上楼 叫小狗开门 命令同伴捡东西 叫猫留在原地 排除陷阱 拆除暗门 撞开门 用工具开门 打开袋子 打开大箱子 关掉声音 清掉存档 查看存档文件 导出游戏记录 从上次保存的地方继续 取消拾取 停止休息 打断进食 回到刚才的楼层重新探索 改变背包显示顺序 修改按键",
        "让小狗在原地等我 解除陷阱 推开石块 让猫跟我下楼 查看存档位置 取消搜索",
    )
    train, dev = splits()
    seen = {key(t) for t, _ in train + dev}
    output = []
    for i, rows in enumerate((train, dev)):
        actions = [
            phrase.format(obj=obj)
            for phrase in intents[i].split()
            for obj in objects[i].split()
        ]
        actions.extend(other[i].split())
        for pattern in templates[i]:
            for action in actions:
                text = pattern.format(action)
                if key(text) in seen:
                    raise ValueError(text)
                seen.add(key(text))
                rows.append((text, "none"))
        statements = (
            [
                "我已经明白怎么{}了",
                "我同学在问怎么{}",
                "他说过要教我{}",
                "我听懂怎么{}了",
                "怎么看都不会{}",
                "我没让你教我{}",
            ],
            ["同事问你怎样{}", "我清楚如何{}了"],
        )[i]
        for pattern in statements:
            for phrase in PHRASES.values():
                for action in phrase.split("|")[i].split()[:4]:
                    text = pattern.format(action)
                    if key(text) in seen:
                        raise ValueError(text)
                    seen.add(key(text))
                    rows.append((text, "none"))
        output.append(rows)
    return output
