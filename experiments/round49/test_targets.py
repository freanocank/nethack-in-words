"""The transfer may only request an exact, confirmed landing."""

import os
import unittest
from unittest.mock import patch

from experiments.round48.head import guarded
from experiments.round49.evaluate import point, room, slots, trial


def session(model=slots):
    t = room()
    t.game.spoken_targets = True
    t.game.approach_filter = model
    return t


class Targets(unittest.TestCase):
    def test_ambiguous_landing_and_source(self):
        for s in (
            "请带我到下楼梯旁边",
            "想从上楼梯走开",
            "从金币到下楼梯",
            "想挪到左侧金币的右边",
            "去金币上面一格",
            "先到下楼梯再下去",
            "先走到金币那里，最多三十步",
            "挪到下楼梯，别停",
            "带我走到上楼梯，最多一步，至多三步",
        ):
            t = session()
            t.say(s)
            self.assertFalse(t.keys or t.game.pending, s)

    def test_model_cannot_guess_traversal(self):
        for op in ("ascend", "descend"):
            t = session()
            with patch.object(t.game, "_fallback", return_value=(dict(op=op), "模型")):
                t.say("我站在上楼梯")
            self.assertFalse(t.keys or t.game.pending)
        t = session()
        t.say("走上楼梯")
        self.assertEqual(t.game.pending["intent"]["op"], "ascend")

    def test_preview_and_collect_preserved(self):
        t = session()
        g = t.game
        t.say("到下楼梯怎么走")
        self.assertEqual(g.intent["op"], "path")
        self.assertFalse(g.pending or t.keys)
        t.say("去捡右边的两枚金币")
        self.assertEqual(g.pending["intent"]["collect_count"], 2)
        self.assertEqual(g.walk_plan.goal, point("R"))
        self.assertFalse(t.keys)

    def test_selection_not_collection(self):
        t = session()
        g = t.game
        t.say("挪到金币那儿就行，别捡")
        self.assertEqual(g.pending["type"], "gold_choice")
        t.say("正左方")
        self.assertEqual(g.pending["type"], "route_walk")
        self.assertEqual(g.walk_plan.goal, point("L"))
        self.assertNotIn("collect_count", g.pending["intent"])
        t.say("取消")
        t.say("确定")
        self.assertFalse(g.pending or t.keys)

    def test_edit_and_cancel(self):
        t = session()
        g = t.game
        s = "我想移动到上楼梯那个位置"
        ticket = g.preview(s)
        self.assertEqual(ticket["walk_stairs"], "上")
        t.say(s, preview_id=ticket["preview_id"])
        t.say("只走两步")
        self.assertEqual(g.pending["length"], 2)
        self.assertEqual(g.walk_plan.goal, point("U"))
        t.say("取消")
        self.assertFalse(t.keys or g.walk_plan or g.pending)

    @unittest.skipUnless(os.getenv("NH_APPROACH") == "1", "local weights")
    def test_model_with_tile_changes(self):
        for target, text in [
            ("U:20", "移动到上楼梯那个位置，别上楼"),
            ("D:20", "带我走到下楼梯那里，先不下楼"),
            ("R:20", "我想直接站到右侧金币那一格"),
        ]:
            for scene in ("clear", "stop", "mismatch"):
                r = trial(target, text, scene, "current", None, guarded())
                self.assertTrue(r["ok"] and r["calls"], r)
