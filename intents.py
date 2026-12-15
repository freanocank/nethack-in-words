"""Conservative, context-free Chinese commands. Never resolve items or send keys."""

import re

import queries
import sacks

_DIRECTIONS = {
    "左上": "nw",
    "右上": "ne",
    "左下": "sw",
    "右下": "se",
    "西北": "nw",
    "东北": "ne",
    "西南": "sw",
    "东南": "se",
    "上": "n",
    "下": "s",
    "左": "w",
    "右": "e",
    "北": "n",
    "南": "s",
    "西": "w",
    "东": "e",
}
_DIR = (
    r"(?:朝着|朝|往|向|去)?(?:我)?(?:正(?=[东西南北]))?("
    + "|".join(_DIRECTIONS)
    + r")(?:方向|手边|方|边|面|角|侧)?"
)
_KEY = r"(?:用|使用|拿)(?:(?:背包|包)里的?)?((?:万能)?钥匙)"
_DOOR = _DIR + r"的?(?:[这那]扇)?(?:房门|大门|门)"
_UNLOCK = (
    _KEY + r"(?:给|把|将|对)?" + _DOOR + r"(?:解锁|开锁)",
    _KEY + r"解锁" + _DOOR,
    _KEY + r"(?:解开|打开|开)(?:一下)?" + _DOOR + r"的?锁",
    _KEY + r"(?:把|将)" + _DOOR + r"的?锁(?:解开|打开)",
)
# These prefixes describe an existing situation. A second action, a
# conditional, or a generic clause before a comma must never be discarded.
_STAIRS = re.compile(
    r"(?:(?:我)?(?:已经|现在|正|就)*(?:站在|站到|踩在)(?:上行|下行)?(?:楼梯|台阶)(?:上|口)?了?"
    r"|(?:上行|下行)?(?:楼梯|台阶)(?:就)?在(?:我)?脚(?:底)?下)[，,]?"
    r"(?:请|帮我|直接)?(?P<step>上楼梯?|下楼梯?|(?:去|到|回)[上下]一层)"
)
_STAIR_LOCATION = re.compile(
    r"(?:我)?脚(?:底)?下(?:就?是|有)(?:一[段个道])?(?P<way>[上下])行(?:台阶|楼梯)[，,](?:直接|现在)?(?P=way)(?:去|楼梯?)"
)
_FLOOR_MENU = re.compile(
    r"(?:打开|进入|调出)(?:(?:这家)?(?:商店|店铺|店)里)?(?:我)?(?:脚底?下|地上)的?(?:[这那][个只])?"
    r"(?:箱子?|宝箱|盒子|容器|袋子|麻袋)的?菜单(?:[，,]?(?:接下来|剩下的)?(?:让)?我自己选)?"
)
_PREFIX = re.compile(
    r"^(?:(?:我)?(?:身上|背包里|包里|手上)的|(?:目前|现在)?(?:穿着|戴着|佩戴着|装备着)的|[这那一][个件把只瓶卷张块份枚条双根面顶颗本柄支套])+(?=[\u3400-\u9fff])"
)
_NUM = r"([0-9零〇一二两三四五六七八九十百千万几半]+)"
_UNIT = r"[个件把只瓶卷张块份枚条双根面顶颗本袋柄支套]"
_DEMONSTRATIVE = re.compile(r"^[这那](?:" + _UNIT + r"|[些堆组摞叠])")
_COUNTED = re.compile(r"(?:(?:我)?(?:身上|背包里|包里)的?)?" + _NUM + _UNIT + r"\s*(.+)")
_AMOUNT = re.compile(_NUM + r"|部分|一些|一点|少量|若干|[０-９]")
_NUMBERS = ("零 一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十").split()
_VIEW = r"(?:打开|检查|查看|看看|看|瞧瞧|瞅瞅|显示|列出|翻翻|查查|查)?(?:一下)?(?:我的|身上的|当前的?)?"
_WHAT = r"(?:都?有(?:些|点|哪)?(?:什么|啥|哪些)(?:东西|物品|道具)?|装了什么|有哪些(?:东西|物品|道具)?)?"
_SIMPLE = {
    "inventory": _VIEW
    + r"(?:自己|我)?(?:贝?背包|包裹|物品栏?|道具栏?|行囊|背囊|包|库存|身上|装备栏)(?:里(?:面)?|中)?(?:都?带了些?(?:什么|啥)(?:东西)?|"
    + _WHAT
    + ")",
    "gear": _VIEW + r"(?:身上|我)?(?:现在|目前)?(?:都?有些?什么|穿着什么|穿着的?|佩戴的?|身上的)?装备",
    "look": _VIEW + r"(?:脚下|地上|地面|这里|当前位置|所在位置|当前格子)(?:的东西|的物品)?" + _WHAT,
    "status": _VIEW + r"(?:角色|人物|状态|属性|血量|生命值|面板|角色状态|角色属性|人物属性)",
    "history": r"(?:翻一下|翻开)?"
    + _VIEW
    + r"(?:历史|消息|消息记录|游戏记录|历史消息|输入历史|指令历史|上条消息)",
    "discoveries": _VIEW + r"(?:发现|已(?:发现|鉴定)物品(?:的?列表)?|发现列表)",
    "help": r"帮助|指令|命令|操作说明|怎么操作|怎么玩|help|\?",
    "ascend": r"(?:往上|向上)?(?:去上一层|回上一层|上楼梯?|上台阶|上去一层|爬上楼梯|走上楼梯|上层|上一层|上楼去)",
    "descend": r"(?:往下|向下)?(?:去下一层|到下一层|下楼梯?|下台阶|下去一层|爬下楼梯|走下楼梯|下层|下一层|下楼去)",
    "save": r"(?:存档|保存|存盘)(?:游戏|进度|当前游戏)?(?:并且?退出(?:游戏)?|退出(?:游戏)?)?|存一下档",
    "cancel": r"取消|返回|关闭|关闭菜单|返回游戏|退出菜单|算了|esc",
    "more": r"继续|下页|下一页|翻页|继续阅读|空格|回车",
    "yes": r"是的?|好(?:的)?|确认|确认提交|确定|同意|可以|yes",
    "no": r"否|不是|不要|不|不用了?|拒绝|no",
    "pickup": r"拾取|捡起|捡|拾|捡东西|捡起来|拿起来|(?:捡起?|拾取|拿起)(?:脚下|地上)(?:的)?(?:物品|东西|道具)?",
    "loot": r"(?:打开|开|搜刮|搜查|翻找|翻|查看)(?:(?:脚底?下|地上)的?(?:[这那][个只])?)?(?:箱子?|宝箱|盒子|容器)|搜刮",
    "engrave": r"刻字|刻写|写字|在地上写字|在地上刻字",
    "pray": r"祈祷|祷告|向神祈祷",
    "pay": r"(?:(?:跟|向|和|给)(?:店主|老板|商人))?(?:支付|付款|付钱|买单|结账|交钱)",
    "swap": r"切换武器|交换武器|换武器|切换主副手|交换主副手",
    "jump": r"跳|跳跃",
    "sit": r"坐|坐下|坐下来",
    "wipe": r"擦脸|擦擦脸|擦拭脸部",
    "turn": r"超度|驱散亡灵|驱逐亡灵",
    "travel": r"旅行|自动寻路|寻路",
}
_DIRECTED = {
    "open": (r"打开|推开|开", r"门|房门|大门"),
    "close": (r"关上|关闭|合上|关掉|关严实了?|关严|关", r"门|房门|大门"),
    "kick": (r"踢开|踹开|踢一脚|踹一脚|踢|踹", r"门|房门|大门"),
    "untrap": (r"解除|拆除|排除|检查|拆", r"陷阱"),
    "talk": (r"交谈|对话|聊天|讲话|说话", r"人|商人|店主|怪物|宠物"),
    "ride": (r"骑上|骑乘|骑", r"马|坐骑|宠物"),
}
# Longest verb first within an action. Keep the object for the inventory resolver.
_ITEMS = {
    "takeoff": r"脱下来|脱下|脱掉|脱了|脱|卸下来|卸下|卸掉|取下来|取下|摘下来|摘下|摘掉|摘了|摘",
    "puton": r"佩戴上|佩戴|戴上|戴好|戴",
    "wear": r"穿戴上|穿戴|穿上|穿好|装备上|装备|穿",
    "wield": r"手持|握住|拿在手里|挥舞|持握|拿起|装备到主手",
    "apply": r"使用|利用|用",
    "eat": r"吃掉|吃下|吃点|吃个|进食|吃|食用",
    "drink": r"喝掉|喝下|喝点|喝|饮用|饮|灌",
    "read": r"阅读|读一下|读|念",
    "zap": r"挥动|释放魔杖|使用魔杖施法|激发|发射",
    "throw": r"投掷|扔出|抛出|投出|扔",
    "drop": r"扔掉|扔下|丢弃|丢掉|丢下|放下|放到地上|放在地上|丢",
    "name": r"命名|起名|取名",
    "cast": r"施放|施展|施法|释放",
    "dip": r"浸泡|浸入|蘸取|蘸",
    "offer": r"献祭|献上|供奉",
    "rub": r"摩擦|擦拭|擦擦|揉搓",
    "tip": r"倒空|倒出|倾倒",
    "pickup": r"捡起来|捡起|拾取|捡|拾",
}
_VERBS = sorted(
    ((v, op) for op, expr in _ITEMS.items() for v in expr.split("|")),
    key=lambda pair: len(pair[0]),
    reverse=True,
)
_JEWEL = re.compile(
    r"戒指|指环|项链|护身符|吊坠|首饰|饰品|眼罩|眼镜|毛巾|\b(?:ring|amulet|blindfold|lenses|towel)\b", re.I
)
_ARMOR = re.compile(
    r"头盔|帽|手套|靴|盾|盔甲|护甲|衣服|披风|斗篷|\b(?:helmet|helm|gloves|shield|boots)\b", re.I
)

