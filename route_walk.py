"""One confirmed, bounded walk over a previously displayed path. Never replan."""

import re
import unicodedata

import door_walk
import farlook
import gold_choice
import ground_pickup
import intents
import locate
import route_guard
import route_steps
import route_words
import turn_watch
import walk_edits
import walk_resume
import walk_spoken
from nhtty import DIRECTIONS, OFFSET
from route_words import directions, stamp

HINT = "没有移动。预览路线后可以说「沿路线走三步，有怪就停」。"
DISABLED = "此局未开启逐格行走。请在「最新试玩」中先预览路线。没有移动。"
_REF = r"(?:这条|那条|预览的?|刚才的)?(?:路线|虚线|路径|路)"
_LIMIT = rf"(?:最多|至多)?(?:走|前进|移动)(?P<number>{intents._NUM})[格步]"
_END = r"走(?:完|到(?:头|终点|目标|(?P<stairs>[上下])楼梯))"
_PREFIX = r"(?:请|帮我|请帮我|先)?"
_WAY = rf"(?:沿|按|照|顺|跟)着?{_REF}"
_DEST = rf"{_PREFIX}(?:{_WAY}{_END}|走完{_REF})"
_MOVE = rf"(?:{_DEST}|{_PREFIX}{_WAY}{_LIMIT})"
_STOP = r"一?(?:有|遇[到见]?|发现|看[到见]|见到?|碰[到见])(?:怪物?|敌人)就?(?:马上|立刻|立即)?(?:停(?:下来?)?|停止)"
_CAP = rf"(?:最多|至多)(?:走)?(?P<number>{intents._NUM})[格步]"
_PATTERNS = tuple(
    re.compile(s)
    for s in (
        rf"{_MOVE},?{_STOP}",
        rf"{_STOP},?{_MOVE}",
        rf"{_DEST},{_CAP},{_STOP}",
        rf"{_DEST},{_STOP},{_CAP}",
        rf"{_STOP},{_DEST},{_CAP}",
        rf"{_END},{_WAY},{_CAP},{_STOP}",
    )
)
_LEAD = r"(?:请|请帮我|帮我|帮忙|麻烦你?)?(?:先)?(?:带我)?"
_STAIRS = r"(?P<stairs>[上下])楼梯"
_GO = (
    rf"{_LEAD}(?:走到|走去|走回|前往|回到?|去){_STAIRS}(?:那里|那儿|那边)?",
    rf"{_LEAD}到{_STAIRS}去",
    rf"{_LEAD}(?:往|朝){_STAIRS}走",
)
_GOLD = (
    r"(?:(?P<gold>正?[左右上下]|[左右][上下])(?:边|面|方|侧|角)?的?)?"
    r"(?:地上的)?(?:[那这]一?堆)?(?:金币|钱堆|钱)"
)
_GOLD_GO = (
    rf"{_LEAD}(?:走到|走去|前往|去){_GOLD}(?:那里|那儿|那边)?",
    rf"{_LEAD}到{_GOLD}去",
    rf"{_LEAD}(?:往|朝){_GOLD}(?:那里|那儿|那边)?走",
)
_GOLD_DETAIL = re.compile(r"a gold piece|(?:some|[1-9][0-9]*) gold pieces")
GOLD_HINT = "没有移动。请只指定一堆金币，例如「走到左边那堆金币，有怪就停」。"


def _direct_forms(expressions):
    return tuple(
        re.compile(s)
        for go in expressions
        for s in (
            rf"{go},?{_STOP}",
            rf"{_STOP},?{go}",
            rf"{go},{_CAP},{_STOP}",
            rf"{go},{_STOP},{_CAP}",
            rf"{_STOP},{go},{_CAP}",
            rf"{_CAP},{go},{_STOP}",
        )
    )


_STAIR_FORMS = _direct_forms(_GO)
_GOLD_FORMS = _direct_forms(_GOLD_GO)
STAIR_HINT = (
    "没有移动。请只指定一处楼梯，例如「走到下楼梯，有怪就停」。确认后只走到楼梯格。"
)
_ROUTE = re.compile("路线|路径|虚线|这条路|那条路|沿路")
_DIRECTION = {delta: DIRECTIONS[name] for name, delta in OFFSET.items()}
_TILES = {
    ".": {"floor of a room"},
    "#": {"corridor", "lit corridor", "dark corridor"},
    "<": {"staircase up", "branch staircase up"},
    ">": {"staircase down", "branch staircase down"},
}


def parse(text):
    if not (
        _ROUTE.search(text)
        and ("怪" in text or "敌人" in text)
        and ("走" in text or "前进" in text or "移动" in text)
    ):
        return None
    if "停" not in text:
        return None
    return _match(text, _PATTERNS, HINT)


