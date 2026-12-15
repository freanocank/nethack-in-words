"""Plan a conservative route on the displayed dungeon. No game interaction."""

from dataclasses import dataclass, field

from farlook import map_cell
from nhtty import OFFSET, Frame

Point = tuple[int, int]
_GROUND = ".#"
_DESTINATIONS = _GROUND + "$<>!%"
_APPROACH = "+{"
_CARDINAL = ((0, -1), (-1, 0), (1, 0), (0, 1))


@dataclass
class Route:
    points: list[Point] = field(default_factory=list)
    reason: str = ""
    adjacent: bool = False


def _shortest(start, ground, goals, corners):
    """Breadth first by distance, retaining the best arrival for each direction."""
    layer = {start: {None: 0}}
    visited = set()
    parent = {}
    while layer:
        arrivals = (
            (bends, cell, direction)
            for cell, costs in layer.items()
            if cell in goals
            for direction, bends in costs.items()
        )
        finish = min(arrivals, default=None)
        if finish:
            _, cell, direction = finish
            points = []
            while direction is not None:
                points.append(cell)
                cell, direction = parent[cell, direction]
            return points[::-1]

        visited.update(layer)
        following = {}
        for (x, y), costs in layer.items():
            best = min(costs, key=costs.get)
            for step in OFFSET.values():
                dx, dy = step
                dest = (x + dx, y + dy)
                if dest in visited or (dest not in ground and dest not in goals):
                    continue
                if (
                    dx
                    and dy
                    and ((x + dx, y) not in corners or (x, y + dy) not in corners)
                ):
                    continue

                # Either continue straight, or turn from the least bent arrival.
                # The destination and step uniquely identify this predecessor.
                prev = best
                bends = costs[best] + int(best is not None)
                if step in costs and costs[step] <= bends:
                    prev, bends = step, costs[step]
                following.setdefault(dest, {})[step] = bends
                parent[dest, step] = ((x, y), prev)
        layer = following
    return None


def plan(frame: Frame, x: int, y: int, *, guarded=False, avoid=()) -> Route:
    """Return steps excluding the hero. An empty success means already adjacent."""
    if frame is None or frame.mode != "play" or frame.dead or "turn" not in frame.stats:
        return Route(reason="not_playing")
    start = (frame.x, frame.y)
    pets = {tuple(point) for point in frame.pets or ()}
    if not map_cell(*start) or frame.cell(*start) != "@" or start in pets:
        return Route(reason="invalid_start")
    if not map_cell(x, y):
        return Route(reason="invalid_cell")
    if (x, y) == start:
        return Route(reason="same_cell")
    glyph = frame.cell(x, y)
    if not glyph.strip() or not glyph.isascii() or not glyph.isprintable():
        return Route(reason="unknown_cell")
    if (x, y) in pets or glyph not in _DESTINATIONS + _APPROACH:
        return Route(reason="blocked_target")

    ground = {
        (col, row)
        for row in range(1, 22)
        for col, tile in enumerate(frame.at(row)[:79])
        if tile in _GROUND
    } - pets
    adjacent = glyph in _APPROACH
    if adjacent:
        goals = {(x + dx, y + dy) for dx, dy in _CARDINAL}
        if start in goals:
            return Route(adjacent=True)
        goals &= ground
        if not goals:
            return Route(reason="unreachable")
    else:
        goals = {(x, y)}

    # route_guard.before requires both flanking cells to be plain room floor.
    corners = {p for p in ground if frame.cell(*p) == "."} if guarded else ground
    # Previous footsteps may flank a diagonal but cannot be landed on.
    if avoid:
        ground = ground.difference(avoid)
        goals = goals.difference(avoid)
        if not goals:
            return Route(reason="unreachable")
    points = _shortest(start, ground, goals, corners)
    if points is None:
        return Route(reason="unreachable")
    return Route(points, adjacent=adjacent)
