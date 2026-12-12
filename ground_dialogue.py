"""One live floor list or one pending stack. No keys and no inventory letter inference."""

import re
import unicodedata

import ground_pickup as pile
import ground_words as words
import intents
import quantity_edit

NO_LIST = "请先点「看脚下」，再按清单的序号拾取。"
NO_ITEM = "请核对这次清单的序号、物品和数量。没有拾取。"
NO_EDIT = "已取消拾取。要换物品或重新指定数量，请再说一次。"
NUMBER = r"[0-9零〇一二两三四五六七八九十百千万俩仨几半]+"
QUANTITY = re.compile(rf"({NUMBER})(?:{words.UNIT})?")

ROW = r"(?:个|项|件|行|样|组|条|堆|种|号|排)"
INDEX = re.compile(
    rf"(?:第({NUMBER})(?:{ROW}|(?=的?那(?:个|件|项|把)))|({NUMBER})号|(?:编号|序号)({NUMBER})|最后一?{ROW}|头一{ROW})"
)
# Longest forms first, so 起来 is not split into 起 and 来.
MOVE = r"(?:(?:装|放|收)(?:入|到|进)?背包里?|捡(?:起来|起|走|取|回(?:来)?)?|拣(?:起来|起|走)?|拾(?:取|起来|起|走)?|拿(?:走|上|起来|起|回去|回来|来|下)?|取(?:走|回|来)?|带(?:上|走|回去)?|收(?:下|走|起来|起|好)?)"
ITEM_PREFIX = r"(?:请|帮我|麻烦你?|给我|替我|只|就|先|想|我得|我|要|把|将|从|这里|这儿|这张单上|清单上?|列表上?|里面|里|地上|脚下|的|那[个把只件项堆组]|这[个把只件项堆组]|其中|物品|东西|直接|排|按|,)"
KEEP = r"(?:保留|留下(?:来)?|留着|留在|留出|留|剩下?)"
PLACE = rf"(?:在|给)?(?:{words.WHERE}|原地)"
ALL = r"(?:全都|全部|所有|全|都|整个|整组|一整组|这组|这一组|这一?堆|整堆|统统)"
END = r"(?:吧|哈|啊|呀|哦|啦|就好|就行了?|就够了?|好了|即可|够了|就成|才对|一下|了)"

# Only the direction of a single verified quantity may be inferred.
EXTRA = re.compile(
    rf"{MOVE}|{KEEP}|{PLACE}|[#,]|比|刚刚|刚才|现在|之前|先前|原来|原先|要|的|量|数|改|为|按|算|换|只|变|成|设|调|到|共|总|计|你|帮|我|来|就|再|多|少|加|减|增|去|上|还是|给|那|这|仅|先|留|在|个|把|从|可以|行|吧|就够|正好|够了|准备|填|定|调整|重新|作|确认前|一下|想|添|掉|减少|增加|基础上|直接|字|是|选|合计|额外|里|减掉|另|扣|补|够用|凑|合适|降|至|添|追加"
)
BLOCK = re.compile(
    r"别|不|没|否|算了|算啦|作罢|随便|其他|换个|这个|另一|放下|装袋|袋子?里|包里|身上|手里|剩余|本来|原本|已经|多了|少了|等|取消|撤|停|以后|要是|如果|的话|假|先看|先问|看下|多少|问|就怕|么|吗|呢|或|也许|似乎|第|号|再来一次|然后|之后|同时|顺便|并且|一起|再说|确认|确定|可以吗|同意|给他|上次|最多|最少|至少|至多|(?<!刚)才|左右|只剩|要留给|手上|拿下|先前有|拿去"
)


def clean(text):
    if not text.isprintable() or len(text) > 100:
        return ""
    return unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")


def number(value):
    if value.startswith("0") or ("两" in value and value != "两"):
        return 0
    return intents._repeat(
        "pickup_some", {"俩": "两", "仨": "三"}.get(value, value)
    ).get("count", 0)


