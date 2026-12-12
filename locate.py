"""Find visible symbols without entering a game command or inferring a route."""

import re
import unicodedata

from surroundings import _offset

TARGETS = {
    "down": (">", "下楼梯或下行梯子"),
    "up": ("<", "上楼梯或上行梯子"),
    "pet": ("", "高亮的宠物"),
    "gold": ("$", "地上的金币"),
    "plus": ("+", "关着的门或法术书"),
    "food": ("%", "食物或尸体"),
    "potion": ("!", "药水"),
    "fountain": ("{", "喷泉或水槽"),
    "trap": ("^", "陷阱或传送门"),
}
HINT = "请只问一个地图目标的位置，例如「下楼梯在哪」。没有移动角色。"
UNSUPPORTED = "我还不能确定这个目标的位置。可以点地图上的符号远看，或问「宠物在哪」。"
_NOUNS = {
    "down": r">|大于号|下楼|下行|下层|下一层|楼下|更深一层|[往朝向]下(?:走|去|爬|通)?的?(?:那道|那条|那座|那段)?(?:楼?梯|台阶)|下去的|通往下",
    "up": r"<|小于号|上楼|上行|上层|上一层|楼上|[往朝向]上(?:走|去|爬|通)?的?(?:那道|那条|那座|那段)?(?:楼?梯|台阶)|上去的|通往上|回楼上",
    "pet": r"宠物|小?跟班|跟宠|伙伴|同伴|随从|我养的|跟着我|跟在我|高亮的那只|猫咪|狗狗|小狗|小猫|小马|猫猫|狗子|家猫|爱宠|跟丢的那只",
    "gold": r"\$|美元|美金|金币|金钱|金块|金子|钱币|地上的?钱|有钱捡|钱堆|一堆钱|硬币",
    "plus": r"\+|加号|十字|(?<!送)门(?!户)|法术书|魔法书",
    "food": r"%|百分号|食物|吃的|干粮|口粮|粮食|食品|食材|尸体|尸首|遗体",
    "potion": r"叹号|药水|药剂|药瓶|瓶子|!(?=在|的|符号|标记|圈|标)|(?<=符号)!",
    "fountain": r"\{|左?[大花]括号|喷泉|饮水泉|水槽|水龙头|洗手池|水源|泉水",
    "trap": r"\^|脱字符|插入符|尖号|陷阱|机关|地坑|陷坑|传送门|传送点",
}
_PATTERNS = {kind: re.compile(pattern) for kind, pattern in _NOUNS.items()}
_QUERY = re.compile(
    r"哪儿|哪一?边|哪方|在哪|哪一?格|哪处|哪几?个?地方|哪去|哪了|哪有|哪些地|哪些屋|哪里|哪几格|哪一?侧|哪个角落|在第几行|所在的行列|在我正?[东南西北左右上下]|在第几个房间|什么方向|在我?左边还是右边|何处|哪里|哪块|什么地方|所在的格|哪头|坐标|位置|方位|哪个方向|多远|几格"
)
_POINT = re.compile(
    r"标出|标注|标下|标一下|标记|标上|标个|标一标|做个记号|圈[出一起来上下]|高亮(?!的|那|宠物)|指[出下明给个一指]|定位|找(?!到了)|寻|显示|点亮|点出来"
)
_AREA = re.compile(
    r"地图|图上|图里|地上|地面|地板|本层|房间|这一?层|地城|这儿|这里|附近|周围|视野|眼前|身边|屏幕|画面|能看[见到]|能瞧见|在不在视野|露在外面|已探明|探索过|角那片|可见"
)
_EXISTS = re.compile(
    r"有没|(?:有|画了|看见|出现过).{1,14}(?:[吗么嘛没不]|没有)(?:$|[?,])|还在这一?层|看得[见到]|能看[见到]|看得到|还在.{0,8}吗|能瞧见|在不在|躺着.{1,8}没|露在外面|露出来"
)
_OTHER = re.compile(
    r"暗门|搜索|找到了|搜一下|花.{1,6}[轮次回]|设置|比较值|值吗|开关|功能|换成|背包|行囊|身上|手里|随身|袋|包里|物品栏|装备|钱包|账单|余额|库存|脚下|箱子|带了|袋里"
    r"|比价|怎么(?!没瞧见)|为什么|为啥|为何|如何|按键|教程|建议|应该|值得|攻略|有用|能吃吗|安全吗|意义|危险|代表|意思|作用"
    r"|有多少|多少[枚份瓶]|几[枚瓶份]|重量|价格|鉴定|诅咒|属性|状态|血量|颜色|种类|长什么|有些什么|有什么|有啥|具体是|是什么|是啥|是谁|是门吗|是书吗|认一下|哪种|物种|远看"
)
_STOP = re.compile(
    r"没问|等(?!级)|稍等|暂停|延后|没要|没叫|没请|没打算|没想|没让|一般|通常|常见|在哪几层|在哪一层|哪几层|第几层|经常|问我|问过|问你|让我问|请教|语音|比较容易"
    r"|别(?!的)|不(?:要|用|必|想|该|许|急|是|能给|再|肯|让|愿意)|无需|禁止|莫|甭|取消|撤回|算了|没说|没让|说错|打错"
    r"|如果|假如|假设|倘若|除非|一旦|的话|要是|等到|以前|以后|之前|过会|待会|稍后|明天|下回|再说|才会"
    r"|说过|说的|他说|她说|听说|转述|翻译|复述|引用|举例|例如|输入|台词|[“”「」『』‘’\"'《》]"
    r"|再去|然后|接着|随后|顺便|同时|并且|分别|还要|以及|或者|之后|顺手|、|和|还有.*[也都]标|两种|两个目标"
    r"|去找|去拿|过去|带我去|前往|走到|靠近|靠过去|移动|挪|往前|跑到|走几步|走一步|走两步|退后|爬上|爬下"
    r"|开门|关门|打开|关上|踢|拿起|拾|(?<!没)捡|放下|取出|扔(?!着)|(?<!跟)丢|用掉|喝掉|吃掉|喂|购买|等待|检查|搜索|解除|跳|拆"
    r"|隐藏|暗门|密门|没发现|未发现|未探|探测|排查|未知|隐形"
)
_SIMPLE = re.compile(
    r"(?:请|请帮我|帮我)?(?:(?:标出|标记|找到|找找|圈出|指出|定位)"
    r"(?:地图上|图上|地上)?的?(?:下楼梯|上楼梯|宠物|金币|加号|食物|药水|喷泉|陷阱|[+>$<%{^])"
    r"|(?:地图上|图上|地上)?的?(?:下楼梯|上楼梯|宠物|金币|加号|食物|药水|喷泉|陷阱|[+>$<%{^])"
    r"(?:在(?:哪|哪儿|哪里|哪边|何处)|的位置)|(?:地图上|图上|地上|这一?层)(?:有没?有?)"
    r"(?:下楼梯|上楼梯|宠物|金币|加号|食物|药水|喷泉|陷阱)(?:吗|么)?)"
    r"(?:呢|啊|呀|吧)?"
)


