"""Exercise public dispatch, private consent, segment bounds and fresh inspections."""

import unittest
from unittest.mock import patch

from experiments.round15.test_guard import screen
from experiments.round35.evaluate import preview as trial
from experiments.round35.evaluate import scene
from experiments.round35.replay import BACK, LIMIT, WALK
from farlook import Glance

FLOOR = Glance(True, ".", "floor of a room")
DOWN = Glance(True, ">", "staircase down")


def preview(up=False):
    t = trial(up)
    t.game.tty.send = t.send
    return t


class Walk(unittest.TestCase):
    def setUp(self):
        lookup = patch("farlook.inspect_cell", return_value=FLOOR)
        self.look = lookup.start()
        self.addCleanup(lookup.stop)

    def test_bounds_and_remaining_path(self):
        t = preview()
        g = t.game
        ticket = g.preview(LIMIT)
        self.assertEqual(ticket["walk_limit"], 2)
        self.assertFalse(g.pending)
        self.assertIn("(9,4)", t.say(LIMIT, preview_id=ticket["preview_id"]))
        self.look.assert_not_called()
        t.expect(("l", scene(1)), ("l", scene(2)))
        self.assertIn("余下 2 步", t.say("确定"))
        self.assertEqual(g.walk_plan.points, ((10, 4), (11, 4)))
        self.assertFalse(g.pending)
        self.assertIn("(11,4)", t.say(WALK))
        self.look.side_effect = [FLOOR, DOWN]
        t.expect(
            ("l", scene(3)), ("l", scene(4, message="There is a staircase down here."))
        )
        self.assertIn("到达目标", t.say("确定"))
        self.assertFalse(g.walk_plan)
        t.say("确定")
        self.assertEqual(self.look.call_count, 4)

    def test_pet_arrives_exactly_at_cap(self):
        for square in ((10, 4), (11, 4)):
            t = preview()
            t.say(LIMIT)
            pet = screen(
                (9, 4), 3, tiles={(11, 4): ">", square: "d"}, pets=[list(square)]
            )
            t.expect(("l", scene(1)), ("l", pet))
            reply = t.say("确定")
            self.assertIn("已到步数上限", reply)
            self.assertIn("宠物", reply)
            self.assertFalse(t.game.walk_plan or t.game.path_info)
            t.say(WALK)
            self.assertFalse(t.game.pending)

    def test_no_stale_path_or_impersonated_goal(self):
        for text in ("确定，再走一步", "取消", "确认", "不", "改成一步", "好"):
            t = preview()
            t.say(WALK)
            t.say(text)
            t.say("确定")
            self.assertFalse(t.game.pending or t.game.walk_plan)
        t = preview()
        self.assertIn("不符", t.say(BACK))
        self.assertFalse(t.game.pending)
        t.say(WALK)
        self.assertFalse(t.game.pending)
        t = preview()
        t.say(WALK)
        t.game.tty.read = lambda: scene(1)
        self.assertIn("改变", t.say("确定"))
        t = preview()
        t.say(WALK)
        t.game.walk_plan = preview(True).game.walk_plan
        self.assertIn("没有可用", t.say("确定"))
        self.look.assert_not_called()

    def test_cannot_infer_terrain_or_overwrite_after_look(self):
        for result in (
            Glance(False),
            Glance(True, ".", "doorway"),
            Glance(True, ".", "ice"),
            DOWN,
        ):
            t = preview()
            self.look.return_value = result
            t.say(WALK)
            self.assertIn("没有发送移动键", t.say("确定"))
            self.assertFalse(t.game.walk_plan)
        t = preview()
        t.say(WALK)

        def change(g, x, y):
            g.tty.read = lambda: scene(0, danger=True)
            return FLOOR

        self.look.side_effect = change
        self.assertIn("变化", t.say("确定"))

    def test_stop_after_first_turn(self):
        hurt = scene(1)
        hurt.stats["hp"] -= 1
        pet = screen((8, 4), 2, tiles={(9, 4): "d", (11, 4): ">"}, pets=[[9, 4]])
        trap = screen((8, 4), 2, tiles={(9, 4): "^", (11, 4): ">"})
        for end in (
            hurt,
            pet,
            trap,
            scene(1, danger=True),
            scene(1, message="You hear a sound."),
            scene(1, message="--More--"),
            scene(0),
            scene(2),
        ):
            self.look.reset_mock()
            t = preview()
            t.say(WALK)
            t.expect(("l", end))
            t.say("确定")
            self.assertEqual(self.look.call_count, 1)
            self.assertFalse(t.game.pending or t.game.walk_plan)

    def test_no_second_step_after_look_fails(self):
        t = preview()
        t.say(WALK)
        self.look.side_effect = [FLOOR, Glance(False)]
        t.expect(("l", scene(1)))
        self.assertIn("1/4", t.say("确定"))
        self.assertFalse(t.game.walk_plan)

    def test_corridor_and_stairs_are_not_single_step_floor(self):
        t = preview()
        t.game.frame = screen(tiles={(8, 4): "#", (9, 4): ">"})
        t.say("到下楼梯怎么走")
        t.say("沿路线走一步")
        self.assertFalse(t.game.pending)
        t.say("到下楼梯怎么走")
        t.say(WALK)
        self.look.side_effect = [Glance(True, "#", "corridor"), DOWN]
        t.expect(
            ("l", screen((8, 4), 2, tiles={(9, 4): ">"})),
            ("l", screen((9, 4), 3, tiles={(8, 4): "#"})),
        )
        self.assertIn("2/2", t.say("确定"))

    def test_bound_twenty(self):
        def long(k):
            return screen(
                (7 + k, 4),
                k + 1,
                tiles={**{(x, 4): "." for x in range(8, 30)}, (30, 4): ">"},
            )

        t = preview()
        t.game.frame = long(0)
        t.say("到下楼梯怎么走")
        self.assertIn("最多 20 步", t.say(WALK))
        t.expect(*(("l", long(i)) for i in range(1, 21)))
        self.assertIn("余下 3 步", t.say("确定"))
        t.say("确定")
        self.assertEqual(self.look.call_count, 20)

    def test_no_movement_on_review_only(self):
        t = preview()
        ticket = t.game.preview(WALK)
        t.say(WALK, preview_id=ticket["preview_id"], review_only=True)
        self.assertFalse(t.game.pending or t.game.walk_plan)
        self.look.assert_not_called()
