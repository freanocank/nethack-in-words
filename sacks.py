"""Single-stack transfers for a visible, ordinary carried sack in vanilla NetHack 5."""

import re

import inventory

OPS = {"stash", "retrieve"}
_SACK = r"(?:(?:我)?(?:带着|带在身上|身上|随身携带|随身|背包里|包里)的?)?(?:[这那][个只])?麻袋"
_OBJECT = r"([\u3400-\u9fff]{1,18})"


def parse(compact):
    """Keep a carried sack distinct from the inventory or a floor container."""
    if "麻袋" not in compact:
        return None
    if re.fullmatch(rf"(?:打开{_SACK}|把{_SACK}打开)(?:的?菜单)?(?:[，,]?(?:让)?我自己选)?", compact):
        return {"op": "apply", "target": "麻袋"}
    if re.fullmatch(
        rf"(?:只)?(?:看|看看|查看|瞧瞧|检查|列出)?{_SACK}(?:里面?|中)(?:(?:都)?有(?:什么|啥|哪些)(?:东西|物品)?|装了(?:什么|啥)|的东西|的物品|的内容)?(?:[，,]?(?:先)?(?:不|别|不要)(?:取出|拿|取)(?:东西|物品)?)?",
        compact,
    ):
        return {"op": "sack_contents"}
    for op, pattern in (
        ("stash", rf"(?:把|将)?{_OBJECT}(?:放进|放入|放到|装进|装入|收进|塞进|存进){_SACK}(?:里面?|中)?"),
        (
            "retrieve",
            rf"(?:从|在){_SACK}(?:里面?|中)(?:拿出|取出|取回|拿回){_OBJECT}(?:[，,]别的留在里面)?",
        ),
        ("retrieve", rf"(?:把|将)?{_SACK}(?:里面?|中)的{_OBJECT}(?:拿|取)(?:出|出来|回|回来)"),
        ("retrieve", rf"(?:把|将)?{_OBJECT}从{_SACK}(?:里面?|中)(?:拿|取)(?:出|出来|回|回来)"),
    ):
        match = re.fullmatch(pattern, compact)
        if match:
            target = re.sub(r"^整[组叠]|整[组叠]$", "", match[1])
            # A pronoun is not a visible name, even if only one stack exists.
            if not target or re.search(
                r"它|那个|这个|某个|随便|任意|选个|刚才|刚刚|之前|上次|只有|才|除非|部分|一些|一点|几份|少量|剩下",
                target,
            ):
                return {"op": "unsafe"}
            if re.fullmatch(r"(?:(?:我|身上|背包里|包里)的?)+", target) or re.search(
                r"不|别|勿|禁止|取消|如果|要是|假[如设]|的话|可能|也许|万一|(?<!万)能|可否|可以|想|先|再|后|接着|并|同时|顺便|或|和|吗|么|怎|哪|什么|所有|全部|[一二三四五六七八九十两几半这那]",
                target,
            ):
                return {"op": "unsafe"}
            return {"op": op, "target": target}
    if re.search(r"拿出|取出|拿回|取回|放进|放入|放到|装进|装入|收进|塞进|存进", compact):
        return {"op": "unsafe"}
    return None


def _ordinary(item):
    # Do not guess the type of unidentified bags, oilskin sacks or named objects.
    return item["category"] == "tool" and bool(
        re.fullmatch(
            r"an? (?:empty )?(?:(?:blessed|uncursed|cursed) )?sack(?: containing \d+ items?)?", item["raw"]
        )
    )


def _menu(frame, prompt):
    return frame.mode == "menu" and frame.prompt.endswith("(end)") and frame.message == prompt


def _choices(frame):
    """Only use the menu column. A short NetHack menu can overlay a dungeon map."""
    left = frame.at(frame.y).rfind("(end)")
    return [row[left:].strip() for row in frame.rows[1 : frame.y]]


def _select(game, choice, prompt):
    """Require one explicit toggle on the same page before committing it."""
    before = _choices(game.frame)
    if before.count(choice) != 1 or any(re.match(r"^. [+#*] ", row) for row in before):
        return False
    after = game.press(choice[0])
    before[before.index(choice)] = choice.replace(" - ", " + ", 1)
    if not _menu(after, prompt) or _choices(after) != before:
        return False
    game.press("\r")
    return True


