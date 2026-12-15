"""Read the requested locations on one turn, never selecting an object."""

import re
import unicodedata

import ground_dialogue
import ground_pickup
import inventory
import queries
import sacks
import stock_take

LABELS = {"P": "背包", "S": "随身麻袋", "F": "脚下"}
_PLACES = {
    "P": r"(?:我的?)?(?:背包|包里|身上|物品栏|行囊)(?:里面?|中|内)?",
    "S": r"(?:我的?)?(?:随身的?)?麻袋(?:里(?:面|头)?|中|内)?",
    "F": r"(?:我)?(?:脚底?下|脚边|地上|地面上?)",
}
_PLACE = "(?:" + "|".join(_PLACES.values()) + ")"
_JOIN = r"(?:、|,|跟|和|与|以及|加上?)"
_SCOPE = rf"{_PLACE}(?:{_JOIN}{_PLACE}){{0,2}}的?"
_ITEMS = queries._COUNT_NOUNS.difference(inventory.CATEGORIES["coin"])
_NOUN = (
    "(?:" + "|".join(map(re.escape, sorted(_ITEMS, key=lambda x: (-len(x), x)))) + ")"
)
_COUNT = rf"(?:现在)?(?:分别|各自?|一共|总共|合计|加起来)?(?:还?(?:有|剩下?|放着|装着)|共有)?{queries._HOW_MANY}"
_WHERE = r"(?:分别|各自?)在(?:哪(?:里|儿)?|什么地方)"
_LEAD = re.compile(
    r"^(?:请你?|麻烦你?|帮我|给我|我想)?(?:帮我)?(?:数一?数|数|清点|看看|查查|查|查看)?(?:一下)?"
)
_NAMED = (
    re.compile(rf"(?P<places>{_SCOPE}){_COUNT}(?P<item>{_NOUN})"),
    re.compile(rf"(?P<places>{_SCOPE})(?P<item>{_NOUN}){_COUNT}"),
    re.compile(rf"(?P<item>{_NOUN}),?(?P<places>{_SCOPE}){_COUNT}"),
)
_SPLIT = re.compile(
    rf"(?P<item>{_NOUN})?(?:{_COUNT}[,?]?{_WHERE}|(?:那|这)?(?:三处|三个地方)(?:合起来)?{_COUNT})"
)
_REPEAT = re.compile(
    rf"(?P<a>{_PLACE})的?(?P<item>{_NOUN}){_JOIN}(?P<b>{_PLACE})的?(?P=item){_COUNT}"
)
_MORE = re.compile(rf"(?:那)?(?P<places>{_SCOPE})(?:呢|{_COUNT})")
_SIGNAL = re.compile(r"几|多少|呢")


def request(text, focus=None):
    if len(text) > 80 or not text.isprintable() or not _SIGNAL.search(text):
        return None
    line = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。?!")
    line = _LEAD.sub("", line).removesuffix("呀")
    if "几" in line or "多少" in line:
        line = line.removesuffix("呢")
    if (
        re.search(r"附近|周边|旁边|前面|楼上|楼下|远处|隔壁|那边", line)
        and re.search(r"几|多少", line)
        and re.search(_NOUN, line)
    ):
        return dict(
            op="unsafe",
            stock_error="只能核对背包、随身麻袋或脚下这一格的数量。没有查看其他位置。",
        )
    if match := _SPLIT.fullmatch(line):
        sources = "PSF"
        target = match["item"]
    else:
        if match := _REPEAT.fullmatch(line):
            target = match["item"]
            places = [match["a"], match["b"]]
        else:
            for pattern in _NAMED:
                if match := pattern.fullmatch(line):
                    target = match["item"]
                    break
            else:
                match = _MORE.fullmatch(line)
                if not match:
                    return None
                target = None
            places = re.split(_JOIN, match["places"].removesuffix("的"))
        tokens = [
            next(k for k, p in _PLACES.items() if re.fullmatch(p, loc))
            for loc in places
        ]
        sources = "".join(k for k in LABELS if k in tokens)
        if len(tokens) != len(sources):
            return dict(
                op="unsafe", stock_error="同一位置出现多次，请分别说清要查哪些地方。"
            )
        if target and sources == "P":
            return None  # Retain the single-pack query and its existing item focus.
    if not target and not focus:
        if line.endswith("呢") and len(sources) == 1:
            return None
        return dict(op="unsafe", stock_error="请先说清要清点什么物品。")
    return dict(
        op="inspect",
        target=target or focus,
        stock_sources=sources,
        stock_reference=not target,
    )


def transferred(game, raw):
    """Only the noun survives a verified delta. No counts, letters or pickup permission."""
    item = ground_pickup.stack(raw)
    if (
        game.frame.mode == "play"
        and not game.pending
        and item
        and not ground_pickup.RISK.search(raw)
        and item.noun in _ITEMS
        and item.noun not in ("麻袋", "袋子")
    ):
        game.last_transfer = ground_dialogue.stamp(game.frame), item.noun


def recent(game):
    saved = getattr(game, "last_transfer", None)
    if saved and game.recount and saved[0] == ground_dialogue.stamp(game.frame):
        return saved[1]


