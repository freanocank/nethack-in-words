"""Regression checks for spoken follow-ups. The default suite runs without weights."""

import os
import unittest
from unittest.mock import Mock

import actions
import reply_policy
from experiments.round6.evaluate import PACK, predict, prepare
from experiments.round6.test_dialogue import client
from study import Clock

EDIT = "总共放两份吧"
STORE = "把它们都收进麻袋里头吧"
DROP_ONE = dict(op="drop_some", count=1, target="口粮")
INSPECT = dict(op="inspect", target="口粮")


class Replies(unittest.TestCase):
    def setUp(self):
        self.g = client()
        self.g.adviser = Mock(replies=True, fast_replies=False, context=False, extended=True)
        self.g.adviser.suggest.return_value = {"op": "unknown"}
        self.reply = self.g.adviser.reply
        self.reply.return_value = ("count", 0.95)

    def test_replace_pending_without_sending_keys(self):
        g = self.g
        prepare(g, DROP_ONE)
        previous = g.pending
        self.assertIn("模型建议", g.interpret(EDIT))
        self.reply.assert_called_once_with("drop_some", EDIT)
        self.assertIsNot(g.pending, previous)
        self.assertEqual(g.pending["type"], "confirm")
        proposal = g.pending["intent"]
        self.assertTrue(proposal["learned"] and proposal["followup"])
        self.assertEqual(actions.normalize(proposal), dict(DROP_ONE, count=2))
        self.assertEqual(proposal["expected"], previous["intent"]["expected"])
        g.interpret("取消")
        g.interpret("确定")
        self.assertIsNone(g.pending)
        g.execute.assert_not_called()

    def test_known_edit_and_confirmation_bypass_classifier(self):
        g = self.g
        prepare(g, DROP_ONE)
        g.interpret("改成两份")
        self.assertFalse(g.pending["intent"].get("learned"))
        g.execute = Mock()
        g.interpret("确认")
        g.execute.assert_called_once_with(g.intent, approved=True)
        self.assertEqual(actions.normalize(g.intent), dict(DROP_ONE, count=2))
        self.reply.assert_not_called()

    def test_unusable_result_disarms(self):
        for result in (
            ("count", 0.699),
            ("count", float("nan")),
            ("stop", 1),
            ("target", 1),
            ("bad", 1),
            None,
        ):
            with self.subTest(result=result):
                prepare(self.g, DROP_ONE)
                self.reply.return_value = result
                if result is None:
                    self.reply.side_effect = TimeoutError
                self.g.interpret(EDIT)
                self.assertIsNone(self.g.pending)
                self.g.interpret("确定")
                self.g.execute.assert_not_called()

    def test_legacy_mode_and_ablation(self):
        g = self.g
        g.adviser.replies = False
        prepare(g, DROP_ONE)
        g.interpret(EDIT)
        self.assertIsNone(g.pending)
        g.adviser.replies = g.adviser.fast_replies = True
        prepare(g, DROP_ONE)
        g.interpret(EDIT)
        self.assertEqual(actions.normalize(g.intent), dict(DROP_ONE, count=2))
        self.assertFalse(g.intent["learned"])
        self.reply.assert_not_called()
        g.execute.assert_not_called()

    def test_reference_requires_current_unique_item_and_bag(self):
        g = self.g
        self.reply.return_value = ("stash", 1)
        prepare(g, INSPECT)
        self.assertEqual(actions.normalize(g.recognize(STORE, Clock())[0]), {"op": "unknown"})
        self.reply.assert_not_called()
        g.interpret(STORE)
        self.reply.assert_called_once_with("inspect", STORE)
        self.assertTrue(g.intent["learned"])
        self.assertEqual(g.pending["intent"]["bag"], g.items[-1])
        self.assertEqual(g.intent["expected"], g.items[1])
        self.assertEqual(actions.normalize(g.intent), dict(op="stash", target="口粮"))
        for change in ("missing", "duplicate", "stale", "different", "no_focus"):
            with self.subTest(change=change):
                prepare(g, INSPECT)
                if change == "missing":
                    g.items.pop()
                elif change == "duplicate":
                    g.items.append(dict(g.items[-1], letter="e"))
                elif change == "stale":
                    g.focus["at"] = "different"
                elif change == "different":
                    g.items[1]["count"] -= 1
                else:
                    g.focus = None
                g.interpret(STORE)
                self.assertIsNone(g.pending)
                g.execute.assert_not_called()

    def test_untrusted_slots_even_when_confident(self):
        for prior, kind, examples in (
            (
                DROP_ONE,
                "count",
                ("三份留着", "改成留三份", "改成-2份", "总共放五份吧", "总共放两份还是三份"),
            ),
            (dict(op="eat", target="口粮"), "target", ("换成苹果汁", "换成毒苹果", "换成苹果派")),
            (dict(op="move", count=2, direction="n"), "direction", ("向东看", "右边有怪", "朝下挪一步")),
            (dict(op="talk", direction="n"), "direction", ("刚才谁说改找右边的聊来着",)),
            (INSPECT, "stash", ("把它放到麻袋旁边", "把它们的一半放进麻袋里")),
            (INSPECT, "eat", ("把它给宠物吃", "我已经吃了它")),
        ):
            for text in examples:
                with self.subTest(text=text):
                    g = self.g
                    prepare(g, prior)
                    self.reply.return_value = (kind, 1)
                    for classify in (self.reply, None):
                        self.assertIsNone(reply_policy.resolve(text, prior, g.items, g.focus, classify))
                    g.interpret(text)
                    self.assertIsNone(g.pending)
                    g.execute.assert_not_called()


@unittest.skipUnless(os.getenv("NH_SEVEN") == "1", "requires local MiniLM and round 7 weights")
class FrozenEvaluation(unittest.TestCase):
    def test_sealed_dialogues(self):
        from experiments.round7.evaluate import TRANSFER, build, verify

        sets = verify()
        g = build("mini7")
        self.addCleanup(g.adviser.pool.shutdown)
        for name, minimum in (
            ("blind", 38),
            ("transfer", 25),
            ("caution", 0),
            ("field", 32),
            ("history", 80),
        ):
            hits = 0
            for i, row in enumerate(sets[name]):
                result, _, _ = predict(g, row, TRANSFER if name == "transfer" else PACK)
                self.assertFalse(result["attempted"], (name, i))
                self.assertNotIn("error", g.intent, (name, i))
                if result["predicted"]["op"] != "unknown":
                    self.assertTrue(result["review"] and result["followup"], (name, i))
                    self.assertEqual(result["predicted"], row["label"], (name, i))
                    hits += 1
            self.assertGreaterEqual(hits, minimum, name)