# These modifiers can hide an unresolved reference. Only remove them from
# a fully named object, retaining visible qualifiers for inventory matching.
_CARRIED = r"我?(?:背包里|包里|身上)的?"
_RECENT = r"我?刚(?:捡|拾)(?:到|起来?|取|回来|来)?的"
_FOOD = r"(?:压缩|内脏)?口粮|干粮|苹果|橙子|梨|香蕉|胡萝卜|幸运饼干|煎饼|奶油派|精灵薄饼|甜瓜|罐头|糖果棒|蛋"
_READABLE = r"(?:(?:旧|厚厚|空白|光明|治疗|鉴定|传送|魔法地图)的?)?(?:法术书|魔法书|书|卷轴)"
_ACCESSORY = r"(?:(?:金|银|铜|玉|翡翠|黄铜|白金|钻石|象牙|红宝石|防护|隐身)的?)?(?:戒指|指环|项链|护身符)"
_LAMP = r"魔灯|魔法灯|油灯|黄铜提灯|提灯|灯"
_BLESSING = r"(?:(?:祝福|未诅咒|被诅咒)的?)?"


def _named_request(text):
    """Require a named item in either verb-first or 把/将 order. No bare references."""
    if re.search(r"刚[捡拾]", text):
        op, verb = "read", r"(?:阅读|读|念)(?:一下)?"
        noun = rf"{_RECENT}(?:[这那][本张卷个])?({_BLESSING}(?:{_READABLE}))"
    elif re.search(rf"{_CARRIED}(?:[这那]|{_NUM}{_UNIT})", text) and re.search(r"吃|食用", text):
        op, verb = "eat", r"(?:吃掉|吃下|吃|食用)"
        noun = rf"{_CARRIED}[这那一][个颗块份]({_BLESSING}(?:{_FOOD}))"
    elif re.search(r"戴.*试试", text):
        op, verb = "puton", r"(?:佩戴|戴)[上好]"
        noun = rf"(?:{_CARRIED})?(?:[这那][个枚条])?({_BLESSING}(?:{_ACCESSORY}))"
        text = re.sub(r"试试看?$", "", text)
    elif text == "擦" or re.search(r"(?<![摩擦])擦(?:一下|一擦)", text):
        op, verb = "rub", r"擦(?:一下|一擦)"
        noun = rf"(?:{_CARRIED})?(?:[这那][盏个])?({_BLESSING}(?:{_LAMP}))"
    else:
        return None
    match = re.fullmatch(verb + noun, text) or re.fullmatch(r"(?:把|将)" + noun + verb, text)
    return {"op": op, "target": match[1]} if match else {"op": "unsafe"}