def stair_request(text):
    """A fresh map destination, never a stair traversal or relative direction."""
    if (
        "楼梯" not in text
        or not ("怪" in text or "敌人" in text)
        or "停" not in text
        or _ROUTE.search(text)
    ):
        return None
    request = _match(text, _STAIR_FORMS, STAIR_HINT)
    if request["op"] == "route_walk":
        request["direct"] = True
    return request


def gold_request(text):
    if ("金币" not in text and "钱" not in text) or "停" not in text:
        return None
    if "怪" not in text and "敌人" not in text:
        return None
    return _match(
        text.replace("遇上", "遇到").replace("碰上", "碰到"), _GOLD_FORMS, GOLD_HINT
    )


def _piles(frame, side):
    def matches(x, y):
        if side.startswith("正") and x != frame.x and y != frame.y:
            return False
        return (
            ("左" not in side or x < frame.x)
            and ("右" not in side or x > frame.x)
            and ("上" not in side or y < frame.y)
            and ("下" not in side or y > frame.y)
        )

    return [p for p in locate.cells(frame, "gold") if matches(*p)]


def choose(game, question, text):
    game.intent = dict(op="cancel")
    if not game.gold_choice or text in ("取消", "不"):
        return "已取消选堆，没有移动或拾取。"
    cells = _piles(game.frame, question["intent"]["gold_side"])
    selected = game.clock.measure(
        "parse_ms", gold_choice.select, game.frame, question, cells, text
    )
    if not selected:
        return "没能选定唯一一堆，已取消。请重新指定金币。没有移动或拾取。"
    game.intent, game.source = selected, "选择金币"
    return begin(game, selected)


def _targets(game, request):
    cells = _piles(game.frame, request["gold_side"])
    if "gold_at" not in request:
        return cells
    return [
        p
        for p in cells
        if (game.gold_choice or "resume_at" in request)
        and tuple(p) == request["gold_at"]
    ]


def _gold_route(game, request):
    game.path_info = None
    if game.native_menu or game.pending or game.frame.mode != "play":
        return route_steps.LOST
    found = _targets(game, request)
    if not found:
        return "指定范围内没有显示金币。没有移动。"
    if len(found) != 1:
        game.locate_info = {"target": "gold", "cells": found}
        if game.gold_choice:
            return gold_choice.ask(game, request, found)
        if "collect_count" in request:
            amount = request["collect_count"]
            noun = f"{amount}枚金币" if amount else "那堆金币"
            # Suggest only directions that would actually identify one visible
            # candidate without changing the requested quantity.
            examples = []
            for x, y in found[:4]:
                label = (
                    "左" if x < game.frame.x else "右" if x > game.frame.x else ""
                ) + ("上" if y < game.frame.y else "下" if y > game.frame.y else "")
                if len(label) == 1:
                    label = "正" + label
                if _piles(game.frame, label) == [[x, y]]:
                    examples.append(f"「去{label}方捡{noun}」")
            help_text = (
                "可说" + "或".join(examples[:2]) + "。"
                if examples
                else "暂时无法按方向区分，请先查看地图。"
            )
            return f"有 {len(found)} 堆金币符合条件，没有移动或拾取。{help_text}"
        return f"指定范围有 {len(found)} 堆金币。请指明方位，例如「走到左上方的金币，有怪就停」。没有移动。"
    return route_words.to_point(game, found[0])


def _match(text, patterns, hint):
    denied = route_steps.rejected(hint)
    if len(text) > 80 or not text.isprintable():
        return denied
    line = unicodedata.normalize("NFKC", text).rstrip("。!")
    if re.search(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]", line):
        return denied
    for form in patterns:
        match = form.fullmatch(line.replace(" ", ""))
        if match:
            n = match.groupdict().get("number") or "20"
            if n.startswith("0") or ("两" in n and n != "两"):
                return denied
            count = intents._repeat("move", n).get("count")
            if count:
                result = dict(
                    op="route_walk",
                    limit=count,
                    stairs=match.groupdict().get("stairs") or "",
                )
                if "gold" in match.groupdict():
                    result.update(direct=True, gold_side=match["gold"] or "")
                return result
    return denied


