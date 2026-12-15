"""Boundary checks for commands, partial healing and interrupted turns."""

import unittest
from unittest.mock import Mock

import rest_until
from experiments.round32.test_turn_watch import WAIT, session
from experiments.round33.evaluate import frame

REST = "原地休息，回满血就停"


class Recovery(unittest.TestCase):
    def test_partial_then_goal_and_single_use(self):
        t = session(frame())
        t.game.adviser = Mock()
        text = "最多等六回合，血量回到15就停"
        preview = t.game.preview(text)
        self.assertEqual((preview["hp_goal"], preview["prediction"]["count"]), (15, 6))
        self.assertFalse(t.game.pending)
        self.assertIn("11/18", t.say(text, preview_id=preview["preview_id"]))
        t.expect(*((".", frame(h, i)) for i, h in enumerate([11, 12, 13, 13, 16], 2)))
        reply = t.say("确定")
        self.assertIn("5/6", reply)
        self.assertIn("达到目标 15", reply)
        self.assertFalse(t.game.pending)
        self.assertFalse(t.game.adviser.mock_calls)
        t.say("确定")

    def test_no_healing_and_target_at_cap(self):
        for final in (17, 18):
            t = session(frame())
            self.assertIn("最多 20 回合", t.say(REST))
            t.expect(
                *((".", frame(11, i)) for i in range(2, 21)), (".", frame(final, 21))
            )
            reply = t.say("确认")
            self.assertIn("20/20", reply)
            self.assertIn("上限" if final == 17 else "达到目标", reply)

    def test_unchanged_wait_still_interrupts_on_healing(self):
        t = session(frame())
        t.say(WAIT)
        t.expect((".", frame(12, 2)))
        self.assertIn("状态", t.say("确定"))

    def test_no_offer(self):
        for text in (
            "等到19点血",
            "等到满血",
            "等到12点血",
            "等到0点血",
            "等到1 5点血",
            "等到满血，最多两十轮",
            "等到满血，最多21回合",
            "喝药把血回满",
            "宠物满血就停，等三回合",
        ):
            t = session(frame(18))
            t.say(text)
            self.assertFalse(t.game.pending, text)
        t = session(frame())
        t.game.watch_turns = False
        self.assertIn("未开启", t.say(REST))
        self.assertFalse(t.game.pending)

    def test_danger_on_same_turn_and_invalid_stats(self):
        maximum = frame(12, 2)
        maximum.stats["maxhp"] = 19
        effect = frame(12, 2)
        effect.stats["effects"] = "Hungry"
        lost = frame(12, 2)
        lost.stats.pop("hp")
        for change, reason in (
            (frame(10, 2), "下降"),
            (frame(18, 2, tiles={(22, 5): "d"}), "疑似生物"),
            (frame(12, 2, message="You hear something."), "新消息"),
            (frame(12, 2, message="--More--"), "尚未核实"),
            (frame(13, 3), "异常"),
            (maximum, "无法核对"),
            (effect, "状态"),
            (lost, "无法核对"),
        ):
            t = session(frame())
            t.say(REST)
            t.expect((".", change))
            self.assertIn(reason, t.say("确定"))
            self.assertFalse(t.game.pending)

    def test_drop_after_progress(self):
        t = session(frame())
        t.say(REST)
        t.expect((".", frame(15, 2)), (".", frame(14, 3)))
        self.assertIn("下降", t.say("确定"))

    def test_stale_and_cancel(self):
        for reply in ("取消", "好", "确定再搜索", "确定"):
            t = session(frame())
            t.say(REST)
            if reply == "确定":
                t.game.frame = frame(12)
            t.say(reply)
            t.say("确定")
            self.assertFalse(t.game.pending)

    def test_explicit_target_only(self):
        for text in (
            "等到满血再下楼",
            "等到HP回到1 6点",
            "等到12%血",
            "别管怪物，等到满血",
            "等到满血，最多3回合，最多4回合",
        ):
            self.assertEqual(rest_until.parse(text)["op"], "unsafe")
