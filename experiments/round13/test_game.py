"""Map-only fixtures for visible targets that random opening rooms may lack."""

import os
import unittest
from unittest.mock import Mock, patch

from adventure import Adventure
from experiments.round13.replay import REQUESTS, expected, run
from study import Clock
from test_surroundings import scene


class LocatingOnScreen(unittest.TestCase):
    def test_all_nine_queries_share_one_screen(self):
        points = {
            "down": (12, 7),
            "up": (7, 5),
            "pet": (6, 4),
            "gold": (20, 12),
            "plus": (25, 19),
            "food": (4, 5),
            "potion": (10, 2),
            "fountain": (11, 1),
            "trap": (6, 21),
        }
        tiles = {cell: REQUESTS[kind][0] or "f" for kind, cell in points.items()}
        tiles[(8, 4)] = "f"
        game = Adventure.__new__(Adventure)
        game.adviser = game.pending = None
        game.locates = game.glances = game.dialogue_mode = True
        game.native_menu = False
        game.press = Mock(side_effect=AssertionError("location typed a key"))
        game.frame = scene(tiles, pets=[[6, 4]])
        before = game.frame.snapshot()
        for kind, (_, text) in REQUESTS.items():
            with self.subTest(target=kind):
                intent, _ = game.understand(text, Clock())
                self.assertEqual(intent, {"op": "locate", "target": kind})
                game.execute(intent)
                self.assertEqual(expected(game.frame, kind), {points[kind]})
                self.assertEqual(
                    game.locate_info, {"target": kind, "cells": [list(points[kind])]}
                )
                self.assertEqual(game.frame.snapshot(), before)

        # The map text and cursor can stay identical while the pet changes.
        game.frame = scene(tiles, pets=[[8, 4]])
        intent, _ = game.understand(REQUESTS["pet"][1], Clock())
        game.execute(intent)
        self.assertEqual(game.locate_info, {"target": "pet", "cells": [[8, 4]]})
        game.press.assert_not_called()


@unittest.skipUnless(
    os.getenv("NH_THIRTEEN") == "1" and os.getenv("NH_REAL") == "1",
    "requires the local map classifier and NetHack 5",
)
class NativeLocateTest(unittest.TestCase):
    @patch.dict(
        os.environ, NH_FAST_TTY="1", HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false"
    )
    def test_paired_random_starts(self):
        result = run(2)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["roles"], {"archeologist": 1, "valkyrie": 1})
        self.assertEqual(result["direct_queries"], 54)
        self.assertEqual(result["extra_pet_queries"], 6)
        self.assertGreaterEqual(result["native_inspections"], 2)
