"""A small character n-gram classifier for absolute edits to a pending quantity.

This module has no access to the game. Both the context and all fields of the
suggested edit must still be checked by the caller, including the reject cutoff.
"""

import json
import math
import re
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / ".local" / "round10" / "micro"
WEIGHTS = OUT / "micro.json"
CLASSES = ("stop", "keep", "move")
SCALE = 1000
VERSION = "quantity-edit-1"
OPS = {f"{op}_{mode}" for op in ("stash", "retrieve", "drop") for mode in ("keep", "some")}
NUMBER = re.compile(r"(?:[0-9]+|[零〇一二两三四五六七八九十]+|俩|仨)[个颗张瓶份块件枚条双根本支卷袋盏粒片]?")
PUNCTUATION = re.compile(r"[\s,、。.!…~]+")
FOREIGN = re.compile("[a-zA-Z]")
# Pool sparse modifiers into a feature shared across wordings. These are
# features with learned weights, not authorization to act on any input.
MODIFIERS = (
    re.compile(r"不(?!对|是|小心)|别(?!的|动)|没|不要|勿|禁止|取消|作罢|拉倒"),
    re.compile(r"如果|要是|假[设如]|万一|假使|条件|的话|除非|可能|也许|大概|万万"),
    re.compile(r"吗|么|呢|啊[?]|[?]|问|还是Q|或|能否|可否|能不能|行不行|多少|几"),
    re.compile(r"听说|听见|[他她人]说|表示|打比方|例如|比如|举例|“|”|「|」"),
    re.compile(r"还要|再(?:看|等|查|走)|然后|接着|顺便|同时|再去|并且|之后"),
    re.compile(r"多(?!的)|少(?!量)|增加|减少|再(?:给我)?[装塞存收放扔丢取拿掏留]|[加减]Q"),
)


LANDMARKS = re.compile(
    r"(?P<K>保留|留|只剩)|(?P<Q>Q)|(?P<I>I)|(?P<R>其余|剩下|余下|剩余|别的|其他|多的)"
    r"|(?P<D>放下|丢|扔|放在地|放地)|(?P<T>取|拿|掏)|(?P<P>装|存|放进|塞|收)"
    r"|(?P<B>麻袋里|袋子里|袋内|袋里|麻袋里面|里面)|(?P<S>身上|背包里|手里|包里|外面)"
)


def surface(text, target):
    """Hide the item identity and the number while preserving their positions."""
    text = unicodedata.normalize("NFKC", text)
    text = PUNCTUATION.sub("", text)
    return NUMBER.sub("Q", text.replace(unicodedata.normalize("NFKC", target), "I"))


def mask_unseen(alphabet):
    """Pool spans unseen in valid edits, such as a second, unrelated item."""
    if not isinstance(alphabet, str) or not 0 < len(alphabet) <= 4096:
        raise ValueError("Invalid quantity classifier alphabet")
    unseen = "[^" + re.escape(alphabet) + "]{2,}"
    expression = re.compile("(?<=Q)" + unseen + "|" + unseen + "(?=保留|[留取拿掏装收存塞放丢扔])")
    return lambda shape: expression.sub("X", shape)


def features(shape, op):
    # The same short edit can have a different meaning in a different question.
    # Use binary features so repetition cannot arbitrarily increase their weight.
    context = "@" + op[0]
    unit = "%" + op.split("_")[1][0]
    sentence = "^" + shape + "$"
    values = ["*", context, unit]
    for j, pattern in enumerate(MODIFIERS):
        if pattern.search(shape):
            values.append("!" + str(j))
    marks = "".join(m.lastgroup for m in LANDMARKS.finditer(shape))
    if "X" in shape:
        values.append("!novel")
    if shape.count("Q") != 1:
        values.append("!amounts")
    if len(values) > 3:
        values.append("!modifier")
    values.extend(("#" + marks, context + "#" + marks, unit + "#" + marks))
    distilled = "^" + marks.replace("I", "") + "$"
    for n in (1, 2, 3):
        for index in range(len(distilled) - n + 1):
            atom = distilled[index : index + n]
            values.extend(("~" + atom, context + "~" + atom))
        for i in range(len(sentence) - n + 1):
            gram = sentence[i : i + n]
            values.append(gram)
            if n <= 2:
                values.append(context + gram)
                values.append(unit + gram)
    return dict.fromkeys(values)


def probabilities(keep, move):
    """Stop is the reference logit. Subtract the largest logit before exponentiation."""
    high = max(0.0, keep, move)
    a, b, c = math.exp(-high), math.exp(keep - high), math.exp(move - high)
    total = a + b + c
    return a / total, b / total, c / total


def classify(weights, shape, op):
    keep = move = 0
    for name in features(shape, op):
        pair = weights.get(name)
        if pair:
            keep += pair[0]
            move += pair[1]
    probs = probabilities(keep / SCALE, move / SCALE)
    winner = max(range(len(CLASSES)), key=probs.__getitem__)
    return CLASSES[winner], probs[winner]


def load(path=WEIGHTS):
    """Return raw (top class, softmax score). Apply predict.threshold separately."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid quantity classifier checkpoint")
    weights, threshold = data.get("weights"), data.get("threshold")
    if (
        data.get("version") != VERSION
        or not isinstance(weights, dict)
        or not weights
        or type(threshold) not in (float, int)
        or not 0.5 <= threshold <= 1.0
        or any(
            not isinstance(pair, list)
            or len(pair) != 2
            or any(type(x) is not int or abs(x) > 1_000_000 for x in pair)
            for pair in weights.values()
        )
    ):
        raise ValueError("Invalid quantity classifier checkpoint")

    mask = mask_unseen(data.get("alphabet"))

    def predict(text, prior):
        if not isinstance(prior, dict) or not isinstance(text, str) or not 0 < len(text) <= 160:
            return "stop", 1.0
        op, target = prior.get("op"), prior.get("target")
        if (
            not isinstance(op, str)
            or op not in OPS
            or type(prior.get("count")) is not int
            or not 1 <= prior["count"] <= 20
            or not isinstance(target, str)
            or not target.strip()
            or len(target) > 160
            or not text.isprintable()
            or FOREIGN.search(unicodedata.normalize("NFKC", text))
        ):
            return "stop", 1.0
        shape = surface(text, target)
        if "Q" not in shape:
            return "stop", 1.0
        return classify(weights, mask(shape), op)

    predict.threshold = threshold
    return predict
