"""Validate the unselected number before using a spoken quantity correction."""

import re
from dataclasses import dataclass

import ground_dialogue as single
import ground_pickup as pile
import ground_words as words
import quantity_edit

# These exclusions also run before any local classifier. The classifier cannot
# authorize inventory operations, another tile, a question or a later turn.
VETO = re.compile(
    r"或|吗|呢|么|咋|怎|是否|能否|可否|如何|为啥|哪|谁|多少|该不|想想|真要|建议|好不好|行不|够不|能不|要不|"
    r"如果|假如|假设|万一|除非|要是|的话|再说|等一下|等下|等会|以后|待会|晚点|下回|下次|稍|过会|过一|"
    r"可能|好像|也许|至少|至多|最少|最多|左右|随便|大约|大概|差不多|几|约莫|大致|以上|以内|超过|一半|分之|半|"
    r"取消|作罢|反悔|停|先别|别急|撤|作废|等等|犹豫|别动|缓缓|算了算了|不要了|想好|再想|不确定|"
    r"翻译|复述|听说|记得|记录|上次|上回|昨天|原话|他|她|别人|队友|有人|建议|让我|说过|说要我|写|告诉|举例|问|"
    r"背包|包里|袋里|袋子里|身上|手上|手里|箱|货架|商店|仓库|隔壁|旁边|那边|另一|楼梯|东边|远处|门口|第|号|"
    r"有钱|买|卖|交给|给你|给我留|自己留|宠物|吃掉|吃了|喝|使用|读|穿|戴|开门|搜索|存档|丢|扔|放回|放下|"
    r"然后|顺便|同时|接着|走到|再去|回合|原版|查看|看看|提示|确认|确定|指令|查询|检查|掏|拿出|付|价格|诅咒"
)
OLD = r"(?:刚刚|刚才|刚|之前|原先|原来|先前|一开始|前面|上面|最开始|本来|原定|起初|起先|先)"
FLOOR = rf"(?:{words.WHERE}|这堆|原地|脚底下)"
REVISION = re.compile(
    r"说错了?|口误|改成|改为|换成|改口|现在|那就|还是|改拿|只[要拿捡]|算错|不对|想了想|应该|重来|重新|其实|更正"
)
CHANGE = r"改成|改为|换成|改到|加到|减到|降到|调到|改拿|改捡|改|换"
DELTA = re.compile(r"再|多|少|加|添|减|扣|增|补")
TOTAL = re.compile(r"总共|加起来|(?:增|减|加|调|改|降)到|改成|改为|总计|一共|凑")
TAKE = re.compile(r"捡|拿|带|拾|取|收|要|改|换|调|加|减|留|剩|多|少|添|扣|凑|增")


@dataclass(frozen=True)
class Pair:
    values: tuple
    clauses: tuple


def parse(text, q):
    s = single.clean(text)
    if not s or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s) or VETO.search(s):
        return None
    matches = list(single.QUANTITY.finditer(s))
    if len(matches) != 2 or not single.compatible(s, q["item"]):
        return None
    values = tuple(single.number(m[1]) for m in matches)
    if not all(values):
        return None
    for noun in words.NOUN.finditer(s):
        if pile.resolve(q["rows"], words.NAMES[noun[0]]) != q["item"]:
            return None
    parts = [
        s[: matches[0].start()],
        s[matches[0].end() : matches[1].start()],
        s[matches[1].end() :],
    ]
    parts = [words.NOUN.sub("", part) for part in parts]
    a, b, c = parts
    if not b or not TAKE.search(s) or re.search("和|以及|还是拿?哪|到处|、", b):
        return None
    if re.search("不够|太多|太少|有点多|有点少", c):
        return None
    if re.search("不要|别|不", s) and not re.search(
        r"不对|不够|不合适|不是|说得不对|说的不对", s
    ):
        return None
    return Pair(values, tuple(parts))


