"""One pending edit or one follow-up to a verified inventory inspection. No game I/O."""

import re

import actions
import intents
import inventory
import sacks
from nhtty import DIR_CN

COUNT = r"(?:十[一二三四五六七八九]?|二十|[一两二三四五六七八九]|[1-9]|1[0-9]|20)"
UNIT = r"[个颗张瓶份块件枚条双根本支卷袋盏]"
ITEM_OPS = {"eat", "drink", "read", "drop", "drop_some", "wear", "takeoff", "remove", "puton", "rub"}
COUNT_OPS = {"drop", "drop_some", "search", "wait", "move"}
DIRECTION_OPS = {"move", "open", "close", "talk"}
REFERENCE = re.compile(
    r"它们?|(?:刚才|刚刚|刚|方才|前面)(?:查过?|看过?|瞧过?|检查过?)?的?(?:这|那)(?:个|件|样|些|种|份|一组)|[这那](?:个|件|些|东西|一组|一摞|一堆|玩意儿?)(?=吧|给|先|就|全|都|拿|放|丢|扔|吃|喝|读|装|塞|收|$)"
)
CORRECTION = re.compile(
    r"^(?:不对|不是|说错|改|换|纠正|搞错|错了|应该是|我(?:是说|说的是|指的是|要的是)|算了|别|取消|只要|数量|方向|另一|另外|还是|那就)"
)
UNSAFE = re.compile(
    r"[?？;；/…、:：“”‘’「」\x00-\x1f]|如果|假如|假设|要是|除非|万一|的话|一旦|才|不|别|勿|"
    r"等到|等我|算了|先停|还是|或者|要么|然后|顺便|再|同时|以及|接着|并且|能否|是否|吗|么|呢|"
    r"好不好|可以|想想|可能|考虑|建议|怎么|怎样|如何|该|说过|写着|他说|她说|听说|好像|大概|随便|任意|少量|部分|一半"
)


def clean(text):
    return re.sub(r"\s+", "", text.strip().rstrip("。！!"))


def amount(digits):
    if not re.fullmatch(COUNT, digits):
        return None
    return int(digits) if digits.isdecimal() else intents._NUMBERS.index(digits.replace("两", "二"))


def resolve_item(items, op, target):
    matches = inventory.candidates(items, "drop" if op == "stash" else op, target)
    return matches[0] if len(matches) == 1 else None


def bound(label, items):
    """Require an unchanged, uniquely eligible stack, not merely a matching letter."""
    item = resolve_item(items, label["op"], label["target"])
    if item is None or label.get("count", 1) > item["count"]:
        return None
    if label["op"] == "stash":
        bag = resolve_item(items, "apply", "麻袋")
        if not bag or not sacks._ordinary(bag) or item == bag or item["slot"] or "unpaid" in item["raw"]:
            return None
        label = dict(label, bag=bag.copy())
    return dict(label, expected=item.copy(), bound=True)


