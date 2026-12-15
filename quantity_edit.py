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
    "stash": r"(?:放|装|塞|收|存|搁)(?:进|到|入|回|在)?B|(?:放|装|塞|收|存)(?:进去|起来)|进B|(?:装|收|存|放|入)袋|装|存|塞|收|放|搁",
    "retrieve": r"(?:拿|取|掏|摸)(?:出(?:来)?|回S|回来?|走|到S)?|往外(?:取|拿|掏)",
    "drop": r"(?:放|丢|扔|搁|落)(?:到|在)?G|放下|丢下|扔下|扔掉|丢掉|丢|扔|搁下",
}
# Qualifiers must match a complete clause. An unrecognised word cannot be
# removed from a sentence merely because it contains a number and a verb.
INTRO = re.compile(
    r"^(?:(?:哎|啊|呃|哎呀|嗯|诶),?|算了,(?=改|还是|换)|"
    r"(?:(?:我|先)?(?:刚才|刚刚|刚)?(?:稍等一下|等等|等下|等一下|等会儿?|更正一下|更正下?|不对|搞反了?|"
    r"改主意了|说反了?|说岔了?|说错了?|点错了?|没说对|改口|重来|重算一下|重新来|重新说|想了想|想了下|想好了|这样吧|纠正一下|纠正下|"
    r"数量改一下|换个数|换一下|改一下|改下|口误了?)),?|(?:刚才|先前)说的那?数不对,){0,3}"
)
PREFIX = re.compile(
    r"^(?:改为|改成|换成|改到|调成|改|换为|应该是|我要的是|我说的是|我是说|我的意思是|其实是|是|还是|"
    r"这次|这回|现在|那就|那|就|给自己|给我|帮我|替我|请|我想|我要|只要|只想|我|只(?!带)|把|将|先|一共|总共|总计|直接|只需|"
    r"数量|数目|份数|总数|最后|麻烦你?|该是|让|决定|,){0,10}"
)
TAIL = re.compile(
    r"(?:就够了?|才对|就好|就行了?|就可以了?|就成|就够|为止|好了|够了|即可|而已|吧|哈|啊|呀|哦|"
    r"才行|,按这(?:个|数)(?:来|算)|,(?:刚才|之前)的?数?(?:说错|说反)了|"
    r",?(?:其他|其余|剩下|别的)的?(?:都)?(?:照旧|照办|不变)){0,3}$"
)
REMAINDER = re.compile(r",?(其余的?|剩下的?|多的|多出来的?|余下的?|别的|其他的?|剩的)")
QUANTITY = re.compile(rf"({dialogue.COUNT})(?:{dialogue.UNIT})?|(俩|仨)")
# Do not reinterpret "说少了，改成三份" or "太多，改成两份" as deltas.
DELTA = re.compile(
    r"再(?!想)|(?<![太点说报])(?:多(?!的|出|余|说)|少(?!说|拿点))|增[加多]|减[少去]|[加减]上?"
)
CHANGE = re.compile(
    r"(?:比我?(?:原来|之前|刚才|刚刚|现在|上次|原先)(?:说的|的|那样)?)?(?:再)?([多少])"
)
LOCATION = re.compile(
    r"麻袋外面?|口袋里?|带在身上|我?身上|背包里?|手里|手上|手头|兜里|随身|外面|外头|身边"
)
KEEP = r"保留|留下来|留下|留着|留住|留出|留|只剩下?|还要剩|要剩|剩下?|自己带|只带|带着"
REPLACE = r"的?(?:数量|数目|份数|总数|量)?(?:一共|总共|总计)?(?:改成|改为|改到|换成|换为|调成|调整为|是|为|到|只要|就要|要|该是|应该是)?"


def amounts(intent):
    total = intent["expected"]["count"]
    n = intent["count"]
    moved = total - n if intent["op"] in actions.RESERVES else n
    return moved, total - moved


def report_only(text):
    """A player can describe their remaining stock while a question is open."""
    s = portions.compact(text)
    if not re.search(r"剩下?(?=[0-9一二两三四五六七八九十俩仨])", s):
        return False
    return not re.search(
        r"改[成为到]|换[成为]|调[成为]|该是|应该|我要|我想|得剩|要剩|"
        r"(?:取|拿|掏|丢|扔|放)到|为止|才[对够行]|就[好行够]|给我留|只留", s
    )


def _locations(s):
    s = LOCATION.sub("S", s)
    s = re.sub("麻袋底|袋底", "B", s)
    s = portions._BAG.sub("B", s)
    s = re.sub("里头|里面|袋内|袋里|袋中", "B", s)
    return re.sub("地面上?|地上|脚边|脚下|原地|就地|这里|这儿|(?<=在)这$", "G", s)


