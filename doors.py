"""Review a single adjacent door after an exact, read-only native inspection."""

import re
import unicodedata
from dataclasses import dataclass

import contextual
import farlook
import intents
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from route_words import stamp

HINT = "没有操作门。请指定相邻的一扇门，例如「打开左边的门」。"
LOST = "请先点击相邻的门，核对后再说「打开这扇门」或「关上这扇门」。"
CHANGED = "门的位置、状态或画面有变化。请重新查看。"
CANCEL = "方向提示与预期不符。请取消，或切换到原版按键。"
BUSY = "原版提示有变化，没有继续输入。请查看游戏画面。"
DETAIL = {"open": "closed door", "close": "open door"}
GLYPH = {"open": ("+",), "close": ("-", "|")}
COMMAND = {"open": "o", "close": "c"}
LABEL = {"open": "打开", "close": "关上"}
STATE = {"open": "关着", "close": "开着"}
SUCCESS = {"open": "The door opens.", "close": "The door closes."}
DIRECTION = {delta: name for name, delta in OFFSET.items()}
COMPASS = dict(
    zip(
        ("西", "南", "北", "东", "西北", "东北", "西南", "东南"),
        ("w", "s", "n", "e", "nw", "ne", "sw", "se"),
    )
)
COMPASS.update({v: k for k, v in DIR_CN.items()})
COMPASS["头顶"] = "n"
SIDE = r"(?:(?:向|往|朝着?|在|靠)?(?:我|角色)?正?(左上|左下|右上|右下|东南|东北|西北|西南|头顶|[上下左右东西南北])(?:手边?|边|面|侧|方|头|角|方向)?(?:[1一]格)?的?)"
PREFIX = r"(?:请你?|帮忙|帮我|替我|给我|麻烦你?|我想|我要|我来|咱们|先|现在|直接|试着|就|只|赶紧|试试|随手|顺手|快点?|劳驾|赶快|给咱){0,4}"
SUFFIX = r"(?:吧|呀|啊|呗|哈|啦|咯|就(?:行了?|好|成)|试试|试一下|一下|看看|好了|先){0,2}(?:,?谢谢)?"
VERBS = {
    "open": r"(?:打开|推开|拉开|开启|开开|开)",
    "close": r"(?:关上|关掉|关闭|合上|关严(?:实了?)?|关好|关起来|合起来|关一关|关|带上|掩上)",
}
NEAR = r"(?:旁边|身边|身旁|边上|近处|附近|相邻|跟前|紧?挨着(?:我|咱们))的?"
COUNT = r"(?:这|那)?(?:[一1]?[扇道个])?"
NOUN = r"(?:房门|大门|门)"
NAME = {"open": r"(?:关着|没开|闭着|关上)的", "close": r"(?:开着|敞开|敞着|打开)的"}
REFERENCE = (
    r"(?:它|[这那][扇个]|(?:我指的|眼前|刚(?:刚|才)?)[这那](?:一?[扇道个])?门?|"
    r"(?:我)?刚(?:刚|才)?(?:我)?(?:看|点|选|查|瞧)(?:过|中|到|了)?的(?:[这那]?(?:[一1]?[扇道个])?)门?)"
)
TRIGGER = re.compile(r"开|关|合上|合起来|带上|掩上")
SCENE = re.compile(r"追|在外|在里|进来|动静|声音|挡路|挡着|商店|出口|还关着|还开着")
QUERY = re.compile(
    r"怎么走|走法|路线|路径|画路|标出|标记|查看|远看|哪里|在哪|看得见|加号|是书|地图上"
)


def patterns(op):
    # Require a complete verb and noun. An omitted 门 needs a classifier or
    # a genuine reference, and a state adjective must agree with the action.
    verb = VERBS[op]
    state = NAME[op]
    noun = rf"{COUNT}(?:{state})?{NOUN}"
    obj = rf"(?:{SIDE})?(?:{NEAR})?(?:{noun}|[这那]一?扇(?:{state})?)"
    return tuple(
        re.compile(rf"{PREFIX}{expr}{SUFFIX}")
        for expr in (
            rf"{verb}(?:一下|了)?{obj}",
            rf"(?:把|将)?{obj},?{PREFIX}(?:给它?)?{verb}(?:了|它|了它|下)?",
            rf"{SIDE}是(?:{state})?{NOUN},{PREFIX}{verb}它?",
            rf"{SIDE},?{verb}(?:一下)?{noun}",
            rf"{verb}门吧?(?:[,!](?:就|方向是?|选)?|选|方向是?){SIDE}(?:[这那][个扇])?",
        )
    )


FORMS = {op: patterns(op) for op in VERBS}
REFERENCES = {
    op: re.compile(
        rf"{PREFIX}(?:{verb}(?:一下)?{REFERENCE}|(?:把|将)?{REFERENCE},?{PREFIX}{verb}了?){SUFFIX}"
    )
    for op, verb in VERBS.items()
}


def rejected(reason=HINT):
    return dict(op="unsafe", door_error=reason)


def simple(s):
    if s.endswith("了") and not re.search("把|将|帮我|给我|请|关严实了$", s):
        return None
    if re.search(r"(?:开|关)下(?:这|那|[扇道个一1左右]|门|房门|大门)", s):
        return None
    for op, pattern in REFERENCES.items():
        if pattern.fullmatch(s):
            return dict(op=op, door=True, door_reference=True)
    for op, forms in FORMS.items():
        for pattern in forms:
            if m := pattern.fullmatch(s):
                intent = dict(op=op, door=True)
                if m[1]:
                    intent["direction"] = COMPASS[m[1]]
                elif re.search("[这那]", s):
                    intent["door_reference"] = True
                else:
                    intent["door_implicit"] = True
                return intent


