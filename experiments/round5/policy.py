"""Validate model arguments against the original request. No access to the game."""

import re

import actions
import contextual
import intents
from experiments.round5.data import EXTRA, OBJECTS, VIEWS

# Evidence can veto a model proposal, never create one.
EVIDENCE = {
    "puton": r"戴|套|佩|装备|挂(?:到|上|在)",
    "remove": r"摘|取|卸|拿下|脱|解下|褪",
    "rub": r"擦|搓|摩|蹭|揉",
    "inspect": r"看|瞅|查|瞧|详情|信息|描述|检视|显示|属性|说明|瞄|资料|数量",
    "stash": r"放|塞|收|存|装|移|扔|挪",
    "retrieve": r"取|拿|掏|移|挪|搬|倒出|捞",
    "drop_some": r"放|丢|扔|留|搁|撂",
    "talk": r"聊|打.{0,2}招呼|搭个?话|交谈|对话|说|问好|招呼|谈谈",
    "pray": r"祈|祷|神",
    "balance": r"金[币钱]|钱|欠|账|余额|财产|身家|盘缠|存款",
    "sack_contents": r"麻袋",
    "discoveries": r"鉴定|辨认|识别|发现|认出|已知|认得",
    "wipe": r"脸|面部|面孔",
    "pay": r"付|结账|结帐|结清|买单|还钱|还清|清账|交钱|给钱|埋单",
    "sit": r"坐",
    "loot": r"箱|盒|容器",
}
DANGER = re.compile(
    r"不|没(?:有)?(?:打算|想|说|让|准备)|还没|之前|上次|刚才|刚刚|刚说|说过|记得|同上|反悔|撤销|"
    r"先别|稍后|考虑|应该|可能|貌似|是否|能否|可否|能不能|要不要|可不可以|会不会|可以吗|什么用|"
    r"怎么|怎样|咋|建议|需要|例如|问一下|有必要|值不值|等到|等我|等会|等下|前提|的话|才|只在|"
    r"第[一二三四五0-9]|任选|随机|随便|然后|再|并且|以及|接下来|完了|刚刚|完[后就]|[，,；;。！!、…&|/]"
)
NUMBER = re.compile(r"([0-9零〇一二两三四五六七八九十百几半]+)[个枚件张颗瓶块根本卷份条双只把支袋盏]")
NUMBERS = {s: i for i, s in enumerate("一二三四五", 1)} | {"两": 2} | {str(i): i for i in range(1, 6)}
DIRECTIONS = {
    "北": "n",
    "南": "s",
    "东": "e",
    "西": "w",
    "东北": "ne",
    "西北": "nw",
    "东南": "se",
    "西南": "sw",
}


def scope(text):
    """Allow otherwise unparsed read-only questions to request a view, never an action."""
    if contextual._UNSAFE.search(text) or DANGER.search(text.rstrip("。！!")):
        return None
    if not re.search("多少|啥|什么|哪些|几|看|瞧|瞅|查询|显示|列|查|剩|详情|清单", text):
        return None
    for name in ("sack_contents", "discoveries", "balance"):
        if re.search(EVIDENCE[name], text):
            return name
    if re.search("详情|物品信息|详细|数量|物品说明|描述", text):
        return "inspect"
    return None


def arguments(text, op, target):
    label = {"op": op}
    if op in OBJECTS:
        if not target or target not in text or len(target) > 24:
            return {"op": "unknown"}
        label["target"] = target
    if op == "drop_some":
        amounts = NUMBER.findall(text)
        if len(amounts) != 1 or amounts[0] not in NUMBERS:
            return {"op": "unknown"}
        label["count"] = NUMBERS[amounts[0]]
    if op == "talk":
        phrase = re.sub("一下|东西|身上|地上|手上|背上", "", text).translate(
            str.maketrans("上下左右", "北南西东")
        )
        dirs = re.findall("[东西][南北]|[东西南北]", phrase)
        if len(dirs) != 1:
            return {"op": "unknown"}
        label["direction"] = DIRECTIONS[dirs[0]]
    return actions.validate(label)


def allowed(text, label):
    op = label["op"]
    text = text.strip().rstrip("。！!")
    if op not in EXTRA or not re.search(EVIDENCE[op], text):
        return False
    if DANGER.search(text) or contextual._UNSAFE.search(text):
        return False
    if op not in VIEWS and re.search(
        r"[?？吗么呢]|什么|哪些|多少|哪里|哪个|得先|要先|好不好|行不行|好么", text
    ):
        return False
    if op in OBJECTS:
        target = label["target"]
        if re.search(r"和|与|及|或|另|[、，,]|[这那]些", text):
            return False
        if re.search(r"它|那个|这个|东西|随便|麻袋里|某个|刚才|这一|那一|手上那|其中|[?？]", target):
            return False
        # Do not silently lose a visible qualifier at the start of an extracted noun.
        prefix = text.split(target, 1)[0]
        if re.search(r"(?:金|银|玉|铜|翡翠|红色|蓝色|黑色|绿色|白色|右手|左手|祝福|诅咒)的?$", prefix):
            return False
    if op in ("stash", "retrieve", "sack_contents"):
        if "麻袋" not in text or re.search(
            "部分|一些|一半|少量|几个|几份|其余|其他|剩余|余下|剩下的|只拿|只放|留在|次元袋", text
        ):
            return False
        if op != "sack_contents" and intents.has_amount(re.sub("一整?[组摞叠堆]", "", text)):
            return False
    elif op == "drop_some":
        amount = NUMBER.search(text)
        start = text.index(target)
        # In a counted noun phrase, don't accept a span starting in the
        # middle of the noun (e.g. dropping a shade from a colour).
        if amount is None or amount.end() <= start and text[amount.end() : start] not in ("", "的"):
            return False
        if re.search("袋|装|收进|剩|留着|分给|交给|给他|总共|里面|仅剩|一半|丢向|扔向", text):
            return False
    elif op in ("puton", "remove"):
        if not re.search("戒指|指环|项链|护身符|护符", label["target"]):
            return False
        if re.search("换|戴上.*摘|摘.*戴上", text):
            return False
    elif op == "rub" and "灯" not in label["target"]:
        return False
    elif op == "inspect" and re.search(r"多重|价格|价值|值多少|效果|有什么用|鉴定一下|鉴定出", text):
        return False
    elif op == "talk" and re.search("[两二三四五六七八九十2-9][格步]", text):
        return False
    elif op == "loot" and not re.search("脚|地|这里|此处|站", text):
        return False
    elif op == "sit" and re.search("王座|椅|凳|床|上面|那边", text):
        return False
    elif op == "pay" and re.search(
        "捐|给我钱|神|[0-9一二两三四五六七八九十百]+枚?", text.replace("一下", "")
    ):
        return False
    return True
