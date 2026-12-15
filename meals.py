"""Reviewed inventory meals: never turn a ground-food question into consent."""

import re
import unicodedata

import inventory

LEVELS = {
    "Satiated": "已经吃饱",
    "Hungry": "饥饿",
    "Weak": "饿得虚弱",
    "Fainting": "饿得快晕倒",
    "Fainted": "已经饿晕",
    "Starved": "饿死",
}
PACK = r"(?:(?:我的?)?(?:背包|包|物品栏|行囊|身上)(?:里头|里面|里|中|内)?的?|随身(?:带着?)?的?|(?:我?自己|我|身上)(?:带着?|携带)的|(?:背|带)着的)"
DINNER = r"(?:吃(?:掉|下去|下|上|点|了|吃)?|啃(?:掉|个)?|食用|进食|尝尝?|尝一尝)"
HUNGRY = r"(?:我?肚子都?叫了|饿得不行了|(?:我?肚子?|我|现在)?(?:有点儿?|太|好|很|真|快|已经|有些)?(?:饿|饿坏|饿扁|饿死|饿得慌|饥饿)了?)"
QUERY = re.compile(
    rf"(?:(?:{HUNGRY},?)?(?:看看|看下|看一下|查查|列出|列一下|显示|检查|帮我看看)?(?:{PACK})?(?:还?有)?(?:什么(?:能吃的|吃的|食物)|能吃什么|吃的(?:有啥|有什么)?|食物(?:有哪些|有多少)?|还有什么吃的|有什么可以吃的|还有吃的吗|有什么好吃的|能吃的东西)|{HUNGRY}|(?:我)?(?:现在)?饿不饿|我饿了吗)"
)
NAMES = {
    n: n
    for n in "口粮 压缩口粮 苹果 胡萝卜 橙子 梨 香蕉 幸运饼干 煎饼 奶油派 精灵薄饼 甜瓜 糖果棒".split()
}
NAMES.update(干粮="口粮", 配给口粮="口粮", 粮食="口粮")
NOUN = "(?:" + "|".join(NAMES) + ")"
QUALIFIED_NOUN = re.compile(rf"(?:(?:红|黄|青|绿)色?的?|未诅咒的?|祝福的?)?{NOUN}")
UNIT = r"(?:[这那]?[1一]?(?P<unit>[点个颗根份枚只块片]))?"
TAKE = r"(?:拿出|取出|掏出|挑出|找出|选出|拿|取|选|找|挑|掏)"
REQUEST = re.compile(
    rf"(?:(?P<front>{DINNER})|(?:从|把|将)?)(?:{PACK})?(?:剩下?的)?{TAKE}?(?:来)?{UNIT}(?P<name>{NOUN})(?P<end>,?(?:就|来|拿来|拿出来|给我|直接)?{DINNER}(?:它了?|[1一](?P<after>[个颗根份枚只块片]))?)?"
)
FLOOR = re.compile(
    r"There (?:is (?:an?|the) .+ here; eat it|are [1-9][0-9]* .+ here; eat one)\? \[ynq\] \(n\)"
)
INVENTORY = re.compile(r"What do you want to eat\? \[([a-zA-Z-]+) or \?\*\]")
CAUTION = re.compile(
    r"\b(?:corpses?|tins?|unpaid|shopworn|cursed|partly eaten|named|called|for sale)\b",
    re.I,
)
BUSY = "请核对原版进食提示。没有自动答应。"
HELP = "请只指定背包里的一份食物，例如「吃一份口粮」。没有进食。"


UNITS = {
    "苹果": "点颗个枚只",
    "橙子": "点颗个枚只",
    "口粮": "点份块个",
    "胡萝卜": "点根个",
    "幸运饼干": "块片枚个只",
    "梨": "颗个枚只",
    "香蕉": "根个",
}
STOCK = re.compile(
    rf"(?:(?:从|把)?{PACK}(?:有|这|那)?)?(?P<n>[1-9一二两三四五六七八九俩])(?P<unit>[个颗根份枚只块片])?"
    rf"(?P<name>{NOUN})(?:里面?|中|当中)?,?我?(?:先|就|只)?(?:挑|选|拿)?(?:"
    rf"{DINNER}[一1](?P<end>[个颗根份枚只块片])|[一1](?P<before>[个颗根份枚只块片]){DINNER})"
)
RETRACT = re.compile(
    rf"^(?:不吃{NOUN}了?|刚想吃{NOUN}|{NOUN}(?:先)?算了),"
    rf"(?:直接|改|还是改|换成|换|改成)?(?=吃|啃)"
)
IGNORE_GROUND = re.compile(
    r"^(?:别(?:动|碰|吃)(?:地上|脚下|脚边)的|(?:地上|脚下|脚边)(?:那个|的)(?:别动|别碰|留着|不要)),"
)


