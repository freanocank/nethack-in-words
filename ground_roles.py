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
    r"没|听|聊天|提醒|记下|提到|发言|转告|复读|告诉|叫你|叫我|觉得|差点|打比方|模拟|好还是|都行|两种|是不是|同意|试一下|聊天框|快要|之后|等到|等我|打算等|再留|再剩|给它|给我的|喂|负重|(?<![捡拿取带收拾拣])走[0-9一二三四五六七八九十两]|去掉不了|"
    r"或|吗|呢|么|咋|怎|是否|能否|可否|如何|为啥|哪|谁|多少|该不|想想|真要|建议|好不好|行不|够不|能不|要不|"
    r"如果|假如|假设|万一|除非|要是|的话|再说|等一下|等下|等会|以后|待会|晚点|下回|下次|稍|过会|过一|"
    r"可能|好像|也许|至少|至多|最少|最多|左右|随便|大约|大概|差不多|几|约莫|大致|以上|以内|超过|一半|分之|半|"
    r"取消|作罢|反悔|停|先别|别急|撤|作废|等等|犹豫|别动|缓缓|算了算了|不要了|想好|再想|不确定|"
    r"翻译|复述|听说|记得|记录|上次|上回|昨天|原话|(?<!其)他|她|别人|队友|有人|建议|让我|说过|说要我|写|告诉|举例|问|"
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
    if re.search(r"(?:拿|捡|取|拾|收|带)(?:过|走了|了)$", a):
        return None
    if (re.search("加到|增至|升到", b) and values[1] <= q["count"]) or (
        re.search("减到|减成|降到|减至", b) and values[1] >= q["count"]
    ):
        return None
    if not b or not TAKE.search(s) or re.search("和|以及|还是拿?哪|到处|、", b):
        return None
    if re.search("不够|太多|太少|有点多|有点少", c):
        return None
    if re.search(
        "别|不",
        re.sub("不对|不够|不合适|不是|说得不对|说的不对|别的|别捡$|别动$", "", s),
    ):
        return None
    return Pair(values, tuple(parts))


# Each clause must stand on its own. The same arithmetic must give the
# proposed amount from *both* parts; an inconsistency blocks model fallback.
SCOPE = rf"(?:{FLOOR}那堆|{FLOOR}|这儿|原地|这)"
DEPART = (
    r"(?:捡起来|捡走|捡起|捡掉|捡|拾取|拿上|拿走|拿|带上|带走|带|取走|取|收走|收|要)"
)
TAIL = r"(?:了|啊|呀|吧|啦|哈|哦|就好|就够了?|够了|即可|好了|就行了?|正好|就成){0,2}"
FILL = rf"(?:我|给我|给地上|我要|只|就|想|把|先|直接|现在|改成|改为|其余|剩下的?|另外|其中|最后|也|照旧|都|全|{SCOPE})"
CHANGE_TO = r"(?:总共|合计|合共|加起来|合起来|凑够|凑到|凑成|让它变|一共|总数(?:改成|是|要)?|总计|共)"


def amount_role(s):
    s = re.sub(rf"{TAIL}$", "", s)
    s = re.sub(rf"^{FILL}{{0,4}}", "", s)
    if re.fullmatch(
        rf"(?:(?:{CHANGE_TO})?{DEPART}(?:另外|其余|剩下的?)?#(?:走|起来|回去)?|{CHANGE_TO}#|#(?:我)?(?:全|都)?{DEPART}(?:身上)?)",
        s,
    ):
        return "move"
    if re.fullmatch(
        rf"(?:(?:保留|留下?|剩下?)(?:在?{SCOPE})?#(?:在?{SCOPE}|别捡|别动)?|#(?:还)?(?:放着|留在?|放在?|剩下?)(?:{SCOPE})?)",
        s,
    ):
        return "keep"
    if re.fullmatch(rf"再?(?:多{DEPART}?|加上?|添|增加|再{DEPART})#", s):
        return "more"
    if re.fullmatch(rf"再?(?:少{DEPART}?|减(?:去|掉|少)?|扣掉?)#", s):
        return "less"
    return None


