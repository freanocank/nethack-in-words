"""Keep faster captures strictly inside a verified native far-look cursor sequence."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from experiments.round11.test_farlook import PICK, screen, scripted
from experiments.round12.test_latency import frame
from farlook import inspect_cell
from nhtty import Tty


class ProductionCursor(unittest.TestCase):
    def setUp(self):
        self.tty = Tty.__new__(Tty)
        self.tty.persistent = True
        self.tty.control = Mock()
        self.tty.read = Mock()

    def test_accelerate_only_directions_inside_far_look(self):
        result = screen("d        a dog (tame little dog)")
        g = scripted(screen(PICK), screen("tame little dog", 8), result)
        g.quick_cursor = True
        self.assertTrue(inspect_cell(g, 8, 4).ok)
        self.assertEqual(
            g.press.call_args_list, [call(";"), call("l", cursor=True), call(";")]
        )

    def test_last_direction_never_repeated_after_timeout(self):
        g = scripted(screen(PICK), TimeoutError())
        g.quick_cursor = True
        self.assertEqual(inspect_cell(g, 9, 4).reason, "cursor_timeout")
        self.assertEqual(g.press.call_args_list, [call(";"), call("l", cursor=True)])

    def test_key_restriction(self):
        for key in (";", "ll", " ", "1", "", "Enter", "S"):
            with self.assertRaises(ValueError):
                self.tty.move_cursor(frame(0), key)
        with self.assertRaises(ValueError):
            self.tty.move_cursor(frame(0, dead=True), "l")
        self.tty.persistent = False
        with self.assertRaises(ValueError):
            self.tty.move_cursor(frame(0), "l")
        self.tty.control.assert_not_called()

    @patch("nhtty.time.sleep")
    def test_waits_for_stable_position_and_highlight(self, wait):
        previous, stable = frame(1), frame(2, ((6, 3),))
        self.tty.read.side_effect = [previous, frame(2), stable, stable]
        result = self.tty.move_cursor(previous, "l")
        self.assertIs(result, stable)
        self.assertEqual(
            wait.call_args_list, [call(0.0005), call(0.001), call(0.001), call(0.001)]
        )
        self.tty.control().send.assert_called_once_with("l")

    @patch("nhtty.time.sleep")
    def test_gameplay_keeps_its_original_delays(self, wait):
        previous = SimpleNamespace(fingerprint=1, dead=False, prompt="")
        self.tty.read.side_effect = [frame(2), frame(2)]
        self.tty.send(previous, "l")
        self.assertEqual(wait.call_args_list, [call(0.0015), call(0.003)])
        self.tty.control().send.assert_called_once_with("l")

    @patch("nhtty.time.sleep")
    def test_dead_or_timed_out_cannot_authorize_next_step(self, _):
        for current, timeout in ((frame(1, dead=True), 0.1), (frame(1), 0)):
            self.tty.read.return_value = current
            with self.assertRaises(TimeoutError):
                self.tty.settle(frame(0), timeout, cursor=True)
