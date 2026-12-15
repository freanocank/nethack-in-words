"""Check the live Options menu before proposing or changing automatic pickup."""

import re

from meals import same_turn
from route_words import stamp

LABEL = {"query": "查询", "on": "开启", "off": "关闭"}
HINT = (
    "可单独说「查看自动拾取状态」「开启自动拾取」或「关闭自动拾取」。只支持全局开关。"
)
LOST = "请先查询自动拾取状态。只有刚切换后才能恢复上一次设置。"
FAILED = "无法核实自动拾取状态。请查看原版设置。"
RESTORE = "恢复刚才的设置"
NAME = r"自动(?:拾取|捡起?|拾起|捡取)(?:东西|物品)?"
LEAD = r"(?:请|麻烦你?|帮我|给我|现在|先|那就|那|我想){0,3}"
QUERY = re.compile(
    rf"{LEAD}(?:(?:查看|看看|检查|查一下){NAME}的?(?:状态|开关)?|(?:我)?(?:现在)?(?:会|是)?{NAME}(?:的|开着|关着|开了|关了|启用了)?吗|{NAME}(?:开了没|关了没|开没开|关没关|有没有打开))"
)
VERBS = {
    "on": r"(?:打开|开启|启用|开起来|开)",
    "off": r"(?:关闭|关掉|关上|停用|禁用|关)",
}
DIRECT = {
    k: re.compile(
        rf"{LEAD}(?:{v}(?:一下)?{NAME}(?:功能)?|把?{NAME}(?:给我)?{v}(?:一下)?)(?:吧|啦)?"
    )
    for k, v in VERBS.items()
}
SHORT = {k: re.compile(rf"{LEAD}{v}(?:一下)?(?:吧|啦)?") for k, v in VERBS.items()}
ROW = re.compile(r"\s*[a-zA-Z] - autopickup\s+\[([ X])\]\s*")
# Experimental fallback. Limit word fragments to global settings vocabulary.
WORDS = "你|我|帮忙|请|麻烦|帮我|给我|这|那个|个|的|现在|目前|一下|再|了|啊|呢|啦|吧|路过|地上|经过|走路|走过|时|东西|物品|功能|选项|开关|开|打开|关|关掉|关上|启用|禁用|开启|关闭|停用|恢复|停|掉|自动|拾取|捡起|拾起|捡|起来|起|来|去|看|查|看下|查看|有没有|还|着|是|生效|没|吗|就|先|让|它|能|想|知道|会|把|别|不想|不需要|不要|不|走|过|路|时候|给|在|次|项|呀|么|停掉|用|需要|是否|瞅|下|什么|状态|重新|有效|踩|到|上|以后|有|没有|自己|想要|候|启|闭|请问|会儿|暂时|要|捡取"
VOCAB = re.compile("|".join(sorted(WORDS.split("|"), key=len, reverse=True)))


def fallback(g, s, clock):
    classify = g.setting_filter
    if not classify or len(s) > 48 or VOCAB.sub("", s.rstrip("?？")):
        return
    try:
        mode, score = clock.measure("model_ms", classify, s)
    except Exception:
        return
    if not (classify.threshold <= score <= 1):
        return
    if (
        mode == "query"
        and re.search(
            r"吗|么|开没|没开|没[有呀啊?？]*$|是否|有没有|是开是关|查|看|会不会|状态", s
        )
        and not re.search(
            "别|不要|不用|不想|不需要|让它|把|给我|启用.*吗|禁用.*吗|要.*自动", s
        )
    ):
        return mode
    if re.search(
        r"[?？吗呢么]|没|查|看|知道|会|是|状态|能不能|是否|要不|还|怎么|之后", s
    ):
        return
    if "别" in s or "不" in s:
        if mode == "off" and re.fullmatch(
            rf"(?:我|先|请|这次|帮我|走路|路过|物品|时|的时候|现在)*(?:别|不用|不想|不需要|不要)再?(?:给我)?{NAME}(?:了|啦|吧)?",
            s,
        ):
            return mode
        return
    s = s.replace("开关", "")
    if "再" in s or re.search(r"自动(?:捡|拾).*自动(?:捡|拾)", s):
        return
    if mode == "on" and re.search("开|启用|恢复", s) and not re.search("关|停|禁", s):
        return mode
    if (
        mode == "off"
        and re.search("关|禁用|停", s)
        and not re.search("开|启用|恢复", s)
    ):
        return mode


