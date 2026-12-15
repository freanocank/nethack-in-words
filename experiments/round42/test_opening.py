"""Opening task invariants independent of the random starting map."""

import unittest
from unittest.mock import Mock

import intents
import inventory
import queries
from adventure import Adventure
from study import Clock


class PackCounts(unittest.TestCase):
    def test_read_only_with_reserves_and_model_enabled(self):
        g = Adventure.__new__(Adventure)
        g.pack_counts = g.dialogue_mode = g.reserves = g.portions = True
        g.adviser = Mock()
        for text, noun in (
            ("我身上带了几份口粮？", "口粮"),
            ("数一下我现在背包里有多少口粮", "口粮"),
            ("清点一下背包里剩下多少份干粮", "干粮"),
            ("我的行囊里的试金石剩几块", "试金石"),
            ("包里还有几瓶蓝色药水", "蓝色药水"),
            ("我随身带着多少张卷轴", "卷轴"),
        ):
            for parser in (g.understand, g.recognize):
                plan, _ = parser(text, Clock())
                self.assertEqual(
                    plan, dict(op="inspect", target=noun, pack_count=True), text
                )
        self.assertFalse(g.adviser.mock_calls)

    def test_scope_and_qualifiers(self):
        for text in (
            "麻袋里还剩几份口粮",
            "脚下有多少份口粮",
            "我还有多少金币",
            "背包里有几份口粮就吃几份",
            "口粮还剩多少？",
            "我有几份口粮？",
            "我身上还剩几份口粮，放下一份",
            "背包里的药水有几瓶没鉴定的",
            "包里有几瓶蓝色药水和红色药水",
            "包里还剩几份口粮就好了",
            "身上有多少份口粮\n吃一个",
            "包里有几个苹果汁",
        ):
            self.assertIsNone(queries.pack_count(text), text)

    def test_sum_only_matching_visible_stacks(self):
        items = inventory.parse_inventory(
            "Comestibles\n a - 2 uncursed food rations\n b - a blessed food ration\n c - 3 apples"
        )
        reply = queries.describe(items, "口粮")
        self.assertIn("3 件匹配物品", reply)
        self.assertNotIn("苹果", reply)
        self.assertIn("没找到", queries.describe(items, "试金石"))

    def test_specific_actions_and_cancellations(self):
        self.assertEqual(intents.parse("原地搜寻两次"), dict(op="search", count=2))
        self.assertEqual(
            intents.parse("将两份口粮搁到脚下"),
            dict(op="drop_some", count=2, target="口粮"),
        )
        self.assertEqual(
            intents.parse("摘下我头上戴着的软呢帽"), dict(op="takeoff", target="软呢帽")
        )
        for text in (
            "原地仔细找找两遍有用吗",
            "原地搜寻半次",
            "先别原地搜寻两次",
            "原地搜寻两次？",
            "把口粮搁地上",
            "把半份口粮搁地上",
            "把一份口粮搁在地上，算了",
            "我之前说重新戴上软呢帽",
            "重新戴上那顶软呢帽吗？",
        ):
            self.assertIn(
                intents.parse(text)["op"], ("unknown", "info", "unsafe"), text
            )
