"""Read only the visible inventory in the original NetHack TTY interface.

Names describe what the character can see. Appearance and player-supplied
nicknames never imply identification. Slot letters retain their exact case.
"""

import re
import unicodedata

HEADERS = {
    "Weapons": "weapon",
    "Armor": "armor",
    "Rings": "ring",
    "Amulets": "amulet",
    "Tools": "tool",
    "Comestibles": "food",
    "Potions": "potion",
    "Scrolls": "scroll",
    "Spellbooks": "book",
    "Wands": "wand",
    "Coins": "coin",
    "Gems/Stones": "gem",
    "Boulders/Statues": "other",
    "Iron balls": "other",
    "Chains": "other",
    "Venoms": "other",
}
# A page break may split a category and omit its heading on the next page.
FALLBACK = {
    "coin": r"gold pieces?|zorkmids?",
    "food": r"corpses?|rations?|apples?|carrots?|oranges?|eggs?|tripe|royal jelly|melon|cookies?|tins? of|meatballs?|lumps? of|fruit|wafer|garlic|slime molds?|pancakes?|food",
    "armor": r"helm|helmets?|shields?|roundshield|mail|armor|jackets?|shirts?|cloak|gloves|gauntlets|boots|shoes|hats?|caps?|robe|mithril-coat|scales|fedora|cape|mantelet|wrapping|apron|pall|cope|piece of cloth",
    "potion": r"potions?",
    "wand": r"wands?",
    "book": r"(?:spell)?books?|novel",
    "ring": r"rings?",
    "amulet": r"amulets?",
    "scroll": r"scrolls?",
    "tool": r"keys?|locks?|lock picks?|pick-axe|lamp|kits?|lantern|bags?|sacks?|boxes|box|chests?|blindfold|lenses|towel|horn|whistles?|leash|candles?|marker|stethoscope|card|camera|mirrors?|tins?|flutes?|drums?",
    "weapon": r"swords?|spears?|daggers?|axes?|knives|knife|bows?|darts?|arrows?|sling|mace|lance|flail|katana|staves|staff|quarterstaff|whip|bullwhip|scalpel|clubs?|bolts?|trident|hammer|javelins?|shuriken|yumi|wakizashi",
    "gem": r"gems?|stones?|rocks?|flint|touchstone|diamonds?|rubies|emeralds?|glass",
}
CATEGORIES = {
    "armor": ("盔甲", "铠甲", "护甲", "衣服", "防具", "装备", "甲", "护具"),
    "weapon": ("武器", "兵器"),
    "food": ("食物", "食品", "食物类"),
    "potion": ("药水", "药剂", "药", "药瓶"),
    "wand": ("魔杖", "法杖"),
    "ring": ("戒指", "指环"),
    "amulet": ("护身符", "项链", "吊坠"),
    "tool": ("工具",),
    "scroll": ("卷轴", "卷宗"),
    "book": ("法术书", "魔法书", "书"),
    "coin": ("金币", "钱", "金钱"),
    "gem": ("宝石", "石头"),
}

