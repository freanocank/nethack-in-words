"""Verified armor follow-ups and moving one whole inventory entry to a free letter."""

import re

import inventory
import letter_choice
import meals
from route_words import stamp
from spoken_actions import ARMOR, FOOD

LOST = "无法核实刚才的装备。请查看背包并重新说出物品名。"
HINT = "请指定一件物品和一个空闲的背包字母，例如「把软呢帽改到 Z 栏」。大小写不同。"
CHANGED = "背包或画面已变化，请重新选择。"
NATIVE = "原版提示或调整结果未能核实。请查看当前画面和背包。"
PREFIX = r"(?:请你?|麻烦你?|帮我|替我|给我|现在|还是|那就|先|再|劳驾|就){0,4}"
END = r"(?:吧|呗|呀|就好|就行了?|好了)?"
HATS = ("软呢帽", "皮帽")
NAMES = "|".join((*ARMOR, *FOOD, "麻袋", "试金石", "钥匙", "毛巾", "油灯", "白蜡烛"))
REF = r"它|这个|这件|那件|(?:刚才|刚刚|刚)?(?:摘下?的|脱下?的|穿上的|戴上的)?[这那](?:顶(?:帽子|软呢帽)?|件(?:皮夹克)?|双(?:长靴|短靴)?)"
SUBJECT = rf"(?P<subject>{REF}|{NAMES}|[a-zA-Z])"
INDEX = r"(?:的|在)?(?:背包里?的?)?(?:字母|编号|栏位)"
DEST = r"(?P<letter>[a-zA-Z])"
ADJUST = re.compile(
    rf"{PREFIX}(?:把|将)?(?:背包里的?)?{SUBJECT}(?:{INDEX})?(?:给我|帮我|就)?"
    rf"(?:改|换|移|调|放|挪|设)(?:为|到|成){DEST}(?:栏位?)?{END}"
)
USE = re.compile(rf"{PREFIX}(?:把|将)?{SUBJECT}{INDEX}(?:就)?用{DEST}{END}")
RETURN = re.compile(
    rf"{PREFIX}(?:把|将)?(?:{SUBJECT})?(?:给我)?(?:重新|再)?"
    rf"(?P<verb>戴|穿|脱|摘)(?P<tail>回去|回来|回|好|上|下|下来|掉|了)"
    rf"(?P<after>{REF})?{END}"
)
SOURCE = re.compile(r"What do you want to adjust\? \[([a-zA-Z-]+) or \?\*\]")
SLOT = re.compile(r"Adjust letter to what \[([a-zA-Z-]+)\] \(\? see used letters\)\?")


def noun(item):
    if item and item["category"] == "armor" and item["count"] == 1:
        return next((name for name in ARMOR if item["name"].endswith(name)), None)


def active(g):
    if not g.gear_dialogue or not g.recent_armor or g.pending or g.frame.mode != "play":
        return
    at, item = g.recent_armor
    if at == stamp(g.frame) and item in g.items:
        return item


def remember(g, before, after):
    if not g.gear_dialogue or not noun(after) or not before:
        return
    if (
        before["letter"] == after["letter"]
        and before["equipped"] != after["equipped"]
        and before["raw"].removesuffix(" (being worn)")
        == after["raw"].removesuffix(" (being worn)")
    ):
        g.recent_armor = (stamp(g.frame), after.copy())


def matches(subject, item):
    name = noun(item)
    if not name:
        return False
    if not subject or subject in ("它", "这个", "这件", "那件"):
        return True
    if "顶" in subject and name not in HATS:
        return False
    if "件" in subject and name not in ("皮夹克", "长袍", "皮甲"):
        return False
    if "双" in subject and name not in ("皮手套", "长靴", "短靴"):
        return False
    if ("摘" in subject or "脱" in subject) and item["equipped"]:
        return False
    if ("穿上" in subject or "戴上" in subject) and not item["equipped"]:
        return False
    return all(n == name for n in ARMOR if n in subject)


def shortcut(g):
    if item := active(g):
        head = noun(item) in HATS
        if item["equipped"]:
            return "摘下它" if head else "脱下它"
        return "戴回去" if head else "穿回去"
    return ""


