"""Counted sack transfers using only visible menu rows and disposable NetHack games."""

import os
import unittest
from unittest.mock import Mock, call

import inventory
import sacks
from adventure import question_matches
from nhtty import Frame
from test_real import finish_messages, isolated_game


def transfer(game, intent, approved=False):
    return sacks.execute(game, intent, approved, "a", question_matches)


def menu(*rows, title="Take out what?", end="(end)"):
    content = [title, "Comestibles", *rows, end]
    return Frame("\n".join(content), 0, len(content) - 1)


class CountedMenus(unittest.TestCase):
    def setUp(self):
        self.row = "b - 4 food rations"
        self.g = Mock(frame=menu(self.row))
        self.g.items = inventory.parse_inventory("Tools\nh - a sack containing 1 item")
        self.intent = dict(
            op="retrieve_some",
            count=2,
            target="口粮",
            expected=inventory.parse_inventory("Comestibles\n" + self.row)[0],
            bag=self.g.items[0].copy(),
        )

    def test_only_whole_numbers_in_range(self):
        for op in sacks.COUNTED:
            for count in (None, 0, -1, 21, True, "1", 1.5):
                with self.subTest(op=op, count=count):
                    self.assertIn("整数", transfer(self.g, dict(self.intent, op=op, count=count)))
            self.assertIn("整数", transfer(self.g, dict(op=op, target="口粮")))
        for op in ("stash", "retrieve"):
            self.assertIn("数量", transfer(self.g, dict(self.intent, op=op)))
        self.g.refresh.assert_not_called()
        self.g.press.assert_not_called()

    def test_do_not_commit_wrong_mark_or_changed_row(self):
        g = self.g
        for after in (
            menu("b + 4 food rations"),
            menu("b # 4 apples"),
            menu("b # 4 food rations", "c + an apple"),
            menu(self.row),
        ):
            with self.subTest(after=after.view):
                g.press.reset_mock()
                g.frame = menu(self.row)

                def press(key):
                    g.frame = after
                    return after

                g.press.side_effect = press
                self.assertIn("停止", transfer(g, self.intent, True))
                self.assertEqual(g.press.call_args_list, [call("2b"), call("\x1b")])
                g.refresh.assert_not_called()

    def test_unexpected_page_never_gets_a_selection(self):
        g = self.g
        for frame in (
            menu("b # 4 food rations"),
            menu("b - 3 food rations"),
            menu(self.row, "b - an apple"),
            menu(self.row, "c - an uncursed food ration"),
            menu(self.row, title="Put in what?"),
            menu(self.row, end="(1 of 2)"),
        ):
            with self.subTest(frame=frame.view):
                g.frame = frame
                g.press.reset_mock()
                self.assertIn("停止", transfer(g, self.intent, True))
                expected = [call("\x1b")] if sacks._menu(frame, "Take out what?") else []
                self.assertEqual(g.press.call_args_list, expected)

    def test_count_must_match_observed_delta(self):
        g = self.g
        g.press.return_value = menu("b # 4 food rations")
        # The menu indicated a partial selection but inventory did not change.
        self.assertIn("没有核实", transfer(g, self.intent, True))
        self.assertEqual(g.press.call_args_list, [call("2b"), call("\r")])

    def test_stale_bag_stack_and_overflow(self):
        g = self.g
        g.items.append(self.intent["expected"].copy())
        plan = dict(self.intent, op="stash_some")
        self.assertIn("共有 4", transfer(g, plan))
        g.items[1]["count"] = 3
        self.assertIn("变化", transfer(g, plan, True))
        g.items[1]["count"] = 4
        self.assertIn("变化", transfer(g, dict(plan, count=5), True))
        g.items[0]["letter"] = "k"
        self.assertIn("变化", transfer(g, plan, True))
        g.press.assert_not_called()
        self.assertIn("停止", transfer(g, self.intent, True))
        g.press.assert_called_once_with("\x1b")


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "requires local NetHack 5.0.0")
class CountedRoundTrip(unittest.TestCase):
    def test_split_merge_and_exact_limit(self):
        with isolated_game("archeologist") as g:

            def carried():
                return sum(i["count"] for i in g.items if "food ration" in i["raw"])

            original = carried()
            self.assertGreaterEqual(original, 3)
            for put, n, inside in (
                (True, original + 1, 0),
                (True, 2, 2),
                (False, 3, 2),
                (False, 1, 1),
                (True, 1, 2),
                (False, 2, 0),
                (True, original, original),
                (False, original, 0),
            ):
                op = "stash_some" if put else "retrieve_some"
                with self.subTest(op=op, count=n):
                    before = carried()
                    available = before if put else original - before
                    turn = g.frame.stats["turn"]
                    request = dict(op=op, count=n, target="口粮")
                    reply = transfer(g, request)
                    self.assertEqual(g.frame.stats["turn"], turn)
                    self.assertEqual(carried(), before)
                    if n > available:
                        self.assertIn("不足", reply)
                        self.assertIsNone(g.pending)
                        self.assertEqual(g.frame.mode, "play")
                        continue
                    self.assertIn(f"口粮 × {n}", reply)
                    self.assertIn(f"共有 {available}", reply)
                    self.assertEqual(g.pending["type"], "confirm")
                    self.assertEqual(g.pending["intent"]["expected"]["count"], available)
                    self.assertEqual(g.frame.mode, "play" if put else "menu")
                    g.pending = None
                    g.steps = []
                    transfer(g, request, True)
                    mark = " # " if n < available else " + "
                    self.assertTrue(
                        any(
                            mark in line and "food ration" in line
                            for step in g.steps
                            for line in step["after"]["screen"].splitlines()
                        )
                    )
                    finish_messages(g)
                    self.assertTrue(g.refresh())
                    self.assertEqual(carried(), original - inside)
                    self.assertGreater(g.frame.stats["turn"], turn)
                    contents = transfer(g, dict(op="sack_contents"))
                    self.assertIn(f"口粮 × {inside}" if inside else "空", contents)
