"""Numbered food rows live only until the next unrelated action or approval."""

import re
import unicodedata
from dataclasses import dataclass

import meals

EXPIRED = "食物清单已变化或失效。请重新说「看看能吃什么」。"
UNCLEAR = "没有选定一份食物，已取消。请说「看看能吃什么」重新选择。"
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
    pos = by_name(saved, intent["target"], 0)
    return {**intent, **select(game, pos)}


DIGITS = "一二三四五六七八九"
ROW = r"[项个行号种样组条堆排格]"
NUMBER = rf"(?:[1-9][0-9]?|[{DIGITS}]?十[{DIGITS}]?|[{DIGITS}])"
SLOT = rf"(?:那|这|的)?一?{ROW}"
POSITION = re.compile(
    rf"(?:倒数)?第({NUMBER}){ROW}?|(?:编号|序号)({NUMBER})|({NUMBER})号|头一{ROW}|首{ROW}|"
    rf"(?:最[前后上下](?:面|边|头)?|最底下|最末|开头|末尾|排头)(?:(?:的)?{SLOT})?|[上下前后]一{ROW}"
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
    r"第|排头|最末|倒[数一二三四五六七八九1-9]|最后|最前|最上|最下|最底下|头一|首项|号|开头|末尾|[上下前后]一[个项行种组]"
)
FOOD_HINT = re.compile(r"吃|啃|尝|食用|进食|食物|充饥|垫肚子")
REVISE = re.compile(
    rf"^(?:(?:先?别吃|不吃|别啃|不要)({meals.NOUN}|这个|它|这份)了?|({meals.NOUN})(?:算了|先?别动|先?留着|不吃了?)),"
)
RESTART = re.compile(
    r"^(?:对|行|嗯|没选错|等等|不对(?:不对)?|不|算了|我?(?:刚才)?(?:说错|看错|选错)了?[啦啊]?|我?改主意了),"
)
REPLACE = re.compile(
    rf"^{START}{EAT}{UNIT}({meals.NOUN})(?:吧|算了)?,(?:哦不|不对|哎还是|还是改|改成|说错了),?"
)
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
    return size if label.startswith(("最后", "最下", "最底", "最末", "末尾")) else 1


def by_name(saved, noun, current):
    if noun in ("它", "这个", "那个", "这份", "那份"):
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


# A row number, the size of that stack and the serving are three separate
# values. Only the last one is allowed to be omitted or equal to one.
SIZE = r"([一二两三四五六七八九1-9])([个颗枚只根片块份])"
PORTION = r"[一1]([个颗枚只根片块份])"
CONTENTS = re.compile(
    rf"{START}(?:{OPTION})?(?:{EAT})?@(?:那|这)?(?:组|堆)?{SIZE}"
    rf"(?:里|中)(?:面)?的?(?:,?先?{EAT})?{PORTION}({meals.NOUN})?(?:{EAT})?{END}"
)
FROM_STACK = re.compile(
    rf"{START}(?:从|把)?@(?:那|这)?{SIZE}(?:里|中)?,?先?{EAT}{PORTION}{END}"
)
SERVING = re.compile(
    rf"{START}(?:{OPTION})?{EAT}@(?:的?({meals.NOUN}))?,?(?:只|就|拿)?{PORTION}({meals.NOUN})?{END}"
)
BETWEEN = re.compile(
    rf"(?:夹?在)?({meals.NOUN})(?:跟|和|与)({meals.NOUN})(?:的)?(?:之间|中间)的?{SLOT}"
)
DELTA = re.compile(
    r"(?:再)?往([上下前后])(?:挪|移|跳|退|顺|数)?([一二两三四五六七八九1-9])[项个位格行排]"
)
ANCHOR = re.compile(
    rf"({meals.NOUN}|它|这个|那个|这份|那份)(?:的)?(?:紧|正)?([上下前后])(?:方|面|头|边)?(?:紧?挨着|紧?接着)?(?:的)?(?:[那这]?一?[份块颗根]|{SLOT})"
)
SHIFTED = re.compile(
    rf"{START}(?:换成?|改成?)?@,?(?:再|就|只)?(?:{EAT}(?:它|那[个种项行份]|那一项|{PORTION})|换那个吃){END}"
)


