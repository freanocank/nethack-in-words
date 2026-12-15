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
    r"它们?|其中的?|[这那]里头(?=拿|取|丢|扔)|(?:刚才|刚刚|刚|方才)(?:查|看|瞧|检查|查看)过?的(?=吧|啊|呀|$)|(?:刚才|刚刚|刚|方才|前面|上次)(?:查|瞧|看|翻|检查|查看|看到|看见|说|提到)?(?:过|出来|了)?的?"
    r"(?:这|那)(?:一?[个件样种份组堆摞叠]|些)|"
    r"[这那](?:个|件|些|东西|一?[组摞堆叠]|玩意儿?)(?=[，,嘛啊吧我给先就全都拿放丢扔吃喝读装塞收里中整通搁垫好填了]|$)"
)
# Consume only a self-correction or a comment about the previous parameter.
# A second request, a condition or a quotation cannot be trimmed as filler.
_REPAIR = re.compile(
    r"^(?:啊|呃|哎呀|哦)?(?:我|刚才|刚刚|我刚才)?(?:不对|错了|口误了?|搞反了?|说反了?|"
    r"说错了?|说岔了?|搞错了?|弄错了?|选错了?|看错了?|纠正一下|更正一下|等一下|等等|想了下|想了一下|"
    r"(?:没必要|用不着|不用|等不了|不必)那么久|换个方向|换个数量|(?:找|问|认|选|看)错人了?|刚才那样|"
    r"(?:步数|方向|数量|物品|次数|东西)我?(?:说|弄|报|选|写)错了?|"
    r"(?:手滑)?(?:少说|多说|说少|说多)了(?:一[个次份步])?)[,，]?"
)
_REPLACE = re.compile(
    r"^(?:请|帮我|给我)?(?:把)?(?:数量|次数|方向|步数|目标|物品|东西|数目)?(?:就|只)?"
    r"(?:改成|改为|改到|换成|换作|换到|换个|换|改|(?:往[上下])?调到|加到|减到|增加到|减少到|该是|应该是?|是说|就要|只要|"
    r"我?要的是|我?指的是|我?说的是|我是说|我想要|我要|选|要|用|是|还是|那就)?"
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


def _reply_phrasing(text, prior):
    """Normalize a restated action and optional filler only when they match the pending verb."""
    op = prior["op"]
    text = re.sub(r"^(?:嗯+|哎|哦|呃|唉)[，,]?", "", text)
    text = re.sub(r"^(?:不对){2,3}", "不对", text)
    text = re.sub(r"(?:就够用了|就行了|就可以了|就好了)(?=[吧啊呀]?$)", "就行", text)
    if op == "move":
        text = re.sub(r"^(?:还是|继续)(?:向|往|朝)那边走[,，]", "方向不变，", text)
    if op in ("move", "wait", "search", "drop_some"):
        text = re.sub(r"^(?:再想想|想了想|想了一下)[，,]", "", text)
    if op == "search":
        text = re.sub(r"^(?:搜|搜查|搜索)的次数", "次数", text)
    if op in ("drop_some", "wait", "move", "search"):
        # A comment about the old count cannot introduce another count.
        if m := re.match(
            rf"^({COUNT})(?:个|次|步|份|回合|轮)(?:太|有点|有些)(?:多|少|久|远)了?[,，]", text
        ):
            if amount(m[1]) == prior.get("count"):
                text = text[m.end() :]
    if op == "eat":
        text = re.sub(r"^(?:肚子饿了|嘴馋了|有点饿了)[，,](?=换|改)", "", text)
    return text


def correction(text, prior, items, choices=None):
    """Change exactly one argument without authorizing the original or edited action."""
    if not actions.is_utterance(text) and not text.isdecimal():
        return None
    original = clean(text)
    if re.search(r"要是|只要.+就|如果|假如|[?？]|或者|还是.+还是|只在|条件", original):
        return None
    op = prior["op"]
    original = _reply_phrasing(original, prior)
    # The unchanged field may be stated before or after the correction.
    # Require that it exists and that the edit changes a different field.
    fixed = None
    for slot, name in (
        ("count", "数量|步数|次数|数目"),
        ("direction", "方向"),
        ("target", "东西|物品|目标"),
    ):
        phrase = rf"(?:{name})(?:照旧|没错|一样|不变|不用改|保持不变)"
        shorter = re.sub(rf"^(?:{phrase})[,，]|[,，](?:{phrase})$", "", original)
        if shorter != original:
            if slot not in prior or fixed:
                return None
            original, fixed = shorter, slot
    if prior.get("target"):
        original = re.sub(r"^" + re.escape(prior["target"]) + r"算了[,，](?=换|改)", "", original)
    if op in ("eat", "drink", "read", "drop", "drop_some"):
        verb = {"eat": "吃", "drink": "喝", "read": "读"}.get(op, "放下")
        original = re.sub(rf"^我?(?:想|要){verb}的(?:其实)?是", "换成", original)
    repaired = _REPAIR.sub("", original)
    parameter = re.match(r"^(?:请|帮我|给我)?把?(方向|数量|步数|次数|目标|物品|东西|数目)", repaired)
    requested = None
    if parameter:
        name = parameter[1]
        requested = (
            "direction" if name == "方向" else "target" if name in ("目标", "物品", "东西") else "count"
        )
    value = _REPLACE.sub("", repaired)
    edited = value != original
    value = re.sub(r"[,，](?:其他|别的|剩下的)(?:都)?(?:留着|保留)$|[,，]再远(?:可)?不行$", "", value)
    value = re.sub(r"(?:就好|就行|就成|就够了|够了|好了|得了|才对|吧|啊|呀|啦|喔|哦){1,2}$", "", value)
    value = {"俩": "两", "仨": "三"}.get(value, value)
    if not value or UNSAFE.search(value) or re.search("[，,。！!]", value):
        return None
    label = actions.normalize(prior)
    if op in COUNT_OPS and fixed != "count" and requested in (None, "count"):
        unit = {"move": "步|格子?|个格子", "search": "次|遍|回合|下", "wait": "个?回合|轮|次"}.get(op, UNIT)
        verb = {"move": "走|走上", "search": "搜|搜索", "wait": "等|等待"}.get(op, "放下?|丢下?|扔下?")
        match = re.fullmatch(rf"(?:只|就)?(?:{verb})?({COUNT})(?:{unit})?", value)
        if match:
            count = amount(match[1])
            if count == label.get("count") or (op in {"drop", "drop_some"} and not label.get("target")):
                return None
            if op in {"drop", "drop_some"}:
                updated = bound(dict(label, op="drop_some", count=count), items)
                if prior.get("expected") and updated and prior["expected"] != updated["expected"]:
                    return None
                return updated
            return dict(label, count=count)
    if op in DIRECTION_OPS and fixed != "direction" and requested in (None, "direction"):
        suffix = {"talk": "那位|那个人|那只", "move": "走|那头|那边"}.get(op, "那扇门?|的门|那边的?")
        verb = {"move": "走|往", "talk": "找|问|跟|和", "open": "开|打开", "close": "关|关上"}[op]
        match = re.fullmatch(rf"(?:{verb})?" + intents._DIR + rf"(?:{suffix}|的)?", value)
        if match:
            d = intents._DIRECTIONS[match[1]]
            return dict(label, direction=d) if d != prior.get("direction") else None
    if op not in ITEM_OPS or fixed == "target" or requested not in (None, "target"):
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
    if not choices and not edited and not original.startswith(("另", "另外")):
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
    # Track whether the only container has been named before “放进去”.
    bag_topic = re.match(r"^(?:我的?|随身的?)?麻袋(?:里|中)(?:还)?(?:有空|有空间|有空位)[，,]", rest)
    if bag_topic:
        rest = rest[bag_topic.end() :]
    rest = re.sub(r"^(?:嗯+|哦|呃|啊|哎)[，,]?", "", rest)
    rest = re.sub(r"^(?:现在|那就|那|请|先|给我|帮我|我想|我要|直接|就|把|将)+", "", rest)
    rest = re.sub(r"^它(?:当中|里面|里头)?(?:给我|帮我|替我)", "它", rest)
    rest = re.sub(r"^它(?:当中|里头)", "它里面", rest)
    rest = re.sub(r"^它(全都|都|通通|全部|全|统统)(?:给我|帮我|替我)", r"它\1", rest)
    rest = re.sub(r"^(吃|啃|喝|读|念)([一1]" + UNIT + r")它", r"它\1\2", rest)
    rest = re.sub(r"^(吃|啃|喝|读|念)它了$", r"\1它", rest)
    rest = re.sub(r"(?:吧|啊|呀|啦|好了|就行|就成|就好|就够了){1,2}$", "", rest)
    rest = re.sub(r"^它(?:嘛|啊|呀)?[,，]", "它", rest)
    rest = re.sub(r"[,，]?(?:填填肚子|垫垫肚子|垫垫)$", "", rest)
    if UNSAFE.search(rest) or re.search(r"[,，。!！]|和|其他|另外|那边|剩余|其余", rest):
        return None
    single = rf"(?:一|1){UNIT}"
    verbs = {
        "eat": "吃掉|吃下去|吃了|吃|啃掉|啃|食用",
        "drink": "喝下去|喝掉|喝了|喝|饮用",
        "read": "读一下|读完|读|念一下|念",
    }
    label = None
    for op, verb in verbs.items():
        if re.fullmatch(
            rf"(?:(?:从)?它(?:里面?|中)?(?:给我|给|就|先)?(?:拿出?|取出?)?(?:{single})?(?:{verb})|(?:{verb})它|它(?:{verb}){single})",
            rest,
        ):
            label = dict(op=op, target=target)
            break

    whole = r"(?:整组|整个|整堆|整摞|全都|都|全部|全|统统|通通)?"
    place = r"(?:在|到)?(?:这儿的?|这里的?)?(?:脚下|地上|脚边|地面上)"
    if m := re.fullmatch(rf"它(?:里面?的?)?({COUNT}){UNIT}(?:放下?|丢下?|扔下?|搁){place}", rest):
        label = dict(op="drop_some", target=target, count=amount(m[1]))
    elif m := re.fullmatch(rf"(?:放下|丢下?|扔下?|扔掉|丢掉)({COUNT}){UNIT}它(?:{place})?", rest):
        label = dict(op="drop_some", target=target, count=amount(m[1]))
    if re.fullmatch(
        rf"它{whole}(?:放下|丢下|丢掉|扔掉|扔下|(?:放|丢|扔|搁|留){place})", rest
    ) or re.fullmatch(r"(?:放下|丢下|扔下|扔掉|丢掉)它", rest):
        label = dict(op="drop", target=target)
    if re.fullmatch(
        rf"它{whole}(?:装|放|收|塞|存)(?:进|入|到|回)?(?:我?的?|我?(?:带|背)着?的|随身的?)?(?:[那这][只个])?麻袋(?:里|中|里去)?",
        rest,
    ):
        label = dict(op="stash", target=target)
    if bag_topic:
        if not re.fullmatch(rf"它{whole}(?:装|放|收|塞|存)(?:进|入)(?:去|来)", rest):
            return None
        label = dict(op="stash", target=target)
    if m := re.fullmatch(
        rf"(?:从)?它(里面?|中)?(?:只|就)?(放下?|丢下?|扔下?|扔掉|丢掉|留下?|拿出?|取出?)"
        rf"(?:({COUNT}){UNIT}|(俩|仨))(?:(?:放|扔|留)?({place}))?",
        rest,
    ):
        if not m[5] and (m[2][0] in "留拿取" or m[1] and m[2] == "放"):
            return None
        count = amount(m[3]) if m[3] else {"俩": 2, "仨": 3}[m[4]]
        label = dict(op="drop_some", target=target, count=count)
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
    if (
        label["op"] in ("eat", "read", "drink")
        and re.search("它们|这些|那些|堆|组|摞", refs[0][0])
        and not re.search(single, rest)
    ):
        return None
    if label["op"] in ("stash", "drop") and re.search(r"其中|[这那]一?[份颗张瓶件]$", refs[0][0]):
        return None
    result = bound(label, items)
    if result and result["expected"] == focus["item"]:
        return result
    return None


def describe(intent):
    op = intent["op"]
    item = intent.get("expected")
    if op in actions.RESERVES and item:
        import reserve

        return reserve.describe(intent)
    parts = [actions.NAMES[op]]
    if direction := DIR_CN.get(intent.get("direction")):
        parts.append(direction)
    if item:
        parts.append(f"{item['letter']} · {item['name']}")
    elif intent.get("target"):
        parts.append(intent["target"])
    if "count" in intent:
        parts.append(f"× {intent['count']}")
    elif item and op in ("stash", "retrieve", "drop"):
        parts.append(f"× {item['count']}（整组）")
    return " ".join(parts)


def panel(game):
    question = game.pending
    if question and question.get("intent", {}).get("watch"):
        return None
    if (
        game.revisions and question and question["type"] == "confirm"
        and question["at"] == game.frame.fingerprint and question["intent"].get("expected")
    ):
        import quantity_edit

        if question["intent"]["op"] in quantity_edit.COUNTED:
            result = quantity_edit.panel(question["intent"])
            if getattr(game, "transfer_previews", False):
                import paired_edit
                import transfer_preview

                if view := question.get("projection"):
                    result["summary"] = "当前 → 预计 · " + view["target"] + " · " + transfer_preview.summary(view)
                    result["projection"] = view
                elif question["intent"].get("target") in paired_edit.UNIT:
                    result["can_preview"] = True
            return result
    if (
        game.reserves
        and question
        and question["type"] == "confirm"
        and question["intent"]["op"] in actions.RESERVES
        and question["at"] == game.frame.fingerprint
        and question["intent"].get("expected")
    ):
        import reserve

        return reserve.panel(question["intent"])
    if (
        game.portions
        and question
        and question["type"] == "confirm"
        and question["intent"]["op"] in sacks.OPS
        and question["at"] == game.frame.fingerprint
        and question["intent"].get("expected")
    ):
        import portions

        return portions.panel(question["intent"])
    if game.frame.mode != "play":
        return None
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
        commands = ("把它放进麻袋", "把它放下", "吃掉它", "读它", "喝掉它")
        if getattr(game, "meal_review", False) and game.focus["target"] == "食物":
            commands = ("吃它",)
        examples = [
            t
            for t in commands
            if reference(t, game.focus, game.items)
        ]
        if game.portions and "把它放进麻袋" in examples:
            examples.insert(0, "把其中一份放进麻袋")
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
    # Only a named topic can supply a referent inside the same utterance.
    if re.fullmatch(
        r"[^,，它]*(?:药水|药剂|口粮|苹果|卷轴|戒指|指环|护身符|项链|灯|靴|斗篷|宝石|法术书|魔杖|梨)(?:就在我身上)?[,，].*它.*",
        text,
    ):
        return False
    return not re.search(r"等它[0-9一二两三四五六七八九十]+个?回合", text)


def edit_only(text):
    """Out-of-context replacement words must not start a fresh move."""
    return bool(
        re.match(
            r"^(?:请|帮我|先|那就|我)?(?:改为|改成|换成|换到|改到|说错|不对|纠正|搞错|还是改|改下方向|改下数量)",
            clean(text),
        )
    )
