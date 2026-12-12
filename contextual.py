"""Recover a single explicit request following a Chinese situation description.

These helpers never see a game or choose keys. Even an accepted suggestion
needs player review and the usual inventory, prompt, and confirmation checks.
"""

import re

import actions
import intents
import surroundings

# Do not let a score override caveats, quotations, or an earlier directive.
_UNSAFE = re.compile(
    r"如果|假[如使设若定]|倘|若|要是|万一|一旦|只有|只要|除非|的话|前提|否则|"
    r"才(?:行|能|可|去|走|开|吃|喝|等|穿|脱|上|下)|等到|待会|等会|回头|"
    r"要不|或者|还是(?!黑的|亮的|关着的|开着的)|也许|可能要|犹豫|没想好|考虑|算了|算啦|作罢|取消|反悔|拿不准|不确定|说不准|"
    r"改成|改为|说错|口误|后悔|暂缓|先停|停手|别|勿|禁止|千万不|不(?:许|用|想|要|准|能|是|该|得|必|打算|让)|"
    r"没(?:有)?(?:想|要|打算|说|让)|(?:他|她|有人|店主|怪物|系统|游戏|玩家|朋友|我)(?:曾经|刚刚|刚才|刚)?(?:问|说|叫|建议|写)|"
    r"听说|据说|说着|写着|提示|示例|例子|演示|举例|引用|复述|翻译|念出|告诉|建议|指令|命令|按键|忽略|"
    r"作废|当我没|说过|改口|请教|对白|原话|喊道|说了|喊着|攻略|打个比方|记录一下|提醒|试试输入|拿定主意|"
    r"口令|聊天|日志|台词|复读|描述一下|比如|转述|照抄|朗读|答复|留言|示范|举个|并非|暂时不|改主意|撤回|"
    r"然后|接着|之后|顺便|顺带|同时|并且|再把|先后|随便|任意|自选|任选|怎么|如何|为何|为什么|该按|哪个键|哪一个键|"
    r"[“”‘’\"'「」『』：:；;、…/|&]"
)
_PREFIX_ACTION = re.compile(
    r"(?:只在|仅在|取决于|须先|得先|才允许|才可以|条件|情况下|情形下|前提下|满足|视情况|才动|一到|一旦)|"
    r"(?:写下|写了|刻着|刻了|刻下|刻有|刻字|刻文|印着|标着|提及|提过|说起|字条|纸条|留言|一句话|句话|一行字|一段话|一行小字)|"
    r"^(?:先|请|帮|给我|快|赶紧|麻烦|别|让|等|待|若|如|要|去|我想(?!腾|省|减轻)|我要|我打算|我准备|"
    r"往|向|朝|把|将|用|拿|喝|吃|读|扔|丢|放|穿上|脱|摘|戴上|开门|关门|踢|搜|看[一看下]|检查|查看|"
    r"捡|拾|上楼|下楼|走(?!廊)|挪|移动|休息|试试|听我|假装)|"
    r"^(?:[左右上下东南西北]{1,2})(?:边|方)?(?:走|挪|移|去|[一二三四五两\d])|"
    r"(?:然后|再|之后|以前|之前|为止|的时候|后|时|才|就|便|建议|允许|先|请|让我|动手|再做|为准|才行)$|"
    r"(?:打算|先前|本来|听到|听见|说的|那句|记得(?!有)|记录|发来|发的|写的|意思是|要求|曾经|只是假|计划|假装|假想|设想|确认后|说完|复盘|照着)|"
    r"(?:群里|群聊|论坛|屏幕上写|回应|回复|回答|回了我|传话|几个字|[一二三四五六七八九十\d]个字|原文|原句|内容是|消息|告示|贴着|教我|让我)|"
    r"(?:说|问|喊|写|念|读|(?<!肚子)(?<!肚子都)(?<!咕咕)叫|吩咐|嘱咐|想|提到|打出|输入|记下|命令|留言)(?:了|我|道|的是|过|一句|句话|一下|这句){0,4}$|"
    r"(?:扔掉|放下|放进|取出|捡起|拿出|喝掉|吃掉|穿上|脱下|摘下|换上|上楼|下楼|关[上掉]?门|开门|打开|走.{0,3}[格步]|搜.{0,3}[次遍])"
)
_TAIL_RISK = re.compile(
    r"^(?:不|再|那就|就(?!在原地|地)|才|否则|还要|随即|接下来|直接再)|换[成上]|"
    r"(?:这个|那个|它|那边|那里|它们|刚才的|上一个|之前的)(?:吧|了)?[。！!]*$|"
    r"可以吗|能否|是否|要不要|该不该|(?:吗|(?<!什)么)[？?。]*$|能不能|说的|更好|挑一|点一下|之前那个|接下来|再"
    r"|(?:捡起|拾起|喝掉|吃掉|穿上|脱下|放下|拿出|取出|扔掉|读完|放进|关上|打开)了"
)
_VIEWS = {
    "status",
    "around",
    "history",
    "inventory",
    "gear",
    "look",
    "balance",
    "inspect",
    "sack_contents",
    "discoveries",
}
_ALLOWED = _VIEWS | set(
    "move open close kick wait search pickup drop drop_some eat drink read wear takeoff remove puton "
    "ascend descend save stash retrieve loot".split()
)


