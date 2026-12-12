"""Verify the proposal boundary independently of the classifier and with NetHack."""

import os
import unittest
from unittest.mock import Mock

import actions
import contextual
from adventure import Adventure, Adviser
from experiments.game_check import summary
from study import Clock
from test_real import finish_messages, isolated_game

DROP = "背囊勒得肩膀疼，放下一份口粮"
LOOK = "脚底好像硌着东西，看看脚下"


class ContextTests(unittest.TestCase):
    def test_suggestions(self):
        for sentence, expected in [
            (DROP, dict(op="drop_some", target="口粮", count=1)),
            (LOOK, dict(op="look")),
            ("这边光线不太好, 朝东北挪两格", dict(op="move", direction="ne", count=2)),
            ("路边好像有风，原地搜三遍", dict(op="search", count=3)),
            ("石板下面有回声，低头看看脚下。", dict(op="look")),
            ("银币叮当作响，查看钱包和账单", dict(op="balance")),
            ("手里的东西太多了，把口粮装进麻袋", dict(op="stash", target="口粮")),
        ]:
            parsed = contextual.candidate(sentence)
            self.assertIsNotNone(parsed, sentence)
            self.assertEqual(actions.normalize(parsed), expected, sentence)
            self.assertTrue(sentence.endswith(parsed["clause"]))

    def test_no_candidate(self):
        for text in (
            None,
            "",
            "可以吗",
            "没有地图，",
            "，往西走",
            "我看不太清；看看脚下",
            "别听他的，放下一份口粮",
            "我拿不准，向东走一格",
            "我有些累，先歇会，再走两格",
            "走三步，看看背包",
            "队友刚回复我，看看装备",
            "附近有人喊道，快关上西门",
            "这面墙上刻了两行字，放下一份口粮",
            "有人在石头上写下了留言，往南走一步",
            "仅在晴天，往北走两步",
            "只在门已经开的情况下，进门",
            "在我同意的前提下，打开西边的门",
            "不满足条件，查看钱包",
            "墙上写着这句话，往左走",
            "我想问，能直接扔掉苹果吗？",
            "这条路很长，拿出那个",
            "附近好像有点声音，开门",
            "店里东西太贵了，买个便宜的",
            "这层有下行楼梯，上楼",
            "背包有点沉，丢掉一半口粮",
            "若是没敌人，等三回合",
            "小狗走了，捡起了一个苹果",
            "消息框最后一行，吃一个苹果",
            "我已经反悔，存档",
            "这层一片漆黑，往左走二十一步",
            "背包快炸了，放下口粮然后等待",
            "天花板很低，往左走？",
            "怎么操作，看看背包",
        ):
            self.assertIsNone(contextual.candidate(text), text)

    def test_routing(self):
        slow = Mock(return_value=0.91)
        self.assertFalse(contextual.route(LOOK, lambda _: 0.02, slow)["accepted"])
        self.assertTrue(contextual.route(LOOK, lambda _: 0.98, slow)["accepted"])
        slow.assert_not_called()
        self.assertTrue(contextual.route(LOOK, lambda _: 0.35, slow)["accepted"])
        slow.assert_called_once_with(LOOK)
        self.assertFalse(contextual.route(LOOK, None, lambda _: 0.89)["accepted"])
        self.assertTrue(contextual.route(LOOK, lambda _: 0.81, None)["accepted"])

    def test_no_model_fallback_on_rejection(self):
        g = Adventure.__new__(Adventure)
        g.adviser = Mock(context=True)
        g.review_context = True
        g.adviser.route.side_effect = [{"accepted": False}, RuntimeError()]
        for _ in range(2):
            cmd, source = g.recognize(DROP, Clock())
            self.assertEqual(source, "模型")
            self.assertEqual(actions.normalize(cmd), dict(op="unknown"))
        g.recognize("如果安全，往上走", Clock())
        self.assertEqual(g.adviser.route.call_count, 2)
        g.adviser.suggest.assert_not_called()

    def test_opt_in(self):
        g = Adventure.__new__(Adventure)
        g.adviser = None
        self.assertEqual(actions.normalize(g.recognize(LOOK, Clock())[0]), dict(op="unknown"))
        g.review_context = True
        self.assertEqual(g.recognize(LOOK, Clock())[0]["clause"], "看看脚下")


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs local game")
class ReviewTests(unittest.TestCase):
    def test_edit_only_after_valid_split(self):
        with isolated_game() as g:
            for text in ("只在还有两份口粮的情况下，吃一份口粮", "有人在地上刻了句话，往南走一步"):
                g.act(text, typed=True)
                self.assertNotIn("edit_clause", g.events[-1])
                self.assertFalse(g.pending or g.steps)
            g.act(LOOK, typed=True)
            self.assertEqual(g.events[-1].get("edit_clause"), "看看脚下")
            self.assertFalse(g.pending or g.steps)

    @unittest.skipUnless(os.getenv("NH_QWEN_GATE") == "1", "requires all local checkpoints")
    def test_local_models_before_any_input(self):
        for mode in ("context-mini", "context-qwen", "hybrid"):
            with self.subTest(mode=mode):
                adviser = Adviser(mode)
                try:
                    adviser.loader.result()
                    with isolated_game() as g:
                        g.adviser = adviser
                        before = summary(g)
                        text = "脚下这堆东西叠一块了，看看我站的这格有啥"
                        g.act(text, typed=True)
                        self.assertEqual(g.pending["type"], "clause")
                        self.assertEqual(g.pending["intent"]["op"], "look")
                        self.assertFalse(g.steps)
                        g.act("确定")
                        self.assertEqual(g.steps[0]["key"], ":")
                        self.assertEqual(before, summary(g))
                finally:
                    adviser.pool.shutdown()

    def test_reject_cancel_or_stale(self):
        with isolated_game("archeologist") as g:
            g.review_context = True
            before = summary(g)
            self.assertEqual(g.act(LOOK, typed=True)["pending"], "clause")
            self.assertEqual(g.steps, [])
            for reply in ("走两步", "继续", "好", "确定放下"):
                self.assertEqual(g.act(reply)["pending"], "clause")
                self.assertEqual(g.steps, [])
            g.act("取消")
            self.assertIsNone(g.pending)
            self.assertEqual(g.steps, [])
            g.act(LOOK)
            g.pending["at"] = "old"
            g.act("确定")
            self.assertIsNone(g.pending)
            self.assertEqual(g.steps, [])
            self.assertEqual(summary(g), before)

    def test_checked_drop(self):
        with isolated_game("archeologist") as g:
            g.review_context = True

            def count():
                return next(i["count"] for i in g.items if "food ration" in i["raw"])

            before = summary(g)
            size = count()
            plan = g.preview(DROP)
            g.act(DROP, typed=True, preview_id=plan["preview_id"], review_only=True)
            self.assertFalse(g.steps or g.pending)
            plan = g.preview(DROP)
            g.act(DROP, typed=True, preview_id=plan["preview_id"])
            self.assertEqual(g.pending["type"], "clause")
            self.assertIn("放下一份口粮", g.events[-1]["reply"])
            self.assertEqual(g.steps, [])
            self.assertEqual(summary(g), before)
            g.act("确定")
            self.assertEqual(g.pending["type"], "confirm")
            self.assertNotIn("d", [s["key"] for s in g.steps])
            self.assertEqual(summary(g), before)
            g.act("确定")
            self.assertIn("d", [s["key"] for s in g.steps])
            finish_messages(g)
            self.assertTrue(g.refresh())
            self.assertEqual(count(), size - 1)
            self.assertEqual(g.frame.stats["turn"], before["turn"] + 1)

    def test_model_read_only_suggestion(self):
        with isolated_game() as g:
            g.adviser = Mock(model="test", context=True)
            g.adviser.route.return_value = {"accepted": True, "mini": 0.95}
            before = summary(g)
            g.act(LOOK, typed=True)
            self.assertEqual(g.pending["type"], "clause")
            self.assertFalse(g.steps)
            g.act("确认")
            self.assertEqual(g.steps[0]["key"], ":")
            self.assertIsNone(g.pending)
            self.assertEqual(summary(g), before)
            g.adviser.route.assert_called_once_with(LOOK)
