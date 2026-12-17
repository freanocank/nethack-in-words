"""Single-stack transfers for a visible, ordinary carried sack in vanilla NetHack 5."""

import re

import actions
import inventory

COUNTED = actions.PORTIONS
OPS = {"stash", "retrieve"} | COUNTED
_SACK = r"(?:(?:我)?(?:带着|背着|带在身上|身上|随身携带|随身|背包里|包里)的?)?(?:[这那][个只])?麻袋"
_INSIDE = r"(?:里(?:面|头)?|中)"
_VIEW = re.compile(
    rf"(?:只)?(?:看|看看|看下|查看|瞧瞧|检查|列出|翻翻|查查|数数)?(?:一下)?{_SACK}{_INSIDE}"
    r"(?:(?:都|还|现在)?(?:有|剩下?|装着|放着|装了|放了)(?:些)?(?:什么|啥|哪些)(?:东西|物品)?"
    r"|的(?:东西|物品|内容|清单))?(?:[，,]?(?:先)?(?:不|别|不要)(?:取出|拿出|拿|取)(?:东西|物品)?)?"
)

# A stack expression can go on either side of the noun. Keep it outside
# the capture, so the target remains a contiguous visible-name phrase.
_STACK = r"(?:(?:[这那]?(?:一?整|整一)|[这那]一?)[组摞叠堆]的?)?"
_OBJECT = rf"{_STACK}([\u3400-\u9fff]{{1,18}}?){_STACK}"
_DEMONSTRATIVE = re.compile(r"^[这那][件本把张枚条根瓶卷块颗个双只份支些]")
_CARRIED = r"(?:(?:我)?(?:身上|背包里|包里|随身携带)的?|我的)?"
_TOGETHER = r"(?:统统|全都|全部|全|都)?(?:给我)?(?:直接|先)?"
_PUT = r"(?:放|装|收|塞|存)(?:进|入|到|回|在)"
_TAKE = r"(?:(?:拿|取)(?:出来|回来|出|回)|掏出来?)"
_BAG = rf"{_SACK}{_INSIDE}"
_TRANSFERS = (
    (
        "stash",
        re.compile(rf"(?:把|将)?{_CARRIED}{_OBJECT}{_TOGETHER}(?:{_PUT}{_SACK}{_INSIDE}?|[放塞装]{_BAG})"),
    ),
    ("stash", re.compile(rf"(?:往|向){_BAG}(?:放入?|装入?|塞进?|存入?){_OBJECT}")),
    ("retrieve", re.compile(rf"(?:从|在){_SACK}{_INSIDE}?{_TAKE}{_OBJECT}")),
    ("retrieve", re.compile(rf"(?:从|在){_BAG}(?:把|将)?{_OBJECT}{_TOGETHER}{_TAKE}")),
    ("retrieve", re.compile(rf"(?:从|在){_BAG}(?:拿|取){_OBJECT}出来")),
    ("retrieve", re.compile(rf"(?:把|将)?{_BAG}的{_OBJECT}{_TOGETHER}{_TAKE}")),
    ("retrieve", re.compile(rf"{_TAKE}{_BAG}的{_OBJECT}")),
    ("retrieve", re.compile(rf"(?:把|将)?{_OBJECT}从{_BAG}{_TOGETHER}{_TAKE}")),
)
_UNSAFE_TARGET = re.compile(
    r"它|某个|随便|任意|选个|刚才|刚刚|之前|上次|只有|才|除非|部分|些|少量|剩下|余下|其余|剩余|剩的|余的|"
    r"不|别|勿|禁止|取消|如果|要是|假[如设]|的话|可能|也许|万一|(?<!万)能|可否|可以|想|先|再|后|接着|"
    r"并|同时|顺便|或|和|吗|么|怎|哪|是否|该|所有|全部|[零一二三四五六七八九十百两几半这那]|"
    r"摘|卸|脱|穿|戴|捡|拾|丢|扔|喝|读|吃(?!剩)|使用|拿|取|放|塞|卖|买|打开|关上|摸|交给|换|"
    r"掉|起来|作罢|反悔|算了|等等|随意|点|留|除了|其他|其它|麻袋|把|将|给我|组|摞|堆|叠|都|了|没"
)