def parse(text, focused=False):
    if not TRIGGER.search(text) or not ("门" in text or "扇" in text or focused):
        return None
    if not text.isprintable() or len(text) > 90:
        return rejected()
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    s = re.sub(r"^(?:好,|嗯,|来,|那就(?=把|开|打|关|合))", "", s)
    if request := simple(s):
        return request
    if "门" not in s and "扇" not in s:
        return None
    if re.search(r"钥匙|开锁|解锁|麻袋|容器|口袋|箱子", s) or QUERY.search(s):
        return None
    # Restore prior contextual requests without trusting a guessed direction
    # or stripping arbitrary material before a comma.
    if "," in s:
        tail = intents.request_after_background(s)
        if not tail and SCENE.search(s.partition(",")[0]):
            tail = contextual.split(s)
        if tail and (plan := simple(tail)) and plan.get("direction"):
            return dict(plan, background=True)
    return rejected()


def ready(frame):
    return (
        frame.mode == "play"
        and not frame.dead
        and frame.stats.get("turn", 0) > 0
        and frame.stats.get("hp", 0) > 0
        and frame.stats.get("effects") in ("", "Hungry", "Satiated")
        and farlook.map_cell(frame.x, frame.y)
        and frame.cell(frame.x, frame.y) == "@"
    )


def direction(frame, point):
    return DIRECTION.get((point[0] - frame.x, point[1] - frame.y))


def eligible(frame, point, op):
    return bool(
        ready(frame)
        and direction(frame, point)
        and farlook.map_cell(*point)
        and point not in stamp(frame)[1]
        and frame.cell(*point) in GLYPH[op]
    )


@dataclass(frozen=True)
class Viewed:
    at: tuple
    point: tuple
    detail: str

    def valid(self, frame, op):
        return (
            self.at == stamp(frame)
            and self.detail == DETAIL[op]
            and eligible(frame, self.point, op)
        )


def remember(game):
    view = game.glance_info
    if not view or game.pending or not ready(game.frame):
        return None
    return Viewed(stamp(game.frame), (view["x"], view["y"]), view["detail"])


def action(game):
    seen = game.door_focus
    if seen and not game.pending:
        for op in LABEL:
            if seen.valid(game.frame, op):
                return LABEL[op] + "这扇门"
    return ""


def adjacent(frame, d):
    dx, dy = OFFSET[d]
    return frame.x + dx, frame.y + dy


def inspect(game, point):
    result = farlook.inspect_cell(game, *point)
    if not result.ok:
        return None
    game.native = result.message
    return Viewed(stamp(game.frame), point, result.detail)


def offer(game, intent):
    op = intent["op"]
    f = game.frame
    if not intent.get("door") or not ready(f) or game.native_menu:
        return HINT
    if intent.get("door_reference"):
        seen = game.door_focus
        if not seen or not seen.valid(f, op):
            return LOST
    else:
        directions = [intent["direction"]] if "direction" in intent else list(OFFSET)
        points = [
            adjacent(f, d)
            for d in directions
            if d in OFFSET and eligible(f, adjacent(f, d), op)
        ]
        found = []
        for point in points:
            seen = inspect(game, point)
            if not seen:
                return BUSY
            if seen.valid(game.frame, op):
                found.append(seen)
                if len(found) > 1:
                    return "相邻有多扇符合条件的门。请点选一扇或说清方向。"
        if not found:
            return "没有核实到" + STATE[op] + "的相邻门。没有尝试开关。"
        seen = Viewed(stamp(game.frame), found[0].point, found[0].detail)
    d = direction(game.frame, seen.point)
    x, y = seen.point
    side = "边" if d in ("e", "w") else "方"
    verb = "关闭" if op == "close" and d in ("n", "s") else LABEL[op]
    summary = f"{verb}{DIR_CN[d]}{side}的门（{x},{y}）"
    chosen = dict(intent, direction=d)
    game.intent = chosen
    game.ask("door", chosen)
    game.pending.update(viewed=seen, summary=summary)
    return f"{summary}。只尝试一次，可能消耗回合。确定吗？"


def confirm(game, question, text):
    if text not in ("确定", "确认"):
        return "已取消，没有开关门。"
    intent = question["intent"]
    op = intent["op"]
    seen = question["viewed"]
    if not seen.valid(game.frame, op) or intent.get("direction") != direction(
        game.frame, seen.point
    ):
        return CHANGED
    checked = inspect(game, seen.point)
    if not checked:
        return BUSY
    if not checked.valid(game.frame, op):
        return CHANGED
    before = game.frame
    game.intent = intent.copy()
    game.source = "确认"
    prompt = game.press(COMMAND[op])
    if (
        prompt.mode != "direction"
        or prompt.message != prompt.prompt
        or prompt.message != "In what direction?"
        or (prompt.x, prompt.y) != (19, 0)
        or prompt.stats != before.stats
        or prompt.rows[1:] != before.rows[1:]
        or prompt.pets != before.pets
    ):
        game.native = prompt.message
        game.door_blocked = prompt.mode == "direction"
        return CANCEL if game.door_blocked else BUSY
    result = game.press(DIRECTIONS[intent["direction"]])
    game.native = result.message
    if result.mode != "play":
        return game.hint()
    if result.message.startswith("This door is locked."):
        return "门锁着，没有自动尝试开锁。"
    if result.message.startswith("The door resists!"):
        return f"门没{LABEL[op]}，没有重试。"
    other = "open" if op == "close" else "close"
    if (
        result.message.startswith(SUCCESS[op])
        and result.cell(*seen.point) in GLYPH[other]
        and (result.x, result.y) == (before.x, before.y)
    ):
        return f"{DIR_CN[intent['direction']]}边的门已{LABEL[op]}。"
    return "已尝试一次。未核实门的变化，请查看原版消息。"
