"""Remember one interrupted destination, without retaining approval or a pickup."""

import re
import unicodedata
from dataclasses import dataclass, replace

import approach_words
import route_preview
import route_steps
import route_words
import turn_watch

HINT = "没有移动。请重新指定目的地，或在行走中断后直接说「继续去刚才那儿」。"
CHANGED = "无法核实上次行走的目标，请重新指定。没有移动。"
_REF = re.compile(
    r"(?:原来?的?|刚(?:才|刚)(?:的)?|之前的?|上次的?)(?:那(?:一?[个扇道堆])?)?"
    r"(?P<label>[上下]楼梯|楼梯|金币|钱|门|目标|目的地|终点|地方|位置|格|里|儿|边)"
)
_TRIGGER = re.compile(
    r"继续|接着|原目标|原来?的?(?:目的地|终点)|剩下的路|刚才那[里儿格]|再试一次"
)
_DIRECT = re.compile(
    r"(?:请|先|帮我)?(?:去|走到|走去|往|朝|前往|回到)地标(?:走|去)?(?:吧)?"
)
_EXTRA = re.compile(r"再试一次|绕开宠物|避开宠物|重新规划|重新算路")
_DENY = re.compile(
    r"旁|附近|另外|上一个|换|经过|画|路线|计划|暗门|地标[前后]|爬|取|拣|重来|收起|踩"
)
_AVOID = re.compile(r"(?:别|不要|不)(?:走回头路|折返|往回走)")
_ALLOW = re.compile(r"(?:允许|可以)(?:走回头路|折返)")
BACK = "当前可见路线都需要折返。可说「允许走回头路，继续去刚才那儿」，需重新确认。"
_TITLES = {"$": "金币", "<": "上楼梯", ">": "下楼梯", "+": "候选门"}


@dataclass(frozen=True)
class Destination:
    at: tuple
    goal: tuple
    glyph: str
    cap: int
    pet_blocked: bool = False
    detour_steps: int | None = None
    trail: tuple = ()
    back_steps: int = 0

    @property
    def only_back(self):
        return bool(self.back_steps and not self.detour_steps)


def options(frame, saved):
    """Compare the displayed shortest path with a path avoiding departed cells."""
    if saved.goal in saved.at[1] or not (saved.trail or saved.pet_blocked):
        return saved
    path = route_preview.plan(frame, *saved.goal, guarded=True).points
    if saved.trail and not set(saved.trail).isdisjoint(path):
        direct = route_preview.plan(frame, *saved.goal, guarded=True, avoid=saved.trail)
        return replace(saved, detour_steps=len(direct.points), back_steps=len(path))
    return replace(saved, detour_steps=len(path), back_steps=0)


def save(game, request, plan, initial, done, allowed, trail=()):
    """Only a verified partial move can leave a reference, for the next input."""
    if (
        not game.resume_walk
        or not request.get("direct")
        or not 0 < done < len(plan.points)
    ):
        return ""
    current = game.frame
    glyph = initial.cell(*plan.goal)
    pets = set(map(tuple, current.pets or ()))
    x, y = plan.points[done]
    blockers = {(x, y), plan.goal}
    if x != current.x and y != current.y:
        blockers.update(((current.x, y), (x, current.y)))
    blocked = game.pet_wait and bool(pets & blockers)
    covered = blocked and plan.goal in pets
    if (
        turn_watch.reason(current)
        or game.native_menu
        or game.pending
        or current.stats != {**initial.stats, "turn": initial.stats["turn"] + done}
        or (current.x, current.y) != plan.points[done - 1]
        or glyph not in _TITLES
        or (not covered and (current.cell(*plan.goal) != glyph or plan.goal in pets))
    ):
        return ""
    # An interrupted segment retains its unused steps. After a complete short
    # segment, another explicit request can propose at most the same length.
    cap = allowed - done or allowed
    if game.avoid_retrace:
        departed = ((initial.x, initial.y), *plan.points[: done - 1])
        trail = tuple(dict.fromkeys((*trail, *departed)))
    saved = Destination(
        route_words.stamp(current), plan.goal, glyph, cap, blocked, trail=trail
    )
    game.stopped_walk = saved = options(current, saved)
    detour = saved.detour_steps
    wait = "可说「等宠物一回合，再重算路线」。" if blocked else ""
    if covered:
        return "宠物遮住了原目标。" + wait
    if saved.only_back:
        return BACK + wait
    if detour == 0:
        return "暂时找不到绕行路线。" + wait
    hint = f"可说「继续去刚才那儿」重算到{_TITLES[glyph]}的路线，最多 {cap} 步，需重新确认。"
    if saved.back_steps:
        return (
            f"避开走过的格子预计 {detour} 步，允许折返则为 {saved.back_steps} 步。"
            + hint
            + wait
        )
    if blocked and detour:
        return f"绕行预计 {detour} 步。" + hint + wait
    return hint


