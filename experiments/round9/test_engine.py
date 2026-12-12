"""Exercise keep counts and stale confirmations in fresh games, without model weights."""

import os
import unittest

from experiments.game_check import summary
from experiments.round6.replay import unchanged
from experiments.round8.replay import contents, label, stale_confirm
from experiments.round9.replay import (
    PUT,
    REQUEST,
    configure,
    edited,
    pending,
    rejected,
    round_trip,
)
from test_real import finish_messages, isolated_game


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires local NetHack 5.0.0")
class RetentionTests(unittest.TestCase):
    def test_different_source_totals(self):
        with isolated_game("archeologist") as game:
            initial = configure(game)
            result = round_trip(game, initial)
            self.assertEqual(result["remaining"], initial - 1)
            self.assertEqual(result["in_sack"], 1)

    def test_edit_and_change_quantity_meaning(self):
        for op in REQUEST:
            for from_move in (False, True):
                with self.subTest(op=op, from_move=from_move), isolated_game("archeologist") as game:
                    initial = configure(game)
                    result = edited(game, initial, op, from_move)
                    self.assertEqual(result["kept"], 1 if from_move else 2)

    def test_rejections_disarm_confirmation(self):
        for op in REQUEST:
            with self.subTest(op=op), isolated_game("archeologist") as game:
                initial = configure(game)
                self.assertEqual(rejected(game, initial, op), 10)

    def test_preview_cannot_be_replayed(self):
        with isolated_game("archeologist") as game:
            initial = configure(game)
            before, revision = summary(game), game.revision
            text = REQUEST[PUT]
            plan = game.preview(text)
            self.assertEqual(plan["prediction"], label(PUT, 1))
            self.assertEqual(game.revision, revision)
            self.assertEqual(summary(game), before)
            self.assertIsNone(game.pending)
            game.act(text, typed=True, preview_id=plan["preview_id"])
            pending(game, label(PUT, 1))
            self.assertTrue(game.events[-1]["previewed"])
            game.act("取消")
            unchanged(game, before)
            with self.assertRaises(ValueError):
                game.act(text, typed=True, preview_id=plan["preview_id"])
            stale_confirm(game)
            contents(game, initial, 0)


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires local NetHack 5.0.0")
class DestinationTests(unittest.TestCase):
    def test_destination_is_a_separate_choice(self):
        for answer, op in (("放进麻袋", "stash_keep"), ("放到地上", "drop_keep")):
            with self.subTest(answer=answer), isolated_game("archeologist") as game:
                total = configure(game)
                before = summary(game)
                for cancel in ("确定", "不知道", "取消", "麻袋还是地上"):
                    game.act("身上留一份口粮", typed=True)
                    unchanged(game, before, "keep_destination")
                    self.assertEqual(game.events[-1]["prediction"], {"op": "unknown"})
                    game.act(cancel, typed=True)
                    unchanged(game, before)
                    stale_confirm(game)
                game.act("口粮只留一份", typed=True)
                unchanged(game, before, "keep_destination")
                game.act(answer, typed=True)
                pending(game, label(op, 1))
                self.assertFalse(game.events[-1]["reviewable"])
                self.assertEqual(before, summary(game))
                self.assertIn("留 1", game.state()["followup"]["summary"])
                game.act("改成留两份")
                pending(game, label(op, 2))
                game.act("确定")
                finish_messages(game)
                self.assertFalse(game.pending)
                contents(game, total if op == PUT else 2, total - 2 if op == PUT else 0)
                stale_confirm(game)

    def test_no_prompt_on_denial_or_unsafe_reference(self):
        with isolated_game("archeologist") as game:
            configure(game)
            before = summary(game)
            for text in (
                "先别给我留一份口粮",
                "留一份口粮吗？",
                "给我留一份",
                "如果饿了就留一份口粮",
                "身上留两份或者三份口粮",
            ):
                game.act(text, typed=True)
                unchanged(game, before)
