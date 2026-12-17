"""Bind a requested final destination total to a single pending transfer."""

import re

import paired_edit
import portions
import quantity_edit
import sacks
import stock_count
import transfer_preview


def mask(text):
    return portions._NOUN.sub("", portions._AMOUNT.sub("两份", portions.compact(text)))


PLACE = re.compile(
    r"(?P<stash>麻袋(?:里(?:面)?|中|内)?|袋子里|袋里|袋内)|(?P<retrieve>身上|手头|手上|手里|背包(?:里|内)?)|(?P<drop>地面上?|脚下|地上)"
)
TOTAL = re.compile(
    r"补到|补足|补够|凑齐|凑足|凑到|凑够|总数|合计|加起来|合起来|算上|加上|也算|最后|正好|为止|一共|总共"
)
AFTER = {
    "stash": r"存到|装到|存完|存好|装好|放进去|放完",
    "retrieve": r"拿到|取到|取好|取完|拿完|拿出来|取出来",
    "drop": r"放到|放完|放下后|丢完|扔完",
}
DIRECT = re.compile(r"(?:把)?P的?I?(?:补到|凑到|凑够|补足|凑齐)QI?(?:吧|就行)?")
WORDS = """P V Q I , 你 请 那 那就 先 这次 这回 帮我 麻烦 我 想 要 让 的 将 把 给我 我要 改成 改为 就 按 原有 原先 本来 原来 现在 已有 已经 带着 也 算上 加上 算进去 算 有 得 到 后 以后 之后 为止 正好 刚好 合计 一共 总共 最后 合起来 加起来 总数 是 要有 凑到 凑齐 凑够 凑足 补足 补到 补够 就行 就好 就够了 就够 就成 吧 啦 呀 啊 呗 好了 才对 我说的是""".split()
VOCAB = re.compile("|".join(sorted(WORDS, key=len, reverse=True)))


def bind(prior, text, s):
    target = prior.get("target")
    if (
        target not in paired_edit.UNIT
        or not text.isprintable()
        or len(text) > 65
        or portions._NUM_GAP.search(text)
        or not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s)
    ):
        return
    action = prior["op"].split("_")[0]
    locations = list(PLACE.finditer(s))
    quantities = list(portions._AMOUNT.finditer(s))
    if len(locations) != 1 or locations[0].lastgroup != action or len(quantities) != 1:
        return
    qty = quantities[0]
    if qty[0][-1] not in paired_edit.UNIT[target] or s.count(target) > 1:
        return
    shape = PLACE.sub("P", portions._AMOUNT.sub("Q", s)).replace(target, "I")
    shape = re.sub(AFTER[action], "V", shape)
    if VOCAB.sub("", shape) or shape.count("V") > 1:
        return
    if re.search("VQ|Q.*V|Q.*P|加上(?:I的?)?Q", shape):
        return
    if "加上" in shape and not re.search(
        "加上(?:P里?)?(?:我)?(?:现在|原有|已有|已经|本来|原来|原先)", shape
    ):
        return
    if re.search("现在|原有|已有|已经|本来|原来|原先", shape) and not re.search(
        "算上|也算|加上", shape
    ):
        return
    # A statement of existing stock alone is not a request to change it.
    if not re.search(
        "补|凑|要|想|改|让|得|就行|就好|就够|为止|才对|我说的是|帮我|请|给我|V", shape
    ):
        return
    if not TOTAL.search(shape) and not re.search("V.*有Q", shape):
        return
    return portions.quantity(qty), shape


def resolve(g, text, prior, s):
    bound = g.clock.measure("parse_ms", bind, prior, text, s)
    if not bound:
        return
    goal, shape = bound
    if DIRECT.fullmatch(shape):
        return goal, "改口"
    if not g.total_filter:
        return
    try:
        label, p = g.clock.measure("model_ms", g.total_filter, mask(text))
        if label == "total" and g.total_filter.threshold <= p <= 1:
            return goal, "模型"
    except Exception:
        return


def cancel(g, prior, message):
    if prior["op"].startswith("retrieve") and sacks._menu(g.frame, "Take out what?"):
        g.press("\x1b")
    g.intent = dict(op="unsafe", followup=True, total_model=True)
    return message + "已取消原提议，没有移动物品。"


def handle(g, text, prior, apply_key, matches):
    s = portions.compact(text)
    if not (
        TOTAL.search(s)
        or (PLACE.search(s) and re.search("完|以后|之后|出来", s) and "有" in s)
    ):
        return
    if not re.search(portions._NUMBER, s) or transfer_preview.CUE.search(s):
        return
    # Preserve explicit move and remainder edits such as 总共存两份.
    if (
        not PLACE.search(s)
        and re.search("一共|总共", s)
        and not TOTAL.search(re.sub("一共|总共", "", s))
    ):
        return
    result = resolve(g, text, prior, s)
    if not result:
        return cancel(g, prior, "无法核实目标位置和总数。")
    goal, source = result
    view = transfer_preview.project(g, prior, apply_key, matches)
    return offer(g, prior, view, goal, source)


def offer(g, prior, view, goal, source):
    if not view:
        return cancel(g, prior, "没能核实两边的数量。")
    origin, destination = view["before"]
    place = stock_count.LABELS[view["places"][1]]
    moved = goal - destination
    if moved <= 0:
        return cancel(g, prior, f"{place}已有 {destination}，无需再补到 {goal}。")
    if moved > origin:
        return cancel(
            g,
            prior,
            f"{place}已有 {destination}，还需 {moved}，当前只能移动 {origin}。",
        )
    if prior["op"].endswith("_some") and moved == prior["count"]:
        plan = dict(prior, followup=True)
    else:
        plan = quantity_edit._checked(prior, "move", moved)
    if not plan:
        return cancel(g, prior, "无法核实要移动的数量。")
    view.update(moved=moved, after=[origin - moved, goal])
    g.intent = dict(plan, total_model=source == "模型")
    g.source = source
    g.ask("confirm", plan)
    g.pending["projection"] = view
    return f"「{prior['target']}」{transfer_preview.summary(view)}。只需移动 {moved}，请确认或取消。"
