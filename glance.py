"""Resolve one inspection request against the current visible tty map."""

import re
import unicodedata

import farlook
import glance_text
from nhtty import OFFSET

HINT = "没有远看。请指定相邻的一格，或点击地图上要查看的符号。"
_DIR = {
    "左上": "nw",
    "右上": "ne",
    "左下": "sw",
    "右下": "se",
    "西北": "nw",
    "东北": "ne",
    "西南": "sw",
    "东南": "se",
    "左": "w",
    "右": "e",
    "头顶": "n",
    "我底下": "s",
    "上": "n",
    "下": "s",
    "西": "w",
    "东": "e",
    "北": "n",
    "南": "s",
}
_ALIASES = {
    "pet": (
        r"(?:跟着我|跟在我|跟我|我养|我带|我家|高亮|开局送我)(?:的)?"
        r"(?:在?屁股后头|一块儿?下来|身边|跑|走)?(?:的)?(?:[那这][只个]|[这那]?小动物|[这那]?小家伙|动物)?"
        r"(?:小?伙伴|小?跟宠|宠物|[这那]?小动物|[这那]?小家伙|跟班|同伴|随从)"
        r"|宠物|跟宠|跟班|伙伴|同伴|随从"
        r"|(?:跟着我|我养|我带|我家|高亮|开局送我)(?:的)?[那这]只"
        r"|跟在我(?:屁股)?后(?:头|面)的?那只|(?:我养|我带|跟着我|陪着我)的(?=.{0,9}(?:猫|狗|动物))"
        r"|我(?:这把)?养了(?=.{0,4}[啥猫狗])"
    ),
    "plus": r"(?:十字(?:号|形|标记)?的?)?(?:加号|\+)|十字(?:号|形|标记)?",
    "gold": r"美元(?:符号|号)?|美金(?:符号|号)?|(?:金币|金钱|钱币|钱袋|钱)的?(?:符号|图标|标记)|\$",
    "direction": r"头顶|我底下|[左右][上下]|[东西][南北]|[左右南北]|(?<!东)西|东(?!西)|"
    r"(?<![一脚底地格图身面墙门剩])(?:上|下)(?=面|边|方|侧|[一1]格|那格|这格)|"
    r"(?<=[向往朝正])(?:上|下)(?=头|的|是|有|看|瞧|瞅|数|$)",
}
_TARGET = re.compile("|".join(f"(?P<{k}>{v})" for k, v in _ALIASES.items()))
_SEE = r"看看|看|远看|查看|瞅瞅|瞧瞧|观察|辨认|识别|瞧|瞅|打量|端详|认认|认出|认得|认一下|分辨|告诉我|弄清|查一下|查下|查查"
_WHAT = r"什么|啥|谁|哪种|哪类|是不是|是个|怎么回事|是[一本扇只个小]*(?:门|书|法术书|猫|狗|钱|金[币子])|有几"
_REQUEST = re.compile(f"{_SEE}|{_WHAT}")
_SIMPLE = re.compile(
    r"(?:请|请你|帮我|能不能|我想|麻烦)?(?:帮我)?"
    r"(?P<verb>远看|查看|看看|瞧瞧|瞅瞅|观察|看|瞧|瞅)?(?:一下)?"
    r"(?:地图上|图上|地上|屏幕上|我身边|我|我的)?的?(?:这|那)?(?:个|只)?(?:正)?@"
    r"(?:边|面|侧|方|角|方向)?(?:的)?(?:这|那)?(?:一|1)?(?:个|只)?(?:格子|格|符号|标记)?"
    r"(?P<query>(?:里|上)?(?:是|有)?(?:个)?(?:什么|啥|谁|门还是书|书还是门)(?:东西|玩意|动物|意思)?)?"
    r"(?:啊|呀|吧|呢|吗)?"
)
_STOP = re.compile(
    r"不(?!是|清|懂|像|$)|(?<!是)不是|(?<!识)别(?!的|一下)|不要|不用|莫|取消|算了|停止|甭|禁止|没让|别动手|说错|打错|撤回|改口|当我没说|待会|过会|稍后|晚点|下回|下次|明天"
    r"|如果|假如|假设|若|要是|的话|除非|倘|万一|只要|等到|才会|之前|以后|等|回合|有必要|需要|能否先|消耗|得先|是否要|是否能|适合|要不要|可以不|该不该"
    r"|据说|听说|别人|[他她人谁]说|说过|说的|有人|举例|例如|转述|台词|翻译|复述|[“”「」『』‘’\"'《》]"
    r"|打算|想过|说完|说要|询问|问你|意思是|教程|告诉他|刚才|上次|以前"
    r"|再(?!说)|(?<!紧)接着|然后|随后|顺便|同时|并且|一起|都看|各自|分别|全部|所有|、|和|以及|或者|之后|还要|再捡"
    r"|走|挪|移动|前进|进去|进门|进入|穿过|过去|退回|返回|离开|钻进|推开|去到|靠近|跑|开门|关门|打开|关上|拾|捡|吃|喝|摸|拿|取|放进|扔|踢|推|购买|买下|搜索|等一|读|喂|施法|攻击"
    r"|为什么|为啥|怎么(?!回事|有个)|如何|应该|攻略|建议|是否该|有用|用途|作用|规则|技巧|好不好|值得|最好|在哪|哪里|通常|一般|快捷键|按键|总是"
    r"|隐藏|密门|未探|看不到|背后|底下|下面藏|属性|价值|价格|诅咒|状态|陷阱|背包|装备|血量|钱包|等级|名字|脚下|周围|好感"
    r"|(?:[0-9一二两三四五六七八九十百]{2,}|[02-9二两三四五六七八九十百几多])(?:个)?[格步只处]|远(?!看)|尽头|墙角|角落|隔(?!壁)|最@|距离|以外|之外"
)