# Exact visible nouns take precedence over names built from a qualifier + noun.
NAMES = {
    "small shield": "小盾牌",
    "large shield": "大盾牌",
    "wooden shield": "木盾牌",
    "dwarvish roundshield": "矮人圆盾",
    "large round shield": "大圆盾",
    "leather armor": "皮甲",
    "studded leather armor": "镶钉皮甲",
    "leather jacket": "皮夹克",
    "ring mail": "环甲",
    "chain mail": "锁子甲",
    "scale mail": "鳞甲",
    "splint mail": "板条甲",
    "banded mail": "带甲",
    "plate mail": "板甲",
    "mithril-coat": "秘银甲",
    "leather gloves": "皮手套",
    "old gloves": "旧手套",
    "low boots": "短靴",
    "high boots": "长靴",
    "walking shoes": "步行鞋",
    "iron shoes": "铁鞋",
    "t-shirt": "T恤",
    "hawaiian shirt": "夏威夷衬衫",
    "robe": "长袍",
    "fedora": "软呢帽",
    "hard hat": "硬帽",
    "leather hat": "皮帽",
    "opera cloak": "歌剧斗篷",
    "piece of cloth": "一块布",
    "faded pall": "褪色裹布",
    "ornamental cope": "华丽披肩",
    "hooded cloak": "带兜帽的斗篷",
    "mummy wrapping": "木乃伊裹布",
    "dwarvish spear": "矮人长矛",
    "short sword": "短剑",
    "long sword": "长剑",
    "two-handed sword": "双手剑",
    "battle-axe": "战斧",
    "quarterstaff": "长棍",
    "sling": "投石索",
    "bullwhip": "皮鞭",
    "club": "木棒",
    "flail": "连枷",
    "lance": "骑枪",
    "mace": "钉头锤",
    "war hammer": "战锤",
    "crossbow": "弩",
    "katana": "武士刀",
    "wakizashi": "胁差",
    "yumi": "和弓",
    "ya": "和箭",
    "scalpel": "手术刀",
    "crossbow bolt": "弩箭",
    "knife": "小刀",
    "food ration": "口粮",
    "cram ration": "压缩口粮",
    "tripe ration": "内脏口粮",
    "lichen corpse": "地衣尸体",
    "fortune cookie": "幸运饼干",
    "cream pie": "奶油派",
    "apple": "苹果",
    "orange": "橙子",
    "carrot": "胡萝卜",
    "melon": "甜瓜",
    "egg": "蛋",
    "tin": "罐头",
    "pear": "梨",
    "banana": "香蕉",
    "lembas wafer": "精灵薄饼",
    "pancake": "煎饼",
    "candy bar": "糖果棒",
    "slime mold": "黏菌果",
    "clove of garlic": "蒜瓣",
    "sprig of wolfsbane": "乌头草",
    "lump of royal jelly": "蜂王浆",
    "gold piece": "金币",
    "zorkmid": "金币",
    "rock": "石块",
    "flint": "燧石",
    "touchstone": "试金石",
    "skeleton key": "万能钥匙",
    "key": "钥匙",
    "lock pick": "开锁器",
    "credit card": "信用卡",
    "pick-axe": "镐",
    "tin opener": "开罐器",
    "tinning kit": "制罐工具",
    "stethoscope": "听诊器",
    "expensive camera": "昂贵相机",
    "sack": "麻袋",
    "oilskin sack": "油布袋",
    "bag of holding": "次元袋",
    "bag of tricks": "戏法袋",
    "large box": "大箱子",
    "chest": "宝箱",
    "bag": "袋子",
    "oil lamp": "油灯",
    "magic lamp": "魔灯",
    "brass lantern": "黄铜提灯",
    "blindfold": "眼罩",
    "towel": "毛巾",
    "lenses": "眼镜",
    "leash": "牵绳",
    "magic marker": "魔法笔",
    "unicorn horn": "独角兽角",
    "mirror": "镜子",
    "potion of holy water": "圣水",
    "potion of unholy water": "邪水",
    "potion of water": "水",
    "potion of fruit juice": "果汁",
    "potion of booze": "酒",
    "potion of oil": "油",
    "potion of acid": "酸液",
    "scroll of blank paper": "空白卷轴",
    "eucalyptus leaf": "桉树叶",
    "fire horn": "火焰号角",
}
NOUNS = {
    "potion": "药水",
    "scroll": "卷轴",
    "wand": "魔杖",
    "ring": "戒指",
    "amulet": "护身符",
    "spellbook": "法术书",
    "book": "书",
    "dagger": "匕首",
    "spear": "长矛",
    "sword": "剑",
    "arrow": "箭",
    "bow": "弓",
    "axe": "斧",
    "dart": "飞镖",
    "staff": "木杖",
    "shield": "盾牌",
    "cloak": "斗篷",
    "gloves": "手套",
    "gauntlets": "手套",
    "boots": "靴子",
    "shoes": "鞋",
    "helm": "头盔",
    "helmet": "头盔",
    "hat": "帽子",
    "corpse": "尸体",
    "gem": "宝石",
    "stone": "石头",
    "lamp": "灯",
    "candle": "蜡烛",
    "whistle": "哨子",
    "flute": "长笛",
    "horn": "号角",
    "drum": "鼓",
}
QUALIFIERS = {
    "ruby": "红宝石",
    "pink": "粉色",
    "orange": "橙色",
    "yellow": "黄色",
    "emerald": "祖母绿",
    "dark green": "深绿色",
    "cyan": "青色",
    "sky blue": "天蓝色",
    "brilliant blue": "亮蓝色",
    "magenta": "品红色",
    "purple-red": "紫红色",
    "puce": "紫褐色",
    "milky": "乳白色",
    "swirly": "带漩涡的",
    "bubbly": "冒泡的",
    "smoky": "烟雾状",
    "cloudy": "混浊的",
    "effervescent": "起泡的",
    "black": "黑色",
    "golden": "金色",
    "brown": "棕色",
    "fizzy": "嘶嘶冒泡的",
    "dark": "深色",
    "white": "白色",
    "murky": "浑暗的",
    "clear": "透明",
    "red": "红色",
    "blue": "蓝色",
    "green": "绿色",
    "gray": "灰色",
    "oval": "椭圆形",
    "round": "圆形",
    "square": "方形",
    "spherical": "球形",
    "triangular": "三角形",
    "hexagonal": "六角形",
    "pyramidal": "金字塔形",
    "iron": "铁",
    "silver": "银",
    "wooden": "木制",
    "glass": "玻璃",
    "ivory": "象牙",
    "gold": "金",
    "ebony": "乌木",
    "brass": "黄铜",
    "copper": "铜",
    "steel": "钢",
    "oak": "橡木",
    "pine": "松木",
    "crystal": "水晶",
    "diamond": "钻石",
    "jade": "翡翠",
    "marble": "大理石",
    "platinum": "白金",
    "bone": "骨制",
    "leather": "皮",
    "magic": "魔法",
    "dwarvish": "矮人",
    "elven": "精灵",
    "orcish": "兽人",
    "runed": "刻有符文的",
    "crude": "粗糙的",
    "short": "短",
    "long": "长",
    "curved": "弯曲的",
    "fencing": "击剑",
    "healing": "治疗",
    "extra healing": "强效治疗",
    "full healing": "完全治疗",
    "speed": "加速",
    "levitation": "漂浮",
    "invisibility": "隐身",
    "sickness": "疾病",
    "sleep": "睡眠",
    "sleeping": "睡眠",
    "polymorph": "变形",
    "light": "光明",
    "identify": "鉴定",
    "teleportation": "传送",
    "magic mapping": "魔法地图",
    "protection": "防护",
    "magic resistance": "魔法抗性",
    "displacement": "移位",
    "striking": "打击",
    "digging": "挖掘",
    "wishing": "许愿",
    "fire": "火焰",
    "cold": "寒冷",
    "opening": "开启",
    "reflection": "反射",
    "life saving": "救命",
    "slow digestion": "缓慢消化",
    "regeneration": "再生",
    "free action": "自由行动",
    "force bolt": "力冲击",
    "enchant armor": "防具附魔",
    "remove curse": "解除诅咒",
    "gain level": "升级",
    "gain energy": "恢复能量",
    "confusion": "混乱",
    "blindness": "失明",
}
MODIFIERS = {
    "blessed": "祝福",
    "uncursed": "未诅咒",
    "cursed": "被诅咒",
    "diluted": "稀释",
    "greased": "涂油",
    "poisoned": "淬毒",
    "rusty": "生锈",
    "empty": "空",
    "partly eaten": "吃剩的",
    "partly used": "用过的",
    "burnt": "烧焦",
    "corroded": "腐蚀",
}
PLURALS = {word + "s": word for word in {*NOUNS, *NAMES} if not word.endswith("s")}
PLURALS.update(
    {
        "knives": "knife",
        "staves": "staff",
        "axes": "axe",
        "corpses": "corpse",
        "large boxes": "large box",
        "cloves of garlic": "clove of garlic",
        "sprigs of wolfsbane": "sprig of wolfsbane",
        "lumps of royal jelly": "lump of royal jelly",
        "eucalyptus leaves": "eucalyptus leaf",
    }
)
SLOT_PATTERNS = [
    (r"alternate weapon", "备用", False),
    (r"in quiver|at the ready", "已备妥", False),
    (r"on right ", "右手佩戴", True),
    (r"on left ", "左手佩戴", True),
    (r"being worn", "穿戴中", True),
    (r"being doffed", "正在脱下", True),
    (r"being donned", "正在穿上", True),
    (r"embedded in your skin", "融入皮肤", True),
    (r"weapon in|wielded|tethered to", "手持", True),
]