# A named inventory count may precede or follow the noun. Resolve the food
# before checking both units, and retain the stock count until final approval.
NAMED_STOCK = re.compile(
    rf"(?:{meals.PACK})?({meals.NOUN})(?:还?有|剩下?){SIZE},?(?:我|先|只|就){{0,2}}{EAT}{PORTION}{END}"
)
NAMED_SERVING = re.compile(
    rf"{START}(?:{OPTION})?{EAT}({meals.NOUN})(?:吧)?,(?:只|就)?{PORTION}(?:就行|就好|就够了)?"
)
TAKE_ONE = re.compile(
    rf"{START}(?:从)?(?:{meals.PACK})?(?:拿|拿出|挑|开|拆|剥){UNIT}(?:{meals.PACK})?({meals.NOUN})(?:出来)?{EAT}{END}"
)
ONE_FROM = re.compile(
    rf"{START}({meals.NOUN})(?:拿|取|挑|选){PORTION}(?:出来)?{EAT}{END}"
)
ONE_ROW = re.compile(
    rf"{START}{PLACE}@,?(?:先|就|只)?(?:拿|取|来|挑){PORTION}(?:出来)?{EAT}{END}"
)


def name_request(game, s, saved, current):
    if m := NAMED_STOCK.fullmatch(s):
        noun, total, unit, serving = m.groups()
        if not meals.compatible(meals.NAMES[noun], unit):
            return refuse()
        selection = select(game, by_name(saved, noun, current), unit=serving)
        selection["meal_stock"] = number(total.replace("两", "二"))
        return selection
    if m := NAMED_SERVING.fullmatch(s) or ONE_FROM.fullmatch(s):
        return select(game, by_name(saved, m[1], current), unit=m[2])
    if m := TAKE_ONE.fullmatch(s):
        return select(game, by_name(saved, m[2], current), unit=m[1])
    if m := re.fullmatch(rf"{START}{EAT}(?:这|那)个({meals.NOUN}){END}", s):
        return select(game, by_name(saved, m[1], current), noun=m[1])
    return None


def serve(game, text, pos):
    if not 1 <= pos <= len(game.meal_snapshot.rows):
        return refuse()
    item = dict(game.meal_snapshot.rows[pos - 1])
    if singular := ONE_ROW.fullmatch(text):
        return select(game, pos, unit=singular[1])
    if match := FROM_STACK.fullmatch(text) or CONTENTS.fullmatch(text):
        if not re.search(rf"{EAT}|{OPTION}", text):
            return refuse()
        total, stock_unit, unit, *name = match.groups()
        if number(total.replace("两", "二")) != item["count"] or not meals.compatible(
            meals.visible_name(item), stock_unit
        ):
            return refuse()
        return select(game, pos, noun=name[0] if name else None, unit=unit)
    if m := SERVING.fullmatch(text):
        if m[1] and m[3]:
            return refuse()
        return select(game, pos, noun=m[1] or m[3], unit=m[2])
    if (
        qualifier := re.search(r"@[的]?[那这]一?([个颗根块份])", text)
    ) and not meals.compatible(meals.visible_name(item), qualifier[1]):
        return refuse()
    if match := PICK.fullmatch(text):
        return select(game, pos, noun=match[2], unit=match[1])
    if match := AFTER.fullmatch(text):
        return select(game, pos, noun=match[1], unit=match[2])
    return refuse()


def shift(game, s, saved, current):
    if not (move := DELTA.search(s)):
        return None
    base, end = s[: move.start()], s[move.end() :]
    origin = base.removeprefix("从")
    if match := POSITION.fullmatch(origin):
        anchor = position(match, len(saved.rows), current)
        base = ""
    elif origin in ("开头", "末尾"):
        anchor = 1 if origin == "开头" else len(saved.rows)
        base = ""
    elif base in ("从这个", "从这项", "从这里", "", "换成", "改成", "换", "改"):
        anchor = current
        base = base if base.startswith(("换", "改")) else ""
    else:
        return refuse()
    if not 1 <= anchor <= len(saved.rows):
        return refuse()
    pos = anchor + offset(move[1]) * number(move[2].replace("两", "二"))
    value = base + "@" + end
    if m := SHIFTED.fullmatch(value):
        return select(game, pos, unit=m[1])
    return serve(game, value, pos)


