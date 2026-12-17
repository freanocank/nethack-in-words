"""Plan a destination total from scratch, without authorizing a move."""

import re

import ground_pickup
import inventory
import paired_edit
import portions
import sacks
import stock_count
import stock_goal
import transfer_preview

HINT = "请说清要移动几份，或指定最终总数。例如「放下两份口粮」或「脚下的口粮补到两份」。往背包补时请说明从麻袋取。"
PLACES = {"stash": "S", "retrieve": "P", "drop": "F"}
SOURCE = re.compile(r"(?:从|用|拿|把|将)(?:我|我的)?(?P<place>[PSF])(?:的)?")
SIGNAL = re.compile(
    r"补到|补足|补够|补成|补进|添到|凑(?:到|够|齐|足)|合计|加起来|合起来|总数|最后|正好|刚好|为止|算上|也算|拿到(?:背包里?|身上|手里)有"
)
VERBS = {
    "stash": r"存到|存进|存|装进|装|放进|补进",
    "retrieve": r"往外拿|取出|取|拿出|拿到|拿",
    "drop": r"放下|放到|放|扔下|扔|丢下|丢",
}
WORDS = re.compile(
    "|".join(
        sorted(
            set(
                stock_goal.WORDS
                + "D R V 从 用 往 拿 些 点 到 添到 补成 原本 刚好 进去 就行了".split()
            ),
            key=len,
            reverse=True,
        )
    )
)
DIRECT = re.compile(
    r"(?:(?:R|把)?D的?I(?:补到|凑到|凑够|补足)Q|D(?:补到|凑到|凑够|补足)QI|R把D的?I补到Q)(?:就行了?|就好|吧)?"
)


def parse(text):
    s = portions.compact(text)
    if not stock_goal.PLACE.search(s) or not portions._AMOUNT.search(s):
        return
    if not SIGNAL.search(s) and not (
        re.search("一共|总共", s)
        and re.search("有|就行|就好|要|够了|取点|放些|存点|拿些", s)
    ):
        return
    if (
        len(text) > 72
        or not text.isprintable()
        or portions._NUM_GAP.search(text)
        or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s)
    ):
        return False
    items = portions._NOUN.findall(stock_goal.PLACE.sub("", s))
    qty = list(portions._AMOUNT.finditer(s))
    if (
        len(items) != 1
        or items[0] not in paired_edit.UNIT
        or len(qty) != 1
        or qty[0][0][-1] not in paired_edit.UNIT[items[0]]
    ):
        return False
    item = items[0]
    goal = portions.quantity(qty[0])
    shape = portions._AMOUNT.sub("Q", s).replace(item, "I")
    shape = shape.replace("随身麻袋", "麻袋")
    shape = stock_goal.PLACE.sub(lambda m: PLACES[m.lastgroup], shape)
    places = re.findall("[SPF]", shape)
    source = "P"
    if len(places) == 2:
        # Require a named origin. A location qualifying a bag must not become a source.
        matches = [
            m
            for m in SOURCE.finditer(shape)
            if not m[0].startswith(("把", "将"))
            or shape[m.end() :].startswith("I")
            and not re.search("[从用拿][PSF]", shape)
        ]
        if len(matches) != 1:
            return False
        m = matches[0]
        source = m["place"]
        if source == "F":
            return False
        shape = shape[: m.start()] + "R" + shape[m.end() :]
    elif len(places) != 1:
        return False
    dest = re.search("[SPF]", shape)[0]
    pair = source + dest
    action = next((a for a, k in transfer_preview.ENDS.items() if k == pair), None)
    if not action:
        return False
    shape = shape.replace(dest, "D")
    if re.search("从D|拿D|用D|Q.*D|Q.*(?:补|凑|放|取|存|拿|扔|丢)", shape):
        return False
    if source == "P" and "R" in shape:
        shape = re.sub(r"R拿(?:点|些)?I", "RI", shape)
    shape = re.sub(r"(?<=总共)存到(?=Q)", "补到", shape) if action == "stash" else shape
    shape = re.sub(VERBS[action], "V", shape)
    if WORDS.sub("", shape) or "拿" in shape or "从" in shape or "用" in shape:
        return False
    if re.search(r"V(?:些|点)?I到D,?(?:总共|一共)Q", shape):
        return False
    if re.search("VQ|Q.*V", shape) or not re.search(
        "补|凑|要|添|就行|就好|够了|为止|想|请|让|帮我|给我|得", shape
    ):
        return False
    if re.search("原有|原本|原先|现在|已有|已经|本来|原来", shape) and not re.search(
        "算上|也算|加上", shape
    ):
        return False
    if "加上" in shape and not re.search(
        "加上(?:原有|原本|原先|现在|已有|已经|本来|原来)", shape
    ):
        return False
    return dict(
        op="inspect",
        target=item,
        goal_action=action,
        goal_count=goal,
        generic_bag="袋" in s and "麻袋" not in s,
    ), bool(DIRECT.fullmatch(shape))


def recognize(g, text, clock):
    parsed = clock.measure("parse_ms", parse, text)
    if parsed is None:
        return
    if parsed:
        plan, direct = parsed
        if direct:
            return plan
        if g.request_filter:
            try:
                guess, p = clock.measure(
                    "model_ms", g.request_filter, stock_goal.mask(text)
                )
                if guess == "total" and g.request_filter.threshold <= p <= 1:
                    return dict(plan, request_model=True)
            except Exception:
                pass
    return dict(
        op="unsafe",
        stock_error=HINT,
        goal_error=True,
        request_model=bool(clock.ms["model_ms"]),
    )


def title(plan):
    if plan.get("goal_action"):
        location = stock_count.LABELS[transfer_preview.ENDS[plan["goal_action"]][1]]
        return f"{location} · {plan['target']}补到 {plan['goal_count']}"


def offer(g, plan, apply_key, matches):
    action = plan["goal_action"]
    target = plan["target"]
    first = g.frame
    if (
        g.native_menu
        or not first.stats.get("turn")
        or not ground_pickup._can_look(g)
        or not g.refresh()
        or not ground_pickup._same(first, g.frame)
    ):
        return "无法核实当前背包或画面。没有移动物品。"
    prior = dict(op=action + "_some", target=target, count=None)
    if action != "drop":
        bags = inventory.candidates(g.items, "apply", "麻袋")
        if (
            len(bags) != 1
            or not sacks._ordinary(bags[0])
            or (plan["generic_bag"] and not sacks.only_bag(g.items, bags[0]))
        ):
            return "需要能唯一确认的随身普通麻袋。没有移动物品。"
        prior.update(bag=bags[0].copy(), generic_bag=plan["generic_bag"])
    items = g.items
    if action == "retrieve":
        items = sacks.read_carried(g, apply_key, matches, keep_open=True)
        if first.stats != g.frame.stats:
            return stock_goal.cancel(g, prior, "取出菜单有变化。")
    candidates = inventory.candidates(items or [], "inspect", target)
    if (
        len(candidates) != 1
        or candidates[0]["slot"]
        or "unpaid" in candidates[0]["raw"]
    ):
        return stock_goal.cancel(g, prior, "来源没有唯一可用的一组食物。")
    prior["expected"] = candidates[0].copy()
    view = transfer_preview.observe(g, prior, apply_key, matches)
    result = stock_goal.offer(g, prior, view, plan["goal_count"], g.source)
    g.intent.pop("total_model", None)
    g.intent["standalone_goal"] = True
    g.intent["request_model"] = plan.get("request_model", False)
    return result
