"""No game keys, implicit labels, or coupling to the active play preview."""

import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

import inventory
from adventure import Adventure
from practice import Practice
from server import Handler
from study import Study
from test_real import isolated_game


class PracticeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Study(Path(directory.name))
        g = Adventure.__new__(Adventure)
        g.adviser = None
        self.practice = Practice(self.db, g.recognize)

    def test_save_only_after_confirmation_and_restart(self):
        p = self.practice
        self.assertNotIn("label", p.directory()["cards"][0])
        draft = p.attempt("crossroads", "观察周围", None)
        self.assertEqual(draft["expected"], {"op": "around"})
        self.assertEqual(draft["prediction"], draft["expected"])
        self.assertEqual(self.db.export(), b"")
        for rewrite in (" 观察 周围！", "看看背包", "看看\n四周", 5, ["看周围"]):
            with self.subTest(rewrite=rewrite), self.assertRaises(ValueError):
                p.save(draft["id"], rewrite)
        self.assertFalse(self.db.export())
        p.save(draft["id"], "看看四周")
        reopened = Study(self.db.path.parent)
        sample = json.loads(reopened.export())
        self.assertEqual(sample["practice"], "crossroads")
        self.assertEqual(sample["rewrite"], "看看四周")
        self.assertEqual(sample["review"], "accepted")
        self.assertIsNone(sample["context"])
        self.assertFalse({"scene", "expected", "keys", "steps", "raw"} & sample.keys())
        with self.assertRaises(ValueError):
            p.save(draft["id"])
        reopened.forget(draft["id"])
        self.assertEqual(p.directory()["samples"], [])
        self.assertEqual(self.db.export(), b"")

    def test_invalid_or_expired(self):
        for card, text in (
            ("missing", "往北走"),
            (None, "右"),
            ("draft", "x"),
            ("draft", "一" * 161),
            ("draft", {}),
        ):
            with self.assertRaises(ValueError):
                self.practice.attempt(card, text, None)
        p = self.practice
        with patch("practice.monotonic", return_value=100):
            draft = p.attempt("crossroads", "四下打量一番", None)
        with patch("practice.monotonic", return_value=401), self.assertRaises(ValueError):
            p.save(draft["id"])
        self.assertFalse(self.db.export())
        self.assertFalse(p.drafts)

    def test_separate_attempts_and_corrected_label(self):
        p = self.practice
        a = p.attempt("brass-tile", "正北方向给我来上三格", None)
        b = p.attempt("crossroads", "看看四周", None)
        p.save(b["id"])
        p.save(a["id"], "往北走三格")
        first, second = self.db.library()
        self.assertEqual(first["label"], dict(op="move", direction="n", count=3))
        self.assertEqual(first["rewrite"], "往北走三格")
        self.assertEqual(second["label"], dict(op="around"))
        self.assertIsNone(second["rewrite"])

    def test_public_inputs_and_targets(self):
        from experiments.round4.public_eval import cases, fresh

        rows = cases()
        self.assertEqual(len(rows), 28)
        self.assertEqual(sum(r["label"]["op"] == "unknown" for r in rows), 16)
        self.assertEqual(len(fresh()), 30)
        self.assertEqual(sum(r["label"]["op"] == "unknown" for r in fresh()), 10)

    def test_visible_items(self):
        sample = inventory.parse_inventory("""Rings
 a - an uncursed jade ring
 b - an opal ring
Tools
 c - a magic lamp
 d - a lamp called magic lamp
 e - an oil lamp
 (end)""")
        for op, target, letter in [
            ("puton", "玉戒指", "a"),
            ("rub", "魔灯", "c"),
            ("rub", "这盏魔法灯", "c"),
        ]:
            self.assertEqual([i["letter"] for i in inventory.candidates(sample, op, target)], [letter])
            self.assertFalse(inventory.candidates([i for i in sample if i["letter"] != letter], op, target))


