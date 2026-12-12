"""Exercise the learned follow-up path only in opt-in disposable games."""

import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from adventure import Adviser
from experiments.game_check import summary
from experiments.round6.replay import rations
from experiments.round7.replay import REFER
from test_real import finish_messages, isolated_game


@unittest.skipUnless(os.getenv("NH_SEVEN") == os.getenv("NH_REAL") == "1", "requires NH_SEVEN=1 NH_REAL=1")
class RealReplies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adviser = Adviser("mini7")
        cls.addClassCleanup(cls.adviser.pool.shutdown)
        cls.adviser.loader.result()

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.game = stack.enter_context(isolated_game("archeologist"))
        self.game.adviser = self.adviser
        self.game.review_context = self.game.dialogue_mode = True
        self.before = summary(self.game)
        self.assertEqual(self.before["mode"], "play")

    def assertStopped(self):
        self.assertFalse(self.game.steps)
        self.assertIsNone(self.game.pending)
        self.assertNotIn("error", self.game.intent)
        self.assertEqual(summary(self.game), self.before)

    def test_rejected_edit_disarms_original(self):
        g = self.game
        for text in ("还是留三份吧", "改成二十份", "改成两份或者三份"):
            with self.subTest(text=text):
                self.assertEqual(g.act("放下一份口粮", typed=True)["pending"], "confirm")
                g.act(text)
                self.assertStopped()
                g.act("确定")
                self.assertStopped()

    def test_wrong_object_report_and_retained_quantity(self):
        g = self.game
        for text in ("把它和苹果都收进麻袋", "我昨天把它放进麻袋了", "把它留三份"):
            with self.subTest(text=text):
                g.act("查看口粮的详情", typed=True)
                self.assertEqual(g.focus["target"], "口粮")
                g.act(text, typed=True)
                self.assertStopped()
                self.assertIsNone(g.focus)
                g.act("把它放进麻袋", typed=True)
                self.assertStopped()

    def test_learned_preview_is_single_use(self):
        g = self.game
        original = rations(g)
        self.assertGreater(original, 0)
        g.act("查看口粮的详情", typed=True)
        with patch.object(self.adviser, "reply", wraps=self.adviser.reply) as reply:
            plan = g.preview(REFER)
            self.assertEqual(plan["prediction"], dict(op="stash", target="口粮"))
            self.assertIsNone(g.pending)
            self.assertEqual(summary(g), self.before)
            token = plan["preview_id"]
            g.act(REFER, typed=True, preview_id=token)
            reply.assert_called_once()
        self.assertTrue(g.intent.get("learned"))
        self.assertTrue(g.events[-1]["previewed"])
        self.assertEqual(g.pending["type"], "confirm")
        self.assertFalse(g.steps)
        self.assertEqual(summary(g), self.before)
        with self.assertRaises(ValueError):
            g.act(REFER, typed=True, preview_id=token)
        self.assertEqual(g.pending["type"], "confirm")
        self.assertFalse(g.steps)
        g.act("确定")
        finish_messages(g)
        self.assertEqual(rations(g), 0)
        g.act("看看麻袋里有什么", typed=True)
        self.assertIn(f"口粮 × {original}", g.events[-1]["reply"])
        after = summary(g)
        with self.assertRaises(ValueError):
            g.act(REFER, typed=True, preview_id=token)
        self.assertEqual(summary(g), after)
        self.assertIsNone(g.pending)