def blocked(game, request):
    plan, frame = game.walk_plan, game.frame
    if not game.route_steps or not game.watch_turns:
        return DISABLED
    if not plan or not plan.points or game.native_menu or plan.at != stamp(frame):
        return route_steps.LOST
    if (
        type(request.get("limit")) is not int
        or not 1 <= request["limit"] <= 20
        or request.get("stairs") not in ("", "上", "下")
    ):
        return HINT
    if reason := turn_watch.reason(frame):
        return reason
    if "resume_at" in request and (
        not game.resume_walk
        or request["resume_at"] != plan.goal
        or request["limit"] > request["resume_cap"]
        or "collect_count" in request
    ):
        return walk_resume.CHANGED
    if "door_side" in request and not door_walk.valid(game, request, plan):
        return door_walk.CHANGED
    gold = "gold_side" in request
    if "collect_count" in request:
        n = request["collect_count"]
        if (
            not gold
            or not game.collect_gold
            or not game.ground_pickups
            or (n is not None and (type(n) is not int or not 1 <= n <= 20))
        ):
            return GOLD_HINT
    if gold and (
        not game.gold_walk
        or not request.get("direct")
        or request["stairs"]
        or plan.adjacent
        or plan.points[-1] != plan.goal
        or _targets(game, request) != [list(plan.goal)]
    ):
        return GOLD_HINT
    if request["stairs"]:
        wanted = "<" if request["stairs"] == "上" else ">"
        if (
            plan.adjacent
            or plan.points[-1] != plan.goal
            or frame.cell(*plan.goal) != wanted
        ):
            return "预览终点与指定楼梯不符。请重新预览。"
    pets = set(map(tuple, frame.pets or ()))
    for point in plan.points[: request["limit"]]:
        if point in pets:
            return f"宠物挡在路线上的 ({point[0]},{point[1]})，请重新预览。"
        tile = frame.cell(*point)
        if gold and point == plan.goal and tile == "$":
            continue
        if tile not in _TILES or (tile in "<>" and point != plan.goal):
            return "这段路线包含物品或无法核对的地形。请缩短步数或重新选点。"
    return route_guard.before(
        frame, plan.points[0], terrain=frame.cell(*plan.points[0])
    )


def begin(game, request):
    if not request.get("direct"):
        return offer(game, request)
    # Only an initial explicit request can plan. Edits and approvals always
    # use the immutable route from the original proposal.
    game.walk_plan = None
    if "resume_at" in request:
        message = walk_resume.plan(game, request)
    elif "door_side" in request:
        message = door_walk.plan(game, request)
    elif "gold_side" in request:
        if not game.gold_walk:
            return GOLD_HINT
        message = _gold_route(game, request)
    else:
        if not game.stair_walk or request.get("stairs") not in ("上", "下"):
            return STAIR_HINT
        target = "up" if request["stairs"] == "上" else "down"
        message = route_words.describe(game, target)
    game.walk_plan = route_steps.remember(game)
    if not game.walk_plan:
        return message
    trail = game.stopped_walk.trail if "resume_at" in request else ()
    reply = offer(game, request, trail)
    if game.pending and "resume_at" in request:
        reply = "已按原目标重算路线。" + reply
    if not game.pending:
        game.walk_plan = game.path_info = None
    return reply


def offer(game, request, trail=()):
    if reason := blocked(game, request):
        return reason
    plan = game.walk_plan
    segment = plan.points[: request["limit"]]
    x, y = segment[-1]
    game.ask("route_walk", request)
    summary = f"最多 {len(segment)} 步至 ({x},{y})"
    if trail:
        summary += "，允许折返" if request.get("allow_back") else "，避开走过的格子"
    game.pending.update(plan=plan, summary=summary, length=len(segment), trail=trail)
    game.path_info = plan.display()
    guide = directions((game.frame.x, game.frame.y), segment)
    caution = "不会上下楼。"
    if request.get("direct"):
        gx, gy = plan.goal
        if "door_side" in request:
            target = "候选门 +"
            caution = "确认后先核实 + 是关着的门，再走到门旁。不会开门。"
        elif "gold_side" in request:
            target = (
                request["gold_side"] + "方的金币" if request["gold_side"] else "金币"
            )
            if "gold_at" in request:
                target = gold_choice.side(game.frame, plan.goal) + "方的金币"
            caution = "最后一步不拾取金币。"
            if "collect_count" in request:
                n = request["collect_count"]
                amount = f" {n} 枚" if n else "整堆"
                caution = f"这次只走路。抵达后核对{amount}金币，拾取另行确认。"
        else:
            target = request["stairs"] + "楼梯"
        summary = (
            f"目标是{target} ({gx},{gy})，全程 {len(plan.points)} 步。本次{summary}"
        )
    return (
        f"{summary}。{guide}。逐格查看，有疑似生物、阻挡或新消息就停。{caution}确定吗？"
    )


