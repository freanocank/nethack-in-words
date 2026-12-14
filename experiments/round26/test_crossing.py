"""Ensure a question can only show a tip, a route or a refusal."""

import unittest

import key_help
import route_words
from experiments.round23.evaluate import Trial


class KeyboardRoutes(unittest.TestCase):
    def setUp(self):
        self.t = Trial(tiles={(9, 4): ("$", "gold"), (9, 2): ("<", "up")})
        self.g = self.t.game
        self.g.key_help = True

    def tearDown(self):
        self.assertEqual(self.t.keys, [])
        self.assertEqual(self.g.steps, [])

    def test_route_preview_and_single_key_are_distinct(self):
        text = "去拿金币的话，方向键依次按什么"
        p = self.g.preview(text)
        self.assertEqual(p["prediction"], dict(op="path", target="gold"))
        self.assertIsNone(self.g.path_info)
        reply = self.t.say(text, preview_id=p["preview_id"])
        self.assertIn("右（l） 2 步", reply)
        self.assertEqual(self.g.path_info["points"], [[8, 4], [9, 4]])
        self.assertIsNone(self.g.pending)
        self.assertIsNone(self.g.key_tip)
        self.t.say("已经站到楼梯上面了，往上一层按哪个键")
        self.assertEqual(self.g.key_tip["keys"], ["<"])
        self.assertIsNone(self.g.walk_plan)
        self.assertIsNone(self.g.path_info)

    def test_no_route_if_unavailable(self):
        self.g.routes = False
        self.t.say("回到上楼梯那格，方向键得怎么按？")
        self.assertIsNone(self.g.path_info)
        self.assertIsNone(self.g.key_tip)
        self.g.routes = True
        self.g.broad_routes = False
        self.t.say("去金币那儿怎么按方向键")
        self.assertIsNone(self.g.path_info)
        self.assertIsNone(self.g.key_tip)

    def test_one_use_focus_and_no_pending_interruption(self):
        self.g.map_focus = route_words.stamp(self.g.frame), (8, 5)
        text = "就上一个我选的位置，走过去都要按哪些键？"
        self.assertIn("右下（n）", self.t.say(text))
        self.assertEqual(self.t.say(text), route_words.LOST)
        self.assertIsNone(self.g.path_info)
        question = self.g.pending = dict(type="confirm", intent={"op": "save"})
        self.assertEqual(self.t.say(text), key_help.BUSY)
        self.assertIs(self.g.pending, question)

    def test_missing_multiple_and_declined(self):
        for text in (
            "去 % 那格要按哪些方向键？",
            "去金币和上楼梯怎么按方向键",
            "不想看去金币的方向键提示",
            "去金币那格按哪些键，然后捡起来",
        ):
            self.t.say(text)
            self.assertIsNone(self.g.key_tip, text)
            self.assertIsNone(self.g.path_info, text)
            self.assertIsNone(self.g.pending, text)
        t = Trial(tiles={(9, 4): ("$", "gold"), (8, 5): ("$", "gold")})
        t.game.key_help = True
        self.assertIn("有 2 处", t.say("去金币那儿怎么按方向键"))
        self.assertIsNone(t.game.path_info)
        self.assertEqual(t.keys, [])

    def test_plain_route_no_key_labels(self):
        self.assertNotIn("（l）", self.t.say("到金币怎么走"))
        self.g.key_help = False
        self.assertNotIn("（l）", self.t.say("到金币方向键怎么按"))
        self.assertIsNotNone(self.g.path_info)

    def test_key_labels_for_all_directions(self):
        points = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]
        for end, key in zip(points, "kulnjbhy", strict=True):
            self.assertIn(
                f"（{key}）", route_words.directions((0, 0), [end], show_keys=True)
            )