def parse(compact):
    """Keep a carried sack distinct from the inventory or a floor container."""
    if "麻袋" not in compact:
        return None
    if re.fullmatch(rf"(?:打开{_SACK}|把{_SACK}打开)(?:的?菜单)?(?:[，,]?(?:让)?我自己选)?", compact):
        return {"op": "apply", "target": "麻袋"}
    # The sack itself can be the object of a drop. A transfer needs a destination.
    if re.fullmatch(rf"(?:放下{_SACK}|(?:把|将)?{_SACK}放(?:下|到地上|在地上|地上))", compact):
        return {"op": "drop", "target": "麻袋"}
    if _VIEW.fullmatch(compact):
        return {"op": "sack_contents"}
    # These endings describe the transfer without requesting a second action.
    take_text = re.sub(r"(?:备用|[，,](?:别的|其他的)留在里面)$", "", compact)
    for op, pattern in _TRANSFERS:
        if match := pattern.fullmatch(take_text if op == "retrieve" else compact):
            target = _DEMONSTRATIVE.sub("", match[1])
            if (
                not target
                or _UNSAFE_TARGET.search(target)
                or re.fullmatch(
                    r"(?:(?:我|身上|背包里|包里|左手|右手)的?)+|东西|物品|整|全|的|来|出来|去|回去", target
                )
            ):
                return {"op": "unsafe"}
            return {"op": op, "target": target}
    if re.search(rf"{_TAKE}|{_PUT}|(?:往|从|向|放|塞|装).*麻袋|麻袋.*(?:取|拿|摸|掏)", compact):
        return {"op": "unsafe"}
    return None


def _ordinary(item):
    # Do not guess the type of unidentified bags, oilskin sacks or named objects.
    return item["category"] == "tool" and bool(
        re.fullmatch(
            r"an? (?:empty )?(?:(?:blessed|uncursed|cursed) )?sack(?: containing \d+ items?)?", item["raw"]
        )
    )


def only_bag(items, bag):
    """A generic 袋子 must not pick between several differently named bags."""
    return [i for i in items if re.search(r"\b(?:bags?|sacks?)\b", i["raw"])] == [bag]


def _menu(frame, prompt):
    return frame.mode == "menu" and frame.prompt.endswith("(end)") and frame.message == prompt


def _choices(frame):
    """Only use the menu column. A short NetHack menu can overlay a dungeon map."""
    left = frame.at(frame.y).rfind("(end)")
    return [row[left:].strip() for row in frame.rows[1 : frame.y]]


def _select(game, choice, prompt, *, partial=None):
    """Require one explicit toggle on the same page before committing it."""
    if not _menu(game.frame, prompt):
        return False
    before = _choices(game.frame)
    if before.count(choice) != 1 or any(re.match(r"^. [+#*] ", row) for row in before):
        return False
    # The tty marks an explicitly split stack with '#'. A '+' here would
    # commit the entire stack, even if the count prefix was ignored.
    prefix, mark = ("", " + ") if partial is None else (str(partial), " # ")
    after = game.press(prefix + choice[0])
    before[before.index(choice)] = choice.replace(" - ", mark, 1)
    if not _menu(after, prompt) or _choices(after) != before:
        return False
    game.press("\r")
    return True


def _contents(game, *, putting=False):
    game.press("i" if putting else "o")
    verb = "Put in" if putting else "Take out"
    types = verb + " what type of objects?"
    # All types only widens the list. Never choose auto-select (capital A).
    if _menu(game.frame, types) and not _select(game, "a - All types", types):
        return None
    return _items(game.frame, verb + " what?")


def _items(frame, prompt):
    if not _menu(frame, prompt):
        return None
    rows = _choices(frame)
    if any(not (row in inventory.HEADERS or re.fullmatch(r"[a-zA-Z$] - .+", row)) for row in rows if row):
        return None
    entries = [r for r in rows if r and r not in inventory.HEADERS]
    items = inventory.parse_inventory("\n".join(rows))
    if len({i["letter"] for i in items}) != len(entries):
        return None
    if [f"{i['letter']} - {i['raw']}" for i in items] != entries:
        return None
    return items


def read_carried(game, apply_key, question_matches, *, keep_open=False):
    """Read a known sack. Never toggle a row of its take-out menu."""
    bags = inventory.candidates(game.items, "apply", "麻袋")
    if len(bags) != 1 or not _ordinary(bags[0]):
        return None
    bag = bags[0]
    if "empty " in bag["raw"]:
        return []
    if not question_matches("apply", game.press(apply_key)):
        return None
    frame = game.press(bag["letter"])
    if not _menu(frame, "Do what with your sack?") or "o - take something out" not in _choices(frame):
        return None
    items = _contents(game)
    if keep_open and items:
        return items
    if _menu(game.frame, "Take out what?"):
        game.press("\x1b")
    return items or None


def _description(item):
    return f"{item['name']} × {item['count']}"


def _amount(items, item):
    return sum(i["count"] for i in items if i["name"] == item["name"] and i["category"] == item["category"])