def _noun(visible):
    lower = visible.lower()
    singular = PLURALS.get(lower, lower)
    if singular in NAMES:
        return NAMES[singular]
    if m := re.fullmatch(r"scrolls? labeled (.+)", visible, re.I):
        return "卷轴「" + m[1] + "」"
    for word, zh in NOUNS.items():
        if singular == word:
            return zh
        match = re.fullmatch(rf"{word}s? of (.+)", lower)
        if match:
            key = match[1]
            return NAMES.get(word + " of " + key, QUALIFIERS.get(key, key + " ") + zh)
        match = re.fullmatch(rf"(.+) {word}s?", lower)
        if match:
            return QUALIFIERS.get(match[1], match[1] + " ") + zh
    return visible


def _item(letter, raw, category):
    count = re.match(r"^(\d+) ", raw)
    # Ignore nicknames when determining class or matching a property.
    base = _identity(raw)
    if not category:
        category = next(
            (cat for cat, pattern in FALLBACK.items() if re.search(rf"\b(?:{pattern})\b", base, re.I)),
            "other",
        )
    if letter == "$":
        category = "coin"
    slot, equipped = "", False
    for pattern, status, active in SLOT_PATTERNS:
        if re.search(rf"\((?:{pattern})", raw):
            slot, equipped = status, active
            break
    base = re.sub(r"^(?:an?|the|some|\d+) ", "", base, flags=re.I)
    tags = []
    while base:
        word = base.partition(" ")[0]
        if re.fullmatch(r"[+-]\d+", word):
            tags.append(word)
            base = base[len(word) + 1 :]
            continue
        prefix = next((k for k in MODIFIERS if base.startswith(k + " ")), None)
        if not prefix:
            break
        tags.append(MODIFIERS[prefix])
        base = base[len(prefix) + 1 :]
    base = re.sub(r"^pairs? of ", "", base)
    name = " ".join([*tags, _noun(base)])
    nickname = re.search(r" (?:named|called) (.+?)(?= \(|$)", raw)
    if nickname:
        name += f"「{nickname[1]}」"
    return {
        "letter": letter,
        "raw": raw,
        "name": name,
        "category": category,
        "equipped": equipped,
        "slot": slot,
        "count": int(count[1]) if count else 1,
    }


