"""Copy a single parameter after a reply classification. Never issue game commands."""

import re

import actions
import dialogue
import intents
import inventory

THRESHOLD = 0.70
# Rejection remains independent of the model. A high score cannot approve a
# game action, supply a missing object, replace the verb or choose a quantity.
REPORT = re.compile(
    r"谁|来着|听.{0,3}说|说过|上次|上回|昨天|之前|记得|记错|当时|以前|曾经|刚(?:才|刚)?(?:吃|扔|放下|丢|收|装|做)过?|"
    r"已经|做过|吃过|丢过|扔过|好像|曾说|讲过|好像|想起|看见|听见|问过|听到|见过|记着|刚.*完了|我把.+了$"
)
VETO = re.compile(
    r"留|余|还差|还缺|差了|缺少|所需|需要|多了|少了|有点儿?多|有点儿?少|带走|保管|还给|取回|捐给|丢给|扔给|送给|"
    r"宠物|小狗|小猫|狗狗|小马|店主|商人|路人|队友|别人|同伴|喂|给它|给你|替它|地板上有|暂时|暂停|等等|"
    r"旁边|外面|边上|袋外|袋旁|附近|前面|后面|顶上|底下|周围|外头|有怪|锁|转身|面对|看向|望向|观察|朝向|"
    r"改主意|改天|下次|说明|演示|描述|翻看|打个比方|能吃|能放|能扔|能丢|怕|担心|猜|感觉|本想|希望|最好|原来|"
    r"[^\u3400-\u9fff0-9,，]|不|别|没|非|莫|勿|取消|算了|放弃|作废|打住|反悔|撤|停下|先停|住手|放着|"
    r"假|如果|要是|倘|若|只要|只有|除非|万一|一旦|的话|等到|等我|等下|待会|之前|时机|到时候|看情况|"
    r"吗|么|呢|哪|怎么|怎样|如何|多少|是否|能否|可否|可以|行吗|建议|值得|应该|该不该|问问|想想|觉得|"
    r"似乎|也许|可能|好像|大概|犹豫|考虑|打算|计划|本来|差点|原先|或|随便|任选|随意|随机|大约|"
    r"他|她|有人|人家|听说|说过|说了|说要|告诉|要求|命令|指令|推荐|让我|教我|示例|举例|比如|例子|"
    r"写|字条|消息|提示|记录|读到|看到一句|游戏|台词|复述|意思|理解|刚刚说|刚才说|解释|翻译|"
    r"再|然后|还要|也要|另外|其他|其余|剩|顺|并且|同时|之后|接着|完了|以后|一边|另一|换个|"
    r"几|半|一些|少量|一点|部分|之一|各|一共.+还|至少|最多|多点|少点|负|零|[百千万]|以上|以下|多放|少放|加上|加一|减一|增加|减少|"
    r"存档|楼梯|拾取|捡|祈祷|支付|付款|打开箱|查看背包|看脚下|检查陷阱|移动到|装备|献祭"
)
EXTRA_REF = re.compile(
    r"(?:刚才|刚刚|刚|方才|先前|上面|前面|之前)(?:我)?(?:看|瞧|查|检查|查看|翻|看见|看到)(?:到|完|过|了)?的|"
    r"(?:这|那)(?:一?[份个件种样颗堆摞组批块只]|些|东西|玩意儿?)(?=的|最|了|吧|先|拿|给|就|都|吃|啃|扔|丢|放|搁|塞|收|装|整|全|统|里|中|还|[，,]|$)"
)
DIGITS = re.compile(r"[0-9一两二三四五六七八九十俩仨]+")
DIRECTION = re.compile(
    r"[东西][南北]|[左右][上下]|[北南东西左右]|(?<=[往向朝])[上下]|[上下](?=边|面|方|头)"
)
FOODS = sorted(set(inventory.NAMES.values()) | {"干粮", "食物", "吃的", "饭"}, key=lambda s: (-len(s), s))
FOOD = re.compile("|".join(re.escape(s) for s in FOODS if re.fullmatch(r"[\u3400-\u9fff]{1,16}", s)))
EAT = re.compile(r"吃|啃|吞|嚼|咬|充饥|下肚|垫垫肚子|填饱")
DROP = re.compile(r"放下|扔|丢|撂|搁|放.{0,8}(?:地上|地面|脚下|脚边)")
STORE = re.compile(r"装|塞|收|存|放|放入|移进|转到|扔进")
OTHER = re.compile(r"走|挪|搜|开门|关门|休息|回合|交谈|说话|聊天|擦|喝|读|穿|戴|摘|掏|取出|拿回")
MEASURES = {
    "move": r"步|格子?|个格子",
    "wait": r"个?回合|轮|次",
    "search": r"遍|次|回合|下",
    "drop": dialogue.UNIT,
    "drop_some": dialogue.UNIT,
}


