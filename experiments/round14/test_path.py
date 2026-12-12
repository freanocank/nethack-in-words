"""Synthetic route checks. These do not launch or operate the game."""

import unittest
from copy import deepcopy
from itertools import product

from route_preview import Route, plan
from test_surroundings import scene


def cost(origin, points):
    bends = 0
    previous = None
    x, y = origin
    for tx, ty in points:
        step = (tx - x, ty - y)
        if previous and previous != step:
            bends += 1
        previous = step
        x, y = tx, ty
    return len(points), bends


def exhaustive(origin, target, ground):
    """Independent oracle for small maps, enumerating simple paths."""
    best = None

    def visit(x, y, path):
        nonlocal best
        if (x, y) == target:
            candidate = cost(origin, path)
            if best is None or candidate < best:
                best = candidate
            return
        if best is not None and len(path) >= best[0]:
            return
        for tx, ty in (ground | {target}).difference(path):
            if max(abs(tx - x), abs(ty - y)) != 1:
                continue
            if x != tx and y != ty and not {(tx, y), (x, ty)} <= ground:
                continue
            visit(tx, ty, [*path, (tx, ty)])

    visit(*origin, [])
    return best


class PathTests(unittest.TestCase):
    def test_reject_unusable_screens_and_origins(self):
        frame = scene({(8, 4): "."})
        self.assertEqual(plan(None, 8, 4), Route(reason="not_playing"))
        for mode in ("menu", "more", "ended", "prompt", "direction"):
            frame.mode = mode
            self.assertEqual(plan(frame, 8, 4), Route(reason="not_playing"))
        frame.mode = "play"
        frame.stats.clear()
        self.assertEqual(plan(frame, 8, 4), Route(reason="not_playing"))
        frame = scene({(8, 4): "."}, pets=[[7, 4]])
        self.assertEqual(plan(frame, 8, 4), Route(reason="invalid_start"))
        frame.pets = []
        for x, y in ((0, 0), (79, 2), (0, 22), (8, 4), (2, 2)):
            frame.x, frame.y = x, y
            self.assertEqual(plan(frame, 8, 4), Route(reason="invalid_start"))

    def test_map_boundary_and_input_types(self):
        for x, y in ((0, 1), (78, 21)):
            start = (1, 1) if x == 0 else (77, 21)
            self.assertEqual(plan(scene({(x, y): "$"}, *start), x, y), Route([(x, y)]))
        frame = scene({(79, 4): ">", (6, 4): " ", (8, 4): "金"})
        for x, y in ((0, 0), (-1, 1), (79, 4), (0, 22), (True, 1), (0, 1.0), ("7", 4)):
            self.assertEqual(plan(frame, x, y), Route(reason="invalid_cell"))
        for x, y in ((6, 4), (8, 4), (77, 21)):
            self.assertEqual(plan(frame, x, y), Route(reason="unknown_cell"))
        self.assertEqual(plan(frame, 7, 4), Route(reason="same_cell"))

    def test_direct_targets_are_not_inferred_from_surroundings(self):
        for glyph in ".#$<>!%":
            frame = scene({(8, 4): "#", (9, 4): glyph})
            before = deepcopy(frame.snapshot())
            self.assertEqual(plan(frame, 9, 4), Route([(8, 4), (9, 4)]))
            self.assertEqual(frame.snapshot(), before)
        for glyph in "@fdD=|-^}~_?*0":
            frame = scene({(8, 4): glyph})
            self.assertEqual(plan(frame, 8, 4), Route(reason="blocked_target"))

    def test_never_cross_occupants_special_tiles_or_blank_space(self):
        for glyph in " @dk|-^}~_=+{$<>!%":
            frame = scene({(8, 4): glyph, (9, 4): "."})
            self.assertEqual(plan(frame, 9, 4), Route(reason="unreachable"), glyph)
        for glyph in ".#$+{":
            frame = scene({(8, 4): glyph, (9, 4): "$"}, pets=[[8, 4]])
            self.assertEqual(plan(frame, 8, 4), Route(reason="blocked_target"))
            self.assertEqual(plan(frame, 9, 4), Route(reason="unreachable"))

    def test_only_approach_a_plus_or_brace_from_a_cardinal_neighbor(self):
        for glyph in "+{":
            near = scene({(8, 4): glyph})
            self.assertEqual(plan(near, 8, 4), Route(adjacent=True))
            corner = scene({(8, 3): glyph})
            self.assertEqual(plan(corner, 8, 3), Route(reason="unreachable"))
            reachable = scene({(8, 3): glyph, (7, 3): "#"})
            self.assertEqual(plan(reachable, 8, 3), Route([(7, 3)], adjacent=True))
            blocked = scene({(8, 4): "%", (9, 4): glyph})
            self.assertEqual(plan(blocked, 9, 4), Route(reason="unreachable"))
            around = scene({(9, 4): glyph, (7, 3): "#", (8, 3): ".", (9, 3): "."})
            self.assertEqual(
                plan(around, 9, 4), Route([(7, 3), (8, 3), (9, 3)], adjacent=True)
            )

    def test_diagonal_requires_two_clear_sides(self):
        frame = scene({(8, 4): ".", (7, 3): "#", (8, 3): "!"})
        self.assertEqual(plan(frame, 8, 3), Route([(8, 3)]))
        frame.pets = [[7, 3]]
        self.assertEqual(plan(frame, 8, 3), Route([(8, 4), (8, 3)]))
        for glyph in "+{<^| d$":
            frame = scene({(8, 4): glyph, (7, 3): ".", (8, 3): ">"})
            self.assertEqual(plan(frame, 8, 3), Route([(7, 3), (8, 3)]))

    def test_winding_narrow_corridor(self):
        path = [(1, 2), (1, 3), (2, 3), (3, 3), (3, 2), (3, 1), (4, 1), (5, 1)]
        tiles = dict.fromkeys(path, "#")
        tiles[5, 1] = ">"
        self.assertEqual(plan(scene(tiles, 1, 1), 5, 1), Route(path))

    def test_ties_are_deterministic_and_prefer_fewer_bends(self):
        tiles = dict.fromkeys(product(range(5), range(1, 4)), ".")
        tiles[3, 3] = "$"
        frame = scene(tiles, 0, 1)
        route = plan(frame, 3, 3)
        self.assertFalse(route.reason)
        self.assertEqual(route.points[-1], (3, 3))
        self.assertEqual(cost((0, 1), route.points), (3, 1))
        self.assertEqual(plan(frame, 3, 3), route)

    def test_all_obstacle_layouts_in_three_by_three_room(self):
        start, goal = (0, 1), (2, 3)
        choices = sorted(set(product(range(3), range(1, 4))) - {start, goal})
        for mask in range(1 << len(choices)):
            ground = {p for i, p in enumerate(choices) if mask & (1 << i)}
            expected = exhaustive(start, goal, ground)
            frame = scene({**dict.fromkeys(ground, "."), goal: "$"}, *start)
            route = plan(frame, *goal)
            if expected is None:
                self.assertEqual(route, Route(reason="unreachable"), mask)
            else:
                self.assertFalse(route.reason, mask)
                self.assertEqual(cost(start, route.points), expected, mask)
                self.assertEqual(route.points[-1], goal, mask)
                self.assertTrue(set(route.points[:-1]) <= ground, mask)
