"""Pick one named stack through the visible NetHack 5 TTY. Never use inventory slots."""

import re
from collections import Counter
from dataclasses import dataclass

import inventory
import menu_page
import sacks

LOST = "无法核对脚下物品，已停止。"
CHOICE = "Pick up what?"
HEADER = "Things that are here:"
PLAIN = re.compile(
    r"(?:There is a (?:staircase|ladder) (?:up|down)(?: out of the dungeon)? here\.  )?You see here (.+)\."
)
PREFIX = re.compile(
    r"There is a (?:staircase|ladder) (?:up|down)(?: out of the dungeon)? here\."
)
TAGS = re.compile(
    r"^(?:(?:"
    + "|".join(map(re.escape, inventory.MODIFIERS.values()))
    + r"|[+-]\d+) )+"
)
RISK = re.compile(
    r"\b(?:unpaid|for sale|corpse|corpses|named|called|containing|price|zorkmids?|cost(?:ly)?|shopworn)\b",
    re.I,
)


@dataclass(frozen=True)
class Stack:
    raw: str
    name: str
    count: int
    noun: str
    category: str


def stack(raw):
    if (
        not re.fullmatch(r"(?:a|an|the|some|[1-9][0-9]*) \S.*", raw)
        or not raw.isprintable()
    ):
        return None
    item = inventory._item("", raw, None)
    name = item["name"]
    return Stack(
        raw, name, item["count"], TAGS.sub("", name).split("「")[0], item["category"]
    )


def resolve(rows, target, count=None):
    """Require a unique visible noun or one object of the requested category."""
    objects = [stack(row) for row in rows]
    if None in objects or not target:
        return None
    matches = [
        o
        for o in objects
        if target == o.noun
        or target == o.name.replace(" ", "")
        or (target == "灯" and o.noun.endswith("灯"))
        or (target == "钥匙" and o.noun in ("钥匙", "万能钥匙"))
        or (target == "袋子" and o.noun.endswith(("袋", "袋子")))
        or (
            target in inventory.CATEGORIES.get(o.category, ())
            and target not in ("石头", "宝石")
        )
    ]
    if len(matches) != 1:
        return None
    item = matches[0]
    if RISK.search(item.raw) or (
        count is not None
        and (type(count) is not int or not 1 <= count <= min(item.count, 20))
    ):
        return None
    return item


def list_rows(frame):
    """A corner window can have a strip of the old dungeon at its left."""
    if frame.mode != "more" or not frame.at(frame.y).rstrip().endswith("--More--"):
        return ()
    col = frame.at(frame.y).rfind("--More--")
    rows = [row[col:].strip() for row in frame.rows[: frame.y] if row[col:].strip()]
    if rows and PREFIX.fullmatch(rows[0]):
        rows.pop(0)
    if (
        len(rows) < 3
        or rows[0] != HEADER
        or any(stack(row) is None for row in rows[1:])
    ):
        return ()
    return tuple(rows[1:])


def _same(before, after):
    return (
        before.mode == after.mode == "play"
        and (before.x, before.y, before.pets) == (after.x, after.y, after.pets)
        and before.stats == after.stats
        and before.rows[1:] == after.rows[1:]
    )


def _can_look(game):
    effect = game.frame.stats.get("effects")
    return effect == "" or (
        getattr(game, "meal_review", False) and effect in ("Satiated", "Hungry", "Weak")
    )


def _read(game, *, look_only=False):
    before = game.frame
    if (
        before.mode != "play"
        or not (_can_look(game) if look_only else before.stats.get("effects") == "")
        or not before.stats.get("turn")
    ):
        return ()
    # A second identical single-stack message can block the TTY until timeout.
    if PLAIN.fullmatch(before.message) and (
        not game.refresh() or not _same(before, game.frame)
    ):
        return ()
    frame = game.press(":")
    game.native = frame.message
    if frame.mode == "play":
        single = PLAIN.fullmatch(frame.message)
        return (single[1],) if single and _same(before, frame) else ()
    rows = list_rows(frame)
    if not rows or not _same(before, game.press(" ")):
        return ()
    game.native = ""
    return rows