def _finish(game, item, change):
    game.native = game.frame.message
    if getattr(game, "recount", False) and game.frame.mode == "more":
        game.transfer_receipt = (game.frame.fingerprint, item, change, None)
        return game.hint()
    previous = _amount(game.items, item)
    if not game.refresh():
        return game.hint()
    if _amount(game.items, item) - previous != change * item["count"]:
        return "没有核实物品数量的变化，请查看游戏消息。"
    if getattr(game, "recount", False):
        import stock_count

        stock_count.transferred(game, item["raw"])
    return ("已放进麻袋" if change < 0 else "已从麻袋取出") + " " + _description(item) + "。"


def _propose(game, intent, item, bag, *, putting):
    if intent["op"] in actions.RESERVES:
        import reserve

        return reserve.offer(game, intent, item, bag)
    count = intent.get("count")
    what = f"整组「{_description(item)}」"
    if count is not None:
        if count > item["count"]:
            if not putting:
                game.press("\x1b")
            return f"只有「{_description(item)}」，不足 {count}。没有移动物品。"
        what = f"「{item['name']} × {count}」（共有 {item['count']}）"
    intent.update(expected=item.copy(), bag=bag.copy())
    game.ask("confirm", intent)
    return f"要把{what}放进麻袋吗？" if putting else f"要从麻袋取出{what}吗？"


def _counted(game, intent, items, *, putting):
    """Compare the actual transfer menu with the approved stack before toggling."""
    prompt = "Put in what?" if putting else "Take out what?"
    op = "drop" if putting else "retrieve"
    item, count, bag = intent.get("expected"), intent["count"], intent.get("bag")
    if (
        item
        and items
        and inventory.candidates(items, op, intent["target"]) == [item]
        and count <= item["count"]
        and bag
        and _ordinary(bag)
        and (not intent.get("generic_bag") or only_bag(game.items, bag))
        and inventory.candidates(game.items, "apply", "麻袋") == [bag]
    ):
        partial = count if count < item["count"] else None
        choice = f"{item['letter']} - {item['raw']}"
        if _select(game, choice, prompt, partial=partial):
            return _finish(game, dict(item, count=count), -1 if putting else 1)
    # A rejected toggle might still be highlighted. Never leave that selection
    # armed for an unrelated Enter. Do not answer an unfamiliar prompt.
    if _menu(game.frame, prompt):
        game.press("\x1b")
    return "没有核实当前菜单中的物品和数量，已停止。请查看原版画面。"


def execute(game, intent, approved, apply_key, question_matches):
    """Drive one bounded transaction. Leave unexpected screens to the player."""
    op, target = intent["op"], intent.get("target")
    if op in actions.RESERVES:
        if approved or op == "drop_keep":
            return "请重新确认保留数量。"
        op = op.removesuffix("_keep") + "_some"
    if op in OPS and not target:
        return "请指明要存取的物品。"
    count = intent.get("count")
    if op in COUNTED:
        if type(count) is not int or not 1 <= count <= 20:
            return "存取数量须为 1 至 20 的整数。没有移动物品。"
    elif "count" in intent:
        return "请重新说明要存取的数量。没有移动物品。"
    stop = "没有确认当前菜单，已停止。请查看原版画面。"
    if op == "retrieve_some" and approved:
        return _counted(game, intent, _items(game.frame, "Take out what?"), putting=False)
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
    if intent.get("stock_from") and (bag["letter"], bag["raw"]) != intent.get("stock_bag"):
        return "麻袋信息与刚才清点时不同，请重新清点。没有取出物品。"
    if intent.get("generic_bag") and not only_bag(game.items, bag):
        return "有多个可能的袋子。请明确说「麻袋」。没有移动物品。"
    if op in ("stash", "stash_some"):
        options = inventory.candidates(game.items, "drop", target)
        if len(options) != 1 or options[0] == bag or options[0]["slot"] or "unpaid" in options[0]["raw"]:
            return "没有找到唯一可放入麻袋的物品。"
        item = options[0]
        if not approved:
            return _propose(game, intent, item, bag, putting=True)
        if item != intent.get("expected") or bag != intent.get("bag") or (count and count > item["count"]):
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
    if op == "stash_some":
        if "i - put something in" not in _choices(frame):
            return stop
        return _counted(game, intent, _contents(game, putting=True), putting=True)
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
    if intent.get("stock_from") and matches[0]["raw"] != intent.get("stock_raw"):
        game.press("\x1b")
        return "麻袋内的物品与刚才清点时不同。没有取出物品。"
    return _propose(game, intent, matches[0], bag, putting=False)
