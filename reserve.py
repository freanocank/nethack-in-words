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
_SOURCE = re.compile(r"我?(?:身上|手上|手头|手里|背包里?|包里|物品栏里?|随身|身边|手边|自己)")
_PREFIX = re.compile(
    r"^(?:麻烦你?|请你?|帮我|给我|替我|我想要?|我要|我得|先|就|只|把|将|我的|这次|现在|这回){0,6}"
)
_SIMPLE = r"(?:I|S|B|的|,|只|就|给我|我|在|把|将|先){0,9}"
_DIRECT = re.compile(rf"{_SIMPLE}KQ{_SIMPLE}R(?:都|全部?|统统|把|给我|就|直接|先|,){0, 8}([PTD])")
_STASH = re.compile(r"(?:放|装|存|塞|放置|搁|收|挪|移|丢|藏)(?:到|进|入|回|在)?B|(?:放|收|装|入)袋")
_TAKE = re.compile(r"(?:拿|取|掏|摸|抽)(?:出来?|回来?|回到?S|到S|走)|(?:挪|移|带)回S")
_DROP = re.compile(
    r"(?:放|丢|扔|搁|撂|抛|卸)(?:在|到|回|去)?(?:地上|地面上?|脚下|原地|脚边|这里|这儿|这格)去?|放下|丢下|扔下|丢掉|扔掉"
)
# Only known tokens in a complete request are allowed to reach the optional classifier.
_FILLER = re.compile(
    r"给我|替我|帮我|帮忙|我想|我要|让我|给自己|只要|仅仅|只需|只用|只想|"
    r"全部|全都|一律|统统|通通|全数|尽数|直接|都|全|就|先|只|仅|"
    r"这一组|这组|这些|这堆|那堆|记得|给|只想|只要|那组|存着的|顺手|把|将|从|往|在|的|我|来|,|备用|应急|随身|够了"
)
_HINT = re.compile(r"留|只剩|还剩|只带|只拿|自己带|随身带|除了|除去|余下|其余|剩下|剩余|多余|除.{0,8}外")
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
    return bool(tail and not _HINT.search(s[: tail.start()]))


def _shape(s):
    """Normalize named objects and locations before considering only complete known clauses."""
    s = portions._BAG.sub("B", s)
    s = portions._NOUN.sub("I", portions._AMOUNT.sub("Q", s))
    s = re.sub(r"(?<![还只])剩下那些", "剩下的", s)
    s = _REST.sub("R", s)
    s = _KEEP.sub("K", s)
    s = _SOURCE.sub("S", s)
    s = re.sub(r"S带(?=,|R)", "S", s)
    s = re.sub(r"Q带在S", "QKS", s)
    s = re.sub(r"(?<=K)在(?:里面|原处)的?", "B", s)
    s = re.sub(r"取到(?=KQ)", "T", s)
    s = re.sub(r"(?<=[,B])还要(?=K)", "", s)
    s = re.sub(r"(?<=,)不过要(?=K)", "", s)
    s = re.sub(r"(?:在)?外面(?=K)", "S", s)
    s = _PREFIX.sub("", s)
    s = re.sub(r"往B(装|塞|放|收|存)", "P", s)
    s = re.sub(r"(?:往外(?:拿|掏|取)|(?:拿|掏|取)(?=I?,))", "T", s)
    s = re.sub(r"(?:原地|就地|往地上)(?:扔|丢|放下|放)(?:掉|了)?", "D", s)
    s = _DROP.sub("D", _STASH.sub("P", _TAKE.sub("T", s)))
    s = re.sub(r"入B", "P", s)
    s = re.sub(r"就够(?=,R)", "", s)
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
    if re.search("还剩|只剩", s) and not re.search("留|放|存|装|拿|取|丢|扔|收|塞|挪|掏|移", s):
        return None
    if "还剩" in s or re.search(r"^(?:我|我身上|身上|麻袋里)?只剩[^,]+了?,", s):
        return rejected()
    if re.search("只拿|只带|随身带|自己带", s) and not re.search("留|剩|除|其余|其他|余下", s):
        if "," not in s:
            return None
        return rejected()
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return rejected()
    s = re.sub(r"(?<=留)(" + dialogue.UNIT + r")(?=" + portions._NOUN.pattern + r")", r"一\1", s)
    amounts = list(portions._AMOUNT.finditer(s))
    nouns = [m[0] for m in portions._NOUN.finditer(portions._BAG.sub("B", s))]
    if len(amounts) != 1 or not nouns or len(nouns) > 2 or len(set(nouns)) != 1:
        return rejected()
    amount, target = portions.quantity(amounts[0]), nouns[0]
    generic = "麻袋" not in s
    shape = _shape(s)
    if shape.count("K") != 1 or shape.count("R") > 1 or len(re.findall("[PTD]", shape)) != 1:
        return rejected()
    verb = re.search("[PTD]", shape)[0]
    if verb == "T":
        # Retain in the sack only. A stated amount kept on the person is a different goal.
        if "B" not in shape or "S" in shape or not re.search("留|只剩|还剩", s):
            return rejected()
        shape = re.sub("里面|里头|袋底", "B", shape)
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
        and re.search(r"留|只剩|还剩|除.{0,8}外|余下|剩下|其余|只带", text)
        and not _direct_amount(_clean(text))
    )


def correction(text, prior):
    """Switch from a moved quantity only on explicit keep wording. Never infer the other way."""
    s = _clean(text)
    if "还剩" in s and not re.search("改成|改为|换成|调到", s):
        return None
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s) or "再" in s:
        return None
    nouns = [m[0] for m in portions._NOUN.finditer(portions._BAG.sub("B", s))]
    if nouns:
        if nouns != [prior.get("target")]:
            return None
        s = s.replace(nouns[0], "")
    op = prior["op"].split("_")[0] + "_keep"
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
