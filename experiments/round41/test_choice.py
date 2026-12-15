"""Selection is scoped to the displayed candidates and never authorizes a move."""

import unittest
from unittest.mock import Mock, patch

from experiments.round11.test_farlook import PICK, screen
from experiments.round39.evaluate import point, start
from nhtty import Tty


def choose(layout="LR", text="去捡两枚金币"):
    t = start(layout)
    g = t.game
    g.collect_gold = g.gold_choice = True
    g.tty.send = t.send
    t.say(text)
    if g.steps or g.pending["type"] != "gold_choice" or g.walk_plan:
        raise AssertionError("Expected a choice before a route")
    return t


class PileChoice(unittest.TestCase):
    def test_scoped_to_the_list(self):
        for response in (
            "右边那堆",
            "第3堆",
            "右上那堆",
            "确定",
            "取消",
            "不",
            "右下那堆，捡1枚",
        ):
            t = choose("LABR", "去捡左边的两枚金币")
            self.assertEqual(
                [(p["x"], p["y"]) for p in t.game.pending["choices"]],
                [point("A"), point("L")],
            )
            t.say(response)
            self.assertFalse(t.game.pending or t.game.steps or t.game.walk_plan)
        t = choose("LABR", "去捡左边的两枚金币")
        t.say("第2堆")
        self.assertEqual(t.game.walk_plan.goal, point("L"))
        self.assertEqual(t.game.pending["intent"]["collect_count"], 2)
        t.say("改成一步")
        self.assertEqual(t.game.pending["length"], 1)
        self.assertEqual(t.game.walk_plan.goal, point("L"))
        self.assertFalse(t.game.steps)

    def test_selection_cannot_turn_a_walk_into_a_pickup(self):
        step = "走到金币，最多一步，有怪就停"
        t = choose(text=step)
        t.say("左边那堆，拿两枚")
        self.assertFalse(t.game.pending or t.game.steps)
        t = choose(text=step)
        t.say("左边那堆")
        self.assertEqual(t.game.pending["length"], 1)
        self.assertNotIn("collect_count", t.game.pending["intent"])
        self.assertEqual(t.game.walk_plan.goal, point("L"))

    def test_discard_changed_or_reordered_board(self):
        t = choose()
        t.game.tty.read = lambda: start("R").game.frame
        self.assertIn("改变", t.say("第一堆"))
        self.assertFalse(t.game.pending or t.game.steps)
        t = choose()
        t.game.pending["choices"].reverse()
        t.say("第2堆")
        self.assertFalse(t.game.pending or t.game.steps)
        t = choose()
        t.say("第二堆")
        t.game.tty.read = lambda: start("L").game.frame
        self.assertIn("改变", t.say("确定"))
        self.assertFalse(t.game.pending or t.game.steps)

    def test_confirmation_cannot_change_pile(self):
        t = choose()
        t.say("第一堆")
        self.assertEqual(t.game.walk_plan.goal, point("L"))
        t.say("换第二堆")
        t.say("确定")
        self.assertFalse(t.game.pending or t.game.steps)

    @patch("nhtty.time.sleep")
    def test_changed_cursor_with_old_prompt_is_not_ready(self, _):
        tty = Tty.__new__(Tty)
        tty.persistent = True
        tty.control = Mock()
        partial = screen(PICK, 8)
        described = screen("3 gold pieces", 8)
        tty.read = Mock(side_effect=[partial, partial, described, described])
        self.assertIs(tty.move_cursor(screen(PICK), "l"), described)
        tty.control().send.assert_called_once_with("l")
