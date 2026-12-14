"""Read-only help for the stock tty bindings used by the local client."""

import re
import unicodedata

import route_words
from doors import COMPASS
from nhtty import DIR_CN, DIRECTIONS

HINT = "请一次问一个动作的键位，例如「开右边的门按什么键」。没有发送按键。"
BUSY = "请先处理当前提示，回到地图再查键位。没有发送按键。"
KEY = re.compile(
    r"(?<!关)键|快捷方式|按法|字母|哪几下|[Ss][Hh][Ii][Ff][Tt]|哪个?按钮|什么按钮|按(?:哪|啥|什么|几|[大小]于号)|"
    r"怎么按|如何按|怎样按|咋按|敲(?:哪|啥|什么)|[按敲].{0,4}(?:字母|符号|组合)"
)
QUESTION = re.compile(
    r"哪|什么|啥|怎|如何|咋|几|查|告诉|请问|教|求|忘|不知道|不记得|[?？]|"
    r"提示|快捷键|键位|按法|按键|对应|原版键|热键|键是|键叫"
)
OTHER = re.compile(
    r"然后|接着(?!玩)|顺便|同时|并且|或者|先.+再|又.+又|再(?!说一遍)|"
    r"不用(?:提醒|讲|说|教|显示)|不需要|没让|已经会|同事|问了|试过|说过|说的|抄|输入法|"
    r"假设|要是哪|假如哪|如果哪|照上|改到|改成|设到|绑定|抱怨|既然|分别|之后|以后|完.+再|两个操作|同一个键|"
    r"^他|^她|^别人|^我知道|^我明白|以为|查到了|想起来了|"
    r"朋友|别人|有人|队友|日志|文章|教程|写一|题目|字幕|通知|问过|问我|这句话|几个字|比如|举个例|"
    r"不对|取消|算了|先不|不用解释|没问|(?<!没)记起|(?<!没)记住|不用查|别再|别显示|已经知道|"
    r"(?:帮我|替我|麻烦|请你?|直接|现在|给我)按(?:下|一下)?(?!哪|什么|啥)|"
    r"转述|翻译|写着|喊(?!饿)|他问|她问|举例|示例|复述|不要告诉|别告诉|不用告诉|"
    r"改键|(?<!怕)按错|按过|已经按|刚才按|按了|按完|按住|没反应|失灵|坏了|[「」『』“”《》]|"
    r"(?:帮我|替我|给我|直接)(?:发|敲|执行)|别(?:理|给|说|光|提示|教|解释|讲)|不想(?:看|问|查|听)|(?<!要)不要|不关心|除非|下次|"
    r"(?:才|现在|已经)知道|学会|试了一下|后来|问的|不是问|教他|教她|读档|面板|攻略|都列|和查看|"
    r"(?:背包|物品栏|包里).*(?:哪个|什么)字母|不想知道|(?:改|重设|自定义).{0,12}键|(?:照|按[这那]).{0,5}方向键.{0,6}走到"
)
_ROUTE = re.compile(
    r"路线|路径|走法|的路|指路|每一步|走到|走过去|怎么走|往哪走|"
    r"(?:去|回|到|前往|抵达).{0,20}方向键|(?:去|到).{0,16}(?:怎么按|按哪|按什么|按啥|敲哪)"
)
_ARRIVED = re.compile(
    r"站在|站到|站上|脚下|脚底|(?:走|挪|来|站)?到[^,。]{1,12}(?:了|以后|之后|时)"
)


def route_question(s):
    """Only pass a destination question to the read-only path parser."""
    if not _ROUTE.search(s) or "光标" in s:
        return None
    # A named route or order of directions can start on the current square.
    # Otherwise an arrival clause usually describes where a command is used.
    explicit = re.search(r"路线|路径|走法|每一步|依次|顺序", s)
    if not explicit and (
        _ARRIVED.search(s) or re.search(r"到了|刚(?:才)?走到|远看|远眺", s)
    ):
        return None
    if not explicit and not route_words.has_destination_cue(s):
        return None
    if re.search(r"回去|回楼上|回上一层|去下一层|下去|上去", s) and not re.search(
        r"方向键|路线|走到|去.+梯", s
    ):
        return None
    # Preserve the existing destination, ambiguity and action checks. A player
    # offering to do the typing isn't asking for a new keyboard binding.
    s = re.sub(r"(?:我?自己按键|按键我(?:自己)?来|键我自己按)[,。]?", "", s)
    s = s.replace("怎么按键走", "怎么走").replace("按键顺序", "方向键顺序")
    if re.search(r"路线|路径|走法|怎么走|每一步", s):
        s = s.replace("按键", "键")
    return re.sub(r"的(?=边上|旁边)", "", s)


