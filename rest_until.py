"""Read a single request to wait for a visible hit point target."""

import re
import unicodedata

import intents

HINT = (
    "没有执行。请说明目标，例如「原地休息到满血」或「最多等五回合，血量回到12就停」。"
)
_TRIGGER = re.compile(r"休息|歇|等(?!级)|搜")
_HP = re.compile(r"血|生命值|hp", re.I)
_PREFIX = (
    r"(?:(?:我)?受伤了,)?(?:请你?|帮我|帮忙|麻烦你?|请帮我|我想|先)?(?:在?原地|就地)?"
)
_WAIT = r"(?:等(?:待)?|休息|歇)"
_LIMIT = rf"(?P<limit>{intents._NUM})(?:个?回合|轮)"
_TICKS = rf"(?:最多|至多)?{_WAIT}{_LIMIT}"
_END = rf"(?:最多|至多){_WAIT}?{_LIMIT}"
_POINTS = r"(?:血量?|生命值|hp)"
_FULL = rf"(?:(?:恢复|回)?满血|回血回满|{_POINTS}(?:恢复|回)?(?:全)?满)"
_NUMBER = r"[1-9][0-9]{0,2}|[一二两三四五六七八九十]{1,3}"
_GOAL = (
    rf"(?:(?P<full>{_FULL})|{_POINTS}(?:回到|恢复到|达到|到)(?P<after>{_NUMBER})点?"
    rf"|(?P<before>{_NUMBER})点血)"
)
_STOP = rf"{_GOAL}了?就?(?:停(?:下来?)?|停止)"
_REQUEST = rf"{_WAIT}(?:直到|到|我回到){_GOAL}(?:为止)?"
_GUARD = re.compile(
    r"(?:^(?:有|看到|遇到|发现)怪物?就停,|,(?:有|看到|遇到|发现)怪物?就停$)"
)
_UNSPECIFIED = re.compile(r"喝(?:点|一?瓶)?药(?:水)?(?:把血(?:回|补)满|回满血|回血)")
_SPLIT_NUMBER = re.compile(r"[0-9一二两三四五六七八九十] +[0-9一二两三四五六七八九十]")
_FORMS = tuple(
    re.compile(_PREFIX + body + r"(?:吧|呗)?")
    for body in (
        rf"{_REQUEST}(?:,?{_END})?",
        rf"等(?={_POINTS}){_GOAL}(?:,?{_END})?",
        rf"{_WAIT}(?:一会儿?)?,?{_STOP}(?:,{_END})?",
        rf"(?:最多|至多){_LIMIT},{_REQUEST}",
        rf"{_TICKS},?{_STOP}",
        rf"{_STOP},?(?:原地)?{_TICKS}",
    )
)


def explicit(text):
    denied = dict(op="unsafe", watch_error=True, rest_error=True)
    if _UNSPECIFIED.search(text):
        return denied
    if not _TRIGGER.search(text) or not _HP.search(text):
        return None
    if not re.search(
        r"满|恢复到|回到|达到|点血|血.{0,8}停|到.{0,6}(?:点|血)|(?:hp|生命值)到",
        text,
        re.I,
    ):
        return None
    if not text.isprintable() or len(text) > 80:
        return denied
    s = unicodedata.normalize("NFKC", text).lower()
    if _SPLIT_NUMBER.search(s):
        return denied
    s = s.replace(" ", "").rstrip("。!")
    # Only an explicit additional stop at either end can be omitted.
    s = _GUARD.sub("", s, count=1)
    for form in _FORMS:
        match = form.fullmatch(s)
        if not match:
            continue
        limit = match.groupdict().get("limit") or "20"
        if "两" in limit and limit != "两":
            return denied
        target = "full"
        if not match["full"]:
            number = match["before"] or match["after"]
            if number.isdecimal():
                target = int(number)
            elif number == "两":
                target = 2
            elif number in intents._NUMBERS:
                target = intents._NUMBERS.index(number)
            else:
                return denied
        plan = intents._repeat("wait", limit, watch=True, hp_goal=target)
        return plan if plan["op"] == "wait" else denied
    return denied


def target(plan, frame):
    goal = plan.get("hp_goal")
    return frame.stats["maxhp"] if goal == "full" else goal


def check(plan, frame):
    goal = target(plan, frame)
    hp, maximum = frame.stats["hp"], frame.stats["maxhp"]
    if plan["op"] != "wait" or type(goal) is not int or not 1 <= goal <= maximum:
        return f"目标超出当前生命值范围 1 到 {maximum}。没有等待。"
    if hp >= goal:
        return f"当前生命值 {hp}/{maximum}，已达到目标 {goal}。没有等待。"
    return ""


# A single actor, a stationary action and an explicit full-health endpoint.
# Consume the entire utterance even when it contains a comma.
_PLACE = r"(?:(?:就|先)?(?:在这(?:儿|里)?|在原处|在?原地|就地|待在原地|站在原地|站在这里|站着|停在这里|停这儿))"
_ACTOR = r"(?:(?:咱们?|我想|我得|现在|这回|请|麻烦|给我|帮我|替我|让我|让角色|让人物|就让角色|麻烦(?:帮我|让角色))?先?就?)"
_REST = r"(?:歇(?:着|一歇|一会儿?|会儿?)?|缓(?:缓|口气|一缓)?|喘口气|休(?:息|整)(?:一下)?|静养|挂机|等着?|停下来喘口气)"
_ENDPOINT = r"(?:满血|回满血|恢复到满血|回到满血|(?:把)?(?:血[量条]?|hp|生命值)(?:回|养|补|恢复|全)?满)"
_SPOKEN = re.compile(
    rf"(?:(?:我掉血了|先别动|待着别动|别往前走了),)?{_ACTOR}"
    rf"(?:(?:{_PLACE})?{_REST},?(?:直到|至|到|让|等到|等|我)?"
    rf"|(?:{_PLACE})?(?:不动|别动|站着),?(?:等到|等|直到)"
    rf"|{_PLACE},?(?:等到|等|把|直到|(?=回满血))"
    rf"|在这儿?待会儿,|就这么站着(?=回满血))"
    rf"{_ENDPOINT}了?(?:就停|就好|就行|为止|好了|再说)?[啊吧呗]?"
)


def spoken(text):
    if (
        "满" not in text
        or not _HP.search(text)
        or len(text) > 60
        or not text.isprintable()
    ):
        return None
    s = unicodedata.normalize("NFKC", text).lower().replace(" ", "").rstrip("。!")
    # A completed event and a future plan are both unsafe to replay.
    if s.startswith("待会儿") or (
        s.endswith(("满血了", "满了"))
        and not s.startswith(("我得", "我想", "帮我", "请", "给我", "麻烦"))
        and not re.search(r"(?:缓|歇|等)到(?:血条?|血量|hp|生命值)满了$", s)
    ):
        return None
    if _SPOKEN.fullmatch(s):
        return dict(op="wait", watch=True, hp_goal="full", count=20)
    return None


def parse(text):
    plan = explicit(text)
    if plan and not plan.get("rest_error"):
        return plan
    return spoken(text) or plan