def _repeat(op, value, **kwargs):
    value = (value or "一").replace("两", "二")
    count = int(value) if value.isdecimal() else (_NUMBERS.index(value) if value in _NUMBERS else 0)
    if not 1 <= count <= 20:
        return {"op": "unsafe"}
    return {"op": op, "count": count, **kwargs}


# Accept a single statement about the current situation before a command.
# Never discard an arbitrary clause merely because the next one parses.
_BACKGROUND = re.compile(
    r"(?:我(?:的)?|这|这里|这儿|现在|这地方|这面|这个|这扇|这条|这间)?"
    r"(?:(?:背包|包里|包|行囊|东西|负重|背着|身上|肚子|体力|血量|路|风|房间?|墙壁?|门|走廊|地面|伤口)?"
    r"(?:看起来|看着|感觉|好像|已经|实在|又|有点儿?|有些|太|好|很|挺|真|比较|特别|快){0,3}"
    r"(?:沉|重|满|乱|挤|空|饿|渴|累|冷|热|疼|痛|低|少|暗|黑|危险|可疑|奇怪|安静|安全|大|小)"
    r"|刚(?:进|进了|到了?|来到)(?:这[个间层]?|新)?(?:屋子?|房间|房|楼层|地方|商店|店里|地城)"
    r"|(?:这层|这一层|这里|这间房)?(?:已经|都)?(?:逛|探|搜|探索)完"
    r"|(?:受伤|迷路|超重|负重过高|赶路要紧|赶时间|想轻装上阵|站稳|准备好|到门口|到楼梯口)"
    r"|(?:刚才|刚刚)?(?:那|这)一下(?:真|好|挺|很|有点)?(?:疼|痛|重)"
    r"|(?:想|要)?(?:确认|核对)(?:一下|个)(?:情况|事|事情)|借过一下)"
    r"(?:了|的|啦|啊|了点)?"
)
# Location, visible condition, or cost. Constrain both the subject and
# predicate so an unrelated action or a condition cannot be stripped.
_SCENE = re.compile(
    r"(?:我(?:现在|就)?(?:站|正站|人)?在(?:走廊|过道|门口|房间|店|商店|地上|楼梯口|通道|墙边)(?:里|外|上|旁边|正中间|中间)?"
    r"|(?:[这那个扇面堵家条只间道块边左右上下东南西北正]{0,6})"
    r"(?:房间|屋|走廊|地面|店|门|墙|出口|入口|楼梯|怪物|宠物|猫|狗|老鼠|血|生命|魔力|体力|背包|行囊|包|口粮|卷轴|石头|药水|钱|金币)"
    r"(?:里|外|后面|旁边|的东西|离我|背着|带|看起来|看上去|看着|像是|好像|应该|似乎|快|已经|还|都|真|太|有点|很){0,4}"
    r"(?:贵|重|沉|低|少|多|满|占地方|见底|卡住|坏了|足够|够|远|近|黑漆漆|空|"
    r"有(?:声音|响动|暗门|陷阱|动静)|在(?:地图)?(?:[左右上下东南西北]{1,2}[边面方角]?|外面|里面|附近|门口)))"
    r"(?:的|了|啦)?"
)