def _contents(game):
    game.press("o")
    types = "Take out what type of objects?"
    # All types only widens the list. Never choose auto-select (capital A).
    if _menu(game.frame, types) and not _select(game, "a - All types", types):
        return None
    if not _menu(game.frame, "Take out what?"):
        return None
    rows = _choices(game.frame)
    if any(not (row in inventory.HEADERS or re.fullmatch(r"[a-zA-Z$] - .+", row)) for row in rows if row):
        return None
    entries = [r for r in rows if r and r not in inventory.HEADERS]
    items = inventory.parse_inventory("\n".join(rows))
    if len({i["letter"] for i in items}) != len(entries):
        return None
    if [f"{i['letter']} - {i['raw']}" for i in items] != entries:
        return None
    return items


def _description(item):
    return f"{item['name']} × {item['count']}"


def _amount(items, item):
    return sum(i["count"] for i in items if i["name"] == item["name"] and i["category"] == item["category"])


def _finish(game, item, change):
    game.native = game.frame.message
    previous = _amount(game.items, item)
    if not game.refresh():
        return game.hint()
    if _amount(game.items, item) - previous != change * item["count"]:
        return "没有核实物品数量的变化，请查看游戏消息。"
    return ("已放进麻袋" if change < 0 else "已从麻袋取出") + " " + _description(item) + "。"


def execute(game, intent, approved, apply_key, question_matches):
    """Drive one bounded transaction. Leave unexpected screens to the player."""
    op, target = intent["op"], intent.get("target")
    if op in OPS and not target:
        return "请指明要存取的物品。"
    stop = "没有确认当前菜单，已停止。请查看原版画面。"
    if op == "retrieve" and approved:
        # Adventure has verified the fingerprint since we proposed this stack.
        item = intent["expected"]
        if not _menu(game.frame, "Take out what?") or not _select(
            game, f"{item['letter']} - {item['raw']}", "Take out what?"
        ):
            return stop
        return _finish(game, item, 1)

    if not game.refresh():
        return game.hint()
    bags = inventory.candidates(game.items, "apply", "麻袋")
    if len(bags) != 1 or not _ordinary(bags[0]):
        return "需要随身携带且能唯一确认的普通麻袋。没有执行。"
    bag = bags[0]
    if op == "stash":
        options = inventory.candidates(game.items, "drop", target)
        if len(options) != 1 or options[0] == bag or options[0]["slot"] or "unpaid" in options[0]["raw"]:
            return "没有找到唯一可放入麻袋的物品。"
        item = options[0]
        if not approved:
            intent.update(expected=item, bag=bag)
            game.ask("confirm", intent)
            return f"要把整组「{_description(item)}」放进麻袋吗？"
        if item != intent["expected"] or bag != intent["bag"]:
            return "物品或麻袋有变化，请重新选择。"
    elif "empty " in bag["raw"]:
        return "麻袋是空的。"

    if not question_matches("apply", game.press(apply_key)):
        return stop
    frame = game.press(bag["letter"])
    if not (
        _menu(frame, "Your sack is empty.  Do what with it?") or _menu(frame, "Do what with your sack?")
    ):
        return stop
    if op == "stash":
        if "s - stash one item into the sack" not in _choices(frame):
            return stop
        frame = game.press("s")
        if frame.mode != "item" or not frame.prompt.startswith("What do you want to stash? ["):
            return stop
        game.press(item["letter"])
        return _finish(game, item, -1)

    if "o - take something out" not in _choices(frame):
        return stop
    contents = _contents(game)
    if not contents:
        return stop
    if op == "sack_contents":
        game.press("\x1b")
        return "麻袋里有" + "、".join(_description(i) for i in contents) + "。"
    matches = inventory.candidates(contents, "retrieve", target)
    if len(matches) != 1:
        game.press("\x1b")
        return "麻袋里没有唯一匹配的物品。没有取出任何东西。"
    intent["expected"] = matches[0]
    game.ask("confirm", intent)
    return f"要从麻袋取出整组「{_description(matches[0])}」吗？"
