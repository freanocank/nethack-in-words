"""A revision replaces a proposal. It never confirms it or changes its destination."""

import unittest
from unittest.mock import patch

from experiments.round15.test_guard import screen
from experiments.round35.evaluate import scene
from experiments.round35.replay import WALK
from experiments.round35.test_walk import FLOOR, preview


def proposal(text=WALK):
    t = preview()
    t.game.walk_edits = True
    t.say(text)
    return t


class Edits(unittest.TestCase):
    def setUp(self):
        lookup = patch("farlook.inspect_cell", return_value=FLOOR)
        self.look = lookup.start()
        self.addCleanup(lookup.stop)

    def test_chain_counts_displayed_steps_and_keeps_goal(self):
        t = proposal("沿路线走到下楼梯，最多十步，有怪就停")
        g = t.game
        plan = g.walk_plan
        for text, n in (
            ("少走一步", 3),
            ("把这段缩到一步", 1),
            ("再加两格", 3),
            ("减到两步", 2),
            ("把步数加到三步", 3),
            ("走完剩下的路线", 4),
            ("把步数减半", 2),
            ("再走多一格", 3),
            ("这段距离缩短一步", 2),
        ):
            self.assertIn(f"最多 {n} 步至 ({7 + n},4)", t.say(text))
            self.assertEqual(g.pending["length"], n)
            self.assertEqual(g.pending["intent"]["stairs"], "下")
            self.assertEqual(g.walk_plan, plan)
            self.assertEqual(g.frame.x, 7)
            self.assertFalse(g.steps)
        self.look.assert_not_called()
        t.expect(("l", scene(1)), ("l", scene(2)))
        self.assertIn("余下 2 步", t.say("确定"))
        self.assertEqual(self.look.call_count, 2)
        t.say("确定")
        self.assertEqual(g.frame.x, 9)

    def test_reject_and_invalidate(self):
        for text in (
            "取消",
            "确定，改成一步",
            "一步再确定",
            "再多走三步",
            "加到一步",
            "减少到四步",
            "步数减半",
            "改成０２步",
            "改成1 2步",
            "改成两三步",
            "减去三步",
            "改到上楼梯",
            "少走一步就下楼",
            "别多走一步",
            "上一步走多了",
            "步数增加到了三步",
            "前面走少一步",
            "改成三步吗",
            "步数改成几步",
            "只走半步",
        ):
            with self.subTest(text=text):
                t = proposal()
                t.say("先走三格")
                self.assertEqual(t.game.pending["length"], 3)
                t.say(text)
                self.assertFalse(t.game.pending or t.game.walk_plan)
                t.say("确定")
                self.assertFalse(t.game.steps)
        self.look.assert_not_called()

    def test_stale_edits_never_refresh_consent(self):
        t = proposal()
        t.game.tty.read = lambda: scene(1)
        self.assertIn("改变", t.say("改为两格"))
        self.assertFalse(t.game.pending)
        t = proposal()
        t.game.walk_plan = preview(True).game.walk_plan
        self.assertIn("没有可用", t.say("少走一格"))
        t = proposal()
        t.game.pending["length"] = 2
        t.say("少走一步")
        self.assertFalse(t.game.pending)
        self.look.assert_not_called()

    def test_revised_walk_stops_early(self):
        t = proposal("沿路线走两步，有怪就停")
        t.say("再走多两步")
        t.expect(("l", scene(1, danger=True)))
        self.assertIn("1/4", t.say("确定"))
        self.assertFalse(t.game.pending or t.game.walk_plan)
        self.assertEqual(self.look.call_count, 1)

    def test_preview_respects_corridor_corners(self):
        # A corridor can be walked on, but it cannot protect a diagonal step.
        t = preview()
        g = t.game
        g.walk_edits = True
        g.frame = screen(tiles={(8, 4): "#", (7, 5): "#", (8, 5): ">"})
        t.say("到下楼梯怎么走")
        self.assertEqual(len(g.walk_plan.points), 2)
        self.assertIn(g.walk_plan.points[0], ((8, 4), (7, 5)))
        self.assertEqual(g.walk_plan.points[-1], (8, 5))
        t.say(WALK)
        self.assertEqual(g.pending["length"], 2)
        self.look.assert_not_called()
