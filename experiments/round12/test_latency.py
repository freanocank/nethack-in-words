"""Polling invariants in the isolated cursor experiment. No game installation needed."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from experiments.round12 import latency


def frame(position, pets=(), dead=False):
    return SimpleNamespace(fingerprint=position, pets=pets, dead=dead)


class CursorSettling(unittest.TestCase):
    def test_wait_for_two_equal_changed_frames_and_stable_pet_markup(self):
        previous = frame(0)
        final = frame(2, ((6, 3),))
        read = Mock(side_effect=[previous, previous, frame(1), frame(2), final, final])
        with patch.object(latency, "sleep") as wait:
            result = latency.cursor_settle(read, previous, 1, (0.5, 1.0))
        self.assertIs(result, final)
        self.assertEqual(read.call_count, 6)
        self.assertEqual(
            wait.call_args_list,
            [call(v) for v in (0.0005, 0.001, 0.002, 0.001, 0.001, 0.001)],
        )

    def test_dead_or_timed_out_frame_cannot_authorize_a_second_key(self):
        for first, timeout in ((frame(1, dead=True), 1), (frame(1), 0)):
            read = Mock(return_value=first)
            with (
                self.subTest(timeout=timeout),
                patch.object(latency, "sleep"),
                self.assertRaises(TimeoutError),
            ):
                latency.cursor_settle(read, frame(0), timeout, (0.3, 0.6))
            read.assert_called_once_with()

    def test_fresh_sample_is_required_after_an_unchanged_frame(self):
        previous, final = frame(0), frame(1)
        read = Mock(side_effect=[final, previous, final, final])
        with patch.object(latency, "sleep"):
            result = latency.cursor_settle(read, previous, 1, (0.3, 0.6))
        self.assertIs(result, final)
        self.assertEqual(read.call_count, 4)
