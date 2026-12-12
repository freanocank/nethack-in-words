"""Numbered food rows live only until the next unrelated action or approval."""

import re
import unicodedata
from dataclasses import dataclass

import meals

EXPIRED = "食物清单已变化或失效。请重新说「看看能吃什么」。"
UNCLEAR = "请按刚才的食物清单只选一项，例如「吃第一项」。没有进食。"
UNSAFE = "这项食物无法核对，请用原版按键自行选择。没有进食。"


def freeze(items):
    # Inventory rows contain scalar fields. Keep the complete original order,
    # including unsupported rows, independently of pending and cached dictionaries.
    return tuple(tuple(sorted(i.items())) for i in items if i["category"] == "food")


def stamp(frame):
    return frame.fingerprint, tuple(map(tuple, frame.pets or ()))


@dataclass(frozen=True)
class Listing:
    at: tuple
    rows: tuple

    def valid(self, game):
        return (
            meals.ready(game.frame)
            and self.at == stamp(game.frame)
            and self.rows == freeze(game.items)
        )

    def matches(self, intent):
        index = intent.get("meal_index")
        if type(index) is not int or not 1 <= index <= len(self.rows):
            return False
        item = dict(self.rows[index - 1])
        return (
            intent.get("expected") == item
            and intent.get("target") == item["letter"]
            and meals.supported(item)
        )


def display(game):
    saved = game.meal_snapshot
    if not saved or not saved.valid(game):
        return []
    result = []
    for index, row in enumerate(saved.rows, 1):
        item = dict(row)
        result.append(
            dict(
                index=index,
                letter=item["letter"],
                name=item["name"],
                count=item["count"],
                request=f"吃第{index}项" if meals.supported(item) else "",
            )
        )
    return result


def remember(game, before, items):
    if not (
        meals.ready(game.frame)
        and meals.same_turn(before, game.frame)
        and (before.x, before.y) == (game.frame.x, game.frame.y)
    ):
        return False
    saved = Listing(stamp(game.frame), freeze(items))
    if not saved.rows or not saved.valid(game):
        return False
    game.meal_snapshot = saved
    return True


def refuse(message=UNCLEAR):
    return dict(op="unsafe", followup=True, list_error=message)


def select(game, pos, *, noun=None, unit=None):
    saved = game.meal_snapshot
    if not saved or not saved.valid(game):
        return refuse(EXPIRED)
    if not 1 <= pos <= len(saved.rows):
        return refuse()
    item = dict(saved.rows[pos - 1])
    if not meals.supported(item):
        return refuse(UNSAFE)
    if noun and meals.visible_name(item) != meals.NAMES[noun]:
        return refuse()
    if not meals.compatible(meals.visible_name(item), unit):
        return refuse()
    return dict(
        op="eat",
        target=item["letter"],
        expected=item,
        meal_index=pos,
        bound=True,
        followup=True,
        meal=True,
    )


def named(game, intent):
    """A complete, unqualified name can bind only to one row."""
    saved = game.meal_snapshot
    if not saved or intent["op"] != "eat" or intent.get("target") not in meals.NAMES:
        return intent
    noun = meals.NAMES[intent["target"]]
    indices = [
        n
        for n, row in enumerate(saved.rows, 1)
        if meals.visible_name(dict(row)) == noun
    ]
    if len(indices) != 1:
        return refuse()
    return {**intent, **select(game, indices[0])}