# Only a just-inspected, unique stack may supply an omitted direct object.
# An amount without a verb, e.g. "要两份", is not an instruction.
IMPLICIT = re.compile(
    r"(?:(?:那我|那就|我想|我|就|先|只|帮我|直接|给我|请|来|从里面|从里头|从中|从其中|看完了[，,]|看着还行[，,])){0,4}"
    r"(?:拿出?|取出?|挑出?|选出?|吃掉?|啃|咬|扔掉?|丢下?|放下|放)?"
    r"(?:[一二两三四五六七八九十0-9]+[颗根个份块]|俩|仨)(?:出来|来)?"
    r"(?:吃掉?|啃掉?|丢下?|扔掉?|放下?|搁)?(?:在|到)?(?:地上|脚边|脚下)?(?:了|吧|就好|就行|好了|就够了|啊|呀){0,2}"
)


def implicit(text):
    return bool(IMPLICIT.fullmatch(text) and (DROP.search(text) or EAT.search(text)))


def references(text):
    s = dialogue.clean(text)
    return bool(
        EXTRA_REF.search(s)
        or implicit(s)
        or REPORT.search(s)
        and (EAT.search(s) or DROP.search(s) or "麻袋" in s)
    )


def safe(text):
    if not actions.is_utterance(text) or len(text) > 80:
        return False
    s = dialogue.clean(text)
    if sum(c in "，," for c in s) > 1:
        return False
    # Negative/quoted content is never removed by splitting at a comma.
    return (
        not REPORT.search(s)
        and not VETO.search(s)
        and not re.search(r".+还是.+|才(?:能|可|去|会)|第[0-9一二三四五六七八九十]", s)
    )


def quantity(text, op):
    # Remove only grammatical uses of 一. Never round or clamp an invalid amount.
    text = re.sub(r"一下|一直以来|[那这]一(?=[组堆摞种])|一整[组堆摞]", "", text)
    numbers = list(DIGITS.finditer(text))
    if len(numbers) != 1:
        return None
    m = numbers[0]
    raw = m[0]
    count = {"俩": 2, "仨": 3}.get(raw) or dialogue.amount(raw)
    if not count:
        return None
    tail = text[m.end() :]
    unit = re.match(MEASURES[op], tail)
    if unit or raw in ("俩", "仨") and op.startswith("drop"):
        return count
    if re.search(r"改成|换成|调到|改为|换为|调成|改到|改下", text) and re.fullmatch(
        r"(?:吧|啦|就行|好了|就好)?", tail
    ):
        return count
    return None


def edit(text, prior, items, kind):
    label = actions.normalize(prior)
    op = label["op"]
    if op not in dialogue.COUNT_OPS | dialogue.DIRECTION_OPS | {"eat"}:
        return None
    if "麻袋" in text or re.search(
        r"换掉|而且|和|以及|都要|另一个|其他|多[走等搜扔放]|少[走等搜扔放]|留|扔给|给谁|向.+看|往.+看|朝.+看|看看|瞧|看着|\S有个|有只",
        text,
    ):
        return None
    # Do not substitute a different action, even if an argument matches.
    verb_groups = {
        "move": r"走|步|格子|移动",
        "search": r"搜|遍",
        "wait": r"等候|等待|回合|轮|休息",
        "open": r"开门|打开",
        "close": r"关门|关上",
        "talk": r"搭话|聊|交谈|问好",
        "eat": EAT,
        "drop": DROP,
    }
    if any(
        re.search(cue, text) and action != ("drop" if op == "drop_some" else op)
        for action, cue in verb_groups.items()
    ):
        return None
    dirs = DIRECTION.findall(text.replace("东西", "物品").replace("放下", "放").replace("关上", "关"))
    if kind == "count" and op in dialogue.COUNT_OPS:
        if re.search(
            r"原有|库存|总量|总数|一共还有|现有|已经有|包里|背包|只剩|用掉|吃完|带了|[这那]扇|还要|只要是",
            text,
        ):
            return None
        if (
            dirs
            or re.search(
                r"方向(?!对)|改物品|目标|数量不变|次数不变|步数不变|照旧|[加减增]|[多少](?!搜会)", text
            )
            or FOOD.search(text)
        ):
            return None
        n = quantity(text, op)
        if n is None or n == label.get("count"):
            return None
        if op in ("drop_some", "drop"):
            if not label.get("target"):
                return None
            proposal = dialogue.bound(dict(label, op="drop_some", count=n), items)
            if proposal and prior.get("expected", proposal["expected"]) == proposal["expected"]:
                return proposal
            return None
        return dict(label, count=n)
    if kind == "direction" and op in dialogue.DIRECTION_OPS:
        if (
            len(dirs) != 1
            or DIGITS.search(text.replace("一下", ""))
            or re.search("步数|次数|数量|物品|换人|转身", text)
        ):
            return None
        # A direction in an observation is not a request to move.
        if re.search(
            r"看|朝着|有|在|站|躲|指向|朝哪|望|情况|地方|危险|声音|动静|好像|那儿|去过|那条路", text
        ):
            return None
        if not re.search(
            r"换|改|错|说|指的|选|才对|要|确定|走|关|开|谈|聊|找|方向|往|朝|向|其实|应该|还是", text
        ):
            return None
        d = intents._DIRECTIONS[dirs[0]]
        if d != label.get("direction"):
            return dict(label, direction=d)
    if kind == "target" and op in ("eat", "drop", "drop_some"):
        if (
            dirs
            or DIGITS.search(text.replace("一下", ""))
            or re.search("数量改|种类|更好|剩下|全部|整组|都放", text)
        ):
            return None
        nouns = FOOD.findall(text)
        if len(nouns) != 1 or not re.search("换|改|要|选|其实|才对|想|是|吃|放下|丢|扔", text):
            return None
        left, right = text.split(nouns[0], 1)
        # Never shorten a noun or discard a visible qualifier.
        if not re.search(
            r"(?:要|换|改|选|用|吃|放下|扔|丢|就是|是|拿|包里的|物品|目标|成|为|还是|[，,])$", left
        ):
            return None
        if not re.fullmatch(r"(?:吧|啊|呀|就行|就好|好了|才对|那份|这个|那个|就够了|啦|呗){0,2}", right):
            return None
        item = dialogue.resolve_item(items, op, nouns[0])
        current = prior.get("expected") or dialogue.resolve_item(items, op, label.get("target", ""))
        if current and item and item != current and item["category"] == current["category"] == "food":
            return dialogue.bound(dict(label, target=nouns[0]), items)
    return None


