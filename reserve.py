"""Interpret a retained amount, and convert it only against an approved source stack."""

import re
import unicodedata

import actions
import dialogue
import inventory
import portions
import sacks

KEEP = actions.RESERVES
_VERBS = {"stash_keep": "存入麻袋", "retrieve_keep": "取到身上", "drop_keep": "放到地上"}
_KEEP = re.compile(r"保留|留下来|留下|留着|留出|留住|留|只剩下?|(?:自己|随身|只)带着?(?=Q)")
_REST = re.compile(
    r"(?<![还只])剩下来的?|(?<![还只])剩下的?|余下的?|剩余的?|其余的?|其他的?|其它的?|多余的?|多出来的?|多的|别的|剩的|余者|余量"
)
_SOURCE = re.compile(r"我?(?:身上|手上|手头|手里|背包里?|包里|物品栏里?|兜里|随身|身边|手边|自己)")
_PREFIX = re.compile(
    r"^(?:麻烦你?|请你?|帮我|给我|替我|我想要?|我要|我得|先|就|只|把|将|我的|这次|现在|这回){0,6}"
)
_SIMPLE = r"(?:I|S|B|的|,|只|就|给我|我|在|把|将|先){0,9}"
_DIRECT = re.compile(rf"{_SIMPLE}KQ{_SIMPLE}R(?:都|全部?|统统|把|给我|就|直接|先|,){{0,8}}([PTD])")
_STASH = re.compile(r"(?:放|装|存|塞|放置|搁|收|挪|移|丢|藏)(?:到|进|入|回|在)?B|(?:放|收|装|入)袋")
_TAKE = re.compile(r"(?:拿|取|掏|摸|抽)(?:出来?|回来?|回到?S|到S|走)|(?:挪|移|带)回S")
_DROP = re.compile(
    r"(?:放|丢|扔|搁|撂|抛|卸)(?:在|到|回|去)?(?:地上|地面上?|脚下|原地|脚边|这里|这儿|这格)去?|放下|丢下|扔下|丢掉|扔掉"
)
# Only known tokens in a complete request are allowed to reach the optional classifier.
_FILLER = re.compile(
    r"麻烦你?|请你?|给我|替我|帮我|帮忙|我打算|我想|我要|我希望|我得|让我|给自己|只要|仅仅|只需|只用|只想|"
    r"全部|全都|一律|统统|通通|全数|尽数|直接|都|全|就|先|只|仅|"
    r"这一组|这组|这些|这堆|那堆|记得|给|那组|存着的|顺手|把|将|从|往|在|的|我|来|,|备用|应急|随身|够了|作储备|垫底|留作备用"
)
_HINT = re.compile(
    r"留|只剩|还剩|只带|只拿|自己带|随身带|揣|为限|(?<=[根个颗只张份件瓶块俩仨])不动|除了|除去|除开|超过|多于|减到|减至|多的|多出来|只要|得剩|就剩|要剩|多出|到剩|只存|身上剩|里剩|就揣|别的|其他|其它|余下|其余|剩下|剩余|多余|除.{0,8}外"
)
_DIRECT_REST = re.compile(r",(?:别的|其他的?)(?:留着|留在(?:袋子里|麻袋里|里面))$")
_EDIT = re.compile(
    r"(?:等等,?|不对,?|我改主意了,?|改一下,?|更正一下,?|我说的是)?"
    r"(?:还是|那就|这次|现在|请|帮我|给我|把|我|先|就|只|改成|改为|改到|换成|换为|换到|改|得|要|我想){0,6}"
    r"(?:在)?([SB])?(?:就|只|给我|还是|要|改为|改成|改到|改|换成|先){0,4}"
    r"(?:保留|留下|留出|留着|留|留的数量|保留量|只剩|还剩)(?:改成|改为|改到|换成|调到|为|成|到|在)?([SB])?Q"
    r"(?:留着|留在|在)?([SB])?(?:就够了?|就好|就行了?|不动|备用)?"
)


def rejected():
    return dict(op="unsafe", reserve_error=True)


def _clean(text):
    normalized = unicodedata.normalize("NFKC", text)
    if not text.isprintable() or len(text) > 160 or portions._NUM_GAP.search(normalized):
        return ""
    return portions._END.sub("", portions.compact(text))