def stamp(frame):
    return frame.fingerprint, tuple(map(tuple, frame.pets or ()))


def refused(reason):
    return dict(op="unsafe", list_error=reason, floor_reference=True)


def selection(text, listing, frame):
    s = clean(text)
    indices = list(INDEX.finditer(s))
    if not indices or not re.search(MOVE, s):
        return None
    if not listing or listing[0] != stamp(frame):
        return refused(NO_LIST)
    rows = listing[1]
    if len(indices) != 1:
        return refused(NO_ITEM)
    m = indices[0]
    pos = (
        1
        if m[0].startswith("头")
        else len(rows)
        if m[0].startswith("最后")
        else number(m[1] or m[2] or m[3])
    )
    if not 1 <= pos <= len(rows):
        return refused(NO_ITEM)
    item = pile.stack(rows[pos - 1])
    if not item or pile.resolve(rows, item.noun) != item:
        return refused(NO_ITEM)
    s = s[: m.start()] + "@" + s[m.end() :]
    if not re.fullmatch(r"[\u3400-\u9fff0-9,@]+", s) or s.count("@") != 1:
        return refused(NO_ITEM)
    if re.search(r"从.{0,8}袋|袋子?里|已|刚才|先前|拿下|上次|背包里|再|捡了@|拿了@", s):
        return refused(NO_ITEM)
    named = list(words.NOUN.finditer(s))
    if named:
        if len(named) != 1 or pile.resolve(rows, words.NAMES[named[0][0]]) != item:
            return refused(NO_ITEM)
        s = s[: named[0].start()].removesuffix("也就是") + "," + s[named[0].end() :]
    s = s.replace("一下", "").replace("能看到的", "").replace("一整组", "整组")
    s = re.sub(rf"{END}{{0,2}}$", "", s)
    plan = dict(
        op="pickup", target=item.noun, ground=True, list_index=pos, floor_reference=True
    )
    amounts = list(QUANTITY.finditer(s))
    if amounts:
        if len(amounts) != 1:
            return refused(NO_ITEM)
        a = amounts[0]
        n = number(a[1])
        if not 1 <= n <= item.count:
            return refused(NO_ITEM)
        s = s[: a.start()] + "#" + s[a.end() :]
        plan.update(op="pickup_some", count=n)
        if re.search(ALL, s) and n != item.count:
            return refused(NO_ITEM)
    s = re.sub(ALL, "", s)
    s = re.sub(MOVE, "M", s)
    s = re.sub(ITEM_PREFIX, "", s)
    if s == "M@M#" and re.search(r",(?:只)?(?:拿|捡|取)", text.replace("，", ",")):
        s = "M@#"
    if s not in {"M@", "@M", "M@#", "M#@", "@M#", "@#M"}:
        return refused(NO_ITEM)
    return plan