def valid(intent):
    return (
        isinstance(intent.get("target"), str)
        and bool(intent["target"].strip())
        and (
            (intent.get("op") == "pickup" and "count" not in intent)
            or (
                intent.get("op") == "pickup_some"
                and type(intent.get("count")) is int
                and 1 <= intent["count"] <= 20
            )
        )
    )


def offer(game, intent):
    if not valid(intent):
        return LOST
    import ground_dialogue

    arrival = intent.get("arrival_amount")
    if arrival:
        import arrival_gold

        if not arrival_gold.active(game):
            return LOST
    # Adventure.act has just checked the live frame. Reuse the most recent
    # displayed list for proposing only. confirm always reads it again.
    listing = game.ground_snapshot
    game.ground_snapshot = None
    fresh = (
        game.ground_followups
        and listing is not None
        and listing[0] == ground_dialogue.stamp(game.frame)
        and game.frame.mode == "play"
        and game.frame.stats.get("effects") == ""
        and bool(game.frame.stats.get("turn"))
    )
    if "list_index" in intent and not fresh:
        return ground_dialogue.NO_LIST
    rows = listing[1] if not arrival and fresh and game.reuse_floor else _read(game)
    if not rows:
        return LOST + game.hint()
    if arrival and len(rows) != 1:
        return "脚下有多组物品。请先看脚下，再明确指定物品。没有拾取。"
    target = intent["target"]
    item = resolve(rows, target)
    if not item:
        return f"脚下找不到唯一能核对的「{target}」。没有拾取。"
    if intent.get("stock_from") and item.raw != intent.get("stock_raw"):
        return "脚下物品与刚才清点时不同。没有拾取。"
    if intent.get("after_walk") and (
        item.noun != "金币"
        or not re.fullmatch(r"a gold piece|[1-9][0-9]* gold pieces", item.raw)
    ):
        return LOST
    if arrival:
        count = arrival_gold.resolve(arrival, item.count)
        if count is None:
            return f"脚下有 {item.count} 枚金币，请核对数量。没有拾取。"
        intent = intent.copy()
        del intent["arrival_amount"]
        if arrival[0] != "all":
            intent.update(op="pickup_some", count=count)
        game.intent = intent
    if "list_index" in intent:
        index = intent["list_index"]
        if (
            rows != listing[1]
            or type(index) is not int
            or not 1 <= index <= len(rows)
            or item.raw != rows[index - 1]
        ):
            return LOST
    return ask(game, intent, rows, item)


def ask(game, intent, rows, item):
    count = intent.get("count", item.count)
    if not resolve(rows, intent["target"], intent.get("count")):
        return f"脚下只有{item.name} × {item.count}，请核对数量。没有拾取。"
    game.ask("ground_pickup", intent)
    game.pending.update(
        rows=rows, item=item, count=count, pets=tuple(map(tuple, game.frame.pets or ()))
    )
    if "pack_goal" in intent:
        have, goal = intent["pack_before"], intent["pack_goal"]
        summary = f"背包 {have} → {goal} · 脚下 {item.count} → {item.count-count}"
        game.pending["pack_projection"] = summary
        return f"「{item.noun}」{summary}。只捡 {count}，请确定或取消。"
    mode = "整组" if "count" not in intent and count > 1 else f"地上有 {item.count}"
    if intent.get("after_walk"):
        return f"脚下有 {item.count} 枚金币，准备拿 {count} 枚，留下 {item.count - count} 枚。点「确认拾取」或「取消」。"
    if game.ground_followups:
        if item.count == 1:
            return f"只拿{item.name} × 1。点「确定」拾取，或「取消」。"
        return f"只拿{item.name} × {count}，地上留 {item.count - count}。可以改数量，点「确定」拾取。"
    return f"只捡起{item.name} × {count}（{mode}）？请点「确定」或「取消」。"


def _select(game, rows, item, partial):
    frame = game.press(",")
    page = menu_page._read(frame)
    if (
        not page
        or not sacks._menu(frame, CHOICE)
        or any(marker != "-" for _, marker in page.objects.values())
    ):
        return False
    if Counter(raw for raw, _ in page.objects.values()) != Counter(rows):
        return False
    letter = next(k for k, (raw, _) in page.objects.items() if raw == item.raw)
    return sacks._select(game, f"{letter} - {item.raw}", CHOICE, partial=partial)


