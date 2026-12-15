"""Resolve an unnamed quantity once, only after a verified walk onto gold."""

import re
import unicodedata

import ground_dialogue
import ground_words
import route_words
import turn_watch

HINT = "没有拾取。请明确说「只拿两枚」或「地上留一枚」，也可以先看脚下。"
_AMOUNT = rf"({ground_dialogue.NUMBER})枚(?:金币)?"
_MOVE = r"(?:拿走?|捡(?:起来|起|走)?|拾取?|带走|收(?:下|起来|走)?|取走)"
_PLACE = r"(?:地上|地面上?|脚下|原地|这里|这儿|这格)"
_PREFIX = r"(?:请|帮我|先|只|就|把|给我){0,3}"
_TAIL = r"(?:吧|就好|就行了?|就够了?|即可|好了)?"
_TAKE = re.compile(rf"{_PREFIX}(?:(?:从)?{_PLACE})?{_MOVE}{_AMOUNT}{_TAIL}")
_KEEP = re.compile(
    rf"(?:请|先)?(?:{_PLACE}(?:只|就)?留下?{_AMOUNT}|(?:留下?|剩下?){_AMOUNT}在{_PLACE})"
    rf"(?:,?(?:其余|剩下的)(?:都|全)?{_MOVE})?{_TAIL}"
)
_ORDERED = re.compile(rf"{_PREFIX}(?:其中|这堆里的?){_AMOUNT}(?:都)?{_MOVE}{_TAIL}")
_BOTH = re.compile(rf"{_PREFIX}{_MOVE}{_AMOUNT},?(?:{_PLACE})?留下?{_AMOUNT}{_TAIL}")
_ALL = re.compile(
    rf"{_PREFIX}(?:(?:这|整)堆(?:金币)?(?:全都|全|都|全部)?{_MOVE}|{_MOVE}整堆){_TAIL}"
)
_HALF = re.compile(rf"{_PREFIX}(?:这堆)?{_MOVE}一半{_TAIL}")
# Limit learned paraphrases to one literal count and a single take verb.
# A model cannot supply the quantity or invert a reservation.
_WORDS = re.compile(
    r"请你?|帮我|帮忙|麻烦你?|劳驾|替我|给我|我想|我就|我|先|就|只|那就|只想|想要|想|"
    r"把|其中|这堆里面?|这堆|脚下|这里|地上|从|里面|这儿|里|的|进背包|进包里|"
    r"吧|就好|就够了?|就行了?|好了|呀|啊|即可|够了|就成|#"
)
_VERB = re.compile(rf"{_MOVE}|捎上|装|要|捞起|拣起")


def active(game):
    return (
        game.arrival_gold
        and game.collect_gold
        and game.gold_arrival is not None
        and game.gold_arrival == route_words.stamp(game.frame)
        and not game.pending
        and not game.native_menu
        and not turn_watch.reason(game.frame)
    )


def parse(text):
    if (
        len(text) > 80
        or not text.isprintable()
        or re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", text)
    ):
        return
    line = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!")
    if _ALL.fullmatch(line):
        return ("all", 0, 0)
    if _HALF.fullmatch(line):
        return ("half", 0, 0)
    for kind, pattern in (
        ("move", _TAKE),
        ("move", _ORDERED),
        ("keep", _KEEP),
        ("both", _BOTH),
    ):
        if m := pattern.fullmatch(line):
            values = [ground_dialogue.number(raw) for raw in m.groups() if raw]
            if all(values):
                return kind, values[0], values[1] if len(values) > 1 else 0
            return
    matches = list(re.finditer(_AMOUNT, line))
    if len(matches) != 1 or "#" in line:
        return
    amount = ground_dialogue.number(matches[0][1])
    masked = re.sub(_AMOUNT, "#", line)
    verbs = list(_VERB.finditer(masked))
    if not amount or len(verbs) != 1 or _WORDS.sub("", _VERB.sub("", masked)):
        return
    if "背包" in masked or "包里" in masked:
        if not re.fullmatch(
            rf"{_PREFIX}(?:从{_PLACE})?装#进(?:背包|包里){_TAIL}", masked
        ):
            return
        return "move", amount, 0
    return "candidate", amount, 0


def recognize(game, text, clock):
    if not active(game) or not re.search(r"枚|这堆|整堆|一半", text):
        return
    if not re.search(r"捡|拿|拾|收|要|带|捎|装|取|留|剩|捞|拣", text):
        return
    if "去捡" in text or any(
        ground_words.NAMES[m[0]] != "金币" for m in ground_words.NOUN.finditer(text)
    ):
        return
    parsed = clock.measure("parse_ms", parse, text)
    if not parsed:
        return ground_dialogue.refused(HINT)
    kind, n, other = parsed
    learned = kind == "candidate"
    if learned:
        head = game.ground_edit_filter
        if not head:
            return ground_dialogue.refused(HINT)
        try:
            label, confidence = clock.measure("model_ms", head, text)
            if label != "move" or not head.threshold <= confidence <= 1:
                return ground_dialogue.refused(HINT)
        except Exception:
            return ground_dialogue.refused(HINT)
        kind = "move"
    return dict(
        op="pickup",
        target="金币",
        ground=True,
        after_walk=True,
        floor_reference=True,
        ground_edit_model=learned,
        arrival_amount=(kind, n, other),
    )


def resolve(request, total):
    kind, n, other = request
    if kind == "all":
        return total
    if kind == "half" and total % 2 == 0:
        n = total // 2
    elif kind == "keep":
        n = total - n
    elif kind == "both" and n + other != total:
        return
    if 1 <= n <= min(total, 20):
        return n
