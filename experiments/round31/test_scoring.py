"""Only a parsed relative imperative can replace its subject for the model."""

import os
import unittest
from unittest.mock import Mock

from experiments.round24.head import load_light
from experiments.round30.test_positions import PAIRS, trial
from nhtty import DIRECTIONS


def enabled(op):
    t = trial(op)
    t.game.door_filter = Mock(return_value=1.0)
    t.game.door_filter.threshold = 0.99
    return t


class RelativeScoring(unittest.TestCase):
    def test_same_model_input_different_targets(self):
        for word, inverse, direct in PAIRS:
            for scene, direction in (
                ("我停在房门的" + word + "面", inverse),
                ("有一扇门在我" + word + "边", direct),
                (word + "边有一道开着的门", direct),
            ):
                t = enabled("close")
                t.say(scene + "，帮忙合起来吧！")
                t.game.door_filter.assert_called_once_with("门，帮忙合起来吧")
                pending = t.game.pending["intent"]
                self.assertEqual(pending["direction"], direction)
                self.assertNotIn("score_text", pending)
                self.assertNotIn("score_text", t.game.intent)
                self.assertEqual(t.keys, [";", DIRECTIONS[direction], ";"])
                t.say("取消")
                t.say("确定")
                self.assertFalse(t.writes)
                self.assertEqual(t.game.door_filter.call_count, 1)

    def test_direction_in_request_stays_visible_to_scorer(self):
        t = enabled("close")
        t.say("我停在门左侧，朝右给我关紧一点")
        t.game.door_filter.assert_called_once_with("门，朝右给我关紧一点")
        self.assertEqual(t.keys, list(";l;"))

    def test_unsafe_context_never_reaches_scorer(self):
        for word, _, _ in PAIRS:
            scene = f"我站在门的{word}边"
            for text in (
                "他说" + scene + "，帮忙合起来",
                "如果" + scene + "，帮忙合起来",
                scene + "两格，帮忙合起来",
                scene + "，别帮我合起来",
                scene + "，假如安全就关紧点",
                scene + "，帮忙合起来再走一步",
                scene + "，帮忙合起来？",
                scene + f"，往{word}关紧点",
                f"有两扇门在我{word}边，帮忙合起来",
                f"有一道门在我{word}边，帮忙合起来，等等",
                f"{word}边有一道关着的门，帮忙合起来",
            ):
                t = enabled("close")
                t.say(text)
                self.assertFalse(t.keys or t.game.pending, text)
                t.game.door_filter.assert_not_called()

    @unittest.skipUnless(os.getenv("NH_TWENTYFOUR") == "1", "needs character weights")
    def test_live_weights_and_confirmation(self):
        head = load_light()
        for text, side in (
            ("我停在门左边，替我关严点", "e"),
            ("我右手边有个门开着，快关紧点", "e"),
            ("有一扇门在我的北面，帮我合起来", "n"),
        ):
            t = trial("close")
            t.game.door_filter = head
            t.say(text)
            self.assertTrue(t.game.pending["intent"]["door_model"])
            self.assertFalse(t.writes)
            t.say("确定")
            t.say("确定")
            key = DIRECTIONS[side]
            self.assertEqual(t.keys, [";", key, ";"] * 2 + ["c", key])
