"""Opt-in tests for changes of quantity in independent original NetHack games."""

import os
import unittest

from experiments.round10.replay import (
    DROP,
    PUT,
    TAKE,
    VERB,
    begin,
    execute,
    measure,
    rejected,
)
from test_real import isolated_game


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires local NetHack 5.0.0")
class RevisionTests(unittest.TestCase):
    def test_relative_edits_keep_the_latest_amount(self):
        for op in VERB:
            with self.subTest(direction=op), isolated_game("archeologist") as game:
                total = begin(game)
                result = execute(game, total, op)
                self.assertEqual(result["moved"], 2)
                self.assertEqual(result["kept"], total - 2)
                self.assertEqual(result["in_sack"], {PUT: 2, TAKE: total - 2, DROP: 0}[op])
                self.assertEqual(result["carried"], 2 if op == TAKE else total - 2)

    def test_keep_one_to_move_one(self):
        for op in VERB:
            with self.subTest(direction=op), isolated_game("archeologist") as game:
                total = begin(game)
                result = execute(game, total, op, absolute=True)
                self.assertFalse(result["filter_veto"])
                self.assertEqual(result["moved"], 1)
                self.assertEqual(result["kept"], total - 1)
                self.assertEqual(result["carried"], 1 if op == TAKE else total - 1)

    def test_cancel_and_reject_after_an_accepted_change(self):
        for op in VERB:
            with self.subTest(direction=op), isolated_game("archeologist") as game:
                total = begin(game)
                self.assertEqual(rejected(game, total, op), 12)

    def test_model_veto_disarms_the_original_proposal(self):
        def refuse(text, prior):
            return "stop", 1.0

        refuse.threshold = 0.5
        for op in VERB:
            with self.subTest(direction=op), isolated_game("archeologist") as game:
                total = begin(game, edit_filter=refuse)
                result = execute(game, total, op, absolute=True)
                self.assertTrue(result["filter_veto"])
                self.assertEqual(result["moved"], 0)
                self.assertEqual(result["kept"], total)
                self.assertEqual(result["in_sack"], total if op == TAKE else 0)

    def test_timing_excludes_warmup_and_checks_cancellations(self):
        with isolated_game("archeologist") as game:
            total = begin(game)
            result = measure(game, total, TAKE, 2)
            self.assertEqual(result["filter_vetoes"], 0)
            for stage in ("more_move", "more_keep", "less_keep", "to_move", "cancel_chain", "cancel_switch"):
                self.assertEqual(result["ms"][stage]["n"], 2)
