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
from test_real import isolated_game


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
