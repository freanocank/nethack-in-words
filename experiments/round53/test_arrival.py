import unittest
from unittest.mock import patch

import arrival_gold
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import look
from experiments.round39.test_gold import WALK
from experiments.round53.evaluate import Floor
from farlook import Glance


class Arrival(unittest.TestCase):
    def test_preview_recheck_and_edit(self):
        r = Floor()
        r.arrive()
        text = "地上留一枚"
        p = r.g.preview(text)
        self.assertEqual(p["arrival_amount"], ("keep", 1, 0))
        self.assertFalse(r.keys or r.g.pending)
        r.t.say(text, preview_id=p["preview_id"])
        self.assertEqual(r.g.pending["count"], 3)
        self.assertFalse(arrival_gold.active(r.g))
        self.assertIn("确认拾取", r.t.say("改成两枚"))
        self.assertEqual(r.g.pending["count"], 2)
        r.t.say("确定")
        self.assertEqual(r.keys, [":"])
        r.t.say("确认拾取")
        self.assertEqual(r.taken, 2)
        r.t.say("确认拾取")
        self.assertEqual(r.keys.count("2,"), 1)

    def test_interruption_not_an_arrival(self):
        r = Floor()
        r.g.tty.send = r.t.send
        r.t.say(WALK)
        r.t.expect(("ml", screen((8, 4), turn=2, pets=[], message="You hear a sound.")))
        with patch(
            "farlook.inspect_cell", return_value=Glance(True, "$", "4 gold pieces")
        ):
            r.t.say("确定")
        self.assertFalse(arrival_gold.active(r.g))
        r.t.say("只拿一枚")
        self.assertFalse(r.g.pending or r.g.steps)

    def test_mixed_floor_no_guess(self):
        r = Floor()
        r.arrive()
        r.g.tty.send = r.t.send
        r.t.expect(
            (":", look("a key", "4 gold pieces")),
            (" ", screen((8, 4), turn=2, pets=[])),
        )
        self.assertIn("多组", r.t.say("这堆全拿走"))
        self.assertFalse(r.g.pending)

    def test_stale_after_change_of_topic_or_cancel(self):
        for text in ("取消", "状态"):
            r = Floor()
            r.arrive()
            if text == "取消":
                r.t.say("只捡两枚")
            r.t.say(text)
            self.assertFalse(arrival_gold.active(r.g))
            r.t.say("只捡两枚")
            self.assertFalse(r.g.pending or r.g.steps)

    def test_unsafe_quantity(self):
        for text in ("拿两枚，地上留三枚", "只捡五枚", "地上留四枚"):
            r = Floor()
            r.arrive()
            r.t.say(text)
            self.assertEqual(r.keys, [":"])
            self.assertFalse(r.g.pending)
        for text in (
            "只捡二十一枚",
            "先拿零枚",
            "先拿1 2枚",
            "留一枚给我",
            "从背包拿两枚",
            "地上剩两枚",
        ):
            r = Floor()
            r.arrive()
            r.t.say(text)
            self.assertFalse(r.keys or r.g.pending, text)

    def test_half_and_large_stacks(self):
        self.assertIsNone(arrival_gold.resolve(("half", 0, 0), 3))
        self.assertIsNone(arrival_gold.resolve(("keep", 1, 0), 22))
        self.assertEqual(arrival_gold.resolve(("half", 0, 0), 6), 3)
        self.assertEqual(arrival_gold.resolve(("all", 0, 0), 42), 42)

    def test_wrong_unit_cancels(self):
        r = Floor()
        r.arrive()
        r.t.say("只拿两枚")
        r.t.say("改为三份")
        self.assertFalse(r.g.pending)
        self.assertEqual(r.keys, [":"])

    def test_live_screen_changed_before_approval(self):
        r = Floor()
        r.arrive()
        r.t.say("先拿一枚")
        r.g.tty.read = lambda: screen((8, 4), turn=3, pets=[])
        r.t.say("确认拾取")
        self.assertFalse(r.g.pending)
        self.assertEqual(r.keys, [":"])
