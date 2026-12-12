"""Verify the meal scorer boundary and exact confirmation, including no-AI play."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import meal_words
from experiments.round16.test_pile import page
from experiments.round20.test_meal import ESC, REQUEST, inventory, meal, offer
from experiments.round21 import data, head
from nhtty import Frame

SPOKEN = "好吧，这顿吃份口粮"


def scored(value=1.0):
    s = meal()
    s.game.meal_filter = Mock(return_value=value, threshold=0.95)
    s.game.fast_meals = True
    return s


class Boundary(unittest.TestCase):
    def test_known_bypasses_model(self):
        s = scored()
        s.expect(("i", inventory()), (ESC, s.game.frame))
        s.say(REQUEST)
        s.game.meal_filter.assert_not_called()
        self.assertEqual(s.game.pending["type"], "confirm")

    def test_model_gets_only_masked_text(self):
        s = scored(0.95)
        s.expect(("i", inventory()), (ESC, s.game.frame))
        s.say(SPOKEN)
        s.game.meal_filter.assert_called_once_with("好吧,这顿吃份食材")
        self.assertEqual(s.game.intent["target"], "口粮")
        self.assertTrue(s.game.intent["meal_model"])
        self.assertEqual(s.game.pending["intent"]["expected"]["letter"], "d")
        s.say("取消")
        s.say("确定")
        self.assertIsNone(s.game.pending)

    def test_below_threshold_and_errors(self):
        for value in (0.94, 0.1, RuntimeError()):
            s = scored(value)
            if isinstance(value, Exception):
                s.game.meal_filter.side_effect = value
            s.say(SPOKEN)
            s.game.meal_filter.assert_called_once()
            self.assertIsNone(s.game.pending)

    def test_noun_amount_source_and_reports(self):
        for text in (
            "梨只要咬一口",
            "我在吃苹果",
            "背着那份口粮，我吃了",
            "谁让你吃口粮",
            "先把两份口粮吃掉",
            "要吃的从包里拿了，一根胡萝卜",
            "吃一颗口粮",
            "把脚下的口粮吃了",
            "现在吃份口粮，然后吃苹果",
            "等我到了再吃口粮",
        ):
            with self.subTest(text=text):
                self.assertFalse(
                    meal_words.proposal(text) and not meal_words.report(text)
                )
                s = scored()
                s.say(text)
                self.assertIsNone(s.game.pending)
        for text in ("吃苹果好了", "我吃一块幸运饼干好了"):
            self.assertFalse(meal_words.report(text))

    def test_confirmation_is_explicit_even_without_dialogue(self):
        for text in ("是", "好", "yes", "确认提交"):
            s = offer()
            s.game.dialogue_mode = False
            s.say(text)
            s.say("取消")
            self.assertIsNone(s.game.pending)

    def test_footer_only_and_multiple_pages(self):
        for footer in ("(end)", "(1 of 2)"):
            s = meal()
            screen = page("Comestibles", "d - 3 food rations", footer=footer)
            screen = Frame(
                screen.view.replace(".@......", "|..of..|"), screen.x, screen.y
            )
            s.expect(("i", screen))
            if footer != "(end)":
                s.expect((" ", page("Comestibles", "e - 2 apples")))
            s.expect((ESC, s.game.frame))
            self.assertTrue(s.game.refresh())
            self.assertFalse(s.queue)

    def test_reject_other_task(self):
        fake = dict(
            version="route-step-v1",
            weights={"我": 1},
            bias=0,
            threshold=0.95,
            use_cues=True,
        )
        with (
            patch.object(Path, "read_text", return_value=json.dumps(fake)),
            self.assertRaises(ValueError),
        ):
            head.load_light()

    def test_disjoint_masked_rows(self):
        keys = set()
        for split, n in (("train", 4800), ("dev", 1200)):
            rows = data.generate(split)
            self.assertEqual(len(rows), n)
            self.assertEqual(sum(label for _, label in rows), n // 2)
            keys.update(data._key(t) for t, _ in rows)
        self.assertEqual(len(keys), 6000)

    @unittest.skipUnless(os.getenv("NH_TWENTYONE") == "1", "requires local meal model")
    def test_local_score_and_overlap(self):
        from experiments.round21.evaluate import suites

        library = suites()
        self.assertEqual(
            sum(not row["novel"] for group in library.values() for row in group), 2
        )
        scorer = head.load_light()
        self.assertGreaterEqual(
            scorer(meal_words.proposal(SPOKEN)[0]), scorer.threshold
        )
        self.assertEqual(scorer(""), 0.0)
