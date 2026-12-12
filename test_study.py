import json
import os
import unittest
from unittest.mock import Mock

import actions
from adventure import KEYS
from experiments.pilot import holdout
from study import Study
from test_real import finish_messages, isolated_game


class ProtocolTests(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(
            set(KEYS) | {"gear", "move", "inventory", "around", "locate", "path", "route_step", "pickup_some", "help", "unknown"},
            set(actions.NAMES),
        )
        for row in holdout():
            self.assertEqual(row["label"], actions.validate(row["label"]))
        self.assertEqual(
            actions.normalize(dict(op="takeoff", target="盾牌", expected={"letter": "d"}, raw="脱下")),
            {"op": "takeoff", "target": "盾牌"},
        )
        self.assertEqual(actions.normalize(dict(op="unsafe")), {"op": "unknown"})

    def test_invalid_fields(self):
        for label in [
            [],
            None,
            {},
            {"op": "foo"},
            {"op": "key"},
            {"op": "unknown", "raw": "x"},
            {"op": "move", "count": 1},
            {"op": "open", "direction": "up"},
            {"op": "move", "direction": "w", "count": True},
            {"op": "search", "count": 21},
            {"op": "pickup_some", "count": 1},
            {"op": "pickup_some", "target": "苹果"},
            {"op": "pickup_some", "target": "苹果", "count": True},
            {"op": "drink", "target": "\n"},
            {"op": "status", "count": 1},
        ]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                actions.validate(label)


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "set NH_REAL=1")
class ReviewTests(unittest.TestCase):
    def test_preview_and_corrections(self):
        with isolated_game() as game:
            text = "朝右上角连走两步"
            pred = {"op": "move", "direction": "ne", "count": 2}
            game.adviser = Mock(model="fake")
            game.adviser.suggest.return_value = {**pred, "raw": "模型原文"}
            rev = game.revision
            before = game.frame.snapshot()
            plan = game.preview(text)
            self.assertEqual(plan["prediction"], pred)
            self.assertEqual(game.revision, rev)
            self.assertEqual(len(game.events), 1)
            with self.assertRaises(ValueError):
                game.act("别往东走", typed=True, preview_id=plan["preview_id"])
            s = game.act(text, typed=True, preview_id=plan["preview_id"], review_only=True)
            self.assertEqual(s["frame"], before)
            self.assertFalse(game.steps)
            self.assertIsNone(game.pending)
            game.adviser.suggest.assert_called_once()
            ev = game.sample(game.revision)
            self.assertTrue(ev["previewed"] and ev["review_only"])
            self.assertGreater(ev["timing"]["model_ms"], 0)
            self.assertFalse(game.study.export())
            game.study.review(ev, pred)
            self.assertEqual(json.loads(game.study.export())["review"], "accepted")
            correction = {"op": "move", "direction": "sw", "count": 3}
            game.study.review(ev, correction)
            game.study.client_time(ev, 55.25)
            sample = json.loads(Study(game.tty.home).export())
            self.assertEqual(sample["prediction"], pred)
            self.assertEqual(sample["label"], correction)
            self.assertEqual(sample["text"], text)
            self.assertEqual(sample["timing"]["client_ms"], 55.25)
            for word in ["screen", "letter", "keyboard", "Test", "模型原文"]:
                self.assertNotIn(word, json.dumps(sample, ensure_ascii=False))
            self.assertEqual(game.frame.snapshot(), before)
            self.assertEqual(game.revision, ev["id"])
            game.study.review(ev, None)
            self.assertFalse(Study(game.tty.home).export())
            with self.assertRaises(ValueError):
                game.act(text, typed=True, preview_id=plan["preview_id"])

    def test_confirmation_after_preview(self):
        with isolated_game() as g:
            g.adviser = Mock(model="test")
            g.adviser.suggest.return_value = {"op": "search", "count": 1}
            t = "仔细搜一搜附近"
            rev = g.preview(t)["preview_id"]
            g.act(t, typed=True, preview_id=rev)
            self.assertFalse(g.steps)
            self.assertEqual(g.pending["type"], "confirm")
            g.adviser.suggest.assert_called_once()
            with self.assertRaises(ValueError):
                g.preview("确认")
            turn = g.frame.stats["turn"]
            g.act("确认", typed=True)
            self.assertFalse(g.events[-1]["reviewable"])
            self.assertEqual([s["key"] for s in g.steps], ["s"])
            if "You already found a monster" in g.native:
                self.assertEqual(g.frame.stats["turn"], turn)
                self.assertIn("原版暂停", g.events[-1]["reply"])
            else:
                finish_messages(g)
                self.assertEqual(g.frame.stats["turn"], turn + 1)

    def test_two_steps_are_not_an_item_name(self):
        with isolated_game() as g:
            before = g.frame.snapshot()
            for text in ("捡起来后就吃", "捡起口粮之后吃掉", "喝完就睡"):
                g.act(text, typed=True)
                self.assertEqual(g.frame.snapshot(), before)
                self.assertEqual(g.events[-1]["prediction"], {"op": "unknown"})
                self.assertFalse(g.steps)
                self.assertIsNone(g.pending)

    def test_exclusions_and_binding(self):
        with isolated_game() as g:
            with self.assertRaises(ValueError):
                g.act("查看背包", typed=True, review_only=True)
            plan = g.preview("脱下盾牌")
            g.act("观察周围")
            with self.assertRaises(ValueError):
                g.act("脱下盾牌", typed=True, preview_id=plan["preview_id"])
            g.act("i", kind="key", typed=True)
            g.act("取消", typed=True)
            for e in g.events:
                with self.assertRaises(ValueError):
                    g.sample(e["id"])
            g.act("状态", typed=True)
            event = g.sample(g.revision)
            self.assertEqual(event["timing"]["model_ms"], 0)
            for value in (-1, float("nan"), float("inf"), "3", None, False):
                with self.assertRaises(ValueError):
                    g.study.client_time(event, value)
            self.assertFalse(g.study.export())


class MergeTests(unittest.TestCase):
    def test_corrections_are_not_automatically_truth(self):
        from experiments.merge import merge

        def example(text, op):
            return dict(
                schema=actions.SCHEMA, review="corrected", text=text, label=dict(op=op), private="excluded"
            )

        rows, stats = merge(
            [dict(text="查看背包", label=dict(op="inventory"))],
            [dict(text="地上有什么", label=dict(op="look"))],
            [
                example("地上有什么？", "inventory"),
                example("望远镜", "inventory"),
                example("望远镜", "status"),
                example("用一下", "apply"),
                example("检查人物面板", "status"),
                example("查看背包", "inventory"),
                {"text": "按键", "label": {"op": "key"}},
            ],
        )
        self.assertEqual(len(rows), 2)
        self.assertNotIn("private", rows[-1])
        self.assertEqual(
            stats, dict(held_out=1, conflicts=2, outside_pilot=1, added=1, duplicates=1, invalid=1)
        )