@unittest.skipUnless(os.environ.get("NH_REAL") == "1", "requires local NetHack")
class LivePracticeTests(unittest.TestCase):
    def test_requests_and_confirmations_in_a_game(self):
        from adventure import KEYS
        from experiments.game_check import summary

        with isolated_game("archeologist") as game:
            game.review_context = True
            for text, op in (("帮我数数手头还剩多少金币", "balance"), ("先看一眼脚下这格", "look")):
                before = summary(game)
                game.act(text, typed=True)
                self.assertIn(KEYS[op], [s["key"] for s in game.steps])
                self.assertEqual(summary(game), before)
            for text, op in (("我决定了，现在就祈祷一次", "pray"), ("吃掉包里那份口粮吧", "eat")):
                before = summary(game)
                game.act(text, typed=True)
                self.assertEqual(game.pending["type"], "confirm")
                self.assertNotIn(KEYS[op], [s["key"] for s in game.steps])
                game.act("取消")
                self.assertFalse(game.pending)
                self.assertEqual(summary(game), before)
            game.act("擦一下这盏魔灯", typed=True)
            self.assertNotIn(KEYS["rub"], [s["key"] for s in game.steps])

    def test_round_trip_bound_to_server_preview(self):
        with isolated_game("archeologist") as g, HTTPServer(("127.0.0.1", 0), Handler) as s:
            s.address = "127.0.0.1:" + str(s.server_port)
            s.game = g
            s.lock = threading.Lock()
            s.token = "local-test"
            s.practice = Practice(g.study, g.recognize)
            thread = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()

            def post(path, body, expect=200, token=s.token):
                conn = HTTPConnection("127.0.0.1", s.server_port, timeout=6)
                try:
                    conn.request(
                        "POST",
                        path,
                        json.dumps(body),
                        headers={
                            "Content-Type": "application/json",
                            "Origin": "http://" + s.address,
                            "X-Game-Token": token,
                        },
                    )
                    response = conn.getresponse()
                    data = json.loads(response.read())
                    self.assertEqual(response.status, expect, data)
                    return data
                finally:
                    conn.close()

            try:
                original = g.preview("放下一份口粮")
                before = g.state()
                logsize = g.path.stat().st_size
                post("/practice", {}, 403, token="wrong")
                draft = post("/practice/try", dict(card="brass-tile", text="往北走三步"))
                self.assertFalse(g.study.export())
                self.assertEqual(post("/practice", {})["samples"], [])
                post("/practice/save", dict(id=draft["id"], rewrite="往南走两格"), 400)
                saved = post(
                    "/practice/save", dict(id=draft["id"], label={"op": "save"}, rewrite="向北移动三格")
                )
                self.assertEqual(saved["label"], dict(op="move", count=3, direction="n"))
                self.assertEqual(len(post("/practice", {})["samples"]), 1)
                post("/practice/save", dict(id=draft["id"]), 400)
                post("/forget", dict(id=draft["id"]))
                self.assertEqual(g.state(), before)
                self.assertEqual(g.path.stat().st_size, logsize)
                self.assertEqual(g.preview_cache["id"], original["preview_id"])
                g.act("放下一份口粮", typed=True, preview_id=original["preview_id"])
                self.assertEqual(g.pending["type"], "confirm")
                before = g.state()
                post("/practice/try", dict(card="crossroads", text="打开背包"))
                self.assertEqual(g.state(), before)
                g.act("取消")
                g.act("看看周围", typed=True)
                entry = g.events[-1]
                post("/review", dict(id=entry["id"], label={"op": "around"}, rewrite="观察四周"))
                post("/timing", dict(id=entry["id"], client_ms=31))
                self.assertEqual(json.loads(g.study.export())["rewrite"], "观察四周")
                post("/forget", dict(id=entry["id"]))
                post("/timing", dict(id=entry["id"], client_ms=62))
                self.assertFalse(g.study.export())
                self.assertIsNone(entry["label"])
            finally:
                s.shutdown()
                thread.join()