def spans(line, target):
    return (m.span() for m in _PATTERNS[target].finditer(line))


def mentions(line):
    return [name for name, pattern in _PATTERNS.items() if pattern.search(line)]


def rejected():
    return {"op": "unsafe", "locate_error": True}


def parse(text, broad=True):
    line = re.sub(r" +", "", unicodedata.normalize("NFKC", text)).strip("。?~")
    if not line or len(line) > 160 or not line.isprintable():
        return None
    # A where-question about stairs must not fall through to ascend/descend,
    # even if there is not enough information to tell which set of stairs.
    stair_query = ("梯" in line or "楼" in line) and "找到了" not in line
    where, point = _QUERY.search(line), _POINT.search(line)
    visible = _AREA.search(line)
    exists = visible and _EXISTS.search(line)
    if not (where or point or exists):
        return None
    if re.search(
        r"查查|看清|瞅一眼|瞧一眼|我想看下|看看那个|辨认|帮我认", line
    ) and not re.search(r"在哪|哪里|哪儿|哪个方向", line):
        return None
    # These qualifiers restrict the display, not the player's equipment.
    line = re.sub(r"^(?:走之前先|不管具体是啥,|先别走,)", "", line)
    line = line.replace("是不是在", "在")
    line = re.sub(r"代表(?=门或|药水的)", "", line)
    line = re.sub(r",?(?:我自己过去|什么颜色的都行|别动角色)$", "", line)
    line = re.sub(r"代表(.+)的([+>$<%{!^])(?=圈|标)", r"\1\2", line)
    if _OTHER.search(line):
        return rejected() if stair_query else None
    line = re.sub(r'[「“"‘]([+$<>!%{^])[」”"’]', r"\1", line)
    line = re.sub(r"(?<=个)!(?=,|的|$)", "感叹号", line)
    if (
        line.endswith("!")
        and re.search("找|标|圈", line)
        and not any(p.search(line[:-1]) for p in _PATTERNS.values())
    ):
        if re.search(r"(?:地图|图里|图上|地上|符号|标记)(?:的)?!$", line):
            line = line[:-1] + "感叹号"
    targets = mentions(line)
    if not targets and (stair_query or re.search(r"水池|河流|湖泊|水域|熔岩", line)):
        return dict(rejected(), unsupported=True)
    if not targets:
        # Limit experimental semantic recovery to an explicit location request.
        if visible and (where or point) and not _STOP.search(line) and broad:
            return dict(rejected(), recover_location=True, unsupported=True)
        if where and (point or visible or re.search("离我|离角色|最近的", line)):
            return dict(rejected(), unsupported=True)
        return None
    # A question about lootable objects is separate from an order to pick them up.
    order = re.sub(r"有(?:金币|钱|药水)捡(?:啊|呀|吗|呢)?$", "有", line)
    order = order.replace("看过去有", "看见有")
    order = re.sub(r"(?:喷泉和水槽|水槽和喷泉)", "喷泉水槽", order)
    order = (
        order.replace("分别在哪", "在哪")
        .replace("能捡到", "可见")
        .replace("能捡的", "可见的")
    )
    order = re.sub(r"(?:喷泉|泉水)或者水槽|门或者(?:魔法书|法术书)", "同类符号", order)
    if len(targets) > 1 or _STOP.search(order) or len(line) > 80:
        return rejected()
    target = targets[0]
    if _SIMPLE.fullmatch(line):
        return {"op": "locate", "target": target}
    if not broad:
        return rejected()
    return {"op": "locate", "target": target, "broad": True}


def cells(frame, target):
    """Use only the 79 by 21 dungeon, excluding the player, text and status lines."""
    glyph = TARGETS[target][0]
    pets = {tuple(p) for p in frame.pets or []}
    result = [
        [x, y]
        for y in range(1, 22)
        for x, c in enumerate(frame.at(y)[:79])
        if (x, y) != (frame.x, frame.y)
        and c.strip()
        and ((x, y) in pets if target == "pet" else c == glyph)
    ]
    return sorted(result, key=lambda p: max(abs(p[0] - frame.x), abs(p[1] - frame.y)))


def describe(game, target):
    frame = game.frame
    if (
        frame.mode != "play"
        or game.pending
        or game.native_menu
        or target not in TARGETS
    ):
        return HINT
    found = cells(frame, target)
    game.locate_info = {"target": target, "cells": found}
    glyph, description = TARGETS[target]
    label = f"{glyph}（{description}）" if glyph else description
    if not found:
        return f"当前地图上没有显示{label}。"
    where = "、".join(_offset(x - frame.x, y - frame.y) for x, y in found[:3])
    prefix = "最近三处" if len(found) > 3 else "相对位置"
    return f"{label}共 {len(found)} 处。{prefix}为{where}。"
