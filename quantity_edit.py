"""Edit a proposed stack transfer. Never infer a different item or destination."""

import re

import actions
import dialogue
import portions
import reserve
import sacks

COUNTED = actions.RESERVES | actions.PORTIONS | {"drop_some"}
VERBS = {"stash": "存", "retrieve": "取", "drop": "放下"}
MOVE = {
    "stash": r"放进B|放到B|放入B|存入B?|放进去|装进去|塞进去|收进去|存进去|放进|装进B?|装入B?|存进B?|塞进B?|放回B|装袋|入袋|收进B|装|存|塞|收|放",
    "retrieve": r"(?:拿|取|掏|摸)(?:出(?:来)?|回来?|走|到S|回S)?|往外(?:取|拿|掏)",
    "drop": r"(?:放|丢|扔|搁)(?:到|在)?G|放下|丢下|扔下|扔掉|丢掉|丢|扔|搁下",
}
# Qualifiers must match a complete clause. An unrecognised word cannot be
# removed from a sentence merely because it contains a number and a verb.
INTRO = re.compile(
    r"^(?:(?:哎|啊|呃|哎呀)?(?:稍等一下|等等|等下|等一下|等会儿?|更正一下|更正|不对|搞反了?|我改主意了|"
    r"我?说反了?|我?说错了?|我?刚才说错了?|重来|改一下|改下|口误了?|数量改一下),?|算了,(?=改|还是|换)){0,2}"
)
PREFIX = re.compile(
    r"^(?:改为|改成|换成|改到|调成|改|换为|应该是|我要的是|我说的是|我是说|我的意思是|其实是|是|还是|"
    r"这次|这回|现在|那就|就|给我|帮我|请|我想|我要|只要|我|只|把|将|先|一共|总共|总计|直接|只需|"
    r"数量|数目|份数|总数|最后|麻烦你?|,){0,10}"
)
TAIL = re.compile(
    r"(?:就够了?|才对|就好|就行了?|就可以了?|就成|就够|为止|好了|够了|即可|而已|吧|哈|啊|呀|哦|"
    r",?(?:其他|其余|剩下|别的)的?(?:都)?(?:照旧|不变)){0,3}$"
)
REMAINDER = re.compile(r",?(其余的?|剩下的?|多的|多出来的?|余下的?|别的|其他的?|剩的)")
QUANTITY = re.compile(rf"({dialogue.COUNT})(?:{dialogue.UNIT})?|(俩|仨)")
DELTA = re.compile(r"再|[多少](?!的|出|余)|增[加多]|减[少去]|[加减]上?")
CHANGE = re.compile(
    r"(?:比(?:原来|之前|刚才|刚刚|现在|刚才说的|上次|原先|刚才的|原来那样))?(?:再)?([多少])"
)
LOCATION = re.compile(
    r"麻袋外面?|口袋里?|身上|背包里?|手里|手上|手头|兜里|随身|外面|外头"
)
KEEP = r"保留|留下来|留下|留着|留出|留|只剩下?|还要剩|要剩|剩下?|只带|带着"
REPLACE = r"(?:的?(?:数量|数目|份数|总数|量))?(?:改成|改为|改到|换成|换为|调成|调整为|是|为|到|只要|就要)?"


def amounts(intent):
    total = intent["expected"]["count"]
    n = intent["count"]
    moved = total - n if intent["op"] in actions.RESERVES else n
    return moved, total - moved


def _locations(s):
    s = LOCATION.sub("S", s)
    s = portions._BAG.sub("B", s)
    s = re.sub("里头|里面|袋内|袋里|袋中", "B", s)
    return re.sub("地面上?|地上|脚边|脚下|原地", "G", s)


def _verb(s, direction):
    """Bind both compact and split verbs such as 拿两份出来 to the prior transfer."""
    if direction == "stash":
        s = re.sub(r"(?:往|向)B(?=.{0,6}(?:放|塞|收|装|存))", "", s)
        s = re.sub(r"(?<=Q)(?:进B|到B|放入B|进去|入B|装袋|放进B)$", "", s)
        s = re.sub(r"(?<=Q)(?:放|存|塞|装)进去$", "M", s)
    elif direction == "retrieve":
        s = re.sub(r"从B(?:往外)?|往外", "", s)
        s = re.sub(r"(?<=Q)(?:出来|回来|到S|回S|到S来)$", "", s)
    else:
        s = re.sub(r"往G(?=.{0,6}(?:扔|丢|放|搁))", "", s)
        s = re.sub(r"(?<=Q)(?:在|到)?G$", "", s)
    return re.sub(MOVE[direction], "M", s)


def _subject(s, direction):
    """Remove only locations that belong to the side where items are kept."""
    source = "B" if direction == "retrieve" else "S"
    return re.sub(rf"(?:在|给|放在|到)?{source}(?:的|里|面)?", "", s)


def _delta(s):
    m = CHANGE.fullmatch(s)
    if m:
        return 1 if m[1] == "多" else -1
    if s in ("加", "增加", "再加", "加上"):
        return 1
    if s in ("减", "减少", "再减", "减去"):
        return -1
    return 0