def _direct_amount(s):
    """A trailing instruction to leave everything else alone doesn't quantify the remainder."""
    tail = _DIRECT_REST.search(s)
    return bool(tail and not _HINT.search(s[: tail.start()].replace("只要", "")))


def _phrasing(s):
    """Normalize conversational modifiers without removing unknown words or negation."""
    s = re.sub(r"(?:就(?:好|成|行|够)了?|得了|就可以了)?[啊呀哈嘛啦呗吧]?(?=,|$)", "", s)
    s = re.sub(r"(?:这|那)几[根份只个颗]|这摞|那摞|那些", "这组", s)
    s = re.sub(r"我站的地方|这块地上|脚底下|这层地上|这里地上|这儿地上", "脚下", s)
    s = re.sub(r"随身携带|带在身上|继续带着|跟我走", "随身", s)
    s = re.sub(r"(?:麻袋|袋子|袋)(?:里面|里头|内|底)", "麻袋里", s)
    s = re.sub(r"留上|留够|继续保留", "留", s)
    s = re.sub(r"转存|归到|收一收", "收", s)
    s = re.sub(r"往(地上|麻袋里|袋子里)一(放|搁|装)", r"往\1\2", s)
    s = re.sub(r"另外的|多出的|超出部分", "其余", s)
    s = re.sub(r"在外头|在外面", "在身上", s)
    s = re.sub(r"随身揣|兜里揣|就揣", "随身带", s)
    s = re.sub(r"拿到我?身上来?", "拿到身上", s)
    return s


