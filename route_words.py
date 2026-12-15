"""A displayed path is never a movement command, even when a model is used."""

import re
import unicodedata
from itertools import groupby

import locate
import route_preview
from nhtty import DIR_CN, DIRECTIONS, OFFSET

TARGETS = (set(locate.TARGETS) - {"pet", "trap"}) | {"last"}
HINT = "我只能预览到一个明确目标的路线。试试「到下楼梯怎么走」，或点选一格再问「到那里怎么走」。没有移动。"
LOST = "请先点选地图上的目的地，再问「到那里怎么走」。没有移动。"
_SIMPLE = re.compile(
    r"(?:请问)?(?:到|去)(?:下楼梯|上楼梯|金币|药水|食物|喷泉|加号|门|那里|那儿|刚才那格)怎么走"
)
_CUE = re.compile(
    r"路线|路径|线路|走法|通路|指[个下]?路|经过哪.*格|带路|寻路|找路|路程|条路(?!通了)|的路(?!挺|很|太|有点)|画路|标路|问路|路怎么|路该|路往"
    r"|(?:路|路程).{0,8}(?:标|画|描|亮)|(?:走|行进)(?:哪|几格才)|(?:画|标|划|拉).{0,4}线|(?:走到|去|到|每一步).{0,20}(?:怎么按|按哪|方向键|报.{0,3}方向|的方向|走的格|踩的格)"
    r"|(?:怎么|怎样|咋|如何|往哪|朝哪|哪边|哪条|从哪).{0,14}(?:走|去|过|能到|去到|拐|绕|抵达|靠近|前往)"
    r"|(?:走|绕|通|去|到|离).{0,12}(?:几步|哪条路|哪走|往哪|朝哪|走哪|走几格)"
)
_BLOCK = re.compile(
    r"别|不要|不用|不必|无需|不想|不对|改主意|说错|算啦|不许|不走|不去|不看|不画|不让|禁止|取消|算了|撤|打住|先不|没问|问的是|说的是|当时|曾经|去过了|已经到了|没让|没叫|放弃|甭|莫|不是"
    r"|只有|才给|才画|先确认|如果|假如|假设|一旦|倘|要是|除非|万一|的话|改天|以后|下次|稍后|待会|等我|等到|先等|一会儿|回头再|再说"
    r"|(?<!请)问我|问他|朋友说|朋友问|举例|比如|例如|听说|问过|说过|转述|复述|翻译|引用|台词|输入|[他她人][说问]|[“”「」『』\"'《》‘’]"
    r"|或者|还有|还是|以及|和|两个|两条|分别|各自|全部|所有|再到|然后|接着|随后|顺便|同时|再去|再走|再把|还要|再告诉|再说说|再问|再捡|并且|、"
    r"|出发|照.{0,5}(?:路|走)|按.{0,5}(?:路|走到)|自动|直接走|走起来|执行|带我去|带我走|替我|照着|沿着|按(?:这条|那条|照)?(?:路线|路径)|帮我走|移动|挪动|先走|走过去吧"
    r"|开门|关门|打开|关上|踢|拾|捡|拿起|吃掉|喝掉|搜索|放下|丢|背包|麻袋|袋里|物品栏|手里|身上|暗门|密门|未发现|隐藏|未知"
    r"|有怪|有没有怪|有敌|会不会|路上有|挨打|风险|安全|危险|攻略|值得|按键|命令|快捷|教程|设置|意思|为什么|规则|技巧|一般|通常|有没有用|如何用|有什么用|功能"
)


