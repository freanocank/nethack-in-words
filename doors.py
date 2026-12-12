"""Review a single adjacent door after an exact, read-only native inspection."""

import re
import unicodedata
from dataclasses import dataclass

import farlook
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from route_words import stamp

HINT = "没有操作门。请指定相邻的一扇门，例如「打开左边的门」。"
LOST = "请先点击相邻的门，核对后再说「打开这扇门」或「关上这扇门」。"
CHANGED = "门的位置、状态或画面有变化。请重新查看。"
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
SIDE = r"(?:(?:向|往|朝着?|在)?(?:我|角色)?(?:正)?(左上|左下|右上|右下|东南|东北|西北|西南|[上下左右东西南北])(?:手边|边|面|侧|方|头|角|方向)?(?:[1一]格)?的?)"
PREFIX = r"(?:请你?|帮我|替我|给我|麻烦你?|我想|我要|我来|咱们|先|现在|直接|试着|就|只|赶紧|试试){0,4}"
SUFFIX = r"(?:吧|呀|啊|呗|就行了?|试试|试一下|一下|看看|好了){0,2}"
VERBS = {
    "open": r"(?:打开|推开|拉开|开启|开|开开)",
    "close": r"(?:关上|关掉|关闭|合上|关严|关|带上|掩上)",
}
DOOR = r"(?:(?:这|那)?(?:[一1]?[扇道个])?)?(?:房门|大门|门)"
OBJECT = rf"(?:{SIDE})?(?:(?:旁边|身边|附近|相邻|紧挨着我)的?)?{DOOR}"
FORMS = {
    op: (
        re.compile(rf"{PREFIX}{verb}(?:一下|下)?{OBJECT}{SUFFIX}"),
        re.compile(rf"{PREFIX}(?:把|将)?{OBJECT},?{PREFIX}{verb}{SUFFIX}"),
        re.compile(rf"{PREFIX}{SIDE}{verb}(?:一下)?{DOOR}{SUFFIX}"),
    )
    for op, verb in VERBS.items()
}
REFERENCE = r"(?:这扇门|那扇门|刚才(?:看|点|选)(?:过|中)?的(?:那扇)?门|它)"
REFERENCES = {
    op: re.compile(
        rf"{PREFIX}(?:{verb}(?:一下)?{REFERENCE}|(?:把|将)?{REFERENCE}{verb}){SUFFIX}"
    )
    for op, verb in VERBS.items()
}
TRIGGER = re.compile(r"开|关|合上|带上|掩上")


def rejected(reason=HINT):
    return dict(op="unsafe", door_error=reason)


def parse(text):
    if not TRIGGER.search(text) or not ("门" in text or "它" in text):
        return None
    if not text.isprintable() or len(text) > 90:
        return rejected()
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if re.search(r"(?:开|关)下(?:这|那|[扇道个一1]|门|房门|大门)", s):
        return rejected()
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
    if "门" not in s or re.search(r"钥匙|开锁|解锁|麻袋|容器|口袋|箱子", s):
        return None
    if re.search(
        r"怎么走|走法|路线|路径|标出|查看|远看|哪里|在哪", s
    ) and not re.search(r"开门|关门|打开|关上", s):
        return None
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
    summary = f"{LABEL[op]}{DIR_CN[d]}边的门（{x},{y}）"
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
        return BUSY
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
