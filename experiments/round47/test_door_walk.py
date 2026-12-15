"""Door attribution, stale approvals and turn boundaries."""

import unittest
from unittest.mock import patch

import doors
import route_words
from experiments.round47.evaluate import ORIGIN, point, room, screen, trial
from farlook import Glance


class DoorWalk(unittest.TestCase):
    def test_edit_keeps_preview_and_cancel_expires(self):
        t = room("LR")
        g = t.game
        text = "去左手边那扇门旁"
        ticket = g.preview(text)
        self.assertTrue(ticket["walk_door"])
        self.assertFalse(g.pending or g.steps)
        t.say(text, preview_id=ticket["preview_id"])
        with patch("route_preview.plan", side_effect=AssertionError("replan")):
            t.say("改成两步")
            self.assertEqual(g.pending["length"], 2)
            self.assertEqual(g.walk_plan.goal, point("L", 4))
            t.say("取消")
            t.say("确定")
        self.assertFalse(t.keys or g.pending or g.walk_plan)

    def test_reference_requires_current_inspection(self):
        t = room("LR")
        g = t.game
        text = "走到这扇门旁"
        t.say("走到门边")
        self.assertEqual(len(g.locate_info["cells"]), 2)
        t.say(text)
        self.assertFalse(g.pending)
        for at, detail in [
            ((), "closed door"),
            (route_words.stamp(g.frame), "a spellbook"),
        ]:
            g.door_focus = doors.Viewed(at, point("R", 4), detail)
            t.say(text)
            self.assertFalse(g.pending)
        g.door_focus = doors.Viewed(
            route_words.stamp(g.frame), point("R", 4), "closed door"
        )
        t.say(text)
        self.assertEqual(g.walk_plan.goal, point("R", 4))
        g.tty.read = lambda: room("L").game.frame
        t.say("确定")
        self.assertFalse(g.pending or t.keys)

    def test_already_there(self):
        t = room("-")
        g = t.game
        g.frame = g.map_frame = screen(ORIGIN, tiles={point("L", 1): "+"}, pets=[])
        self.assertIn("已经在", t.say("去门口"))
        self.assertFalse(g.pending or t.keys or doors.action(g))

    def test_book_and_failed_inspection(self):
        for view in [Glance(True, "+", "a spellbook"), Glance(False)]:
            t = room("R")
            t.say("请到门口")
            with patch("farlook.inspect_cell", return_value=view):
                self.assertIn("未能核实", t.say("确定"))
            self.assertFalse(t.keys or t.game.pending or doors.action(t.game))

    def test_stop_or_reinspect_at_destination(self):
        for scene in ("clear", "stop", "book"):
            with self.subTest(scene=scene):
                row = trial(("LR", "R:20", "去右边门口，有怪就停"), None, True, scene)
                self.assertTrue(row["ok"], row)
