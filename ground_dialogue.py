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

ROW = r"(?:个|项|件|行|样|组|条|堆|种|号|排|栏)"
INDEX = re.compile(
    rf"(?:第({NUMBER})(?:{ROW}|(?=的?(?:那|这)))|({NUMBER})号|(?:编号|序号)({NUMBER})|最后一?{ROW}|头一{ROW}|首{ROW}|(?:标着|排在?)(?:第)?({NUMBER})(?=的|那)|({NUMBER})那一?{ROW})"
)
# Longest forms first, so 起来 is not split into 起 and 来.
MOVE = r"(?:(?:装|放|收)(?:入|到|进)?背包里?|捡(?:进(?:背)?包里?|起来|起|上|走|取|回(?:来)?)?|拣(?:起来|起|走)?|拾(?:取|起来|起|走)?|拿(?:走|上|起来|起|回去|回来|来|下)?|取(?:走|回|来)?|带(?:上|走|回去)?|收(?:下|走|起来|起|好)?)"
ITEM_PREFIX = r"(?:请|帮我|帮忙|帮|麻烦你?|给我|给|替我|只|就|先|想|我得|我|要|把|将|从|这里|这儿|这张单上|清单上?|列表上?|里面|里|地上|脚下|的|那[个把只件项堆组盏摞]|那(?=#)|这[个把只件项堆组]|其中|物品|东西|直接|顺手|标的|写着|刚列的|归我|就在|排在?|按|它|,)"
KEEP = r"(?:保留|留下(?:来)?|留着|留在|留出|留|剩下?)"
PLACE = rf"(?:在|给)?(?:{words.WHERE}|原地)"
ALL = r"(?:全都|全部|所有|全|都|整个|整组|一整组|这组|这一组|这一?堆|整堆|统统)"
END = r"(?:吧|呗|哈|啊|呀|哦|啦|就好|就行了?|就够了?|好了|即可|够了|就成|才对|一下|了)"

# Only the direction of a single verified quantity may be inferred.
EXTRA = re.compile(
    rf"{MOVE}|{KEEP}|{PLACE}|[#,]|比|刚刚|刚才|现在|之前|先前|原来|原先|要|的|量|数|改|为|按|算|换|只|变|成|设|调|到|共|总|计|你|帮|我|来|就|再|多|少|加|减|增|去|上|还是|给|那|这|仅|先|留|在|个|把|从|可以|行|吧|就够|正好|够了|准备|填|定|调整|重新|作|确认前|一下|想|添|掉|减少|增加|基础上|直接|字|是|选|合计|额外|里|减掉|另|扣|补|够用|凑|合适|降|至|追加|往|捎上|刚说的|说的|里面|那里|刚才要|得|想要|应|有点沉,"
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


# A caller cannot silently reinterpret a bagful as one individual fruit.
UNITS = {
    "金币": "枚",
    "苹果": "颗枚只",
    "口粮": "份",
    "胡萝卜": "根条",
    "油灯": "盏",
    "镐": "把柄",
    "钥匙": "把",
    "万能钥匙": "把",
    "麻袋": "只",
}


def compatible(text, item):
    specific = UNITS.get(item.noun)
    for m in QUANTITY.finditer(text):
        unit = m[0][len(m[1]) :]
        if (
            unit
            and unit not in "个件"
            and (unit in "盒包袋" or specific is not None and unit not in specific)
        ):
            return False
    return True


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
        if m[0].startswith(("头", "首"))
        else len(rows)
        if m[0].startswith("最后")
        else number(next(group for group in m.groups() if group))
    )
    if not 1 <= pos <= len(rows):
        return refused(NO_ITEM)
    item = pile.stack(rows[pos - 1])
    if not item or pile.resolve(rows, item.noun) != item:
        return refused(NO_ITEM)
    s = s[: m.start()] + "@" + s[m.end() :]
    if not re.fullmatch(r"[\u3400-\u9fff0-9,@]+", s) or s.count("@") != 1:
        return refused(NO_ITEM)
    if re.search(
        r"从.{0,8}袋|袋子?里|已|刚才|先前|拿下|上次|再|捡了@|拿了@|从背包|背包里[头面的]",
        s,
    ):
        return refused(NO_ITEM)
    for cue, required in (("最下头", len(rows)), ("最上面", 1), ("打头", 1)):
        if cue in s:
            if pos != required:
                return refused(NO_ITEM)
            s = s.replace(cue, "")
    if "空" in s and "空" in item.name and item.noun.endswith("袋"):
        s = re.sub("空(?=麻袋|袋子)", "", s)
    s = re.sub(r"那一(?=[项个组堆])", "那", s)
    if not compatible(s, item):
        return refused(NO_ITEM)
    named = list(words.NOUN.finditer(s))
    if (
        named
        and item.count > 1
        and m[0].endswith("个")
        and named[0].start() == s.index("@") + 1
    ):
        return refused(NO_ITEM)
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
    s = re.sub("M#(?:回来|起来|走)$", "M#", s)
    if s == "M@M#" and re.search(r",(?:只)?(?:拿|捡|取)", text.replace("，", ",")):
        s = "M@#"
    if s not in {"M@", "@M", "M@#", "M#@", "@M#", "@#M"}:
        return refused(NO_ITEM)
    return plan


