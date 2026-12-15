"""Adjacent-door requests with an explicit player or door position."""

import re
import unicodedata

import doors
import glance

CONFLICT = "位置和方向不一致。请直接说要操作哪边的门。没有开关门。"
# Here a direction describes a position. Do not consume a movement prefix
# (向, 往, 朝) or treat standing on the threshold as north of the door.
_SIDE = r"正?(左上|左下|右上|右下|东南|东北|西北|西南|头顶|[上下左右东西南北])(?:手边?|边|面|侧|方向|方|头|角)?(?:[1一]格)?"
_DOOR = doors.COUNT + doors.NOUN
_PLAYER = r"(?:我人?|角色|人物|人)"
HERO = re.compile(
    rf"{_PLAYER}?(?:现在)?(?:就|正|已经)?(?:(?:站|停)?在|位于){_DOOR}的?{_SIDE}"
)
TARGET = re.compile(rf"有?{_DOOR}(?:就)?在(?:{_PLAYER}的?)?{_SIDE}")
EXISTS = re.compile(
    rf"(?:(?:我)?(?:能)?看(?:到|见)|{_PLAYER}的?)?{_SIDE}(?:紧?挨着我)?有"
    rf"{doors.COUNT}(?:(?P<before>开着|关着)的)?{doors.NOUN}(?P<after>开着|关着)?"
)
_AIM = re.compile(rf"(?:朝着?|向|往){_SIDE}")
_OBSERVE = re.compile(r"看(?!到|见)|观察|瞧|瞅|查")
_LOOK = re.compile(
    rf"(?:请你?|能不能|能|可以|麻烦你?|帮忙|帮我|先|只){{0,3}}"
    rf"(?:远看|查看|观察|看看|瞧瞧|瞅瞅|看|瞧|瞅|查)(?:一下|下|一眼)?"
    rf"(?:它|{_DOOR}(?:的状态)?|[那这]一?格|是啥|是什么)?(?:吧|吗|呢)?[?]?"
)
# Even an unrecognized player-relative statement must not fall back to
# interpreting the player's position as the direction to the door.
_RELATION = re.compile(
    r"(?:站|在|位于|离|靠).{0,6}门的?(?:正)?[东西南北左右上下]|"
    r"门(?:就)?在.{0,4}[东西南北左右上下]|[东西南北左右上下].{0,4}有.{0,5}门"
)
_BLOCK = re.compile(
    r"刚|点过|点击|选|指的|看过|之前|那边|另一|另外|门口|门外|门后|门前|门边|那一边|"
    r"前面|后面|对面|两|几|多|[2-9]|[二三四五六七八九十]|门上$"
)
# Looser, object-free imperatives are sent to the existing local scorer.
_END = {
    "open": r"(?:一开|一下|一下子|一把|开)?",
    "close": r"(?:一关|一下|一下子|起来|严实点|严实些|严点|严实|住|紧一?点)?",
}
_CASUAL = {
    op: re.compile(
        rf"(?:{doors.PREFIX}|劳驾你?|拜托你?|快)?(?:帮我|给我|替我)?(?:把它|把这扇门|把门|给它|给)?"
        rf"{verb}{_END[op]}(?:它|了它)?{doors.SUFFIX}"
    )
    for op, verb in doors.VERBS.items()
}


def model_input(text, candidate):
    """Consume the optional classifier input before the intent can be recorded."""
    return candidate.pop("score_text", text)


def read(text):
    """Return (decision, optional candidate), or None outside this construction."""
    if not text.isprintable() or len(text) > 90 or "门" not in text:
        return None
    clean = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!~")
    looking = _OBSERVE.search(clean)
    action = doors.TRIGGER.search(clean)
    if not (action or looking):
        return None
    for pattern in (HERO, TARGET, EXISTS):
        match = pattern.match(clean)
        if match:
            break
    else:
        if looking and _RELATION.search(clean):
            return glance.rejected(), None
        if _RELATION.search(clean) and not doors.QUERY.search(clean):
            return doors.rejected(), None
        return None

    scene = match[0]
    tail = clean[match.end() :].removeprefix(",")
    inspect = looking and _LOOK.fullmatch(tail)
    if not action and (not inspect or _BLOCK.search(scene)):
        return glance.rejected(), None
    if not tail or _BLOCK.search(scene) or _BLOCK.search(tail):
        return doors.rejected(), None
    side = doors.COMPASS[match[1]]
    if pattern is HERO:
        dx, dy = doors.OFFSET[side]
        side = doors.DIRECTION[-dx, -dy]
    if inspect:
        return dict(op="glance", target=side), None

    expected = None
    if pattern is EXISTS:
        if match["before"] and match["after"]:
            return doors.rejected(), None
        state = match["before"] or match["after"]
        if state:
            expected = "open" if state == "关着" else "close"
    request = tail
    if aim := _AIM.match(tail):
        if doors.COMPASS[aim[1]] != side:
            return doors.rejected(CONFLICT), None
        tail = tail[aim.end() :]
    plan = doors.simple(tail)
    if plan:
        if plan.get("direction", side) != side or (expected and expected != plan["op"]):
            return doors.rejected(CONFLICT), None
        return dict(op=plan["op"], direction=side, door=True), None
    for op, pattern in _CASUAL.items():
        if (not expected or expected == op) and pattern.fullmatch(tail):
            return doors.rejected(), dict(
                op=op, direction=side, door=True, score_text="门，" + request
            )
    return doors.rejected(), None