def _edit(text, question):
    s = clean(text)
    if not s or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return None
    s = quantity_edit.INTRO.sub("", s)
    if re.search(
        r"袋子?里|包里|从.{0,6}袋|地上有|手上|包中|身上|已经|又|之前拿|刚才[我]?(?:拿|取|捡|带|留)|刚刚(?:拿|取|捡|带|留)",
        s,
    ):
        return None
    named = list(words.NOUN.finditer(s))
    if named:
        if (
            len(named) != 1
            or pile.resolve(question["rows"], words.NAMES[named[0][0]])
            != question["item"]
        ):
            return None
        before, after = s[: named[0].start()], s[named[0].end() :]
        if QUANTITY.search(before) and QUANTITY.search(after):
            return None
        s = before + after
    s = quantity_edit.TAIL.sub("", s)
    s = re.sub(r"^(?:不,|调整一下,?|不用那么多,|重新选数量,|想了下,?)", "", s)
    s = quantity_edit.PREFIX.sub("", s)
    if not s:
        return None
    if re.fullmatch(
        rf"(?:{PLACE}的?)?(?:一个都不用留|一份也别剩|一[个份根件]也不留|全拿|拉满)", s
    ):
        return "all", 0
    if BLOCK.search(s):
        return None
    if re.fullmatch(
        rf"(?:(?:剩下的|这堆|这组)?(?:也)?{ALL}(?:给我)?(?:{MOVE}|要|装上)?|{MOVE}{ALL})了?",
        s,
    ):
        return ("all", 0)
    s = s.replace("一下", "")
    # Explicit 'from A to B' is safe only when A is the current proposed count.
    update = re.fullmatch(
        rf"(?:从|原来(?:的)?|刚才的?)?{QUANTITY.pattern}(?:改成|改为|换成|加到|减到|增至|降到|调到){QUANTITY.pattern}",
        s,
    )
    if update:
        old, n = map(number, update.groups())
        if old != question["count"] or not n:
            return None
        if (re.search("加到|增至", s) and n <= old) or (
            re.search("减到|降到", s) and n >= old
        ):
            return None
        return "move", n
    amounts = list(QUANTITY.finditer(s))
    if len(amounts) != 1:
        return None
    a = amounts[0]
    n = number(a[1])
    if not n:
        return None
    s = s[: a.start()] + "#" + s[a.end() :]
    s = re.sub(rf"从{words.WHERE}", "", s)
    s = re.sub(rf"(?<=#){END}{{0,2}}$", "", s)
    if re.fullmatch(
        rf"(?:(?:{MOVE}(?:的?(?:总)?数量)?(?:改成|改为|到|要|总共|一共)?|要|拿到|改拿)?#(?:起来|走|,?够用了|合适)?|#{MOVE}|按#来|设为#|重新设为#)",
        s,
    ):
        return "move", n
    if re.fullmatch(rf"(?:{PLACE})?(?:只)?{KEEP}(?:{PLACE})?#(?:{PLACE})?", s):
        return "keep", n
    if re.fullmatch(rf"(?:再?多{MOVE}?|再{MOVE}|再?(?:加上?|添)|增加|{MOVE}多)#", s):
        return "more", n
    if re.fullmatch(rf"(?:再?少{MOVE}?|再?减(?:少|去|掉)?|去掉|{MOVE}少)#", s):
        return "less", n
    if EXTRA.sub("", s) == "":
        return "uncertain", n
    return None


def change(game, question, text):
    """Discard the prior approval. A changed count always needs a fresh decision."""
    game.intent = dict(op="unsafe", floor_reference=True)
    f = game.frame
    if f.mode != "play" or stamp(f) != (question["at"], question["pets"]):
        return NO_EDIT
    item = question["item"]
    prior = question["intent"]
    old = question["count"]
    if (
        not pile.valid(prior)
        or prior.get("count", item.count) != old
        or pile.resolve(question["rows"], prior["target"]) != item
    ):
        return NO_EDIT
    edit = game.clock.measure("parse_ms", _edit, text, question)
    if not edit:
        return NO_EDIT
    kind, n = edit
    learned = kind == "uncertain"
    if learned:
        head = game.ground_edit_filter
        if not head:
            return NO_EDIT
        try:
            kind, score = game.clock.measure("model_ms", head, text)
            game.intent["ground_edit_model"] = True
            if (
                kind not in ("move", "keep", "more", "less")
                or not head.threshold <= score <= 1
            ):
                return NO_EDIT
        except Exception as exc:
            game.intent["error"] = type(exc).__name__
            return NO_EDIT
    total = item.count
    moved = {
        "move": n,
        "all": total,
        "keep": total - n,
        "more": old + n,
        "less": old - n,
    }[kind]
    if not 1 <= moved <= total or (moved > 20 and kind != "all"):
        return f"地上有{total}件，不能按这个数量拾取。原提议已取消。"
    plan = dict(
        op="pickup",
        target=prior["target"],
        ground=True,
        floor_reference=True,
        edit=kind,
        ground_edit_model=learned,
    )
    if kind != "all":
        plan.update(op="pickup_some", count=moved)
    game.intent = plan
    game.source = "模型" if learned else "改口"
    return pile.ask(game, plan, question["rows"], item)