def scaled(s, question):
    """Require a stated base for a ratio. Never round a fractional item."""
    prior = question["count"]
    total = question["item"].count
    spoken = re.fullmatch(
        rf"(?:刚(?:刚|才)?(?:说的|让你捡的)?)?{QUANTITY.pattern},?(减半|砍半|翻一?倍|加倍|改成拿一半)",
        s,
    )
    if spoken:
        if number(spoken[1]) != prior:
            return None
        s = spoken[2].replace("改成拿一半", "减半")
    if re.fullmatch(
        r"(?:准备|要|刚才|原来|刚才说的)?(?:捡|拿|带)?的?(?:数量|份量|数|量)?(?:减半|砍半|折半)",
        s,
    ):
        return ("move", prior // 2) if prior % 2 == 0 else None
    if re.fullmatch(
        r"(?:准备|要|刚才|原来|刚才说的)?(?:捡|拿|带)?的?(?:数量|份量|数|量)?(?:翻一?倍|翻个倍|加倍)",
        s,
    ):
        return "move", prior * 2
    base = rf"(?:{PLACE}(?:这(?:一)?(?:堆|组))?|这一?(?:堆|组)|地面上)"
    ratio = rf"(?:一半|半数|{NUMBER}分之{NUMBER})"
    m = re.fullmatch(
        rf"(?:{MOVE})?({base})(?:这?{QUANTITY.pattern})?的?(?:只)?(?:{MOVE})?({ratio})(?:,给我捡一下)?",
        s,
    )
    if not m or (m[2] and number(m[2]) != total):
        return None
    if "分之" in m[3]:
        denominator, numerator = map(number, m[3].split("分之"))
    else:
        denominator, numerator = 2, 1
    if not 0 < numerator < denominator or total * numerator % denominator:
        return None
    return "move", total * numerator // denominator


def explicit(s, question):
    """A spoken reference count has to match the named base, not just be in range."""
    old, total = question["count"], question["item"].count
    value = QUANTITY.pattern
    prior = r"(?:从|原来(?:的)?|刚(?:才|刚)?(?:说的|那)?|上面那个)?"
    pair = re.fullmatch(
        rf"{prior}{value},?(改成|改为|换成|改|加到|减到|增至|降到|调到|再加|再减|多拿|少拿){value}",
        s,
    )
    if pair and number(pair[1]) == old:
        n = number(pair[3])
        if (
            not n
            or (pair[2] in ("加到", "增至") and n <= old)
            or (pair[2] in ("减到", "降到") and n >= old)
        ):
            return None
        if pair[2] in ("再加", "多拿"):
            return "more", n
        if pair[2] in ("再减", "少拿"):
            return "less", n
        return "move", n
    # The second clause restates the exact complement, or the resulting total.
    pair = re.fullmatch(
        rf"(?:还是)?(?:给)?(?:{PLACE})?{KEEP}{value},(?:另外|其余|剩下的?){value}(?:我)?(?:都)?(?:{MOVE}|要)",
        s,
    )
    if (
        pair
        and number(pair[1]) + number(pair[2]) == total
        and min(number(pair[1]), number(pair[2])) > 0
    ):
        return "move", number(pair[2])
    pair = re.fullmatch(
        rf"(?:再)?(?:添|加|多拿){value},?(?:凑|凑成|凑够|一共|共)个?{value}", s
    )
    if pair and number(pair[1]) and number(pair[1]) + old == number(pair[2]):
        return "move", number(pair[2])
    pair = re.fullmatch(
        rf"(?:{PLACE}那?)?{value}(?:里头|里|中)?(?:只|就)?(?:除去|{KEEP}){value}(?:,?(?:其它|其他|别的|其余)?的?都(?:{MOVE}|归我))?",
        s,
    )
    if pair and number(pair[1]) == total and number(pair[2]):
        return "keep", number(pair[2])
    return None


def _edit(text, question):
    s = clean(text)
    if not s or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return None
    if not compatible(s, question["item"]):
        return None
    # A request deferred to a later turn cannot amend this proposal.
    if re.search(
        r"等下|等一下|等会|待会|过会|稍后|以后|晚点|下回|下次",
        s,
    ):
        return None
    s = quantity_edit.INTRO.sub("", s)
    s = re.sub(rf"^({PLACE})给我(?=留)", r"\1", s)
    # Inspect the speaker and location *before* stripping polite prefixes.
    if re.search(
        r"给(?:我|自己)(?:只|再|多|少)?留|我(?:现在|还|只|就|才|一共|总共|手上|身上)*剩|我还?有|我自己留|留给|我这(?:里|儿|边)",
        s,
    ):
        return None
    if re.fullmatch(
        rf"(?:现在|这儿|这里|{PLACE})?(?:还|才|就|只)*剩下?{QUANTITY.pattern}(?:了|啊|啦)?",
        s,
    ):
        return None
    s = re.sub(rf"^({PLACE})(?:那堆|那一堆)(?=留)", r"\1", s)
    if re.search(rf"{PLACE}(?:就|才|只|一共|有)+{NUMBER}", s):
        return None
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
        if re.search(rf"{NUMBER}$", before) and re.match(NUMBER, after):
            return None
        s = before + after
    s = re.sub(
        r",(?:别多拿|多了不要|省点地方|省点空间|够用了|就够了|你按这个来|其余[的]?都留在这儿|别的都留在这儿)(?:啊|吧)?$",
        "",
        s,
    )
    s = quantity_edit.TAIL.sub("", s)
    if value := scaled(s.removeprefix("把"), question):
        return value
    s = re.sub(
        r"^(?:不,|调整一下,?|不用那么多,|重新选数量,|想了下,?|按错了,|干脆|重说一遍,|有点沉,|别分了,|刚才报少了,|不用帮我省空间,)",
        "",
        s,
    )
    s = quantity_edit.PREFIX.sub("", s)
    s = re.sub(
        r"^(?:这趟|只打算|想把|只|要(?:捡|拿)的|准备(?:捡|拿)的数量|改回原定的)", "", s
    )
    if not s:
        return None
    s = s.removeprefix("只")
    if value := scaled(s, question):
        return value
    if re.fullmatch(
        rf"(?:{PLACE}的?)?(?:一[个份根件](?:都|也)(?:不用留|别剩|不留)|一[个根份件]不剩|全拿|拉满|(?:捡|拿)(?:光|干净)|嘛?,?有几[个根份]就拿几[个根份])",
        s,
    ):
        return "all", 0
    if re.fullmatch(rf"(?:整[组堆]|这[组堆])(?:都|全)?{MOVE}了?", s):
        return "all", 0
    if re.fullmatch(rf"{QUANTITY.pattern}(?:我)?(?:全|都)(?:{MOVE}|要)了?", s):
        return (
            ("all", 0)
            if number(QUANTITY.match(s)[1]) == question["item"].count
            else None
        )
    if len(list(QUANTITY.finditer(s))) >= 2:
        return explicit(s, question)
    if keep := re.fullmatch(
        rf"(?:{PLACE})?{KEEP}{QUANTITY.pattern}(?:不|别)(?:捡|拿)", s
    ):
        return ("keep", number(keep[1])) if number(keep[1]) else None
    if BLOCK.search(s):
        return None
    if re.fullmatch(
        rf"(?:(?:剩下的|这堆|这组)?(?:也)?{ALL}(?:给我)?(?:{MOVE}|要|装上)?|{MOVE}{ALL})了?",
        s,
    ):
        return ("all", 0)
    s = s.replace("一下", "")
    amounts = list(QUANTITY.finditer(s))
    if len(amounts) != 1:
        return None
    a = amounts[0]
    n = number(a[1])
    if not n:
        return None
    s = s[: a.start()] + "#" + s[a.end() :]
    if (re.search("加到|升到|增加到|增至", s) and n <= question["count"]) or (
        re.search("减到|降到|减少到|减至", s) and n >= question["count"]
    ):
        return None
    s = re.sub(rf"从{words.WHERE}", "", s)
    s = re.sub(rf"(?<=#){END}{{0,2}}$", "", s)
    if re.fullmatch(
        rf"(?:{PLACE})?(?:只)?{KEEP}#(?:{PLACE})?,(?:其余|剩下|别的)的?我?(?:全|都)?(?:{MOVE}|带着)",
        s,
    ):
        return "keep", n
    if re.fullmatch(
        rf"(?:(?:{MOVE}(?:完|到))(?:{PLACE})?|{PLACE})(?:还得|还要|还|得|要|最后)?(?:剩下?|留|躺着|还得有)#",
        s,
    ):
        return "keep", n
    if re.fullmatch(
        rf"(?:(?:{MOVE}(?:的?(?:总)?数量)?(?:改成|改为|到|要|总共|一共)?|要|拿到|改拿)?#(?:起来|走|,?够用了|合适|得了|够啦)?|#{MOVE}|按#来|设为#|重新设为#|(?:捡|拿)的是#|(?:加到|调到|调为|降到|减到)#)",
        s,
    ):
        return "move", n
    if re.fullmatch(rf"(?:{PLACE})?(?:只)?{KEEP}(?:{PLACE})?#(?:{PLACE})?", s):
        return "keep", n
    s = re.sub(
        r"^(?:比|在|从)(?:刚(?:才|刚)?|原来|原先|之前)(?:说的|的)?(?:数(?:量)?)?(?:里|上)?",
        "",
        s,
    )
    if re.fullmatch(
        rf"(?:再?多{MOVE}?|再{MOVE}|再?(?:加上?|添|捎上)|增加|{MOVE}多)#(?:进去)?", s
    ):
        return "more", n
    if re.fullmatch(rf"(?:再?少{MOVE}?|再?减(?:少|去|掉)?|扣掉?|去掉|{MOVE}少)#", s):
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
    if not edit and game.ground_roles:
        import ground_roles

        edit = ground_roles.propose(game, text, question)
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
                or (
                    kind == "keep"
                    and not re.search("留|剩", text.split("，")[0].split(",")[0])
                )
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
    if prior.get("after_walk"):
        plan["after_walk"] = True
    if kind != "all":
        plan.update(op="pickup_some", count=moved)
    if game.intent.get("slot_model"):
        plan["slot_model"] = True
        learned = True
    game.intent = plan
    game.source = "模型" if learned else "改口"
    return pile.ask(game, plan, question["rows"], item)
