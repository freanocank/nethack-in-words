"""A walk and a separate, quantity-aware pickup, each with its own approval."""

import re
import unicodedata

import intents
import route_steps
import route_walk

HINT = "没有移动或拾取。请只指定一堆，例如「去捡右边的两枚金币」。"
_LEAD = (
    r"(?:(?:好|行|好吧|行吧|就这么办|那就|劳驾|拜托啦?|帮我个忙),?)?"
    r"(?:咱们|我想|我决定|我们|干脆|这次)?"
    r"(?:现在就?|赶紧|先)?(?:请你?|麻烦你?|辛苦你)?"
    r"(?:帮我|帮忙|带我|替我|给我)?(?:先)?"
)
_SIDE = r"(?P<side>正?[左右上下]|[左右][上下])(?:面|侧|方|边|角)?"
_GO = r"(?:去|过去|走过去)"
_TAKE = r"(?:捡起?|拾取|拣起?)"
_DONE = r"(?:捡起来|捡起|捡了|拾起来|拾取|拿走|收起来)"
_AMOUNT = rf"(?P<amount>{intents._NUM})枚"
_PILE = r"(?:地上的)?(?:[那这]一?堆)?(?:金币|钱堆|钱)"
_OBJECT = rf"(?:{_PILE}|{_AMOUNT}金币)"
_FORMS = tuple(
    re.compile(body)
    for body in (
        rf"{_GO}{_TAKE}(?:{_SIDE}的?)?{_OBJECT}",
        rf"{_GO}{_SIDE}{_TAKE}{_OBJECT}",
        rf"{_GO}把(?:{_SIDE}的?)?{_PILE}(?:都|全部)?{_DONE}",
        rf"{_GO}{_SIDE}把{_PILE}{_DONE}",
        rf"走到(?:{_SIDE}的?)?{_PILE}(?:那儿|那里|那边)?,?再?(?:{_DONE}|{_TAKE}{_AMOUNT})",
    )
)
_PREFIX = re.compile(_LEAD)
_STOP = re.compile(route_walk._STOP)
_TRIGGER = re.compile(r"捡|拾|拣|拿走|收起来")


def parse(text):
    if not ("金币" in text or "钱" in text) or not _TRIGGER.search(text):
        return None
    if "去" not in text and "走到" not in text:
        return None
    denied = route_steps.rejected(HINT)
    if not text.isprintable() or len(text) > 80:
        return denied
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line):
        return denied
    line = line.replace(" ", "")
    clauses = line.split(",")
    if len(clauses) > 1:
        if _STOP.fullmatch(clauses[-1]):
            line = ",".join(clauses[:-1])
        elif _STOP.fullmatch(clauses[0]):
            line = ",".join(clauses[1:])
    body = _PREFIX.sub("", line, count=1).removesuffix("吧")
    for form in _FORMS:
        if match := form.fullmatch(body):
            raw = match.groupdict().get("amount")
            amount = None
            if raw is not None:
                if raw.startswith("0") or ("两" in raw and raw != "两"):
                    return denied
                amount = intents._repeat("pickup_some", raw).get("count")
                if not amount:
                    return denied
            return dict(
                op="route_walk",
                stairs="",
                direct=True,
                limit=20,
                gold_side=match["side"] or "",
                collect_count=amount,
            )
    return denied


# A recognised lead can only qualify a complete movement-and-pickup command.
# A classifier never sees the map and never supplies a target or a number.
_KNOWN = re.compile(
    r"(?:先|劳驾|咱们|好啊|好嘞|好的|带我|帮帮我|帮我|干脆|快|快些|快点|我们|我想|拜托|替我|有劳了|"
    r"现在|直接|立刻|立马|给我|请|请你|请帮忙|请替我|赶忙|赶快|这回|这就|马上|马上就|麻烦|麻烦帮忙|麻烦您)[,，]?"
)
# Keep the extra lead short. Exclude directions, quantities, negation, reports,
# past or delayed actions and additional game verbs before calling MiniLM.
_EXTRA = re.compile(
    r"([那就这次回现在先好呀啊嘞嗯行吧咱们我想决定干脆快点赶忙紧马立刻直接请您你麻烦辛苦替给帮劳驾有拜托还带，,]{1,8}?)"
    r"(去.+|过去.+|走到.+)"
)


def recognize(text, clock, adviser):
    plan = clock.measure("parse_ms", parse, text)
    if (
        not plan
        or plan["op"] == "route_walk"
        or len(text) > 80
        or not text.isprintable()
    ):
        return plan
    if lead := _KNOWN.match(text):
        known = clock.measure("parse_ms", parse, text[lead.end() :])
        if known and known["op"] == "route_walk":
            return known
    fetch = getattr(adviser, "fetch", None)
    if not fetch or not (match := _EXTRA.fullmatch(text)):
        return plan
    candidate = clock.measure("parse_ms", parse, match[2])
    if not candidate or candidate["op"] != "route_walk" or not adviser.has_fetch():
        return plan
    try:
        if clock.measure("model_ms", fetch, text) is True:
            return dict(candidate, fetch_model=True)
    except Exception:
        return plan
    return plan
