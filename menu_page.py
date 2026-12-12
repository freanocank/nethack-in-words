"""Chinese page controls for vanilla NetHack 5 PICK_ANY object lists."""

import re
from typing import NamedTuple

from intents import parse
from inventory import HEADERS
from nhtty import MENU

# src/do.c and src/pickup.c call query_objlist(..., PICK_ANY) with these
# prompts. Category filters and the numbered "Pick N of what?" are different.
_TITLES = {"Pick up what?", "What would you like to drop?", "Put in what?", "Take out what?"}
_PAGE = r"(?:本页|(?:当前这?|这)一?页)"
_ITEMS = r"上?的?(?:能选的|可选的|所有|全部)?(?:物品|东西|条目|选项)?"
_ALL = r"(?:全选上?|全(?:部|都)?(?:选上|选中|勾选|勾上))"
_REQUEST = re.compile(
    rf"(?:请|帮我|请帮我)?(?:只)?(?:"
    rf"(?P<clear>(?:取消|清除|清空){_PAGE}(?:的)?(?:全选|选择|勾选|已选项)|{_PAGE}取消全选)"
    rf"|{_ALL}{_PAGE}{_ITEMS}|(?:把|将)?{_PAGE}{_ITEMS}{_ALL})"
    r"(?:[，,]?(?:先)?(?:别|不要|不)(?:翻页|提交|确认)){0,2}[。！!]?"
)


class _Page(NamedTuple):
    number: int
    total: int
    objects: dict


def _read(frame):
    if frame.mode != "menu":
        return None
    footer = MENU.search(frame.at(frame.y))
    if not footer:
        return None
    numbers = re.findall(r"\d+", footer[0])
    number, total = map(int, numbers) if numbers else (1, 1)
    if not 1 <= number <= total:
        return None
    # A corner menu can have parts of the map to the left of its column.
    rows = [row[footer.start() :].strip() for row in frame.rows[: frame.y]]
    if number == 1:
        if not rows or rows.pop(0) not in _TITLES:
            return None
    objects = {}
    for row in rows:
        if not row or row in HEADERS:
            continue
        match = re.fullmatch(r"([a-zA-Z$]) ([-+#*]) (.+)", row)
        if not match or match[1] in objects:
            return None
        objects[match[1]] = (match[3], match[2])
    if objects:
        return _Page(number, total, objects)


def _current(game):
    page = _read(game.frame)
    if page and (page.number == 1 or getattr(game, "_item_page", None) is game.frame):
        return page


def observe(game, before, key, after):
    """Only trust untitled continuation pages reached from an identified menu."""
    tracked = getattr(game, "_item_page", None) is before
    game._item_page = None
    if before.mode != "menu" or after.mode != "menu" or len(key) != 1:
        return
    previous, page = _read(before), _read(after)
    if not previous or not page or previous.total != page.total or page.number == 1:
        return
    if previous.number != 1 and not tracked:
        return
    i = previous.number
    if key in (" ", ">", "<", "|"):
        expected = {" ": i + 1, ">": min(i + 1, page.total), "<": i - 1, "|": page.total}[key]
        if page.number == expected:
            game._item_page = after
    elif (key in previous.objects or key in ",\\@.-~0123456789") and _same_items(previous, page):
        game._item_page = after


def _same_items(a, b):
    return a[:2] == b[:2] and [(k, v[0]) for k, v in a.objects.items()] == [
        (k, v[0]) for k, v in b.objects.items()
    ]


def supported(game):
    return not game.pending and not game.native_menu and bool(_current(game))


def handler(game, text):
    """Change only visible check marks. Never page, submit, retry, or close."""
    # A space commits ANY last page, even the category menu's auto-select.
    # Only let the caller send space if the footer proves another page exists.
    if not text or parse(text)["op"] == "more":
        footer = re.search(r"\((\d+) of (\d+)\)\s*$", game.frame.prompt)
        if footer and 1 <= int(footer[1]) < int(footer[2]):
            return None
        if game.native_menu:
            return "已经是背包末页。输入「取消」返回地图。"
        return "没有下一页。没有提交，请核对选择后点「确认提交」或「取消」。"
    phrase = re.sub(r"\s+", "", text)
    request = _REQUEST.fullmatch(phrase) if text.isprintable() else None
    if not request:
        if re.search(r"全选|(?:本页|这页|当前页|这一页).*(?:选|勾)", phrase):
            return "没有改变选择。可单独输入「全选本页」或「取消本页全选」。"
        return None
    if not supported(game):
        return "当前不是能确认的多选物品列表。没有发送按键。"
    before = _current(game)
    clear = bool(request["clear"])

    # NetHack keeps existing partial counts (#) when selecting the rest.
    def done(page):
        return all((marker == "-") == clear for name, marker in page.objects.values())

    if not done(before):
        # include/wintype.h MENU_UNSELECT_PAGE and MENU_SELECT_PAGE.
        game.press("\\" if clear else ",")
        after = _read(game.frame)
        if not after or not _same_items(before, after) or not done(after):
            return "无法确认本页勾选结果。已停止，请检查原版菜单。"
    return ("已取消本页全选。" if clear else f"本页 {len(before.objects)} 项已勾选。") + "没有翻页或提交。"
