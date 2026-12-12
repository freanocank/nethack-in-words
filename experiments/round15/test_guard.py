"""Screen-only cases for a single explicitly requested step."""

import unittest
from copy import deepcopy

from nhtty import Frame
from route_guard import after, before
from test_surroundings import scene

START, STEP = (7, 4), (8, 4)
FLOOR = {(x, y): "." for x in range(5, 11) for y in range(2, 7)}
LOOK = ".        a doorway or the floor of a room or the dark part of a room or ice (floor of a room)"


def screen(pos=START, turn=1, *, tiles=None, pets=None, message=""):
    board = scene({**FLOOR, **(tiles or {})}, *pos, pets=pets)
    rows = board.rows
    rows[0] = message
    rows[-1] = rows[-1].replace("T:1", f"T:{turn}")
    return Frame("\n".join(rows), *pos, pets=pets)


class TestGuard(unittest.TestCase):
    def test_real_glance_residue_and_each_direction(self):
        old = screen(message=LOOK, pets=[[5, 2]], tiles={(5, 2): "d"})
        for x in (6, 7, 8):
            for y in (3, 4, 5):
                if (x, y) == START:
                    continue
                with self.subTest(x=x, y=y):
                    # Pet movement, exposed stairs and newly seen terrain are normal.
                    new = screen(
                        (x, y),
                        2,
                        pets=[[5, 3]],
                        tiles={START: "<", (5, 3): "d", (11, 5): "."},
                    )
                    original = deepcopy((vars(old), vars(new)))
                    self.assertEqual(before(old, [x, y]), "")
                    self.assertEqual(after(old, new, (x, y)), "")
                    self.assertEqual(original, (vars(old), vars(new)))

    def test_reject_non_dungeon_locations_and_bad_points(self):
        for point in (
            None,
            (),
            [8],
            [8, 4, 0],
            "8,4",
            [8.0, 4],
            [True, 4],
            START,
            (9, 4),
        ):
            self.assertTrue(before(screen(), point), point)
        for pos, target in (((78, 21), (79, 21)), ((0, 1), (0, 0)), ((0, 21), (0, 22))):
            self.assertTrue(before(screen(pos), target))
        self.assertEqual(before(screen((1, 1), tiles={(0, 1): "."}), (0, 1)), "")

    def test_only_unoccupied_dot_even_for_corners(self):
        for glyph in " #<>{}$%!?+^-|fd@":
            self.assertTrue(before(screen(tiles={STEP: glyph}), STEP), glyph)
            for side in (STEP, (7, 5)):
                self.assertTrue(before(screen(tiles={side: glyph}), (8, 5)), glyph)
        self.assertIn("宠物", before(screen(pets=[[8, 4]]), STEP))
        self.assertIn("宠物", before(screen(pets=[STEP]), (8, 5)))
        self.assertTrue(before(screen(pets=[START]), STEP))
        self.assertTrue(before(screen(pets=[[79, 1]]), STEP))

    def test_danger_around_either_endpoint_excluding_highlighted_pet(self):
        for pos in ((6, 3), (9, 5)):
            for glyph in "aDK@&:;,'^~}":
                self.assertIn("危险", before(screen(tiles={pos: glyph}), STEP))
            self.assertEqual(before(screen(tiles={pos: "d"}, pets=[pos]), STEP), "")
        self.assertEqual(before(screen(tiles={(10, 3): "d"}), STEP), "")
        self.assertTrue(after(screen(), screen(STEP, 2, tiles={(9, 4): "d"}), STEP))

    def test_invalid_modes_status_or_player(self):
        for bad in (None, screen(message="Continue? --More--"), Frame("?", 0, 0)):
            self.assertTrue(before(bad, STEP))
            self.assertTrue(after(screen(), bad, STEP))
        for field, value in (("dead", True), ("mode", "menu"), ("x", 8)):
            bad = screen()
            setattr(bad, field, value)
            self.assertTrue(before(bad, STEP))
        for change in (
            {"hp": 0},
            {"hp": 12},
            {"turn": None},
            {"effects": "Blind"},
            {"depth": ""},
        ):
            bad = screen()
            bad.stats.update(change)
            self.assertTrue(before(bad, STEP))
        old = screen(tiles={STEP: "#"})
        self.assertTrue(after(old, screen(STEP, 2), STEP))

    def test_stop_on_message_wrong_position_or_turn(self):
        for new in (
            screen(START, 2),
            screen((9, 4), 2),
            screen(STEP, 1),
            screen(STEP, 3),
            screen(STEP, 2, message="You hear a door open."),
            screen(STEP, 2, message="The kitten picks up a coin."),
        ):
            self.assertTrue(after(screen(message=LOOK), new, list(STEP)))

    def test_stop_on_status_or_known_map_changes(self):
        for field, value in (
            ("hp", 10),
            ("depth", "Dlvl:2"),
            ("gold", 51),
            ("effects", "Hungry"),
            ("ac", 6),
            ("hero", "Someone else"),
            ("pw", 0),
        ):
            new = screen(STEP, 2)
            new.stats[field] = value
            self.assertTrue(after(screen(), new, STEP), field)
        for glyph in (" ", "+", "$", "#"):
            new = screen(STEP, 2, tiles={(10, 5): glyph})
            self.assertIn("地图", after(screen(), new, STEP))


if __name__ == "__main__":
    unittest.main()
