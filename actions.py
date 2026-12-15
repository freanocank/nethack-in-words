"""Public action vocabulary for Chinese utterances. No game keys or UI prompts."""

import re

from farlook import map_cell
from locate import TARGETS as LOCATIONS
from nhtty import DIRECTIONS
from route_words import TARGETS as DESTINATIONS

SCHEMA = "nhiw.action.v1"
NAMES = dict(
    unknown="不执行",
    glance="查看地图格",
    locate="定位地图符号",
    path="预览路线",
    route_step="沿路线走一步",
    around="观察周围",
    gear="查看装备",
    autopickup="自动拾取",
    adjust="调整背包字母",
    inventory="查看背包",
    inspect="查看背包物品",
    balance="查看钱包和账单",
    look="查看脚下",
    move="移动",
    search="搜索",
    wait="等待",
    open="开门",
    close="关门",
    kick="踢门",
    pickup="拾取",
    pickup_some="按数量拾取",
    drop="放下",
    drop_some="按数量放下",
    drop_keep="留在身上，余下放地上",
    stash_keep="留在身上，余下存入麻袋",
    retrieve_keep="留在袋里，余下取出",
    takeoff="脱下",
    wear="穿上",
    puton="戴上",
    remove="摘下",
    wield="手持",
    apply="使用",
    eat="吃",
    drink="喝",
    read="阅读",
    zap="使用魔杖",
    throw="投掷",
    ascend="上楼",
    descend="下楼",
    loot="打开容器",
    sack_contents="查看随身麻袋",
    stash="放进随身麻袋",
    retrieve="从随身麻袋取出",
    stash_some="按数量放进麻袋",
    retrieve_some="按数量从麻袋取出",
    untrap="检查陷阱",
    engrave="刻字",
    pray="祈祷",
    pay="付款",
    talk="交谈",
    save="存档并退出",
    help="帮助",
    status="状态",
    history="记录",
    discoveries="发现",
    name="命名",
    cast="施法",
    dip="浸泡",
    swap="交换主副手",
    jump="跳跃",
    sit="坐下",
    ride="骑乘",
    offer="献祭",
    rub="摩擦",
    wipe="擦脸",
    tip="倒空",
    turn="驱逐亡灵",
    travel="旅行",
)
ITEMS = set(
    "drop drop_some takeoff wear puton remove wield apply eat drink read zap throw dip offer rub tip".split()
)
DIRECTED = {
    "move",
    "open",
    "close",
    "kick",
    "untrap",
    "talk",
    "ride",
    "apply",
    "throw",
    "zap",
    "cast",
}
PORTIONS = {"stash_some", "retrieve_some"}
RESERVES = {"stash_keep", "retrieve_keep", "drop_keep"}
TARGETED = ITEMS | RESERVES | PORTIONS | {"adjust", "autopickup", "glance", "locate", "path", "pickup", "pickup_some", "name", "cast", "stash", "retrieve", "inspect"}
REPEATED = RESERVES | PORTIONS | {"move", "search", "wait", "drop_some", "pickup_some"}

ACTIONS = [
    dict(
        op=op,
        name=name,
        direction=op in DIRECTED,
        count=op in REPEATED,
        target=op in TARGETED,
    )
    for op, name in NAMES.items()
]


def validate(label):
    """Validate a human annotation. This deliberately has no execution path."""
    if not isinstance(label, dict) or not isinstance(label.get("op"), str) or label["op"] not in NAMES:
        raise ValueError("请选择动作。")
    op = label["op"]
    out = {"op": op}
    if op in DIRECTED and ("direction" in label or op == "move"):
        direction = label.get("direction")
        if not isinstance(direction, str) or direction not in DIRECTIONS:
            raise ValueError("请选择有效方向。")
        out["direction"] = direction
    if op in REPEATED:
        count = label.get("count")
        if type(count) is not int or not 1 <= count <= 20:
            raise ValueError("次数须为 1 至 20 的整数。")
        out["count"] = count
    if op == "autopickup":
        if label.get("target") not in ("查询", "开启", "关闭"):
            raise ValueError("请选择查询、开启或关闭。")
        out["target"] = label["target"]
    elif op == "path":
        target = label.get("target")
        if not isinstance(target, str) or target not in DESTINATIONS:
            raise ValueError("请选择一个可用目的地。")
        out["target"] = target
    elif op == "locate":
        target = label.get("target")
        if not isinstance(target, str) or target not in LOCATIONS:
            raise ValueError("请指定一种地图符号。")
        out["target"] = target
    elif op == "glance":
        target = label.get("target")
        if not isinstance(target, str) or not (
            target in DIRECTIONS or target in ("pet", "+", "$")
            or (re.fullmatch(r"[0-9]{1,2},[0-9]{1,2}", target) and map_cell(*map(int, target.split(","))))
        ):
            raise ValueError("请选择地图上的一格。")
        out["target"] = target
    elif op in TARGETED and (
        "target" in label or op in RESERVES or op in PORTIONS or op in ("adjust", "stash", "retrieve", "inspect", "drop_some", "pickup_some")
    ):
        target = label.get("target")
        if not isinstance(target, str) or not target.isprintable() or not 1 <= len(target.strip()) <= 160:
            raise ValueError("请检查物品名称。")
        out["target"] = target.strip()
    if label.keys() != out.keys():
        raise ValueError("动作与参数不匹配。")
    return out


def normalize(intent):
    """Drop private execution metadata, resolved letters, and raw model output."""
    op = intent.get("op")
    if op not in NAMES:
        return {"op": "unknown"}
    item = {"op": op}
    for field in ("count", "direction", "target"):
        if field in intent and intent[field] != "":
            item[field] = intent[field]
    try:
        return validate(item)
    except ValueError:
        return {"op": "unknown"}


def is_utterance(text):
    return bool(re.search(r"[\u3400-\u9fff]", text)) and text.isprintable() and len(text) <= 160