def _shape(s):
    """Normalize named objects and locations before considering only complete known clauses."""
    s = portions._BAG.sub("B", s)
    s = portions._NOUN.sub("I", portions._AMOUNT.sub("Q", s))
    s = re.sub(r"以Q为限", "KQ", s)
    s = re.sub(r"(?<=I)(?:啊|嘛|呀)(?=,)", "", s)
    s = re.sub(r"(?<=I)里(?=留)", "", s)
    s = re.sub(r"(?<=I)带(?=Q)", "K", s)
    s = re.sub(r"(?:随身|身上)有(QI?)就够了?", r"SK\1", s)
    s = re.sub(r"(?<=Q)在原处", "", s)
    s = re.sub(r"(?<=Q)在袋子里", "B", s)
    # Exclusions, upper limits and explicit endpoints all describe a remainder.
    # Never treat "拿两份" or "多拿两份" as a quantity to keep.
    s = re.sub(r"除(?:了|开|去)?(QI?)(?:以外|之外|外)", r"K\1R", s)
    s = re.sub(r"除(?:了|开|去)(QI?),?(?=全|都|统统)", r"K\1R", s)
    s = re.sub(r"(?:超过|多于)Q的?(?:那)?部分", "KQR", s)
    s = re.sub(r"(?:减到|减至|只要|得剩|就剩|要剩|只存)(?=Q)", "K", s)
    s = re.sub(r"(?:给我|我)(?:拿着|只想带|就带)(?=Q)", "K", s)
    s = re.sub(r"(?:我就带|只想带|就带)(?=QI?(?:在S|走|,))", "K", s)
    s = re.sub(r"这摞(?=I)", "这组", s)
    s = re.sub(r"扣下(QI?)自留", r"K\1", s)
    s = re.sub(r"随身带着?(?=的Q)", "SK", s)
    if "留" in s:
        s = re.sub(r"(?<=Q)(I?)随身带着?", r"\1S", s)
    s = re.sub(r"(?<=Q)(I?)在外面", r"\1S", s)
    s = re.sub(r"(?<=[QI])就(?:好|行|够)(?=,)", "", s)
    s = re.sub(r"(?:拿|掏|取)到(?:里面|B)?(?:只|还)?剩(?=Q)", "TK", s)
    s = re.sub(r"(?:丢|扔|放)到(?:还|只)剩(?=Q)", "DK", s)
    s = re.sub(r"(?<=Q)(?:就停|为止|才对)$", "", s)
    s = re.sub(r"(?<=Q)带着走", "S", s)
    s = re.sub(r"挑(?=Q留)", "", s)
    s = re.sub(r"(?:除去|除开)(?=Q,)", "K", s)
    s = re.sub(r"我?就揣(?=Q)", "K", s)
    s = re.sub(r"(?<![还只])剩下那些", "剩下的", s)
    s = _REST.sub("R", s)
    s = re.sub(r"(?<=Q)不动(?=,?R)", "K", s)
    s = _KEEP.sub("K", s)
    s = _SOURCE.sub("S", s)
    s = re.sub(r"(?<=[SB])剩(?=Q)", "K", s)
    s = re.sub(r"(?<=,)除了(?=K)", "", s)
    s = re.sub(r"(?<=R)才(?=装|放|塞|丢|扔)", "", s)
    if "K" not in s:
        s = re.sub(r"(?<=Q)(I?)S带(?=,R)", r"\1KS", s)
    s = re.sub(r"(?<=,)(?:给我)?(?:在)?外头(?=K)", "S", s)
    s = re.sub(r"(?<=R)I进B", "IP", s)
    s = re.sub(r"取些I出来(?=,B)", "TI", s)
    s = re.sub(r"S带(?=的I)", "S", s)
    s = re.sub(r"(?<=S)要(?=K)", "", s)
    s = re.sub(r"S带(?=,|R)", "S", s)
    s = re.sub(r"Q带在S", "QKS", s)
    s = re.sub(r"(?<=K)在(?:里面|原处)的?", "B", s)
    s = re.sub(r"取到(?=KQ)", "T", s)
    s = re.sub(r"(?<=[,B])还要(?=K)", "", s)
    s = re.sub(r"(?<=,)不过要(?=K)", "", s)
    s = re.sub(r"(?:在)?外面(?=K)", "S", s)
    s = _PREFIX.sub("", s)
    s = re.sub(r"往B(装|塞|放|收|存)", "P", s)
    s = re.sub(r"(?<=B)拿I出来", "TI", s)
    s = re.sub(r"拿到外面来?", "T", s)
    s = re.sub(r"(?:拿|掏|取)出R", "RT", s)
    s = re.sub(r"(?<=R)(?:全|都)?进B", "P", s)
    s = re.sub(r"(?:往外(?:拿|掏|取)|(?:拿|掏|取)(?=I?,))", "T", s)
    s = re.sub(r"(?:原地|就地|往地上)(?:扔|丢|放下|放)(?:掉|了)?", "D", s)
    s = _DROP.sub("D", _STASH.sub("P", _TAKE.sub("T", s)))
    s = re.sub(r"入B", "P", s)
    s = re.sub(r"T(I?),TK", r"T\1,K", s)
    s = re.sub(r"([DP]),(?:丢|放|扔|收|存|装)到([S]?)(?=K)", r"\1,\2", s)
    s = re.sub(r"KQ(I?)走(?=,R)", r"KQ\1", s)
    s = re.sub(r"(?<=,R)再(?=[DP])", "", s)
    s = re.sub(r"(?<=I)在这儿(?=D)", "", s)
    s = re.sub(r"就够(?=,R)", "", s)
    s = re.sub(r"(?<=I)吧(?=,)", "", s)
    s = re.sub(r"(?<=B)那几个(?=I)", "", s)
    s = re.sub(r"([PTD])一些(?=,)", r"\1", s)
    s = re.sub(r"(?<=都)要(?=[PTD])", "", s)
    s = re.sub(r"还得(?=K)", "", s)
    s = re.sub(r"^T(B)(KQ)R的?I$", r"\1I\2RT", s)
    s = re.sub(r"([PTD])的?R$", r"R\1", s)
    if "R" in s and "K" in s:
        s = re.sub(r"除(?:了|去)(?=[SB]?K)", "", s)
    elif "K" in s and re.search(r"除(?:了|去).+?,(?:全|都)", s):
        s = re.sub(r"除(?:了|去)(?=[SB]?(?:要?K|QK))", "", s)
        s = s.replace("要K", "K")
        s = re.sub(r",(?=全|都)", ",R", s)
    return re.sub(r"([PTD])(?:去|吧)(?=,|$)", r"\1", s)


