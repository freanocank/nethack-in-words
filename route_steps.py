"""Bind one explicit, confirmed step to the immediately preceding route preview."""

import re
import unicodedata
from dataclasses import dataclass

import farlook
import route_guard
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from route_words import stamp

HINT = "没有移动。要沿预览路线试走一格，请说「沿路线走一步」。"
LOST = "没有可用的路线。请先点选一格，再预览走法。"
_DIRECTION = {offset: name for name, offset in OFFSET.items()}
_REFERENCE = re.compile(
    r"路线|线路|路径|走法|虚线|标线|按这个|照刚才的|按这条|这条路|那条路|这条线|那条线|预览|规划|画的|标的|指的|刚才的路|刚刚的路|"
    r"你(?:刚才)?给的|顺着|沿着|照着|按着|[沿按顺照跟]路|沿线|照这个|给的路|标.{0,3}线|画.{0,3}路|图上的线|照图|按图|箭头|脚印|这条道|沿这个|沿标记|沿你|指示|跟着|目标那|刚才那条|第[一1][步格]|下[一1][步格]|头一[步格]"
)
_ONE = re.compile(r"(?:第|下|头|就|只)?[一1](?:小|个)?[步格]|首步")
_MOTION = re.compile(
    r"走|挪|蹭|跨|前进|迈|移动|踏|照做|执行|行进|跟上|来一|往前一|动一|试一"
)
_EXACT = re.compile(
    r"(?:请|帮我|请帮我)?(?:先|只|就)?(?:(?:顺|沿|按|照)着?(?:这条|刚才的|那条|这段|上面的)?(?:路线|虚线|路径|路)(?:先|只|就)?(?:走|挪|前进|移动)[一1][步格]|(?:走|迈出|执行)(?:第|下|头)[一1]步)(?:吧|啊)?"
)
_VETO = re.compile(
    r"别|莫|不|没|无须|甭|禁止|算了|取消|停下|先停|放弃|撤|算啦|收回|作废|错了|改成|改为|换成|改主意|改口|重[新画]|又要|返回|撤回|退回"
    r"|除|最后|其余|好像|也许|大概|似乎|要不要|我再想|考虑|犹豫|好不好|转告|提醒|要求我|让我|叫我|说要|刚才说|记得|我说|提到|问你|以为|刚才让|记录|讲过|比如|举个|就掉|之前|等|已经|刚走|走了|挪了|迈了|动了|踏了|走过|做过|走完了|之前走|刚刚走|过后|之后|原来|本来|假如|如果|假设|要是|除非|若|一旦|条件|的话|万一|再说|稍后|等我|等会|以后|待会|过一会|下次|明天|回头|等下|先看"
    r"|听说|说过|问过|问我|[人他她]说|转述|复述|翻译|引用|例子|举例|输入|台词|[“”「」『』\"'《》‘’]"
    r"|[?吗么嘛哪什咋]|如何|方向|看看|查看|解释|显示|怎么|说说|指给|建议|告诉|问问|是什么|能否|预测|安全|危险|有怪|会怎样"
    r"|[二两三四五六七八九十百零半几多每全0-9]{1,3}(?:个)?[步格下次]|[2-9]|一次性|一直|走完|全程|自动|走到|直到|带我|到达|终点|尽头|跟到底|走过去"
    r"|然后|再去|顺便|接着去|随后|同时|并且|一起|以及|或者|还是|还有|还要|、|捡|拿起|拾|吃|喝|开门|踢|关门|搜索|等待|放下|取出|背包|麻袋|设成"
)
_PLAIN_MOVE = re.compile(
    r"(?:往|朝|向)?(?:左|右|东|西|北|南|上|下(?!一[步格]))(?:上|下|东|西|边|方)?(?:走|挪|移|去|前进|迈|[一1][步格])"
)