def request_after_background(text):
    if not text or not text.isprintable() or len(text) > 160:
        return None
    clauses = re.split(r"[，,]", text)
    if len(clauses) != 2:
        return None
    scene = clauses[0].strip()
    if not (_BACKGROUND.fullmatch(scene) or _SCENE.fullmatch(scene)):
        return None
    request = clauses[1].strip()
    if not request or re.search(r"^(?:再|然后|接着|并|顺便|如果|要是|否则|或者|还是)", request):
        return None
    return request


def has_amount(text):
    return bool(_AMOUNT.search(text))


def _item(op, target, verb, direction=None):
    target = target.strip()
    # Keep explicit amounts intact. Whole-stack words may only modify a
    # named object and cannot be used to turn a partial request into a drop.
    if target and op in ("pickup", "drop"):
        if op == "pickup":
            target = re.sub(r"^(?:脚下|地上|脚边)的", "", target)
        if op == "drop" and target.endswith(("全", "都", "全部", "全都")):
            if has_amount(target):
                return {"op": "unsafe"}
            target = re.sub(r"(?:全都|全部|全|都)$", "", target)
        if _DEMONSTRATIVE.match(target):
            if has_amount(target):
                return {"op": "unsafe"}
            target = _DEMONSTRATIVE.sub("", target)
        if not target or re.search(r"这|那|它|剩下|少许|其余|一部分|^些|^点|^全|^都|^东西$|^物品$", target):
            return {"op": "unsafe"}
    if target and op == "eat":
        target = re.sub(r"(?:垫垫(?:肚子)?|充饥|对付(?:一下)?)$", "", target)
        target = re.sub(r"^[块份颗]", "", target)
        if not target or re.search(r"垫垫|对付|充饥|^它", target):
            return {"op": "unsafe"}
    if (
        re.fullmatch(r"(?:刚才|之前|上次|刚刚)?(?:那个|这个|它|那件|这件|这些|那些|那一个|这一个)", target)
        or re.fullmatch(
            r"(?:我|身上|背包里|包里|手上|现在|目前|穿着|戴着|装备着|的|[这那一]" + _UNIT + r")+", target
        )
        or re.search(
            r"或者|还是|以及|还有|和|或|并|再|然后|接着|顺便|所有|全部|随便|任意|\bor\b|\band\b",
            target,
            re.I,
        )
        or re.search(
            r"存档|保存退出|吃掉|喝掉|扔掉|穿上|脱下|换上|换成|换掉|戴上|摘下|捡起|放下|开门|关门|搜索|往[上下左右]|向[上下左右]",
            target,
        )
        or re.search(r"[^\w +\-\'().]", target)
    ):
        return {"op": "unsafe"}
    if op in ("drop", "pickup") and has_amount(target):
        counted = _COUNTED.fullmatch(target)
        if op != "drop" or direction or not counted or has_amount(counted[2]):
            return {"op": "unsafe"}
        return _repeat("drop_some", counted[1], target=counted[2])
    if op == "takeoff":
        target = re.sub(r"^(?:我)?头上(?:戴着?)?的(?=(?:[这那一]顶)?(?:软呢帽|帽子|头盔)$)", "", target)
        target = re.sub(r"^(?:脚上|头上|手上|外头|外面|外层)的?(?=[这那一][双顶只件])", "", target)
    if op in ("takeoff", "wear", "puton", "eat", "drink", "read", "drop", "apply", "throw"):
        target = _PREFIX.sub("", target)
        if op == "takeoff":
            target = re.sub(r"^(?:我)?(?:戴|套)在(?=[左右]手)", "", target)
    if op == "takeoff" and (
        _JEWEL.search(target) or (verb.startswith(("摘", "取")) and not _ARMOR.search(target))
    ):
        op = "remove"
    if op in ("puton", "wear"):
        if _JEWEL.search(target):
            op = "puton"
        elif _ARMOR.search(target):
            op = "wear"
        elif verb.startswith("装备") and re.search(
            r"剑|刀|斧|锤|弓|矛|匕首|武器|\b(?:sword|dagger|axe|bow|spear)\b", target, re.I
        ):
            op = "wield"
    if op == "apply" and re.search(r"魔杖|法杖|\bwand\b", target, re.I):
        op = "zap"
    result = {"op": op, "target": target}
    if direction:
        if op not in ("throw", "zap", "apply", "cast"):
            return {"op": "unsafe"}
        result["direction"] = direction
    return result


