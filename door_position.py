"""Adjacent-door requests with an explicit player or door position."""

import re
import unicodedata

import doors

CONFLICT = "位置和方向不一致。请直接说要操作哪边的门。没有开关门。"
# Here a direction describes a position. Do not consume a movement prefix
# (向, 往, 朝) or treat standing on the threshold as north of the door.
_SIDE = r"正?(左上|左下|右上|右下|东南|东北|西北|西南|头顶|[上下左右东西南北])(?:手边?|边|面|侧|方|头|角|方向)?(?:[1一]格)?"
_DOOR = doors.COUNT + doors.NOUN
_PLAYER = r"(?:我|角色|人物|人)"
HERO = re.compile(
    rf"{_PLAYER}?(?:现在)?(?:就|正|已经)?(?:(?:站|停)?在|位于){_DOOR}的?{_SIDE}"
)
TARGET = re.compile(rf"{_DOOR}(?:就)?在(?:{_PLAYER}的?)?{_SIDE}")
EXISTS = re.compile(rf"(?:{_PLAYER}的?)?{_SIDE}有{_DOOR}")
# Even an unrecognized player-relative statement must not fall back to
# interpreting the player's position as the direction to the door.
_RELATION = re.compile(
    r"(?:站|在|位于|离|靠).{0,6}门的?(?:正)?[东西南北左右上下]|"
    r"门(?:就)?在.{0,4}[东西南北左右上下]|[东西南北左右上下].{0,4}有.{0,5}门"
)
_BLOCK = re.compile(
    r"刚|点|选|指的|看过|之前|那边|另一|另外|门口|门外|门后|门前|门边|那一边|"
    r"前面|后面|对面|两|几|多|[2-9]|[二三四五六七八九十]|门上$"
)
# Looser, object-free imperatives are sent to the existing local scorer.
_END = {
    "open": r"(?:一开|一下|一下子|一把|开)?",
    "close": r"(?:一关|一下|一下子|起来|严实点|严实些|严点|严实|住|紧一点)?",
}
_CASUAL = {
    op: re.compile(
        rf"(?:{doors.PREFIX}|劳驾你?|拜托你?|快)?(?:帮我|给我|替我)?(?:把它|把这扇门|把门|给它|给)?"
        rf"{verb}{_END[op]}(?:它|了它)?{doors.SUFFIX}"
    )
    for op, verb in doors.VERBS.items()
}


def read(text):
    """Return (decision, optional candidate), or None outside this construction."""
    if (
        not text.isprintable()
        or len(text) > 90
        or "门" not in text
        or not doors.TRIGGER.search(text)
    ):
        return None
    clean = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!~")
    for pattern in (HERO, TARGET, EXISTS):
        match = pattern.match(clean)
        if match:
            break
    else:
        if _RELATION.search(clean) and not doors.QUERY.search(clean):
            return doors.rejected(), None
        return None

    scene = match[0]
    tail = clean[match.end() :].removeprefix(",")
    if not tail or _BLOCK.search(scene) or _BLOCK.search(tail):
        return doors.rejected(), None
    side = doors.COMPASS[match[1]]
    if pattern is HERO:
        dx, dy = doors.OFFSET[side]
        side = doors.DIRECTION[-dx, -dy]

    plan = doors.simple(tail)
    if plan:
        if plan.get("direction", side) != side:
            return doors.rejected(CONFLICT), None
        return dict(op=plan["op"], direction=side, door=True), None
    for op, pattern in _CASUAL.items():
        if pattern.fullmatch(tail):
            return doors.rejected(), dict(op=op, direction=side, door=True)
    return doors.rejected(), None