def normalize_positions(s):
    # Keep only structural filler. No deletion of negation, correction,
    # condition, object name or requested amount.
    s = re.sub(r"(?:从(?:底下|下|后面?|末尾)(?:往上|往前)?数?|倒着数)(?=第)", "倒数", s)
    s = re.sub(r"倒(?:数)?(?:头|第)?(?=[一二三四五六七八九1-9])", "倒数第", s)
    s = re.sub(rf"(?:从上往下数?|从上数)(?=第)|排在?(?=第|最|{meals.NOUN})", "", s)
    s = re.sub(r"(?<=选)([1-9][0-9]?)(?=,吃|$)", r"第\1项", s)
    return s


def choose(game, s, saved, current):
    """Reduce one verified position to @, then check the entire remaining request."""
    s = normalize_positions(s)
    if current:
        s = re.sub(r"(?<=吃)([上前下后])(?:面|头|边)的?那(?=[个项样种])", r"\1一", s)
        s = re.sub(r"(?<=吃)你刚说的那个$", "它", s)
    if result := shift(game, s, saved, current):
        return result
    s = re.sub(r"^我?要吃的是", "吃", s)
    if m := BETWEEN.search(s):
        a, b = by_name(saved, m[1], current), by_name(saved, m[2], current)
        if not a or not b or abs(a - b) != 2:
            return refuse()
        return serve(game, s[: m.start()] + "@" + s[m.end() :], (a + b) // 2)
    relative = list(ANCHOR.finditer(s))
    refs = list(POSITION.finditer(s))
    if relative:
        if len(relative) != 1:
            return refuse()
        m = relative[0]
        anchor = by_name(saved, m[1], current)
        if not anchor:
            return refuse()
        pos = anchor + offset(m[2])
        if m[0][-1] in "份块颗根" and 1 <= pos <= len(saved.rows):
            if not meals.compatible(
                meals.visible_name(dict(saved.rows[pos - 1])), m[0][-1]
            ):
                return refuse()
    elif refs:
        if len(refs) != 1:
            return refuse()
        m = refs[0]
        pos = position(m, len(saved.rows), current)
    else:
        if result := name_request(game, s, saved, current):
            return result
        if PRONOUN.fullmatch(s):
            return select(game, current or (1 if len(saved.rows) == 1 else 0))
        if (current or re.search(r"选|挑|换|改", s)) and (m := RENAME.fullmatch(s)):
            return select(game, by_name(saved, m[2], current), noun=m[2], unit=m[1])
        if not current and "幸运饼干" not in s and not s.endswith(",剩下的留着"):
            return None
        if re.search(r"吃了|啃了|吃过|吃完|在吃|刚才|刚刚|已经", s):
            return refuse()
        request = meals.parse(s.removesuffix("得了").removesuffix(",剩下的留着"))
        if request and request.get("meal"):
            return named(game, request)
        return refuse() if current else None
    value = s[: m.start()] + "@" + s[m.end() :]
    if current and value == "@":
        return select(game, pos)
    return serve(game, value, pos)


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
        return (
            refuse(EXPIRED)
            if POSITION.search(normalize_positions(s)) or "第" in s
            else None
        )
    if "@" in s:
        return refuse()
    if re.search(r"(?<!幸运)饼干", s) and by_name(saved, "幸运饼干", current):
        s = re.sub(r"(?<!幸运)饼干", "幸运饼干", s)
    keep = bool(current and s.startswith("不换了,"))
    if keep:
        s = s.removeprefix("不换了,")
    s, old = change(s, saved, current)
    if not s:
        return refuse()
    result = choose(game, s, saved, current)
    if keep and (not result or result.get("meal_index") != current):
        return refuse()
    if old and not result:
        if m := RENAME.fullmatch(s):
            result = select(game, by_name(saved, m[2], current), unit=m[1])
    if old and (not result or result.get("meal_index") == old):
        return refuse()
    if result is None and (NUMBER_HINT.search(s) or re.search(r"吃[0-9]+$", s)):
        return refuse()
    return result
