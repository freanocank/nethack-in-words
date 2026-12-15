"""Bind one literal source to one stack in the latest stock count. Never send keys."""

import re
import unicodedata
from dataclasses import dataclass

import ground_dialogue
import ground_pickup
import ground_words
import inventory
import sacks

AMBIGUOUS = (
    "请指定刚清点的一个位置和数量，例如「从麻袋拿一份」或「从地上捡一份」。没有取用。"
)
STALE = "没有可核对的清点结果，请重新清点或说出完整物品名。"
_SACK = r"(?:我(?:的)?|我?随身的?)?麻袋(?:里(?:面|头)?|中)?"
_FLOOR = r"(?:我)?(?:脚底?下|脚边|地上|地面上?)"
_SOURCE = re.compile(rf"(?P<sack>{_SACK})|{_FLOOR}")
_LEAD = re.compile(
    r"^(?:请你?|帮我|给我|我想|先|那就|那|就|只|麻烦你?|替我|把|将){0,4}"
)
_END = re.compile(r"(?:就好|就行|吧|一下|了){0,2}$")
_PICK = (
    r"(?:捡(?:起来|起|回[来去]?|走)?|拾(?:取|起来|起)|拿(?:起来|起|回来?|走)?|收起来)"
)
_OUT = r"(?:取(?:出来?|回来?|走)?|拿(?:出来?|回来?|走)?|掏(?:出来?)?)"
_AMOUNT = re.compile(rf"(?P<n>{ground_dialogue.NUMBER})(?P<unit>{ground_words.UNIT})")
_WHOLE = r"(?:全都|全部|整组|都|全|一整组|统统)"
_ACTION = re.compile(r"拿|取|掏|捡|拾|收起")
_UNITS = {"试金石": "块", "苹果": "颗", "口粮": "份"}


@dataclass(frozen=True)
class Stack:
    raw: str
    noun: str
    count: int
    bag: tuple | None = None


def anchors(rows, sources, target):
    """A category count is not permission to choose one of several matches."""
    result = {}
    for place in sources:
        if place not in "SF" or not rows[place]:
            continue
        matches = inventory.candidates(rows[place], "inspect", target)
        if len(matches) != 1:
            continue
        raw = matches[0]["raw"]
        item = ground_pickup.stack(raw)
        if (
            not item
            or ground_pickup.RISK.search(raw)
            or item.noun != inventory._ALIASES.get(target, target)
            or item.category == "coin"
        ):
            continue
        bag = None
        if place == "S":
            bags = inventory.candidates(rows["P"], "apply", "麻袋")
            if len(bags) != 1 or not sacks._ordinary(bags[0]):
                continue
            bag = bags[0]["letter"], bags[0]["raw"]
        result[place] = Stack(raw, item.noun, item.count, bag)
    return result


def examples(focus):
    for place, item in focus[2].items():
        unit = _UNITS.get(item.noun, "个")
        yield ("从麻袋取一" if place == "S" else "从地上捡一") + unit


def shape(place, s):
    """The location is @ and at most one explicit amount is #."""
    verb = _OUT if place == "S" else _PICK
    end = r"(?:出来?|回来)?" if place == "S" else r"(?:起来|回来)?"
    return bool(
        re.fullmatch(
            rf"(?:[从在]?@的?,?(?:给我|帮我)?(?:只|就)?(?:{_WHOLE})?{verb}(?:[那这]?#|{_WHOLE})?{end}"
            rf"|{verb}@的?(?:[那这]?#|{_WHOLE})?{end}"
            rf"|@的?(?:[那这]?#,?)?(?:给我|帮我)?(?:我?全?都要|{_WHOLE})?{verb})",
            s,
        )
    )


def refuse(reason):
    return dict(op="unsafe", stock_error=reason)


def recognize(game, text):
    if len(text) > 100 or not text.isprintable():
        return None
    focus = game.stock_focus
    if focus and re.fullmatch(
        rf"(?:我说的是|我是说|就是)(?:{_SACK}|{_FLOOR})的?[这那](?:份|个|一份|一个)[。!]?",
        text,
    ):
        return refuse("已看到位置。要取用请明确说出动作和数量。")
    if not _ACTION.search(text):
        return None
    if focus and re.search(r"麻袋(?:那边|这边|旁边|附近)", text):
        return refuse("只能从随身麻袋里取用。请重新清点并说清来源。")
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(
        r"[@#]|[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line
    ):
        return refuse(AMBIGUOUS) if focus else None
    line = _END.sub("", _LEAD.sub("", line.replace(" ", "")))
    locations = list(_SOURCE.finditer(line))
    if not locations:
        if focus and re.fullmatch(
            r"(?:都|全部|全)?(?:捡起?来?|拾取|拿|取|拿出|取出)(?:它|一个|一份|全部)?",
            line,
        ):
            return refuse(AMBIGUOUS)
        return None
    if len(locations) != 1:
        return None
    location = locations[0]
    source = "S" if location["sack"] else "F"
    s = line[: location.start()] + "@" + line[location.end() :]
    # 那份 / 那个 means exactly one, even when the stack has several.
    s = re.sub(rf"(?<=[那这])(?={ground_words.UNIT})", "一", s)
    # A repeated noun must agree exactly, including visible modifiers.
    if focus and s.startswith("@的" + focus[1]):
        s = "@的" + s[len("@的" + focus[1]) :]
    amount = _AMOUNT.search(s)
    if not shape(source, _AMOUNT.sub("#", s)):
        return None
    if not focus or focus[0] != ground_dialogue.stamp(game.frame):
        return refuse(STALE)
    item = focus[2].get(source)
    if not item:
        return refuse("刚才没有在这个位置核实唯一一组可取用的物品。没有取用。")
    count = item.count
    if not amount and count > 1 and not re.search(_WHOLE, s):
        return refuse(f"刚才清点到{item.noun} × {count}。请重新清点，指定数量或明确说全部取用。")
    if amount:
        count = ground_dialogue.number(amount["n"])
        if (
            not 1 <= count <= item.count
            or (re.search(_WHOLE, s) and count != item.count)
            or not ground_dialogue.compatible(s, item)
            or item.noun in _UNITS
            and amount["unit"] not in (_UNITS[item.noun], "个", "件")
        ):
            return refuse("请核对清点时的数量和单位，没有取用。")
    if not 1 <= count <= 20:
        return refuse("请明确给出 1 到 20 的取用数量。")
    plan = dict(
        op="retrieve_some" if source == "S" else "pickup_some",
        target=item.noun,
        count=count,
        stock_from=source,
        stock_raw=item.raw,
    )
    if source == "F":
        plan["ground"] = True
    else:
        plan["stock_bag"] = item.bag
    return plan
