"""Check the selected runtime path without importing torch or bypassing consent."""

import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.round35.evaluate import scene
from experiments.round35.replay import WALK
from experiments.round35.test_walk import FLOOR, preview

HERE = Path(__file__).resolve().parent


def propose(n, enable=True):
    t = preview()
    t.game.walk_edits = True
    t.game.spoken_walk = enable
    t.say(f"沿路线走到下楼梯，最多{n}步，有怪就停")
    return t


class Spoken(unittest.TestCase):
    def test_real_dispatch_for_all_edits(self):
        with patch("farlook.inspect_cell", side_effect=AssertionError("early glance")):
            for folder, expected in (
                (
                    HERE.parent / "round36",
                    dict(revise=24, stretch=20, shorten=16, assessment=11),
                ),
                (HERE, dict(talk=12, contrast=10, live=15, voice=12)),
            ):
                for group, count in expected.items():
                    hits = 0
                    for line in (folder / (group + ".tsv")).read_text().splitlines():
                        n, goal, text = line.split("\t")
                        t = propose(n)
                        plan = t.game.walk_plan
                        t.say(text)
                        self.assertFalse(t.game.steps, text)
                        if t.game.pending:
                            self.assertNotEqual(goal, "0", text)
                            self.assertEqual(t.game.pending["length"], int(goal), text)
                            self.assertEqual(t.game.walk_plan, plan)
                            self.assertEqual(t.game.pending["intent"]["stairs"], "下")
                            hits += 1
                        else:
                            self.assertFalse(t.game.walk_plan)
                    self.assertEqual(hits, count, group)

    def test_followup_needs_another_confirmation(self):
        t = propose(4)
        t.say("先走一半吧")
        t.say("少往前走一步好了")
        self.assertEqual(t.game.pending["length"], 1)
        with patch("farlook.inspect_cell", return_value=FLOOR) as look:
            t.expect(("l", scene(1)))
            self.assertIn("1/1", t.say("确定"))
            t.say("确定")
            self.assertEqual(look.call_count, 1)
        self.assertEqual(t.game.frame.x, 8)

    def test_reject_without_reusing_path(self):
        for text in (
            "先走一半吧",
            "先走一个格子再捡",
            "确定先走两格",
            "我想多往前走两格",
            "我想先走半步",
            "多往后走一格",
            "先走1 2格看看",
        ):
            t = propose(3)
            t.say(text)
            self.assertFalse(t.game.pending or t.game.walk_plan, text)
            t.say("确定")
            self.assertFalse(t.game.steps)

    def test_old_path_and_stale_screen(self):
        t = propose(4, False)
        t.say("先走一半吧")
        self.assertFalse(t.game.pending)
        t = propose(4)
        t.game.tty.read = lambda: scene(1)
        self.assertIn("改变", t.say("先走一半吧"))
        self.assertFalse(t.game.pending)
        t.say(WALK)
        self.assertFalse(t.game.steps)
