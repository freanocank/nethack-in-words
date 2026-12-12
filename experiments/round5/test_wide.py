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


class BoundaryTests(unittest.TestCase):
    def test_no_partial_reference_or_truncated_modifier(self):
        import contextual
        import intents

        for noun in ("其余的", "剩余的", "剩下的", "余下的"):
            text = f"留三份在外面，{noun}收进麻袋"
            self.assertIsNone(contextual.candidate(text))
            self.assertEqual(actions.normalize(intents.parse(text)), {"op": "unknown"})
        phrase = "放两瓶淡蓝色药水在地上"
        for item, expected in [("蓝色药水", False), ("淡蓝色药水", True)]:
            label = policy.arguments(phrase, "drop_some", item)
            self.assertEqual(policy.allowed(phrase, label), expected)

    def test_classifiers_and_positions(self):
        import contextual
        import intents

        self.assertEqual(intents.parse("看看那根橡木魔杖的详情"), dict(op="inspect", target="橡木魔杖"))
        self.assertEqual(intents.parse("扔两个苹果在脚下"), dict(op="drop_some", target="苹果", count=2))
        self.assertNotEqual(intents.parse("扔两个苹果在脚下然后离开")["op"], "drop_some")
        self.assertEqual(intents.parse("用手搓搓这盏油灯")["op"], "unknown")
        self.assertIsNone(contextual.candidate("包里带的斗篷，看看属性"))
        self.assertIsNone(policy.scope("这里能看见啥？"))


@unittest.skipUnless(os.getenv("NH_WIDE") == "1", "requires local round-five training")
class TrainedTests(unittest.TestCase):
    def test_same_encoder_pass_and_mislabel_guard(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        import torch
        from safetensors.torch import save_file

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.head import OPS, Head, build, load

        torch.set_num_threads(1)
        encoder = load_model(data.LEGACY, BASE)
        self.assertEqual(len(OPS), 37)
        predict = build(encoder)
        with patch.object(encoder, "encode", wraps=encoder.encode) as calls:
            for i, text in enumerate(("查一下我现在的钱数", "请清点随身物品", "给我擦把脸"), 1):
                predict(text)
                self.assertEqual(calls.call_count, i)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong.safetensors"
            save_file(
                Head(encoder.bottom.config.hidden_size).state_dict(), path, metadata={"ops": "reordered"}
            )
            with self.assertRaises(ValueError):
                load(encoder, path)

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires NetHack")
    def test_real_model_in_a_disposable_game(self):
        from adventure import Adviser

        adviser = Adviser("mini5")
        self.addCleanup(adviser.pool.shutdown)
        adviser.loader.result()
        with isolated_game("archeologist") as g:
            g.review_context = True
            g.adviser = adviser
            before = summary(g)
            g.act("查一下我现在的钱数", typed=True)
            self.assertEqual(g.events[-1]["source"], "模型")
            self.assertEqual(g.pending["type"], "clause")
            self.assertFalse(g.steps)
            g.act("确定")
            self.assertEqual([s["key"] for s in g.steps], [KEYS["balance"]])
            self.assertEqual(summary(g), before)
            g.act("这回合直接祈祷", typed=True)
            self.assertEqual(g.pending["type"], "clause")
            self.assertFalse(g.steps)
            g.act("确定")
            self.assertEqual(g.pending["type"], "confirm")
            self.assertFalse(g.steps)
            g.act("取消")
            self.assertEqual(summary(g), before)