def refer(text, focus, items, kind):
    if not focus or not (dialogue.is_reference(text) or references(text)) or OTHER.search(text):
        return None
    rest = re.sub(r"(?:[那这]一?[只个]?|随身的?)?麻袋", "", text)
    if implicit(text):
        rest = "它" + rest
    else:
        rest = dialogue.REFERENCE.sub("它", rest)
        if "它" not in rest:
            rest = EXTRA_REF.sub("它", rest)
    rest = re.sub(r"一起|一股脑儿?|一块儿", "", rest)
    if (
        rest.count("它") != 1
        or FOOD.search(rest)
        or re.search(
            r"向|给你|交给|送|保留|留下|放回原|原地以外|另外|别人|一口|一半|用来|拿去|和|连同|[给让](?!我)|除了|对着|分|挑些|找人",
            rest,
        )
    ):
        return None
    if re.search(
        "个数|总数|数量|原有|换成|换为|拿到|改成|还有|包里有|要留|够用|用光|吃不了|用完|从麻袋|麻袋以外|麻袋上|麻袋外|藏在",
        text,
    ):
        return None
    eating = bool(EAT.search(rest))
    dropping = bool(DROP.search(rest) or re.search("地上|脚下|脚边", rest) and "放" in rest)
    storing = "麻袋" in text
    digits = DIGITS.findall(rest.replace("一下", ""))
    if sum((eating, dropping, storing)) != 1:
        return None
    if kind == "eat" and eating:
        if digits and quantity(rest, "drop_some") != 1:
            return None
        if not digits and re.search("全部|都|全|它们|这些|那些|整[组堆]|吃光|吃完", text):
            return None
    elif kind == "drop" and dropping and not digits:
        if "其中" in text or re.search("[这那]一?[张份颗瓶块]|挑|拿出|留|塞|朝|给它", text):
            return None
    elif kind == "drop_some" and dropping:
        n = quantity(rest, "drop_some")
        if not n or re.search(r"整[组堆]|全|统统|总共还|塞|朝", text):
            return None
        return dialogue.bound(dict(op=kind, count=n, target=focus["target"]), items)
    elif kind == "stash" and storing and not digits and STORE.search(rest):
        if re.search(
            r"拿出|拿回|掏|里拿|里取|从麻袋|取|其中|拿走|倒|[这那]一?[份颗瓶张块]|[别其]的袋", text
        ):
            return None
    else:
        return None
    return dialogue.bound(dict(op=kind, target=focus["target"]), items)


def resolve(text, prior, items, focus, classify=None):
    if not safe(text) or prior["op"] not in dialogue.COUNT_OPS | dialogue.DIRECTION_OPS | {
        "eat",
        "inspect",
    }:
        return None
    value = dialogue.clean(text)
    if classify:
        kind, score = classify(prior["op"], text)
        if kind == "stop" or not THRESHOLD <= score <= 1:
            return None
        kinds = (kind,)
    elif focus is not None:
        kinds = ("eat", "drop", "drop_some", "stash")
    else:
        kinds = ("count", "direction", "target")
    matches = []
    for kind in kinds:
        if focus is not None:
            label = refer(value, focus, items, kind)
            if not label or label["expected"] != focus["item"]:
                continue
        else:
            label = edit(value, prior, items, kind)
        if label and actions.normalize(label)["op"] != "unknown":
            matches.append(label)
    if len(matches) == 1:
        return dict(matches[0], learned=bool(classify), recovered_reply=True, followup=True)
    return None