def active(g):
    f = g.setting_focus
    if f and g.frame.mode == "play" and not g.pending and stamp(g.frame) == f["stamp"]:
        return f


def shortcut(g):
    if f := active(g):
        if f["undo"] is not None:
            return RESTORE
        return "关闭自动拾取" if f["on"] else "开启自动拾取"
    return ""


def recognize(g, text, clock):
    s = text.replace(" ", "").rstrip("。！!")
    if not s or g.frame.mode != "play" or g.pending:
        return
    focus = active(g)
    mode = None
    relative = False
    model = False
    if re.search(r"(?:自动(?:捡|拾)|自己捡起)", s):
        if len(s) <= 64 and QUERY.fullmatch(s.rstrip("?？")):
            mode = "query"
        elif len(s) <= 64 and re.fullmatch(
            rf"(?:地上的东西)?先?(?:别|不要){NAME}了?", s
        ):
            mode = "off"
        elif len(s) <= 64:
            mode = next((k for k, p in DIRECT.items() if p.fullmatch(s)), None)
            if not mode:
                mode = fallback(g, s, clock)
                model = bool(mode)
        if not mode:
            return dict(op="unsafe", setting_error=HINT)
    elif re.fullmatch(r"(?:还是|先)?(?:恢复刚才的设置|恢复原设置|改回原样)吧?", s):
        if not focus or focus["undo"] is None:
            return dict(op="unsafe", setting_error=LOST)
        relative = True
        mode = "on" if focus["undo"] else "off"
    elif focus:
        relative = True
        if re.fullmatch(
            r"(?:现在|那现在)?(?:开着吗|关着吗|开了吗|关了吗)|那现在呢", s.rstrip("?？")
        ):
            mode = "query"
        else:
            mode = next((k for k, p in SHORT.items() if p.fullmatch(s)), None)
    if mode:
        return dict(
            op="autopickup",
            target=LABEL[mode],
            setting_reference=relative,
            setting_model=model,
        )


def unchanged(before, after):
    return (
        after.mode == "play"
        and (before.x, before.y) == (after.x, after.y)
        and same_turn(before, after)
    )


def read(g):
    before = g.frame
    if before.mode != "play":
        return
    page = g.press("O")
    if page.mode != "menu" or page.message != "Options":
        return
    rows = [m[1] for line in page.rows if (m := ROW.fullmatch(line))]
    if unchanged(before, g.press("\x1b")) and len(rows) == 1:
        return rows[0] == "X"


def label(on):
    return LABEL["on" if on else "off"]


def remember(g, on, undo):
    g.setting_focus = dict(stamp=stamp(g.frame), on=on, undo=undo)


def offer(g, intent):
    focus = active(g)
    want = intent.get("target")
    if want not in LABEL.values() or (intent.get("setting_reference") and not focus):
        return LOST
    on = read(g)
    if on is None:
        return FAILED
    status = f"自动拾取已{label(on)}。"
    if focus and focus["on"] != on and intent.get("setting_reference"):
        return status + "设置已变化，请重新指定。"
    if want in (LABEL["query"], label(on)):
        remember(g, on, focus["undo"] if focus and focus["on"] == on else None)
        return status + ("普通移动时按原版筛选拾取。" if on else "仍可手动拾取。")
    g.ask("confirm", dict(intent, was=on))
    summary = f"自动拾取 · {label(on)} → {want}"
    g.pending["setting_summary"] = summary
    return summary + "。影响之后的普通移动，不会立刻捡脚下的东西。确定吗？"


def confirm(g, question, text):
    if text not in ("确定", "确认"):
        return "已取消，没有切换自动拾取。"
    plan = question["intent"]
    g.intent, g.source = plan, "确认"
    old = plan["was"]
    if read(g) is not old or plan["target"] != label(not old):
        return "未能核对原设置，没有切换。请重新查询自动拾取。"
    before = g.frame
    result = g.press("@")
    g.native = result.message
    if not unchanged(before, result) or read(g) is not (not old):
        return "已发送一次切换键，未能确认结果。" + FAILED
    remember(g, not old, old)
    return f"自动拾取已{label(not old)}。可以说「{RESTORE}」。"
