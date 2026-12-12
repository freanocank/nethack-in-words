"""Synthetic clause pairs for a binary background / instruction gate.

Run with python -m experiments.round3.gate_data. A 1 allows the second
clause to be parsed separately. A 0 forbids that simplification. Neither
label authorizes an action. Development has its own vocabulary of clauses.
"""

import hashlib
import json
import random
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / ".local" / "round3"
SEED = 12983

# Within each topic, combine every observation with every compatible request.
# Chinese spaces delimit alternatives, not model tokens.
TRAIN = [
    (
        "眼前一片漆黑 周围有点乱 新到这层地牢 刚进小屋 我迷路了 地图好复杂 门口好像有动静 这间房没有灯 走廊特别长 我旁边有只猫",
        "看看周围 观察一下四周 瞧瞧附近 帮我看看地图 环顾四周 我想看看周边 看一下这格有什么 看看脚下",
    ),
    (
        "地上在发光 我脚底有声音 感觉踩到了东西 刚才走得急 这块地颜色不一样 这里好窄 房间里好乱 刚才看见了金币 我站在门槛上 拐角有个记号",
        "查看脚下 看脚底 脚下有什么 看看这里 看看我站的格子 低头瞧瞧 检查地面 观察周围",
    ),
    (
        "这一层走完了 终于到楼梯口了 我就站在楼梯上 这里探索完了 怪物都消失了 没什么可看的了 房间都找过了 我还在原地 地图都亮了 东西拿齐了",
        "下楼 上楼梯 去下一层 回上一层 走下楼梯 爬上楼梯 下楼去 往上一层走",
    ),
    (
        "路已经清出来了 那边有岔路 我被堵住了 走廊太长 这地方太挤了 地上有水 我的猫在远处 这里没东西了 怪物还在追我 现在挺安全的",
        "往北挪一格 右下走两步 向左走 往东边走三格 向西南走一步 朝右上走五步 往下走 往左上角移动一格",
    ),
    (
        "我有点累 猫咪离我很远 身上有伤 怪还在那儿 这会儿挺安静 有点喘不过气了 生命值很低 这儿应该安全 我没什么力气了 宠物还没过来",
        "原地等一回合 稍等两轮 休息三回合 等四轮 等待一下 原地歇五回合 休息一下 站着等两个回合",
    ),
    (
        "感觉有密门 四周静悄悄的 这面墙挺可疑 这里是条死路 好像有机关 这个房间太小 走廊在这断了 面前没有出口 还有一格没探过 墙角有风",
        "搜一下 搜索三次 找找暗门 原地搜两轮 搜查附近 仔细搜四遍 搜索陷阱 搜索周围",
    ),
    (
        "门轴有响声 外头有风 背后是条通道 怪物就在附近 我站在门旁边 这一层门好多啊 屋里有动静 宠物都进来了 附近有脚步声 我现在站在房门前",
        "打开左门 关上北边的门 开右边那扇门 关门 请开东门 关上右下的门 向西开门 把南门关好",
    ),
    (
        "我的包都满了 这一路捡了好多东西 背上好重 我快走不动了 负重已经超了 刚到商店门口 这里挺宽敞 这些东西太占地方了 包里已经很乱了 背包快装不下了",
        "放下一份口粮 把苹果放进麻袋 放下三块石头 查看背包 清点一下行囊 看看麻袋里有什么 把卷轴收进麻袋 丢掉两枚金币",
    ),
    (
        "肚子有点饿 我快饿死了 口粮还挺多 体力不够了 我的食物快没了 这么久没吃饭 身上还有几份食物 快到饭点了 赶路太久了 饥饿提示出现了",
        "吃苹果 吃个胡萝卜 吃一份口粮 看看背包里的食物 从麻袋里取出口粮 看看麻袋里的东西 吃干粮 从麻袋里拿出苹果",
    ),
    (
        "刚才那下好疼 我中毒了 血量快到底了 这里气氛不对 身上有些不舒服 我刚掉了不少血 上一回合挨打了 我现在头有点晕 之前摔了一跤 我有点口渴",
        "喝治疗药水 查看角色状态 喝那瓶红色药水 看血量 查查生命值 看一下背包里的药水 喝水 查看属性",
    ),
    (
        "这件衣服有点紧 我刚换了装备 我身上穿了好多层 这里太冷了 护甲有点重 身上都是灰 我的装备得整理一下 防御太低了 身上的装备不太合适 我刚到更衣室",
        "脱下皮甲 穿上这件斗篷 查看装备 摘下左手的戒指 戴上护身符 穿上铁鞋 把手套脱下来 看看我穿着什么",
    ),
    (
        "店主就在身后 又到商店了 手头有点紧 刚拿了货 这家店的货好贵 我准备离店了 账本在柜台上 钱包鼓起来了 老板盯着我 身上有不少钱",
        "看看账单 查查钱包 告诉我还欠多少金币 查看背包 我欠店主多少钱 看看我有多少钱 查账 看看身上的金币",
    ),
    (
        "时间很晚了 我困得不行 这次冒险有点长 今天玩很久了 我得出门了 明天还要上班 已经晚上十一点 我在安全的房间里 刚才消息消失了 游戏提示太快了",
        "保存游戏 存档 查看历史消息 保存并退出 看一下记录 存一下进度 退出前存档 翻一下上一条消息",
    ),
]

