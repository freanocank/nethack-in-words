"""Constrain a second reading to a single door request. No game or key access."""

import re
import unicodedata

from doors import COMPASS

# Keep command and direction extraction independent of classifier scores.
BLOCK = re.compile(
    r"不|别|勿|莫|没|禁止|算了|取消|停|放弃|改|撤|错|换|反悔|随便|任意|另|"
    r"宠物|同伴|队友|伙伴|猫|狗|店主|老板|朋友|玩家|别人|有人|他|她|他们|你们|"
    r"参考|仅供|转发|转达|转述|摘录|抄|比如|原句|字幕|复读|只是在|输入|测试|练习|试验|复述|念|翻译|打法|攻略|按键|台词|原文|记录|建议|考虑|犹豫|可能|"
    r"判断|想象|担心|害怕|梦见|好像|好似|仿佛|差点|怀疑|知道|理解|猜|觉得|认为|以为|打听|"
    r"如何操作|操作|步骤|教程|教学|示范|办法|顺序|解释|词义|列出|列给|介绍|意思|键|能否|行吗|会怎样|"
    r"身后|背后|斜角|对面|身前|前方|前面|正前|后面|后方|正后|往前|朝前|正对|隔壁|对岸|最|第|紧接|回合|时间|次数|几|才|则|若|一有|一听|发现|只在|.+就(?!好|行|成|是)|"
    r"如果|假|一旦|除非|只要|的话|要是|万一|再|等|过会|回头|下次|待|之后|以后|稍后|明天|每天|"
    r"如何|咋|什么|怎么|哪|吗|嘛|呢|么|否|为何|能不能|应该|问|说|叫|喊|建议|要求|希望|让我|"
    r"号令|告诉|字|写|话|命令|指令|提示|演示|引|例|标|屏幕|消息|日志|想知道|想看|显示|查|"
    r"放一放|搁|算啦|算咯|先放|放着|作罢|作废|算数|为止|这事|那事|这件事|这件事情|的事|准备好再|"
    r"上次|昨天|刚才|已经|刚刚|之前|曾|过去|当时|记得|门.{0,2}了$|过了|"
    r"然后|接着|接下来|顺便|并|同时|以及|或者|还是|接连|重复|所有|每|都|全部|各|"
    r"吃|喝|捡|拾|丢|扔|放下|存档|存入|放入|穿|脱|装备|喂|施法|阅读|休息|上楼|下楼|离开|开心|出发|"
    r"机关|关卡|关于|开口|开通|开关|开头|开局|打开方式|开锁|上锁|锁住|钥匙|踢|踹|砸|撬|撞|敲|拆|听|陷阱|远|走|进门|出门|路到|移动|搜|"
    r"法术|书|卷轴|背包|箱|袋|容器|药|物品|窗|菜单|设置|暗门|门口|门边|门外|门后|"
    r"[两俩二三四五六七八九十百零0-9]"
)
VERB = re.compile(
    r"(?P<open>打开|推开|拉开|开启|开开|开)|"
    r"(?P<close>关上(?![边方面头侧角])|关掉|关闭|关严|关好|关关|关|带上|掩上|合上|合拢|合起来)"
)
SIDE = re.compile("左上|左下|右上|右下|东南|东北|西北|西南|头顶|[左右上下东西南北]")
NAME = re.compile(r"门|[这那一]扇(?!门)")

# A sentence before the request must identify a target, address the client,
# or describe a situation. A classifier must not turn an arbitrary preface
# (including speech addressed to another character) into an instruction.
ADDRESS = re.compile(
    r"(?:劳驾|麻烦你?|帮个忙|请|快点?|快|行了?|唔|嗯|好嘞?|来+|诶|哎+|赶紧|拜托)"
)
SITUATION = re.compile(
    r"危险|安全|挡|挤|太黑|出路|出[去来]|追|进来|被困|外头|怪物|我站|我在|我准备|咱往"
)
LEAD = re.compile(
    r"(?:请|麻烦|劳驾|替我|帮|拜托|给|现在|这回|快|赶紧|先|就|直接|试|顺手|随手|咱|来|"
    r"我(?:想|要|得|来|准备|打算)|把|将|向|往|朝|在|对着|"
    r"开|关|推|拉|打|带|掩|合|门|[这那]扇|[这那]道|房门|旁边|附近|紧挨着|身边|"
    r"斜?[左右东西南北上下]|头顶|(?:我|正)[左右东西南北上下])"
)


def candidate(text):
    """Only propose a bounded action. The native game must still verify its target."""
    if not text.isprintable() or not 2 <= len(text) <= 64:
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    s = re.sub(r"([左右])斜([上下])", r"\1\2", s)
    if (
        not re.fullmatch(r"[\u3400-\u9fff,]+", s)
        or s.count(",") > 1
        or BLOCK.search(s)
        or len(NAME.findall(s)) != 1
    ):
        return None
    # Distinguish an observed door state from the single requested action.
    # A state adjective may describe only a door in the opposite state.
    state = re.findall(r"(关着|开着)(?:的|那|这|,)", s)
    if len(state) > 1:
        return None
    if state:
        s = s.replace(state[0], " ", 1)
    if re.search(
        r"[开关]下(?![边方面头侧角])|[开关]着|[开关]的|[开关]过|[开关]了$|东西|上下|左右|一下[左右]|[上下一]层",
        s,
    ):
        return None
    verbs = list(VERB.finditer(s))
    if len(verbs) != 1:
        return None
    verb = verbs[0]
    if state and (state[0] == "开着") != (verb.lastgroup == "close"):
        return None
    if "," not in s and not LEAD.match(s):
        return None
    if "," in s:
        before, after = s.split(",")
        if not before or not after:
            return None
        if verb.start() < len(before):
            if not LEAD.match(before):
                return None
            if not (SIDE.search(after) or re.fullmatch("谢谢[啦啊]?", after)):
                return None
        elif not LEAD.match(after) or not (
            NAME.search(before)
            or SIDE.search(before)
            or ADDRESS.fullmatch(before)
            or SITUATION.search(before)
        ):
            return None
    # Commentary on an action can itself start with 把. Reject assertions
    # about cost, safety or consequences even when the imperative prefix fits.
    tail = s[verb.end() :]
    if re.search(
        r"风险|危险|安全|代价|浪费|消耗|回合|后果|导致|划算|害怕|很|太|可能|似乎|好像|会|更好|容易|有用|必要",
        tail,
    ):
        return None
    rest = s[: verb.start()] + " " + s[verb.end() :]
    directions = SIDE.findall(rest.replace("一下", ""))
    if len(directions) > 1:
        return None
    plan = dict(op=verb.lastgroup, door=True)
    if directions:
        plan["direction"] = COMPASS[directions[0]]
    elif re.search("[这那它]|刚|看过|点过|选中|所指", s):
        plan["door_reference"] = True
    else:
        plan["door_implicit"] = True
    return plan
