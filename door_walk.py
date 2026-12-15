"""Approach one visible closed door. Walking never approves a door command."""

import re
import unicodedata

import doors
import farlook
import intents
import locate
import route_steps
import route_words

HINT = "没有移动。请只指定门的位置，例如「走到左边的门前」，开门需另行确认。"
CHANGED = "未能核实目标仍是关着的门，已停下。"
_TRIGGER = re.compile(
    r"走到|走去|靠近|前往|到.+去|到.*门(?:口|边|前|旁)|去.*门|(?:朝|往).+走|带我到"
)
_SIDE = r"(?P<side>正?[左右上下东西南北]|[左右][上下]|[东西][南北])(?:手边|边|面|侧|方|角)?的?"
_NOUN = (
    rf"(?:(?:{_SIDE})?(?:那(?:一?[扇道个])?)?|(?P<last>这扇|刚才那扇|刚看的那扇))"
    r"(?:关着的|闭着的)?(?:房门|大门|门)(?:口|旁边?|边上?|前面?|跟前|那里|那儿)?"
)
_BODY = tuple(
    re.compile(rf"(?:请你?|麻烦你?|帮我|帮忙|先|只|带我){{0,3}}{expr}(?:吧|去)?")
    for expr in (
        rf"(?:走到|走去|去|前往|靠近|到){_NOUN}",
        rf"(?:朝|往){_NOUN}走",
    )
)
_LIMIT = re.compile(rf"(?:最多|至多)走?({intents._NUM})[步格]")
_LEAVE = re.compile(r"(?:先)?(?:别|不要|不)(?:开门?|打开门?)")
_COMPASS = str.maketrans("东西南北", "右左下上")


def parse(text, stop):
    if "门" not in text or not _TRIGGER.search(text):
        return
    if "怎么走" in text or "路线" in text or "路径" in text or "按键" in text:
        return
    denied = route_steps.rejected(HINT)
    if len(text) > 80 or not text.isprintable():
        return denied
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line):
        return denied
    body = limit = None
    for part in line.replace(" ", "").split(","):
        if re.fullmatch(
            stop, part.replace("遇上", "遇到").replace("碰上", "碰到")
        ) or _LEAVE.fullmatch(part):
            continue
        if cap := _LIMIT.fullmatch(part):
            raw = cap[1]
            if limit or raw.startswith("0") or "两" in raw and raw != "两":
                return denied
            limit = intents._repeat("move", raw).get("count")
            if not limit:
                return denied
        elif body is not None:
            return denied
        else:
            body = part
    for pattern in _BODY:
        if m := pattern.fullmatch(body or ""):
            side = (m["side"] or "").translate(_COMPASS)
            if "手边" in body and not re.search("[左右]手边", body):
                return denied
            return dict(
                op="route_walk",
                stairs="",
                direct=True,
                limit=limit or 20,
                door_side=side,
                door_last=bool(m["last"]),
            )
    return denied


def targets(frame, side):
    def matches(x, y):
        return (
            (not side.startswith("正") or x == frame.x or y == frame.y)
            and ("左" not in side or x < frame.x)
            and ("右" not in side or x > frame.x)
            and ("上" not in side or y < frame.y)
            and ("下" not in side or y > frame.y)
        )

    return [p for p in locate.cells(frame, "plus") if matches(*p)]


def plan(game, request):
    game.path_info = None
    frame = game.frame
    if not game.door_walk or game.native_menu or game.pending or not doors.ready(frame):
        return HINT
    if request["door_last"]:
        seen = game.door_focus
        if (
            not seen
            or seen.at != route_words.stamp(frame)
            or seen.detail != doors.DETAIL["open"]
        ):
            return "请先点选地图上的 +，查看是否为关着的门。没有移动。"
        point = seen.point
    else:
        found = targets(frame, request["door_side"])
        if not found:
            return "指定范围内没有显示 +。没有移动。"
        if len(found) != 1:
            game.locate_info = dict(target="plus", cells=found)
            return f"有 {len(found)} 处 +，请点选其中一格，查看后再说「走到这扇门旁」。没有移动。"
        point = tuple(found[0])
    if frame.cell(*point) != "+" or point in route_words.stamp(frame)[1]:
        return CHANGED
    request["door_at"] = point
    if distance((frame.x, frame.y), point) == 1:
        game.locate_info = dict(target="plus", cells=[list(point)])
        return "已经在 + 旁。可点选该格查看，再决定是否开门。没有移动。"
    return route_words.to_point(game, point)


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def valid(game, request, path):
    return (
        game.door_walk
        and request.get("direct")
        and not request.get("stairs")
        and "gold_side" not in request
        and path.adjacent
        and request.get("door_at") == path.goal
        and distance(path.points[-1], path.goal) == 1
        and game.frame.cell(*path.goal) == "+"
        and path.goal not in route_words.stamp(game.frame)[1]
    )


def verify(game, point, *, arrived=False):
    if game.frame.cell(*point) != "+" or point in route_words.stamp(game.frame)[1]:
        return CHANGED
    result = farlook.inspect_cell(game, *point)
    game.native = game.frame.message
    if not result.ok or result.glyph != "+" or result.detail != doors.DETAIL["open"]:
        return CHANGED + game.hint()
    if arrived:
        if not doors.eligible(game.frame, point, "open"):
            return CHANGED
        game.glance_info = dict(x=point[0], y=point[1], glyph="+", detail=result.detail)
        return "原版已核实是关着的门。可说「打开这扇门」，另行确认。"
    return ""