def simple(pair, q):
    """Total or delta following a fully verified old-value clause."""
    a, b, c = pair.clauses
    x, y = pair.values
    if not re.fullmatch(r"(?:吧|啊|啦|就够了?|就行了?|就好|好了|即可|才对)?", c):
        return None
    if re.fullmatch(
        rf"(?:我)?{OLD}(?:我)?(?:说|要|准备|选|想|定|想要|说要)?(?:拿|捡|取|带走)?(?:的|的是|了|是)?",
        a,
    ):
        if x != q["count"]:
            return None
        tail = quantity_edit.PREFIX.sub("", b.lstrip(","))
        if re.fullmatch(r"(?:多|再多|再)(?:拿|捡|取|加|添|带)", tail):
            return "more", y
        if re.fullmatch(r"(?:少|再少|再)(?:拿|捡|取|减|扣|带)", tail):
            return "less", y
        if re.fullmatch(
            rf"(?:{CHANGE})?(?:拿|捡|取|要|带走)?", tail
        ) and REVISION.search(b):
            return "move", y
    if (
        re.fullmatch(rf"{FLOOR}(?:一共|总共|共有|共|还有|有|那|这|的)?", a)
        and x == q["item"].count
    ):
        if re.fullmatch(r"(?:里|中|里头)?的?,?(?:我)?(?:只|就)?(?:留|留下|留着)", b):
            return "keep", y
        if re.fullmatch(r"(?:里|中|里头)?的?,?(?:我)?(?:只|就)?(?:捡|拿|要|带走)", b):
            return "move", y
    return None


def verify(pair, q, index, role):
    """Guard the ignored value and directional arithmetic independently."""
    if (
        type(index) != int
        or index not in (0, 1)
        or role not in ("move", "keep", "more", "less")
    ):
        return None
    old, total = q["count"], q["item"].count
    a, b, c = pair.clauses
    n, other = pair.values[index], pair.values[1 - index]
    action = b if index else a
    if index:
        floor = bool(re.search(FLOOR, a)) and not re.search("留|剩", a)
        reference = bool(
            re.search(OLD, a) or re.search("原定|原数|说的|想拿|准备|刚报", a)
        )
        correction = bool(re.search("说错|口误|不对|不是", a + b))
        if floor:
            if other != total or not re.search("拿|捡|取|要|收|留|剩|带|改", b):
                return None
        elif reference or re.search(CHANGE + "|再|多|少|减|加|扣", b):
            if (
                other != old
                or re.search("加到|增至", b)
                and n <= old
                or re.search("减到|降到", b)
                and n >= old
            ):
                return None
        elif not correction:
            return None
        if (
            not correction
            and not floor
            and not (REVISION.search(b) or DELTA.search(b) or re.search("留|剩", b))
        ):
            return None
        if re.search(r"说错|不对|还是|不要|再", c):
            return None
    else:
        # A trailing reference must name its owner. Plain alternatives and
        # competing instructions are not evidence for the first number.
        if re.search(OLD, b):
            if other != old:
                return None
        elif re.search(FLOOR, b) and not re.search("留|剩", b):
            if other != total:
                return None
        else:
            return None
        if not TAKE.search(a) or REVISION.search(c) or DELTA.search(c):
            return None
    if re.search("留|剩", action) and role != "keep":
        return None
    if role == "keep" and not re.search("留|剩", action):
        return None
    if role in ("more", "less") and (TOTAL.search(action) or not DELTA.search(action)):
        return None
    if (
        role == "move"
        and re.search("多拿|少拿|再拿|再捡|再加|再减|加上|减掉", action)
        and not TOTAL.search(action)
    ):
        return None
    if (
        role == "more"
        and re.search("少|减|扣", action)
        or role == "less"
        and re.search("多|加|添|增", action)
    ):
        return None
    return role, n


def propose(game, text, q):
    pair = game.clock.measure("parse_ms", parse, text, q)
    if not pair:
        return None
    result = game.clock.measure("parse_ms", simple, pair, q)
    if result:
        return result
    head = game.ground_slot_filter
    if not head:
        return None
    try:
        game.intent["slot_model"] = True
        index, role, score = game.clock.measure("model_ms", head, text)
        if not head.threshold <= score <= 1:
            return None
        return game.clock.measure("parse_ms", verify, pair, q, index, role)
    except Exception as exc:
        game.intent["error"] = type(exc).__name__
        return None
