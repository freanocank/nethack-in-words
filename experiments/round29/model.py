"""Distinguish a preceding observation from an explicit, self-contained question."""

import json
import re
from pathlib import Path

import howto
from experiments.round28 import model as old

OUT = Path(__file__).resolve().parents[2] / ".local/round29/model"
WEIGHTS = OUT / "dual.json"
LIMITS = OUT / "policy.json"

# Keep the full utterance for corrections, reported speech, conditions and
# references. Only drop a completed observation with a new explicit question.
_OBSERVATION = re.compile(
    r"了[啊呀啦呢]?$|^(?:我|角色|人|人物)?(?:就|正|现在|已经)?(?:站|停|靠|在|待|位于|走到|来到|挨着|看到|看见|走上|走进|刚刚|刚才|刚|已经)"
)
_DEPENDENT = re.compile(
    r"[?？!！;；:“”「」\"']|的话|如果|假[如设]|要是|要不|除非|等到|想|希望|不要|还没|不[会要用行]|"
    r"别|先|再|应该|还是|叫|喊|说|问|知道|清楚|明白|教|听|解释|记得|觉得|理解|懂|学|告诉|[他她]|"
    r"刚好|似乎|好像|故障|失败|没法|可是|但是|比如|例如|能否|这时|原来|接下来"
)
_BOUNDARY = re.compile(r"[,，。]")
_GUARD = re.compile(
    r"半(?:数|堆|组|份|个|袋)|一半|部分|指定数量|几份|分成|分几|拆分|"
    r"(?:我|你|[他她])(?:已经|很|都|大概)?(?:清楚|明白|记得|知道|学会了)(?:怎么|如何|怎样|咋)|"
    r"状态|状况|身体|生命值|受伤|能否|会不会|工具|解锁|撬|砸|强行|怎么才能知道"
)


def focus(text):
    parts = _BOUNDARY.split(text)
    if len(parts) != 2:
        return text
    scene, query = (s.strip() for s in parts)
    if (
        not _OBSERVATION.search(scene)
        or _DEPENDENT.search(scene)
        or howto.question(scene)
        or not howto.live_candidate(query)
        or howto.rules(query)[0] == "none"
        or re.search(r"它|那个|这(?:个|件|种)|这样|那里|接着|继续|该怎么办|刚才", query)
    ):
        return text
    return query


def blocked(text):
    clean = old.normalize(text)
    return old.outside(clean) or bool(_GUARD.search(clean))


def load(path=WEIGHTS, *, limits=None, use_focus=True):
    if limits is None:
        limits = json.loads(LIMITS.read_text())
    if (
        not isinstance(limits, dict)
        or set(limits) != {"scope", "topic", "novel"}
        or any(type(v) not in (int, float) or not 0 < v <= 1 for v in limits.values())
    ):
        raise ValueError("Invalid guide cutoffs")
    predict = old.load(path, mode="checked", cutoffs=limits)

    def classify(text):
        if not old.valid(text) or blocked(text):
            return "none", 0.0
        return predict(focus(text) if use_focus else text)

    classify.kind = "context" if use_focus else "context-full"
    classify.threshold = 0.0
    classify.reject_key = old.reject_key
    if use_focus:
        classify.direction_text = focus
    return classify


# Apply these guards on the full sentence, including its background, before
# trying a shorter question. Preserve the original policy fit for comparison.
_UNSUPPORTED = re.compile(
    r"放大|缩小|缩放|负重|载重|承重|效果|失灵|没发现|没有发现|无效|没想|不打算|不是要|不想学|"
    r"找回|找不回|找不到了|丢失|不见|存(?:盘|档)前|还原|重来|之前的进度|上次的进度|"
    r"(?:开|关|消除|去掉|关闭|取消).{0,12}(?:提示|显示|声音|设置|选项)|"
    r"(?:还|始终|一直|根本|反复|多次|总是|好几次).{0,6}(?:没有|没|不行)|"
    r"查.{0,8}(?:剩余|多少|数量)|只(?:拿|捡|放下|取)|不存(?:盘|档|储)?(?:就)?退出"
)


def reviewed(*, fallback=False):
    primary = load()
    second = old.load(mode="checked") if fallback else None

    def answer(text):
        if not old.valid(text) or _UNSUPPORTED.search(old.normalize(text)):
            return "none", 0.0
        label, p = primary(text)
        if label != "none" or second is None or blocked(text):
            return label, p
        # A rejected prediction cannot license guessing another object. Only
        # consult the older classifier for a named, unambiguous lexical topic.
        query = focus(text)
        topic = howto.rules(query)[0]
        if topic == "none":
            return "none", 0.0
        label, p = second(text)
        return (label, p) if label == topic else ("none", 0.0)

    answer.kind = "context-backup" if fallback else "context-reviewed"
    answer.threshold = 0.0
    answer.direction_text = focus
    answer.reject_key = old.reject_key
    return answer


# The wait binding covers one turn. The look card explains how to enter
# cursor mode, not how to control an existing selection.
_WHILE_LOOKING = re.compile(
    r"光标.{0,12}(?:跳|回|复位|返回|重置|退出|停住|固定|加速|速度|取消|恢复)|"
    r"(?:正在|已经)?远看(?:中|时|的时候|状态|模式|界面)|(?:回到|返回|重置|加速|退出|取消).{0,6}光标"
)
_MULTIPLE = re.compile(
    r"(?:[0-9]{2,}|[02-9两二三四五六七八九十百千多几数半]+)(?:个)?(?:回合|步|轮|次)|"
    r"(?:等|休息|等待).{0,5}(?:到|为止|多久|多长)|一口气|连着|连续|重复|不停|快进"
)


_DISTANCE = re.compile(
    r"(?:[0-9]{2,}|[02-9两二三四五六七八九十百千多几数半]+)(?:个)?格"
)


def unavailable(clean, topic):
    if topic == "glance":
        return bool(_WHILE_LOOKING.search(clean))
    if topic in ("open", "close") and re.search("密门|暗门|隐藏|隐形|机关", clean):
        return True
    if topic in ("move", "wait", "search", "open", "close"):
        question = focus(clean)
        # "two squares away" can describe a monster while waiting one turn.
        return bool(
            _MULTIPLE.search(question)
            or (topic in ("move", "open", "close") and _DISTANCE.search(question))
        )
    return False


def reject_key(text, topic):
    clean = old.normalize(text)
    return old.reject_key(text, topic) or unavailable(clean, topic)


def single():
    classify = reviewed()

    def answer(text):
        if not old.valid(text):
            return "none", 0.0
        clean = old.normalize(text)
        if _WHILE_LOOKING.search(clean):
            return "none", 0.0
        topic, p = classify(text)
        if unavailable(clean, topic):
            return "none", 0.0
        return topic, p

    answer.kind = "context-single"
    answer.threshold = 0.0
    answer.direction_text = focus
    answer.reject_key = reject_key
    return answer