def parse(text, active=False):
    """Return a candidate kind. A model can never infer a direction or a count."""
    line = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if not line or not line.isprintable():
        return None
    if _EXACT.fullmatch(line):
        return "exact"
    line = line.replace("第1", "第一")
    if not _REFERENCE.search(line):
        if active and re.fullmatch(
            r"(?:我|你|咱们|先|只|就|试着|帮我|来|往前|朝前)*(?:走|挪|迈|动|前进|移动)?[一1](?:小)?[格步](?:就好|吧|就行|试试|看看|就够了|先)*",
            line,
        ):
            return "reject"
        return None
    # Let normal stair traversal and far look keep their existing grammar.
    if re.search(r"楼梯|梯子|台阶", line) and not re.search(
        r"虚线|路线|路径|预览|规划", line
    ):
        return None
    if "第一格" in line and not _MOTION.search(line):
        return None
    if not _MOTION.search(line) or not _ONE.search(line):
        # A reference to "the next turn" must not become a southward
        # movement just because 下 also means down.
        if re.search(
            r"沿路|顺着|照着|沿着|沿线|第[一1][步格]|起步|全程|自动走|走到头|走到底",
            line,
        ) and not re.search(r"怎么走|如何走|咋走|路线图", line):
            return "reject"
        return None
    line = line.replace("路线没问题", "路线可以")
    line = re.sub(r"(?<=刚)(?:刚)?显示的(?=路线|路径)", "画的", line)
    line = re.sub(r",(?:别连着走|别跑|下一步等我说|别继续了)$", "", line)
    # Count references describe the preview, and a request to stop at one
    # square is compatible with a single step. Keep all other negations.
    line = re.sub(
        r"(?<=[步格])(?:就|然后)?(?:停下|打住|刹住|就停|再说)(?:让我看看|让我瞅瞅)?$",
        "",
        line,
    )
    line = re.sub(
        r",(?:原地)?等我(?:下一条指令)?$|,(?:剩下的|后头)(?:先留着|不用管|我再琢磨)$",
        "",
        line,
    )
    line = re.sub(
        r",(?:别|不要|不用)(?:自动)?(?:走完(?:全程)?|接着跑|继续走|走第二步)$", "", line
    )
    line = re.sub(r"一格一格来,(?=先|就|只)", "", line)
    line = re.sub(r"^(?:这)?[一二两三四五六七八九十0-9]+步不用都走,", "", line)
    line = re.sub(r"走到(?:这条路的)?([下第]一格)", r"走\1", line)
    line = re.sub(r"带我走(?=.{0,10}第[一1][步格])", "走", line)
    line = re.sub(r"^想看看.{1,8},(?=照|按|顺|沿)", "", line)
    line = re.sub(
        r"[一二两三四五六七八九十0-9]+步(?=的?(?:路线|路径|那条路|这条路))", "", line
    )
    line = re.sub(r"^(?:我打算)?一格一格来,|^还是按", "按", line)
    line = re.sub(
        r"(?:这|刚才的|预览的|画的|给的)[一二两三四五六七八九十0-9]+步(?:里|中)",
        "这条路",
        line,
    )
    line = re.sub(
        r",?(?:剩下的先别动|别连走|别走远了|我看看(?:位置|情况)|然后停下|走完就停|就停下?|停下|再停|看看)$",
        "",
        line,
    )
    line = re.sub(r"一[小]?步,一格就好$", "一步", line)
    if (
        len(line) > 80
        or _PLAIN_MOVE.search(line)
        or _VETO.search(line.replace("1", "一"))
        or len(_ONE.findall(line)) != 1
    ):
        return "reject"
    if re.search(
        r"(?:路线|路径|虚线|这条路|那条路|这条线|那条线|刚才的路|沿路|照图|按图|这条道|顺着.{1,7}路|沿着.{1,7}路|沿线|第一[步格]|下一步|头一[步格])",
        line,
    ):
        return "broad"
    return "uncertain"


def rejected(reason=HINT):
    return {"op": "unsafe", "step_error": reason}


@dataclass(frozen=True)
class Preview:
    at: tuple
    points: tuple
    goal: tuple
    adjacent: bool

    def display(self, skip=0):
        return dict(
            points=list(map(list, self.points[skip:])),
            goal=list(self.goal),
            adjacent=self.adjacent,
        )


def remember(game):
    path = game.path_info
    if not path or not path["points"] or game.frame.mode != "play" or game.native_menu:
        return None
    return Preview(
        stamp(game.frame),
        tuple(map(tuple, path["points"])),
        tuple(path["goal"]),
        path["adjacent"],
    )


def check(game):
    plan = game.walk_plan
    frame = game.frame
    if not plan or not plan.points or game.native_menu or plan.at != stamp(frame):
        return "", LOST
    point = plan.points[0]
    if reason := route_guard.before(frame, point):
        return "", reason
    return _DIRECTION[(point[0] - frame.x, point[1] - frame.y)], ""


def direction(game):
    if not game.route_steps or not game.walk_plan:
        return ""
    name, _ = check(game)
    return DIR_CN.get(name, "")


def propose(game):
    name, reason = check(game)
    if reason:
        return reason + "没有移动。"
    plan = game.walk_plan
    game.ask("route_step", dict(op="route_step"))
    game.pending["plan"] = plan
    game.path_info = plan.display()
    return f"向{DIR_CN[name]}走一步？确认后先查看下一格，只走到普通地面。按「取消」保持原位。"


def confirm(game, question, text):
    """Consent is single-use. Run a native inspection only *after* confirmation."""
    if text != "确定":
        game.intent = dict(op="cancel" if text in ("取消", "不") else "unsafe")
        return "已取消这一步，没有移动。"
    game.intent = dict(op="route_step", confirmed=True)
    game.source = "确认"
    plan = game.walk_plan
    name, reason = check(game)
    if reason or not plan or question.get("plan") != plan:
        return (reason or LOST) + "没有移动。"
    point = plan.points[0]
    start = game.frame
    # Discard prior authorization before the first native input.
    game.walk_plan = None
    look = farlook.inspect_cell(game, *point)
    if not look.ok or look.glyph != "." or look.detail != "floor of a room":
        game.native = game.frame.message
        return "原版没有确认下一格是普通房间地面。没有发送移动键。" + game.hint()
    after_look = game.frame
    current = game.clock.measure("game_ms", game.tty.read)
    if (
        stamp(current) != stamp(after_look)
        or after_look.rows[1:] != start.rows[1:]
        or after_look.pets != start.pets
        or (current.x, current.y) != (start.x, start.y)
        or route_guard.before(current, point)
    ):
        game.frame = current
        return "查看后画面已变化。没有发送移动键。"
    game.press(DIRECTIONS[name])
    new = game.frame
    game.native = new.message
    moved = (new.x, new.y) == point and new.mode == "play"
    message = f"向{DIR_CN[name]}走了一步。" if moved else ""
    if reason := route_guard.after(start, new, point):
        return message + reason + game.hint()
    if len(plan.points) == 1:
        return message + ("已到目标旁。" if plan.adjacent else "已到达目标。")
    if reason := route_guard.before(new, plan.points[1]):
        return message + reason + "路线已暂停。"
    game.path_info = plan.display(skip=1)
    return message + f"余下 {len(plan.points) - 1} 步。下一步需要重新确认。"
