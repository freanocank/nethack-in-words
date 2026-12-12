"""No step can reuse an old map, click, preview, or approval."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import actions
import farlook
import route_steps
from adventure import Adventure
from experiments.round15.test_guard import screen
from study import Clock

FLOOR = farlook.Glance(True, ".", "floor of a room")
ASK = "沿路线走一步"


class Step(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch("adventure.Tty") as factory, patch.object(Adventure, "refresh"):
            self.tty = factory.return_value
            self.tty.home = Path(temp.name)
            self.tty.has_save.return_value = self.tty.connected.return_value = False
            self.before = screen(tiles={(10, 4): "$"})
            self.tty.start.return_value = self.tty.read.return_value = self.before
            self.g = Adventure(home=self.tty.home, ai=False, route_steps=True)
        self.inspect = patch("route_steps.farlook.inspect_cell", return_value=FLOOR)
        self.look = self.inspect.start()
        self.addCleanup(self.inspect.stop)
        self.tty.send.side_effect = AssertionError("unexpected movement")

    def plan(self):
        state = self.g.act("到金币怎么走")
        self.assertTrue(state["route_steps"])
        self.assertEqual(state["step_direction"], "右")
        self.assertEqual(
            state["events"][-1]["path"]["points"], [[8, 4], [9, 4], [10, 4]]
        )

    def propose(self):
        state = self.g.act(ASK, typed=True)
        self.assertEqual(state["pending"], "route_step")
        self.assertEqual(state["step_direction"], "右")
        self.assertFalse(state["events"][-1]["reviewable"])
        self.assertEqual(state["events"][-1]["prediction"], {"op": "route_step"})
        self.look.assert_not_called()
        self.tty.send.assert_not_called()

    def test_no_context_or_standalone_training(self):
        self.assertFalse(self.g.act(ASK)["pending"])
        self.plan()
        self.assertEqual(self.g.recognize(ASK, Clock())[0]["op"], "unsafe")
        self.g.act("查看状态")
        self.assertIsNone(self.g.walk_plan)
        self.assertFalse(self.g.act(ASK)["pending"])
        with self.assertRaises(ValueError):
            actions.validate({"op": "route_step", "direction": "e"})
        self.tty.send.assert_not_called()

    def test_only_exact_consent(self):
        for value in (
            "取消",
            "确认",
            "好",
            "确定！",
            "不要确定",
            "是",
            "好吧",
            "走两步",
            "往右走",
            "再说",
            "继续",
            ASK,
            "",
        ):
            with self.subTest(value=value):
                self.plan()
                self.propose()
                state = self.g.act(value)
                self.assertIsNone(state["pending"])
                self.assertIsNone(self.g.walk_plan)
                self.assertIn("取消", state["events"][-1]["reply"])
                self.g.act("确定")
                self.tty.send.assert_not_called()
                self.look.assert_not_called()

    def test_unusable_floor_or_uncertain_inspection(self):
        for result in (
            farlook.Glance(False),
            farlook.Glance(True, ".", "doorway"),
            farlook.Glance(True, ".", "ice"),
            farlook.Glance(True, "#", "floor of a room"),
        ):
            self.look.reset_mock()
            self.look.return_value = result
            self.plan()
            self.propose()
            state = self.g.act("确定")
            self.look.assert_called_once_with(self.g, 8, 4)
            self.assertIn("没有发送移动键", state["events"][-1]["reply"])
            self.assertIsNone(self.g.walk_plan)
            self.assertIsNone(self.g.pending)
            self.tty.send.assert_not_called()

    def test_stale_before_or_after_inspection(self):
        self.plan()
        self.propose()
        stale = screen(tiles={(10, 4): "$"}, pets=[[8, 4]])
        self.tty.read.return_value = stale
        state = self.g.act("确定")
        self.assertIn("改变", state["events"][-1]["reply"])
        self.assertIsNone(self.g.walk_plan)
        self.look.assert_not_called()
        self.g.frame = self.tty.read.return_value = self.before
        self.plan()
        self.propose()
        self.tty.read.side_effect = [self.before, stale]
        state = self.g.act("确定")
        self.assertIn("没有发送移动键", state["events"][-1]["reply"])
        self.tty.send.assert_not_called()

    def test_preview_does_not_mean_consent(self):
        self.plan()
        ticket = self.g.preview(ASK)
        self.assertEqual(ticket["prediction"], dict(op="route_step"))
        event = self.g.act(
            ASK, typed=True, preview_id=ticket["preview_id"], review_only=True
        )["events"][-1]
        self.assertTrue(event["review_only"])
        self.assertIsNone(self.g.pending)
        self.assertIsNone(self.g.walk_plan)
        with self.assertRaises(ValueError):
            self.g.act(ASK, typed=True, preview_id=ticket["preview_id"])
        self.tty.send.assert_not_called()
        self.look.assert_not_called()

    def test_followup_has_one_step_and_no_reusable_consent(self):
        self.plan()
        self.propose()
        new = screen(pos=(8, 4), turn=2, tiles={(10, 4): "$"})
        self.tty.send.side_effect = None
        self.tty.send.return_value = new
        state = self.g.act("确定")
        self.assertEqual(state["events"][-1]["path"]["points"], [[9, 4], [10, 4]])
        self.assertIsNone(self.g.pending)
        self.assertEqual(state["step_direction"], "右")
        self.tty.read.return_value = new
        self.g.act("确定")
        self.look.assert_called_once_with(self.g, 8, 4)
        self.tty.send.assert_called_once_with(self.before, "l")
        self.assertIsNone(self.g.walk_plan)

    def test_request_cannot_bypass_a_blocked_tile(self):
        new = screen(tiles={(10, 4): "$", (8, 3): "d"})
        self.g.frame = self.tty.read.return_value = new
        self.assertFalse(self.g.act("到金币怎么走")["step_direction"])
        state = self.g.act(ASK)
        self.assertIn("危险", state["events"][-1]["reply"])
        self.assertIsNone(self.g.pending)
        self.tty.send.assert_not_called()

    def test_classifier_can_only_propose(self):
        self.plan()
        model = Mock(return_value=1.0, threshold=0.9)
        self.g.step_filter = model
        for text in (
            "别沿着线走一格",
            "沿路线走两步",
            "沿路走到下个拐角",
            "沿路线走一步再捡东西",
            "沿着线走一格吗",
        ):
            self.assertNotEqual(
                self.g.understand(text, Clock())[0]["op"], "route_step", text
            )
        model.assert_not_called()
        state = self.g.act("顺着它挪一格")
        self.assertEqual(state["pending"], "route_step")
        self.assertEqual(state["events"][-1]["model"], "本地单步分类器")
        model.assert_called_once()
        self.look.assert_not_called()
        self.tty.send.assert_not_called()