def parse(text, broad=True):
    """Keep explicit remainders out of older whole-stack and direct-quantity routes."""
    if not _HINT.search(text):
        return None
    s = _clean(text)
    if not s:
        return rejected()
    if _direct_amount(s) or re.fullmatch(r"[^,留]+,留[^,]+在(?:地上|脚下)", s):
        return None
    # Preserve established item queries, a stated purpose without a numerical
    # constraint, and direct requests whose trailing clause says to leave the rest.
    if re.fullmatch(r"给(?:猫|狗|宠物)留个?吃的,[^,留]+", s) and portions._AMOUNT.search(s):
        return None
    if re.search("还剩|只剩|就剩", s) and not re.search("留|放|存|装|拿|取|丢|扔|收|塞|挪|掏|移", s):
        return None
    if ("还剩" in s and not re.search("(?:拿|掏|取|丢|扔|放)到还剩", s)) or re.search(
        r"^(?:我|我身上|身上|麻袋里)?只剩[^,]+了?,", s
    ):
        return rejected()
    if re.search("只拿|只带|随身带|自己带", s) and not re.search("留|剩|除|其余|其他|余下", s):
        if "," not in s:
            return None
        return rejected()
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return rejected()
    if not re.search("留|剩|带|拿着|减到|只要|只存|余下|超过|多于|除|多出|揣|为限|不动", s):
        return None
    generic = "麻袋" not in s
    s = _phrasing(s)
    s = re.sub(r"(?<=[一二两三四五六七八九十0-9])只", "个", s)
    s = re.sub(r"(?<=留)个(?=在)", "一个", s)
    s = re.sub(r"(?<=留)(" + dialogue.UNIT + r")(?=" + portions._NOUN.pattern + r")", r"一\1", s)
    amounts = list(portions._AMOUNT.finditer(s))
    nouns = [m[0] for m in portions._NOUN.finditer(portions._BAG.sub("B", s))]
    if len(amounts) != 1 or not nouns or len(nouns) > 2 or len(set(nouns)) != 1:
        return rejected()
    amount, target = portions.quantity(amounts[0]), nouns[0]
    shape = _shape(s)
    if shape.count("K") != 1 or shape.count("R") > 1 or len(re.findall("[PTD]", shape)) != 1:
        return rejected()
    verb = re.search("[PTD]", shape)[0]
    if verb == "T":
        # Retain in the sack only. A stated amount kept on the person is a different goal.
        if "B" not in shape or "S" in shape or not re.search("留|剩|除|只存|减到|超过|多于|不动", s):
            return rejected()
        shape = re.sub("里面|里头|里边|袋底|原B", "B", shape)
    elif "B" in shape:
        return rejected()
    compact = _FILLER.sub("", shape)
    # Do not accept unrelated qualifiers or split a quantity away from its verb.
    core = re.sub("[ISB]", "", compact)
    if core not in (
        "KQR" + verb,
        "QKR" + verb,
        "R" + verb + "KQ",
        "R" + verb + "QK",
        verb + "KQ",
        verb + "QK",
    ):
        return rejected()
    if compact.count("I") == 2 and not re.fullmatch(r"[^I]*I[^I]*R[^I]*I[^I]*", compact):
        return rejected()
    simple = bool(_DIRECT.fullmatch(shape))
    if not simple and not broad:
        return rejected()
    op = {"P": "stash_keep", "D": "drop_keep", "T": "retrieve_keep"}[verb]
    plan = dict(op=op, count=amount, target=target)
    if generic and verb != "D":
        plan["generic_bag"] = True
    if not simple:
        plan["broad"] = True
    return plan


def carried(plan, items):
    """Preflight a live request against visible inventory. Still re-read before acting."""
    if plan["op"] == "retrieve_keep":
        return True  # Only opening the native menu can establish the actual contents.
    matches = inventory.candidates(items, "drop", plan["target"])
    if len(matches) != 1 or matches[0]["slot"] or "unpaid" in matches[0]["raw"]:
        return False
    return 1 <= matches[0]["count"] - plan["count"] <= 20


def movement(intent):
    """Bind the retained amount to a verified stack. The public label always records the remainder."""
    op, n = intent["op"], intent.get("count")
    item = intent.get("expected")
    if op not in KEEP or type(n) is not int or not 1 <= n <= 20 or not item:
        return None
    if op != "retrieve_keep" and (item["slot"] or "unpaid" in item["raw"]):
        return None
    moved = item["count"] - n
    if not 1 <= moved <= 20 or not intent.get("target") or (op != "drop_keep" and not intent.get("bag")):
        return None
    return dict(intent, op=op.removesuffix("_keep") + "_some", count=moved, bound=True)