def _role(s, direction):
    """Return which displayed number is edited, plus the sign of any explicit delta."""
    # A continuation after '其余' must describe the same movement.
    rest = REMAINDER.split(s, maxsplit=1)
    if len(rest) > 1:
        s, _, tail = rest
        tail = re.sub(
            r"^(?:照样|照旧|都|全部|全|才|再|给我|就|还是|统统|直接){0,5}", "", tail
        )
        if _verb(tail, direction) != "M":
            return None
    s = PREFIX.sub("", TAIL.sub("", s))
    if direction == "retrieve":
        s = re.sub(r"^(?:取|拿|掏)到(?=B(?:还|只)?剩)", "", s)
    keep = _subject(s, direction)
    keep = PREFIX.sub("", keep)
    keep = re.sub(r"^(?:最后|还|就|要|只|给我|我|再给我|在|先){0,4}", "", keep)
    keep = re.sub(rf"(?:{KEEP})", "K", keep)
    if "K" in keep:
        kind, shape = "keep", keep
    elif len(rest) == 1:
        kind, shape = "move", _verb(s, direction)
        if direction == "retrieve":
            shape = re.sub(r"^B(?=.{0,6}M)", "", shape)
        shape = PREFIX.sub("", shape).replace("M", "K")
    else:
        return None
    if shape.count("K") != 1:
        return None
    if re.fullmatch(
        rf"(?:只|就|总共|一共|先)?K{REPLACE}(?:就|只|上|出|下)?Q|Q(?:是|要|给我)?K的?",
        shape,
    ):
        return kind, 0
    m = re.fullmatch(r"(.+?)KQ|K(?:的?(?:数量|数目|份数|量))?(.+?)Q", shape)
    if m and (step := _delta(m[1] or m[2])):
        return kind, step
    return None


def _checked(prior, kind, n):
    item = prior["expected"]
    direction = prior["op"].split("_")[0]
    if direction != "retrieve" and (item["slot"] or "unpaid" in item["raw"]):
        return None
    if direction != "drop" and not prior.get("bag"):
        return None
    op = direction + ("_keep" if kind == "keep" else "_some")
    if not 1 <= n <= min(item["count"], 20):
        return None
    if n == prior["count"] and op == prior["op"]:
        return None
    plan = dict(prior, op=op, count=n, bound=True, followup=True)
    if kind == "keep" and not reserve.movement(plan):
        return None
    return plan


def parse(text, prior):
    """Return (candidate, is_relative). A bare number retains its previous meaning."""
    if (
        prior["op"] not in COUNTED
        or not prior.get("expected")
        or not prior.get("target")
    ):
        return None, False
    s = reserve._clean(text)
    if not s or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return None, False
    if (
        re.search(r"(?:袋子|袋里)", s)
        and "麻袋" not in s
        and prior["op"].startswith("drop")
    ):
        return None, False
    s = INTRO.sub("", s)
    s = _locations(s)
    found = list(portions._NOUN.finditer(s))
    if len(found) > 2 or any(m[0] != prior["target"] for m in found):
        return None, False
    s = portions._NOUN.sub("", s)
    quant = list(QUANTITY.finditer(s))
    if len(quant) != 1:
        return None, False
    m = quant[0]
    n = portions.quantity(m)
    s = TAIL.sub("", s[: m.start()] + "Q" + s[m.end() :])
    s = PREFIX.sub("", s)
    if s == "Q":
        kind = "keep" if prior["op"] in actions.RESERVES else "move"
        return _checked(prior, kind, n), False
    role = _role(s, prior["op"].split("_")[0])
    if not role:
        return None, False
    kind, sign = role
    if sign:
        moved, kept = amounts(prior)
        n = (kept if kind == "keep" else moved) + sign * n
    plan = _checked(prior, kind, n)
    if plan and "麻袋" not in text and re.search("袋子|袋里", text):
        plan["generic_bag"] = True
    return plan, bool(sign)


def summary(intent):
    moved, kept = amounts(intent)
    direction = intent["op"].split("_")[0]
    place = "袋内" if direction == "retrieve" else "身上"
    return f"{intent['expected']['name']} · {place}共 {moved + kept} · 留 {kept} · {VERBS[direction]} {moved}"


def panel(intent):
    moved, kept = amounts(intent)
    direction = intent["op"].split("_")[0]
    options = []
    if kept > 1 and moved < 20:
        options.append("多" + VERBS[direction] + "一份")
    if moved > 1 and kept < 20:
        options.append("多留一份")
    return dict(
        kind="edit",
        keep=intent["op"] in actions.RESERVES,
        transfer=True,
        summary="待确认 · " + summary(intent),
        examples=options,
    )


def handle(game, text, prior):
    """None delegates older absolute phrasings to the previous interpreter."""
    taking = prior["op"].startswith("retrieve")
    if taking and not sacks._menu(game.frame, "Take out what?"):
        return "取出菜单有变化，请重新选择。"
    if not taking and game.frame.mode != "play":
        return "画面有变化，请重新选择。"
    plan, relative = game.clock.measure("parse_ms", parse, text, prior)
    if not plan and not (relative or DELTA.search(text)):
        return None
    if (
        plan
        and plan.get("generic_bag")
        and not sacks.only_bag(game.items, plan.get("bag"))
    ):
        plan = None
    source = "改口"
    if plan and not relative and game.edit_filter:
        kind = "keep" if plan["op"] in actions.RESERVES else "move"
        try:
            result, probability = game.clock.measure(
                "model_ms", game.edit_filter, text, actions.normalize(prior)
            )
            if result != kind or probability < game.edit_filter.threshold:
                plan = None
            else:
                source = "模型"
        except Exception as error:
            game.intent = dict(op="unsafe", error=type(error).__name__)
            if taking:
                game.press("\x1b")
            return "无法核实改口，已取消原提议。"
    if not plan:
        game.intent = dict(op="unsafe", followup=True)
        if taking:
            game.press("\x1b")
        return "无法核实新数量，已取消原提议。没有移动物品。"
    game.intent, game.source = plan, source
    game.ask("confirm", plan)
    return f"改为「{summary(plan)}」。请重新确认，尚未移动物品。"
