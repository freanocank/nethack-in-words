"""Choose another inventory letter without authorizing a swap or a merge."""

import re
from string import ascii_letters, ascii_lowercase, ascii_uppercase

from route_words import stamp

HINT = "无法确认新字母。请重新指定物品和位置，例如「把口粮改到 Z 栏」。"
FULL = "没有符合要求的空闲字母。未调整背包。"
# Map only full-width Latin letters. NFKC would also accept circled letters and ligatures.
LATIN = str.maketrans({ord(c) + 0xFEE0: c for c in ascii_letters})
LEAD = r"(?:(?:不对|不是|错了|说错了)[，,]?)?(?:请你?|劳驾|帮我|给我|替我|那就?|还是|就|先|再|麻烦你?){0,4}"
END = r"(?:吧|呀|呗|就好|就行了?|好了)?"
ACTION = r"(?:改|换|移|调|放|挪|设)(?:到|成|为|用)|用|选"
CASE = r"(?P<case>大写|小写)的?"
CHAR = r"(?P<char>[A-Za-z])(?:栏位?)?"
EXACT = re.compile(
    rf"{LEAD}(?:把)?(?:它的?|字母|背包字母)?(?:{ACTION})(?:它的)?(?:{CASE}(?:{CHAR})?|(?P<literal>[A-Za-z])(?:栏位?)?){END}"
)
VACANT = re.compile(
    rf"{LEAD}(?:随便)?(?:找|选|换|挑|用)(?:一?个)?"
    rf"(?P<case>大写|小写)?的?(?:空闲的?|空着的?|没用的?|未占用的?)?"
    rf"(?P<tail>大写|小写)?(?:空位|空栏|字母|空字母|空格位){END}"
)
REQUEST = re.compile(
    r"大写|小写|空位|空栏|字母|[a-zA-Z]栏|(?:改|换|挪|调)(?:成|为|到|用)[a-zA-Z]"
)


def clean(text):
    if len(text) > 64 or not text.isprintable():
        return ""
    return text.translate(LATIN).replace(" ", "").rstrip("。!！")


def available(items, excluded, case=""):
    letters = {"大写": ascii_uppercase, "小写": ascii_lowercase}.get(
        case, ascii_lowercase + ascii_uppercase
    )
    taken = {item["letter"] for item in items}
    return next((x for x in letters if x not in taken and x != excluded), "")


def anchor(game):
    if (
        game.letter_edits
        and game.letter_conflict
        and not game.pending
        and game.frame.mode == "play"
    ):
        at, prior = game.letter_conflict
        if at == stamp(game.frame) and prior["expected"] in game.items:
            return prior


def remember(game, plan, item):
    game.letter_conflict = stamp(game.frame), dict(plan, expected=item.copy())
    dest = plan["destination"]
    alt = available(game.items, dest)
    if not alt:
        return FULL
    return f"字母 {dest} 已占用。{item['name']}仍在 {item['letter']} 栏。可选空位 {alt}，或指定其他字母。"


def buttons(game):
    prior = anchor(game)
    if not prior:
        return []
    alt = available(game.items, prior["destination"])
    if not alt:
        return []
    other = prior["destination"].swapcase()
    result = [f"改到 {alt} 栏"]
    if other != alt and not any(i["letter"] == other for i in game.items):
        result.append(f"改到 {other} 栏")
    return result


def revise(game, prior, text):
    s = clean(text)
    old = prior["destination"]
    if m := EXACT.fullmatch(s):
        dest = m["literal"] or m["char"] or old
        if m["case"]:
            dest = dest.upper() if m["case"] == "大写" else dest.lower()
    elif (m := VACANT.fullmatch(s)) and not (m["case"] and m["tail"]):
        if not re.search(r"空|未占用|没用", s):
            return
        dest = available(game.items, old, m["case"] or m["tail"])
        if not dest:
            return dict(op="unsafe", gear_error=FULL)
    else:
        return
    return dict(
        op="adjust",
        anchor=prior["expected"],
        subject=prior["subject"],
        target=f"{prior['subject']} → {dest}",
        destination=dest,
    )
