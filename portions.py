"""Counted transfers for one carried ordinary sack. Never infer an amount from a remainder."""

import re
import unicodedata

import actions
import dialogue
import inventory
import sacks

# Only recognize a transfer when the entire sentence fits a known frame.
# Anything else with a quantity must not fall through to a whole-stack action.
_NUMBER = r"[0-9一二两三四五六七八九十零〇百千半几俩仨]+"
_MASS = re.compile(_NUMBER + r"|部分|一些|少量|剩下|余下|留着|其余")
_AMOUNT = re.compile(rf"(?:({dialogue.COUNT}){dialogue.UNIT}|(俩|仨))")
_BAG = re.compile(
    r"(?:我?的?|我?(?:身上|带着|背着|随身携带|随身)的?)?(?:[这那][个只])?麻袋(?:里(?:面|头)?|中)?"
)
_REFERENCE = re.compile(
    r"(?:刚才|刚刚|方才|刚)(?:我)?(?:查|看|查看|瞧)(?:了|过|见|到)?的(?:[那这](?:些|组|堆|个|摞|种|份))?"
    r"|它们?|其中|[那这](?:些|组|堆|摞)"
)
# Match the complete noun, including any visible qualifier. No guessed new names
# and no discarding an unknown suffix such as the 汁 in 苹果汁.
_NOUNS = set(inventory.NAMES.values()) | {"干粮", "粮食", "药水", "卷轴", "金币", "宝石", "食物"}
_NOUNS.discard("麻袋")
_COLORS = {v for v in inventory.QUALIFIERS.values() if v.endswith("色")}
_NOUNS.update(c + "药水" for c in _COLORS)
_NOUN = re.compile(
    r"(?:未诅咒的?|被诅咒的?|祝福的?)?(?:"
    + "|".join(re.escape(n) for n in sorted(_NOUNS, key=lambda s: (-len(s), s)))
    + ")"
)
_PREFIX = re.compile(
    r"^(?:(?:请你?|麻烦你?|帮我|帮忙|给我|替我|我想要?|我要|现在|那就|直接|先|就|只|这次|这回|总共)){0,5}"
)
_END = re.compile(r"(?:就行了?|就够了?|就好|好了|备用|吧|啦|啊|呀|呗){1,2}$")
# B = sack, I = literal item or inspected stack, Q = explicit quantity.
_ITEM = r"(?:QI|I(?:当中|里面?|中)?(?:的|其中)?Q)"
_PUT = r"(?:放|装|收|塞|存|搁|挪|移|藏)(?:进|入|到|回|在)?"
_TAKE = r"(?:拿|取|掏|摸)(?:出来?|回来?)?"
_MOD = r"(?:只|就|先|帮我|给我|替我|直接|总共){0,3}"
_STASH = re.compile(
    rf"(?:把|将|拿出?|挑出?|取出?|分出?)?(?:"
    rf"(?:{_ITEM}|I(?:里面?|中|当中)?(?:的)?{_MOD}(?:拿出?|挑出?|取出?|分出?|抽出?)Q){_MOD}{_PUT}B(?:去)?"
    rf"|(?:往|向|在|给)B{_MOD}{_PUT}{_ITEM}"
    rf"|I,?{_MOD}(?:往|向|在)B{_MOD}{_PUT}Q"
    rf"|I,?{_MOD}(?:放|装|塞|存|搁|移|挪|收)Q(?:进|入|到|回|在)?B(?:去)?"
    rf"|B{_MOD}{_PUT}{_ITEM}"
    rf"|I,?{_MOD}{_PUT}BQ"
    rf")"
)
_RETRIEVE = re.compile(
    rf"(?:把|将)?(?:"
    rf"(?:从|在)?B(?:的)?{_MOD}(?:把|将)?(?:"
    rf"{_TAKE}{_ITEM}(?:出来|回来)?|{_ITEM}{_MOD}{_TAKE}|I,?{_MOD}{_TAKE}Q(?:出来|回来)?)"
    rf"|{_ITEM}{_MOD}从B{_MOD}{_TAKE}"
    rf"|I,?{_MOD}从B{_MOD}{_TAKE}Q(?:出来|回来)?"
    rf"|{_TAKE}B的{_ITEM}"
    rf")"
)


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).rstrip("。!")


