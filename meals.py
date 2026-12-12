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
PACK = r"(?:(?:我的?)?(?:背包|包|物品栏|行囊|身上)(?:里头|里面|里|中|内)?的?|随身(?:带着?)?的?|(?:自己|我)(?:带着?|携带)的)"
DINNER = r"(?:吃(?:掉|下去|下|上|点|了|吃)?|啃(?:掉|个)?|食用|进食)"
HUNGRY = r"(?:我?肚子?|我|现在)?(?:有点儿?|太|好|很|真|快|已经|有些)?(?:饿|饿坏|饿扁|饿死|饿得慌|饥饿)了?"
QUERY = re.compile(
    rf"(?:(?:{HUNGRY},?)?(?:看看|看下|看一下|查查|列出|列一下|显示|检查|帮我看看)?(?:{PACK})?(?:还?有)?(?:什么(?:能吃的|吃的|食物)|能吃什么|吃的(?:有啥|有什么)?|食物(?:有哪些|有多少)?|还有什么吃的|有什么可以吃的|还有吃的吗|有什么好吃的|能吃的东西)|{HUNGRY}|(?:我)?(?:现在)?饿不饿|我饿了吗)"
)
NAMES = {
    n: n
    for n in "口粮 压缩口粮 苹果 胡萝卜 橙子 梨 香蕉 幸运饼干 煎饼 奶油派 精灵薄饼 甜瓜 糖果棒".split()
}
NAMES.update(干粮="口粮", 配给口粮="口粮", 粮食="口粮")
NOUN = "(?:" + "|".join(NAMES) + ")"
UNIT = r"(?:[这那]?[1一]?(?P<unit>[点个颗根份枚只块]))?"
TAKE = r"(?:拿出|取出|掏出|挑出|找出|选出|拿|取|选|找|挑)"
REQUEST = re.compile(
    rf"(?:(?P<front>{DINNER})|(?:从|把|将)?)(?:{PACK})?{TAKE}?(?:来)?{UNIT}(?P<name>{NOUN})(?P<end>,?(?:来|拿来|拿出来|给我)?{DINNER}(?:它|[1一](?P<after>[个颗根份枚只块]))?)?"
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


def parse(text):
    if not text.isprintable() or len(text) > 100:
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if QUERY.fullmatch(s.rstrip("?")):
        return {"op": "inspect", "target": "食物", "meal_query": True}
    if re.fullmatch(
        rf"用(?:{PACK})?(?:[1一]?[个颗根份枚只块])?{NOUN}(?:充饥|垫垫肚子)吧?", s
    ):
        s = "吃" + s[1:]
    if not re.search(r"吃|啃|食用|进食", s):
        return None
    if re.search(
        r"(?:吃(?!的|呢)|啃|食用)[^,。!?]{0,8}(?:地面|地板|地上|脚下|脚边|麻袋里)|(?:脚下|地上|地面|地板|麻袋里|脚边)[^,。!?]*(?:吃掉|啃|食用|吃一)",
        s,
    ):
        return {"op": "unsafe", "meal_error": True}
    s = re.sub(rf"^{HUNGRY},?", "", s)
    s = re.sub(
        r"^(?:那就|请你?|麻烦你?|给我|帮我|先|现在|我想|我要|让我|我|直接|就|只|想|来){0,4}",
        "",
        s,
    )
    s = re.sub(r"(?:垫垫肚子|填填肚子|充饥|垫一下|吧|好了|就行|就好|啊){0,2}$", "", s)
    s = re.sub(rf"^从{PACK}(?:拿出|取出|掏出|拿|取)?(?={DINNER})", "", s)
    m = REQUEST.fullmatch(s)
    if not m or bool(m["front"]) == bool(m["end"]):
        return None
    noun = NAMES[m["name"]]
    unit = m["unit"] or m["after"]
    units = {
        "苹果": "点颗个枚只",
        "橙子": "点颗个枚只",
        "口粮": "点份块个",
        "胡萝卜": "点根个",
    }
    if m["unit"] and m["after"] or unit and noun in units and unit not in units[noun]:
        return {"op": "unsafe", "meal_error": True}
    return {"op": "eat", "target": noun, "meal": True}


def permits(text, intent):
    """Never let a shortened fallback span remove a veto or replace the source."""
    if intent["op"] != "eat":
        return True
    value = unicodedata.normalize("NFKC", text).replace(" ", "")
    return not re.search(
        r"地上|地面|地板|脚下|脚边|地里|掉在|袋里|箱中|箱里|捡|买|"
        r"几|多少|能吃|可以吃|吃过|吃完|已经|刚刚|差点|差一点|刚才|上次|之前|曾经|听说|说要|想过|"
        r"俩|两|半|[二三四五六七八九十]|[02-9]|[1一]{2}|[都全每]|再吃|别吃|不|没|吗|么|[?]",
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
    if not game.refresh():
        return game.hint()
    items = inventory.candidates(game.items, "eat", "")
    status = hunger(game.frame)
    prefix = ("当前状态为" + status + "。") if status else "原版没有显示饥饿。"
    if not items:
        return prefix + "背包里没有认出的食物。"
    if len(items) == 1 and game.dialogue_mode and not CAUTION.search(items[0]["raw"]):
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
    return f.mode == "yesno" and (
        game.meal_blocked == f.fingerprint
        or floor(f)
        or "eat it?" in f.prompt
        or "eat one?" in f.prompt
        or "Continue eating?" in f.prompt
    )


def eligible(f, letter):
    if not (
        f.mode == "item"
        and f.y == 0
        and f.prompt == f.message
        and (m := INVENTORY.fullmatch(f.prompt))
    ):
        return False
    tokens = re.findall(r"[A-Za-z](?:-[A-Za-z])?", m[1])
    if "".join(tokens) != m[1]:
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
    if not ready(before) or item["category"] != "food" or CAUTION.search(item["raw"]):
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
    return feedback(game, before.stats["turn"], item)


def feedback(game, turn, item, finished=False, interrupted=False):
    """Only carry evidence through explicit message-page advances, never consent."""
    result = game.frame
    game.native = result.message
    finished = finished or bool(
        re.search(
            r"You finish eating|You're finally finished|You consume|This .+ is delicious",
            result.message,
        )
    )
    interrupted = interrupted or "You stop eating" in result.message
    if result.mode == "more":
        game.meal_receipt = (result.fingerprint, turn, item, finished, interrupted)
        return "已选择背包里的食物。请翻页查看原版结果。"
    if result.mode != "play":
        return stop(game)
    if not game.refresh():
        return game.hint()
    match = next((i for i in game.items if i["letter"] == item["letter"]), None)
    n = match["count"] if match and match["name"] == item["name"] else 0
    partial = any("partly eaten" in i["raw"] for i in game.items)
    if interrupted:
        return "进食被打断。" + ("背包里有吃剩的食物。" if partial else "请核对背包。")
    if result.stats.get("turn", 0) > turn and n == item["count"] - 1 and not partial:
        if finished:
            return f"吃完了背包里的{item['name']}，这一组还剩 {n}。"
        return f"背包里的{item['name']}少了一份，还剩 {n}。请核对原版消息。"
    return "未核实是否吃完。请查看原版消息和背包。"