_POINTED = re.compile(
    r"(?:刚刚?|刚才|上次|前面|上一个|上一[条句]|方才|之前)我?(?:刚才)?"
    r"(?:远看|查看|查|瞧|选中?|点(?:查|选|着看)?|看|标|圈|框|问)(?:过|了)?的?"
    r"(?:那一?个?|这[个一]?)?(?:格子?|位置|地方|块地板?|地面|点|儿|里)?"
    r"|刚才那一?格|我选中那一?格"
)
_BARE = re.compile(
    r"(?:^|[到去往向回达,])(?:那里|那儿|那一?格|那个位置)(?=$|[,。?]|的?路|的?路径|该|得|应|怎|如|咋|要|往|从|啊|呢)"
)
_AMBIGUOUS = re.compile(
    r"另[一外]|那边那|第[一二三四五六七八九十百0-9]|[两三四五六七八九十2-9][扇瓶堆张处个份格块]|除.+外|最早|最初|上上|上回|点错|哪次|哪一个|前一个|这次点|左边那|右边那"
    r"|[属性]值|店|柜台|商人|口袋|袋子|箱|出生点|起始点|对面|拐角|水池|墙上|刻着|空瓶|空药|壶|盾牌|卷轴|祭坛|房间的|怪物|敌人|队友|那只|那张|僵尸|老鼠|蛇|蝙蝠|猫|狗"
)
# A known symbol used as a modifier ("金币下面的...") is not a destination.
_NOUN_TAIL = re.compile(
    r"^(?:楼梯|梯子|楼的?台阶|台阶|梯|口|边上?|旁边?|附近|那一?格|那儿|那里|那边|位置|符号){0,4}"
    r"(?:$|[,。?!~]|入口|具体|之间|一格|那[座架段]梯|了[,。]|呗|上(?:$|[,。])|那(?:$|[啊怎走哪几头边里儿])|看着|都得|站|的?(?:近路|线|路|走法|通路|线路|位置|地方|方向|坐标|标记|符号|格|旁|那[一格里儿边条段个]|这[一格里儿边条段个]|走|台阶|楼梯|梯子|路径)"
    r"|[啊呢呀吧么得要该咋怎如能在离我先最往还让有从帮给跟去到过需能几哪挺请求画按前向想就只才够来比较]|\d)"
)


def has_destination_cue(line):
    """Include unresolved references so a route cannot turn into a single step."""
    return bool(
        _POINTED.search(line)
        or _BARE.search(line)
        or re.search(r"楼梯|台阶|位置|那堆钱|本书", line)
        or TARGETS.intersection(locate.mentions(line))
    )


def destination(line):
    if _AMBIGUOUS.search(line):
        return None
    names = locate.mentions(line)
    pointed = _POINTED.findall(line)
    if not names:
        if len(pointed) == 1 or (not pointed and _BARE.search(line)):
            return "last"
        return None
    if len(names) != 1 or names[0] not in TARGETS or pointed:
        return None
    name = names[0]
    spans = list(locate.spans(line, name))
    if len(spans) > 1 and re.search(
        r"跟|与|或|再|之间|(?<!把)到", line[spans[0][1] : spans[-1][0]]
    ):
        return None
    start, end = spans[-1]
    if re.search(r"装|卖|盛|挡|守|带|塞|吞|喝|放在|通向.+的$", line[:start]):
        return None
    if not _NOUN_TAIL.match(line[end:]):
        return None
    return name


def rejected():
    return {"op": "unsafe", "path_error": True}


def parse(text, broad=True, keyboard=False):
    line = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。?~")
    sequence = keyboard and ("方向键" in line or "每一步" in line)
    if not line or not line.isprintable() or not (sequence or _CUE.search(line)):
        return None
    # Negative constraints on movement are compatible with a read-only preview.
    line = re.sub(
        r"(?:别|不要|不用|不必|无需|不)(?:让角色|帮我|自动|真的|实际|带我|替我|直接)?(?:移动|动|走过去|走路|走|捡|开门|出发)(?:我?角色|人物|人)?[啊哦呀]?(?=$|[,。]|只|先|也)",
        "",
        line,
    )
    line = re.sub(r'[「“"‘]([+$<>!%{])[」”"’]', r"\1", line)
    # An explicit goal can be introduced as motivation. Keep the actual
    # request intact and reject mixed imperative actions.
    line = re.sub(r"^(?:我自己按键|我自己去捡|别帮我捡),|,开门我自己来$", "", line)
    line = re.sub(
        r"(?:想|去)捡点?(?:地上的?)?(?=那?堆?钱|金币|金子|吃的|药水|\$)", "去", line
    )
    line = re.sub(r"(?<=门)也(?=,|$)", "", line)
    line = re.sub(r"(?<=去)拿(?=金币|药水|食物)", "", line)
    line = re.sub(r"(?:那堆|地上的?|堆|去)钱", "金币", line)
    line = re.sub(r"通往([上下])一层", r"\1一层", line)
    line = re.sub(r"(?<=回)上层|上去那个(?=楼梯)", "上一层", line)
    line = re.sub(r"钱(?=那格|那儿|那边)|(?<=堆)钱", "金币", line)
    line = re.sub(r"([上下])走的那个楼梯", r"\1楼梯", line)
    line = re.sub(r"喷水池|水泉", "喷泉", line)
    line = line.replace("药水瓶", "药水")
    line = re.sub(r"(?:怎么|咋)走才能捡到", "怎么走到", line)
    line = re.sub(r"楼梯(?:是|朝|往|向)(上|下)", r"\1楼梯", line)
    line = re.sub(r"瓶药(?!水|剂)", "瓶药水", line)
    line = re.sub(r"本书|(?<=[去到])书(?=那|的|边|旁|该|怎么)", "法术书", line)
    line = re.sub(
        r"(?:金币|药水|食物)的话(?=,?(?:怎么|方向|该|要走|这段路怎么))",
        lambda m: m[0][:-2],
        line,
    )
    line = re.sub(r"先往哪走然后怎么", "往哪走怎么", line)
    if len(line) > 80 or _BLOCK.search(line):
        return rejected()
    line = re.sub(r"(?<=到)!|!(?=怎么|的路|那)", "感叹号", line)
    target = destination(line)
    if not target:
        return rejected()
    result = {"op": "path", "target": target}
    if _SIMPLE.fullmatch(line):
        return result
    if not broad:
        return rejected()
    if sequence or re.search(
        r"路线|线路|路径|的路|条路|指路|问路|通路|走法|指[个下]路|经过哪.*格|怎么走|咋走|如何走|怎样走|往哪走|怎么绕|怎么拐|(?:怎么|咋)去$|往哪儿?拐|从哪儿?绕|路.{0,8}(?:标|画|描)|画路|标路|走哪边|方向键|按哪|怎么按|(?:报|步).{0,6}方向|(?:标|画|划).{0,4}线|走的格|踩的格",
        line,
    ):
        return dict(result, broad=True)
    return dict(rejected(), recover_path=target)


