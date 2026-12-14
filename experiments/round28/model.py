"""Two scores share a single pass over quantized character features."""

import json
import math
import re
from pathlib import Path

import howto
import key_help
from experiments.round15.head import ngrams, normalize, valid

OUT = Path(__file__).resolve().parents[2] / ".local/round28/model"
WEIGHTS = OUT / "dual.json"
VERSION = "guide-dual-v2"
SIGNALS = tuple(
    re.compile(p)
    for p in (
        r"(?<!不)(?:知道|清楚|懂|明白|学会|熟悉|听懂)|已经会",
        r"说过|讲过|教过|问过|提过|解释过|说了|教了|讲了|重复|演示过|说的",
        r"谁|同学|室友|朋友|[他她]|别人|队友|问你|问我",
        r"宠物|猫|狗|同伴|小马|伙伴|跟班|队友",
        r"避免|撤回|撤销|撤掉|取消|打断|防止|阻止|停止|禁止|退出",
        r"再|接着|随后|之后|跟着|先.+后|同时|然后|又|并且",
        r"能否|是否|是不是|确定|会不会|判断|效果|影响|值得|结果|有用|情况",
        r"说明|资料|详细|详情|信息|价|多少|值|鉴定|记录|新鲜|毒|属性|状态",
        r"袋子|麻袋|口袋里|容器|箱|储物|商人|出售|卖|买|店主|交给|送|分组|分类",
        r"刚玩|刚进|新手|不懂|不会|初次|没记住|忘了|第一次|还不熟|不熟悉|不记得",
        r"命令|操作|指令|输入|打什么|输啥|教教|请教",
    )
)


HINTS = tuple(f"hint{i}" for i in range(len(SIGNALS)))


def features(text, cues):
    yield from ngrams(text, False)
    if cues:
        clean = normalize(text)
        for i, pattern in enumerate(SIGNALS):
            if pattern.search(clean):
                yield HINTS[i]


LABELS = (
    "inventory",
    "look",
    "glance",
    "search",
    "wait",
    "pickup",
    "drop",
    "eat",
    "ascend",
    "descend",
    "save",
    "open",
    "close",
    "move",
)


def read(path=WEIGHTS):
    doc = json.loads(path.read_text())
    if doc["version"] != VERSION or tuple(doc["labels"]) != LABELS:
        raise ValueError("Wrong guide model")
    weights, bias, scale = doc["weights"], doc["bias"], doc["scale"]
    if (
        not isinstance(weights, dict)
        or not weights
        or type(doc.get("cues")) is not bool
        or len(bias) != len(LABELS) + 1
        or not all(math.isfinite(x) and abs(x) < 100 for x in bias)
        or not (0 < scale <= 1)
        or any(
            not isinstance(k, str)
            or not (1 <= len(k) <= 3 or k in HINTS)
            or len(w) != len(bias)
            or any(type(v) is not int or abs(v) > 127 for v in w)
            for k, w in weights.items()
        )
    ):
        raise ValueError("Bad quantized weights")

    def scores(text):
        if not valid(text):
            return "none", 0.0, 0.0
        totals = [0] * len(bias)
        for g in features(text, doc["cues"]):
            if column := weights.get(g):
                for j, x in enumerate(column):
                    totals[j] += x
        values = [b + v * scale for b, v in zip(bias, totals)]
        scope = 1 / (1 + math.exp(-max(-60.0, values.pop())))
        top = max(range(len(values)), key=values.__getitem__)
        confidence = 1 / sum(math.exp(x - values[top]) for x in values)
        return LABELS[top], confidence, scope

    return scores, doc["cutoffs"]


