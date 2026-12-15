"""Visible checks for one requested step. This module never drives the game."""

from farlook import map_cell
from nhtty import OFFSET, Frame


def _point(value):
    return isinstance(value, (list, tuple)) and len(value) == 2 and map_cell(*value)


def status(frame):
    if frame is None or frame.dead or frame.mode != "play":
        return "请先回到游戏地图。"
    if not map_cell(frame.x, frame.y) or frame.cell(frame.x, frame.y) != "@":
        return "无法确认角色位置。"
    if any(not _point(p) or tuple(p) == (frame.x, frame.y) for p in frame.pets or ()):
        return "无法确认宠物位置。"
    stats = frame.stats
    if (
        not stats.get("depth")
        or any(type(stats.get(k)) is not int for k in ("turn", "hp", "maxhp"))
        or stats["turn"] < 1
        or not 0 < stats["hp"] <= stats["maxhp"]
    ):
        return "无法确认角色状态。"
    if stats.get("effects") != "":
        return "角色有特殊状态，请先查看。"
    return ""


def _danger(frame, center, pets):
    x, y = center
    for dx, dy in OFFSET.values():
        p = x + dx, y + dy
        if not map_cell(*p) or p == (frame.x, frame.y) or p in pets:
            continue
        glyph = frame.cell(*p)
        if glyph.isalpha() or glyph in {"@", "&", ":", ";", ",", "'", "^", "~", "}"}:
            return True
    return False


def before(frame: Frame | None, point, *, terrain=".") -> str:
    """An empty reason still requires an independent native floor inspection."""
    if reason := status(frame):
        return reason
    # The top line in play mode can still describe the last inspected square.
    if not _point(point):
        return "无法确认下一格的位置。"
    x, y = point
    if max(abs(x - frame.x), abs(y - frame.y)) != 1:
        return "下一步只能走到相邻一格。"
    pets = {tuple(p) for p in frame.pets or ()}
    if (x, y) in pets:
        return "宠物挡在下一格。"
    if terrain not in (".", "#", "<", ">", "$") or frame.cell(x, y) != terrain:
        return "下一格没有显示为空地。"
    if x != frame.x and y != frame.y:
        sides = {(frame.x, y), (x, frame.y)}
        if pets & sides:
            return "宠物挡在斜角。"
        if any(frame.cell(*p) != "." for p in sides):
            return "斜角两侧并非都是空地。"
    if _danger(frame, (frame.x, frame.y), pets) or _danger(frame, point, pets):
        return "角色或下一格附近可能有危险。"
    return ""


def after(old: Frame, new: Frame | None, point, *, terrain=".") -> str:
    """Check the observed outcome. A subsequent step needs its own fresh checks."""
    if reason := before(old, point, terrain=terrain) or status(new):
        return reason
    if (new.x, new.y) != tuple(point):
        return "角色没有到达预计的位置。"
    if new.stats["turn"] != old.stats["turn"] + 1:
        return "回合变化与预期不符。"
    if new.stats != {**old.stats, "turn": new.stats["turn"]}:
        return "角色状态或所在楼层发生了变化。"
    if new.message:
        return "游戏有新消息，请先查看。"
    pets = {tuple(p) for p in new.pets or ()}
    if _danger(new, point, pets):
        return "角色附近可能有危险。"

    # Movement can reveal previously hidden terrain, including the square
    # under the hero and a pet. Other known tiles should remain consistent.
    ignore = pets | {tuple(p) for p in old.pets or ()}
    ignore.update(((old.x, old.y), (new.x, new.y)))
    for y in range(1, 22):
        for x, glyph in enumerate(old.at(y)[:79]):
            if (x, y) not in ignore and glyph != " " and new.cell(x, y) != glyph:
                return "已知地图发生了变化，请重新查看路线。"
    return ""