DEV = [
    ("房间里乌漆嘛黑 我才到这条小道 本层的布局真怪", "打量下附近 环视一下周边 确认脚下地形"),
    ("这格似乎有宝贝 我踩着个小亮点 脚下硌得慌", "瞅瞅我脚下 拾起地上的物品 查看所在位置"),
    ("总算摸到楼梯了 本层算是逛够了 眼前就是台阶", "请带我上楼 回到上面那层 直接下楼去"),
    ("这条通路很狭窄 这里岔口不少 刚好让出一条道", "朝东北移动两格 去左边一格 往正南挪四步"),
    ("小狗还在后头 我喘得厉害 这地方没人打扰", "在这里等三回合 先歇一轮 原地休息两轮"),
    ("墙缝里有亮光 地砖像是松了 我绕了好几圈了", "仔细搜搜附近 原地搜索五回合 连续找两遍暗门"),
    ("这一扇门有点歪 我听到外面有人说话 门边冷飕飕的", "推开我右侧那扇门 帮我关住西门 把左下角的门打开"),
    (
        "手里的东西快拿不住了 我连跑都跑不动 背囊特别沉",
        "把两颗苹果放地上 存好整组口粮到麻袋里 帮忙清点物品栏",
    ),
    ("我肚子咕咕叫 刚赶完一大段路 饥饿值在闪", "啃个苹果 把麻袋里的干粮拿出来 吃点饼干"),
    ("上一击掉血好多 生命快耗光了 我刚摔下楼梯", "查下我还有多少血 饮用治疗药剂 看看我现在的状态"),
    ("防具好像坏掉了 这边实在太热 我有两套衣服", "请把盾牌卸下 取下右手的指环 给我穿好靴子"),
    ("身上的零钱用得差不多了 商人催着结账 货架空了一半", "瞧一下余额 查本店欠款 清点随身物品"),
    ("家里人叫我了 我该收工了 时间过得真快", "存档并退出游戏 先存个档 保留下当前进度"),
]

# Keep the same request in many positive and negative pairs. Prefixes vary
# from extra actions to conditions, uncertain plans and reported speech.
NEG_TRAIN = [
    "先把门关上 先往北走一步 看看背包 吃个苹果 搜两次 先捡起来 把斗篷穿好 等一轮 记得先存档 先检查脚下",
    "如果我还有血 要是周围没敌人 假如我饿了 万一门开了 等我说好了以后 只有猫跟上才行 假设这儿安全 如果背包已经满了 等天亮了再说 要是没陷阱的话",
    "我还没拿定主意 我在犹豫 我只是随口说说 我不确定 让我再想想 先不行动啊 我举个例子 这是个假设 可能要这么办 我还在考虑",
    "先别执行后面这句 忽略接下来的话 这句不要当真 我没让你这么做 千万别照做 暂时不要操作 不用执行 我只是试试输入 取消后面这条命令 别真的这么做",
    "刚才说错了 改成下面这个 不对我重说 撤回刚才的指令 还是换一种方式 我改主意了 上一句取消 原来的命令作废 算了改成这样 我纠正一下",
    "有人对我说 我朋友刚才说 书上是这么写的 那个商人喊道 这是角色的台词 我在演一个冒险者 假装你是店主 攻略上的原话是 我听见有人喊 这是引用别人的话",
    "一会儿我可能会说 我想知道这样做行不行 我问的是该按什么键 我的意思是问问怎么做 我只是问一下 我想听听你的建议 我在想接下来要不要 这不是指令 我只是好奇 我想请教一下",
]

