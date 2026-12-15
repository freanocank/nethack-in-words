"""Set up an injured hero only in a private, disposable vanilla playground."""

from collections import deque
from pathlib import Path

from adventure import KEYS
from experiments.round23 import replay as stock
from experiments.round32.replay import visible
from nhtty import DIRECTIONS, OFFSET


def walls(f):
    start = stock.position(f)
    queue = deque([(start, [])])
    seen = {start}
    while queue:
        (x, y), path = queue.popleft()
        for direction, (dx, dy) in OFFSET.items():
            if dx and dy:
                continue
            p = x + dx, y + dy
            if f.cell(*p) in ("|", "-"):
                yield p, path, direction
            if p not in seen and f.cell(*p) == "." and len(path) < 5:
                queue.append((p, path + [p]))
                seen.add(p)


def prepare(g, row):
    if not (
        Path(g.tty.game).resolve().parent.name.startswith("nh-real-")
        and Path(g.tty.game).resolve().parent.parent == Path("/tmp").resolve()
    ):
        raise ValueError("Expected disposable test_real playground")
    start = g.frame
    if (
        start.mode != "play"
        or visible(start)
        or start.stats.get("effects")
        or start.stats["hp"] < 12
    ):
        return "unavailable_start"
    target = next(walls(start), None)
    if not target:
        return "no_wall"
    p, path, direction = target
    for step in path:
        if visible(g.frame) or stock.status(g, start) or stock.step(g, row, step):
            return "blocked_path"
    if visible(g.frame) or stock.status(g, start):
        return "changed"
    if stock.reference(g, p) != "wall":
        return "not_wall"
    before = g.frame
    # One setup action at a verified wall, never at another character.
    if before.cell(*p) not in ("-", "|") or before.stats["hp"] < 12 or visible(before):
        return "changed"
    frame = g.press(KEYS["kick"])
    if frame.mode != "direction" or frame.prompt != "In what direction?":
        return "no_direction"
    frame = g.press(DIRECTIONS[direction])
    row["setup"].extend([KEYS["kick"], DIRECTIONS[direction]])
    row["receipt"] = frame.message
    if frame.mode != "play" or frame.stats["effects"] or visible(frame):
        return "interrupted"
    if not 0 < frame.stats["hp"] < frame.stats["maxhp"]:
        return "unhurt"
    return ""
