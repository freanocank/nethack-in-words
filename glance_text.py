"""Short Chinese labels for the exact detail reported by the native far-look cursor."""

import re

from farlook import Glance
from inventory import NAMES, NOUNS, PLURALS, QUALIFIERS

_DETAILS = {
    "wall": "墙",
    "open door": "开着的门",
    "closed door": "关着的门",
    "locked door": "上了锁的门",
    "broken door": "破损的门",
    "doorway": "门口",
    "floor of a room": "房间地面",
    "dark part of a room": "房间的暗处",
    "corridor": "通道",
    "lit corridor": "有光的通道",
    "dark corridor": "昏暗的通道",
    "iron bars": "铁栏",
    "staircase up": "向上楼梯",
    "staircase down": "向下楼梯",
    "branch staircase up": "分支上行楼梯",
    "branch staircase down": "分支下行楼梯",
    "branch ladder up": "分支上行梯子",
    "branch ladder down": "分支下行梯子",
    "blocked staircase down": "被堵住的向下楼梯",
    "ladder up": "向上梯子",
    "ladder down": "向下梯子",
    "altar": "祭坛",
    "grave": "墓碑",
    "opulent throne": "华丽的王座",
    "sink": "水槽",
    "fountain": "喷泉",
    "ice": "冰面",
    "pool": "水池",
    "water": "水域",
    "molten lava": "熔岩",
    "tree": "树",
    "boulder": "巨石",
    "engraving": "刻字",
    "unexplored area": "未探索区域",
    "chaotic altar": "混沌阵营的祭坛",
    "neutral altar": "中立阵营的祭坛",
    "lawful altar": "守序阵营的祭坛",
}
_SPECIES = {
    "lichen": "地衣",
    "newt": "蝾螈",
    "grid bug": "网格虫",
    "fox": "狐狸",
    "jackal": "豺狼",
    "kobold": "狗头人",
    "goblin": "哥布林",
    "orc": "兽人",
    "gnome": "侏儒",
    "dwarf": "矮人",
    "ranger": "游侠",
    "monk": "武僧",
    "sewer rat": "下水道老鼠",
    "giant rat": "巨鼠",
    "bat": "蝙蝠",
    "gecko": "壁虎",
    "little dog": "小狗",
    "dog": "狗",
    "large dog": "大狗",
    "kitten": "小猫",
    "housecat": "家猫",
    "large cat": "大猫",
    "pony": "小马",
    "horse": "马",
    "warhorse": "战马",
}
_APPEARANCE = {
    "dusty": "蒙尘的",
    "cloth": "布面",
    "parchment": "羊皮纸",
    "vellum": "犊皮纸",
    "leathery": "皮面",
    "hardcover": "精装",
    "velvet": "天鹅绒面",
    "canvas": "帆布面",
    "ragged": "破旧的",
    "dog eared": "折角的",
    "mottled": "斑驳的",
    "stained": "有污渍的",
    "wrinkled": "起皱的",
    "light green": "浅绿色",
    "turquoise": "绿松石色",
    "light blue": "浅蓝色",
    "dark blue": "深蓝色",
    "indigo": "靛蓝色",
    "purple": "紫色",
    "violet": "紫罗兰色",
    "tan": "棕褐色",
    "plaid": "格纹",
    "light brown": "浅棕色",
    "dark brown": "深棕色",
    "bronze": "青铜色",
    "glittering": "闪闪发光的",
    "shining": "发亮的",
    "dull": "暗淡的",
    "thin": "薄薄的",
    "thick": "厚厚的",
    "checkered": "棋盘格纹",
    "plain": "素面",
}


def _label(text):
    # Never infer a door from '+', disposition from a species, or a spell
    # from its book cover. Nicknames and unknown modifiers stay in English.
    match = re.fullmatch(r"(?:(a|an|some|[1-9][0-9]*) )?(.+)", text)
    if not match:
        return ""
    quantity, noun = match.groups()
    noun = PLURALS.get(noun, noun)
    if noun in ("gold piece", "zorkmid"):
        if quantity in ("a", "an"):
            return "1 枚金币"
        if quantity and quantity.isdecimal():
            return f"{quantity} 枚金币"
        return "金币，数量未注明"
    if noun in _DETAILS:
        return _DETAILS[noun]
    # A displayed species glyph may be a sculpture. Preserve that distinction
    # even when the species name itself is unavailable in the local glossary.
    statue = re.fullmatch(r"statue of (?:an? |the )?(.+)", noun)
    if statue:
        species = _SPECIES.get(statue[1])
        return (species or "") + "雕像"
    corpse = re.fullmatch(r"(.+) corpses?", noun)
    if corpse and corpse[1] in _SPECIES:
        suffix = f" × {quantity}" if quantity and quantity.isdecimal() else ""
        return _SPECIES[corpse[1]] + "的尸体" + suffix
    if noun.startswith("scroll labeled "):
        return "写有文字的卷轴"
    for prefix, disposition in (("tame ", "宠物"), ("peaceful ", "和平的"), ("", "")):
        animal = noun.removeprefix(prefix)
        if animal in _SPECIES and noun.startswith(prefix):
            return disposition + _SPECIES[animal]
    name = NAMES.get(noun) or NOUNS.get(noun)
    if not name and (item := re.fullmatch(r"(.+) (spellbook|potion|ring|wand|gem)s?", noun)):
        appearance = _APPEARANCE.get(item[1]) or QUALIFIERS.get(item[1])
        if appearance:
            name = appearance + NOUNS[item[2]]
    if not name:
        return ""
    if quantity and quantity.isdecimal():
        return f"{name} × {quantity}"
    return name


def describe(result: Glance) -> str:
    """Keep the native detail verbatim. The caller can display result.message separately."""
    if not result.ok or not result.detail:
        return "未能核实这格的原版描述。"
    label = _label(result.detail.casefold())
    return f"{label}（{result.detail}）" if label else f"原版显示「{result.detail}」。"
