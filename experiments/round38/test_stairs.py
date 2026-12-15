"""Consent and destination checks for an initial request, before any map query."""

import unittest
from unittest.mock import patch

from experiments.round15.test_guard import screen
from experiments.round35.evaluate import scene
from experiments.round35.test_walk import DOWN as STAIR
from experiments.round35.test_walk import FLOOR
from experiments.round38.evaluate import start
from experiments.round38.replay import DOWN, UP


def fresh(up=False):
    t = start(up)
    t.game.tty.send = t.send
    return t


class StairWalk(unittest.TestCase):
    def setUp(self):
        observer = patch("farlook.inspect_cell", return_value=FLOOR)
        self.look = observer.start()
        self.addCleanup(observer.stop)

    def test_never_move_while_reviewing(self):
        t = fresh()
        g = t.game
        ticket = g.preview(DOWN)
        self.assertEqual(ticket["walk_stairs"], "下")
        self.assertFalse(g.walk_plan or g.pending)
        t.say(DOWN, preview_id=ticket["preview_id"], review_only=True)
        self.assertFalse(g.walk_plan or g.pending)
        self.assertIn("下楼梯 (11,4)", t.say(DOWN))
        self.assertEqual(g.pending["length"], 4)
        self.assertEqual(g.walk_plan.points, tuple((x, 4) for x in range(8, 12)))
        with patch("route_preview.plan", side_effect=AssertionError("replan")):
            self.assertIn("最多 2 步至 (9,4)", t.say("先走一半吧"))
            self.look.assert_not_called()
            t.expect(("l", scene(1)), ("l", scene(2)))
            self.assertIn("余下 2 步", t.say("确定"))
        self.assertEqual(self.look.call_count, 2)

    def test_land_on_stair_only(self):
        t = fresh()
        t.say(DOWN)
        self.look.side_effect = [FLOOR, FLOOR, FLOOR, STAIR]
        t.expect(*(("l", scene(i)) for i in range(1, 5)))
        self.assertIn("已到达目标", t.say("确定"))
        t.say("确定")
        self.assertEqual(t.game.frame.x, 11)
        self.assertFalse(t.game.steps or t.game.walk_plan)

    def test_do_not_implicitly_use_another_goal(self):
        t = fresh(True)
        t.say("到上楼梯怎么走")
        self.assertTrue(t.game.walk_plan)
        self.assertIn("没有显示", t.say(DOWN))
        self.assertFalse(t.game.pending or t.game.walk_plan)
        t.say("确定")
        t = fresh()
        t.game.frame = screen(tiles={(11, 4): ">", (8, 5): ">"})
        self.assertIn("2 处", t.say(DOWN))
        self.assertFalse(t.game.pending or t.game.walk_plan)
        self.assertEqual(len(t.game.locate_info["cells"]), 2)
        self.look.assert_not_called()

    def test_no_unsafe_or_stale_plan(self):
        for f in (scene(danger=True), screen(tiles={(30, 12): ">"}), screen()):
            t = fresh()
            t.game.frame = f
            t.say(DOWN)
            self.assertFalse(t.game.pending or t.game.walk_plan)
        t = fresh()
        t.say(DOWN)
        t.game.tty.read = lambda: scene(1)
        self.assertIn("改变", t.say("确定"))
        self.assertFalse(t.game.pending)
        self.look.assert_not_called()

    def test_cannot_change_stairs_by_responding(self):
        for reply in (UP, "确定再下去", "取消", "好", "还要捡东西"):
            t = fresh()
            t.say(DOWN)
            t.say(reply)
            self.assertFalse(t.game.pending or t.game.walk_plan)
            t.say("确定")
            self.assertFalse(t.game.steps)
        self.look.assert_not_called()

    def test_normal_query_still_only_previews(self):
        t = fresh(True)
        self.assertIn("没有移动", t.say("到上楼梯怎么走"))
        self.assertTrue(t.game.walk_plan)
        self.assertFalse(t.game.pending)
        t.say("沿路线走到上楼梯，有怪就停")
        self.assertTrue(t.game.pending)
        self.assertFalse(t.game.pending["intent"].get("direct"))
        self.look.assert_not_called()
