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
POSITION = re.compile(
    rf"(?:倒数)?第({NUMBER}){ROW}?|({NUMBER})号|最后一?{ROW}|头一{ROW}|首{ROW}|"
    rf"最(?:前|后|上|下)(?:面|边)?(?:的?那)?一?{ROW}|[上下]一{ROW}"
)
PLACE = r"(?:(?:背包里?的?)?(?:刚才的?|刚列的?|这个|这份|这张)?(?:食物|吃的)?(?:清单|列表|单子)(?:上|里|中)?的?)?"
EAT = r"(?:吃(?:掉|下|点|上)?|啃(?:掉)?|尝尝?|食用)"
OPTION = r"(?:就选|选中?|选择|挑|要|就要|换成?|改成?|改为|换为)"
START = r"(?:(?:请|帮我|直接|我想|我要|我|先|只|就|那就|那|还是|这次|现在|给我|麻烦|改主意了,|不对,|算了,还是|,)){0,4}"
UNIT = r"(?:[一1]([个颗枚只根片块份]))?"
REF = rf"(?:(?:那|这)(?:一?[个颗根块份]))?(?:的?({meals.NOUN}))?"
END = r"(?:吧|好了|就行|就好|就够了|啊|呀|呗)?"
PICK = re.compile(rf"{START}(?:{OPTION},?)?(?:{EAT}|{OPTION}){PLACE}@{REF}{END}")
AFTER = re.compile(
    rf"{START}(?:把|从|就选|选|换成)?{PLACE}@{REF},?(?:我|给我)?(?:来|只|就|先)?{EAT}{UNIT}{END}"
)
PRONOUN = re.compile(
    rf"{START}(?:把它{EAT}|{EAT}(?:它|这个|那个|这一个|那一个)|就选它){END}"
)
RENAME = re.compile(rf"{START}(?:{OPTION})?(?:{EAT})?({meals.NOUN}){END}")
NUMBER_HINT = re.compile(
    r"第|倒数|最后|最前|最上|最下|头一|首项|号|[上下]一[个项行种组]"
)
FOOD_HINT = re.compile(r"吃|啃|尝|食用|进食|食物|充饥|垫肚子")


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
    if value := ref[1] or ref[2]:
        n = number(value)
        return size - n + 1 if label.startswith("倒") else n
    if label.startswith(("上一", "下一")):
        return prior + (1 if label[0] == "下" else -1) if prior else 0
    return size if label.startswith(("最后", "最下")) else 1


def resolve(game, text, prior=None):
    """Accept one full reference. Never remove an ordinal to recover a shorter command."""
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
    if NUMBER_HINT.search(s) and (saved or prior or FOOD_HINT.search(s)):
        if not saved:
            # "吃包里最后一份口粮" describes stock, not a row number.
            if not POSITION.search(s) and "第" not in s:
                return None
            return refuse(EXPIRED)
        refs = list(POSITION.finditer(s))
        if not refs and not prior and "第" not in s:
            return None
        if len(refs) != 1 or "@" in s:
            return refuse()
        m = refs[0]
        value = s[: m.start()] + "@" + s[m.end() :]
        pos = position(m, len(saved.rows), current)
        if match := PICK.fullmatch(value):
            return select(game, pos, noun=match[1])
        if match := AFTER.fullmatch(value):
            return select(game, pos, noun=match[1], unit=match[2])
        if prior and value == "@":
            return select(game, pos)
        return refuse()
    if saved and PRONOUN.fullmatch(s):
        return select(game, current or (1 if len(saved.rows) == 1 else 0))
    if saved and (prior or re.search(r"选|挑|换|改", s)) and (m := RENAME.fullmatch(s)):
        return named(game, dict(op="eat", target=m[1]))
    if prior:
        if (
            (request := meals.parse(text))
            and request.get("meal")
            and not request.get("meal_query")
        ):
            return named(game, request)
        return refuse()
    return None
