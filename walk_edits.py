"""Revise only the displayed length of a pending, previously previewed walk."""

import re
import unicodedata

import intents

_INTRO = (
    r"(?:(?:不对|说错了|口误|改口|更正一下),?)?(?:请|帮我|麻烦你?|替我)?(?:这次|这回)?"
)
_FINISH = r"(?:吧|就好|就行了?|好了|就够了?|即可)?"
_COUNT = rf"(?P<count>{intents._NUM})[步格]"
_ABSOLUTE = r"(?:(?:把)?步数)?(?:改[成为到]?|调[成到]|换成|改为|设为|最多|至多)(?:先|只)?(?:走|前进)?"
_DELTA = r"(?:比(?:刚才|原来|现在|之前)(?:的)?|再)?"
_FORMS = tuple(
    (kind, re.compile(_INTRO + "(?:" + expr + ")" + _FINISH))
    for kind, expr in (
        ("move", rf"(?:{_ABSOLUTE}|(?:先|只|就|先只)?走){_COUNT}"),
        ("move", rf"(?:先)?按{_COUNT}来"),
        ("more", rf"{_DELTA}(?:多走|增加|加上?){_COUNT}"),
        ("less", rf"{_DELTA}(?:少走|减少|减掉?|减去){_COUNT}"),
        ("half", r"(?:把)?步数减半|只走刚才的一半"),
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
        "more": current + n,
        "less": current - n,
        "all": total,
        "half": current // 2 if current % 2 == 0 else 0,
    }.get(kind, 0)
    if 1 <= limit <= min(total, 20):
        return limit
    return None
