"""Bind an exact destination before asking the frozen approach classifier."""

import re

import approach_words
import door_walk
import route_steps
import route_walk
import route_words

STAIR = re.compile(r"(?P<stairs>[上下])楼梯")
PILE = re.compile(rf"(?:{door_walk._SIDE})?(?:地上的)?(?:那一?堆)?(?:金币|钱堆|钱)")
NO_PICK = re.compile(
    r"(?:先)?(?:别|不要|不)(?:捡起?|拾取|拿走?|捡起来|收起来)(?:金币|钱)?"
)
NO_LEVEL = re.compile(r"(?:先)?(?:别|不要|不)(?:上下楼|换层|[上下](?:楼梯?|去))")
PLACE = re.compile(
    r"(?:所在的?(?:位置|那一?格|格子)|那一?格|那个位置|那里|那儿|那边|所在格|上(?!面|方|边|楼|去))"
)
TRAVEL = re.compile(r"到|走去|走回|挪|移动|去|送我|领我|带我|前往|靠近|抵达|往|朝|停在")
OTHER = re.compile(
    r"旁|附近|边|靠|跟前|地标前|地标后|之前|之后|相邻|爬|穿|过了|层|地标的|枚|块|堆|拣|收起|踩|地标口"
)
# Keep the no-model fallback intentionally narrow. Old forms with an explicit
# monster stop are handled by the original parser before this adapter.
DIRECT = re.compile(r"(?:请|帮我|先)?(?:走到|走去|前往|回到|走回)地标(?:那里)?")
HINT = "没有移动。请说清要走到哪一格，例如「走到下楼梯」或「走到左边的金币」。换层和拾取请单独提出。"


def target(text, stairs, gold):
    if "楼梯" in text and stairs:
        if not STAIR.search(text) or not TRAVEL.search(text):
            return
        # Preserve explicit traversal commands and route-only questions.
        if re.fullmatch(
            r"(?:请|帮我|直接|我要|我想)?(?:走|爬)?[上下]楼梯[吧。！]?", text
        ):
            return
        return "stairs"
    if (
        gold
        and ("金币" in text or "钱堆" in text or "堆钱" in text)
        and TRAVEL.search(text)
    ):
        return "gold"


def candidate(text, kind):
    stair = kind == "stairs"
    parts = approach_words.clauses(
        text, route_walk._STOP, NO_LEVEL if stair else NO_PICK
    )
    if not parts:
        return
    body, limit = parts
    m = (STAIR if stair else PILE).search(body)
    if not m or "地标" in body:
        return
    before, after = body[: m.start()], body[m.end() :]
    if stair:
        if (
            re.search(r"[走爬]$", before)
            or re.fullmatch(r"(?:请|帮我|先)?去", before)
            and not after
        ):
            return
        side = None
    else:
        if "手边" in body and not re.search("[左右]手边", m[0]):
            return
        side = (m["side"] or "").translate(door_walk._COMPASS)
    where = PLACE.match(after)
    if where:
        after = after[where.end() :]
    # Normalize only the destination phrase and an explicit return to that
    # destination. Never drop a preceding story, negation, or second action.
    before = re.sub(r"(?:走回|回到)$", "走到", before)
    masked = before + "地标" + ("那里" if where else "") + after
    rest = masked.replace("那里", "那儿").replace("停下", "停")
    if (
        not re.fullmatch(r"[\u4e00-\u9fff,?]+", masked)
        or not approach_words._MOVE.search(masked)
        or approach_words._CONFLICT.search(rest)
        or OTHER.search(rest)
    ):
        return
    request = dict(
        op="route_walk", direct=True, limit=limit, stairs=m["stairs"] if stair else ""
    )
    if side is not None:
        request["gold_side"] = side
    return masked, request


def recognize(game, text, clock):
    kind = target(text, game.stair_walk, game.gold_walk)
    if (
        not kind
        or approach_words._QUERY.search(text)
        or route_walk._ROUTE.search(text)
        or route_words._CUE.search(text)
    ):
        return
    if kind == "gold":
        # Do not steal a positive fetch or an explicit pickup quantity.
        body = NO_PICK.sub("", text)
        if re.search("捡|拿|拾|拣|收起", body):
            return
    old = route_walk.stair_request if kind == "stairs" else route_walk.gold_request
    request = clock.measure("parse_ms", old, text)
    if request and request["op"] == "route_walk":
        return request
    pair = clock.measure("parse_ms", candidate, text, kind)
    if pair and DIRECT.fullmatch(pair[0]):
        return pair[1]
    if not pair or not game.approach_filter:
        return route_steps.rejected(HINT)
    return approach_words.classify(pair, clock, game.approach_filter, HINT)
