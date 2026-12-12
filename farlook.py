"""One vanilla NetHack 5 #glance, using only the visible tty map and prompts."""

from dataclasses import dataclass

from nhtty import DIRECTIONS, OFFSET

_PICK = "Pick a monster, object or location."
_MOVE = "Move cursor to a monster, object or location:"
_TIP = "Tip: Farlooking or selecting a map location"
_KEY = {delta: DIRECTIONS[d] for d, delta in OFFSET.items()}


@dataclass(frozen=True)
class Glance:
    ok: bool
    glyph: str = ""
    detail: str = ""
    message: str = ""
    reason: str = ""


def map_cell(x, y):
    # Stock tty draws dungeon columns 1..79 at zero-based columns 0..78.
    return type(x) is int and type(y) is int and 0 <= x < 79 and 1 <= y <= 21


def _unchanged(start, current):
    # The top line and cursor change during far look. The underlying map,
    # status, highlighted pets and original hero glyph must not change.
    return (
        not current.dead
        and current.rows[1:] == start.rows[1:]
        and current.stats == start.stats
        and current.pets == start.pets
    )


def _tip(frame):
    # The left side of the last line can still show part of the dungeon.
    if frame.mode != "menu" or frame.message != _TIP or frame.y != 8 or not frame.prompt.endswith("(end)"):
        return False
    col = frame.at(frame.y).rfind("(end)")
    lines = [row[col:].strip() for row in frame.rows[: frame.y]]
    return (
        lines[0] == _TIP
        and not lines[1]
        and lines[2].startswith('You are now in a "farlook" mode')
        and not lines[5]
        and "press ESC to return to normal game mode" in lines[6]
        and lines[7].endswith("key help.")
    )


def inspect_cell(game, x, y):
    """Inspect one displayed non-hero square. Never queue keys or guess a prompt."""
    start = game.frame
    if (
        start.mode != "play"
        or game.pending
        or game.native_menu
        or "turn" not in start.stats
        or not map_cell(start.x, start.y)
        or start.cell(start.x, start.y) != "@"
    ):
        return Glance(False, reason="not_playing")
    if not map_cell(x, y) or (x, y) == (start.x, start.y):
        return Glance(False, reason="invalid_cell")
    glyph = start.cell(x, y)
    if not glyph.strip() or not glyph.isascii() or not glyph.isprintable():
        return Glance(False, reason="unknown_cell")
    current = game.clock.measure("game_ms", game.tty.read)
    if current.fingerprint != start.fingerprint or current.pets != start.pets:
        return Glance(False, reason="stale")

    frame = game.press(";")
    if (
        frame.mode == "more"
        and frame.message == _PICK + "--More--"
        and frame.y == 0
        and _unchanged(start, frame)
    ):
        frame = game.press(" ")
        if not _tip(frame) or frame.stats != start.stats:
            return Glance(False, reason="unexpected_tip")
        frame = game.press(" ")
    if (
        frame.mode != "prompt"
        or frame.message not in (_PICK, _MOVE)
        or (frame.x, frame.y) != (start.x, start.y)
        or not _unchanged(start, frame)
    ):
        return Glance(False, reason="unexpected_prompt")

    # These direction keys also move the hero in normal play. Check the
    # cursor after each step, stopping on the very first mismatch.
    cx, cy = start.x, start.y
    while (cx, cy) != (x, y):
        dx, dy = (x > cx) - (x < cx), (y > cy) - (y < cy)
        cx, cy = cx + dx, cy + dy
        key = _KEY[dx, dy]
        try:
            frame = game.press(key, cursor=True) if getattr(game, "quick_cursor", False) else game.press(key)
        except TimeoutError:
            return Glance(False, reason="cursor_timeout")
        if (
            frame.mode not in ("prompt", "play")
            or (frame.x, frame.y) != (cx, cy)
            or not _unchanged(start, frame)
        ):
            return Glance(False, reason="cursor_mismatch")
        if frame.message.endswith(("?", ":")):
            return Glance(False, reason="unexpected_prompt")

    # A second ';' ends the single inspection without asking for lore.
    detail = frame.message
    result = game.press(";")
    if (
        result.mode != "play"
        or (result.x, result.y) != (start.x, start.y)
        or not _unchanged(start, result)
        or not result.message.startswith(glyph + "  ")
    ):
        return Glance(False, reason="unexpected_result")
    if not detail or detail in (_PICK, _MOVE) or detail.casefold() not in result.message.casefold():
        return Glance(False, reason="missing_description")
    return Glance(True, glyph, detail, result.message)
