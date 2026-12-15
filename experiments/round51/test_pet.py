import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import walk_resume
from experiments.round50.replay import walk
from experiments.round51.evaluate import Blocked

WAIT = "等宠物一回合，再重算路线"


class PetWait(unittest.TestCase):
    def room(self, outcome="clear"):
        r = Blocked("$", outcome)
        inspect = patch("farlook.inspect_cell", r.inspect)
        inspect.start()
        self.addCleanup(inspect.stop)
        if outcome == "covered":
            r.t.say("去捡两枚金币")
            r.t.say("确定")
            self.assertEqual(r.keys, ["l", "l"])
            self.assertIsNone(walk_resume.active(r.g))
            self.assertEqual(walk_resume.active(r.g, waiting=True).cap, 1)
            r.keys.clear()
            r.looks.clear()
        else:
            r.interrupt()
        return r

    def test_covered_target_reappears(self):
        r = self.room("covered")
        preview = r.g.preview(WAIT)
        self.assertTrue(preview["pet_wait"])
        r.t.say(WAIT, preview_id=preview["preview_id"])
        self.assertEqual(r.g.pending["type"], "pet_wait")
        self.assertFalse(r.keys or r.looks)
        r.t.say("确定")
        self.assertEqual(r.keys, ["."])
        self.assertEqual(r.g.pending["plan"].goal, r.goal)
        self.assertNotIn("collect_count", r.g.pending["intent"])
        r.t.say("确定")
        self.assertEqual(r.keys, [".", "ml"])
        self.assertFalse(r.g.pending or r.g.stopped_walk)

    def test_cannot_walk_to_covered_target(self):
        r = self.room("covered")
        r.t.say("继续去刚才那儿")
        self.assertFalse(r.keys or r.looks or r.g.pending)

    def test_wait_does_not_repeat(self):
        for outcome in ("stays", "lost", "risk", "message"):
            with self.subTest(outcome=outcome):
                r = self.room("covered")
                r.outcome = outcome
                r.t.say(WAIT)
                r.t.say("确定")
                self.assertFalse(r.g.pending or r.g.stopped_walk)
                r.t.say(WAIT)
                self.assertFalse(r.g.pending or r.looks)
                self.assertEqual(r.keys, ["."])

    def test_cancel_either_stage(self):
        for waited in (False, True):
            r = self.room()
            r.t.say(WAIT)
            if waited:
                r.t.say("确定")
            r.t.say("取消")
            r.t.say("确定")
            self.assertFalse(r.g.pending or r.g.stopped_walk or r.looks)
            self.assertEqual(r.keys, ["."] if waited else [])

    def test_pet_moves_before_approval(self):
        r = self.room()
        r.t.say(WAIT)
        r.g.frame.pets = [[12, 10]]
        r.t.say("确定")
        self.assertFalse(r.keys or r.looks or r.g.pending)

    def test_detour_or_only_wait(self):
        self.assertEqual(walk_resume.active(self.room().g).detour_steps, 4)
        r = Blocked("$", "clear")
        for y in range(5, 14):
            if y != 9:
                r.t.tiles[12, y] = " "
        with patch("farlook.inspect_cell", r.inspect):
            self.assertIn("找不到绕行路线", r.interrupt())
            self.assertIsNone(walk_resume.active(r.g))
            self.assertEqual(walk_resume.active(r.g, waiting=True).detour_steps, 0)
            r.t.say(WAIT)
            r.t.say("确定")
            self.assertEqual(r.g.pending["plan"].goal, r.goal)
            self.assertEqual(r.keys, ["."])

    def test_message_page_is_not_a_position(self):
        trace = json.loads(Path(__file__).with_name("page.json").read_text())
        segment, step = trace["segment"], trace["last"]
        points = list(map(tuple, segment["points"]))
        frame = SimpleNamespace(stats={"turn": 1, "gold": 0}, mode="play")

        def act(text, typed):
            g.pending = None
            g.frame = SimpleNamespace(
                mode=step["after"]["mode"], stats=step["after"]["stats"]
            )
            return {"events": [{"reply": segment["reply"]}]}

        g = SimpleNamespace(
            frame=frame,
            steps=[step],
            act=act,
            stopped_walk=None,
            pending=dict(plan=SimpleNamespace(points=points), length=len(points)),
        )
        row = {}
        self.assertFalse(walk(g, row))
        self.assertEqual(row["segments"][0]["moved"], [])
        self.assertEqual(row["unverified_turn"]["turn"], 2)

    def test_unrelated_stop(self):
        r = Blocked("$", "clear")
        r.scene = "message"
        with patch("farlook.inspect_cell", r.inspect):
            r.interrupt()
            r.t.say(WAIT)
            self.assertFalse(r.g.pending or r.keys or r.looks)
