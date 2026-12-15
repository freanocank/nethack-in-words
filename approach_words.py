"""Extract one explicit target for a walk proposal. The classifier may only veto."""

import re
import unicodedata

import door_walk
import intents
import route_steps

_TARGET = re.compile(
    rf"(?:{door_walk._SIDE})?(?:那(?:一?[扇道个])?)?"
    r"(?:关着的|闭着的)?(?:房门|大门|门)"
)
_MOVE = re.compile(
    r"走|挪|移动|前往|去|靠近|靠到|靠过去|[往朝向]地标(?:口|前|边|旁边?)?靠|带我到|送我到|领我到|停在|抵达|到地标|前进"
)
_LEAVE = re.compile(r"(?:先)?(?:别|不要|不)(?:把门打开|开门?|打开门?|往里走|进去|进门)")
_CONFLICT = re.compile(
    r"从|离|回|出|原处|起点|经由|那头|那一头|靠着我|这|刚|另一|那边|我在|我站|[左右东西南北]|上|下(?!来)|[0-9零〇一二两三四五六七八九十百千万几半]|格|步|回合|米|扇|门"
    r"|已|曾|方才|让我|你叫|他叫|说|提过|背面|背后|到过|去了|到了地标|地标(?:口|边上?|旁边?|前面?|那里|那儿|跟前)?了"
    r"|别|不|没|取消|算了|改|撤|放弃|停手|等|如果|要是|假如|万一|若|倘|再|然后|顺便|之后|接着"
    r"|走过(?!去)|过去了|去过|穿|进地标|地标后|地标内|进入|进去|绕|退|回去|返回|离开|远离|避|路过|越过|通过|冲|跑|里|外|后面|前面有"
    r"|怪|敌|宠物|钱|金币|陷阱|暗|隐藏|锁|开|关|拿|捡|拾|搜索|调查|吃|喝|打|踢|扔|丢|放|箱|楼|背包|原地|最近|最远|随便"
)
_QUERY = re.compile(r"怎么走|路线|路径|按键|画路|地图|标记|远看|查看|在哪|哪里")


def clauses(text, stop, leave, default_limit=20):
    """Separate only explicit stop conditions, opt-outs and one valid cap."""
    if len(text) > 80 or not text.isprintable() or _QUERY.search(text):
        return
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line):
        return
    parts = []
    limit = None
    for part in line.replace(" ", "").split(","):
        if leave.fullmatch(part) or re.fullmatch(
            stop, part.replace("碰上", "碰到").replace("遇上", "遇到")
        ):
            continue
        if cap := door_walk._LIMIT.fullmatch(part):
            raw = cap[1]
            if limit or raw.startswith("0") or "两" in raw and raw != "两":
                return
            limit = intents._repeat("move", raw).get("count")
            if not limit:
                return
        elif part:
            parts.append(part)
        else:
            return
    return ",".join(parts), limit or default_limit


def candidate(text, stop):
    if "门" not in text or not (parsed := clauses(text, stop, _LEAVE)):
        return
    body, limit = parsed
    target = _TARGET.search(body)
    if (
        not target
        or body.count("门") != 1
        or ("手边" in body and not re.search("[左右]手边", target[0]))
    ):
        return
    masked = body[: target.start()] + "地标" + body[target.end() :]
    if not _MOVE.search(masked) or not re.fullmatch(r"[\u4e00-\u9fff,?]+", masked):
        return
    # Leave questions, quotations and commentary visible to the scorer.
    rest = (
        masked.replace("地标边上", "地标边")
        .replace("地标那里", "地标那儿")
        .replace("停一下", "停")
        .replace("停下", "停")
    )
    if _CONFLICT.search(rest):
        return
    side = (target["side"] or "").translate(door_walk._COMPASS)
    return masked, dict(
        op="route_walk",
        stairs="",
        direct=True,
        door_last=False,
        door_side=side,
        limit=limit,
    )


def recognize(text, stop, clock, score):
    plan = clock.measure("parse_ms", door_walk.parse, text, stop)
    if not score or plan and plan["op"] == "route_walk":
        return plan
    pair = clock.measure("parse_ms", candidate, text, stop)
    if not pair:
        return plan
    return classify(pair, clock, score, door_walk.HINT)


def classify(pair, clock, score, hint):
    masked, request = pair
    denied = route_steps.rejected(hint)
    try:
        value = clock.measure("model_ms", score, masked)
        if score.threshold <= value <= 1:
            return dict(request, approach_model=True)
    except Exception as error:
        return dict(denied, error=type(error).__name__)
    return dict(denied, approach_model=True)
