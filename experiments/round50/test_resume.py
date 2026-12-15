import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import route_words
import walk_resume
from adventure import Adventure
from experiments.round50.evaluate import Room, screen


class Replan(unittest.TestCase):
    def room(self, scene="message"):
        room = Room("$", scene)
        glance = patch("farlook.inspect_cell", room.inspect)
        glance.start()
        self.addCleanup(glance.stop)
        return room

    def test_launcher_flags(self):
        with TemporaryDirectory() as home, patch.object(Adventure, "start"):
            for steps, watch in ((True, True), (False, True), (True, False)):
                g = Adventure(
                    home=home,
                    ai=False,
                    route_steps=steps,
                    watch_turns=watch,
                    resume_walk=True,
                )
                self.assertEqual(g.resume_walk, steps and watch)

    def test_map_button(self):
        r = self.room()
        r.g.map_focus = (route_words.stamp(r.g.frame), r.goal)
        r.t.say("到刚才那格怎么走")
        self.assertEqual(r.g.intent, {"op": "path", "target": "last"})
        self.assertFalse(r.g.pending or r.keys)

    def test_pickup_expires(self):
        r = self.room()
        self.assertIn("拾取已取消", r.interrupt("去捡两枚金币"))
        r.t.say("继续去刚才那儿")
        self.assertNotIn("collect_count", r.g.pending["intent"])
        r.t.say("确定")
        self.assertEqual(r.keys, ["l", "ml"])
        self.assertFalse(r.g.stopped_walk or r.g.pending)

    def test_preview_then_cancel(self):
        r = self.room("pet")
        r.interrupt()
        phrase = "继续去刚才那儿"
        preview = r.g.preview(phrase)
        self.assertEqual(preview["walk_limit"], 2)
        self.assertTrue(walk_resume.active(r.g))
        r.g.act(phrase, typed=True, preview_id=preview["preview_id"])
        self.assertEqual(r.g.pending["plan"].goal, r.goal)
        self.assertNotIn((12, 9), r.g.pending["plan"].points)
        for phrase in ("取消", "确定", "继续去刚才那儿"):
            r.t.say(phrase)
            self.assertFalse(r.g.pending or r.keys or r.looks)

    def test_detour_cannot_raise_cap(self):
        r = self.room("pet")
        r.interrupt()
        r.t.say("继续去刚才那儿")
        self.assertGreater(len(r.g.pending["plan"].points), 2)
        r.t.say("改成三步")
        self.assertFalse(r.g.pending or r.keys or r.looks)

    def test_segments_each_require_approval(self):
        r = self.room("limit")
        r.interrupt()
        for n in range(2):
            r.t.say("继续去刚才那儿")
            self.assertEqual(r.g.pending["length"], 1)
            self.assertEqual(len(r.keys), n)
            r.t.say("确定")
        self.assertEqual(r.keys, ["l", "ml"])
        self.assertIsNone(r.g.stopped_walk)

    def test_lost_or_unsafe(self):
        for scene in ("lost", "danger", "message"):
            with self.subTest(scene=scene):
                r = self.room(scene)
                r.interrupt()
                if scene == "message":
                    r.g.frame = screen((11, 9), turn=3, tiles=r.t.tiles, pets=[])
                self.assertIsNone(walk_resume.active(r.g))
                r.t.say("继续去刚才那儿")
                self.assertFalse(r.g.pending or r.keys or r.looks)