def stamp(frame):
    return frame.fingerprint, tuple(sorted(map(tuple, frame.pets or ())))


def focus(game):
    """Derive a one-event reference only from a successful display."""
    if game.frame.mode != "play" or game.pending or game.native_menu:
        return None
    if game.glance_info:
        point = game.glance_info["x"], game.glance_info["y"]
    elif (
        (info := game.locate_info)
        and info["target"] in TARGETS
        and len(info["cells"]) == 1
    ):
        point = tuple(info["cells"][0])
    else:
        return None
    if game.frame.cell(*point) in ".#!$<>%+{" and point not in stamp(game.frame)[1]:
        return stamp(game.frame), point
    return None


def last(game):
    if game.map_focus and game.map_focus[0] == stamp(game.frame):
        return game.map_focus[1]
    return None


def directions(origin, points, *, show_keys=False):
    """Label each run, never build a stream of game commands."""
    names = {
        v: f"{DIR_CN[k]}（{DIRECTIONS[k]}）" if show_keys else DIR_CN[k]
        for k, v in OFFSET.items()
    }
    offsets = ((u - x, v - y) for (x, y), (u, v) in zip([origin, *points], points))
    runs = [
        f"{names[step]} {sum(1 for _ in group)} 步" for step, group in groupby(offsets)
    ]
    return " → ".join(runs[:6]) + (" → …" if len(runs) > 6 else "")


def describe(game, target, *, show_keys=False):
    game.path_info = None
    frame = game.frame
    if (
        frame.mode != "play"
        or game.pending
        or game.native_menu
        or target not in TARGETS
    ):
        return HINT
    if target == "last":
        point = last(game)
        if not point:
            return LOST
    else:
        found = locate.cells(frame, target)
        glyph, description = locate.TARGETS[target]
        if not found:
            return f"当前地图上没有显示 {glyph}（{description}）。没有移动。"
        if len(found) > 1:
            game.locate_info = {"target": target, "cells": found}
            return f"有 {len(found)} 处 {glyph}，请点其中一格再预览路线。没有移动。"
        point = found[0]
    return to_point(game, point, show_keys=show_keys)


def to_point(game, point, *, show_keys=False, avoid=()):
    frame = game.frame
    route = route_preview.plan(
        frame, *point, guarded=game.route_steps and game.watch_turns, avoid=avoid
    )
    if route.reason:
        return "从已显示的地面上找不到通往目标的路线。没有移动。"
    game.path_info = dict(
        points=list(map(list, route.points)), goal=list(point), adjacent=route.adjacent
    )
    if not route.points:
        return "已经在目标旁，不需要移动。"
    where = "目标旁" if route.adjacent else "目标"
    guide = directions((frame.x, frame.y), route.points, show_keys=show_keys)
    return f"到{where}预计 {len(route.points)} 步。{guide}。按已显示的地形估算，可能受阻。没有移动。"
