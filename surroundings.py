"""Read-only summaries of the default NetHack 5 tty map, including remembered tiles."""

import re

from nhtty import DIR_CN, OFFSET, Frame


_AREA = r"(?:(?:我(?:的)?)?(?:身边|周围|周边|附近|四周|四处|周遭)|周边环境|周围环境|周围的环境|环境|地图)"
_LOOK = r"(?:观察|环顾|查看|看看|看一看|看|瞧瞧|瞧|瞅瞅|描述|说说|扫一眼|看一眼)(?:一下|一圈)?"
_QUERY = re.compile(
    r"(?:请|帮我|请帮我|我想|再)?(?:"
    + _LOOK
    + _AREA
    + r"(?:都?有些?(?:什么|啥)(?:东西|情况)?)?|"
    + _AREA
    + _LOOK
    + r"|"
    + _AREA
    + r"(?:都?有些?(?:什么|啥|哪些)(?:东西|情况|物品|地形)?|是什么样的?|怎么样|如何)?"
    + r"|环顾|环顾一下)(?:吧|呢|啊|呀)?[？?！!。]*"
)


def match(text: str) -> bool:
    """Only accept whole queries. Looking around never means actively searching."""
    if not isinstance(text, str) or len(text) > 100 or not text.isprintable():
        return False
    return bool(_QUERY.fullmatch(text.replace(" ", "")))


# Default ASCII symbols can represent more than one thing without color.
_LEGEND = {
    " ": "未知区域",
    ".": "地面、门口或冰面",
    "#": "通道、铁栏、树木等",
    "|": "墙、开着的门或墓碑",
    "-": "墙或开着的门",
    "+": "关着的门或法术书",
    "<": "上楼梯或上行梯子",
    ">": "下楼梯或下行梯子",
    "^": "陷阱或传送门",
    "_": "祭坛或锁链",
    "{": "喷泉或水槽",
    "}": "水域或熔岩",
    "\\": "王座",
    "`": "刻字、巨石或雕像",
    '"': "护身符或蛛网",
    "0": "铁球",
    "(": "工具或容器",
    ")": "武器",
    "[": "护具",
    "=": "戒指",
    "$": "金币",
    "%": "食物或尸体",
    "!": "药水",
    "?": "卷轴",
    "*": "宝石或石头",
    "/": "魔杖",
    "@": "角色或人形生物",
    "~": "震动的地面或生物",
}


def legend(glyph: str) -> str:
    """Short, non-identifying tooltip for a single glyph without coordinates."""
    if glyph in _LEGEND:
        return _LEGEND[glyph]
    if len(glyph) == 1 and glyph.isascii() and (glyph.isalpha() or glyph in "&:;,'"):
        return "生物或雕像"
    return "未知符号"


def _label(glyph, pet):
    if pet:
        return f"宠物 {glyph}"
    if glyph in ("|", "-"):
        return "墙或开着的门"
    if glyph == ".":
        return "地面"
    if glyph in ("<", ">"):
        return "向上楼梯" if glyph == "<" else "向下楼梯"
    if glyph == "@":
        return "人形生物 @"
    name = legend(glyph)
    return f"{name} {glyph}" if name in ("生物或雕像", "未知符号") else name


def _offset(dx, dy):
    # Give the exact displacement, never a suggested path or movement count.
    horizontal = ("左" if dx < 0 else "右") + f"{abs(dx)}格" if dx else ""
    vertical = ("上" if dy < 0 else "下") + f"{abs(dy)}格" if dy else ""
    return horizontal + vertical


def describe(frame: Frame) -> str:
    """Describe adjacent squares and up to five points of interest on the map."""
    if frame.mode != "play":
        return "当前画面有提示或菜单，回到地图后再观察。"
    pets = {tuple(point) for point in frame.pets or []}
    nearby = {}
    for direction in ("n", "ne", "e", "se", "s", "sw", "w", "nw"):
        dx, dy = OFFSET[direction]
        x, y = frame.x + dx, frame.y + dy
        glyph = frame.cell(x, y) if 0 <= x < 80 and 1 <= y <= 21 else ""
        name = _label(glyph, (x, y) in pets) if glyph.strip() else "未知"
        nearby.setdefault(name, []).append(DIR_CN[direction])

    parts = []
    for name, dirs in sorted(nearby.items(), key=lambda pair: len(pair[1])):
        if len(dirs) == 8:
            where = "相邻八格都"
        elif len(dirs) >= 5:
            where = f"其余{len(dirs)}格都"
        else:
            where = "、".join(dirs)
        parts.append(f"{where}是{name}" if name != "未知" else f"{where}未知")
    summary = "，".join(parts) + "。"

    # The top line and status rows can contain letters, currency and punctuation.
    # Do not interpret those as map tiles, including when the hero is at an edge.
    features = []
    for y in range(1, 22):
        for x, glyph in enumerate(frame.at(y)[:80]):
            if glyph in " .#-|":
                continue
            dx, dy = x - frame.x, y - frame.y
            distance = max(abs(dx), abs(dy))
            if distance < 2:
                continue
            pet = (x, y) in pets
            name = _label(glyph, pet)
            # Retain pets and stairs in busy rooms. Use distance within a tier.
            priority = 0 if pet or glyph in "<>" else 1
            features.append((priority, distance, f"{_offset(dx, dy)}有{name}"))
    if features:
        selected = sorted(features)[:5]
        summary += "地图上，" + "，".join(point[2] for point in selected) + "。"
    return summary