def recognize(g, text):
    if not text.isprintable() or len(text) > 64:
        return
    s = (
        letter_choice.clean(text)
        if g.letter_edits
        else text.replace(" ", "").rstrip("。！!")
    )
    if prior := letter_choice.anchor(g):
        if changed := letter_choice.revise(g, prior, s):
            return changed
    item = active(g)
    if m := ADJUST.fullmatch(s) or USE.fullmatch(s):
        subject, dest = m["subject"], m["letter"]
        if not re.search(r"字母|编号|栏", s):
            return dict(op="unsafe", gear_error=HINT)
        relative = bool(re.fullmatch(REF, subject))
        if relative and not matches(subject, item):
            return dict(op="unsafe", gear_error=LOST)
        target = noun(item) if relative else subject
        return dict(
            op="adjust",
            target=f"{target} → {dest}",
            subject=target,
            destination=dest,
            anchor=item.copy() if relative else None,
        )
    if re.search(r"背包字母|背包编号|字母|[a-zA-Z]栏|(?:改到|挪到)[A-Za-z]", s):
        return dict(op="unsafe", gear_error=HINT)
    if g.letter_edits and letter_choice.REQUEST.search(s):
        return dict(op="unsafe", gear_error=letter_choice.HINT)
    if m := RETURN.fullmatch(s):
        subject = m["subject"] or m["after"]
        if subject and not re.fullmatch(REF, subject):
            return
        if not item and "回" not in s and "刚" not in s:
            return
        if not subject and "回" not in s and "重新" not in s:
            return
        verb = m["verb"]
        put = verb in ("穿", "戴")
        if (
            m["subject"]
            and m["after"]
            or not matches(subject, item)
            or put == item["equipped"]
            or (verb in ("戴", "摘")) != (noun(item) in HATS)
            or put != (m["tail"] in ("回去", "回来", "回", "好", "上"))
        ):
            return dict(op="unsafe", gear_error=LOST)
        return dict(
            op="wear" if put else "takeoff",
            target=noun(item),
            bound=True,
            expected=item.copy(),
            armor_reference=True,
        )
    if re.search(r"(戴|穿)回|重新(戴|穿)|刚摘|刚脱", s) and not any(
        n in s for n in ARMOR
    ):
        return dict(op="unsafe", gear_error=LOST)


def resolve(g, plan):
    items = inventory.candidates(g.items, "inspect", plan["subject"])
    if len(items) != 1 or not re.fullmatch("[A-Za-z]", items[0]["letter"]):
        return
    if plan["anchor"] and items[0] != plan["anchor"]:
        return
    return items[0]


def offer(g, plan):
    before = g.frame
    if not g.refresh() or not meals.same_turn(before, g.frame):
        return CHANGED
    item = resolve(g, plan)
    if not item:
        return "背包里未找到唯一匹配项。请查看背包后用当前字母指定。"
    dest = plan["destination"]
    if any(i["letter"] == dest for i in g.items):
        if g.letter_edits:
            return letter_choice.remember(g, plan, item)
        return f"背包字母 {dest} 已占用。请选择空闲字母，不会交换或合并。"
    label = f"{item['name']} × {item['count']} · {item['letter']} → {dest}"
    g.ask("confirm", dict(plan, expected=item.copy()))
    g.pending["gear_summary"] = label
    return f"调整整组背包字母 {label}。核对大小写后确定，也可改字母或取消。"


def confirm(g, question, text, key):
    plan = question["intent"]
    if text in ("取消", "算了", "不"):
        return "已取消，没有调整背包。"
    if g.letter_edits and text not in ("确定", "确认"):
        changed = letter_choice.revise(g, plan, text)
        if not changed or changed.get("gear_error"):
            g.intent = changed or dict(op="unsafe")
            return "已取消原提议。" + g.intent.get("gear_error", letter_choice.HINT)
        g.intent, g.source = changed, "改口"
        return offer(g, changed)
    if m := re.fullmatch(r"(?:改成|换成|改到|换到)\s*([a-zA-Z])\s*栏?", text):
        new = m[1]
        g.intent = dict(
            plan,
            anchor=plan["expected"],
            destination=new,
            target=f"{plan['subject']} → {new}",
        )
        return offer(g, g.intent)
    if text not in ("确定", "确认"):
        g.pending = question
        return "请核对字母后输入「确定」，或取消。"
    g.intent, g.source = plan, "确认"
    before = g.frame
    dest = plan["destination"]
    if (
        not g.refresh()
        or not meals.same_turn(before, g.frame)
        or resolve(g, plan) != plan["expected"]
        or any(i["letter"] == dest for i in g.items)
    ):
        return CHANGED
    item = plan["expected"]
    original = item["letter"]
    expected = {i["letter"]: i for i in g.items}
    del expected[original]
    expected[dest] = dict(item, letter=dest)
    for send, mode, pattern, letter in (
        (key, "item", SOURCE, original),
        (original, "prompt", SLOT, dest),
    ):
        f = g.press(send)
        if not (
            f.mode == mode
            and f.y == 0
            and f.prompt == f.message
            and f.stats == before.stats
            and (match := pattern.fullmatch(f.prompt))
            and meals.includes_letter(match[1], letter)
        ):
            return NATIVE
    f = g.press(dest)
    g.native = f.message
    if (
        f.mode != "play"
        or not meals.same_turn(before, f)
        or not g.refresh()
        or not meals.same_turn(before, g.frame)
        or {i["letter"]: i for i in g.items} != expected
    ):
        return NATIVE
    if noun(item):
        g.recent_armor = (stamp(g.frame), expected[dest].copy())
    return f"已将{item['name']}的背包字母从 {original} 改为 {dest}。"