def visible_name(item):
    return re.sub(r"^(?:未诅咒|祝福) ", "", item["name"])


def supported(item):
    return (
        item["category"] == "food"
        and not CAUTION.search(item["raw"])
        and visible_name(item) in NAMES.values()
    )


def compatible(noun, *units):
    return all(not u or noun not in UNITS or u in UNITS[noun] for u in units)


PURPOSE = re.compile(
    rf"(?:先|那就先?|就|请)?(?:用|拿|来|消耗)(?P<item>(?:{PACK})?(?:[1一]?[个颗根份枚只块片])?{NOUN})"
    r"(?:充(?:一?下)?饥|(?:填填|填饱|垫垫|垫下|垫一下|垫)肚子)(?:吧|啊)?"
)
SERVE = re.compile(
    rf"(?:从)?{PACK}有?(?:[一1]?[个颗根份枚只块片])?(?P<item>{NOUN})(?:里面?)?,"
    rf"(?:(?:选|拿|挑)(?:一|1)(?P<unit>[个颗根份枚只块片]){DINNER}|{DINNER}它)"
)
APPETITE = re.compile(rf"^(?:赶路(?:要紧|{HUNGRY})|开饭了?|歇脚呢|嘴馋了|{HUNGRY}),?")


def parse(text):
    if not text.isprintable() or len(text) > 100:
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if QUERY.fullmatch(s.rstrip("?")):
        return {"op": "inspect", "target": "食物", "meal_query": True}
    if purpose := PURPOSE.fullmatch(s):
        s = "吃" + purpose["item"]
    if not re.search(r"吃|啃|食用|进食|尝", s):
        return None
    if re.search(
        r"(?:吃(?!的|呢)|啃|食用)[^,。!?]{0,8}(?:地面|地板|地上|脚下|脚边|麻袋里)|(?:脚下|地上|地面|地板|麻袋里|脚边)[^,。!?]*(?:吃掉|啃|食用|吃一)",
        s,
    ):
        return {"op": "unsafe", "meal_error": True}
    s = APPETITE.sub("", s)
    s = RETRACT.sub("", s)
    if IGNORE_GROUND.match(s) and re.search(PACK, s):
        s = IGNORE_GROUND.sub("", s)
    s = re.sub(
        r"^(?:那就|请你?|麻烦你?|给我|帮我|先|现在|我想|我要|让我|我|直接|就|只|想|来|赶快|赶紧){0,4}",
        "",
        s,
    )
    s = re.sub(
        r"(?:垫垫(?:肚子)?|填填肚子|解解馋|充饥|垫一下|顶一下|应付下|对付一下|吧|好了|就行|就好|啊|呀|呗){0,2}$",
        "",
        s,
    )
    s = re.sub(rf"^从{PACK}(?:拿出|取出|掏出|拿|取)?(?={DINNER})", "", s)
    s = re.sub(
        rf"^({DINNER})([一1]?[个颗根份枚只块片])({PACK})(?={NOUN}$)", r"\1\3\2", s
    )
    s = re.sub(rf",(?:选|要|就要|只要){PACK}(?:那种|那个)?$", "", s)
    if serve := SERVE.fullmatch(s):
        noun = NAMES[serve["item"]]
        if not compatible(noun, serve["unit"]):
            return {"op": "unsafe", "meal_error": True}
        return {"op": "eat", "target": noun, "meal": True}
    if stock := STOCK.fullmatch(s):
        noun = NAMES[stock["name"]]
        num = (
            "一二三四五六七八九".find(
                stock["n"].replace("两", "二").replace("俩", "二")
            )
            + 1
        )
        if not compatible(noun, stock["unit"], stock["end"], stock["before"]):
            return {"op": "unsafe", "meal_error": True}
        return {
            "op": "eat",
            "target": noun,
            "meal": True,
            "meal_stock": num or int(stock["n"]),
        }
    last = "最后" in s
    if last:
        s = re.sub(rf"(?<=里)最后(?=[这那一1]?[个颗根份枚只块片]{NOUN}$)", "", s)
    m = REQUEST.fullmatch(s)
    if not m or bool(m["front"]) == bool(m["end"]):
        return None
    noun = NAMES[m["name"]]
    unit = m["unit"] or m["after"]
    if m["unit"] and m["after"] or not compatible(noun, unit):
        return {"op": "unsafe", "meal_error": True}
    return {
        "op": "eat",
        "target": noun,
        "meal": True,
        **({"meal_stock": 1} if last else {}),
    }