_AFTER = re.compile(
    rf"(?:那|那我)?(?:现在|目前|这下)?(?:一共|总共|合计)?(?:还有|还剩下?|剩下?|共有|有)?{queries._HOW_MANY}(?:了|呢|呀|啊)?"
)


def wrong_unit(text, target):
    allowed = (
        ground_dialogue.UNITS.get(target, stock_take._UNITS.get(target, "")) + "个件"
    )
    return any(
        m[0][-1] not in "几少" + allowed for m in re.finditer(queries._HOW_MANY, text)
    )


def after_transfer(text, target):
    if len(text) > 80 or not text.isprintable():
        return None
    line = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。?!")
    plan = request(line.removesuffix("了"), target)
    if not plan:
        # Preserve the literal scope when the time word comes before it.
        location_first = re.sub(
            r"^(?:那)?(?:这下|现在|目前)(?=" + _PLACE + ")", "", line
        )
        if location_first != line:
            plan = request(location_first.removesuffix("了"), target)
    if plan and not plan.get("stock_reference"):
        return plan
    if not plan and _AFTER.fullmatch(line):
        plan = dict(
            op="inspect", stock_sources="PSF", target=target, stock_reference=True
        )
    if plan and wrong_unit(line, target):
        return dict(
            op="unsafe",
            stock_error=f"刚才移动的是「{target}」。请说清要查的物品名。",
        )
    return plan


def recognize(game, text):
    if target := recent(game):
        return after_transfer(text, target)
    last = game.stock_focus
    focus = last[1] if last and last[0] == ground_dialogue.stamp(game.frame) else None
    if (
        getattr(game, "recount", False)
        and "剩" in text
        and len(text) <= 80
        and text.isprintable()
    ):
        line = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。?!")
        if _AFTER.fullmatch(line):
            if focus and not wrong_unit(line, focus):
                return dict(
                    op="inspect",
                    stock_sources="PSF",
                    target=focus,
                    stock_reference=True,
                )
            return dict(
                op="unsafe", stock_error="请说清要查什么，例如「背包里还剩多少口粮」。"
            )
    return request(text, focus)


def remember(game, target, choices=None):
    game.stock_focus = (ground_dialogue.stamp(game.frame), target, choices or {})


def title(sources):
    return "、".join(LABELS[s] for s in sources)


def panel(game):
    if game.frame.mode != "play" or game.pending:
        return None
    if target := recent(game):
        return dict(
            summary=f"重新清点 · {target}", examples=["现在还剩多少", "背包里还有多少"]
        )
    if draft := getattr(game, "intent", {}).get("stock_draft"):
        return dict(summary="查询当前数量", examples=[draft])
    info = game.stock_info
    if not info:
        return None
    counts = info["counts"]
    options = ["麻袋里呢", "脚下呢"]
    if len(counts) < len(LABELS):
        missing = next(k for k in "SFP" if k not in counts)
        options = [
            "一共多少，分别在哪",
            {"S": "麻袋里呢", "F": "脚下呢", "P": "背包里呢"}[missing],
        ]
    if game.stock_take and game.stock_focus:
        options = [*stock_take.examples(game.stock_focus), *options][:2]
    return dict(summary="清点 · " + info["target"], examples=options)


def _floor(game):
    if not ground_pickup._can_look(game):
        return None
    rows = ground_pickup._read(game, look_only=True)
    if not rows:
        if game.native == "You see no objects here." or ground_pickup.PREFIX.fullmatch(
            game.native
        ):
            return []
        return None
    if not all(ground_pickup.stack(row) for row in rows):
        return None
    return [inventory._item("", row, None) for row in rows]


def describe(game, intent, apply_key, question_matches):
    sources, target = intent["stock_sources"], intent["target"]
    before = game.frame
    if game.pending or game.native_menu or not ground_pickup._can_look(game):
        return "现在无法核实物品，请先查看原版画面。"
    rows = {}
    if "P" in sources or "S" in sources:
        if (
            not game.refresh()
            or not game.items
            or not ground_pickup._same(before, game.frame)
        ):
            return "没有读到完整的背包，未合计。"
        rows["P"] = game.items
    if "S" in sources:
        rows["S"] = sacks.read_carried(game, apply_key, question_matches)
        if not ground_pickup._same(before, game.frame):
            return "查看麻袋时画面有变化，未合计。请查看原版提示。"
    if "F" in sources:
        rows["F"] = _floor(game)
        if not ground_pickup._same(before, game.frame):
            return "查看脚下时画面有变化，未合计。请查看原版提示。"

    counts = {}
    for source in sources:
        items = rows[source]
        counts[source] = (
            None
            if items is None
            else sum(i["count"] for i in inventory.candidates(items, "inspect", target))
        )
    game.stock_info = dict(target=target, counts=counts)
    remember(
        game,
        target,
        stock_take.anchors(rows, sources, target) if game.stock_take else None,
    )
    shown = "、".join(
        LABELS[k] + ("未核实" if v is None else f" × {v}") for k, v in counts.items()
    )
    if None in counts.values():
        return f"「{target}」{shown}。有位置未核实，未合计。"
    return f"「{target}」{shown}。合计 × {sum(counts.values())}。"
