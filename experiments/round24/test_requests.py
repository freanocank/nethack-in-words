"""The classifier sees only the request. It cannot invent a door or press keys."""

import os
import sys
import unittest
from unittest.mock import Mock, patch

import door_words
import doors
from experiments.round23.evaluate import HALL, Trial
from experiments.round24.head import load_light

TEXT = "劳驾，替我把左边那扇门推开"


def game(score=1.0, tiles=None):
    t = Trial(tiles)
    gate = t.game.door_filter = Mock(return_value=score)
    gate.threshold = 0.99
    return t, gate


class Constraints(unittest.TestCase):
    def test_strict_commands_do_not_consult_classifier(self):
        t, gate = game()
        t.say("打开左门")
        self.assertEqual(t.game.pending["type"], "door")
        self.assertEqual(t.keys, list(";h;"))
        t.say("取消")
        gate.assert_not_called()

    def test_gate_does_not_change_direction_or_confirm(self):
        t, gate = game()
        t.say(TEXT)
        gate.assert_called_once_with(TEXT)
        self.assertEqual(t.game.pending["intent"]["direction"], "w")
        self.assertEqual(t.keys, list(";h;"))
        t.say("确认")
        self.assertEqual(t.keys, list(";h;;h;oh"))
        self.assertEqual(gate.call_count, 1)

    def test_threshold_rejection_exceptions_and_invalid_scores(self):
        for value in (0, 0.989, float("nan"), 1.01, "yes", TimeoutError):
            t, gate = game(value)
            if value is TimeoutError:
                gate.side_effect = value
            t.say(TEXT)
            gate.assert_called_once_with(TEXT)
            self.assertFalse(t.keys or t.game.pending)

    def test_missing_and_incompatible_targets(self):
        for text in (
            "劳驾，替我把左下那扇门推开",
            "快，帮我把左那道门关好",
            "劳驾，替我把上那扇门推开",
        ):
            t, gate = game(tiles=HALL)
            t.say(text)
            gate.assert_called_once_with(text)
            self.assertFalse(t.writes or t.game.pending)

    def test_reference_requires_last_verified_door(self):
        text = "劳驾，替我把那扇门推开"
        for point in (None, "6,4", "7,3", "10,3"):
            t, gate = game()
            if point:
                t.say("远看坐标" + point)
            t.keys.clear()
            t.say(text)
            gate.assert_called_once_with(text)
            self.assertEqual(bool(t.game.pending), point == "6,4")
            self.assertFalse(t.keys)

    def test_state_adjective_and_direction(self):
        for text, op, d in (
            ("北门开着，帮我关上", "close", "n"),
            ("左斜上那扇门帮我推开一下", "open", "nw"),
            ("把西边关着的门推开", "open", "w"),
        ):
            m = door_words.candidate(text)
            self.assertEqual((m["op"], m["direction"]), (op, d))
        self.assertIsNone(door_words.candidate("北门关着，帮我关上"))

    def test_never_recover_directions_outside_one_request(self):
        for text in (
            "把东北门关上这事先放一放",
            "小猫，帮我把西北门打开",
            "把关门的操作步骤列给我",
            "正前面的门推开一下",
            "我只是试试输入法，开东南门",
            "我怀疑北门有机关",
            "有动静咱就关东北门",
            "吃苹果顺手开门",
            "替我把门打开，看看背包",
            "我梦见把左边那扇门推开",
            "仅供参考，打开左门",
            "把左门打开后果严重",
            "我担心把右门打开",
            "把东门关上风险很大",
            "开下左门",
            "打开北门再关上",
            "帮我把左门推开，还是右门",
            "打开右门？",
            "开左门\n关右门",
        ):
            with self.subTest(text=text):
                self.assertIsNone(door_words.candidate(text))
                self.assertFalse((doors.parse(text) or {}).get("door"))

    def test_preview_only_records_prediction(self):
        t, gate = game()
        p = t.game.preview(TEXT)
        self.assertEqual(p["prediction"], dict(op="open", direction="w"))
        self.assertTrue(p["door"])
        t.say(TEXT, preview_id=p["preview_id"], review_only=True)
        self.assertFalse(t.game.pending or t.keys)
        gate.assert_called_once_with(TEXT)

    @unittest.skipUnless(os.getenv("NH_TWENTYFOUR") == "1", "requires local weights")
    def test_character_model_without_general_model(self):
        t = Trial()
        t.game.door_filter = load_light()
        t.say("先前我想开门来着")
        self.assertTrue(t.game.intent["door_model"])
        self.assertFalse(t.game.pending or t.keys)
        t.say(TEXT)
        self.assertEqual(t.game.source, "模型")
        self.assertIsNone(t.game.adviser)
        self.assertEqual(t.game.pending["intent"]["direction"], "w")

    @unittest.skipUnless(os.getenv("NH_TWENTYFOUR") == "1", "requires local weights")
    def test_cli_does_not_start_an_adviser_in_light_mode(self):
        import server

        with (
            patch.object(server, "ThreadingHTTPServer"),
            patch.object(server, "Adventure") as build,
            patch.object(
                sys,
                "argv",
                ["server.py", "--model", "light", "--light-doors", "--door-review"],
            ),
            patch("builtins.print"),
            patch("server.os.umask"),
        ):
            server.main()
        kw = build.call_args.kwargs
        self.assertFalse(kw["ai"])
        self.assertTrue(kw["door_review"])
        self.assertGreater(kw["door_filter"](TEXT), 0.99)
