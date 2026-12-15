import unittest
from unittest.mock import patch

import route_preview
import walk_resume
from experiments.round52.evaluate import AGAIN, Lanes, screen

BACK = "允许走回头路，继续去刚才那儿"


class Crossing(Lanes):
    def send(self, before, key):
        f = super().send(before, key)
        if before.stats["turn"] == 3 and key == "k":
            self.t.tiles[12, 10] = "."
            self.t.tiles[12, 9] = "d"
            self.pets = [[12, 9]]
            return screen((f.x, f.y), turn=4, tiles=self.t.tiles, pets=self.pets)
        return f


class Trail(unittest.TestCase):
    def room(self, wide=False, enabled=True):
        r = Crossing("$", wide, enabled)
        glance = patch("farlook.inspect_cell", r.inspect)
        glance.start()
        self.addCleanup(glance.stop)
        return r

    def test_previous_two_cell_loop(self):
        r = self.room(enabled=False)
        r.cross()
        for _ in range(2):
            r.t.say(AGAIN)
            r.t.say("确定")
        self.assertEqual(r.keys, ["k", "j"])
        self.assertEqual((r.g.frame.x, r.g.frame.y), (11, 10))

    def test_consent_is_per_segment(self):
        r = self.room()
        r.cross()
        self.assertIn("折返", r.t.say(AGAIN))
        self.assertIsNone(r.g.pending)
        self.assertFalse(r.keys or r.looks)
        r.t.say(BACK)
        self.assertEqual(r.g.pending["length"], 1)
        self.assertIn("允许折返", r.g.pending["summary"])
        r.t.say("确定")
        self.assertEqual(r.keys, ["k"])
        self.assertTrue(walk_resume.active(r.g).only_back)
        r.t.say(AGAIN)
        self.assertFalse(r.g.pending)
        self.assertEqual(r.keys, ["k"])

    def test_wait_then_continue(self):
        r = self.room()
        r.cross()
        r.t.say("等宠物一回合，再重算路线")
        r.t.say("确定")
        self.assertEqual(r.g.pending["trail"], ((10, 9), (11, 9)))
        self.assertEqual(r.keys, ["."])
        r.t.say("确定")
        self.assertEqual(r.g.stopped_walk.trail, ((10, 9), (11, 9), (11, 10)))
        r.t.say(AGAIN)
        r.t.say("确定")
        self.assertEqual((r.g.frame.x, r.g.frame.y), r.goal)
        self.assertTrue(r.keys[-1].startswith("m"))
        self.assertFalse(r.g.stopped_walk or r.g.pending)

    def test_follow_alternative_until_arrival(self):
        r = self.room(wide=True)
        r.cross()
        positions = {(10, 9), (11, 9), (11, 10)}
        for _ in range(5):
            r.t.say(AGAIN)
            self.assertEqual(r.g.pending["length"], 1)
            self.assertTrue(positions.isdisjoint(r.g.pending["plan"].points))
            r.t.say("确定")
            pos = r.g.frame.x, r.g.frame.y
            self.assertNotIn(pos, positions)
            positions.add(pos)
        self.assertEqual(pos, r.goal)
        self.assertEqual(r.keys, ["j", "l", "l", "k", "mk"])
        self.assertFalse(r.g.stopped_walk or r.g.pending)

    def test_cancel_and_edit(self):
        r = self.room(wide=True)
        r.interrupt()
        r.t.say(AGAIN)
        r.t.say("改成一步")
        self.assertEqual(r.g.pending["trail"], ((10, 9),))
        r.t.say("确定")
        self.assertEqual(r.g.stopped_walk.trail, ((10, 9), (11, 9)))
        r.t.say(BACK)
        r.t.say("取消")
        r.t.say("确定")
        self.assertFalse(r.g.stopped_walk or r.g.pending)
        self.assertEqual(r.keys, ["j"])

    def test_departed_cells_are_still_floor_at_diagonal(self):
        r = self.room(wide=True)
        f = r.g.frame
        self.assertEqual(
            route_preview.plan(
                f, 11, 10, guarded=True, avoid=((11, 9), (10, 10))
            ).points,
            [(11, 10)],
        )
        self.assertFalse(
            route_preview.plan(f, 11, 10, guarded=True, avoid=((11, 10),)).points
        )