def active(game, *, waiting=False):
    saved = game.stopped_walk
    if (
        not game.resume_walk
        or not saved
        or game.pending
        or game.native_menu
        or saved.at != route_words.stamp(game.frame)
        or turn_watch.reason(game.frame)
        or (waiting and not (game.pet_wait and saved.pet_blocked))
        or (
            not waiting
            and (
                saved.goal in saved.at[1]
                or (saved.detour_steps == 0 and not saved.back_steps)
            )
        )
        or (
            saved.goal not in saved.at[1]
            and game.frame.cell(*saved.goal) != saved.glyph
        )
    ):
        return None
    return saved


def match(text, stop, saved):
    explicit = re.fullmatch(
        rf"(?:请|帮我)?(?:重新|再)(?:规划|画|算)到({_REF.pattern})的(?:路线|路)(?:并|然后)(?:走过去|走到那里)",
        text,
    )
    if explicit:
        text = "走到" + explicit[1]
    parsed = approach_words.clauses(text, stop, _EXTRA, saved.cap)
    if not parsed:
        return
    body, limit = parsed
    if limit > saved.cap or "地标" in body:
        return
    if body in ("继续走完剩下的路", "接着走完剩下的路", "继续走剩下的路"):
        return "走到地标", limit
    targets = list(_REF.finditer(body))
    if len(targets) != 1:
        return
    m = targets[0]
    if saved.glyph not in {
        "上楼梯": "<",
        "下楼梯": ">",
        "楼梯": "<>",
        "金币": "$",
        "钱": "$",
        "门": "+",
    }.get(m["label"], "$+<>"):
        return
    masked = body[: m.start()] + "地标" + body[m.end() :]
    masked = re.sub(
        r"^((?:麻烦你?|请|帮我|带我|咱们|我们|我想){0,2})(?:继续|接着)", r"\1", masked
    )
    return masked, limit


def recognize(game, text, clock, stop, *, waiting=False):
    if text == "继续" or not (
        _TRIGGER.search(text) or (_REF.search(text) and re.search(r"去|到|挪|走", text))
    ):
        return
    # A complete, explicitly named action outside this one-turn reference
    # still belongs to its normal interpreter.
    if not _REF.search(text) and "剩下的路" not in text:
        return
    # Map clicks ask about the selected cell, even when the wording
    # overlaps with a reference to the previous walk.
    if len(text) > 80:
        return route_steps.rejected(HINT)
    query = clock.measure("parse_ms", route_words.parse, text, game.broad_routes)
    if query and "last" in (query.get("target"), query.get("recover_path")):
        return
    saved = active(game, waiting=waiting)
    if not saved and not _TRIGGER.search(text):
        return
    allow = False
    if game.avoid_retrace and saved:
        parts = unicodedata.normalize("NFKC", text).rstrip("。!").split(",")
        clauses = [p for p in parts if _AVOID.fullmatch(p) or _ALLOW.fullmatch(p)]
        if clauses:
            if len(clauses) != 1:
                return route_steps.rejected(HINT)
            allow = bool(_ALLOW.fullmatch(clauses[0]))
            parts.remove(clauses[0])
            text = ",".join(parts)
    if not saved or not (parsed := clock.measure("parse_ms", match, text, stop, saved)):
        return route_steps.rejected(HINT)
    masked, limit = parsed
    request = dict(
        op="route_walk",
        direct=True,
        stairs="",
        limit=limit,
        resume_at=saved.goal,
        resume_cap=saved.cap,
    )
    if allow:
        request["allow_back"] = True
    if saved.glyph == "$":
        request.update(gold_side="", gold_at=saved.goal)
    elif saved.glyph == "+":
        request.update(door_side="", door_at=saved.goal)
    else:
        request["stairs"] = "上" if saved.glyph == "<" else "下"
    if _DIRECT.fullmatch(masked):
        return request
    if (
        game.approach_filter
        and re.fullmatch(r"[\u4e00-\u9fff,]+", masked)
        and approach_words._MOVE.search(masked)
        and not approach_words._CONFLICT.search(masked)
        and not _DENY.search(masked)
    ):
        return approach_words.classify(
            (masked + "那里" if masked.endswith("地标") else masked, request),
            clock,
            game.approach_filter,
            HINT,
        )
    return route_steps.rejected(HINT)


def plan(game, request):
    saved = active(game)
    if (
        not saved
        or saved.goal != request["resume_at"]
        or saved.cap != request["resume_cap"]
        or not 1 <= request["limit"] <= saved.cap
    ):
        return CHANGED
    if saved.only_back and not request.get("allow_back"):
        game.path_info = None
        # Keep the alternative available after a valid but impossible request.
        game.stopped_walk = replace(saved)
        return BACK
    return route_words.to_point(
        game, saved.goal, avoid=() if request.get("allow_back") else saved.trail
    )