def advance(game, point, glyph):
    start = game.frame
    if why := turn_watch.reason(start) or route_guard.before(
        start, point, terrain=glyph
    ):
        return False, why
    look = farlook.inspect_cell(game, *point)
    game.native = game.frame.message
    if (
        not look.ok
        or look.glyph != glyph
        or not (
            _GOLD_DETAIL.fullmatch(look.detail)
            if glyph == "$"
            else look.detail in _TILES[glyph]
        )
    ):
        return False, "原版未确认下一格地形，没有发送移动键。" + game.hint()
    current = game.clock.measure("game_ms", game.tty.read)
    if (
        stamp(current) != stamp(game.frame)
        or current.rows[1:] != start.rows[1:]
        or current.pets != start.pets
        or (current.x, current.y) != (start.x, start.y)
        or turn_watch.reason(current)
        or route_guard.before(current, point, terrain=glyph)
    ):
        game.frame = current
        return False, "查看后画面变化，没有发送移动键。"
    key = _DIRECTION[point[0] - start.x, point[1] - start.y]
    # One native move. Never leave a prefix pending or toggle a player option.
    new = game.press("m" + key if glyph == "$" else key)
    game.native = new.message
    moved = (
        new.mode == "play"
        and not new.dead
        and (new.x, new.y) == point
        and new.stats.get("turn") == start.stats["turn"] + 1
    )
    why = route_guard.after(start, new, point, terrain=glyph) or turn_watch.reason(new)
    if not moved:
        return False, "未核实最后一步。" + why + game.hint()
    return True, why


def confirm(game, question, text):
    editing = text != "确定"
    if editing and (not game.walk_edits or text in ("取消", "不")):
        return "已取消这段路线，没有移动。"
    request, plan = question["intent"], game.walk_plan
    if not plan or question.get("plan") != plan:
        return route_steps.LOST
    if reason := blocked(game, request):
        return reason
    if editing:
        current = question["length"]
        edit = game.clock.measure("parse_ms", walk_edits.parse, text)
        if edit is None and game.spoken_walk:
            edit = game.clock.measure("parse_ms", walk_spoken.parse, text)
        limit = walk_edits.resolve(edit, current, len(plan.points))
        if limit and limit > request.get("resume_cap", 20):
            return "超过续走的步数上限，已取消。请重新指定目标。"
        if not limit or current != min(len(plan.points), request["limit"]):
            game.intent = dict(op="unsafe", step_error=HINT)
            return "已取消这段路线，没有移动。改步数时请明确说「改成两步」或「少走一步」，不能超过原路线或 20 步。"
        game.intent = dict(request, limit=limit)
        game.source = "改步数"
        return f"本次从 {current} 步改为 {limit} 步。" + offer(
            game, game.intent, question.get("trail", ())
        )
    game.intent, game.source = request, "确认"
    game.walk_plan = None
    segment = plan.points[: request["limit"]]
    if "door_side" in request:
        if issue := door_walk.verify(game, plan.goal):
            return issue
    initial = game.frame
    done = 0
    for point in segment:
        moved, reason = advance(game, point, initial.cell(*point))
        done += int(moved)
        if reason:
            break
    continuation = walk_resume.save(
        game, request, plan, initial, done, len(segment), question.get("trail", ())
    )
    if continuation and "collect_count" in request:
        continuation = "未到金币所在格，拾取已取消。" + continuation
    summary = f"已核实 {done}/{len(segment)} 步。"
    if done == len(plan.points):
        summary += "已到目标旁。" if plan.adjacent else "已到达目标。"
        if "door_side" in request and not reason:
            return summary + door_walk.verify(game, plan.goal, arrived=True)
        if "collect_count" in request and not reason:
            # A fresh read after the last move closes the gap before inspecting
            # the floor. No automatic pickup, even for one known stack.
            current = game.clock.measure("game_ms", game.tty.read)
            if stamp(current) != stamp(game.frame):
                game.frame = current
                return summary + "画面已变化，没有拾取。"
            pickup = dict(op="pickup", target="金币", ground=True, after_walk=True)
            if request["collect_count"] is not None:
                pickup.update(op="pickup_some", count=request["collect_count"])
            return summary + ground_pickup.offer(game, pickup)
        if "gold_side" in request and not reason:
            if game.arrival_gold:
                game.gold_arrival = stamp(game.frame)
                summary += "可说「只拿两枚」或「地上留一枚」，核对后另行确认拾取。"
            else:
                summary += "可说「看脚下」核对物品。"
    elif not reason:
        summary += "已到步数上限。"
        # A pet can cross the preview exactly on the last authorized turn.
        remaining = plan.points[done:]
        pets = set(map(tuple, game.frame.pets or ()))
        if point := next((p for p in remaining if p in pets), None):
            return (
                summary
                + f"宠物挡在剩余路线的 ({point[0]},{point[1]})，请重新预览。"
                + continuation
            )
        if issue := route_guard.before(
            game.frame, remaining[0], terrain=initial.cell(*remaining[0])
        ):
            return summary + issue + "请重新预览。" + continuation
        game.path_info = plan.display(skip=done)
        if "collect_count" in request:
            return summary + (continuation or "未到金币所在格，拾取已取消。请重新指定目标。")
        summary += f"余下 {len(plan.points) - done} 步，继续前需重新确认。"
    return summary + reason + continuation