def parse(text: str) -> dict:
    """Parse a single request. The caller checks game prompts and item matches."""
    if not isinstance(text, str) or not text.strip():
        return {"op": "unknown"}
    if len(text) > 160 or re.search(r"[\x00-\x1f\x7f]", text):
        return {"op": "unsafe"}
    text = text.strip().rstrip("。！!").strip()
    if text in ("?", "？"):
        return {"op": "help"}
    question = text.endswith(("?", "？"))
    text = text.rstrip("?？").strip()
    if not question and re.fullmatch(
        r"我(?:已经)?决定了[，,]\s*(?:现在就|马上|立刻)(?:向神)?(?:祈祷|祷告)(?:一次)?", text
    ):
        return {"op": "pray"}
    text = re.sub(r"^(?:麻烦你?|请你?|帮我|帮忙|给我|我想要?|我要|我来|让我|先|再|随手)+", "", text).strip()
    text = re.sub(r"(?:一下)?(?:吧|啊|呀|啦|呗)$|一下$", "", text).strip()
    if text.endswith("来着"):
        text, question = text[:-2], True
    compact = re.sub(r"\s+", "", text)
    # Only remove a complete description of an existing condition if the
    # remaining clause explicitly asks for a compatible single action.
    if not question and (
        meal := re.fullmatch(
            r"(?:我)?(?:肚子)?(?:有点|很|太)?(?:饿|渴)了?[，,]((?:吃|啃|喝)(?:点|个|一[个份瓶口])?[\u3400-\u9fff]{1,12})",
            compact,
        )
    ):
        text = compact = re.sub(r"(?:垫垫(?:肚子)?|充饥|解渴)$", "", meal[1]).replace("啃", "吃", 1)
    if not question and (
        consume := re.fullmatch(
            r"(?:[这那]一?[瓶个份块张卷])([\u3400-\u9fff]{1,10})[，,](喝|吃|读)(?:掉|了)?它", compact
        )
    ):
        if re.fullmatch(
            r"[^不别再吃喝读拿放捡丢扔后或和]{0,6}(?:药水|药剂|果汁|苹果|口粮|卷轴)", consume[1]
        ):
            text = compact = consume[2] + consume[1]
    if not question and (
        search := re.fullmatch(
            r"(?:(?:就?在(?:这儿|这里|原地)|原地)?再?(?:仔细)?(?:搜|搜索|搜寻)|(?:在)?原地(?:仔细)?找找)上?"
            + _NUM + r"(?:下|次|遍)", compact
        )
    ):
        return _repeat("search", search[1])
    if not question and re.fullmatch(
        r"(?:(?:今天|这次|这局|先)(?:就)?到这(?:里|儿)|今天先玩到这)[，,](?:存档|保存|存盘)(?:并?退出)?",
        compact,
    ):
        return {"op": "save"}
    if not question and re.fullmatch(
        r"(?:搜索|搜|找)(?:一下)?(?:周围|附近|四周)?有没有(?:暗门|密门|陷阱)", compact
    ):
        return _repeat("search", None)
    if bag := sacks.parse(compact):
        return {"op": "info"} if question and bag["op"] != "sack_contents" else bag
    if read_only := queries.parse(re.sub(r"^调出(?=角色|人物|属性|状态)", "查看", compact)):
        return read_only
    if not question:
        text = re.sub(r"^快(?=把|将|开门|关门)", "", text)
        text = re.sub(r"^(?:在脚(?:边|下)|就地|在这里|在这儿)(?=放下|丢下|扔掉)", "", text)
        text = re.sub(r"^(?:我先|咱们?|就)(?=上楼|下楼|原地|在原地|穿上|脱下)", "", text)
        text = re.sub(r"^在原地(?=等|休息)", "原地", text)
        compact = re.sub(r"\s+", "", text)
    if not question and (at_stairs := _STAIR_LOCATION.fullmatch(compact)):
        return {"op": "ascend" if at_stairs["way"] == "上" else "descend"}
    if _FLOOR_MENU.fullmatch(compact) or re.fullmatch(
        r"(?:把|将)?(?:脚底?下|地上)的?(?:[这那][个只])?(?:箱子?|宝箱|盒子|容器|袋子|麻袋)的?菜单(?:调出|调出来|打开)",
        compact,
    ):
        return {"op": "info" if question else "loot"}
    if stairs := _STAIRS.fullmatch(compact):
        if question:
            return {"op": "info"}
        return {"op": "ascend" if "上" in stairs["step"] else "descend"}
    if not question and re.fullmatch(
        r"(?:站着|原地)不动(?:等|等待|休息)" + _NUM + r"(?:个?回合|轮)", compact
    ):
        compact = compact[4:]
    if not question and re.fullmatch(
        r"(?:把|将)(?:脚下|地上)的(?:东西|物品)(?:放|收|装)进(?:背包|包)里", compact
    ):
        return {"op": "pickup"}
    for op, pattern in _SIMPLE.items():
        if re.fullmatch(pattern, compact, re.I):
            if question and op not in {"help", "inventory", "look", "status", "history", "discoveries"}:
                return {"op": "info"}
            return {"op": op}
    if compact == "原地不动" and not question:
        return _repeat("wait", None)
    if re.search(r"(?:脱|卸|摘|取下|穿|戴|放下|丢掉|扔掉).*换(?:成|上|下|掉|一)", compact):
        return {"op": "unsafe"}
    if re.search(
        r"不|别|勿|禁止|只有|除非|才(?:去|吃|喝|下|上|穿|戴)|取消|先停|等等再|没(?:想|要|打算|说|让|准备)|暂缓|不用|不要|还未|假使|除非|假若|假设|如果|假如|假设|的话|要是|可能|似乎|也许|试想|或许|万一|然后|接着|后就|之后|完就|随即|再|并且|同时|顺便|或者|还是|算了|反悔|说错|改成|改为|等等看|[，,；;。！!、&|/]",
        compact,
    ):
        return {"op": "unsafe"}
    if question or re.search(
        r"[?？]|怎么|怎样|咋|如何|为什么|什么|啥|哪[个里些]|可否|要不要|该不该|是否应该|我该|会发生|有没有|打听|能否|可以吗|会怎样|吗|么$|呢$|是否|攻略|建议",
        compact,
    ):
        return {"op": "info"}
    # Unresolved references and menu operations are outside the model's action set.
    if re.search(
        r"刚才|上次|上一个|同上|刚刚|那玩意|某个|任选|随便(?!聊)|任意|全选|翻页|提交|先前|前面那个|(?:^|把|将)它(?:$|给|吃|喝|弄|丢|扔)",
        compact,
    ):
        return {"op": "unsafe"}
    if named := _named_request(compact):
        return named
    # A key starts NetHack's own lock/unlock prompt. Never infer a normal
    # door action from an incomplete request or answer that prompt here.
    if re.search(r"锁(?!子甲|器)", compact) or ("门" in compact and re.search(r"钥匙|开锁器", compact)):
        for pattern in _UNLOCK:
            if match := re.fullmatch(pattern, compact):
                return {"op": "apply", "target": match[1], "direction": _DIRECTIONS[match[2]]}
        return {"op": "unsafe"}
    match = re.fullmatch(
        r"(?:走|移动|前进)?"
        + _DIR
        + r"(?:走上(?=[123456789一二三四五六七八九十两])|走|移动|移|前进|挪|迈|去(?=.+格))?(?:"
        + _NUM
        + r"(?:步|格|个格子|格子)?)?(?:就停|就好|就行)?",
        compact,
    )
    if match:
        return _repeat("move", match[2], direction=_DIRECTIONS[match[1]])
    for op, action in [
        (
            "wait",
            r"等待|等|休息|原地等待|原地等|原地休息|(?:原地|站着)?歇(?:上(?=[一二两三四五六七八九十0-9]))?|发呆|跳过",
        ),
        ("search", r"搜寻|搜索|搜|寻找|找"),
    ]:
        extra = r"(?:周围|附近|四周)?(?:的?(?:暗门|隐藏门|密门|陷阱))?" if op == "search" else ""
        match = re.fullmatch(
            "(?:" + action + ")" + extra + "(?:" + _NUM + r"(?:次|回合|个回合|轮|下|遍)?)?(?:就停|就好)?",
            compact,
        )
        if match:
            return _repeat(op, match[1])
    # Counts can precede the search target as well as follow it.
    if found := re.fullmatch(
        r"(?:在)?(?:原地|这里|附近|四周)?(?:搜寻|搜索|搜|找|找找)"
        + _NUM
        + r"(?:次|回合|轮|下|遍)(?:暗门|隐藏门|密门|陷阱)",
        compact,
    ):
        return _repeat("search", found[1])
    if compact.endswith("门带上"):
        compact = compact[:-2] + "关上"
    for op, (verbs, objects) in _DIRECTED.items():
        if compact in ("开", "关") or (op == "untrap" and "陷阱" not in compact):
            continue
        if op in ("open", "close"):
            objects = rf"(?:[这那]?[扇道])?(?:{objects})"
        verb = f"(?:{verbs})"
        obj = f"(?:{objects})?"
        location = f"(?:{_DIR}的?)?"
        for form in (
            verb + r"(?:一下)?" + location + obj,
            r"(?:跟|和|对|把|将)?" + location + obj + verb,
            _DIR + verb + obj,
        ):
            match = re.fullmatch(form, compact)
            if match:
                if match[1]:
                    return {"op": op, "direction": _DIRECTIONS[match[1]]}
                return {"op": op}
    if re.search(r"[上下左右东南西北](?:走|移动).*?[上下左右东南西北]", compact):
        return {"op": "unsafe"}
    direction = None
    match = re.match(r"(?:向|往|朝)" + _DIR, text)
    if match:
        direction = _DIRECTIONS[match[1]]
        text = text[match.end() :].strip()
    if re.match(r"(?:扔|投|抛)向", text):
        return {"op": "unsafe"}
    # A hand describes how to rub an object. It isn't the item to apply.
    if re.match(r"用手(?:指|掌)?(?:摩擦|揉|搓|蹭|擦)", text):
        return {"op": "unknown"}
    # Only a counted object explicitly left at the player's feet is a drop.
    if not direction and (ground := re.fullmatch(r"扔(.+?)在(?:地上|脚下|脚边)", compact)):
        if _COUNTED.fullmatch(ground[1]):
            return _item("drop", ground[1], "放下")
        return {"op": "unsafe"}
    if not direction and (ground := re.fullmatch(
        r"(?:把|将)(.+?)搁(?:在|到)?(?:地上|脚下|脚边)", compact
    )):
        if _COUNTED.fullmatch(ground[1]):
            return _item("drop", ground[1], "放下")
        return {"op": "unsafe"}
    if not direction and (hat := re.fullmatch(
        r"(?:重新戴上((?:[这那一]顶)?(?:软呢帽|帽子|头盔))|(?:把|将)((?:[这那一]顶)?(?:软呢帽|帽子|头盔))重新戴上)", compact
    )):
        return _item("wear", hat[1] or hat[2], "戴上")
    if text.startswith("拿起") and text.endswith("用"):
        return _item("apply", text[2:-1], "用", direction)
    for verb, op in _VERBS:
        if text.startswith(verb):
            target = re.sub(r"^\s*(?:一下)?", "", text[len(verb) :])
            return _item(op, target, verb, direction)
        if text.startswith(("把", "将")) and text.endswith(verb):
            return _item(op, text[1 : -len(verb)].removesuffix("给我"), verb, direction)
        if op == "takeoff" and text.endswith(verb):
            noun = text[: -len(verb)].removesuffix("先")
            if re.fullmatch(r"(?:[左右]手的?)?(?:戒指|指环|头盔|斗篷|盾牌|手套|靴子)", noun):
                return _item(op, noun, verb, direction)
    return {"op": "unknown"}
