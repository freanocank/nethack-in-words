"""Show both ends of one pending transfer without committing the transfer."""

import re

import ground_pickup
import inventory
import paired_edit
import portions
import quantity_edit
import sacks
import stock_count

BUTTON = "预览数量"
FAILED = "没能核实两边的数量，已取消原提议。没有确认转移。"
SCOPE = "请重新指定物品和数量。预览只支持当前提议涉及的两个位置，原提议已取消。"
ENDS = {"stash": "PS", "retrieve": "SP", "drop": "PF"}
OTHER = {
    "stash": r"脚|地上|地面|取|拿|丢|扔|放下",
    "retrieve": r"脚|地上|地面|存|装|丢|扔|放",
    "drop": r"袋|取|拿|存|装|放进|放入",
}
CUE = re.compile("几|多少|预览|预估|预计|前后|分配|变化|结果|效果|算算|算下|算一算")
# The model never authorizes a new action, location, count or object.
WORDS = """我 你 请 请问 能 可以 可否 帮我 帮忙 给我 麻烦 想 想要 能否 能不能 知道 想知道 看 看看 看下 算 算算 算下 一下 一算 一看
只是 预计 预估 预览 估计 结果 效果 变化 分配 数量 总数 总量 最后 是 变为 转移 还 剩 剩下 了 呢 啊 呀 吗 么 呗 吧 来着 到 的 在 和 跟 与 加上 算上
这样 这样一来 这么 这么一 那样 那 就 先 这次 这 这个 按 照 方案 数 如果 要是 的话 会 能 要 确认 确定 现在 目前 到底
之前 之后 以后 后 前后 完 好 过 以前 前 两边 分别 各 共 一共 总共 合计 有 原来 原有 原先 本来 已经 自己 身上 随身 手头 手里
袋子 麻袋 袋 背包 里 里面 内 还有 脚下 地上 地面 上 存 装 放 进去 进 入 拿 取 出来 出 丢 扔 掉 下 带 带着 移动 移 留 多出 多了 少了 增加 减少 让
几 多少 ,""".split()
VOCAB = re.compile("|".join(sorted(set(WORDS), key=len, reverse=True)))
DIRECT = re.compile(
    r"预览数量|(?:这样|现在|那)?(?:背包里?|麻袋里?|袋里|身上|地上|脚下|两边)?"
    r"(?:各|一共|总共|分别)?(?:还)?(?:有|剩下?)?(?:几|多少)(?:U)?(?:I)?"
)


def recognize(g, s, prior):
    target = prior.get("target")
    action = prior["op"].split("_")[0]
    if (
        target not in paired_edit.UNIT
        or len(s) > 55
        or not re.fullmatch(r"[\u3400-\u9fff,]+", s)
    ):
        return
    if re.search(OTHER[action], s):
        return
    bare = s.replace(target, "I")
    if (
        bare.count("I") > 1
        or re.search("确定|确认", s)
        and not re.search("如果确定的话|确认以后|确认后", s)
    ):
        return
    shape = re.sub(
        r"(?<=几)["
        + paired_edit.UNIT[target]
        + r"]|(?<=多少)["
        + paired_edit.UNIT[target]
        + r"]",
        "U",
        bare,
    )
    if VOCAB.sub("", shape.replace("I", "").replace("U", "")) or re.search(
        r"先(?:放|取|拿|装|丢|扔|存|移)|再|确认$|确定$|(?:多少|几)U?I?就", shape
    ):
        return
    if DIRECT.fullmatch(shape):
        return "指代"
    if not g.preview_filter:
        return
    try:
        label, p = g.clock.measure("model_ms", g.preview_filter, s)
        if label == "forecast" and g.preview_filter.threshold <= p <= 1:
            return "模型"
    except Exception:
        return


def rows(g, prior, action, apply_key, matches):
    item, bag = prior.get("expected"), prior.get("bag")
    target = prior["target"]
    frame = g.frame
    if not item or not g.items or g.native_menu:
        return
    if action != "drop" and (
        not bag
        or not sacks._ordinary(bag)
        or inventory.candidates(g.items, "apply", "麻袋") != [bag]
    ):
        return
    if action == "retrieve":
        inside = sacks._items(frame, "Take out what?")
        if inside and inventory.candidates(inside, "inspect", target) == [item]:
            return inside, g.items
        return
    if (
        frame.mode != "play"
        or not ground_pickup._can_look(g)
        or not frame.stats.get("turn")
    ):
        return
    if inventory.candidates(g.items, "inspect", target) != [item]:
        return
    if action == "stash":
        dest = sacks.read_carried(g, apply_key, matches)
    else:
        dest = stock_count._floor(g)
    if (
        dest is not None
        and ground_pickup._same(frame, g.frame)
        and inventory.candidates(g.items, "inspect", target) == [item]
    ):
        return g.items, dest


def project(g, prior, apply_key, matches):
    if not prior.get("expected") or type(prior.get("count")) is not int:
        return
    moved, left = quantity_edit.amounts(prior)
    if not 1 <= prior["count"] <= 20 or not 1 <= moved <= 20 or left < 0:
        return
    view = observe(g, prior, apply_key, matches)
    if view:
        view.update(after=[left, view["before"][1] + moved], moved=moved)
        return view


def observe(g, prior, apply_key, matches):
    action = prior["op"].split("_")[0]
    sides = rows(g, prior, action, apply_key, matches)
    if not sides:
        return
    before = [
        sum(i["count"] for i in inventory.candidates(items, "inspect", prior["target"]))
        for items in sides
    ]
    if before[0] != prior["expected"]["count"]:
        return
    return dict(
        places=ENDS[action],
        before=before,
        target=prior["target"],
    )


def summary(view):
    return " · ".join(
        f"{stock_count.LABELS[k]} {a} → {b}"
        for k, a, b in zip(view["places"], view["before"], view["after"], strict=True)
    )


def handle(g, text, prior, apply_key, matches):
    s = portions.compact(text).rstrip("?")
    if not CUE.search(s):
        return
    source = recognize(g, s, prior) if text.isprintable() else None
    if source:
        view = project(g, prior, apply_key, matches)
        if view:
            g.intent = dict(
                op="inspect", target=prior["target"], followup=True, projection=True
            )
            g.source = source
            g.ask("confirm", prior)
            g.pending["projection"] = view
            return f"「{view['target']}」当前 → 预计，{summary(view)}。本次移动 {view['moved']}，尚未执行。"
    if prior["op"].startswith("retrieve") and sacks._menu(g.frame, "Take out what?"):
        g.press("\x1b")
    g.intent = dict(op="unsafe", followup=True)
    return FAILED if source else SCOPE