def describe(intent):
    item, n, op = intent["expected"], intent["count"], intent["op"]
    source = "袋内" if op == "retrieve_keep" else "身上"
    return f"{item['name']} · {source}共 {item['count']} · 留 {n} · {_VERBS[op]} {item['count'] - n}"


def panel(intent):
    n, limit = intent["count"], intent["expected"]["count"]
    choices = [f"改成留{k}份" for k in (1, 2, 3, 4) if k != n and 1 <= limit - k <= 20]
    return dict(
        kind="edit", transfer=True, keep=True, summary="待确认 · " + describe(intent), examples=choices[:2]
    )


def offer(game, intent, item, bag=None):
    if intent.get("bound") and intent.get("expected") != item:
        return "物品信息已变化，原选择已取消。"
    plan = dict(intent, expected=item.copy())
    if bag:
        plan["bag"] = bag.copy()
    if not movement(plan):
        if plan["op"] == "retrieve_keep":
            game.press("\x1b")
        return f"这组共有 {item['count']}。保留和移动的数量都要在 1 到 20 之间。没有移动物品。"
    game.ask("confirm", plan)
    prefix = "模型建议" if intent.get("learned") else "请核对"
    return f"{prefix}「{describe(plan)}」。确定执行吗？"


def offer_drop(game, intent):
    if not game.refresh():
        return game.hint()
    matches = inventory.candidates(game.items, "drop", intent.get("target"))
    if len(matches) != 1 or matches[0]["slot"] or "unpaid" in matches[0]["raw"]:
        return "无法确认唯一且可放下的物品。没有执行。"
    return offer(game, intent, matches[0])


def handles(prior, text):
    return prior["op"] in KEEP or (
        prior["op"] in sacks.OPS | {"drop_some", "drop"}
        and re.search(r"留|只剩|还剩|除.{0,8}外|余下|剩下|其余|只带|减到|多余|得剩|就剩", text)
        and not _direct_amount(_clean(text))
    )


def correction(text, prior):
    """Switch from a moved quantity only on explicit keep wording. Never infer the other way."""
    s = _clean(text)
    if re.search(r"再(?:给我|只|多|少)?(?:留|剩)|多留|少留|多拿|少拿", s):
        return None
    op = prior["op"].split("_")[0] + "_keep"
    # Explicitly retracting the old transferred amount is only meaningful
    # if it is the number in the question that is still on screen.
    if prior["op"].endswith("_some"):
        verb = {"stash_keep": "装|存|放", "retrieve_keep": "取|拿", "drop_keep": "扔|丢"}[op]
        retract = re.fullmatch(rf"不是(?:{verb})(.+?),我?是(?:说)?(.+)", s)
        if retract:
            old = portions._AMOUNT.fullmatch(retract[1])
            if not old or portions.quantity(old) != prior.get("count"):
                return None
            s = retract[2]
    # A complete restatement must match the old item *and* direction, even if
    # the new amount is valid for another stack. No inference on edits.
    restated = re.sub(
        r"^(?:等等|等下|等会儿|我改主意了|刚才数量说错了|刚才说的数量改一下|刚那条改成|"
        r"(?:刚才)?说反了|搞反[了啦]|哎?不对|我是想|我是说|改成|改为|还是|改一下|更正(?:一下)?|重新算|重说一遍),?",
        "",
        s,
    )
    restated = re.sub(r"^(?:我是说|改成|改为|是)", "", restated)
    if op == "stash_keep":
        restated = re.sub(
            r"(剩下的?|其余的?|其他的?)(?:都|才)?(?:装起来|放进去|存进去)$", r"\1放进麻袋", restated
        )
    if op == "drop_keep":
        restated = re.sub(r"(剩下的?|其余的?|其他的?)(?:都|才)?(?:丢|扔)$", r"\1放到地上", restated)
    # An omitted noun may refer only to the stack we just showed, never another item.
    if (
        prior.get("target")
        and not portions._NOUN.search(portions._BAG.sub("B", restated))
        and re.search("剩下|其余|其他|多的|别的", restated)
    ):
        restated = prior["target"] + restated
    replacement = parse(restated)
    if replacement and replacement["op"] in KEEP:
        if replacement["op"] != op or replacement["target"] != prior.get("target"):
            return None
        n = replacement["count"]
        updated = dict(prior, op=op, count=n, followup=True)
        if replacement.get("generic_bag"):
            updated["generic_bag"] = True
        if movement(updated) and (op != prior["op"] or n != prior["count"]):
            return updated
        return None
    if "还剩" in s and not re.search("改成|改为|换成|调到", s):
        return None
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s) or "再" in s:
        return None
    nouns = [m[0] for m in portions._NOUN.finditer(portions._BAG.sub("B", s))]
    if nouns:
        if nouns != [prior.get("target")]:
            return None
        s = s.replace(nouns[0], "")
    n = dialogue.amount(s) if prior["op"] in KEEP else None
    if n is None:
        quantities = list(portions._AMOUNT.finditer(s))
        if len(quantities) != 1:
            return None
        shape = _SOURCE.sub("S", portions._BAG.sub("B", portions._AMOUNT.sub("Q", s)))
        shape = shape.replace("里面", "B").replace("外面", "S")
        m = _EDIT.fullmatch(shape)
        if not m or ("S" in shape if op == "retrieve_keep" else "B" in shape):
            return None
        n = portions.quantity(quantities[0])
    plan = dict(prior, op=op, count=n, followup=True)
    if movement(plan) and not (op == prior["op"] and n == prior.get("count")):
        return plan
    return None


