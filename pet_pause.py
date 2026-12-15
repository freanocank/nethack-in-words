"""One explicitly approved wait can generate a proposal, never a movement."""

import re
import unicodedata
from dataclasses import replace

import route_steps
import route_walk
import route_words
import turn_watch
import walk_resume

HINT = "没有等待或移动。宠物挡路后可以说「等宠物一回合，再重算路线」。"
_WAIT = re.compile(
    r"(?:请|帮我)?(?:先)?(?:原地)?(?:等|等待)(?:宠物|它)?(?:一|1)(?:个?回合|轮)"
    r"(?:让宠物让路)?,?(?:然后|再)?(?P<follow>.+)"
)
_REPLAN = re.compile(r"(?:重算|重新算|算一次)(?:到原目标的)?路线")


def recognize(game, text, clock):
    if "等" not in text or not (
        "等宠物" in text
        or "等它" in text
        or "让宠物" in text
        or re.search(r"等.*(?:重算|原目标|刚才|之前|上次|原来|剩下的路)", text)
    ):
        return
    if len(text) > 80 or not text.isprintable():
        return route_steps.rejected(HINT)
    line = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!")
    m = _WAIT.fullmatch(line)
    if not m or not walk_resume.active(game, waiting=True):
        return route_steps.rejected(HINT)
    follow = m["follow"]
    if _REPLAN.fullmatch(follow):
        follow = "继续去刚才那儿"
    walk = walk_resume.recognize(game, follow, clock, route_walk._STOP, waiting=True)
    if not walk or walk["op"] != "route_walk":
        return route_steps.rejected(HINT)
    return dict(
        op="wait",
        count=1,
        watch=True,
        next_walk=walk,
        approach_model=bool(walk.get("approach_model")),
    )


def offer(game, request):
    saved = walk_resume.active(game, waiting=True)
    walk = request["next_walk"]
    if (
        not saved
        or saved.goal != walk["resume_at"]
        or saved.cap != walk["resume_cap"]
        or not 1 <= walk["limit"] <= saved.cap
    ):
        return HINT
    x, y = saved.goal
    summary = (
        f"只等 1 回合，再重算到{walk_resume._TITLES[saved.glyph]} ({x},{y}) 的路线"
    )
    game.ask("pet_wait", request)
    game.pending.update(destination=saved, summary=summary)
    return (
        summary
        + f"。等待会消耗回合，宠物可能不让路。最多走 {walk['limit']} 步，移动需另行确认。确定等待吗？"
    )


def confirm(game, question, text):
    if text not in ("确定", "确认"):
        return "已取消，没有等待或移动。"
    saved = question["destination"]
    old = game.frame
    if (
        not game.pet_wait
        or not game.resume_walk
        or not game.watch_turns
        or not game.route_steps
        or game.native_menu
        or saved.at != route_words.stamp(old)
        or turn_watch.reason(old)
    ):
        return HINT
    game.intent, game.source = question["intent"], "确认"
    now = game.press(".")
    game.native = now.message
    if (
        now.mode != "play"
        or now.dead
        or (now.x, now.y) != (old.x, old.y)
        or now.stats != {**old.stats, "turn": old.stats["turn"] + 1}
    ):
        return "已发出一次等待，位置或状态未能核实。没有申请移动。" + game.hint()
    summary = "已原地等 1 回合。"
    if now.message or turn_watch.reason(now):
        return summary + "有新消息或警示，请先查看。没有申请移动。"
    if saved.goal in route_words.stamp(now)[1] or now.cell(*saved.goal) != saved.glyph:
        return summary + walk_resume.CHANGED
    # Rebind only for this proposal. No stale approval, follow-up wait or pickup.
    rebound = replace(
        saved,
        at=route_words.stamp(now),
        pet_blocked=False,
        detour_steps=None,
        back_steps=0,
    )
    game.stopped_walk = rebound = walk_resume.options(now, rebound)
    try:
        return summary + route_walk.begin(game, game.intent["next_walk"])
    finally:
        if game.stopped_walk is rebound:
            game.stopped_walk = None