_MENU_END = re.compile(r"\((?:end|\d+ of \d+)\)\s*$")
_HEADER = re.compile(r"(?:^|\s)(?:Unpaid )?(" + "|".join(HEADERS) + r")(?:\s+\('.'\))?\s*$")
_ROW = re.compile(r"([A-Za-z$])\s+[-+#*!)\[=(%?/\"$\x60]\s+(.+)")


def _identity(raw):
    return re.split(r" (?:named |called |containing |\()", raw, maxsplit=1)[0]


def parse_inventory(view: str) -> list[dict]:
    """Read a captured inventory page, ignoring uncovered portions of the map."""
    rows = re.sub(r"\x1b\[[0-9;]*m", "", view).splitlines()
    # A corner menu can leave pieces of the existing map on its left.
    end = next(((i, m.start()) for i, row in enumerate(rows) if (m := _MENU_END.search(row))), None)
    category = None
    items = []
    for row in rows[: end[0] if end else len(rows)]:
        m = _ROW.fullmatch(row.strip())
        if not m and end:
            m = _ROW.fullmatch(row[end[1] :].strip())
        if not m:
            head = _HEADER.search(row)
            if head:
                category = HEADERS[head[1]]
            continue
        letter, raw = m.groups()
        raw = raw.removesuffix("--More--").rstrip()
        if not end:
            raw = raw.removesuffix(".")
        items.append(_item(letter, raw, category))
    return items


def _eligible(item, op):
    cat, equipped = item["category"], item["equipped"]
    identity = _identity(item["raw"])
    worn = item["slot"] in ("穿戴中", "左手佩戴", "右手佩戴")
    if op == "takeoff":
        return cat == "armor" and worn
    if op == "wear":
        return cat == "armor" and not equipped
    if op in ("puton", "remove"):
        accessory = cat in ("ring", "amulet") or re.search(
            r"\b(blindfold|towel|lenses|meat ring)\b", identity
        )
        return accessory and (worn if op == "remove" else not equipped)
    if op == "wield":
        return cat in ("weapon", "tool") and not equipped
    if op in ("drop", "drop_some", "throw"):
        return not worn
    if op == "offer":
        return cat == "amulet" or "corpse" in identity
    if op == "apply":
        # Applying a wand breaks it, unlike zapping. Don't infer that from "用".
        return cat in ("tool", "book", "coin") or bool(
            re.search(
                r"\b(?:axes?|bullwhip|gray stone|touchstone|cream pie|royal jelly|eucalyptus leaf|potion of oil)\b",
                identity,
            )
        )
    if op == "rub":
        return bool(
            re.search(
                r"\b(?:lamps?|lanterns?|gray stone|touchstone|flint|loadstone|luckstone|royal jelly)\b",
                identity,
            )
        )
    if op == "tip":
        return cat == "tool" and bool(
            re.search(r"\b(?:bags?|sacks?|boxes|box|chests?|horn of plenty)\b", identity)
        )
    classes = {"eat": ("food",), "drink": ("potion",), "read": ("scroll", "book"), "zap": ("wand",)}
    return cat in classes[op] if op in classes else True


