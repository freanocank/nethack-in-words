"""Map location requests are read-only, even for ambiguous symbols."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import actions
import locate
from adventure import Adventure
from study import Clock
from test_surroundings import scene


class MapLocation(unittest.TestCase):
    def game(self, tiles=None, pets=()):
        g = Adventure.__new__(Adventure)
        g.adviser = g.pending = None
        g.glances = g.locates = True
        g.native_menu = False
        g.frame = scene(tiles or {}, pets=list(pets))
        g.press = Mock(side_effect=AssertionError)
        return g

    def test_action_protocol(self):
        for target in locate.TARGETS:
            label = dict(op="locate", target=target)
            self.assertEqual(actions.validate(label), label)
        for target in ("", None, "nearest", "+", "1,1", 1, ["gold"]):
            self.assertEqual(
                actions.normalize(dict(op="locate", target=target)), {"op": "unknown"}
            )
        with self.assertRaises(ValueError):
            actions.validate(dict(op="locate", target="gold", direction="s"))

    def test_display_exact_offsets_without_inferring_a_route(self):
        g = self.game(
            {(1, 5): "+", (8, 2): "+", (9, 8): "+", (8, 4): "+", (79, 4): "+"}
        )
        original = g.frame.fingerprint
        reply = g.execute(dict(op="locate", target="plus"))
        self.assertEqual(
            g.locate_info, {"target": "plus", "cells": [[8, 4], [8, 2], [9, 8], [1, 5]]}
        )
        self.assertIn("法术书", reply)
        self.assertIn("右1格上2格", reply)
        self.assertIn("4 处", reply)
        self.assertNotIn("走", reply)
        self.assertNotIn("左6格", reply)
        self.assertEqual(g.frame.fingerprint, original)
        g.press.assert_not_called()

    def test_no_top_line_status_player_ghost_pet_or_byte_79(self):
        g = self.game(
            {(0, 1): "{", (78, 21): "^", (79, 3): "$", (6, 4): "f", (8, 3): "f"},
            [[6, 4], [7, 4], [4, 9], [80, 6]],
        )
        self.assertEqual(locate.cells(g.frame, "pet"), [[6, 4]])
        self.assertEqual(locate.cells(g.frame, "fountain"), [[0, 1]])
        self.assertEqual(locate.cells(g.frame, "trap"), [[78, 21]])
        for kind in ("gold", "up", "down", "plus", "food", "potion"):
            self.assertIn("没有显示", g.execute(dict(op="locate", target=kind)))
            self.assertEqual(g.locate_info, dict(target=kind, cells=[]))
        g.press.assert_not_called()

    def test_never_send_gameplay_keys_when_disabled_or_not_playing(self):
        g = self.game({(8, 4): "$"})
        g.locates = False
        self.assertIn("未开启", g.execute(dict(op="locate", target="gold")))
        g.locates = True
        g.pending = {"type": "confirm"}
        self.assertEqual(g.execute(dict(op="locate", target="gold")), locate.HINT)
        g.pending = None
        g.frame.mode = "menu"
        self.assertEqual(g.execute(dict(op="locate", target="gold")), locate.HINT)
        self.assertIsNone(g.locate_info)
        g.press.assert_not_called()

    def test_respect_other_actions_and_stair_intent(self):
        for query in (
            "下楼",
            "看看宠物",
            "标记一下背包里的药水",
            "查看金币数量",
            "看看上面",
            "找找暗门，连搜四遍",
            "花五轮找陷阱",
            "左边还是右边的门呢",
            "看一下以 @ 为起点往左一格、往上一格的那个位置，别移动角色。",
            "看看脚下的食物",
            "看看地图上这个加号是什么",
            "楼梯找到了，咱们下楼吧",
        ):
            self.assertIsNone(locate.parse(query), query)
        for query in (
            "不要标出金币",
            "他说上楼梯在哪",
            "如果找到了喷泉，再标出来",
            "地图上哪里有金币和药水",
            "定位下楼梯然后往左走",
            "一般在哪几层比较容易碰到传送门",
            "朋友问我宠物在哪",
        ):
            self.assertNotEqual((locate.parse(query) or {}).get("op"), "locate", query)

    def test_where_questions_never_offer_a_stair_action(self):
        g = self.game()
        g.adviser = SimpleNamespace(suggest=Mock(side_effect=AssertionError))
        for text, target in (
            ("往上爬的楼梯在哪块儿", "up"),
            ("向上那道楼梯的坐标麻烦说一下。", "up"),
            ("指一下往下一层的楼梯在哪", "down"),
            ("楼上楼下的两处楼梯分别在哪儿", None),
            ("楼梯在哪", None),
            ("我没要你找地上的金币", None),
        ):
            intent, _ = g.recognize(text, Clock())
            self.assertEqual(intent["op"], "locate" if target else "unsafe")
            self.assertEqual(intent.get("target"), target)
        g.adviser.suggest.assert_not_called()
        g.press.assert_not_called()

    def test_unhandled_object_never_turns_into_a_search(self):
        g = self.game()
        g.adviser = SimpleNamespace(
            locates=True,
            locate=Mock(side_effect=AssertionError),
            suggest=Mock(side_effect=AssertionError),
        )
        for text in (
            "帮我找找离角色最近的那件护甲在哪。",
            "刚才路过一小片水池，在图上什么位置啊？",
        ):
            intent, _ = g.recognize(text, Clock())
            self.assertTrue(intent["unsupported"])
            self.assertEqual(intent["op"], "unsafe")
        g.adviser.locate.assert_not_called()
        g.adviser.suggest.assert_not_called()
        g.press.assert_not_called()

    def test_classifier_cannot_choose_coordinates_or_override_a_clear_target(self):
        g = self.game()
        g.adviser = SimpleNamespace(locates=True, locate=Mock(return_value="food"))
        g.check_locates = True
        for query, target in (
            ("下楼梯在哪", "down"),
            ("标出地上的金币", "gold"),
            ("宠物在哪", "pet"),
            ("地图上有药水吗", "potion"),
        ):
            self.assertEqual(
                g.recognize(query, Clock())[0], dict(op="locate", target=target)
            )
        g.adviser.locate.assert_not_called()
        query = "给我圈一下离我最近的地上金币"
        self.assertEqual(g.recognize(query, Clock())[0], locate.rejected())
        g.adviser.locate.return_value = "7,3"
        self.assertEqual(
            g.recognize("画面上哪儿有能喝的", Clock())[0], locate.rejected()
        )
        g.adviser.locate.side_effect = TimeoutError
        self.assertEqual(g.recognize(query, Clock())[0].get("error"), "TimeoutError")
        g.press.assert_not_called()