# In a location phrase two perpendicular, one-square offsets can name one
# diagonal. Two targets, verbs of motion or any longer distance stay distinct.
_AXIS = r"([上下左右东西南北])(?:边|面|方|侧|去)?(?:数|偏)?[一1]格"
_PAIR = re.compile(
    _AXIS + r"(?:,|、)?(?:再)?(?:横|竖|纵)?(?:向|着)?(?:往|向|朝|偏)?" + _AXIS
)
_STILL = r"(?:先)?(?:别|不要|不)(?:走过去|挪窝|移动角色|移动|走|动|捡)|脚下不算"
_BOUNDARY = re.compile(rf"^(?:{_STILL}),|,(?:{_STILL})$")
_VECTOR = {_DIR[k]: k for k in ("左上", "左下", "右上", "右下")}
_INVERSE = {offset: direction for direction, offset in OFFSET.items()}


def _diagonals(line):
    pair = _PAIR.search(line)
    if not pair:
        return line
    a, b = (OFFSET[_DIR[d]] for d in pair.groups())
    direction = _INVERSE.get((a[0] + b[0], a[1] + b[1]))
    if direction not in _VECTOR or _PAIR.search(line, pair.end()):
        return None
    return line[: pair.start()] + _VECTOR[direction] + "一格" + line[pair.end() :]


def rejected():
    return dict(op="unsafe", glance_error=True)


def parse(text, broad=True):
    """A target points to one cell only. The optional classifier never selects a location."""
    line = re.sub(r" +", "", unicodedata.normalize("NFKC", text)).strip("。?!~")
    if "远看坐标" in line:
        at = re.fullmatch(r"远看坐标([0-9]{1,2}),([0-9]{1,2})", line)
        if at:
            x, y = map(int, at.groups())
            if farlook.map_cell(x, y):
                return dict(op="glance", target=f"{x},{y}")
        return rejected()
    # Quotes around one glyph are distinct from quoting a whole instruction.
    line = re.sub(r'[「“"‘]([+$])[」”"’]', r"\1", line)
    if not _REQUEST.search(line):
        return None
    # Only a separate clause fixing the hero in place can be removed.
    # A negation on the inspection itself always survives this step.
    line = _BOUNDARY.sub("", line).replace("能不能", "能").replace("头顶上", "头顶")
    line = _diagonals(line)
    if not line:
        return rejected()
    matches = list(_TARGET.finditer(line))
    if not matches:
        return None
    if not re.search(_WHAT, line) and re.search(
        r"看反|看岔|看错|看不见|再说|看着办|看着处理", line
    ):
        return None
    if (
        len(matches) != 1
        or not line.isprintable()
        or len(re.findall(r"(?:[一1]|两|二|几|半)[格步]", line)) > 1
    ):
        return rejected()
    if re.search(r"(?:地图|屏幕|画面)的?[左右][上下]角|最[上下左右东西南北]", line):
        return rejected()
    match = matches[0]
    target = (
        _DIR[match[0]]
        if match.lastgroup == "direction"
        else {
            "pet": "pet",
            "plus": "+",
            "gold": "$",
        }[match.lastgroup]
    )
    template = line[: match.start()] + "@" + line[match.end() :]
    strict = _SIMPLE.fullmatch(template)
    if strict and (strict["verb"] or strict["query"]):
        return dict(op="glance", target=target)
    # Ignore motion words within a complete noun phrase, e.g. the animal following me.
    # Do not grant the same exception to any other part of the sentence.
    if not broad or len(line) > 80 or _STOP.search(template):
        return rejected()
    return dict(op="glance", target=target, broad=True)


def resolve(frame, target):
    if target in OFFSET:
        dx, dy = OFFSET[target]
        return [(frame.x + dx, frame.y + dy)]
    if target == "pet":
        return [tuple(pet) for pet in frame.pets or []]
    if target in ("+", "$"):
        return [
            (x, y)
            for y in range(1, 22)
            for x, c in enumerate(frame.at(y)[:79])
            if c == target
        ]
    if re.fullmatch(r"[0-9]{1,2},[0-9]{1,2}", target):
        return [tuple(map(int, target.split(",")))]
    return []


def inspect(game, target):
    choices = resolve(game.frame, target)
    if not choices:
        return "地图上没有显示这个目标。请点击一个可见的符号。"
    if len(choices) != 1:
        return f"地图上有 {len(choices)} 个匹配目标，请点击要查看的那一格。"
    x, y = choices[0]
    result = farlook.inspect_cell(game, x, y)
    if not result.ok:
        if result.reason in ("invalid_cell", "unknown_cell"):
            return "这一格没有可查看的符号。查看自己脚下请说「看看脚下」。"
        return "画面或远看提示有变化，已停止。" + game.hint()
    game.native = result.message
    game.glance_info = dict(x=x, y=y, glyph=result.glyph, detail=result.detail)
    return f"坐标 {x},{y} · {result.glyph} · {glance_text.describe(result)}"
