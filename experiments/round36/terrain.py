"""Reach native corridors and downstairs from disposable Tourist starts.

The mapping scroll and cardinal setup moves belong to the fixture only.
The measured segment always uses the ordinary preview/edit/confirm interface.
"""

from collections import deque
from unittest.mock import patch

import nhtty
import turn_watch
from experiments.round11.replay import check
from experiments.round14.walk import status
from experiments.round15.replay import direction, quiet
from experiments.round23.replay import position, reference
from experiments.round35.replay import WALK, confirm
from experiments.round36.replay import main, revise

PASSABLE = {
    ".": {"floor of a room", "doorway"},
    "#": {"corridor", "lit corridor", "dark corridor"},
    "|": {"open door"},
    "-": {"open door"},
}
DOWN = "沿路线走到下楼梯，遇到怪就停"


def approach(f, target):
    start = position(f)
    paths = {start: []}
    queue = deque([start])
    while queue:
        x, y = p = queue.popleft()
        if f.cell(x, y) == target:
            return paths[p]
        if len(paths[p]) >= 46:
            continue
        for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            q = (x + dx, y + dy)
            glyph = f.cell(*q)
            if q in paths or list(q) in (f.pets or []):
                continue
            if glyph in ("|", "-"):
                # Open door symbols interrupt a wall of the opposite orientation.
                wall = "-" if glyph == "|" else "|"
                if any(f.cell(q[0] + k * dy, q[1] + k * dx) != wall for k in (-1, 1)):
                    continue
            elif glyph not in (".", "#", target):
                continue
            paths[q] = paths[p] + [q]
            queue.append(q)


def trial(g, row, *, target=None, review=None):
    check(g.tty.game.resolve().parent.name.startswith("nh-real-"), "wrong_profile")
    items = [i for i in g.items if "uncursed scrolls of magic mapping" in i["raw"]]
    if len(items) != 1 or turn_watch.reason(g.frame):
        return "start"
    k = items[0]["letter"]
    f = g.press("r")
    if (
        f.mode != "item"
        or "What do you want to read?" not in f.message
        or k not in f.message
    ):
        return "prompt"
    initial = g.press(k)
    if (
        turn_watch.reason(initial)
        or "A map coalesces in your mind!" not in initial.message
    ):
        return "no_map"
    if target is None:
        target = "#" if row["index"] % 4 == 0 else ">"
    row["target"] = target
    path = approach(initial, target)
    if not path:
        return "unreachable"
    end = path[-1]
    setup = path[:-1]
    if target == "#":
        # Aim three squares into a corridor rather than just crossing its edge.
        seen = set(path)
        for _ in range(2):
            x, y = end
            next_tile = next(
                (
                    q
                    for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    if q not in seen and initial.cell(*q) == "#"
                ),
                None,
            )
            if not next_tile:
                break
            seen.add(next_tile)
            end = next_tile
    else:
        # Leave the final ordinary room tiles for the reviewed walk.
        for _ in range(2):
            if not setup or initial.cell(*setup[-1]) != ".":
                break
            x, y = setup[-1]
            if any(
                initial.cell(x + dx, y + dy) in ("#", "|", "-")
                and initial.cell(x - dx, y - dy) in ("#", "|", "-")
                for dx, dy in ((1, 0), (0, 1))
            ):
                break
            setup.pop()
    row.update(setup=[], goal=end)
    for p in setup:
        f = g.frame
        tile = f.cell(*p)
        if (
            turn_watch.reason(f)
            or status(g, initial)
            or tile not in PASSABLE
            or list(p) in (f.pets or [])
        ):
            return "setup_block"
        detail = reference(g, p)
        if detail not in PASSABLE[tile]:
            row["unexpected"] = detail
            return "terrain"
        if status(g, initial) or turn_watch.reason(g.frame) or g.frame.cell(*p) != tile:
            return "changed"
        key = nhtty.DIRECTIONS[direction(f, p)]
        end = g.press(key)
        row["setup"].append([p, detail, key, end.message])
        if (
            end.message
            or status(g, initial)
            or position(end) != p
            or end.stats["turn"] != f.stats["turn"] + 1
        ):
            return "setup_stop"
    goal = row["goal"]
    if turn_watch.reason(g.frame) or g.frame.cell(*goal) != target:
        return "changed"
    if review is not None:
        return review(g, row)
    # A map click also dismisses the one-time farlook tutorial.
    event = g.act("远看坐标 %d,%d" % goal)["events"][-1]
    glance = event.get("glance", {})
    row["goal_detail"] = glance.get("detail")
    if glance.get("glyph") != target:
        return "unknown"
    request = "到下楼梯怎么走" if target == ">" else "到刚才那格怎么走"
    _, event = quiet(g, row, "preview", request)
    shown = event.get("path")
    if not shown:
        row["reason"] = event["reply"]
        return "no_preview"
    n = len(shown["points"])
    check(1 <= n <= 3 and shown["points"][-1] == list(goal), "wrong_endpoint")
    row["path"] = shown
    state, event = quiet(g, row, "offer", DOWN if target == ">" else WALK)
    if not state["pending"]:
        row["reason"] = event["reply"]
        return "refused"
    revise(g, row, shown, "先只走一步", 1)
    if n > 1:
        revise(g, row, shown, "走完剩下的路线", n)
    return confirm(g, row, shown, n)


if __name__ == "__main__":
    with patch.dict(nhtty.ROLES, {"tourist": "-tou-hum-fem-neu"}):
        main(trial, "tourist")