def dual(pair, q):
    a, b, c = pair.clauses
    x, y = pair.values
    total, old = q["item"].count, q["count"]
    first, sep, second = b.partition(",")
    if not sep:
        # Keep an elided comma unambiguous: a verb in the next clause
        # cannot be silently erased from the end of the first.
        first, second = "", b
    left, right = amount_role(a + "#" + first), amount_role(second + "#" + c)
    if not left or not right:
        return None

    def amount(role, n):
        return {"move": n, "keep": total - n, "more": old + n, "less": old - n}[role]

    first = amount(left, x)
    if left == right or first != amount(right, y):
        return False
    return "move", first


def simple(pair, q):
    """Total or delta following a fully verified old-value clause."""
    a, b, c = pair.clauses
    x, y = pair.values
    old, total = q["count"], q["item"].count
    c = re.sub(rf"{TAIL}$", "", c)
    # A retraction must contain a second, unambiguous instruction. A generic
    # denial or a statement about someone else's request cannot trigger it.
    if (
        not c
        and re.fullmatch(r"(?:我)?(?:捡|拿|取|要|拿走)?", a)
        and re.fullmatch(
            r"(?:,?(?:啊|哦)?(?:说错了?|不对|口误),?)(?:我|就|改成|还是|只|要){0,3}(?:拿|捡|取|要|拿走)",
            b,
        )
    ):
        return "move", y
    if (
        not c
        and re.fullmatch(r"(?:我)?不是(?:要|拿|捡|取)?", a)
        and re.fullmatch(r",?(?:而)?(?:是|我要|我拿|我捡)(?:拿|捡|取)?", b)
    ):
        return "move", y
    if (
        x == y
        and re.fullmatch(r"(?:我)?(?:改成|捡|拿|取|要|拿走)", a)
        and re.fullmatch(r",(?:我说的是|就是|重复一次|没错就)", b)
        and not c
    ):
        return "move", x
    if (
        x == old
        and re.fullmatch(rf"(?:把|从)?(?:我)?{OLD}?(?:说|选|定|填)?的?", a)
        and re.fullmatch(
            r"(?:这个数|那个数|的|,)?(?:调成|调到|换成|改到|改成|改为|减成|变成|改)", b
        )
        and not c
    ):
        return "move", y
    if (
        x == old
        and re.fullmatch(r"(?:从|刚才的?|原来的?)?", a)
        and re.fullmatch(r"(?:里|里头|里面|当中)(?:去掉|减掉|减去|扣掉|扣)", b)
        and not c
    ):
        return "less", y
    if x == total and re.fullmatch(
        rf"(?:从)?(?:{SCOPE})?(?:那|这|的|共|一共|有|总共)?", a
    ):
        tail = re.sub(r"^(?:里面|里头|中|里)?(?:的)?(?:,)?", "", b)
        tail = re.sub(r"^(?:给我|我|就|想|只|来|还得|要|先|那就|把){0,4}", "", tail)
        if re.fullmatch(r"(?:留|留下|剩|剩下|保留)", tail) and re.fullmatch(
            rf"(?:在?{SCOPE}|别动|别捡|,剩下的?(?:我)?都?{DEPART})?", c
        ):
            return "keep", y
        if re.fullmatch(DEPART + "(?:其中)?", tail) and re.fullmatch(
            r"(?:走|起来|回来|带走)?", c
        ):
            return "move", y
    if not re.fullmatch(r"(?:才对)?", c):
        return None
    if re.fullmatch(
        rf"(?:我)?{OLD}(?:我)?(?:说|要|准备|选|想|定|想要|说要)?(?:拿|捡|取|带走)?(?:的|的是|是)?",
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
    return None


# A model may interpret a colloquial instruction, not skip unrecognised clauses.
# Only a complete reference to a stated count can be discarded.
PRIOR = re.compile(
    rf"(?:改口,?)?(?:把|从|比|在|按)?(?:我)?{OLD}?(?:我)?(?:说|报|提|准备|要|想|定|选|填|点|打算|计划|说要|想要)?(?:拿|捡|带|取|拾取)?(?:的|的是|那|那个|的那个|的那|是)?"
)
PILE_TOTAL = re.compile(
    rf"(?:从|在)?{FLOOR}?(?:那堆|这堆)?(?:一共|总共|总量|全部|共)?(?:有|只有|是|的)?(?:那|这)?"
)
TRAILING = re.compile(
    rf"(?:吧|啊|就行|就好|了)?,(?:我)?{OLD}(?:我)?(?:说|报|选|想|准备|想要|要|定|填)?(?:拿|捡|带|取)?(?:的|的是|是|那)?"
)
REMAINDER = re.compile(
    rf"(?:在?{SCOPE})?(?:,?(?:剩下|其余|别的)的?(?:我)?(?:全|都)?{DEPART})?{TAIL}"
)
# Tokenize left to right once. Do not stitch two unsupported fragments into
# a recognised phrase by erasing the content between them.
CONNECTORS = re.compile(
    rf"^(?:来着|有点多|有点少|太多|太少|太重|偏多|偏少|不够|不对|"
    rf"说多了|说少了|报多了|报少了|口误|说错了?|改口|那个数|这个数|"
    rf"的基础上|基础上|上面|里面|里头|里|上|中|的|,|"
    rf"这次|这回|现在|改成|改为|改到|换成|换为|设成|调成|调到|更新成|改|换|"
    rf"给我|帮我|麻烦|我说的是|我想要|我想|我要|我|"
    rf"还是|那就|那|其实|应该|再|直接|只|就|总共|一共|总计|最后|其中|"
    rf"增加|减少|去掉|减去|扣掉|加上|减掉|补上|加到|减到|扣|多|少|加|减|添|补|"
    rf"{SCOPE}|{DEPART}|留下|留|还得|保留|剩下|剩|装|是|只需|来|从|把)"
)


def complete(s):
    while s:
        m = CONNECTORS.match(s)
        if not m:
            return False
        s = s[m.end() :]
    return True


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
        if not REMAINDER.fullmatch(c):
            return None
        # Bare initial numbers are the old proposal unless the input says
        # this is a total on the floor or retracts the first clause.
        if a and PILE_TOTAL.fullmatch(a):
            if other != total or not re.search("拿|捡|取|要|收|留|剩|带|改", b):
                return None
        elif PRIOR.fullmatch(a):
            if other != old:
                return None
        elif not (
            re.fullmatch(r"(?:我)?(?:不是|不是要|不是拿|不是捡)", a)
            and re.match(",?(?:我)?(?:是|要|拿|捡)", b)
        ):
            return None
        if not (REVISION.search(b) or DELTA.search(b) or TAKE.search(b)):
            return None
    else:
        if other != old or not TRAILING.fullmatch(b) or not re.fullmatch(TAIL, c):
            return None
    if not complete(action) or not TAKE.search(action):
        return None
    # Remove explanations of why the *previous* amount was wrong before
    # checking the direction. "太少" is not an instruction to decrease.
    action = re.sub(
        r"^(?:有点多|有点少|太多|太少|偏多|偏少|不够|说多了|说少了|报多了|报少了),?",
        "",
        action,
    )
    if re.search("留|剩", action):
        if role != "keep" or re.search("多|少|加|减|再", action):
            return None
    elif role == "keep":
        return None
    if TOTAL.search(action):
        if role != "move":
            return None
    elif re.search("再|多|加|添|补|增", action):
        if role != "more" or re.search("少|减|扣", action):
            return None
    elif re.search("少|减|扣", action):
        if role != "less":
            return None
    elif role in ("more", "less"):
        return None
    return role, n


def propose(game, text, q):
    pair = game.clock.measure("parse_ms", parse, text, q)
    if not pair:
        return None
    agreement = game.clock.measure("parse_ms", dual, pair, q)
    if agreement is not None:
        return agreement or None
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
