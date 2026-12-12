"""Constrain a second reading to a single door request. No game or key access."""

import re
import unicodedata

from doors import COMPASS

# Keep command and direction extraction independent of classifier scores.
BLOCK = re.compile(
    r"不|别|勿|莫|没|禁止|算了|取消|停|放弃|改|撤|错|换|反悔|随便|任意|另|"
    r"宠物|同伴|队友|伙伴|猫|狗|店主|老板|朋友|玩家|别人|有人|他|她|他们|你们|"
    r"只是在|输入|测试|练习|试验|复述|念|翻译|打法|攻略|按键|台词|原文|记录|建议|考虑|犹豫|可能|"
    r"身后|背后|斜角|对面|身前|对岸|最|第|紧接|回合|时间|次数|几|才|则|若|一有|一听|发现|只在|.+就(?!好|行|成|是)|"
    r"如果|假|一旦|除非|只要|的话|要是|万一|再|等|过会|回头|下次|待|之后|以后|稍后|明天|每天|"
    r"如何|咋|什么|怎么|哪|吗|嘛|呢|么|否|为何|能不能|应该|问|说|叫|喊|建议|要求|希望|让我|"
    r"号令|告诉|字|写|话|命令|指令|提示|演示|引|例|标|屏幕|消息|日志|想知道|想看|显示|查|"
    r"上次|昨天|刚才|已经|刚刚|之前|曾|过去|当时|记得|门.{0,2}了$|过了|"
    r"然后|接着|接下来|顺便|并|同时|以及|或者|还是|接连|重复|所有|每|都|全部|各|"
    r"开锁|上锁|锁住|钥匙|踢|踹|砸|撬|撞|敲|拆|听|陷阱|远|走|进门|出门|路到|移动|搜|"
    r"法术|书|卷轴|背包|箱|袋|容器|药|物品|窗|菜单|设置|暗门|门口|门边|门外|门后|"
    r"[两俩二三四五六七八九十百零0-9]"
)
VERB = re.compile(
    r"(?P<open>打开|推开|拉开|开启|开开|开)|"
    r"(?P<close>关上(?![边方面头侧角])|关掉|关闭|关严|关好|关关|关|带上|掩上|合上|合拢|合起来)"
)
SIDE = re.compile("左上|左下|右上|右下|东南|东北|西北|西南|头顶|[左右上下东西南北]")
NAME = re.compile(r"门|[这那一]扇(?!门)")


def candidate(text):
    """Only propose a bounded action. The native game must still verify its target."""
    if not text.isprintable() or not 2 <= len(text) <= 64:
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if (
        not re.fullmatch(r"[\u3400-\u9fff,]+", s)
        or s.count(",") > 1
        or BLOCK.search(s)
        or len(NAME.findall(s)) != 1
    ):
        return None
    if re.search(
        r"[开关]下(?![边方面头侧角])|[开关]着|[开关]的|[开关]过|[开关]了$|东西|上下|左右|一下[左右]|[上下一]层",
        s,
    ):
        return None
    verbs = list(VERB.finditer(s))
    if len(verbs) != 1:
        return None
    verb = verbs[0]
    rest = s[: verb.start()] + " " + s[verb.end() :]
    directions = SIDE.findall(rest.replace("一下", ""))
    if len(directions) > 1:
        return None
    plan = dict(op=verb.lastgroup, door=True)
    if directions:
        plan["direction"] = COMPASS[directions[0]]
    elif re.search("[这那它]", s):
        plan["door_reference"] = True
    else:
        plan["door_implicit"] = True
    return plan
