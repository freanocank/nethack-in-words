"""Normalize a single, explicitly requested change before route confirmation."""

import re
import unicodedata

import intents
import walk_edits

# Only complete request phrases. Never remove an arbitrary leading clause.
_START = re.compile(
    r"(?:那|那么)?(?:我看|我想|我只想|我就想|咱们|还是)?"
    r"(?:这回|这次|本次|这趟|暂时|现在)?(?:还是)?"
    r"(?:我想|只想|先)?(?:请你?|麻烦你?)?(?:帮我|替我|给我)?"
)
_END = re.compile(
    r"(?:就(?:好|行了?|够了?|可以了?|成|停下?|收住|得了)|即可|好了|得了|看看|试试(?:看)?)?"
    r"(?:吧|呀|啊|呗|啦)?$"
)
_COUNT = rf"(?P<n>{intents._NUM})(?:小?步|个?格子?)"
_SUBJECT = r"(?:把)?(?:这段路?|这条路|这次的?|本次的?|这回的?|它)?(?:总步数|步数|距离|路程|上限|总数)?"
_MOTION = r"(?:先|就|暂时)?(?:只|试着|总共|一共)?(?:往前)?(?:走|迈出?|挪|前进|移动)"
_ADJUST = r"(?:改[为成到]|调[为成到]|定[为成在]|设[为成]|换成|只要)"
_REPEAT = r"(?:再|稍微|额外)?(?:往前)?"
_BODIES = tuple(
    (op, re.compile(_SUBJECT + body + _COUNT))
    for op, body in (
        ("move", rf"(?:{_ADJUST}(?:{_MOTION})?|{_MOTION})"),
        ("raise_to", r"(?:增加|加|延长|调高)到"),
        ("lower_to", r"(?:减少|减|缩短?|调低)到"),
        ("more", rf"{_REPEAT}(?:多(?:往前)?(?:走|挪|迈|加)|增加|加上?|添|延长)"),
        ("less", rf"{_REPEAT}(?:少(?:往前)?(?:走|挪|迈)|减少|减掉?|减去|缩短|扣掉?)"),
    )
)
_HALF = re.compile(r"(?:先|只|就)?(?:走到?一半|走半程|把步数减半|步数减半)")
_ALL = re.compile(
    r"(?:直接|一口气|都)?(?:走完(?:它|这段路?|全程|这条路|剩下的路线)|走到终点)|(?:把)?(?:这段路?|整段|这条路|余下这段)(?:都)?走完"
)


def parse(text):
    if not text.isprintable() or len(text) > 40:
        return None
    s = unicodedata.normalize("NFKC", text).rstrip("。!")
    if walk_edits._SPLIT.search(s):
        return None
    s = _START.sub("", s.replace(" ", ""), count=1)
    s = _END.sub("", s, count=1)
    if _HALF.fullmatch(s):
        return "half", 0
    if _ALL.fullmatch(s):
        return "all", 0
    for op, body in _BODIES:
        if match := body.fullmatch(s):
            value = match["n"]
            if value.startswith("0") or ("两" in value and value != "两"):
                return None
            n = intents._repeat("move", value).get("count")
            if n:
                return op, n
    return None
