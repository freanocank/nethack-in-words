"""Extract one numeric operation before asking if this is an immediate request."""

import re
import unicodedata

import intents
import walk_edits
import walk_spoken

_NUMBER = re.compile(intents._NUM + r"(?:小?步|个?格子?)")
_HALF = re.compile("减半|走(?:到)?一半|走半程")
_ALL = re.compile("走完|走到底|走到(?:原定)?终点|走到头")
_MORE = re.compile("多|加|增|添|延长|调高|扩大|扩到")
_LESS = re.compile("少|减|缩|扣|调低")
_TO = re.compile("(?:到|至|为|成|定在)$")
_SET = re.compile("走|迈|挪|前进|移动|改|换|设|调|定|最多|只要|仅|总共")
_OTHER = re.compile(
    r"[^\u4e00-\u9fff0-9]|"
    r"别|不(?!对)|没|莫|甭|取消|禁止|放弃|作废|确认|确定|算了|撤|"
    r"向[上下后]|往[上下后]|左|右|东|西|南|北|退|倒|转|回头|后走|"
    r"门|怪|宠物|楼|搜索?|捡|拿|吃|喝|放下|存|等|回合|再去|然后|接着|顺便|同时|或者?|"
    r"每|各|第|留|剩下[0-9一二两三四五六七八九十]|至少|以内|以上|几|大概|约|将近|多远|还差|前面|"
    r"如果|要是|除非|万一|假如|的话|问|怎么|为何|为什么|是否|能否|吗|么|呢|啥|什么|"
    r"告诉|听说|说过|他说|她说|别人|有人|提醒|建议|翻译|预览|演示|解释|显示|"
    r"上[次回把局轮]|刚|之前|以前|曾经|当时|原来|本来|原本|以前|昨天|已经|过去|先前|从前|起初|"
    r"以为|记得|回想|说|想知道|以后|下次|待会|稍后|[走迈挪减加]了|[走迈挪]过|"
    r"能|可以|似乎|看起|也许|感觉|好像|明明|可能|打算|计划|应该|只要|觉得|看来"
)


# Finite endings disallow appending another action or a consequence to a count.
_END = re.compile(
    r"(?:就(?:够了?|好|行了?|成|可以了?|停下?|收住|得了)|即可|好了|得了|试试(?:看)?|看看|试试看)?"
    r"(?:吧|啦|呗|呀|啊)?"
)


def extract(text, guarded=True):
    if not text.isprintable() or len(text) > 40:
        return None
    s = unicodedata.normalize("NFKC", text).rstrip("。!")
    if walk_edits._SPLIT.search(s):
        return None
    s = s.replace(" ", "")
    if guarded and _OTHER.search(s):
        return None
    matches = list(_NUMBER.finditer(s))
    half, all_steps = _HALF.search(s), _ALL.search(s)
    if len(matches) + bool(half) + bool(all_steps) != 1:
        return None
    if not matches:
        span = half or all_steps
        rest = s[: span.start()]
        if guarded and not re.fullmatch(
            r"(?:它|这段路?|剩下的路线|这条路|全程|整段)?" + _END.pattern,
            s[span.end() :],
        ):
            return None
        if not guarded:
            rest += s[span.end() :]
        if re.search(intents._NUM, rest) or _MORE.search(rest) or _LESS.search(rest):
            return None
        return ("half" if half else "all"), 0
    m = matches[0]
    prefix, suffix = s[: m.start()], s[m.end() :]
    if guarded and not _END.fullmatch(suffix):
        return None
    if (
        re.search(intents._NUM, prefix + suffix)
        or _MORE.search(suffix)
        or _LESS.search(suffix)
    ):
        return None
    value = m[1]
    if value.startswith("0") or ("两" in value and value != "两"):
        return None
    n = intents._repeat("move", value).get("count")
    if not n or not prefix and not re.match("就(?:够|行|好|成)", suffix):
        return None
    prefix = re.sub("最多|至多", "限", prefix)
    more, less = bool(_MORE.search(prefix)), bool(_LESS.search(prefix))
    if more and less:
        return None
    if more or less:
        if _TO.search(prefix):
            return ("raise_to" if more else "lower_to"), n
        return ("more" if more else "less"), n
    if _SET.search(prefix) or "限" in prefix or not prefix:
        return "move", n
    return None


def classify(text, score, clock, mode, exact=walk_edits.parse):
    edit = exact(text)
    if edit:
        return edit
    if mode.startswith("spoken"):
        normalized = walk_spoken.parse(text)
        if normalized or mode != "spoken_frozen":
            return normalized
    proposed = extract(text, guarded=not mode.endswith("_open"))
    if not proposed or mode in ("slots", "slots_open"):
        return proposed
    confidence = clock.measure("model_ms", score, text)
    if 0.5 <= score.threshold <= confidence <= 1:
        return proposed
    return None