def _verb(s, direction):
    """Bind both compact and split verbs such as 拿两份出来 to the prior transfer."""
    s = re.sub(r"([多少])(往[BG])", r"\2\1", s)
    if direction == "stash":
        s = re.sub(
            r"^(再?)(?:(?:往|向)?B的?|往里)(?=.{0,6}(?:放|塞|收|装|存|搁))", r"\1", s
        )
        s = re.sub(r"(?<=Q)(?:进B|到B|放入B|进去|入B|装袋|放进B)$", "", s)
        s = re.sub(r"(?<=Q)(?:放|存|塞|装)进去$", "M", s)
    elif direction == "retrieve":
        s = re.sub(r"从B(?:往外)?|往外|^B的", "", s)
        s = re.sub(r"(?<=Q)(?:出来|回来|到S|回S|到S来)$", "", s)
    else:
        located = "G" in s
        s = re.sub(r"^(再?)(?:往|在)?G(?=.{0,6}(?:扔|丢|放|搁))", r"\1", s)
        s = re.sub(r"放(?=Q(?:在|到)G$)", "放下", s)
        if located:
            s = re.sub(r"^放好$", "放下", s)
            s = re.sub(r"^(再?[多少]?)(放|搁)(?=Q|的)", r"\1\2下", s)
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
    # Resolve one explicit reference to the current proposal. Never drop a
    # verb naming another destination from an apparent introductory clause.
    if prior := re.fullmatch(
        r"(?:刚才|之前|原来)(?:说)?要(.+?)的,?((?:再)?[多少].+)", s
    ):
        if _verb(prior[1], direction) == "M":
            s = prior[2]
    if tail := re.fullmatch(r"(.+Q)再(.+?)(?:剩下的?|其余的?)", s):
        if _verb(tail[2], direction) == "M":
            s = tail[1] + ",其余" + tail[2]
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
    if "," in s:
        before, after = s.split(",", 1)
        subject = _verb(before, direction)
        if re.fullmatch(
            r"M(?:的?数量重新算|以前|之前|以后|之后|的时候|的)|照样M", subject
        ):
            s = PREFIX.sub("", after)
        elif re.fullmatch("按这(?:个|数)M", _verb(after, direction)):
            s = before
    if match := re.fullmatch(r"(.+?)的?数量按(.+?)来算", s):
        if _verb(match[1], direction) == "M":
            s = match[2]
    if direction != "retrieve":
        s = re.sub("(?<=Q)(?:S?带着?|走)$", "", s)
    if direction == "retrieve":
        s = re.sub(r"^(?:取|拿|掏)到(?=B(?:还|只)?剩)", "", s)
        s = re.sub(r"^(?:取|拿|掏)完B得有", "B留", s)
        s = re.sub(r"^B的?(?=.+?留)", "B", s)
    keep = _subject(s, direction)
    keep = re.sub(r"(?<=Q)(?:是指|是要|是|就|我要|要)?留的?$", "留", keep)
    keep = PREFIX.sub("", keep)
    keep = re.sub(
        r"^(?:最后|应该|还|就|要|得|只(?!带)|给我|我|自己(?!带)|再给我(?=[多少])|在|先){0,4}",
        "",
        keep,
    )
    keep = re.sub(rf"(?:{KEEP})", "K", keep)
    if "K" in keep:
        kind, shape = "keep", keep
    elif len(rest) == 1:
        kind, shape = "move", _verb(s, direction)
        shape = re.sub(r"^M的(?=[多少]M)", "", shape)
        if direction == "retrieve":
            shape = re.sub(r"^B(?=.{0,6}M)", "", shape)
        shape = PREFIX.sub("", shape).replace("M", "K")
    else:
        return None
    if shape.count("K") != 1:
        return None
    if re.fullmatch(
        rf"(?:只|就|总共|一共|先)?K{REPLACE}(?:就|只|上|出|下)?Q|Q(?:是要|都要|是|要|给我|就)?K的?",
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
    if found:
        s = re.sub(
            r"^(?:B的?)?这批" + re.escape(prior["target"]) + ",",
            "B" if s.startswith("B") else "",
            s,
        )
        s = re.sub(r"^" + re.escape(prior["target"]) + "嘛,", "", s)
        s = re.sub(r"^就刚(?:才)?说的那些" + re.escape(prior["target"]) + ",", "", s)
    s = portions._NOUN.sub("", s).replace("一共", "总共")
    quant = list(QUANTITY.finditer(s))
    if len(quant) != 1:
        return None, False
    m = quant[0]
    n = portions.quantity(m)
    s = TAIL.sub("", s[: m.start()] + "Q" + s[m.end() :])
    if re.match(r"^我?(?:刚才|刚刚)?说的Q(?:是|指)", s):
        if prior["count"] != n:
            return None, False
        s = s[s.index("Q") :]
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
    if game.paired_edits:
        import paired_edit

        if answer := paired_edit.handle(game, text, prior):
            return answer
    if taking and re.search(r"(?:自己带|只带|带着|随身带)", portions.compact(text)):
        game.intent = dict(op="unsafe", followup=True)
        game.press("\x1b")
        return "已取消取出。请说明要从袋里取几份，或要在袋里留几份。"
    if report_only(text):
        game.intent = dict(op="unsafe", followup=True)
        if taking:
            game.press("\x1b")
        return "已取消原提议。要更改数量，请说「改成留一份」。没有移动物品。"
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
    filtered = bool(plan and not relative and game.edit_filter)
    if filtered:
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
            game.intent = dict(op="unsafe", error=type(error).__name__, edit_filter_used=True)
            if taking:
                game.press("\x1b")
            return "无法核实改口，已取消原提议。"
    if not plan:
        game.intent = dict(op="unsafe", followup=True, edit_filter_used=filtered)
        if taking:
            game.press("\x1b")
        return "无法核实新数量，已取消原提议。没有移动物品。"
    if filtered:
        plan["edit_filter_used"] = True
    else:
        plan.pop("edit_filter_used", None)
    game.intent, game.source = plan, source
    game.ask("confirm", plan)
    return f"改为「{summary(plan)}」。请重新确认，尚未移动物品。"