def reply(game, text, prior, answer):
    taking = prior["op"].startswith("retrieve")
    if taking and not sacks._menu(game.frame, "Take out what?"):
        return "取出菜单有变化，请重新选择。"
    if not taking and game.frame.mode != "play":
        return "画面有变化，请重新选择。"
    changed = game.clock.measure("parse_ms", correction, text, prior)
    if changed and changed.get("generic_bag") and not sacks.only_bag(game.items, changed.get("bag")):
        changed = None
    if changed:
        game.intent, game.source = changed, "改口"
        game.ask("confirm", changed)
        return f"改为「{describe(changed)}」。请重新确认或取消，尚未转移。"
    if taking:
        game.press("\x1b")
    cancelled = answer in ("cancel", "no")
    game.intent = dict(op="cancel" if cancelled else "unsafe")
    if cancelled:
        return "已取消，没有移动物品。"
    return "未能核实要保留的数量，原提议已取消。没有移动物品。"


def clarify(game, text):
    """Ask where the rest should go. A direction is never inferred or preselected."""
    value = _clean(text)
    if not re.fullmatch(r"[\u3400-\u9fff0-9]+", value):
        return None
    amounts, names = list(portions._AMOUNT.finditer(value)), list(portions._NOUN.finditer(value))
    if len(amounts) != 1 or len(names) != 1:
        return None
    shape = _SOURCE.sub("S", portions._NOUN.sub("I", portions._AMOUNT.sub("Q", value)))
    if not re.fullmatch(
        r"(?:请|帮我|给我|我想|我要|就|只|把|在|的|I|S){0,7}(?:保留|留下?|留着)QI?(?:在S|S)?", shape
    ):
        return None
    plan = dict(target=names[0][0], count=portions.quantity(amounts[0]))
    if not carried(dict(plan, op="drop_keep"), game.items):
        return None
    (item,) = inventory.candidates(game.items, "drop", plan["target"])
    # No movement action exists until the player supplies a destination.
    game.ask("keep_destination", dict(op="unknown", expected=item.copy(), **plan))
    return f"身上有 {item['name']} × {item['count']}。留 {plan['count']}，其余 {item['count'] - plan['count']} 放在哪里？"


def destination(game, text, prior):
    destinations = {
        "放进麻袋": "stash_keep",
        "存进麻袋": "stash_keep",
        "麻袋": "stash_keep",
        "麻袋里": "stash_keep",
        "放到地上": "drop_keep",
        "放地上": "drop_keep",
        "地上": "drop_keep",
        "脚下": "drop_keep",
    }
    op = destinations.get(_clean(text))
    game.intent = dict(op="unknown", followup=True)
    if not op or game.frame.mode != "play":
        return "已取消，没有移动物品。"
    plan = dict(prior, op=op, followup=True, bound=True)
    game.intent, game.source = plan, "补充"
    return game.execute(plan)
