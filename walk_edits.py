"""Revise only the displayed length of a pending, previously previewed walk."""

import re
import unicodedata

import intents

_INTRO = (
    r"(?:(?:不对|说错了|口误|改口|更正一下),?)?"
    r"(?:请|帮我|给我|麻烦你?|替我|我想|那就)?(?:先)?"
    r"(?:把)?(?:这次|这回|这段路?)?(?:步数|距离|路程)?"
)
_FINISH = r"(?:吧|就好|就行了?|好了|就够了?|即可)?"
_COUNT = rf"(?P<count>{intents._NUM})[步格]"
_ABSOLUTE = (
    r"(?:改[成为到]?|调[成到]|换成|设[为成]|填|定[成为])?"
    r"(?:最多|至多|一共|总共)?(?:先|只|就|先只)?(?:走|前进)"
)
_SET = r"(?:改[成为到]?|调[成到]|换成|设[为成]|填|定[成为])(?:最多|至多)?|最多|至多"
_BASE = r"(?:比(?:刚才|刚刚|原来|现在|之前)(?:定)?的?|在原来的?基础上)?"
_DELTA = rf"{_BASE}(?:再(?:往前)?)?"
_FORMS = tuple(
    (kind, re.compile(_INTRO + "(?:" + expr + ")" + _FINISH))
    for kind, expr in (
        ("move", rf"(?:{_ABSOLUTE}|{_SET}){_COUNT}"),
        ("move", rf"(?:先|就)?按{_COUNT}来"),
        ("raise_to", rf"(?:增加|加|延长|调高)到{_COUNT}"),
        ("lower_to", rf"(?:减少|减|缩短?|调低)到{_COUNT}"),
        ("more", rf"再走多{_COUNT}"),
        ("more", rf"{_DELTA}(?:多走|增加|加上?|添|延长|调高|往上调){_COUNT}"),
        ("less", rf"{_DELTA}(?:少走|减少|减掉?|减去|扣掉?|缩短|调低|往下调){_COUNT}"),
        ("half", r"步数减半|只走刚才的一半"),
        ("all", r"(?:走完剩下的路线|走完全程|走到原定终点)"),
    )
)
_SPLIT = re.compile(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]")


def parse(text):
    if not text.isprintable() or len(text) > 48:
        return None
    s = unicodedata.normalize("NFKC", text).rstrip("。!")
    if _SPLIT.search(s):
        return None
    for kind, form in _FORMS:
        if match := form.fullmatch(s.replace(" ", "")):
            if kind in ("half", "all"):
                return kind, 0
            value = match["count"]
            if value.startswith("0") or ("两" in value and value != "两"):
                return None
            n = intents._repeat("move", value).get("count")
            if n:
                return kind, n
    return None


def resolve(edit, current, total):
    if type(current) is not int or not 1 <= current <= min(total, 20) or not edit:
        return None
    kind, n = edit
    limit = {
        "move": n,
        "raise_to": n if n >= current else 0,
        "lower_to": n if n <= current else 0,
        "more": current + n,
        "less": current - n,
        "all": total,
        "half": current // 2 if current % 2 == 0 else 0,
    }.get(kind, 0)
    if 1 <= limit <= min(total, 20):
        return limit
    return None
