"""Shared fallback for a single spoken request with explicit, typed arguments."""

import json
import math
import re
from pathlib import Path

import intents

LABELS = [
    "reject",
    "wait",
    "search",
    "around",
    "inventory",
    "gear",
    "look",
    "sack_contents",
    "takeoff",
    "wear",
    "drop_some",
    "pickup_some",
    "stash_some",
    "retrieve_some",
]
MODEL = Path(__file__).resolve().parent / ".local/round54/model/model.json"
INDIRECT = re.compile(
    r"[不没别莫否吗么呢谁哪几或他她它若假说劝猜想]过|怎么|如果|可能|要是|是否|会不会|"
    r"以后|等会|刚才|刚刚|下次|已经|考虑|上次|之前|之后|应该|也许|为什么|暂时|"
    r"有人|队友|朋友|刚|试试|如何|的话|想知道|以为|再|然后|接着|先不|过会|怎样|怎么样|"
    r"[不没别莫否吗呢谁哪几或他她它若假说劝猜]|什么用|为啥|么$|可以么|的话|将来|怎么|怎样"
)


def features(text):
    s = "^" + text + "$"
    result = {s[i : i + n] for n in (1, 2, 3) for i in range(len(s) - n + 1)}
    if INDIRECT.search(text):
        result.add(":indirect")
    return result


def load(path=MODEL):
    data = json.loads(path.read_text())
    weights, threshold = data["weights"], data["threshold"]
    if (
        data["labels"] != LABELS
        or not 0.5 <= threshold <= 1
        or not weights
        or not all(
            len(row) == len(LABELS) and all(math.isfinite(v) for v in row)
            for row in weights.values()
        )
    ):
        raise ValueError("Invalid action classifier")

    def predict(text):
        rows = [weights[f] for f in sorted(features(text)) if f in weights]
        if not rows:
            return "reject", 0.0
        logits = list(map(sum, zip(*rows)))
        high = max(logits)
        return LABELS[logits.index(high)], 1 / sum(math.exp(x - high) for x in logits)

    predict.threshold = threshold
    return predict


# Reject unparsed qualifiers and different units, even at high model confidence.
FOOD = {
    "口粮": "份",
    "苹果": "个",
    "胡萝卜": "根",
    "橙子": "个",
    "香蕉": "根",
    "煎饼": "张",
}
ARMOR = ("软呢帽", "皮夹克", "皮手套", "皮甲", "长靴", "短靴", "皮帽", "长袍")
NOUN = re.compile("|".join((*FOOD, *ARMOR)))
NUMBER = re.compile(intents._NUM + r"(个回合|回合|轮|次|遍|份|个|根|张)")
# These words may surround one verb and its arguments. Do not remove arbitrary text.
FILL = """
我 你 咱们 咱 帮忙 帮 替 给 麻烦 请 劳驾 赶紧 快点 现在 先 就 只 直接 只想 想 要 让
这 那 把 将 的 吧 呀 呗 啊 啦 好了 就好 就行 行了 好 就可以 一下 下 上 了 起来 来 回去 回 到 在 着
这里 这儿 这地方 原地 就地 仔细 仔仔细细 好好 干 看看
"""
WORN = "头上 身上 穿着 戴着 戴的 穿的 顶 件 双 掉 重新"
FLOOR = "脚下 脚边 脚底下 地面 地上"
BAG = "从 往 麻袋 随身 里头 里面 里 背的 背着 只 进 出"
VERBS = {
    "wait": "等待 等 待 耗 歇",
    "search": "搜索 搜寻 搜查 搜 找找 找",
    "takeoff": "脱 摘 取下 拿下",
    "wear": "穿 戴",
    "drop_some": "放 搁 撂 丢 扔",
    "pickup_some": "捡 拾取 拾 收 拿",
    "stash_some": "放 塞 存 装 收",
    "retrieve_some": "掏 取 拿",
}
VIEWS = {
    "look": "脚下|脚边|脚底|地面|地上|低头",
    "around": "周围|四周|附近|周边|身边",
    "inventory": "背包|随身|物品栏|包裹|行囊|包里",
    "sack_contents": "麻袋",
    "gear": "装备|穿|戴",
}


def tokenize(op):
    extra = ""
    if op in ("takeoff", "wear"):
        extra = WORN
    if op.endswith("_some"):
        extra = BAG if op in ("stash_some", "retrieve_some") else FLOOR
    words = set((FILL + " " + extra + " " + VERBS[op] + " @ #").split())
    return re.compile("|".join(sorted(words, key=lambda x: (-len(x), x))))


LEX = {op: tokenize(op) for op in VERBS}


def typed(text):
    if len(text) > 48 or not re.fullmatch(r"[\u3400-\u9fff0-9]+[。！!]?", text):
        return
    text = text.rstrip("。！!")
    if INDIRECT.search(text):
        return
    names = NOUN.findall(text)
    nums = NUMBER.findall(text)
    if len(names) > 1 or len(nums) > 1:
        return
    if nums:
        value, unit = nums[0]
        if (
            value.startswith("0")
            or ("两" in value and value != "两")
            or not (count := intents._repeat("wait", value).get("count"))
        ):
            return
    else:
        count, unit = None, ""
    return (
        NOUN.sub("@", NUMBER.sub(r"#\2", text)),
        names[0] if names else "",
        count,
        unit,
    )


def bind(op, args):
    text, name, count, unit = args
    if op in VIEWS:
        if name or count or not re.search(VIEWS[op], text):
            return
        if re.search(
            r"拿|取|穿上|戴上|丢|走|扔|搬|换|搜|捡|藏|存|交|脱|摘|吃|喝|扔|锁|挪|施|扔|放下|塞|等|开门",
            text,
        ):
            return
        return dict(op=op)
    if op not in LEX:
        return
    # One verb only. The classifier may never add, remove or change a count.
    line = text.replace("#" + unit, "#") if count else text
    tokens = LEX[op].findall(line)
    if "".join(tokens) != line or sum(w in VERBS[op].split() for w in tokens) != 1:
        return
    if op in ("wait", "search"):
        units = ("轮", "回合", "个回合") if op == "wait" else ("遍", "次")
        if not name and unit in units:
            return dict(op=op, count=count)
    elif op in ("wear", "takeoff"):
        if name in ARMOR and not count:
            return dict(op=op, target=name)
    elif name in FOOD and unit == FOOD[name]:
        if op in ("stash_some", "retrieve_some") and text.count("麻袋") != 1:
            return
        if op == "pickup_some" and not re.search(
            r"地上|地面|脚下|脚边|脚底|捡|拾", text
        ):
            return
        if op == "drop_some" and not re.search(
            r"地上|地面|脚下|脚边|脚底|放下|扔下|丢下|搁下|撂下", text
        ):
            return
        plan = dict(op=op, target=name, count=count)
        if op == "pickup_some":
            plan["ground"] = True
        return plan


def recover(text, prior, clock, model):
    old = prior["op"]
    repair = old in ("wear", "takeoff")
    if not repair and old not in ("unknown", "info", "unsafe"):
        return
    if set(prior).difference({"op", "target", "ground_error", "portion_error"}):
        return
    args = clock.measure("parse_ms", typed, text)
    if not args:
        return
    try:
        label, p = clock.measure("model_ms", model, args[0])
    except Exception:
        return
    if not model.threshold <= p <= 1:
        return
    if repair and (old != label or args[1] == prior.get("target")):
        return
    if old == "info" and label not in VIEWS:
        return
    if plan := clock.measure("parse_ms", bind, label, args):
        return dict(plan, spoken_action=True)