# A nearby landmark is a destination, not a direction through a staircase.
# A container is not necessarily the object of a question.
_INVENTORY_EDIT = re.compile(
    r"排[列序]|整理|归类|按类|分类|分组|更?换|调换|调整|重[排命]|改|拆[开分]|合并|指定|编号"
)
_CONTENT = re.compile(
    r"(?:背包|行囊|物品栏|包裹|包)(?:里|内|中|里面)(?:的)?(?:这|那|一[本封份个]|信|卷|书|武器|食物|苹果|药|钱|口粮)"
)


def unsupported(text, topic):
    if topic == "inventory":
        return bool(_INVENTORY_EDIT.search(text) or _CONTENT.search(text))
    if topic in ("ascend", "descend"):
        return not key_help.TOPICS[topic].search(text)
    return False


# These operations, references and destinations can modify any noun.
_OUTSIDE = re.compile(
    r"问(?:了|过|向)?(?:我|你|[他她]|玩家|人家|新手|谁)|(?:[他她]|有人|大家).{0,4}(?:问|教|懂|会)|"
    r"(?:我|你|[他她]).{0,6}(?:学过|学会|懂了|明白了|教过|记住了)|"
    r"(?:找[到出]?|寻找|前往|走到|去|抵达).{0,8}(?:楼梯|台阶|入口|出口)(?!了)|"
    r"失效|不起作用|没反应|不管用|无效|(?:忘记|忘了|没|未).{0,4}存(?:盘|档|游戏).{0,5}怎么办|"
    r"(?:找|去|到).{0,6}[上下]楼的(?:地方|位置|点)|存档.{0,8}(?:继续|接上)|选择|转移|命名|重设|重置|拆除|标记|鉴定|分配"
)


_RETROSPECTIVE = re.compile(
    r"(?:是|刚才|刚刚|刚|之前).{0,6}(?:怎么|如何|咋).{0,12}(?:的|了)(?:呢|啊|呀|吗|嘛|来着)?[?!。]*$"
)
_DOOR_LOCATION = re.compile(r"门(?:口|边|旁|前|后|外|内|附近)|(?:石头|石块|巨石|岩石)")


def outside(text):
    return bool(
        _INVENTORY_EDIT.search(text)
        or _OUTSIDE.search(text)
        or _RETROSPECTIVE.search(text)
    )


def reject_topic(text, topic):
    if topic in ("open", "close"):
        return bool(_DOOR_LOCATION.search(text))
    return unsupported(text, topic)


def reject_key(text, topic):
    clean = normalize(text)
    return bool(topic and (outside(clean) or reject_topic(clean, topic)))


def load(path=WEIGHTS, *, mode="dual", cutoffs=None):
    scores, cuts = read(path)
    if cutoffs is not None:
        cuts = {**cuts, **cutoffs}
    if mode not in ("dual", "agree", "raw", "safe", "checked"):
        raise ValueError(mode)
    if any(not 0 <= cuts[k] <= 1 for k in ("scope", "topic", "novel")):
        raise ValueError("Invalid thresholds")

    def predict(text):
        if not valid(text) or (mode == "checked" and outside(normalize(text))):
            return "none", 0.0
        label, confidence, scope = scores(text)
        if mode == "raw":
            return label, min(confidence, scope)
        if mode == "checked" and reject_topic(normalize(text), label):
            return "none", 0.0
        if mode == "safe" and unsupported(normalize(text), label):
            return "none", 0.0
        proposed = howto.rules(text)[0]
        # Only an absent rule may be recovered. Conflicting answers are refused.
        novel = (
            proposed == "none"
            and mode in ("dual", "safe", "checked")
            and cuts["novel"] < 1
        )
        if proposed != label and not novel:
            return "none", 0.0
        if scope < cuts["scope"] or confidence < cuts["novel" if novel else "topic"]:
            return "none", 0.0
        return label, min(confidence, scope)

    if mode == "safe":
        predict.reject_key = unsupported
    if mode == "checked":
        predict.reject_key = reject_key
    predict.kind = "dual-" + mode
    predict.threshold = 0.8 if mode == "raw" else 0.0
    return predict
