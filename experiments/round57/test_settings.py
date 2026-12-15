"""Scripted terminal changes not normally reproducible in a single-user game."""

import unittest

import pickup_setting as settings
from experiments.round15.test_guard import screen
from experiments.round18.test_reuse import Session
from nhtty import Frame


def menu(*lines):
    return Frame("\n".join([" Options", *lines, " (1 of 2)"]), 1, len(lines) + 1)


def read(on, after=None):
    row = " f - autopickup    [" + ("X" if on else " ") + "]"
    return (
        "O",
        menu(
            row,
            " g - autopickup exceptions [X]",
            " k - dropped_nopick [X] (for autopickup)",
        ),
    ), ("\x1b", after or screen())


class Pickup(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.g = self.s.game
        self.g.pickup_settings = True

    def propose(self):
        self.s.expect(*read(False))
        self.assertIn("关闭 → 开启", self.s.say("打开自动拾取"))
        self.assertEqual(self.g.pending["type"], "confirm")

    def test_no_reversal(self):
        self.s.expect(*read(True))
        self.assertIn("已开启", self.s.say("开启自动拾取"))
        self.assertFalse(self.g.pending)
        self.assertEqual(settings.shortcut(self.g), "关闭自动拾取")
        self.assertEqual(self.s.say(settings.RESTORE), settings.LOST)

    def test_cancel_expiry(self):
        for cancel in ("取消", "还是别开了", "好", "确定，再看一下"):
            self.propose()
            self.assertIn("取消", self.s.say(cancel))
            self.assertFalse(self.g.pending)
            self.s.say("确定")
            self.assertFalse(self.g.setting_focus)

    def test_unchanged_map_changed_state(self):
        self.propose()
        self.s.expect(*read(True))
        self.assertIn("没有切换", self.s.say("确定"))
        self.assertFalse(self.g.pending)

    def test_no_retry(self):
        self.propose()
        self.s.expect(
            *read(False), ("@", screen(message="Autopickup: ON.")), *read(False)
        )
        self.assertIn("未能确认", self.s.say("确认"))
        self.assertFalse(self.g.setting_focus)

    def test_missing_checkbox_or_wrong_screen(self):
        row = " f - autopickup [X]"
        for lines in (
            (row, row),
            (" f - autopickup [Y]",),
            (" f - autopickup exceptions [ ]",),
        ):
            self.s.expect(("O", menu(*lines)), ("\x1b", screen()))
            self.assertEqual(self.s.say("开启自动拾取"), settings.FAILED)
        self.s.expect(*read(False, screen(turn=2)))
        self.assertEqual(self.s.say("开启自动拾取"), settings.FAILED)
        self.s.expect(("O", screen(message="unexpected")))
        self.assertEqual(self.s.say("开启自动拾取"), settings.FAILED)
        self.assertFalse(self.g.pending)

    def test_reference_expires(self):
        self.propose()
        self.s.expect(*read(False), ("@", screen()), *read(True))
        self.s.say("确定")
        self.assertEqual(settings.shortcut(self.g), settings.RESTORE)
        self.s.say("取消")
        self.assertEqual(self.s.say(settings.RESTORE), settings.LOST)

    def test_overconfident_wrong_model(self):
        for target in ("on", "off"):

            def wrong(text):
                return target, 1.0

            wrong.threshold = 0.85
            self.g.setting_filter = wrong
            for text in (
                "别关自动拾取",
                "别打开自动拾取",
                "关闭自动拾取再打开",
                "自动拾取怎么开",
                "只自动捡苹果",
                "自动拾取开了吗？",
                "自动拾取关了没",
                "把自动拾取开了好吗",
            ):
                if text in ("自动拾取开了吗？", "自动拾取关了没"):
                    self.s.expect(*read(True))
                self.s.say(text)
                self.assertFalse(self.g.pending)