SIDE = re.compile(r"左上|左下|右上|右下|东北|东南|西北|西南|[左右上下东西南北]")
TOPICS = {
    "inventory": r"背包|物品栏|道具栏|行囊|包裹|随身物品|身上带|身上所有|包里|库存|带了(?:啥|什么)|带着什么",
    "look": r"脚下|脚底|脚边|所在格|当前格|站的这格|站的地方|底下|我站的|自己这格|地面|地上",
    "glance": r"远看|隔.{0,4}格查?看|远处|远眺|离得.{0,2}远|另一格|光标|地图上|别的格|其他格|那一格|那个格",
    "search": r"搜|查找|找.{0,4}(?:暗门|密门|陷阱|隐藏)",
    "wait": r"站定|原地等|耗(?:掉)?这?一(?:回合|轮)|这一轮.{0,2}过去|等待|等一|等几|原地不动|不动弹|留在原地|让时间|混一轮|待机|休息|跳过|空过|过一回合",
    "pickup": r"捡|拾|拿起|拿地上|拿走|收起",
    "drop": r"丢|扔下|扔掉|脚底搁|放下|(?:放|卸)[到在回]?(?:地|脚下)|地上放|弃掉",
    "eat": r"吃|进食|食用|啃|充饥|消耗.{0,3}食物",
    "ascend": r"上楼|楼上|上去|上一层|上层|上台阶|往上爬|上行楼梯|向上的?楼梯|爬上|楼梯.*往上回",
    "descend": r"下楼|楼下|下去|下一层|下到[二三四五六七八九十\d]+层|下层|下台阶|往下爬|下行楼梯|向下的?楼梯|爬下",
    "save": r"存档|存盘|存游戏|存了|保存|存下?进度|存起来|存个档|存一下档",
    "open": r"开|推门",
    "close": r"关|合上|合起来|带上|掩上",
    "move": r"移动|平移|踩过去|[左右上下东西南北]一格|走|挪|迈|行进|方向|前进",
}
TOPICS = {name: re.compile(pattern) for name, pattern in TOPICS.items()}

# The example is a draft chosen from this table, never text copied from a player.
GUIDE = {
    "inventory": ("背包", "查看背包", "查看随身物品和对应字母。"),
    "look": ("脚下", "看看脚下", "查看当前格的物品或地形。"),
    "glance": (
        "远看",
        "看看右边那一格",
        "移动光标到目标格，再按 ; 查看。首次使用时按原版提示翻页。",
    ),
    "search": ("搜索", "搜索一次", "搜索身边的隐藏目标，会消耗回合。"),
    "wait": ("等待", "等一回合", "英文句号让角色在原地等一回合。"),
    "pickup": ("拾取", "捡起来", "按英文逗号拾取脚下物品，有菜单时按提示选择。"),
    "drop": ("放下", "放下一份口粮", "出现物品提示后，再选背包里的字母。"),
    "eat": ("进食", "吃一份口粮", "先核对食物来源。原版可能先问要不要吃地上的食物。"),
    "ascend": ("上楼", "上楼", "站在上行楼梯上使用。离开第一层可能结束本局。"),
    "descend": ("下楼", "下楼", "站在下行楼梯上使用。"),
    "save": ("存档", "存档", "大写 S 会询问是否存档并退出。确认前先核对提示。"),
    "open": ("开门", "开门", "看到方向提示后，再选相邻的门。"),
    "close": ("关门", "关门", "看到方向提示后，再选相邻的门。"),
    "move": (
        "移动",
        "往右走一步",
        "方向键可走一步。斜向用左上 y、右上 u、左下 b、右下 n。",
    ),
}