def split(text):
    """Only consider one comma and two intact clauses. Never remove a negation."""
    if not isinstance(text, str) or not actions.is_utterance(text):
        return None
    parts = re.split("[,，]", text)
    if len(parts) != 2:
        return None
    before, after = (x.strip() for x in parts)
    prefix, tail = (re.sub(r"\s+", "", x) for x in (before, after))
    if not (2 <= len(prefix) <= 36 and 2 <= len(tail) <= 40):
        return None
    if _UNSAFE.search(prefix + "，" + tail) or _PREFIX_ACTION.search(prefix) or _TAIL_RISK.search(tail):
        return None
    if re.search(r"[?？!！。]", prefix) or re.search(r"[?？!！。]", tail.rstrip("?？!！。")):
        return None
    if actions.normalize(intents.parse(before))["op"] != "unknown" or surroundings.match(before):
        return None
    return after


def parse_tail(text):
    """Normalize politeness and counters, never infer an omitted noun or direction."""
    phrase = re.sub(r"^(?:(?:麻烦|请|帮我|给我|咱们?|先|赶紧|赶快|快点?|劳驾)\s*){1,4}", "", text)
    phrase = re.sub(r"^(?:就在|在)(?:这里|这儿|这|原地)(?=等|歇|休息|搜)", "", phrase)
    phrase = re.sub(r"^(?:就地|原地)(?=搜)", "", phrase)
    phrase = re.sub(r"^(?:在脚下|在脚边|就地)放(?=[0-9一二两三四五六七八九十])", "放下", phrase)
    phrase = re.sub(r"^(?:连续|连着|一连|连)(?=搜|等|歇|休息)", "", phrase)
    phrase = re.sub(r"^等它(?=[0-9一二两三四五六七八九十]+个?回合)", "等", phrase)
    phrase = re.sub(r"^(往|向|朝)([东西南北左右上下]{1,2})退(?=.+[步格])", r"\1\2走", phrase)
    phrase = re.sub(r"^沿(?:着)?楼梯([上下])去(?=吧?[。！!]*$)", r"\1楼", phrase)
    phrase = re.sub(r"^低头(?=看|瞅|瞧)", "", phrase)
    phrase = re.sub(r"^(?:看下|看一眼|瞧一眼)(?:现在的)?", "查看", phrase)
    if re.fullmatch(
        r"(?:列出?|列一下|看看|查看)(?:我的)?(?:背包|行囊)里(?:的)?(?:东西|物品)[。！!]*", phrase
    ):
        return {"op": "inventory"}
    phrase = re.sub(r"^(搜|搜索|等|休息)个(?=[0-9一二两三四五六七八九十])", r"\1", phrase)
    intent = {"op": "around"} if surroundings.match(phrase) else intents.parse(phrase)
    result = actions.normalize(intent)
    op = result["op"]
    if op not in _ALLOWED:
        return None
    if op not in _VIEWS and re.search(r"\?|？|什么|哪个|哪里|多少|有没有|能不能|怎样|咋", text):
        return None
    if op in ("open", "close", "kick") and "direction" not in result:
        return None
    if op in actions.ITEMS and not result.get("target"):
        return None
    target = result.get("target", "")
    if target and (
        target not in text
        or re.search(
            r"它|那个|这个|(?:更|最)[好强]|[A-Za-z]|的那|再|接着|留着|那里|一半|一部分|吃完|喝完", target
        )
    ):
        return None
    return result


def candidate(text):
    tail = split(text)
    if tail and (intent := parse_tail(tail)):
        if intent["op"] == "status" and "属性" in tail and re.search(
            r"物品|随身|带的|装备|戒指|药水|卷轴|靴|护符|斗篷", text[: -len(tail)]
        ):
            return None
        if intent["op"] in ("ascend", "descend"):
            opposite = "下" if intent["op"] == "ascend" else "上"
            if re.search(rf"(?:向|往)?{opposite}(?:行|去|的)(?:的)?(?:楼梯|台阶)", text[: -len(tail)]):
                return None
        return dict(intent, clause=tail)


# Thresholds are chosen on synthetic development cases only. Scores are
# comparisons between classifiers, not calibrated probabilities of safety.
MINI_THRESHOLD = 0.8
QWEN_THRESHOLD = 0.9


def route(text, mini, qwen):
    scores = {}
    if mini:
        scores["mini"] = mini(text)
    if qwen and (not mini or 0.10 <= scores["mini"] < 0.97):
        scores["qwen"] = qwen(text)
    if "qwen" in scores:
        accepted = scores["qwen"] >= QWEN_THRESHOLD
    else:
        accepted = scores["mini"] >= MINI_THRESHOLD
    return {"accepted": accepted, **scores}


def build_router(name, encoder):
    mini = qwen = None
    if name in ("hybrid", "context-mini"):
        from experiments.round3.mini_gate import build_gate as mini_head

        mini = mini_head(encoder)
    if name in ("hybrid", "context-qwen"):
        from experiments.round3.qwen_gate import build_gate as qwen_head

        qwen = qwen_head()
    for head in (mini, qwen):
        if head:
            head("我有点渴，看看背包")
    return lambda text: route(text, mini, qwen)
