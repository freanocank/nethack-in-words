"""Safety properties of a retraction when the previous amount is still on screen."""

import unittest
from unittest.mock import Mock

import actions
from experiments.round8.evaluate import setup
from experiments.round10.evaluate import client, fixture


class Corrections(unittest.TestCase):
    def start(self, op="stash_some", n=1):
        g = client("offline")
        g.paired_edits = True
        setup(g, dict(op=op, count=n, target="口粮"), *fixture("fresh"))
        g.execute = Mock(side_effect=AssertionError("Unexpected execution"))
        g.press = Mock()
        return g

    def test_repeated_replacement_tracks_latest_role(self):
        g = self.start()
        for text, op, n in (
            ("不是存一份，是留两份", "stash_keep", 2),
            ("不是留两份，是存三份", "stash_some", 3),
            ("存的从三份改成四份", "stash_some", 4),
            ("再多留一份", "stash_keep", 3),
        ):
            old = g.pending
            g.interpret(text)
            self.assertIsNotNone(g.pending, text)
            self.assertIsNot(g.pending, old)
            plan = g.pending["intent"]
            self.assertEqual(
                actions.normalize(plan), dict(op=op, target="口粮", count=n)
            )
            for k in ("bag", "expected"):
                self.assertEqual(plan[k], old["intent"][k])
        g.interpret("不是存四份，是留两份")
        self.assertIsNone(g.pending)
        g.interpret("确定")
        self.assertIsNone(g.pending)
        g.press.assert_not_called()

    def test_unsafe_input_with_a_confident_classifier(self):
        for guess in ("first", "last"):
            for phrase in (
                "别把存一份改成留两份",
                "存一份改成留两份吗",
                "存一份，然后留两份",
                "不是存一份，是扔两份",
                "存一份不对，留两份也不对",
                "不是存一份，是留两根",
                "不是存一份，是留两份苹果",
                "他说不是存一份，是留两份",
                "留两份还是存一份",
                "不是存一份，是袋里留两份",
                "不是存四份，是留两份",
                "不是存一份，是留六份",
                "不是存一份，是留三十份",
                "不是存一份，是留1 2份",
                "先存一份再留两份然后取三份",
                "不是留两份，是存一份",
                "我没说把存一份改成留两份",
                "不要把存一份改成留两份",
                "存一份，留两份",
            ):
                g = self.start()
                g.pair_filter = Mock(return_value=(guess, 1.0), threshold=0.9)
                g.interpret(phrase)
                self.assertIsNone(g.pending, (guess, phrase))
                g.press.assert_not_called()

    def test_reverse_amount_is_not_a_proposal(self):
        for direction, verb in (("retrieve", "取"), ("drop", "放下"), ("stash", "存")):
            g = self.start(direction + "_keep", 2)
            g.interpret(f"不是{verb}一份，是留两份")
            self.assertIsNone(g.pending)
            if direction == "retrieve":
                g.press.assert_called_once_with("\x1b")
            else:
                g.press.assert_not_called()

    def test_reversed_roles_use_explicit_retraction(self):
        g = self.start("drop_some")
        g.interpret("刚刚说扔一份搞反了，我要的是身上留一份")
        self.assertEqual(
            actions.normalize(g.pending["intent"]),
            dict(op="drop_keep", count=1, target="口粮"),
        )
        g.interpret("刚刚说扔一份搞反了，我要的是身上留一份")
        self.assertIsNone(g.pending)
        g.press.assert_not_called()

    def test_missing_model_does_not_allow_weak_edits(self):
        for value in (
            ("last", 0.4),
            ("first", 1.0),
            ("last", float("nan")),
            RuntimeError("offline"),
        ):
            g = self.start()
            g.pair_filter = Mock(return_value=value, threshold=0.9)
            if isinstance(value, Exception):
                g.pair_filter.side_effect = value
            g.interpret("刚才说的存一份不对，我想留两份")
            g.pair_filter.assert_called_once()
            self.assertIsNone(g.pending)
            g.press.assert_not_called()