def quantity(match):
    return dialogue.amount(match[1]) if match[1] else {"俩": 2, "仨": 3}[match[2]]


def parse(text, focus=None, items=()):
    """None keeps older routes. A rejected count always blocks fallback."""
    if "麻袋" not in text:
        return None
    s = compact(text)
    if not _MASS.search(re.sub(r"一下|一整[组摞堆叠]|一[组摞堆叠]|一股脑", "", s)):
        return None
    stopped = dict(op="unsafe", portion_error=True)
    if not actions.is_utterance(text) or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return stopped
    s = _BAG.sub("B", _END.sub("", _PREFIX.sub("", s)))
    amounts = list(_AMOUNT.finditer(s))
    if s.count("B") != 1 or len(amounts) != 1 or re.search(r"[0-9]\s+[0-9]", text):
        return stopped
    n = quantity(amounts[0])
    s = _AMOUNT.sub("Q", s)
    s = re.sub(r"^(把|将)?(?:我的|我?(?:身上|背包里|随身)的?)(?=Q)", r"\1", s)
    nouns, refs = list(_NOUN.finditer(s)), list(_REFERENCE.finditer(s))
    if len(nouns) + len(refs) != 1:
        return stopped
    if refs:
        stopped["followup"] = True
        s = _REFERENCE.sub("I", s)
        s = re.sub(r"^从I(?=里面?|当中|中)", "I", s)
        if not focus or not _STASH.fullmatch(s):
            return stopped
        proposal = dialogue.bound(dict(op="stash", target=focus["target"], count=n), items)
        if not proposal or proposal["expected"] != focus["item"]:
            return stopped
        return dict(proposal, op="stash_some", followup=True)
    target = nouns[0][0]
    s = _NOUN.sub("I", s)
    if _STASH.fullmatch(s):
        return dict(op="stash_some", count=n, target=target)
    if _RETRIEVE.fullmatch(s):
        return dict(op="retrieve_some", count=n, target=target)
    return stopped


def correct(text, intent):
    """Rebind only the count. Preserve the entire verified stack and container."""
    item = intent.get("expected")
    if not item or not intent.get("bag") or intent["op"] not in sacks.OPS or not text.isprintable():
        return None
    taking = intent["op"] in ("retrieve", "retrieve_some")
    verb = _TAKE if taking else _PUT
    s = _END.sub("", compact(text))
    s = re.sub(r"^(?:(?:不对|说错了?|我改主意了|等等|等一下|算了还是|还是|那就),?)?", "", s)
    s = _PREFIX.sub("", s)
    s = re.sub(r"^(?:把)?(?:份数|数量|数目)?(?:改成|改到|换成|调成|改为|换为|改|换|要|来|算)?", "", s)
    s = re.sub(rf"^{_MOD}(?:{verb})?", "", s)
    m = _AMOUNT.fullmatch(s)
    count = quantity(m) if m else dialogue.amount(s)
    if count is None or count > item["count"] or count == intent.get("count"):
        return None
    op = "retrieve_some" if taking else "stash_some"
    return dict(intent, op=op, count=count, followup=True)


def panel(intent):
    item = intent["expected"]
    total = item["count"]
    count = intent.get("count", total)
    where = "袋内" if intent["op"] in ("retrieve", "retrieve_some") else "身上"
    summary = f"待确认 · {dialogue.describe(intent)}（{where}共 {total}）"
    examples = [
        "改成" + amount + "份"
        for n, amount in ((1, "一"), (2, "两"), (3, "三"))
        if n <= total and n != count
    ]
    return dict(kind="edit", summary=summary, examples=examples[:2])
