"""Read-only requests. Match the whole phrase before allowing a question or a negative tail."""

import re

import inventory

_BAG = r"(?:我(?:现在|的)?|身上的?)?(?:背包|包裹|行囊|包|物品栏|身上)(?:里面?|中)?"
_SHOW = r"(?:(?:我)?只(?:是)?(?:想)?|我想)?(?:仔细)?(?:看一看|看看|查看|看清|看|瞧瞧|瞧|瞅瞅|查查|查询|查|列出|显示|清点)(?:下|一下)?"
_HERE = r"(?:我)?(?:脚底?下(?:这一?格)?|脚边|地上|站的这一?格|这格|脚底)"
_LOOK = re.compile(
    r"(?:(?:先)?(?:别|不要|不用|不)(?:捡起?|拾取|拿起|下楼梯?|上楼梯?)(?:来|东西|物品)?[，,]先?)?"
    rf"(?:{_SHOW}|(?:低头)?[看瞧瞅]一眼)?{_HERE}(?:这块地|的?(?:东西|物品|地形)|(?:(?:都)?有|放着|是)(?:什么|啥)(?:东西|物品)?|有东西没)?"
    r"(?:[，,]?(?:先)?(?:别|不要|不用|不)(?:拿起|捡起?|拾取|下楼梯?|上楼梯?|移动)(?:来|东西|物品)?)?"
)
_VIEWS = {
    "look": r"(?:我)?(?:正|现在)?踩着(?:什么|啥)(?:了)?|(?:我)?(?:站的地方|脚下|这格)(?:是不是|是否)(?:压着|踩着|有)(?:什么|啥)?(?:东西|物品)?",
    "inventory": rf"(?:{_SHOW})?{_BAG}(?:都|还|现在)*(?:剩下?|有|带着?|装着?)了?些?(?:什么|啥|哪些)(?:物品|东西|道具)?",
    "gear": rf"(?:{_SHOW})?(?:我(?:现在|目前)?|(?:现在|目前)我?)?(?:身上)?(?:都)?(?:穿|戴|装备|穿戴|佩戴)着?(?:的|了)?(?:都|是|些)*(?:什么|啥|哪些)(?:装备|东西)?|装备情况(?:给我看看|让我过过目)?",
    "status": rf"(?:{_SHOW})?(?:我的?|角色|人物|现在|当前|的|各项){{0,4}}(?:血|血条|血量|生命值|体力|魔力|状态|属性)(?:还剩多少|还有多少|是多少|怎么样了?|如何)?",
    "balance": rf"(?:{_SHOW})?(?:我)?(?:还|一共|总共|到底|现在)*(?:欠(?:店主|商人|老板|这家店)?多少(?:钱|金币)?|有多少(?:钱|金币)|钱包(?:里有多少钱)?|商店账单|店里欠款|欠款|余额|账单|查账)(?:[，,]?(?:先)?(?:别|不要|不)(?:付钱|付款|结账))?",
}
_DETAIL = re.compile(
    rf"{_SHOW}(?:{_BAG}的?)?(?:[这那][把件个瓶卷张块份枚条双颗根本盏支])?"
    r"([\u3400-\u9fff]{0,10}?(?:药水|药剂|药|口粮|食物|戒指|指环|斗篷|盾牌|卷轴|苹果|靴子|鞋子?|钥匙|试金石|头盔|手套|帽子|护身符|魔杖|匕首|背心|皮甲))"
    r"(?:的?(?:详情|详细信息|信息|数量))?(?:[，,]?(?:先)?(?:别|不要|不)(?:喝|吃|穿|戴|读|用|扔|丢)(?:掉|它)?)?"
)


# Only an explicit inventory scope can answer a quantity question. A sack or
# a floor stack is a different source, even if it contains the same object.
_PACK = r"(?:我(?:的|现在)?|现在)?(?:身上|随身|背包(?:里[面头]?|中|内)?|包里[面头]?|行囊里?|物品栏里?)的?"
_TOTAL = r"(?:现在|目前|一共|总共)?(?:还?(?:剩下?|有|带[着了]?|装着?)|携带[着了]?)?(?:一共|总共)?"
_HOW_MANY = r"(?:几|多少)[个件把只瓶卷张块份枚条双根面顶颗本柄支套盏袋粒盒副包]?"
_COUNT = re.compile(
    rf"(?:请你?|麻烦你?|帮我|给我)?(?:帮我)?(?:数一?数|数|清点|看看|查查|查|查看)?(?:一下)?"
    rf"(?:{_PACK}|我(?:现在)?(?:还?带[着了]?|携带[着了]?))"
    rf"(?:{_TOTAL}{_HOW_MANY}(?P<after>[\u3400-\u9fff]{{1,14}}?)|"
    rf"(?P<before>[\u3400-\u9fff]{{1,14}}?){_TOTAL}{_HOW_MANY})"
    r"(?:来着|呢|了|呀|啊)?[?？。！!]?"
)
_COUNT_NOUNS = set(inventory.NAMES.values()) | {
    name for category, names in inventory.CATEGORIES.items() if category != "coin" for name in names
} | {"干粮", "粮食"} | {
    color + "药水" for color in inventory.QUALIFIERS.values() if color.endswith("色")
}