def _amount(game, item):
    if item.noun == "金币":
        return game.frame.stats.get("gold", 0)
    return sum(i["count"] for i in game.items if i["name"] == item.name)


def confirm(game, question, text):
    if text != "确定":
        game.intent = {"op": "cancel" if text in ("取消", "不") else "unsafe"}
        return "已取消，没有拾取。"
    intent = question["intent"]
    if not valid(intent):
        return LOST
    before = game.frame
    game.intent = dict(intent, confirmed=True)
    game.source = "确认"
    if (
        tuple(map(tuple, before.pets or ())) != question["pets"]
        or not game.refresh()
        or not _same(before, game.frame)
    ):
        return LOST + game.hint()
    if "pack_goal" in intent:
        from pack_topup import carried as pack_count

        have = pack_count(game, intent["target"])
        if have != intent["pack_before"] or have + intent["count"] != intent["pack_goal"]:
            return "背包数量有变化，请重新指定目标。没有拾取。"
    rows = _read(game)
    item = resolve(rows, intent["target"], intent.get("count"))
    if not item or rows != question["rows"] or item != question["item"]:
        return LOST + game.hint()
    n = intent.get("count", item.count)
    if n != question["count"]:
        return LOST
    carried = _amount(game, item)
    current = game.clock.measure("game_ms", game.tty.read)
    if current.fingerprint != game.frame.fingerprint or not _same(before, current):
        game.frame = current
        return LOST + game.hint()
    if len(rows) == 1:
        game.press((str(n) if n < item.count else "") + ",")
    elif not _select(game, rows, item, intent.get("count")):
        if sacks._menu(game.frame, CHOICE):
            game.press("\x1b")
        return "无法核对原版拾取菜单，已停止。" + game.hint()
    return feedback(game, item, n, carried, before.stats["turn"])


def feedback(game, item, n, carried, turn):
    """Record only the expected delta until the player finishes paging."""
    game.native = game.frame.message
    if game.frame.mode == "more":
        game.ground_receipt = (game.frame.fingerprint, item, n, carried, turn)
    if game.frame.mode != "play":
        return "请查看原版消息。" + game.hint()
    if (
        game.frame.stats.get("turn", 0) > turn
        and game.refresh()
        and _amount(game, item) - carried == n
    ):
        if getattr(game, "recount", False):
            import stock_count

            stock_count.transferred(game, item.raw)
        return f"已捡起{item.name} × {n}。"
    return "未能核实拾取数量，请查看背包和原版消息。" + game.hint()


def describe(game):
    """Expose only the nouns the player can see. Shortcuts require a new offer."""
    import ground_words

    rows = _read(game, look_only=True)
    if not rows:
        if game.frame.mode != "play":
            return game.hint()
        if not _can_look(game):
            return "角色有特殊状态，暂不自动查看脚下。"
        if game.native == "You see no objects here.":
            return "脚下没有物品。"
        if PREFIX.fullmatch(game.native):
            return "脚下有楼梯，没看到物品。"
        return game.native or LOST
    readonly = game.frame.stats.get("effects") != ""
    items = []
    for row in rows:
        item = stack(row)
        if not item:
            return game.native or LOST
        target = item.noun
        request = "捡起" + target
        parsed = ground_words.parse(request)
        usable = (
            not readonly
            and parsed
            and parsed.get("ground")
            and not parsed.get("uncertain")
            and parsed.get("target") == target
            and resolve(rows, target) == item
        )
        items.append(
            dict(name=item.name, count=item.count, request=request if usable else "")
        )
    game.ground_info = items
    if readonly:
        game.ground_snapshot = None
        names = "、".join(f"{i['name']} × {i['count']}" for i in items)
        return f"脚下有{names}。当前只查看，未开启指定拾取。"
    if game.ground_followups:
        import ground_dialogue

        game.ground_snapshot = (ground_dialogue.stamp(game.frame), rows)
        return "　".join(
            f"{index}. {i['name']} × {i['count']}" for index, i in enumerate(items, 1)
        )
    names = "、".join(f"{i['name']} × {i['count']}" for i in items)
    return f"脚下有{names}。"
