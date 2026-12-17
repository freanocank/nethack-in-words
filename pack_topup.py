"""Take a verified food deficit from the player's square, subject to confirmation."""

import json
import math
import re
from pathlib import Path

import ground_dialogue
import ground_pickup as pile
import inventory
import paired_edit
import portions
import stock_goal

HINT = "请指定背包最终要有多少，例如「从脚下把背包里的口粮补到两份」。没有拾取。"
FLOOR = re.compile("地面上?|地上|脚下")
PACK = re.compile("背包里?|身上|手上|手里|手头")
GOAL = re.compile(
    "补到|补齐|补足|添到|凑齐|凑到|凑足|凑够|最终|最后|总数|合计|总共|一共|正好|刚好|合起来|加起来|为止"
)
PICK = re.compile("捡完|拾完|拿完|拾取|拾起|捡起|捡到|拿到|捡|拿|拾|拣")
WORDS = re.compile(
    "|".join(
        sorted(
            set(
                stock_goal.WORDS
                + "从 用 改为 拾 只 V F P I Q 一些 点 些 补齐 添到 刚好 已有 原本 最终 留在 就行了".split()
            ),
            key=len,
            reverse=True,
        )
    )
)
DIRECT = re.compile(
    r"(?:改成|改为)?(?:(?:从|用)F的?I?)?把?P的?I?(?:补到|凑够|补足|补齐)QI?(?:就行|吧)?"
)


def light(path):
    from experiments.round15.head import ngrams

    params = json.loads(Path(path).read_text())
    weights = params["weights"]
    if (
        params["version"] != "pack-top-up-v1"
        or not 0.5 <= params["threshold"] <= 1
        or not weights
        or not math.isfinite(params["bias"])
        or not all(map(math.isfinite, weights.values()))
    ):
        raise ValueError("Invalid pack goal classifier")

    def predict(text):
        z = params["bias"] + sum(weights.get(t, 0) for t in ngrams(text, False))
        return "total", 1 / (1 + math.exp(-max(-60, min(z, 60))))

    predict.threshold = params["threshold"]
    return predict


def parse(text, prior=None):
    s = portions.compact(text)
    if not PACK.search(s) or not GOAL.search(s):
        return
    if not prior and (
        not FLOOR.search(s)
        or re.search("从(?:我)?(?:背包|身上|手里)|放下|丢|扔|放到地|放到脚", s)
    ):
        return
    if not portions._AMOUNT.search(s):
        return
    if (
        len(text) > 72
        or not text.isprintable()
        or portions._NUM_GAP.search(text)
        or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s)
    ):
        return False
    nouns = portions._NOUN.findall(s)
    name = prior if prior else nouns[0] if nouns else None
    quantities = list(portions._AMOUNT.finditer(s))
    if (
        name not in paired_edit.UNIT
        or (nouns and nouns != [name])
        or len(quantities) != 1
        or quantities[0][0][-1] not in paired_edit.UNIT[name]
    ):
        return False
    shape = FLOOR.sub(
        "F", PACK.sub("P", portions._AMOUNT.sub("Q", s).replace(name, "I"))
    )
    if shape.count("P") != 1 or shape.count("F") > 1 or "Q" not in shape:
        return False
    if "F" in shape and not re.search(
        r"从F|用F的?|拿F|捡(?:点|些|起)?F|拾(?:取|起)?F|F的I(?:捡|拿|拾)", shape
    ):
        return False
    if re.search(
        "从P|用P|Q.*P|Q.*(?:捡|拿|拾|拣)|留在F|到F|捡(?:起|走)?Q|再|还差", shape
    ):
        return False
    shape = PICK.sub("V", shape)
    if (
        "VQ" in shape
        or WORDS.sub("", shape)
        or not re.search(
            "补|凑|添|想|要|得|改|只|到|就行|就好|够了|才对|让|为止|给我|请", shape
        )
    ):
        return False
    if re.search("已有|原有|原先|原来|原本|现在|已经|本来", shape) and not re.search(
        "算上|也算|加上", shape
    ):
        return False
    if "加上" in shape and not re.search(
        "加上(?:已有|原有|原先|原来|原本|现在|已经|本来)", shape
    ):
        return False
    return name, portions.quantity(quantities[0]), bool(DIRECT.fullmatch(shape))


def recognize(game, text, clock, prior=None):
    parsed = clock.measure("parse_ms", parse, text, prior)
    if parsed is None:
        return
    if parsed:
        name, total, direct = parsed
        plan = dict(op="inspect", target=name, pack_goal=total)
        if direct:
            return plan
        model = game.pack_edit_filter if prior else game.pack_goal_filter
        if model:
            try:
                label, p = clock.measure("model_ms", model, stock_goal.mask(text))
                if label == "total" and model.threshold <= p <= 1:
                    return dict(plan, pack_model=True)
            except Exception:
                pass
    return dict(
        op="unsafe",
        stock_error=HINT,
        goal_error=True,
        pack_model=bool(clock.ms["model_ms"]),
    )


def carried(game, target):
    return sum(i["count"] for i in inventory.candidates(game.items, "inspect", target))


def offer(game, plan, question=None):
    before = game.frame
    if (
        game.native_menu
        or before.mode != "play"
        or before.stats.get("effects") != ""
        or not before.stats.get("turn")
        or (
            question
            and ground_dialogue.stamp(before) != (question["at"], question["pets"])
        )
        or not game.refresh()
        or not pile._same(before, game.frame)
    ):
        return pile.LOST
    target, goal = plan["target"], plan["pack_goal"]
    have = carried(game, target)
    n = goal - have
    if n <= 0:
        return f"背包已有{target} × {have}，无需再补到 {goal}。没有拾取。"
    rows = pile._read(game)
    item = pile.resolve(rows, target)
    if (
        not item
        or item.noun != target
        or (question and (rows != question["rows"] or item != question["item"]))
    ):
        return pile.LOST
    if n > item.count:
        return f"背包已有 {have}，还需 {n}，脚下只有 {item.count}。没有拾取。"
    game.intent = dict(
        plan,
        op="pickup_some",
        ground=True,
        count=n,
        pack_before=have,
        floor_reference=True,
    )
    return pile.ask(game, game.intent, rows, item)


def revise(game, text, question):
    if question["item"].noun not in paired_edit.UNIT:
        return
    plan = recognize(game, text, game.clock, question["item"].noun)
    if not plan:
        return
    game.intent = plan
    game.source = "模型" if plan.get("pack_model") else "改口"
    if plan.get("stock_error"):
        return "已取消原提议。" + HINT
    return offer(game, plan, question)
