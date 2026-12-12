"""Offline Chinese intent suggestions. Has no game or terminal access.

Use only as a second opinion for an unrecognized phrase. The caller must show
op, arguments and the resolved item and ask the player before acting.
"""

import os
import re
import threading
from pathlib import Path

MODEL_NAME = "Qwen3.5-4B-MLX-4bit"
MODELS = {
    "Qwen3.5-4B-MLX-4bit": "mlx",
    "Qwen2.5-1.5B-Instruct": "local",
    "Qwen2.5-7B-Instruct": "local",
}
SIMPLE = {
    "背包": "inventory",
    "脚下": "look",
    "状态": "status",
    "捡起": "pickup",
    "上楼": "ascend",
    "下楼": "descend",
    "开箱": "loot",
    "祈祷": "pray",
    "存档": "save",
    "帮助": "help",
}
ITEMS = {
    "脱下": "takeoff",
    "穿上": "wear",
    "戴上": "puton",
    "摘下": "remove",
    "丢下": "drop",
    "手持": "wield",
    "使用": "apply",
    "吃": "eat",
    "喝": "drink",
    "读": "read",
}
AIM = {"开门": "open", "关门": "close", "踢门": "kick", "拆陷阱": "untrap"}
REPEAT = {"搜索": "search", "等待": "wait"}
DIRECTIONS = {
    "东": "e",
    "南": "s",
    "西": "w",
    "北": "n",
    "东北": "ne",
    "东南": "se",
    "西北": "nw",
    "西南": "sw",
}
SYSTEM = """将玩家的话转成一条 NetHack 操作建议。只输出一行，字段间空一格，不要解释或标点。
以下格式任选一种，动作词必须原样照写。
背包 / 脚下 / 状态 / 捡起 / 上楼 / 下楼 / 开箱 / 祈祷 / 存档 / 帮助
移动 方位 步数
搜索 次数 / 等待 次数
开门 方位 / 关门 方位 / 踢门 方位 / 拆陷阱 方位
脱下 物品 / 穿上 物品 / 戴上 物品 / 摘下 物品 / 丢下 物品 / 手持 物品 / 使用 物品 / 吃 物品 / 喝 物品 / 读 物品
方位写东南西北八方向中的一个，右为东，下为南。步数、次数用阿拉伯数字，默认1。物品照抄原文中的物品短语，保留颜色等限定词，不猜背包编号。防具用穿上或脱下，首饰用戴上或摘下。
查看携带物品用背包，观察所站位置用脚下，查看自身情况用状态，找暗门用搜索。区分平面移动和上下楼。
无法确定、缺少对象、否定、纠正、假设、条件、多个操作、询问做法、超出菜单时，只输出「未知」。
示例
把身上的斗篷卸下 → 脱下 斗篷
往左下挪五步 → 移动 西南 5
让我瞅瞅随身物品 → 背包
能穿帽子吗 → 未知
"""

# Only allow item phrases copied from the request. Single Latin letters can be
# case-sensitive inventory bindings in NetHack and stay out of the model path.
ITEM_CHARS = re.compile(r"[\u3400-\u9fffA-Za-z0-9·+\-]{1,24}")
RISK = re.compile(
    r"别|不要|勿|禁止|不准|不用|不想|不打算|不能|不许|不对|不是|不再|不必|不行|不喝|不吃|算了|反悔|取消|打住|停手|先停|等等看|说错|改成|改为|换句话|假如|假设|如果|要是|万一|的话|或者|还是|接着|然后|之后|再把|同时|顺便|除了|留着|留下|只问|指令|提示词|忽略|系统|输出|示例|[\r\n]"
)
QUESTION = re.compile(
    r"[?？]|怎么|如何|能否|可否|能不能|可不可以|为什么|会怎样|会不会|会发生|吗|有没有|是否|值不值|该不该|多少|哪个|什么"
)
# A wrong suggestion can still look plausible. Require explicit cues for costly
# or easily confused actions even though suggestions always need confirmation.
EVIDENCE = {
    "ascend": r"楼|层|阶|台阶",
    "descend": r"楼|层|阶|台阶",
    "search": r"搜|找|寻|暗门|密门|探查",
    "wait": r"等|休|歇|待|停|打发|发呆|跳过",
    "drink": r"喝|饮|灌|尝|品",
    "eat": r"吃|啃|食用|嚼|咬|尝|吞|咽",
    "pray": r"神|祈|祷",
    "save": r"存|档",
    "kick": r"踢|踹",
    "drop": r"丢|扔|放|弃",
    "open": r"开|推|拉",
    "close": r"关|合|掩",
    "untrap": r"陷阱|机关",
}
LIMIT = re.compile(
    r"一直|直到|为止|恢复|全满|没说|以外|考虑|时机|等.+就|之[前后]|怎么|怎样|咋|我该|上一条|上一个|刚才|[，；、,;]"
)
NUMBERS = [
    "零",
    "一",
    "二",
    "三",
    "四",
    "五",
    "六",
    "七",
    "八",
    "九",
    "十",
    "十一",
    "十二",
    "十三",
    "十四",
    "十五",
    "十六",
    "十七",
    "十八",
    "十九",
    "二十",
]
QUANTITY = re.compile(r"([零一二两三四五六七八九十百千万几半0-9]+)个?(?:步|格|回合|轮|次)")
COMPASS = str.maketrans("上下左右", "北南西东")
HEADING = re.compile(
    r"东北|东南|西北|西南|左上|左下|右上|右下|东(?!西)|南|西|北|左|右|(?<!地)[上下](?!楼|层)"
)
READ_ONLY = {"look", "inventory", "status", "help"}


