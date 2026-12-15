"""A model score never decides direction, count, or permission."""

import os
import unittest
from unittest.mock import patch

import approach_words
from experiments.round47.evaluate import point, room
from experiments.round48.head import guarded
from farlook import Glance
from route_walk import _STOP


def yes(text):
    return 1.0


yes.threshold = 0.99


class SpokenWalk(unittest.TestCase):
    def test_conflicts_stay_out_of_model(self):
        for text in (
            "从门前走回出生点",
            "走过门",
            "我走到门口了",
            "我走到了门旁边",
            "我已经到门口",
            "走到门背面",
            "你让我走到门边",
            "我刚走到门边",
            "走到门后",
            "往门内走",
            "去门里",
            "我想去门里面站着",
            "你带我去过门前了",
            "去门右侧",
            "挪到门边，最多二十一步",
            "去门口，最多两格，最多三步",
            "我在门左边，挪到门前",
            "帮我先走到门旁，改成别动",
            "我想去门前，然后进门",
        ):
            self.assertIsNone(approach_words.candidate(text, _STOP), text)

    def test_decline_is_final(self):
        t = room("R")

        def fail(text):
            raise ValueError("unavailable")

        def no(text):
            return 0.98

        no.threshold = 1.0
        for score in [fail, no, None]:
            t.game.approach_filter = score
            t.say("先帮我往门边挪过去")
            self.assertFalse(t.game.pending or t.keys)
        t.game.approach_filter = fail
        t.say("去门口")
        self.assertEqual(t.game.pending["type"], "route_walk")

    def test_mask_does_not_lose_destination_or_cap(self):
        t = room("LR")
        g = t.game
        inputs = []

        def capture(text):
            inputs.append(text)
            return 1.0

        capture.threshold = 0.9
        g.approach_filter = capture
        text = "我想往西面的门旁边挪，最多两步，先别开"
        ticket = g.preview(text)
        self.assertTrue(ticket["walk_door"])
        self.assertFalse(g.pending or t.keys)
        t.say(text, preview_id=ticket["preview_id"])
        self.assertEqual(inputs, ["我想往地标旁边挪"])
        self.assertEqual(g.pending["length"], 2)
        self.assertEqual(g.walk_plan.goal, point("L", 4))
        with patch(
            "farlook.inspect_cell", return_value=Glance(True, "+", "a spellbook")
        ):
            self.assertIn("未能核实", t.say("确定"))
        self.assertFalse(g.pending or t.keys)

    def test_no_target_guess(self):
        t = room("LR")
        t.game.approach_filter = yes
        t.say("就到门旁边停下")
        self.assertEqual(len(t.game.locate_info["cells"]), 2)
        self.assertFalse(t.game.pending or t.keys)

    @unittest.skipUnless(os.getenv("NH_APPROACH") == "1", "local weights")
    def test_selected_model(self):
        t = room("L")
        t.game.approach_filter = guarded()
        for text in (
            "请移动到门旁边就行吗",
            "我推测要去门边",
            "想让我往门边挪过去么",
            "靠到门边会惊动什么",
        ):
            t.say(text)
            self.assertFalse(t.game.pending or t.keys, text)
        t.say("我想去门那里站着")
        self.assertEqual(t.game.pending["plan"].goal, point("L", 4))
        t.say("取消")
        t.say("往门边靠，先不要开")
        self.assertEqual(t.game.pending["plan"].goal, point("L", 4))
        t.say("取消")
        t.say("确定")
        self.assertFalse(t.game.pending or t.keys)
