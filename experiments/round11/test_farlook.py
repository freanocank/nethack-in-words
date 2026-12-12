"""Check native cursor isolation, including the one-time NetHack 5 far-look tip."""

import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

from farlook import inspect_cell
from nhtty import DIRECTIONS, OFFSET, Frame
from study import Clock
from test_real import isolated_game
from test_surroundings import scene

PICK = "Pick a monster, object or location."
MOVE = "Move cursor to a monster, object or location:"
TIP = "Tip: Farlooking or selecting a map location"


def screen(message="", x=7, y=4):
    start = scene({(8, 4): "d", (9, 4): "+", (79, 4): "#"}, pets=[[8, 4]])
    return Frame("\n".join([message, *start.rows[1:]]), x, y, pets=start.pets)


def scripted(*frames):
    frame = screen()
    return SimpleNamespace(
        frame=frame,
        pending=None,
        native_menu=False,
        tty=SimpleNamespace(read=Mock(return_value=frame)),
        clock=Clock(),
        press=Mock(side_effect=frames),
    )


class FarLookTests(unittest.TestCase):
    def test_cursor_on_hero_is_not_normal_play(self):
        self.assertEqual(screen().mode, "play")
        self.assertEqual(screen(PICK).mode, "prompt")
        self.assertEqual(screen(MOVE).mode, "prompt")
        for message in (PICK, MOVE):
            game = scripted()
            game.frame = screen(message)
            self.assertFalse(inspect_cell(game, 8, 4).ok)
            game.press.assert_not_called()

    def test_reject_bad_cells_and_unavailable_maps(self):
        game = scripted()
        for x, y in (
            (-1, 4),
            (79, 4),
            (8, 0),
            (8, 22),
            (True, 4),
            (8, True),
            (8.0, 4),
            ("8", 4),
            (7, 4),
            (6, 4),
        ):
            self.assertFalse(inspect_cell(game, x, y).ok)
        game.pending = {"type": "confirm"}
        self.assertFalse(inspect_cell(game, 8, 4).ok)
        game.pending = None
        game.native_menu = True
        self.assertFalse(inspect_cell(game, 8, 4).ok)
        game.native_menu = False
        game.frame = Frame("What do you want to pick up?\n(end)", 5, 1)
        self.assertFalse(inspect_cell(game, 8, 4).ok)
        game.press.assert_not_called()
        game.tty.read.assert_not_called()

    def test_stale_map_or_highlighting_sends_nothing(self):
        game = scripted()
        game.tty.read.return_value = screen("You hear a noise.")
        self.assertFalse(inspect_cell(game, 8, 4).ok)
        game.tty.read.return_value = screen()
        game.tty.read.return_value.pets = []
        self.assertFalse(inspect_cell(game, 8, 4).ok)
        game.press.assert_not_called()

    def test_no_key_after_an_unrecognized_screen(self):
        more = screen(PICK + "--More--", 43, 0)
        menu = Frame("Pick up what?\n(end)", 5, 1)
        spoof = screen(TIP)
        spoof.rows[8] = "(end)"
        spoof = Frame("\n".join(spoof.rows), 5, 8, pets=spoof.pets)
        moved = screen("tame little dog", 8)
        moved.stats["turn"] += 1
        altered = screen("tame little dog", 8)
        altered.pets = []
        for frames, keys in (
            ([menu], [";"]),
            ([screen("Something else--More--", 24, 0)], [";"]),
            ([more, menu], [";", " "]),
            ([more, spoof], [";", " "]),
            ([screen(PICK, 8)], [";"]),
            ([screen(PICK), menu], [";", "l"]),
            ([screen(PICK), screen("tame little dog", 9)], [";", "l"]),
            ([screen(PICK), moved], [";", "l"]),
            ([screen(PICK), altered], [";", "l"]),
            ([screen(PICK), screen("Choose what?", 8)], [";", "l"]),
            ([screen(PICK), screen("tame little dog", 8), menu], [";", "l", "l"]),
        ):
            with self.subTest(keys=keys, message=frames[-1].message):
                game = scripted(*frames)
                self.assertFalse(inspect_cell(game, 9, 4).ok)
                self.assertEqual([c.args[0] for c in game.press.call_args_list], keys)

    def test_result_must_describe_target_and_restore_cursor(self):
        for result in (
            screen("d        a dog (tame little dog)", 8),
            screen("f        a kitten"),
            screen("d        a dog (jackal)"),
            screen("Message--More--"),
        ):
            game = scripted(screen(PICK), screen("tame little dog", 8), result)
            self.assertFalse(inspect_cell(game, 8, 4).ok)
            self.assertEqual([c.args[0] for c in game.press.call_args_list], [";", "l", ";"])

    def test_same_symbol_can_mean_different_things(self):
        for detail in ("closed door", "a spellbook"):
            message = f"+        a spellbook or a closed door ({detail})"
            game = scripted(screen(PICK), screen("tame little dog", 8), screen(detail, 9), screen(message))
            result = inspect_cell(game, 9, 4)
            self.assertTrue(result.ok)
            self.assertEqual((result.glyph, result.detail, result.message), ("+", detail, message))
            self.assertEqual([c.args[0] for c in game.press.call_args_list], [";", "l", "l", ";"])


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires local NetHack 5.0.0")
class NativeFarLookTests(unittest.TestCase):
    def assert_restored(self, game, start):
        self.assertEqual(game.frame.mode, "play")
        self.assertEqual((game.frame.x, game.frame.y), (start.x, start.y))
        self.assertEqual(game.frame.stats, start.stats)
        self.assertEqual(game.frame.rows[1:], start.rows[1:])
        self.assertEqual(game.frame.pets, start.pets)
        self.assertFalse(game.pending)

    def test_first_tip_then_immediate_repeat(self):
        for role in ("archeologist", "valkyrie"):
            with self.subTest(role=role), isolated_game(role) as game:
                start, items = game.frame, deepcopy(game.items)
                (pet,) = start.pets
                x, y = pet
                direction = next(d for d, delta in OFFSET.items() if delta == (x - start.x, y - start.y))
                for first in (True, False):
                    game.steps = []
                    result = inspect_cell(game, x, y)
                    self.assertTrue(result.ok, (result, game.frame.view))
                    self.assertEqual(result.glyph, start.cell(x, y))
                    self.assertIn(result.detail, ("tame little dog", "tame kitten"))
                    self.assertIn(result.detail, result.message)
                    prefix = [";", " ", " "] if first else [";"]
                    self.assertEqual([s["key"] for s in game.steps], [*prefix, DIRECTIONS[direction], ";"])
                    self.assertEqual(game.steps[len(prefix) - 1]["after"]["mode"], "prompt")
                    self.assert_restored(game, start)
                self.assertTrue(game.refresh())
                self.assertEqual(game.items, items)
                self.assert_restored(game, start)

    def test_distant_cell_and_menu_refusal(self):
        with isolated_game() as game:
            start = game.frame
            # Dark rooms may only expose neighbors. Use the farthest
            # displayed non-hero square and exercise menu refusal either way.
            distance, x, y = max(
                (max(abs(x - start.x), abs(y - start.y)), x, y)
                for y in range(1, 22)
                for x, c in enumerate(start.at(y)[:79])
                if c.strip() and (x, y) != (start.x, start.y)
            )
            game.steps = []
            result = inspect_cell(game, x, y)
            self.assertTrue(result.ok, (result, game.frame.view))
            self.assertEqual(result.glyph, start.cell(x, y))
            self.assertIn(result.detail, result.message)
            self.assertEqual(len(game.steps), distance + 4)
            self.assert_restored(game, start)
            game.act("i", kind="key")
            self.assertEqual(game.frame.mode, "menu")
            before, n = game.frame.fingerprint, len(game.steps)
            self.assertFalse(inspect_cell(game, x, y).ok)
            self.assertEqual(len(game.steps), n)
            self.assertEqual(game.tty.read().fingerprint, before)
