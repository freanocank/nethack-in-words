"""Bind the withdrawn amount to the open proposal before considering a replacement."""

import re

import portions
import quantity_edit

UNIT = {
    "口粮": "份",
    "苹果": "个颗",
    "胡萝卜": "根",
    "梨": "个",
    "香蕉": "根",
    "橙子": "个",
}
SIDE = {
    "retrieve": r"(?:麻袋里|麻袋中|袋里|袋内)",
    "drop": r"(?:背包里|身上|手里|随身)",
    "stash": r"(?:背包里|身上|手里|随身)",
}
MOVE = {
    "stash": r"(?:往麻袋里)?(?:存|塞|装|放)(?:进麻袋|进去|入麻袋|入袋|入|进袋)?Q(?:进麻袋|进去|入麻袋)?",
    "retrieve": r"(?:(?:从?麻袋里|袋里|从麻袋))?(?:取|拿|掏)(?:出来|出)?Q(?:出来)?",
    "drop": r"(?:放下|扔掉?|丢掉?|丢下|扔下|放到地上)Q|放Q到地上",
}


def pattern(action):
    side = SIDE[action]
    keep = rf"(?:{side}(?:给我)?(?:只|还)?)?(?:保留|留下?|留着)(?:在{side})?Q"
    return re.compile(rf"(?P<keep>{keep})|(?P<move>{MOVE[action]})")


PHRASE = {d: pattern(d) for d in MOVE}
# Closed set of discourse markers. All action words, places and item names
# must already have been accounted for in the two grounded requests.
WORDS = """不是 不要 别 不 对 不对 应该 应该是 要 该 说 的 是 指 我要 我想 我 我说 我是 我想要 我说的是
刚才 之前 刚刚 刚 原来 原先 先前 现在 这次 这回 已经 那句 这句 这话 那话 这个数 那个数 还 说法 那句话 这句话 自己
错了 错 说错了 讲错了 报错了 说反了 讲反了 搞错了 搞反了 数错了 口误 有误 算了 作废 撤回 不算 取消
改成 改为 换成 换为 改 换 把 将 改口 改一下 更正 给我 给自己 替我 帮我 就 只 请 了 来 算 按 照
而 而是 才 才是 就好 就行 就够了 才对 吧 啊 啦 呀 哦 好了 呢 , A B""".split()
MARK = re.compile("|".join(sorted(set(WORDS), key=len, reverse=True)))
SHIFT = re.compile(
    r"(?:的?(?:数量|份数|数目)?)?(?:从|由)?Q(?:改成|改为|调成|改到|换成|变成|换为)Q"
)
FIRST = re.compile(r"(?:只|是|我要|我说的是)?A(?:才对|吧)?,?(?:而)?不是(?:要)?B")
LAST = re.compile(
    r"不是(?:要)?A,?(?:我)?是(?:说)?B|把?A(?:改成|改为|换成)B(?:吧|就好)?"
    r"|不A了,?B(?:吧|才对)?"
    r"|(?:刚才|刚刚|原来)?(?:说|要)?A(?:是我|我)?(?:说错了|搞反了|口误|不对),"
    r"(?:应该是?|改成?|我要的是|请给我)?B(?:吧|就好)?"
)


def mask(text):
    return portions._NOUN.sub("", portions._AMOUNT.sub("数份", portions.compact(text)))


def clauses(s, action):
    # A single repeated verb can govern a from/to construction.
    if shift := SHIFT.search(s):
        whole = s[: shift.start()] + "Q" + s[shift.end() :]
        m = PHRASE[action].search(whole)
        if m and re.fullmatch(
            r"(?:把|将|给我)?A(?:吧|就行|就好|好了)?",
            whole[: m.start()] + "A" + whole[m.end() :],
        ):
            return [m.lastgroup] * 2, "A改成B"
        return None
    roles = []

    def collect(m):
        roles.append(m.lastgroup)
        return "A" if len(roles) == 1 else "B"

    skeleton = PHRASE[action].sub(collect, s)
    if len(roles) != 2 or MARK.sub("", skeleton):
        return None
    return roles, skeleton


def bind(text, prior):
    item = prior.get("target")
    before = prior.get("expected")
    if (
        item not in UNIT
        or not before
        or len(text) > 72
        or not text.isprintable()
        or portions._NUM_GAP.search(text)
    ):
        return
    s = portions.compact(text)
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return
    found = list(portions._AMOUNT.finditer(s))
    if len(found) != 2 or any(m[0][-1] not in UNIT[item] for m in found):
        return
    nums = [portions.quantity(m) for m in found]
    action = prior["op"].split("_")[0]
    s = portions._AMOUNT.sub("Q", s)
    s = s.replace("Q" + item, "Q")
    pair = clauses(s, action)
    if not pair:
        return
    roles, skeleton = pair
    anchor = ("keep" if prior["op"].endswith("_keep") else "move", prior["count"])
    parts = list(zip(roles, nums))
    if parts.count(anchor) != 1:
        return
    index = 1 - parts.index(anchor)
    plan = quantity_edit._checked(prior, *parts[index])
    if not plan:
        return
    return plan, skeleton, ("first", "last")[index]


def resolve(g, text, prior):
    bound = g.clock.measure("parse_ms", bind, text, prior)
    if not bound:
        return
    plan, s, choice = bound
    if FIRST.fullmatch(s) or LAST.fullmatch(s):
        if choice == ("first" if FIRST.fullmatch(s) else "last"):
            return plan, "改口"
        return
    # A statistical prediction cannot repair an unbound clause, choose an
    # item, supply a number, or reverse the pending direction.
    if not g.pair_filter or not re.search(
        "错|撤回|作废|不对|口误|改|换|不是|别|不算|说反|算了|讲反|搞反|现在", s
    ):
        return
    if re.search("还是|也|都|或者|呢|要不|都不|不要了|不用|不想|没有|取消", s):
        return
    active = "A" if choice == "first" else "B"
    # Reject a change that is itself negated, even when the two numbers bind.
    if re.search(
        r"(?:不要|别|不该|不应|不许|不想)(?:给我|再|把|将|按|照|要)*A,?(?:改|换)", s
    ):
        return
    if re.search(r"(?:不是|别|不要|不该|不)(?:按|照|要|给我)?" + active, s):
        return
    if re.search(
        active
        + r"(?:那句话?|这句话?|的说法|是我?|说|我说|我报|这个数)?(?:口误|错|撤回|不算|作废|不对|算了|说错|讲错|说反|搞反|讲反)",
        s,
    ):
        return
    if re.search(
        "别把|不要把|别改|别换|不改|不换|不是要改|不是要换|不应该|不该改|不该换|说的不是",
        s,
    ):
        return
    if active == "A" and re.search("A,?(?:改成|换成|改为|换为)B", s):
        return
    try:
        guess, p = g.clock.measure("model_ms", g.pair_filter, mask(text))
        if guess == choice and g.pair_filter.threshold <= p <= 1:
            return dict(plan, pair_model=True), "模型"
    except Exception:
        return


def handle(g, text, prior):
    if len(list(portions._AMOUNT.finditer(portions.compact(text)))) < 2:
        return
    if result := resolve(g, text, prior):
        plan, g.source = result
        g.intent = plan
        g.ask("confirm", plan)
        return (
            "已替换原提议。"
            + quantity_edit.summary(plan)
            + "。请重新确认，尚未移动物品。"
        )
    g.intent = dict(op="unsafe", followup=True)
    if prior["op"].startswith("retrieve"):
        g.press("\x1b")
    return "两处数量未能和原提议核对，已取消。请重新说要移动或留下几份。"