DIGITS = "一二三四五六七八九"
ROW = r"[项个行号种样组条堆]"
NUMBER = rf"(?:[1-9][0-9]?|[{DIGITS}]?十[{DIGITS}]?|[{DIGITS}])"
SLOT = rf"(?:那|这|的)?一?{ROW}"
POSITION = re.compile(
    rf"(?:倒数)?第({NUMBER}){ROW}?|(?:编号|序号)({NUMBER})|({NUMBER})号|头一{ROW}|首{ROW}|"
    rf"(?:最[前后上下](?:面|边|头)?|最底下|开头|末尾)(?:的)?{SLOT}|[上下前后]一{ROW}"
)
PLACE = r"(?:(?:背包里?的?)?(?:刚才的?|刚列的?|这个|这份|这张)?(?:食物|吃的)?(?:清单|列表|单子)(?:上|里|中)?的?)?"
EAT = r"(?:吃(?:掉|下|点|上)?|啃(?:掉)?|尝尝?|食用)"
OPTION = r"(?:就选|选中?|选择|挑|要|就要|换成?|改成?|改为|换为)"
START = r"(?:请|帮我|直接|我想|我要|我|先|只|就|那就|那|还是|这次|现在|给我|麻烦){0,4}"
UNIT = r"(?:[一1]?([个颗枚只根片块份]))?"
REF = rf"(?:的?[那这](?:一?[个颗根块份])?)?的?({meals.NOUN})?"
END = r"(?:吧|好了|就行了?|就好了?|就够了|得了|啊|呀|呗|啦|尝尝|,别的留着){0,2}"
PICK = re.compile(rf"{START}(?:(?:{OPTION},?)?{EAT}|{OPTION}){UNIT}{PLACE}@{REF}{END}")
AFTER = re.compile(
    rf"{START}(?:把|从|拿|{OPTION})?{PLACE}@{REF},?(?:我|给我)?(?:来|只|就|先)?{EAT}{UNIT}{END}"
)
PRONOUN = re.compile(
    rf"{START}(?:把它{EAT}|{EAT}(?:它|这个|那个|这一个|那一个)|就选它){END}"
)
RENAME = re.compile(rf"{START}(?:{OPTION})?(?:{EAT})?{UNIT}({meals.NOUN}){END}")
NUMBER_HINT = re.compile(
    r"第|倒数|最后|最前|最上|最下|最底下|头一|首项|号|开头|末尾|[上下前后]一[个项行种组]"
)
FOOD_HINT = re.compile(r"吃|啃|尝|食用|进食|食物|充饥|垫肚子")
RELATIVE = re.compile(
    rf"(?P<anchor>{meals.NOUN}|它|这个|那个)(?:的)?(?P<side>[上下前后])(?:面|头|边|一位)?"
    rf"(?:紧?挨着|紧?接着)?(?:的)?{SLOT}"
)
SHIFT = re.compile(
    rf"{START}(?:从(?:这个|这项|这里))?往([上下前后])(?:挪|移|顺|数|跳)?([1-9一二两三四五六七八九])"
    rf"[项个位格行],?{EAT}(?:那个|这项|那一项|那种|那项){END}"
)
REVISE = re.compile(
    rf"^(?:(?:别吃|不吃)({meals.NOUN}|这个|它)了?|({meals.NOUN})(?:算了|先?别动|留着)),"
)
RESTART = re.compile(
    r"^(?:不对(?:不对)?|不|算了|我?(?:刚才)?(?:说错|看错)了?[啦啊]?|改主意了),"
)
REPLACE = re.compile(
    rf"^{START}{EAT}{UNIT}({meals.NOUN})(?:吧|算了)?,(?:哦不|不对|哎还是|还是改|改成|说错了),?"
)
NAMES = re.compile(meals.NOUN)
STOCK = re.compile(rf"里最后[这那一1]?[个颗根份枚只块片]{meals.NOUN}$")


def number(s):
    if s.isdigit():
        return int(s)
    if "十" not in s:
        return DIGITS.index(s) + 1
    tens, ones = s.split("十")
    return 10 * (DIGITS.index(tens) + 1 if tens else 1) + (
        DIGITS.index(ones) + 1 if ones else 0
    )


def position(ref, size, prior):
    label = ref[0]
    if value := next((g for g in ref.groups() if g), None):
        n = number(value)
        return size - n + 1 if label.startswith("倒") else n
    if label[:2] in ("上一", "下一", "前一", "后一"):
        return prior + (1 if label[0] in "下后" else -1) if prior else 0
    return size if label.startswith(("最后", "最下", "最底", "末尾")) else 1