def permits(text, intent, *, model=False):
    """Never let a shortened fallback span remove a veto or replace the source."""
    if intent["op"] != "eat":
        return True
    value = unicodedata.normalize("NFKC", text).replace(" ", "")
    if model:
        target = intent.get("target")
        if (
            not target
            or not re.search("吃|啃|尝|食用|进食", value)
            or QUALIFIED_NOUN.findall(value) != [target]
        ):
            return False
    return not re.search(
        r"上局|上一局|最后|记得|随后|后来|记住|提醒|到时|下楼|上楼|以后|之后|下次|等到|待会|稍后|改天|明天|下回|说|建议|据|问|想起|让他|给它|给他|让它|"
        r"踩着|这格|那格|放着|地上|地面|地板|脚下|脚边|脚底|地里|掉在|袋里|箱中|箱里|捡|买|吃光|吃净|给猫|给狗|喂|"
        r"几|多少|能吃|可以吃|吃过|吃完|已经|刚刚|差点|差一点|刚才|上次|之前|曾经|听说|说要|想过|"
        r"给别人|给同伴|宠物|给小狗|给小猫|俩|两|半|[二三四五六七八九十]|[02-9]|[1一]{2}|[都全每]|再吃|别吃|不|没|吗|么|[?]",
        value,
    )


def hunger(f):
    return next(
        (LEVELS[w] for w in f.stats.get("effects", "").split() if w in LEVELS), ""
    )


def ready(f):
    return (
        f.mode == "play"
        and bool(f.stats.get("turn"))
        and f.stats.get("effects") in ("", "Hungry", "Weak")
    )


def food_list(game):
    before = game.frame
    if not game.refresh():
        return game.hint()
    items = inventory.candidates(game.items, "eat", "")
    status = hunger(game.frame)
    prefix = ("当前状态为" + status + "。") if status else "原版没有显示饥饿。"
    if not items:
        return prefix + "背包里没有认出的食物。"
    if game.meal_list:
        import meal_choice

        if meal_choice.remember(game, before, items):
            shown = "、".join(
                f"{n}. {i['letter']} · {i['name']} × {i['count']}"
                for n, i in enumerate(items, 1)
            )
            return prefix + "背包食物有 " + shown + "。清单不保证食物安全。"
    if (
        not game.meal_list
        and len(items) == 1
        and game.dialogue_mode
        and supported(items[0])
        and ready(game.frame)
    ):
        game._next_focus = dict(
            target="食物", item=items[0].copy(), at=game.frame.fingerprint
        )
    shown = "、".join(f"{i['letter']} · {i['name']} × {i['count']}" for i in items)
    return prefix + "背包食物有 " + shown + "。清单不保证食物安全。"


def floor(f):
    return (
        f.mode == "yesno"
        and f.y == 0
        and f.prompt == f.message
        and FLOOR.fullmatch(f.prompt) is not None
    )


def meal_question(game):
    f = game.frame
    if f.mode in ("item", "yesno", "prompt") and game.meal_blocked == f.fingerprint:
        return True
    return f.mode == "yesno" and (
        floor(f)
        or re.search(r"\b(?:eat (?:it|one)|continue eating)\?", f.prompt, re.I)
        is not None
    )


