import unittest

import gear_dialogue as kit
import inventory
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, page
from experiments.round18.test_reuse import Session
from nhtty import Frame
from route_words import stamp

HAT = "c - an uncursed +0 fedora"
WORN = HAT + " (being worn)"


def start():
    t = Session()
    g = t.game
    g.gear_dialogue = g.spoken_commands = True
    g.items = inventory.parse_inventory(page("Armor", HAT).view)
    g.recent_armor = (stamp(g.frame), g.items[0].copy())
    return t


def refresh(t, *items, turn=1):
    t.expect(("i", page("Armor", *items)), (ESC, screen(turn=turn)))


def prompt(message):
    f = screen(message=message)
    return Frame(f.view, len(message), 0)


class Gear(unittest.TestCase):
    def test_expire_after_topic_or_frame_change(self):
        for action in ("topic", "frame"):
            t = start()
            self.assertEqual(kit.shortcut(t.game), "戴回去")
            if action == "topic":
                t.say("观察周围")
            else:
                t.game.frame = screen(turn=2)
            self.assertIn("无法核实", t.say("戴回去"))
            self.assertFalse(t.game.pending)

    def test_cancel_and_occupied_destination(self):
        t = start()
        refresh(t, HAT)
        t.say("把它移到 z 栏")
        refresh(t, HAT)
        t.say("改成 Z 栏")
        self.assertEqual(t.game.pending["intent"]["destination"], "Z")
        t.say("取消")
        self.assertFalse(t.game.pending or kit.active(t.game))
        refresh(t, HAT, "Z - a leather jacket")
        self.assertIn("占用", t.say("把软呢帽改到Z栏"))
        self.assertFalse(t.game.pending)

    def test_changes_block_approval(self):
        for extra in (
            ("c - a leather jacket",),
            (HAT, "Z - a leather jacket"),
            (HAT, "j - an uncursed +0 fedora"),
        ):
            t = start()
            refresh(t, HAT)
            t.say("把它改到Z栏")
            refresh(t, *extra)
            self.assertIn("变化", t.say("确定"))
            self.assertFalse(t.game.pending)

    def test_do_not_send_unlisted_letter(self):
        t = start()
        refresh(t, HAT)
        t.say("把它改到Z栏")
        refresh(t, HAT)
        t.expect(
            ("#adjust\r", prompt("What do you want to adjust? [a-h or ?*]")),
            ("c", prompt("Adjust letter to what [ci-zA-Y] (? see used letters)?")),
        )
        self.assertEqual(t.say("确定"), kit.NATIVE)

    def test_armor_confirmation_and_paging(self):
        t = start()
        refresh(t, HAT)
        t.say("还是把它戴回去吧")
        refresh(t, HAT)
        t.expect(
            ("W", prompt("What do you want to wear? [c or ?*]")),
            ("c", prompt("You are now wearing a fedora.  --More--")),
        )
        t.say("确定")
        self.assertTrue(t.game.armor_receipt)
        self.assertIsNone(kit.active(t.game))
        t.expect((" ", screen(turn=2)))
        refresh(t, WORN, turn=2)
        self.assertIn("已穿上", t.say("继续"))
        self.assertEqual(kit.shortcut(t.game), "摘下它")
        t.say("确定")

    def test_wrong_item_or_qualifier(self):
        t = start()
        for text in (
            "把刚摘的那双长靴换到Z栏",
            "脱下它",
            "把它的字母改成ZZ",
            "如果把它改到Z栏",
        ):
            self.assertEqual(t.game.preview(text)["prediction"]["op"], "unknown")
        refresh(t, "c - a leather jacket")
        self.assertIn("变化", t.say("戴回去"))
        self.assertFalse(t.game.pending)
