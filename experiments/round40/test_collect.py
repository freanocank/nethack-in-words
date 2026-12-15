"""No movement on ambiguous requests, no pickup on a walking approval."""

import re
import unittest
from unittest.mock import Mock, patch

import collect_gold
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import bag
from experiments.round39.evaluate import point, start
from experiments.round39.test_gold import adjacent
from farlook import Glance

COMMAND = "去捡金币"


def near():
    t = adjacent()
    t.game.collect_gold = True
    return t


def arrived(text=COMMAND, raw="3 gold pieces", message=""):
    t = near()
    t.say(text)
    end = screen((8, 4), turn=2, pets=[], message=message)
    t.expect(("ml", end))
    if not message:
        t.expect((":", screen((8, 4), turn=2, pets=[], message=f"You see here {raw}.")))
    with patch("farlook.inspect_cell", return_value=Glance(True, "$", "3 gold pieces")):
        t.say("确定")
    return t


class TestCollect(unittest.TestCase):
    def test_preview_and_double_confirmation(self):
        t = near()
        g = t.game
        ticket = g.preview(COMMAND)
        self.assertTrue(ticket["collect_gold"])
        t.say(COMMAND, preview_id=ticket["preview_id"], review_only=True)
        self.assertFalse(g.pending or g.steps)
        t = arrived()
        g = t.game
        self.assertEqual(g.pending["count"], 3)
        self.assertIn("确认拾取", t.say("确定"))
        self.assertFalse(g.steps)
        self.assertIn("确认拾取", t.say("地上留一枚"))
        self.assertEqual(g.pending["count"], 2)
        self.assertTrue(g.pending["intent"]["after_walk"])
        t.say("确定")
        self.assertFalse(g.steps)
        t.say("取消")
        t.say("确认拾取")
        self.assertFalse(g.pending or g.steps)

    def test_unavailable_or_changed_gold(self):
        for raw in (
            "some gold pieces",
            "a gold piece",
            "a food ration",
            "a gold piece (for sale, 5 zorkmids)",
        ):
            t = arrived("去捡两枚金币", raw=raw)
            self.assertFalse(t.game.pending)
            self.assertEqual([s["key"] for s in t.game.steps], ["ml", ":"])
        t = arrived("去捡两枚金币")
        self.assertEqual(t.game.pending["count"], 2)
        t.expect(
            ("i", bag(2)),
            ("\x1b", screen((8, 4), turn=2, pets=[])),
            (
                ":",
                screen((8, 4), turn=2, message="You see here 2 gold pieces.", pets=[]),
            ),
        )
        self.assertIn("停止", t.say("确认拾取"))
        self.assertFalse(t.game.pending)

    def test_interruption_drops_pickup(self):
        t = arrived(message="You hear a door open.")
        self.assertFalse(t.game.pending)
        self.assertEqual([s["key"] for s in t.game.steps], ["ml"])
        t = start("R")
        g = t.game
        g.tty.send = t.send
        g.collect_gold = True
        t.say(COMMAND)
        t.say("改成一步")
        t.expect(("l", screen((11, 9), turn=2, pets=[], tiles=t.tiles)))
        with patch(
            "farlook.inspect_cell", return_value=Glance(True, ".", "floor of a room")
        ):
            self.assertIn("拾取已取消", t.say("确定"))
        self.assertFalse(g.pending)
        t.say("确认拾取")
        self.assertFalse(g.steps)

    def test_ambiguity_examples_retain_quantity(self):
        t = start("RB")
        g = t.game
        g.collect_gold = True
        examples = re.findall("「([^」]+)」", t.say("去捡两枚金币"))
        self.assertFalse(g.pending or g.steps)
        self.assertEqual(len(examples), 2)
        goals = set()
        for text in examples:
            t.say(text)
            self.assertEqual(g.pending["intent"]["collect_count"], 2)
            goals.add(g.walk_plan.goal)
            t.say("取消")
        self.assertEqual(goals, {point("R"), point("B")})

    def test_extra_words_cannot_supply_slots_or_bypass_veto(self):
        t = start("LR")
        g = t.game
        adviser = Mock()
        adviser.has_fetch.return_value = True
        adviser.fetch.return_value = True
        for text in (
            "我刚说过去捡金币",
            "别去捡金币",
            "开门再去捡金币",
            "先去捡两枚金币再捡一枚",
            "把这个给我拿去捡金币",
            "麻烦快去捡右边的0枚金币",
        ):
            self.assertEqual(
                collect_gold.recognize(text, g.clock, adviser)["op"], "unsafe"
            )
        adviser.fetch.assert_not_called()
        text = "麻烦快去捡右边的两枚金币"
        proposal = collect_gold.recognize(text, g.clock, adviser)
        self.assertEqual((proposal["gold_side"], proposal["collect_count"]), ("右", 2))
        adviser.fetch.assert_called_once_with(text)
        adviser.fetch.side_effect = TimeoutError()
        self.assertEqual(collect_gold.recognize(text, g.clock, adviser)["op"], "unsafe")
