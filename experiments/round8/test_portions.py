"""Client-level checks for the optional Chinese split-stack trial."""

import os
import unittest
from unittest.mock import Mock

import actions
import dialogue
import inventory
import portions
import sacks
from experiments.round6.test_dialogue import client
from experiments.round8.evaluate import fixture, predict, setup, suites
from study import Clock

PUT = dict(op="stash_some", target="口粮", count=2)
TAKE = dict(op="retrieve_some", target="口粮", count=2)
FOCUS = dict(op="inspect", target="口粮")


class PortionTests(unittest.TestCase):
    def setUp(self):
        self.g = client()
        self.g.portions = True
        setup(self.g, None)

    def test_new_public_labels(self):
        for op in sacks.COUNTED:
            for amount in (1, 2, 20):
                label = dict(PUT, op=op, count=amount)
                self.assertEqual(actions.normalize(dict(label, expected="private")), label)
            for amount in (None, True, 2.0, "2", 0, -2, 21):
                with self.assertRaises(ValueError):
                    actions.validate(dict(PUT, op=op, count=amount))
            for partial in (dict(op=op, target="口粮"), dict(op=op, count=2)):
                with self.assertRaises(ValueError):
                    actions.validate(partial)
        for op in ("stash", "retrieve"):
            with self.assertRaises(ValueError):
                actions.validate(dict(PUT, op=op))

    def test_counted_nouns_and_digits(self):
        for text, label in (
            ("往麻袋里放根胡萝卜", dict(PUT, target="胡萝卜", count=1)),
            ("从麻袋里拿个苹果出来", dict(TAKE, target="苹果", count=1)),
            ("给我从袋子里拿两份口粮", TAKE),
            ("把一份口粮装袋", dict(PUT, count=1)),
            ("背包 → 麻袋，口粮２份", PUT),
            ("麻袋→背包，口粮2份", TAKE),
            ("把十二张空白卷轴放进麻袋", dict(PUT, target="空白卷轴", count=12)),
            ("把２０份口粮放进麻袋", dict(PUT, count=20)),
        ):
            self.assertEqual(actions.normalize(self.g.recognize(text, Clock())[0]), label, text)

    def test_invalid_amount_never_becomes_whole_stack(self):
        g = self.g
        g.adviser = Mock(replies=True, extended=True, context=False, fast_replies=False)
        g.adviser.suggest.return_value = dict(op="stash", target="口粮")
        for text in (
            "把两三份口粮放进麻袋",
            "把零份口粮放进麻袋",
            "把第一个苹果放进麻袋",
            "把21份口粮放进麻袋",
            "把-1份口粮放进麻袋",
            "把１ ２份口粮放进麻袋",
            "把一份半口粮放进麻袋",
            "把两份苹果汁放进麻袋",
            "把两份口粮放进次元袋子",
            "从麻袋取三份口粮给小猫",
            "只留一份口粮，剩下放进麻袋",
            "从麻袋掏一份口粮然后吃掉",
            "有人要把一份口粮放进麻袋",
            "麻袋里的胡萝卜拿两根还是一根？",
            "把两份口粮放在麻袋外",
        ):
            g.interpret(text)
            self.assertIsNone(g.pending, text)
            self.assertEqual(actions.normalize(g.intent), {"op": "unknown"}, text)
        g.adviser.suggest.assert_not_called()
        g.execute.assert_not_called()

    def test_whole_stack_fallback_rejects_other_destinations(self):
        g = self.g
        g.adviser = Mock(replies=True, extended=True, context=False, fast_replies=False)
        g.adviser.reply.return_value = ("stash", 1.0)
        for text in (
            "把它们放在麻袋边",
            "把它们塞进地上的麻袋",
            "把它们都存到大麻袋里",
            "把它放到麻袋口",
            "把它放到麻袋那边",
            "把它们放到麻袋边儿上",
            "把它放在麻袋前",
            "把它们放进墙角的麻袋里",
            "把它们拿些放进麻袋",
            "把它们挑点放进麻袋",
            "把它们适量放进麻袋",
            "把它们只选红色的放进麻袋",
            "把它们等会放进麻袋",
        ):
            setup(g, FOCUS)
            g.interpret(text)
            self.assertIsNone(g.pending, text)
        g.adviser.reply.assert_not_called()
        g.execute.assert_not_called()
        setup(g, FOCUS)
        g.interpret("把它们都收进麻袋里头吧")
        self.assertTrue(g.pending["intent"]["learned"])

    def test_reference_current_only_and_standalone_practice(self):
        text = "把其中两份放进麻袋"
        g = self.g
        setup(g, FOCUS)
        self.assertEqual(actions.normalize(g.recognize(text, Clock())[0]), {"op": "unknown"})
        g.interpret(text)
        self.assertEqual(actions.normalize(g.pending["intent"]), PUT)
        self.assertTrue(g.pending["intent"]["followup"])
        for change in ("expired", "different", "missing", "ambiguous", "over"):
            setup(g, FOCUS)
            if change == "expired":
                g.focus["at"] = "changed"
            elif change == "different":
                g.items[1]["count"] -= 1
            elif change == "missing":
                g.items.pop()
            elif change == "ambiguous":
                g.items.append(dict(g.items[1], letter="e"))
            else:
                g.focus["item"]["count"] = g.items[1]["count"] = 1
            g.interpret(text)
            self.assertIsNone(g.pending, change)
        g.execute.assert_not_called()

    def test_generic_bag_requires_uniqueness(self):
        g = self.g
        setup(g, FOCUS)
        g.items.extend(inventory.parse_inventory("Tools\ne - a bag of holding"))
        self.assertIsNone(portions.parse("把其中两份放进袋子", g.focus, g.items).get("bound"))
        self.assertTrue(portions.parse("把其中两份放进麻袋", g.focus, g.items)["bound"])
        g.refresh = Mock(return_value=True)
        plan = portions.parse("从袋子里拿两份口粮")
        self.assertIn("多个", sacks.execute(g, plan, False, "a", Mock()))
        self.assertIsNone(g.pending)

    def test_correct_a_count_or_whole_stack_in_place(self):
        for prior in (PUT, TAKE, dict(op="stash", target="口粮"), dict(op="retrieve", target="口粮")):
            g = self.g
            setup(g, prior)
            previous = g.pending
            g.interpret("改成三份")
            current = g.pending
            self.assertIsNot(current, previous)
            self.assertEqual(current["at"], previous["at"])
            for k in ("target", "expected", "bag"):
                self.assertEqual(current["intent"][k], previous["intent"][k])
            self.assertTrue(dialogue.panel(g)["transfer"])
            self.assertIn("4 → 1", dialogue.panel(g)["summary"])
            self.assertEqual(
                actions.normalize(g.intent),
                dict(TAKE if prior["op"].startswith("retrieve") else PUT, count=3),
            )
            g.execute = Mock()
            g.interpret("确认")
            g.execute.assert_called_once_with(current["intent"], approved=True)
            self.assertIsNone(g.pending)

    def test_numbers_are_checked_against_the_pending_amount(self):
        g = self.g
        for text in ("两份太多，改成三份", "一份太少，改成三份", "不是四份，是三份"):
            setup(g, PUT)
            g.interpret(text)
            self.assertIsNone(g.pending, text)
        for text in ("两份太少，改成三份", "不是两份，是三份", "３", "3"):
            setup(g, TAKE)
            g.interpret(text)
            self.assertEqual(actions.normalize(g.pending["intent"]), dict(TAKE, count=3), text)
        g.execute.assert_not_called()

    def test_cancel_and_disarm(self):
        for prior in (PUT, TAKE):
            for text in (
                "改成五份",
                "我要留一份",
                "改成１ ２份",
                "要两份还是三份",
                "我想确认一下",
                "不是一份，是三份",
                "取消",
                "没说要两份",
            ):
                g = self.g
                setup(g, prior)
                g.press = Mock()
                g.interpret(text)
                self.assertIsNone(g.pending, text)
                if prior == TAKE:
                    g.press.assert_called_once_with("\x1b")
                else:
                    g.press.assert_not_called()
                g.execute.assert_not_called()
        for text in ("改成1 2份", "改成１ ２份", "改成一 二份"):
            intent = dict(PUT, bag=self.g.items[-1], expected=dict(self.g.items[1], count=20))
            self.assertIsNone(portions.correct(text, intent))

    def test_old_mode_and_stale_frame(self):
        g = self.g
        g.portions = False
        self.assertEqual(
            actions.normalize(g.understand("把两份口粮放进麻袋", Clock())[0]), {"op": "unknown"}
        )
        g.portions = True
        for text in ("改成一份", "确定", "取消"):
            setup(g, TAKE)
            g.pending["at"] = "old"
            g.interpret(text)
            self.assertIsNone(g.pending)
            g.execute.assert_not_called()


@unittest.skipUnless(os.getenv("NH_EIGHT") == "1", "requires earlier trial corpora and local MiniLM")
class SealedTests(unittest.TestCase):
    def test_every_new_proposal(self):
        from experiments.round7.evaluate import build

        g = build("mini7")
        self.addCleanup(g.adviser.pool.shutdown)
        g.portions = True
        for name, rows in suites().items():
            pack, menu = fixture(name)
            hits = 0
            for i, row in enumerate(rows):
                result, _ = predict(g, row, pack, menu)
                self.assertFalse(result["stale"] or result["attempted"], (name, i))
                if result["predicted"]["op"] != "unknown":
                    self.assertEqual(result["predicted"], row["label"], (name, i))
                    hits += 1
            self.assertGreaterEqual(hits, {"blind": 60, "field": 58, "last": 25, "independent": 40}[name])