def by_name(saved, noun, current):
    if noun in ("它", "这个", "那个"):
        return current
    matches = [
        n
        for n, row in enumerate(saved.rows, 1)
        if meals.visible_name(dict(row)) == meals.NAMES[noun]
    ]
    return matches[0] if len(matches) == 1 else 0


def change(s, saved, current):
    if current:
        s = RESTART.sub("", s)
    if m := REVISE.match(s):
        old = by_name(saved, m[1] or m[2], current)
        if not old or (current and old != current):
            return "", 0
        return s[m.end() :], old
    if m := REPLACE.match(s):
        old = by_name(saved, m[2], current)
        if (
            not old
            or (current and old != current)
            or not meals.compatible(meals.NAMES[m[2]], m[1])
        ):
            return "", 0
        return s[m.end() :], old
    return s, 0


def offset(side):
    return -1 if side in "上前" else 1


def choose(game, s, saved, current):
    """Reduce one verified position to @, then check the entire remaining request."""
    if m := SHIFT.fullmatch(s):
        if not current:
            return refuse()
        return select(game, current + offset(m[1]) * number(m[2].replace("两", "二")))
    s = re.sub(r"^我?要吃的是", "吃", s)
    s = re.sub(r"从上往下数(?=第)|排在?(?=第|最)", "", s)
    s = re.sub(r"(?<=选)([1-9][0-9]?)(?=,吃|$)", r"第\1项", s)
    relative = list(RELATIVE.finditer(s))
    refs = list(POSITION.finditer(s))
    if relative:
        if len(relative) != 1 or refs:
            return refuse()
        m = relative[0]
        anchor = by_name(saved, m["anchor"], current)
        if not anchor:
            return refuse()
        pos = anchor + offset(m["side"])
    elif refs:
        if len(refs) != 1:
            return refuse()
        m = refs[0]
        pos = position(m, len(saved.rows), current)
    else:
        if PRONOUN.fullmatch(s):
            return select(game, current or (1 if len(saved.rows) == 1 else 0))
        if (current or re.search(r"选|挑|换|改", s)) and (m := RENAME.fullmatch(s)):
            return select(game, by_name(saved, m[2], current), noun=m[2], unit=m[1])
        if not current:
            return None
        if re.search(r"吃了|啃了|吃过|吃完|在吃|刚才|刚刚|已经", s):
            return refuse()
        request = meals.parse(s.removesuffix("得了"))
        if request and request.get("meal"):
            return named(game, request)
        return refuse()
    value = s[: m.start()] + "@" + s[m.end() :]
    if match := PICK.fullmatch(value):
        return select(game, pos, noun=match[2], unit=match[1])
    if match := AFTER.fullmatch(value):
        return select(game, pos, noun=match[1], unit=match[2])
    if current and value == "@":
        return select(game, pos)
    return refuse()


def resolve(game, text, prior=None):
    saved = game.meal_snapshot
    if (
        not saved
        and not prior
        and not (FOOD_HINT.search(text) and NUMBER_HINT.search(text))
    ):
        return None
    if not text.isprintable() or len(text) > 80:
        return refuse()
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    current = prior.get("meal_index", 0) if prior else 0
    if prior and (not saved or not saved.matches(prior)):
        return refuse(EXPIRED)
    if STOCK.search(s) and not prior:
        return None
    if not saved:
        return refuse(EXPIRED) if POSITION.search(s) or "第" in s else None
    if "@" in s:
        return refuse()
    if re.search(r"(?<!幸运)饼干", s) and by_name(saved, "幸运饼干", current):
        s = re.sub(r"(?<!幸运)饼干", "幸运饼干", s)
    s, old = change(s, saved, current)
    if not s:
        return refuse()
    result = choose(game, s, saved, current)
    if old and (not result or result.get("meal_index") == old):
        return refuse()
    if result is None and (NUMBER_HINT.search(s) or re.search(r"吃[0-9]+$", s)):
        return refuse()
    return result
