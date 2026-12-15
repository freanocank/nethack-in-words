"""Destination and pickup boundaries on a changing board."""

import unittest
from unittest.mock import patch

from experiments.round15.test_guard import screen
from experiments.round39.evaluate import point, start
from farlook import Glance

WALK = "走到金币，有怪就停"
LEFT = "走到左边的金币，有怪就停"


def adjacent():
    t = start("-")
    t.game.frame = t.game.map_frame = screen(tiles={(8, 4): "$"}, pets=[])
    t.game.tty.send = t.send
    return t


class GoldWalk(unittest.TestCase):
    def test_no_guess_on_tie(self):
        t = start("LAR")
        g = t.game
        self.assertIn("2 堆", t.say(LEFT))
        self.assertEqual(
            set(map(tuple, g.locate_info["cells"])), {point("L"), point("A")}
        )
        self.assertFalse(g.pending or g.walk_plan)
        t.say("走到左上方的金币，有怪就停")
        self.assertEqual(g.walk_plan.goal, point("A"))
        t.say("还是右边那一堆")
        self.assertFalse(g.pending or g.walk_plan or g.steps)

    def test_approval_bound_to_original_target(self):
        t = start("LR")
        g = t.game
        ticket = g.preview(LEFT)
        self.assertTrue(ticket["walk_gold"])
        self.assertFalse(g.pending or g.walk_plan or g.steps)
        t.say(LEFT, preview_id=ticket["preview_id"])
        self.assertEqual(g.walk_plan.goal, point("L"))
        with patch("route_preview.plan", side_effect=AssertionError("replan")):
            t.say("先走一格看看")
            self.assertEqual(g.pending["length"], 1)
            self.assertEqual(g.walk_plan.goal, point("L"))
            g.tty.read = lambda: start("R").game.frame
            self.assertIn("改变", t.say("确定"))
            self.assertFalse(g.pending or g.steps)

    def test_no_pickup_even_if_adjacent(self):
        for detail in ("a gold piece", "some gold pieces", "15 gold pieces"):
            t = adjacent()
            t.say(WALK)
            t.expect(("ml", screen((8, 4), turn=2, pets=[])))
            with patch("farlook.inspect_cell", return_value=Glance(True, "$", detail)):
                self.assertIn("已到达目标", t.say("确定"))
            t.say("确定")
            self.assertFalse(t.game.pending or t.game.walk_plan or t.game.steps)

    def test_glyph_alone_cannot_authorize_move(self):
        for look in (
            Glance(True, "$", "a mimic"),
            Glance(True, "$", "3 gold pieces and a trap"),
            Glance(True, ".", "a gold piece"),
            Glance(False),
        ):
            t = adjacent()
            t.say(WALK)
            with patch("farlook.inspect_cell", return_value=look):
                self.assertIn("未确认", t.say("确定"))
            self.assertFalse(t.game.steps or t.game.pending)

    def test_ordinary_path_cannot_walk_onto_items(self):
        t = adjacent()
        t.say("到金币怎么走")
        self.assertTrue(t.game.walk_plan)
        t.say("沿路线走到终点，有怪就停")
        self.assertFalse(t.game.pending or t.game.steps)
        for tile in ("!", "%"):
            t = adjacent()
            t.game.frame = screen(tiles={(8, 4): tile})
            t.say(WALK)
            self.assertFalse(t.game.pending or t.game.walk_plan or t.game.steps)