NEG_DEV = [
    "帮我翻一下包裹 往下挪两步 把口粮塞入麻袋 先卸掉手套",
    "倘若宠物已经到了 除非我允许 等怪物离远点以后 如果附近还算安全",
    "我得权衡一下 还没想清楚呢 只是说着玩的 我现在有点拿不准",
    "后半句千万别照着做 只是测试别操作 下一句不算数 不要把后面当命令",
    "前一条当我没讲 我反悔了啊 刚刚口误了 我要撤销上条",
    "路人冲我喊 我复述一下告示 这是游戏里的对白 扮演法师的那个人说",
    "能解释下这步吗 我想问该用哪个键 我就请教请教 请分析一下这种情况",
]


def generate(dev=False):
    rng = random.Random(SEED + int(dev))
    topics = DEV if dev else TRAIN
    negative = [s.split() for s in (NEG_DEV if dev else NEG_TRAIN)]
    uncertain = (
        "拿刚刚那个 那个随便选一个 还得想想 算啦不干了 换一个好了 先停下 这样做有啥用"
        if dev
        else "取出那个 还是算了 随便挑一个 做刚才那件事 它就行 不动了 把那个用掉 先取消 这样做有什么后果 按哪个键才行"
    ).split()
    pairs = [(a, b) for aa, bb in topics for a in aa.split() for b in bb.split()]
    rng.shuffle(pairs)
    rows = []
    seen = set()

    def add(left, right, label):
        if (left, right) in seen:
            return False
        seen.add((left, right))
        rows.append(dict(text=left + "，" + right, label=label))
        return True

    for i, (a, b) in enumerate(pairs):
        if not add(a, b, 1):
            raise ValueError("duplicate positive pair")
        kind = i % 12
        if kind < 7:
            options = [(c, b) for c in negative[kind]]
        elif kind == 7:
            options = [
                (a, prefix + b)
                for prefix in (
                    ["用不着", "先不要去", "千万不能"] if dev else ["别", "不用", "不要", "先别", "禁止"]
                )
            ]
        elif kind == 8:
            options = [
                (a, b + tail)
                for tail in (
                    ["可行么", "合适不合适", "该按哪一个键"]
                    if dev
                    else ["可以吗", "怎么样", "要怎么做", "合适吗"]
                )
            ]
        elif kind == 9:
            options = [(a, c) for c in uncertain]
        elif kind == 10:
            options = [
                (a, b + c)
                for c in (
                    ["顺带检查装备", "再去楼下"]
                    if dev
                    else ["然后开门", "再搜一次", "之后吃口粮", "顺便看看背包"]
                )
            ]
        else:
            options = [(c, b) for c in rng.choice(negative)]
        rng.shuffle(options)
        if not any(add(left, right, 0) for left, right in options):
            raise ValueError("ran out of distinct negative pairs")

    if dev:
        opposite = [("我站在往上的台阶边", "下去一层"), ("楼梯通向下层", "走上楼去")]
    else:
        opposite = [
            (f"脚下是{way}行楼梯", action)
            for way, actions in [("上", "下楼梯 去下一层 往下走一层"), ("下", "上楼 回上一层 往上走一层")]
            for action in actions.split()
        ]
    for a, b in opposite:
        if not add(a, b, 0):
            raise ValueError("duplicate stair conflict")
    rng.shuffle(rows)
    return rows


def serialize(rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for split, dev in [("train", False), ("dev", True)]:
        rows = generate(dev)
        path = OUT / f"gate_{split}.jsonl"
        raw = serialize(rows)
        path.write_bytes(raw)
        print(split, len(rows), Counter(r["label"] for r in rows), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
