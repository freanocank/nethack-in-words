"""Inspect both opposed doors and check the exact keys before and after consent."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import doors
from experiments.round23.evaluate import Trial
from experiments.round24.head import load_light
from nhtty import DIRECTIONS, OFFSET

# Both doors are valid on purpose, so choosing the wrong one is observable.
PAIRS = (
    ("北", "s", "n"),
    ("南", "n", "s"),
    ("西", "e", "w"),
    ("东", "w", "e"),
    ("左上", "se", "nw"),
    ("右上", "sw", "ne"),
    ("左下", "ne", "sw"),
    ("右下", "nw", "se"),
)


def trial(op):
    tile = (doors.GLYPH[op][0], doors.DETAIL[op])
    return Trial({(7 + x, 4 + y): tile for x, y in OFFSET.values()})


class RelativeTests(unittest.TestCase):
    def test_inspect_and_reuse_without_reversing_twice(self):
        for word, inverse, direct in PAIRS:
            for scene, side in (
                ("我站在门的" + word + "边", inverse),
                ("门在我的" + word + "边", direct),
            ):
                t = trial("open")
                t.say(scene + "，先看看门")
                self.assertEqual(t.keys, [";", DIRECTIONS[side], ";"])
                self.assertFalse(t.writes or t.game.pending)
                t.say("打开这扇门")
                self.assertEqual(t.game.pending["intent"]["direction"], side)
                t.say("取消")
                self.assertEqual(t.keys, [";", DIRECTIONS[side], ";"])

    def test_no_inspection_when_the_relation_is_unclear(self):
        for clause in ("不要看它", "先看看它再走", "看看还是开门", "看看西边的门"):
            t = trial("open")
            t.say("我站在门的西边，" + clause)
            self.assertFalse(t.keys or t.game.pending or t.game.door_focus, clause)

    def test_both_relations_and_exact_confirmation(self):
        for word, inverse, direct in PAIRS:
            for op, verb in (("open", "开门"), ("close", "关门")):
                for separator in ("，", ""):
                    for scene, d in (
                        ("我站在门的" + word + "面", inverse),
                        ("门在我" + word + "面", direct),
                    ):
                        text = scene + separator + verb
                        t = trial(op)
                        gate = t.game.door_filter = Mock(
                            side_effect=AssertionError("strict command scored")
                        )
                        t.say(text)
                        pending = t.game.pending or {}
                        self.assertEqual(pending.get("type"), "door", text)
                        self.assertEqual(pending["intent"]["direction"], d, text)
                        target = doors.adjacent(t.game.frame, d)
                        self.assertEqual(pending["viewed"].point, target)
                        look = [";", DIRECTIONS[d], ";"]
                        self.assertEqual(t.keys, look)
                        t.say("确定")
                        t.say("确定")
                        self.assertEqual(
                            t.keys, look * 2 + [doors.COMMAND[op], DIRECTIONS[d]]
                        )
                        gate.assert_not_called()

    def test_no_score_or_inspection_after_conflict(self):
        for text in (
            "我站在门的西南方，往西南开门",
            "我在门左边，打开左门",
            "我在门右边，往左开右门",
            "我在门右边两格，打开它",
            "我在门上，开门",
            "我在门的西北方，怎么打开它",
            "我在门右边，关门以后往西走",
            "我在门下方，给我打开刚才点过的门",
            "我站在门左边，别开门",
            "门在左侧，请同时开关一下",
            "我在门的左侧，开门？",
            "我在门南面，假如没危险就打开门",
            "我站在门的下边，打开门再走一格",
            "西边有道门开着，推开它",
            "门在我东面，往西打开它",
            "他们在门的东侧，开一下吧",
            "他站在门右边，把它关上",
            "我昨天在门旁边，开了它",
        ):
            t = trial("open")
            gate = t.game.door_filter = Mock(return_value=1.0)
            gate.threshold = 0.99
            t.say(text)
            self.assertFalse(t.keys or t.game.pending, text)
            gate.assert_not_called()

    def test_wrong_object_and_stale_view(self):
        t = trial("open")
        text = "我在门右边，开门"
        t.say(text)
        self.assertEqual(t.game.pending["viewed"].point, (6, 4))
        t.tiles[(6, 4)] = ("+", "a spellbook")
        t.say("确定")
        self.assertFalse(t.writes or t.game.pending)
        t.say(text)
        self.assertFalse(t.writes or t.game.pending)
        self.assertEqual(t.keys, list(";h;" * 3))

    def test_no_partial_rewrite_when_positions_conflict(self):
        t = trial("open")
        with TemporaryDirectory() as tmp:
            del t.game.record
            t.game.state = lambda: t.game.events[-1]
            t.game.path = Path(tmp) / "events"
            t.game.events = []
            t.say("我站在门的西南方，往西南开门")
            event = t.game.events[-1]
            self.assertTrue(event["reviewable"])
            self.assertEqual(
                event["reply"], "位置和方向不一致。请直接说要操作哪边的门。没有开关门。"
            )
            self.assertNotIn("edit_clause", event)
            self.assertFalse(t.keys or t.game.pending)

    def test_score_failure_does_not_fall_through(self):
        for score in (0.989, float("nan"), 1.1, TimeoutError):
            t = trial("open")
            gate = t.game.door_filter = Mock(return_value=score)
            gate.threshold = 0.99
            if score is TimeoutError:
                gate.side_effect = score
            text = "我站在门的西南方，帮忙开一下吧"
            t.say(text)
            gate.assert_called_once_with("门，帮忙开一下吧")
            self.assertFalse(t.keys or t.game.pending)

    @unittest.skipUnless(os.getenv("NH_TWENTYFOUR") == "1", "needs local classifier")
    def test_character_model_and_preview(self):
        t = trial("close")
        t.game.door_filter = load_light()
        text = "我在门东边，帮忙关一下吧"
        preview = t.game.preview(text)
        self.assertEqual(preview["prediction"], dict(op="close", direction="w"))
        self.assertFalse(t.keys or t.game.pending)
        t.say(text, preview_id=preview["preview_id"])
        self.assertEqual(t.game.pending["intent"]["direction"], "w")
        self.assertTrue(t.game.pending["intent"]["door_model"])
        t.say("取消")
        t.say("确定")
        self.assertEqual(t.keys, list(";h;"))
