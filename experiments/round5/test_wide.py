"""Offline corpus, argument, client, and opt-in NetHack integration checks."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import actions
from adventure import KEYS, Adventure
from experiments.game_check import summary
from experiments.pilot import key
from experiments.round5 import data, policy
from experiments.round5.compare import stats
from study import Clock
from test_real import isolated_game


class ContractTests(unittest.TestCase):
    def test_heads_and_sealed_inputs(self):
        self.assertEqual(len(data.EXTRA), 16)
        self.assertEqual(set(data.EXTRA), set(policy.EVIDENCE))
        self.assertEqual(len(data.suite("blind")), 90)
        self.assertEqual(len(data.suite("challenge")), 60)
        self.assertGreaterEqual(len(data.reserved()), 150)
        from experiments.round5.phrases import generate

        observed = {}
        for row in generate():
            label = actions.validate(row["label"])
            text = row["text"]
            self.assertTrue(actions.is_utterance(text))
            self.assertIn(label.get("target", ""), text)
            self.assertEqual(observed.setdefault(key(text), label), label)
        self.assertEqual({r["op"] for r in observed.values()}, {*data.EXTRA, "unknown"})

    def test_strict_slots(self):
        for text, op, target, expected in [
            ("向左下的路人打招呼", "talk", "", dict(op="talk", direction="sw")),
            ("找北方的人聊一下", "talk", "", dict(op="talk", direction="n")),
            ("跟南边或北边的人说话", "talk", "", dict(op="unknown")),
            ("跟那个人聊聊", "talk", "", dict(op="unknown")),
            ("往脚下扔三份口粮", "drop_some", "口粮", dict(op="drop_some", target="口粮", count=3)),
            ("给我放下十份口粮", "drop_some", "口粮", dict(op="unknown")),
            ("我想放两瓶红药和一份口粮", "drop_some", "口粮", dict(op="unknown")),
            ("我想摘下指环", "remove", "银戒指", dict(op="unknown")),
        ]:
            self.assertEqual(policy.arguments(text, op, target), expected, text)

    def test_vetoes(self):
        for text, op, item in [
            ("请把两瓶红色药水塞进麻袋", "stash", "红色药水"),
            ("从麻袋拿一部分苹果出来", "retrieve", "苹果"),
            ("把玉戒指套上", "puton", "戒指"),
            ("把银戒指摘了再去吃饭", "remove", "银戒指"),
            ("纸条上写着祈祷", "pray", ""),
            ("怎么搓魔灯", "rub", "魔灯"),
            ("我该付钱吗", "pay", ""),
            ("坐在王座上", "sit", ""),
            ("想开那个箱子", "loot", ""),
            ("让我看看余额", "pay", ""),
            ("带上背包里的手套", "puton", "手套"),
            ("把它塞进麻袋", "stash", "它"),
        ]:
            label = policy.arguments(text, op, item)
            self.assertFalse(policy.allowed(text, label), text)
        self.assertEqual(policy.scope("我钱包里还有多少金币？"), "balance")
        self.assertIsNone(policy.scope("怎么把钱给店主？"))

    def test_question_cannot_mutate(self):
        g = Adventure.__new__(Adventure)
        suggest = Mock(return_value={"op": "pay"})
        g.adviser = SimpleNamespace(suggest=suggest, extended=True)
        result, _ = g.recognize("我兜里剩下多少钱呀？", Clock())
        self.assertEqual(actions.normalize(result), {"op": "unknown"})
        suggest.assert_called_once()
        suggest.reset_mock()
        g.recognize("别向神祈祷", Clock())
        suggest.assert_not_called()

    def test_wrong_argument_counts_and_declines(self):
        rows = [
            dict(label=dict(op="talk", direction="w"), predicted=dict(op="talk", direction="sw")),
            dict(label=dict(op="retrieve", target="苹果"), predicted=dict(op="unknown")),
            dict(label=dict(op="unknown"), predicted=dict(op="unknown")),
        ]
        score = stats(rows)
        self.assertEqual(score["wrong"], 1)
        self.assertEqual(score["stop"], [1, 1])
        self.assertEqual(score["commands"], [0, 2])
        self.assertEqual(score["op"], [1, 2])
        self.assertEqual(score["items"], [0, 1])


@unittest.skipUnless(os.environ.get("NH_REAL") == "1", "requires local NetHack")
class LiveTests(unittest.TestCase):
    def test_model_gate_preserves_both_stages(self):
        with isolated_game("archeologist") as g:
            label = dict(op="drop_some", target="口粮", count=1)
            g.adviser = SimpleNamespace(
                model="test", status=lambda: "就绪", extended=True, suggest=lambda text: label
            )
            before = summary(g)
            text = "这次就这么处理"
            plan = g.preview(text)
            self.assertEqual(plan["prediction"], label)
            g.act(text, typed=True, preview_id=plan["preview_id"])
            self.assertEqual(g.pending["type"], "clause")
            self.assertFalse(g.steps)
            g.act("确认")
            self.assertEqual(g.pending["type"], "confirm")
            self.assertNotIn(KEYS["drop_some"], [s["key"] for s in g.steps])
            g.act("取消")
            self.assertEqual(summary(g), before)

    def test_all_new_suggestions_can_cancel_before_game_input(self):
        from experiments.round5.phrases import generate

        example = {r["label"]["op"]: r["label"] for r in generate()}
        with isolated_game("archeologist") as g:
            before = summary(g)
            for op in data.EXTRA:
                with self.subTest(op=op):
                    g.adviser = SimpleNamespace(
                        model="test", status=lambda: "就绪", extended=True, suggest=lambda text: example[op]
                    )
                    g.act("这次就这么处理", typed=True)
                    self.assertEqual(g.pending["type"], "clause")
                    self.assertFalse(g.steps)
                    g.act("取消")
                    self.assertIsNone(g.pending)
                    self.assertFalse(g.steps)
                    self.assertEqual(summary(g), before)
