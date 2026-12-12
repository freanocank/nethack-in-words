"""The companion never sends a path to the game."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import actions
import route_words
from adventure import Adventure
from study import Clock
from test_surroundings import scene


class Queries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tiles = {(8, 4): ".", (9, 4): ".", (10, 4): "$", (7, 5): "+"}
        self.frame = scene(self.tiles)
        with patch("adventure.Tty") as factory, patch.object(Adventure, "refresh"):
            tty = factory.return_value
            tty.home = Path(temp.name)
            tty.start.return_value = tty.read.return_value = self.frame
            tty.has_save.return_value = tty.connected.return_value = False
            self.game = Adventure(home=tty.home, ai=False, routes=True)
            self.game.press = Mock(
                side_effect=AssertionError("unexpected game command")
            )

    def say(self, text, **kw):
        return self.game.act(text, typed=True, **kw)["events"][-1]

    def test_protocol(self):
        self.assertTrue(self.game.state()["routes"])
        for dest in route_words.TARGETS:
            label = {"op": "path", "target": dest}
            self.assertEqual(actions.validate(label), label)
        for dest in ("pet", "trap", ">", "3,5", "", None, True, ["gold"]):
            with self.assertRaises(ValueError):
                actions.validate(dict(op="path", target=dest))
        with self.assertRaises(ValueError):
            actions.validate(dict(op="path", target="gold", count=2))

    def test_one_step_reference_and_cached_preview(self):
        g = self.game
        self.say("标出金币")
        self.assertEqual(route_words.last(g), (10, 4))
        self.assertEqual(g.recognize("到那里怎么走", Clock())[0]["op"], "unsafe")
        prepared = g.preview("到那里怎么走")
        self.assertEqual(prepared["prediction"], dict(op="path", target="last"))
        event = self.say("到那里怎么走", preview_id=prepared["preview_id"])
        self.assertEqual(
            event["path"],
            dict(goal=[10, 4], points=[[8, 4], [9, 4], [10, 4]], adjacent=False),
        )
        self.assertIn("右 3 步", event["reply"])
        self.assertFalse(event["reviewable"])
        self.assertIsNone(g.map_focus)
        self.assertNotIn("path", self.say("到那里怎么走"))
        self.assertFalse(g.pending)
        g.press.assert_not_called()

    def test_ambiguous_missing_blocked_already_there(self):
        event = self.say("到门怎么走")
        self.assertEqual(event["path"], dict(goal=[7, 5], points=[], adjacent=True))
        self.assertNotIn("path", self.say("到上楼梯怎么走"))
        self.frame = self.game.frame = self.game.tty.read.return_value = scene(
            {**self.tiles, (9, 4): "^"}
        )
        self.assertIn("找不到", self.say("到金币怎么走")["reply"])
        self.game.frame = self.game.tty.read.return_value = scene(
            {**self.tiles, (10, 5): "$"}
        )
        event = self.say("到金币怎么走")
        self.assertNotIn("path", event)
        self.assertEqual(len(event["locate"]["cells"]), 2)
        self.assertIsNone(self.game.map_focus)

    def test_review_only_and_unrelated_event_drop_references(self):
        self.say("金币在哪")
        p = self.game.preview("到那里怎么走")
        e = self.say("到那里怎么走", preview_id=p["preview_id"], review_only=True)
        self.assertNotIn("path", e)
        self.assertIsNone(self.game.map_focus)
        self.say("金币在哪")
        self.say("查看状态")
        self.assertNotIn("path", self.say("到那里怎么走"))

    def test_changed_pet_highlight_without_changed_text(self):
        self.say("金币在哪")
        p = self.game.preview("到那里怎么走")
        other = scene(self.tiles, pets=[[8, 4]])
        self.assertEqual(self.frame.fingerprint, other.fingerprint)
        self.game.tty.read.return_value = other
        e = self.say("到那里怎么走", preview_id=p["preview_id"])
        self.assertNotIn("path", e)
        self.assertIsNone(self.game.map_focus)
        self.assertIn("改变", e["reply"])

    def test_never_let_the_model_select_a_target(self):
        self.game.adviser = SimpleNamespace(routes=True, path=Mock(return_value=True))
        check = self.game.adviser.path
        for text in (
            "自动走到下楼梯，给我路线",
            "画条路到宠物",
            "到金币和药水那儿怎么走",
            "去金币旁边的箱子怎么走",
            "到刚才那格怎么走",
        ):
            self.assertEqual(
                self.game.understand(text, Clock())[0]["op"], "unsafe", text
            )
        self.assertEqual(
            self.game.understand("到金币怎么走", Clock())[0]["target"], "gold"
        )
        check.assert_not_called()
        self.game.check_routes = True
        text = "请帮我在地图上画条去金币的路线"
        self.assertEqual(self.game.understand(text, Clock())[0]["target"], "gold")
        check.assert_called_once_with(text)
        check.side_effect = TimeoutError
        self.assertIn("error", self.game.understand(text, Clock())[0])
        self.game.press.assert_not_called()

    def test_location_queries_and_unclear_destinations(self):
        self.assertEqual(self.say("所有画成加号的格子给我标一下")["op"], "locate")
        for text in (
            "从出生点去照着金币走这条路",
            "到金币的路上有怪物吗",
            "帮我画条去喷泉的路线，再告诉我怎么喝水",
            "从刚才点的那格到金币怎么走",
            "请给我画一条到金币旁边那只猫的路",
            "按这条路线往前走",
            "到上楼梯和喷泉怎么走",
        ):
            self.assertNotIn("path", self.say(text), text)
        self.game.press.assert_not_called()

    def test_directions(self):
        self.assertEqual(
            route_words.directions((0, 1), [(1, 1), (2, 1), (3, 2), (3, 3)]),
            "右 2 步 → 右下 1 步 → 下 1 步",
        )
        self.assertTrue(
            route_words.directions((0, 1), [(i % 2, 1) for i in range(1, 9)]).endswith(
                "…"
            )
        )
