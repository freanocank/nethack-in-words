"""Regression cases for Chinese-only play and confirmation boundaries."""

import os
import unittest
from unittest.mock import Mock

import actions
import intents
import inventory
import queries
from adventure import Adventure
from study import Clock
from test_inventory import MIXED
from test_real import finish_messages, isolated_game


class PhraseTests(unittest.TestCase):
    def test_read_only(self):
        items = inventory.parse_inventory(MIXED)
        text = "我只是想看看这瓶药，别喝"
        self.assertEqual(intents.parse(text), {"op": "inspect", "target": "药"})
        summary = queries.describe(items, "治疗药水")
        self.assertIn("L ·", summary)
        self.assertNotIn("m ·", summary)
        self.assertIn("没找到", queries.describe(items, "消失药水"))
        self.assertIn("D ·", queries.describe(items, "左手的戒指"))
        self.assertNotIn("d ·", queries.describe(items, "左手的戒指"))
        for sentence in ("我欠店主多少钱？", "看看账单，别付款", "查账", "我有多少金币"):
            self.assertEqual(intents.parse(sentence), {"op": "balance"})
        self.assertNotIn("欠款", queries.balance("Your wallet is empty."))
        self.assertIn("本店没有余额或欠款", queries.balance("You have no credit or debt in here."))
        report = queries.balance(
            "Your wallet contains 10 zorkmids.  You have no credit in here.  You owe Izchak 9 zorkmids."
        )
        self.assertIn("10 枚金币", report)
        self.assertIn("欠 Izchak 9 枚金币", report)

    def test_question_cannot_become_action(self):
        agent = Adventure.__new__(Adventure)
        agent.adviser = Mock()
        agent.adviser.suggest.return_value = {"op": "drink", "target": "水"}
        query = "我还剩多少血啊？"
        result, source = agent.recognize(query, Clock())
        self.assertEqual(source, "模型")
        self.assertEqual(actions.normalize(result), {"op": "unknown"})
        agent.adviser.suggest.return_value = {"op": "status"}
        self.assertEqual(agent.recognize(query, Clock())[0], {"op": "status"})

    def test_one_request(self):
        for text in ["我已经站在楼梯上了，去下一层", "脚下是下行楼梯，下去"]:
            self.assertEqual(intents.parse(text), {"op": "descend"})
        for text in [
            "假如我站在楼梯上，去下一层",
            "先站在楼梯上，再去下一层",
            "脚下是上行楼梯，下去",
            "别打开我脚下那个箱子的菜单",
            "等我点头才下楼",
            "别看脚下，开门",
            "从麻袋里拿出它",
            "把之前的塞进麻袋",
            "不喝水，吃口粮",
            "她问我欠店主多少钱？",
        ]:
            self.assertEqual(actions.normalize(intents.parse(text)), {"op": "unknown"}, text)

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs game")
    def test_only_queries_and_confirm(self):
        with isolated_game() as g:
            start = g.frame.stats.copy()
            g.act("看看背包里的口粮")
            self.assertIn("口粮", g.events[-1]["reply"])
            self.assertEqual([s["key"] for s in g.steps], ["i", "\x1b"])
            g.act("我欠店主多少钱？")
            self.assertEqual([s["key"] for s in g.steps], ["$"])
            self.assertIn("钱包", g.events[-1]["reply"])
            self.assertEqual(g.frame.stats, start)
            g.act("看脚下")
            finish_messages(g)
            self.assertEqual(g.steps[0]["key"], ":")
            before = g.frame.snapshot()
            g.act("看脚下")
            self.assertEqual(g.frame.snapshot(), before)
            self.assertEqual(g.steps, [])
            g.act("查看背包")
            g.act("看脚下")
            self.assertEqual(g.steps[0]["key"], ":")
            finish_messages(g)
            self.assertEqual(g.act("吃口粮")["pending"], "confirm")
            for text in ("向南走", "继续", "确定吗？", "", "先别吃"):
                self.assertEqual(g.act(text)["pending"], "confirm")
                self.assertFalse(g.steps)
            self.assertIsNone(g.act("取消")["pending"])
            self.assertEqual(g.frame.stats, start)