def correction(text, prior, items, choices=None):
    """Change exactly one argument without authorizing the original or edited action."""
    if not actions.is_utterance(text) and not text.isdecimal():
        return None
    value = clean(text)
    value = re.sub(
        r"^(?:啊|呃|哎呀|哦)?(?:不对|说错了?|错了|搞错了?|纠正一下|更正一下|等一下|等等)[,，]?", "", value
    )
    value = re.sub(
        r"^(?:请|帮我|给我)?(?:把)?(?:数量|次数|方向|步数|目标|物品)?(?:就|只)?(?:改成|改为|换成|换作|换到|换个|换|改|该是|应该是|是说|就要|只要|我要的是|我指的是|我说的是|我是说|我想要|我要|选|要|用|是)?",
        "",
        value,
    )
    value = re.sub(r"(?:就好|就行|够了|好了|吧|啊|呀|啦|喔|哦)$", "", value)
    op = prior["op"]
    if not value or UNSAFE.search(value) or re.search("[，,。！!]", value):
        return None
    label = actions.normalize(prior)
    if op in COUNT_OPS:
        unit = {"move": "步|格子?|个格子", "search": "次|遍|回合|下", "wait": "个?回合|轮|次"}.get(op, UNIT)
        verb = {"move": "走|走上", "search": "搜|搜索", "wait": "等|等待"}.get(op, "放下?|丢下?")
        match = re.fullmatch(rf"(?:只|就)?(?:{verb})?({COUNT})(?:{unit})?", value)
        if match:
            count = amount(match[1])
            if count == label.get("count") or (op == "drop" and not label.get("target")):
                return None
            if op in {"drop", "drop_some"}:
                return bound(dict(label, op="drop_some", count=count), items)
            return dict(label, count=count)
    if op in DIRECTION_OPS:
        match = re.fullmatch(intents._DIR + r"(?:那边|那扇门|的门|那位|走)?", value)
        if match:
            d = intents._DIRECTIONS[match[1]]
            return dict(label, direction=d) if d != prior.get("direction") else None
    if op not in ITEM_OPS:
        return None
    pool = choices or items
    if re.fullmatch(r"另(?:外)?(?:一|那)?(?:个|件|份|枚|瓶|只|样|种|条|块)", value):
        current = prior.get("expected") or resolve_item(items, op, label.get("target", ""))
        if not current:
            return None
        other = [
            i
            for i in inventory.candidates(pool, op)
            if i != current and i["category"] == current["category"]
        ]
        if len(other) != 1:
            return None
        value = other[0]["name"]
    elif choices and (number := re.fullmatch(r"第(" + COUNT + r")(?:个|件|枚|瓶|项|只)?", value)):
        rank = amount(number[1])
        if rank > len(choices):
            return None
        selected = choices[rank - 1]
        if selected not in items or label.get("count", 1) > selected["count"]:
            return None
        return dict(label, target=selected["letter"], expected=selected.copy(), bound=True)
    elif not re.fullmatch(r"[\u3400-\u9fff]{1,24}", value) or intents.has_amount(value):
        return None
    if (
        not choices
        and not CORRECTION.match(clean(text))
        and not re.match("^(?:选|要|用|我|是)", clean(text))
    ):
        return None
    item = resolve_item(pool, op, value)
    if not item or item == prior.get("expected"):
        return None
    return bound(dict(label, target=value), items)


def reference(text, focus, items, suggest=None):
    """Bind one explicit pronoun to the last inspected stack. Return proposal or abstain."""
    if not actions.is_utterance(text):
        return None
    value = clean(text)
    refs = list(REFERENCE.finditer(value))
    if not focus or len(refs) != 1:
        return None
    target = focus["target"]
    before, after = value[: refs[0].start()], value[refs[0].end() :]
    rest = before + "它" + after
    if UNSAFE.search(rest) or re.search(r"[,，。!！]|和|其他|另外|那边|剩余|其余", rest):
        return None
    rest = re.sub(r"^(?:现在|那就|那|请|先|给我|帮我|我想|我要|直接|就|把|将)+", "", rest)
    rest = re.sub(r"(?:吧|啊|呀|啦|好了|就行|就好)$", "", rest)
    verbs = {
        "eat": "吃掉|吃下去|吃了|吃|啃掉|食用",
        "drink": "喝下去|喝掉|喝了|喝|饮用",
        "read": "读一下|读完|读|念一下|念",
        "drop": "放下|丢下|丢掉|扔掉|扔下|放到地上|放在地上|放在脚边|放到脚下",
    }
    label = None
    for op, verb in verbs.items():
        if re.fullmatch(rf"(?:它(?:给我|给|就)?(?:{verb})|(?:{verb})它)", rest):
            label = dict(op=op, target=target)
            break
    if re.fullmatch(
        r"它(?:整组|全都|都|全部|全)?(?:装|放|收|塞|存)(?:进|入|到|回)(?:我的|随身的?)?麻袋(?:里|中|里去)?",
        rest,
    ):
        label = dict(op="stash", target=target)
    if m := re.fullmatch(
        rf"(?:从)?它(?:里|里面|中)?(?:只|就)?(?:放下?|丢下?|扔下?|留下?|拿出)({COUNT}){UNIT}(?:放|扔|留)?(?:在|到)?(?:脚下|地上|脚边)?",
        rest,
    ):
        if "拿出" in rest and not re.search("地上|脚下|脚边", rest):
            return None
        label = dict(op="drop_some", target=target, count=amount(m[1]))
    if (
        label is None
        and suggest
        and re.fullmatch(
            r"(?:它|给|我|就|赶紧|快|赶快|直接|吃|啃|嚼|喝|饮|读|念|放下|丢下|扔下|掉|光|完|下|去|了|吧){2,12}",
            rest,
        )
        and len(re.findall("吃|啃|嚼|喝|饮|读|念|放下|丢下|扔下", rest)) == 1
    ):
        # A prediction must agree with an explicit action cue and copy the whole inspected name.
        expanded = before + target + after
        result = suggest(expanded)
        op = result.get("op")
        cues = {"eat": "吃|啃", "drink": "喝|饮", "read": "读|念", "drop": "放下|脚下|地上|丢下"}
        if (
            op in cues
            and result.get("target") == target
            and re.search(cues[op], rest)
            and not re.search("分|点|半|剩|留|些|另外|其他|[0-9一二两三四五六七八九十]", rest)
            and not re.search("取出|拿出|掏|先|拿来|然后|[吃喝读].+[吃喝读放]", rest)
        ):
            label = dict(op=op, target=target, via_model=True)
    if not label:
        return None
    result = bound(label, items)
    if result and result["expected"] == focus["item"]:
        return result
    return None


