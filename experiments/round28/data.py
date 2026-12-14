"""Teach alternative operating questions and disallowed uses of the same words."""

from pathlib import Path
from random import Random

from experiments.round27 import data as earlier

EXTRA = {
    "inventory": "列出身上的道具 看带了什么 查我带着的物品 查看包里的东西 调出随身清单 看自己有些什么 翻开物品界面 列出我身上的物品",
    "look": "看清脚下的地形 看人物这格 看站的地方有什么 瞧一眼脚下 查看自己压住的那格 看脚边有什么",
    "glance": "远看那一格 隔着墙看远处 用光标查看一个符号 在地图上移动光标 看清远处的目标 看隔壁格",
    "search": "搜索一下墙边 检查周围隐藏的门 查看附近有没有陷阱 摸索暗门 搜附近一圈 搜一下周围",
    "wait": "原地等 跳过一回合 等一轮 休息一回合 发呆一回合 站在原地不动 空掉一轮 让角色什么也不做",
    "pickup": "从地上拾取东西 把脚边的口粮捡起 将钱捡起来 将地上物品收进包 拿走地上的苹果 捡起脚下的干粮 拾起地上的药水",
    "drop": "把干粮放地上 从背包里丢一件物品 放下一颗苹果 扔掉随身的药水 把口粮放下来 放下干粮 把东西搁在地面",
    "eat": "吃随身的苹果 让角色进食 把干粮吃掉 吃包里的口粮 让角色吃点东西 吃点面包 啃一份食物",
    "ascend": "沿着楼梯上楼 通过上行梯子离开 往楼上去 去上一层 走上台阶 使用向上的楼梯",
    "descend": "进入下层 走到下一层 使用向下的楼梯 向下爬楼梯 从这里下楼 下到更深一层",
    "save": "把游戏存下来 存下这局进度 存一下档 保存然后退出 保留这局 先把进度存了 存好游戏",
    "open": "打开门 把门推开 打开右边这道门 开左上门 开正南方向的门 推开我北面的门",
    "close": "把门合上 关紧门 合上旁边的门 关右下那道门 关闭西边的门 关上正北方向的门",
    "move": "往上走一格 斜向移动 朝下走一步 移动一格 往东北走一步 挪一格到右边",
}
ASK = (
    "怎么{} 教我如何{} {}的指令是啥 你能教我{}吗 想{}该输什么 {}是怎么操作的 我要{}怎么办 如何{} {}怎么用 {}怎么弄 来教教我咋{} 怎样{} {}要打什么命令 请问怎么才能{} 我要如何{} {}用啥操作",
    "怎样才可以{} 我想学{}应该怎么做 {}应该如何操作 我该怎么{} 请教我{}行吗",
)
BEFORE = (
    "我刚玩 原版里 我没记住 这里 那个 第一次玩游戏 我又忘了 看不到说明 有点不懂 不想查攻略 我还不熟悉 现在 这局游戏里 地牢里 我在这里",
    "我是新手 刚回来 这个游戏中 有点卡住了 请指点一下 玩到这里",
)
NO = (
    "我应该{}吗 怎么知道{}的结果 他刚刚问怎么{} 帮我现在{} {}以后有什么影响 你怎么还没{} 怎么让我同伴{} 如何让小狗{} 怎么叫宠物{} 我早就懂了怎么{} 怎么避免{} 我是说他不会{} {}是啥意思 怎么不小心{}了 如何撤销{} 怎么取消{} 谁说我不知道怎么{} 要不要先{} 我没让你说如何{} 怎么阻止它{} 怎么突然{}了 怎么{}才不会受伤 告诉我{}好不好 你上回教过我怎么{}了 之前有人演示过怎么{} 明明问过你如何{} 怎么又重复教我{} 你是不是说过怎样{} 老师讲了如何{}",
    "怎么知道能否{} 我家小猫要怎么{} 想请别人{} 你不是讲过如何{}吗 有没有办法不{} 怎么让同伴去{}",
)
DETAIL = (
    "知道食物能不能吃 判断东西能否卖钱 确认背包里有几份口粮 让猫咪吃点食物 帮宠物取名字 查物品的资料 把苹果交给商店 鉴定物品栏的东西 把物品单独分组 看背包里东西的属性 查道具说明 从商人那里买吃的 使用食物喂宠物 把袋子收进背包 叫同伴等一会 给脚下做标记 取消掉进食 删除保存的游戏 暂停当前游戏 调出装备界面 使用药水 改自动拾取的选项 从上次保存的游戏恢复 把物品放入容器 给宠物开门 把金币分成两份 把背包按名称排序 重新打开存档 了解暗门的位置 知道食物的效果",
    "判断口粮新不新鲜 在脚下打个标记 叫猫去捡苹果 了解背包里东西的信息 给自己的东西取名字 读取游戏记录",
)


def splits():
    seen = {
        earlier.key(line.split("\t")[1])
        for path in Path(earlier.__file__).parent.glob("*.tsv")
        for line in path.read_text().splitlines()
    }
    result = []
    for i, old in enumerate(earlier.contrasts()):
        rng = Random(28230 + i)
        rows = []

        def add(text, label):
            k = earlier.key(text)
            if k in seen or len(text) > 80:
                return
            seen.add(k)
            rows.append((text, label))

        for t, y in old:
            add(t, y)
        phrases = {k: v.split("|")[i].split() for k, v in earlier.PHRASES.items()}
        if not i:
            for k, v in EXTRA.items():
                phrases[k].extend(v.split())
        asks = ASK[i].split()
        for topic, actions in phrases.items():
            for action in actions:
                for pattern in asks:
                    prompt = pattern.format(action)
                    add(prompt, topic)
                    add(
                        rng.choice(BEFORE[i].split())
                        + "，"
                        + prompt
                        + rng.choice(["", "啊", "呢", "来着", "呀"]),
                        topic,
                    )
                for pattern in NO[i].split():
                    add(pattern.format(action), "none")
                other = rng.choice(
                    [a for k, v in phrases.items() if k != topic for a in v]
                )
                for connector in ["再", "然后", "接着"]:
                    add(rng.choice(asks).format(action + connector + other), "none")
        for action in DETAIL[i].split():
            for pattern in asks:
                add(pattern.format(action), "none")
        rng.shuffle(rows)
        result.append(rows)
    return result