def subject(s):
    s = s.replace("当前进度", "进度")
    s = re.sub(r"(?:开着|关着|敞开)的?|刚[上下]楼", "", s)
    s = re.sub(r"^刚(?:刚|才)?(?:走|捡|拿|挪)[^,。]*[,。]", "", s)
    s = re.sub(r"^(?:我)?(?:已经)?(?:走到|挪到)[^,。]+了[,。]", "", s)
    if "。" in s:
        sentences = [p for p in s.split("。") if KEY.search(p)]
        if len(sentences) != 1:
            return None
        s = sentences[0]
    matches = {op for op, p in TOPICS.items() if p.search(s)}
    if "门" not in s and "这扇" not in s:
        matches -= {"open", "close"}
    if "search" in matches and re.search("暗门|隐藏|密门", s):
        matches -= {"open", "close"}
    if matches & {"pickup", "drop", "eat"}:
        matches -= {"look", "inventory"}
    if "look" in matches and _ARRIVED.search(s):
        matches.discard("move")
    if (
        "move" in matches
        and "glance" in matches
        and not re.search(r"看|查|光标|瞧|观察", s)
    ):
        matches.discard("glance")
    if "move" in matches and "wait" in matches and "移动" in s:
        return None
    if matches & {"ascend", "descend"}:
        matches.discard("look")
    if matches & {"ascend", "descend", "open", "close", "pickup", "glance", "wait"}:
        matches.discard("move")
    if len(matches) != 1:
        return None
    return matches.pop()


def direction(s):
    s = re.sub(
        r"关上(?![面方边侧头])|(?:合|带|掩)上|一下|(?:教|说|问|告诉我|查|讲|看|告知|提醒|提示)下(?![面边方侧头])|上下文|键盘上|几下|屏幕上|上回|上次|东西|按下|手上|身上|地图上",
        "",
        s,
    )
    s = re.sub(r"([左右])斜([上下])", r"\1\2", s)
    sides = {COMPASS[w] for w in SIDE.findall(s)}
    if len(sides) > 1:
        raise ValueError("ambiguous direction")
    return next(iter(sides), None)


def parse(text):
    if not KEY.search(text):
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip()
    result = dict(op="help", key_query=True)
    s = re.sub(r"(?:不要|别|不用)(?:帮我|替我|给我|直接)?按(?:键)?[。!]?$", "", s)
    s = re.sub(r"^(?:我)?不想移动[,。]", "", s)
    s = re.sub(r"^(?:我)?记不住", "忘了", s)
    s = re.sub(r"((?:站在|到)[^,。]{1,12}(?:格|楼梯))(?:以后|之后)", r"\1", s)
    if "还是" in s and not re.search(r"大写|小写|大于号|小于号", s):
        return result
    if re.search(r"^我知道.+但我不知道", s):
        s = s[3:]
    if not text.isprintable() or len(s) > 100 or OTHER.search(s):
        return result
    if path := route_question(s):
        return dict(result, key_path=path)
    if (
        not QUESTION.search(s)
        and not KEY.search(s.replace("键", ""))
        and not s.endswith("键")
    ):
        return result
    topic = subject(s)
    if topic:
        if topic in ("open", "close", "move"):
            try:
                side = direction(s)
            except ValueError:
                return result
            if side:
                result["key_direction"] = side
        result["key_topic"] = topic
    return result


def describe(intent, bindings):
    topic = intent.get("key_topic")
    if topic not in GUIDE:
        return None, HINT
    title, example, reply = GUIDE[topic]
    side = intent.get("key_direction")
    keys = (
        []
        if topic == "move"
        else [bindings["inspect" if topic == "inventory" else topic]]
    )
    if topic in ("open", "close", "move"):
        keys.append(DIRECTIONS[side] if side else "方向")
        if side:
            name = DIR_CN[side]
            if topic == "move":
                title = f"向{name}走一步"
                example = f"往{name}走一步"
                reply = "按一次移动一格，前方有目标时请先核对。"
            else:
                title = (
                    ("打开" if topic == "open" else "关闭")
                    + name
                    + ("边" if side in ("w", "e") else "方")
                    + "的门"
                )
                example = title
    elif topic == "glance":
        keys += ["移动光标", bindings["glance"]]
    elif topic == "drop":
        keys.append("物品字母")
    return dict(topic=topic, title=title, keys=keys, example=example), reply