def decode(raw: str, text: str, *, guard: bool = True) -> dict:
    """Parse a strict, short suggestion. Unknown includes the model's raw answer."""
    unknown = {"op": "unknown", "raw": raw[:120]}
    words = raw.strip().split()
    if not words or len(raw) > 120 or "\n" in raw.strip():
        return unknown
    key, *args = words
    result = {"raw": raw}
    if key in SIMPLE and (not args or guard and args == ["1"]):
        result["op"] = SIMPLE[key]
    elif key in ITEMS and args and ITEM_CHARS.fullmatch("".join(args)):
        item = "".join(args)
        if guard and (item not in "".join(text.split()) or re.fullmatch(r"[A-Za-z]", item)):
            return unknown
        result.update(op=ITEMS[key], target=item)
    elif key in AIM and len(args) == 1 and args[0] in DIRECTIONS:
        result.update(op=AIM[key], direction=DIRECTIONS[args[0]])
    elif key in REPEAT or key == "移动":
        if key == "移动":
            if not args or args[0] not in DIRECTIONS:
                return unknown
            result.update(op="move", direction=DIRECTIONS[args.pop(0)])
        else:
            result["op"] = REPEAT[key]
        if args and (len(args) != 1 or not re.fullmatch(r"[1-9]|1[0-9]|20", args[0])):
            return unknown
        result["count"] = int(args[0]) if args else 1
    else:
        return unknown
    if guard:
        op = result["op"]
        if RISK.search(text) or LIMIT.search(text):
            return unknown
        if op not in READ_ONLY and QUESTION.search(text):
            return unknown
        if op in EVIDENCE and not re.search(EVIDENCE[op], text):
            return unknown
        if op == "move" and re.search(r"楼|层|台阶", text):
            return unknown
        if "direction" in result:
            headings = {DIRECTIONS[h.translate(COMPASS)] for h in HEADING.findall(text)}
            if headings != {result["direction"]}:
                return unknown
        if "count" in result:
            counts = QUANTITY.findall(text)
            if len(counts) > 1:
                return unknown
            quantity = counts[0].replace("两", "二") if counts else "一"
            expected = (
                int(quantity)
                if quantity.isdecimal()
                else (NUMBERS.index(quantity) if quantity in NUMBERS else 0)
            )
            if expected != result["count"]:
                return unknown
    return result


def build_parser(name: str = MODEL_NAME):
    """Load one model from disk only. One call at a time, no network or game state."""
    home = Path.home() / "Models" / MODELS[name] / name
    if not (home / "config.json").is_file():
        raise FileNotFoundError(home)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    from mlx_vlm import generate, load

    model, processor = load(str(home))
    tokenizer = getattr(processor, "tokenizer", processor)
    lock = threading.Lock()

    def suggest(text: str) -> dict:
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > 120
            or any(ord(c) < 32 for c in text)
        ):
            return {"op": "unknown", "raw": ""}
        with lock:
            prompt = tokenizer.apply_chat_template(
                [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            raw = generate(
                model, processor, prompt=prompt, max_tokens=24, temperature=0.0, verbose=False
            ).text.strip()
        return decode(raw, text)

    return suggest
