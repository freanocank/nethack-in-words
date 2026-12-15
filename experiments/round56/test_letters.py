import unittest
from string import ascii_letters, ascii_lowercase

import letter_choice
from experiments.round15.test_guard import screen
from experiments.round55.test_gear import HAT, refresh, start

COAT = "b - a leather jacket"


def conflict():
    t = start()
    t.game.letter_edits = True
    refresh(t, HAT, COAT)
    t.say("把软呢帽改到 b 栏")
    return t


class Letters(unittest.TestCase):
    def test_occupied_then_case_then_cancel(self):
        t = conflict()
        self.assertFalse(t.game.pending)
        self.assertEqual(letter_choice.buttons(t.game), ["改到 a 栏", "改到 B 栏"])
        refresh(t, HAT, COAT)
        t.say("那就用大写吧")
        self.assertEqual(t.game.pending["intent"]["destination"], "B")
        self.assertFalse(letter_choice.buttons(t.game))
        refresh(t, HAT, COAT)
        t.say("改成小写")
        self.assertFalse(t.game.pending)
        self.assertTrue(letter_choice.buttons(t.game))
        t.say("取消")
        self.assertFalse(letter_choice.buttons(t.game))

    def test_stale_confirm_and_item_change(self):
        for reason in ("topic", "frame", "changed"):
            t = conflict()
            if reason == "topic":
                t.say("观察周围")
            elif reason == "frame":
                t.game.frame = screen(turn=2)
            else:
                refresh(t, "c - a blessed +0 fedora", COAT)
            t.say("换个空位")
            self.assertFalse(t.game.pending)
            t.say("确定")

    def test_reserve_is_not_rebound(self):
        t = conflict()
        refresh(t, HAT, COAT)
        t.say("换个空位")
        self.assertEqual(t.game.pending["intent"]["destination"], "a")
        refresh(t, HAT, COAT, "a - a robe")
        self.assertIn("变化", t.say("确定"))
        self.assertFalse(t.game.pending)

    def test_unresolved_change_drops_the_old_approval(self):
        for text in (
            "改成大写 Q 吗",
            "改成 x 或 Z",
            "不要动了",
            "大写的 ZZ",
            "那就用ⓐ栏",
            "换个空位然后戴上",
        ):
            with self.subTest(text=text):
                t = conflict()
                refresh(t, HAT, COAT)
                t.say("换成大写Ｙ")
                self.assertEqual(t.game.pending["intent"]["destination"], "Y")
                t.say(text)
                self.assertFalse(t.game.pending)
                t.say("确定")

    def test_case_limits_and_full_inventory(self):
        lower = [dict(letter=c) for c in ascii_lowercase]
        full = [dict(letter=c) for c in ascii_letters]
        self.assertFalse(letter_choice.available(lower, "a", "小写"))
        self.assertEqual(letter_choice.available(lower, "A"), "B")
        self.assertFalse(letter_choice.available(full, "A"))