def describe(intent):
    op = intent["op"]
    item = intent.get("expected")
    parts = [actions.NAMES[op]]
    if direction := DIR_CN.get(intent.get("direction")):
        parts.append(direction)
    if item:
        parts.append(f"{item['letter']} · {item['name']}")
    elif intent.get("target"):
        parts.append(intent["target"])
    if "count" in intent:
        parts.append(f"× {intent['count']}")
    elif item and op in ("stash", "drop"):
        parts.append(f"× {item['count']}（整组）")
    return " ".join(parts)


def panel(game):
    if game.frame.mode != "play":
        return None
    question = game.pending
    if question and question["at"] == game.frame.fingerprint:
        intent = question["intent"]
        op = intent["op"]
        if op not in COUNT_OPS | ITEM_OPS | DIRECTION_OPS:
            return None
        if question["type"] == "choose":
            return dict(
                kind="choose",
                summary="待选择 · " + actions.NAMES[op],
                examples=["第一个", "第二个"][: len(question["choices"])],
            )
        if question["type"] not in ("clause", "confirm"):
            return None
        examples = []
        if op in COUNT_OPS:
            unit = {"move": "步", "wait": "回合", "search": "次"}.get(op, "份")
            count = 2 if intent.get("count") == 1 else 1
            if op not in ITEM_OPS or count <= intent.get("expected", {}).get("count", 0):
                examples.append("改成" + ("两" if count == 2 else "一") + unit)
        if op in DIRECTION_OPS:
            examples.append("改成向北" if intent.get("direction") != "n" else "改成向南")
        if op in ITEM_OPS:
            for item in inventory.candidates(game.items, op):
                if item.get("category") != intent.get("expected", {}).get("category"):
                    continue
                phrase = "换成" + item["name"]
                if correction(phrase, intent, game.items):
                    examples.append(phrase)
                    break
        return dict(kind="edit", summary="待确认 · " + describe(intent), examples=examples)
    if not question and game.focus and game.focus["at"] == game.frame.fingerprint:
        item = game.focus["item"]
        examples = [
            t
            for t in ("把它放进麻袋", "把它放下", "吃掉它", "读它", "喝掉它")
            if reference(t, game.focus, game.items)
        ]
        if examples:
            return dict(
                kind="refer",
                summary=f"它 · {item['letter']} · {item['name']} × {item['count']}",
                examples=examples[:2],
            )
    return None


def is_reference(text):
    if not REFERENCE.search(text):
        return False
    # Explicit subjects before the comma belong to the current utterance.
    if re.fullmatch(r"[^,，它]+[,，].*它.*", text):
        return False
    return not re.search(r"等它[0-9一二两三四五六七八九十]+个?回合", text)
