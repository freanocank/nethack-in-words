"""One bounded, confirmed request. Only read what the vanilla tty displays."""

import re
import unicodedata

import intents
import rest_until
import route_guard

HINT = "没有执行。请给出 1 到 20 的次数和停止条件，例如「搜五次，有怪就停」。"
DISABLED = (
    "此局未开启逐回合检查。没有执行。可在「最新试玩」中使用带停止条件的搜索或等待。"
)
_ACTION = (
    r"(?:请你?|帮我|帮忙|麻烦你?|先)?(?:就地|就?在(?:原地|这里|这儿)|原地)?(?:最多|至多|只)?"
    r"(?:(?P<search>搜寻|搜索|搜)(?:附近|周围)?|(?P<wait>等待|等|休息|歇))"
    + rf"(?P<count>{intents._NUM})"
    + r"(?P<unit>次|遍|下|个?回合|轮)(?P<target>暗门|密门|陷阱)?"
)
_CREATURE = r"(?:怪物?|敌人)"
_STOP = (
    rf"(?:只要|一旦|如果|一)?(?:(?:有|看[到见]|见到|遇[到上]|发现|出现){_CREATURE}|有?{_CREATURE}一?(?:出现|来了?))"
    r"(?:就)?(?:马上|立即|立刻)?(?P<halt>停止|停(?:下来?)?|别等了|别搜了)"
)
_FORMS = (re.compile(_ACTION + ",?" + _STOP), re.compile(_STOP + ",?" + _ACTION))
_TRIGGER = re.compile(r"搜|等(?!级)|休息|歇")
_CONDITION = re.compile(r"怪|敌人|出现|宠物")
_HALT = re.compile(r"停|别等了|别搜了")
_LABEL = {"search": "搜索", "wait": "等待"}
_KEYS = {"search": "s", "wait": "."}


def parse(text):
    if not (_HALT.search(text) and _CONDITION.search(text) and _TRIGGER.search(text)):
        return None
    denied = dict(op="unsafe", watch_error=True)
    if not text.isprintable() or len(text) > 80:
        return denied
    s = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!")
    for form in _FORMS:
        match = form.fullmatch(s)
        if match:
            op = "search" if match["search"] else "wait"
            if op == "wait" and (
                match["unit"] in ("次", "遍", "下") or match["target"]
            ):
                return denied
            if "两" in match["count"] and match["count"] != "两":
                return denied
            if match["halt"] in ("别等了", "别搜了") and match["halt"] != (
                "别等了" if op == "wait" else "别搜了"
            ):
                return denied
            plan = intents._repeat(op, match["count"], watch=True)
            return plan if plan["op"] == op else denied
    return denied


def reason(frame):
    if issue := route_guard.status(frame):
        return issue
    pets = {tuple(p) for p in frame.pets or []}
    for y in range(1, 22):
        for x, c in enumerate(frame.at(y)[:79]):
            if (
                (c.isalpha() or c in "@&:;,'~")
                and (x, y) not in pets
                and (x, y) != (frame.x, frame.y)
            ):
                return f"地图上 ({x},{y}) 有疑似生物 {c}，已停下。"
    return ""


def offer(game, plan):
    if why := reason(game.frame):
        return why + "没有执行。"
    recovery = "hp_goal" in plan
    if recovery and (why := rest_until.check(plan, game.frame)):
        return why
    game.ask("confirm", plan)
    game.pending["watch_pets"] = tuple(map(tuple, game.frame.pets or ()))
    if recovery:
        stats = game.frame.stats
        goal = rest_until.target(plan, game.frame)
        return (
            f"当前生命值 {stats['hp']}/{stats['maxhp']}。原地等到 {goal} 点，最多 {plan['count']} 回合。"
            "受伤、看到疑似生物或有新消息就停。只能检查屏幕上的信息。确定吗？"
        )
    return f"原地{_LABEL[plan['op']]}，最多 {plan['count']} 次。看到非宠物生物符号或新消息就停。只能检查屏幕上的信息。确定吗？"


def confirm(game, question, text):
    if text not in ("确定", "确认"):
        return "已取消，没有搜索或等待。"
    plan = question["intent"]
    op, count = plan["op"], plan["count"]
    if (
        op not in _KEYS
        or type(count) is not int
        or not 1 <= count <= 20
        or tuple(map(tuple, game.frame.pets or ())) != question["watch_pets"]
    ):
        return "状态有变，已取消。"
    game.intent, game.source = plan, "确认"
    done = 0
    why = reason(game.frame)
    recovery = "hp_goal" in plan
    if recovery:
        if why or (why := rest_until.check(plan, game.frame)):
            return why
        goal = rest_until.target(plan, game.frame)
        initial = hp = game.frame.stats["hp"]
        maximum = game.frame.stats["maxhp"]
    while not why and done < count:
        before = game.frame
        now = game.press(_KEYS[op])
        game.native = now.message
        if now.dead or now.mode != "play":
            why = f"第 {done + 1} 次已发出，尚未核实回合变化。" + game.hint()
            break
        if now.stats.get("turn") != before.stats["turn"] + 1:
            why = "回合变化异常，已停下。"
            break
        done += 1
        expected = {**before.stats, "turn": now.stats["turn"]}
        if recovery:
            current = now.stats.get("hp")
            if (
                type(current) is not int
                or not 0 < current <= maximum
                or now.stats.get("maxhp") != maximum
            ):
                why = "无法核对生命值，已停下。"
                break
            expected["hp"] = current
            hurt = current < hp
            hp = current
            if hurt:
                why = "生命值下降，已停下。"
                break
        if (now.x, now.y) != (before.x, before.y) or now.stats != expected:
            why = "位置或状态有变化，已停下。"
        elif now.message:
            why = "游戏有新消息，已停下。"
        else:
            why = reason(now)
        if recovery and not why and hp >= goal:
            why = f"已达到目标 {goal}。"
    summary = f"{_LABEL[op]}已核实 {done}/{count} 回合。"
    if recovery:
        summary += f"生命值 {initial} → {hp}/{maximum}（最近核实）。"
        why = why or f"已到回合上限，尚未达到目标 {goal}。"
    return summary + why
