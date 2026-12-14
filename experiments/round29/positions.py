"""Resolve two frames of reference for read-only cards. No game actions."""

import re

import doors
import howto
import key_help
from experiments.round29 import model

_SIDE = doors.SIDE
_DOOR = doors.COUNT + doors.NOUN
_PLAYER = r"(?:我|人物|角色|人)"
_HERO = re.compile(
    rf"{_PLAYER}?(?:现在)?(?:就|正|已经)?(?:(?:站|停)?在|位于){_DOOR}的?{_SIDE}"
)
_TARGET = re.compile(rf"{_DOOR}(?:就)?在(?:{_PLAYER}的?)?{_SIDE}")
_NEXT = re.compile(rf"(?:{_PLAYER}的?)?{_SIDE}有{_DOOR}")
_UNCLEAR = re.compile(
    r"要是|假如|如果|除非|假设|还是|可能|也许|不在|并非|不是|大概|不知道|"
    r"对面|方向不|说不|[问说]我|问你|[他她]|听说|[多两二三四五六七八九十0-9]格|距离|脚下|在门上$"
)
_HELP = dict(op="help", key_query=True)


def relative(scene):
    """Return a direction from the player toward the door, or no relation."""
    for pattern in (_HERO, _TARGET, _NEXT):
        if match := pattern.fullmatch(scene):
            side = doors.COMPASS[match[1]]
            if pattern is _HERO:
                x, y = doors.OFFSET[side]
                return doors.DIRECTION[-x, -y]
            return side
    return None


def parts(text):
    clean = model.old.normalize(text).rstrip("。")
    split = model._BOUNDARY.split(clean)
    if len(split) == 1:
        for pattern in (_HERO, _TARGET, _NEXT):
            match = pattern.match(clean)
            if match and re.match(
                r"(?:该|要|请问|教|如何|怎样|怎么|咋|向|往|朝|开|打开|关|合上)",
                clean[match.end() :],
            ):
                split = [match[0], clean[match.end() :]]
                break
    if len(split) != 2:
        return "", text, None
    scene, q = split
    side = relative(scene)
    if side and "门" not in q:
        q = re.sub(r"((?:打开|关上|开|合上|关))它", r"\1门", q)
    return scene, q, side


def corrected(text, request):
    """Keep the original gates for key queries. Recheck direction in the clause."""
    if request.get("key_path") or not model.old.valid(text):
        return request
    scene, q, side = parts(text)
    if not scene:
        # Unparsed relative clauses must never silently become absolute directions.
        if request.get("key_topic") in ("open", "close") and _HERO.match(
            model.old.normalize(text)
        ):
            return _HELP.copy()
        return request
    if "门" in scene and _UNCLEAR.search(scene):
        return _HELP.copy()
    if (
        key_help.OTHER.search(text)
        or model.blocked(text)
        or model._DEPENDENT.search(scene)
    ):
        return _HELP.copy() if side else request
    if not side and not model._OBSERVATION.search(scene):
        return request
    query = key_help.parse(q)
    if not query or query.get("key_topic") not in ("move", "open", "close"):
        return request
    return adjust(query, side)


def adjust(request, side):
    if side and request.get("key_topic") in ("open", "close"):
        if request.get("key_direction", side) != side:
            return _HELP.copy()
        return dict(request, key_direction=side)
    return request


def bind(guide):
    """Both the proposed topic and direction must describe the same door."""

    def classify(text):
        scene, q, side = parts(text)
        if not scene and _HERO.match(model.old.normalize(text)):
            return "none", 0.0
        if "门" in scene and _UNCLEAR.search(scene):
            return "none", 0.0
        if side and howto.rules(q)[0] in ("open", "close"):
            if model.blocked(text) or model._UNSUPPORTED.search(text):
                return "none", 0.0
            try:
                if key_help.direction(q) not in (None, side):
                    return "none", 0.0
            except ValueError:
                return "none", 0.0
            return guide(q)
        return guide(text)

    def direction_text(text):
        _, q, side = parts(text)
        if side and howto.rules(q)[0] in ("open", "close"):
            return doors.DIR_CN[side]
        return model.focus(text)

    classify.kind = "positions-" + guide.kind
    classify.threshold = guide.threshold
    classify.direction_text = direction_text
    classify.reject_key = model.reject_key
    classify.correct_key = corrected
    return classify


def load():
    return bind(model.single())
