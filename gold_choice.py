"""Resolve a reply against the displayed list only. Never send game input."""

import re
import unicodedata

import intents
from route_words import stamp

_PREFIX = r"(?:我)?(?:就)?(?:想?(?:要|选|选中|选择|选定|拿|捡))?"
_DIRECTION = r"正?[上下左右东西南北]|[左右][上下]|[东西][南北]"
_PILE = r"(?:[那这]一?)?(?:堆|个)(?:金币|钱)?|金币|钱堆"
_SIDE = re.compile(
    rf"{_PREFIX}(?P<side>{_DIRECTION})(?:边|面|角|侧|方)?的?(?:{_PILE})?吧?"
)
_ORDINAL = re.compile(
    rf"{_PREFIX}(?:列表里?的?)?第(?P<n>{intents._NUM})(?:个|堆|项)(?:金币|钱)?吧?"
)
_COUNT = re.compile(rf"(?:只)?(?:拿|捡起?|拾取)(?P<n>{intents._NUM})枚(?:金币)?")
_COMPASS = {"东北": "右上", "东南": "右下", "西北": "左上", "西南": "左下"}
_CARDINAL = str.maketrans("东西南北", "右左下上")


def side(frame, point):
    x, y = point
    return ("左" if x < frame.x else "右" if x > frame.x else "") + (
        "上" if y < frame.y else "下" if y > frame.y else ""
    )


def choices(frame, cells):
    return [dict(x=x, y=y, side=side(frame, (x, y))) for x, y in cells]


def ask(game, request, cells):
    if len(cells) > 20:
        return "金币超过 20 堆，请先限定方位。没有移动。"
    entries = choices(game.frame, cells)
    game.ask("gold_choice", request, entries)
    game.pending["stamp"] = stamp(game.frame)
    goal = "只走到金币所在格"
    if "collect_count" in request:
        n = request["collect_count"]
        goal = f"抵达后核对 {n} 枚金币" if n else "抵达后核对整堆金币"
    labels = [entry["side"] for entry in entries]
    example = ""
    for label in labels:
        if labels.count(label) == 1:
            name = "正" + label + "方" if len(label) == 1 else label
            example = f"或「{name}那堆」"
            break
    return f"有 {len(cells)} 堆金币符合条件，{goal}。点选坐标，也可说「第 2 堆」{example}。选好还要确认路线。"


def number(raw):
    if raw.startswith("0") or ("两" in raw and raw != "两"):
        return None
    return intents._repeat("move", raw).get("count")


def select(frame, question, cells, text):
    if (
        question["stamp"] != stamp(frame)
        or question["choices"] != choices(frame, cells)
        or not text.isprintable()
        or len(text) > 48
    ):
        return None
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line):
        return None
    name, sep, amount = line.replace(" ", "").partition(",")
    if re.search(r"[上下](?:一?个|一?堆|一?项)", name):
        return None
    plan = question["intent"].copy()
    if sep:
        count = _COUNT.fullmatch(amount)
        if "collect_count" not in plan or not count or not (n := number(count["n"])):
            return None
        plan["collect_count"] = n
    if index := _ORDINAL.fullmatch(name):
        n = number(index["n"])
        if not n or n > len(cells):
            return None
        point = cells[n - 1]
    elif match := _SIDE.fullmatch(name):
        label = match["side"]
        label = _COMPASS.get(label, label.translate(_CARDINAL))
        if label.startswith("正"):
            candidates = [p for p in cells if side(frame, p) == label[1:]]
        else:
            candidates = [p for p in cells if label in side(frame, p)]
        if len(candidates) != 1:
            return None
        point = candidates[0]
    else:
        return None
    plan["gold_at"] = tuple(point)
    return plan
