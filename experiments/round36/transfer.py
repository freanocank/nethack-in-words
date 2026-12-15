"""Offline-only probes of pickup quantity classifiers on walking language."""

import re
import unicodedata

import intents
import walk_edits

_NUMBER = re.compile(intents._NUM + r"[步格]")
_SAFE = re.compile(
    r"(?:请|先|帮我|给我|再|这次|这回|步数|这段|距离|数量|比刚才|比原来|原先|之前|刚才|一点|那就|就|好|了|才对|只|一共|总共|按|来|把|到|为|成|走|多|少|改|调|换|设|填|定|加|减|去|掉|增|扣|缩|短|长|延|添|限|制|最|上|吧|行|够|#)+"
)


def classify(text, score, clock, mode, explicit=walk_edits.parse):
    exact = explicit(text)
    if (exact and exact[0] in ("half", "all")) or (exact and mode == "hybrid"):
        return exact
    if not text.isprintable() or len(text) > 48:
        return None
    s = unicodedata.normalize("NFKC", text).rstrip("。!")
    if walk_edits._SPLIT.search(s):
        return None
    s = s.replace(" ", "")
    matches = list(_NUMBER.finditer(s))
    if len(matches) != 1:
        return None
    value = matches[0][1]
    if value.startswith("0") or ("两" in value and value != "两"):
        return None
    n = intents._repeat("move", value).get("count")
    mask = _NUMBER.sub("#", s)
    if not n or mask == "#" or not _SAFE.fullmatch(mask):
        return None
    if mode != "raw":
        s = (
            s.replace("步数", "数量")
            .replace("走", "拿")
            .replace("步", "个")
            .replace("格", "个")
        )
    kind, p = clock.measure("model_ms", score, s)
    return (
        (kind, n) if kind in ("move", "more", "less") and p >= score.threshold else None
    )