_CLASSIFIER = r"[这那一][个件把只瓶卷张块份枚条双根面顶颗本袋柄支套盏]"
_CATEGORY_ALIAS = {s: k for k, names in CATEGORIES.items() for s in names}
_ALIASES = {
    "魔法灯": "魔灯",
    "玉戒指": "翡翠戒指",
    "玉指环": "翡翠指环",
    "盾": "盾牌",
    "小盾": "小盾牌",
    "矛": "长矛",
    "披风": "斗篷",
    "鞋子": "鞋",
    "高筒靴": "长靴",
    "粉红色": "粉色",
    "干粮": "口粮",
    "粮食": "口粮",
    "魔法杖": "魔杖",
    "棕": "棕色",
    "褐色": "棕色",
    "背包": "袋",
    "袋子": "袋",
    "手里": "手持",
    "治愈": "治疗",
    "回血": "治疗",
    "备用武器": "备用",
    "主手": "手持",
    "短刀": "匕首",
    "药品": "药水",
}
_COLORS = {x for x in QUALIFIERS.values() if x.endswith("色")}
_LETTER = re.compile(r"(?:选项|字母|编号)?\s*([a-zA-Z$])(?:号|键|栏)?")


def _qualifies(item, name, term):
    term = _ALIASES.get(term, term)
    if term in ("左手", "右手"):
        side = "left" if term == "左手" else "right"
        return term in item["slot"] or f"weapon in {side} hand" in item["raw"]
    if term in ("手持", "备用", "已备妥"):
        return term == item["slot"]
    if term in _COLORS:
        return re.sub(r"^(?:祝福|被诅咒|未诅咒|稀释|[+-]\d+)*", "", name).startswith(term)
    if term.startswith("诅咒"):
        term = "被" + term
    return term in name


def _matches(item, phrase):
    letter, cat = item["letter"], item["category"]
    if m := _LETTER.fullmatch(phrase):
        return letter == m[1]
    raw = _identity(item["raw"])
    if phrase.isascii():
        return bool(re.search(r"(?<!\w)" + re.escape(phrase) + r"s?(?!\w)", raw, re.I))
    # Strip grammatical particles and counters but never a negative condition.
    phrase = re.sub(_CLASSIFIER, "", phrase.replace(" ", "").replace("的", ""))
    phrase = _ALIASES.get(phrase, phrase)
    if phrase in _CATEGORY_ALIAS:
        return cat == _CATEGORY_ALIAS[phrase]
    if not phrase:
        return False
    if re.match(r"^(?:已经|已)鉴定(?:过)?", phrase):
        if cat not in ("potion", "wand", "ring", "scroll", "amulet", "book") or " of " not in raw:
            return False
        phrase = re.sub(r"^(?:已经|已)鉴定(?:过)?", "", phrase)
        if phrase in _CATEGORY_ALIAS:
            return cat == _CATEGORY_ALIAS[phrase]
        if not phrase:
            return False
    name = item["name"].split("「")[0].replace(" ", "").replace("的", "")
    # A visible category qualifier must agree with the request. Keep modifiers
    # such as brown or blessed when resolving generic nouns such as "药水".
    for word in sorted(CATEGORIES.get(cat, ()), key=len, reverse=True):
        if word != "甲" and phrase.endswith(word) and len(phrase) > len(word):
            qualifier = phrase[: -len(word)]
            return _qualifies(item, name, qualifier)
    return _qualifies(item, name, phrase)


def candidates(items: list[dict], op: str, target: str = "") -> list[dict]:
    """Return *all* possible matches. Zero or multiple results require clarification."""
    phrase = unicodedata.normalize("NFKC", target or "").strip(" \t，。！!")
    if "?" in phrase:
        return []
    phrase = re.sub(r"^(?:(?:我|身上|背包里|包里)的?|" + _CLASSIFIER + r")+", "", phrase)
    if op in ("takeoff", "remove"):
        phrase = re.sub(r"^(?:现在|当前)?(?:穿着|戴着|装备着)的?", "", phrase)
    if target and not phrase.strip():
        return []
    if op == "eat" and phrase in ("东西", "个东西", "饭", "吃的", "食物"):
        phrase = ""
    allowed = [i for i in items if _eligible(i, op)]
    return [i for i in allowed if _matches(i, phrase)] if phrase else allowed