def eligible(f, letter):
    if not (
        f.mode == "item"
        and f.y == 0
        and f.prompt == f.message
        and (m := INVENTORY.fullmatch(f.prompt))
    ):
        return False
    return includes_letter(m[1], letter)


def includes_letter(spec, letter):
    tokens = re.findall(r"[A-Za-z](?:-[A-Za-z])?", spec)
    if "".join(tokens) != spec:
        return False
    letters = []
    for token in tokens:
        if len(token) == 1:
            letters.append(token)
        elif token[0].islower() == token[-1].islower() and token[0] < token[-1]:
            letters.extend(chr(n) for n in range(ord(token[0]), ord(token[-1]) + 1))
        else:
            return False
    return len(set(letters)) == len(letters) and letter in letters


def same_turn(before, f):
    return (
        before.stats == f.stats
        and before.rows[1:] == f.rows[1:]
        and (before.pets or []) == (f.pets or [])
    )


def stop(game):
    game.native = game.frame.message
    game.meal_blocked = game.frame.fingerprint
    return BUSY + "可取消或切换到原版按键。"


def consume(game, item):
    before = game.frame
    if not ready(before) or not supported(item):
        return "无法核对背包食物或角色状态，已停止。"
    f = game.press("e")
    seen = set()
    while floor(f):
        if len(seen) >= 12 or f.prompt in seen or not same_turn(before, f):
            return stop(game)
        seen.add(f.prompt)
        f = game.press("n")
    if not same_turn(before, f) or not eligible(f, item["letter"]):
        return stop(game)
    game.press(item["letter"])
    return feedback(game, before.stats["turn"], item, (before.x, before.y))


FRUIT = {
    "苹果": re.compile(r"^Delicious!  Must be a Macintosh!(?=$|  |--More--)"),
    "橙子": re.compile(r"^This orange is delicious!(?=$|  |--More--)"),
}


def one_less(before, after, item, match):
    """Compare all food rows when one action didn't advance the displayed turn."""

    def others(rows):
        return [
            i for i in rows if i["category"] == "food" and i["letter"] != item["letter"]
        ]

    if item not in before or others(before) != others(after):
        return False
    if item["count"] == 1:
        return match is None
    return bool(
        match
        and match["count"] == item["count"] - 1
        and supported(match)
        and {**match, "raw": item["raw"], "count": item["count"]} == item
    )


def feedback(
    game, turn, item, position, finished=False, interrupted=False, fruit=False
):
    """Only carry evidence through explicit message-page advances, never consent."""
    result = game.frame
    game.native = result.message
    finished = finished or bool(
        re.search(
            r"You finish eating|You're finally finished|You consume|This .+ is delicious",
            result.message,
        )
    )
    # Only a complete, item-specific message can establish a same-turn meal.
    pattern = FRUIT.get(visible_name(item))
    fruit = fruit or bool(pattern and pattern.match(result.message))
    finished = finished or fruit
    interrupted = interrupted or "You stop eating" in result.message
    if result.mode == "more":
        game.meal_receipt = (
            result.fingerprint,
            turn,
            item,
            position,
            finished,
            interrupted,
            fruit,
        )
        return "已选择背包里的食物。点「继续」翻页，查看原版结果。"
    if result.mode != "play":
        return stop(game)
    before = game.items
    if not game.refresh():
        return game.hint()
    match = next((i for i in game.items if i["letter"] == item["letter"]), None)
    n = match["count"] if match and match["name"] == item["name"] else 0
    partial = any("partly eaten" in i["raw"] for i in game.items)
    if interrupted:
        return "进食被打断。" + ("背包里有吃剩的食物。" if partial else "请核对背包。")
    now = result.stats.get("turn", 0)
    same = (
        now == turn
        and fruit
        and position == (game.frame.x, game.frame.y)
        and game.frame.stats == result.stats
        and one_less(before, game.items, item, match)
    )
    if (now > turn or same) and n == item["count"] - 1 and not partial:
        if finished:
            return f"吃完了背包里的{item['name']}，这一组还剩 {n}。"
        return f"背包里的{item['name']}少了一份，还剩 {n}。请核对原版消息。"
    return "未核实是否吃完。请查看原版消息和背包。"