def pack_count(text):
    if len(text) > 80 or not text.isprintable() or ("几" not in text and "多少" not in text):
        return None
    match = _COUNT.fullmatch(text.replace(" ", ""))
    if match:
        target = match["after"] or match["before"]
        if target in _COUNT_NOUNS and target not in inventory.CATEGORIES["coin"]:
            return dict(op="inspect", target=target, pack_count=True)


def parse(text):
    if _LOOK.fullmatch(text):
        return {"op": "look"}
    if re.fullmatch(
        r"(?:翻(?:下|一下|开)|打开)(?:我的)?(?:背包|行囊|包裹|物品栏)(?:看看|瞧瞧|看一下)?", text
    ):
        return {"op": "inventory"}
    if re.fullmatch(r"(?:调出|打开)(?:已鉴定物品|发现)(?:的?列表)?", text) or re.fullmatch(
        r"我?(?:已经|都|现在|目前)*鉴定(?:出|过|了)(?:哪些|什么|啥)(?:东西|物品|道具)?了?", text
    ):
        return {"op": "discoveries"}
    if re.fullmatch(
        r"(?:数数|数一数|清点一下|算算)?我?(?:手头|手上|身上|钱包里)还?(?:剩下?|有)多少(?:钱|枚?金币)",
        text,
    ):
        return {"op": "balance"}
    if re.fullmatch(rf"(?:{_SHOW})?(?:我的)?(?:钱包和账单|账单和钱包)", text):
        return {"op": "balance"}
    for op, pattern in _VIEWS.items():
        if re.fullmatch(pattern, text):
            return {"op": op}
    if re.fullmatch(
        rf"(?:{_SHOW})?(?:我)?(?:现在|身上|钱包里|这儿)?还?(?:剩|有)(?:几枚金币|多少钱|多少金币|多少没付清)",
        text,
    ):
        return {"op": "balance"}
    if named := re.fullmatch(
        rf"({_BAG}的?[\u3400-\u9fff]{{1,12}})的(?:物品说明|详情|详细信息)(?:能|可以)?(?:给我|让我)?(?:看一眼|看看|看一下)吗?",
        text,
    ):
        text = "看看" + named[1]
    if re.fullmatch(
        r"(?:查查|算算|看看)?(?:我)?(?:身上|钱包里)?(?:还)?有多少(?:钱|金币)[，,](?:还)?欠(?:店主|店里|商人|老板)多少(?:钱|金币)?",
        text,
    ):
        return {"op": "balance"}
    if inverted := re.fullmatch(
        rf"({_BAG}的?[\u3400-\u9fff]{{1,12}})[，,](?:给我)?{_SHOW}(详情|数量|信息)", text
    ):
        text = "看看" + inverted[1] + "的" + inverted[2]
    detail = _DETAIL.fullmatch(text)
    if detail and not re.search(
        r"不|别|如果|然后|再|或者|还是|怎么|为什么|是否|[拿放取买卖吃喝丢捡]", detail[1]
    ):
        return {"op": "inspect", "target": detail[1]}


# Questions can use the model as a last resort, but permission stays scoped
# to a matching read-only noun. Never treat a how-to question as a command.
_TOPICS = {
    "inventory": "背包|物品栏|行囊|包里|包裹",
    "around": "四周|附近|身边|周围|周边",
    "status": "血|生命|魔力|状态|属性",
    "gear": "穿着|戴着|装备|穿戴",
    "look": "脚下|地面|脚底|这格|这一格",
}


def topic(text):
    if re.search(
        r"怎么|如何|为什么|可以|能否|该|如果|要是|别|不|建议|按键|操作|指令|消耗|要用|[，,；;]", text
    ):
        return None
    if not re.search(r"看|瞧|查|显示|描述|多少|什么|哪些|啥|还剩", text):
        return None
    topics = [op for op, terms in _TOPICS.items() if re.search(terms, text)]
    return topics[0] if len(topics) == 1 else None


def describe(items, target):
    matches = inventory.candidates(items, "inspect", target)
    if not matches:
        return f"背包里没找到符合「{target}」的物品。"

    def line(item):
        slot = "（" + item["slot"] + "）" if item["slot"] else ""
        return f"{item['letter']} · {item['name']} × {item['count']}{slot}"

    return (
        f"背包里有 {sum(i['count'] for i in matches)} 件匹配物品。" + "、".join(map(line, matches)) + "。"
    )


def balance(message):
    """Never infer a zero debt from the wallet or information about another shop."""
    parts = []
    if "Your wallet is empty" in message:
        parts.append("钱包是空的")
    elif wallet := re.search(r"Your wallet contains (\d+) ", message):
        parts.append(f"钱包里有 {wallet[1]} 枚金币")
    if hidden := re.search(r"you have (\d+) .+? stashed away in your pack", message):
        parts.append(f"另有 {hidden[1]} 枚已知的藏金")
    if "no credit or debt in here" in message:
        parts.append("在本店没有余额或欠款")
    if "don't owe any gold here" in message:
        parts.append("在本店没有欠款")
    for name, amount in re.findall(r"You owe (.+?) (\d+) (?:gold pieces?|zorkmids?)\.", message):
        parts.append(f"欠 {name} {amount} 枚金币")
    for amount, shop in re.findall(r"You have (\d+) (?:gold pieces?|zorkmids?) credit at (.+?)\.", message):
        parts.append(f"在 {shop} 有 {amount} 枚金币的余额")
    if not parts:
        return "请查看原版账目。"
    return "。".join(parts) + "。"
