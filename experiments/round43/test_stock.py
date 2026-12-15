"""No selection, no stale subjects, and no invented zero for missing sources."""

import unittest

import stock_count
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, Script, look, one, page
from experiments.round43.evaluate import HASHES, cases

EMPTY = "h - an empty uncursed sack"


def session(*bags, end=None):
    t = Script()
    t.game.stock_counts = t.game.pack_counts = True
    t.game.native = ""
    t.expect(
        ("i", page("Comestibles", "a - 2 apples", "Tools", *bags)),
        (ESC, end or screen()),
    )
    return t


class Stock(unittest.TestCase):
    def test_literal_sources(self):
        for group in HASHES:
            for target, scope, text in cases(group):
                context = target if scope.startswith("+") else None
                result = stock_count.request(text, context) or {}
                self.assertEqual(
                    result.get("stock_sources", "-"), scope.removeprefix("+"), text
                )
                if result.get("stock_sources"):
                    self.assertEqual(
                        result["target"].replace("干粮", "口粮"), target, text
                    )

    def test_unknown_is_not_empty(self):
        for bags in ((), ("g - a sack", "h - a sack"), ("h - a bag",)):
            t = session(*bags)
            reply = t.say("背包和麻袋里一共几个苹果")
            self.assertIn("随身麻袋未核实", reply)
            self.assertNotIn("合计 ×", reply)
            self.assertFalse(t.game.pending)
        t = session(EMPTY)
        self.assertIn("随身麻袋 × 0。合计 × 2", t.say("背包和麻袋里一共几个苹果"))

    def test_read_all_then_only_floor(self):
        t = session(EMPTY)
        t.expect((":", look("3 apples", "a key")), (" ", screen()))
        reply = t.say("苹果总共几个，分别在哪")
        self.assertIn("背包 × 2、随身麻袋 × 0、脚下 × 3。合计 × 5", reply)
        self.assertIsNone(t.game.pending)
        t.expect((":", one("3 apples")))
        self.assertIn("脚下 × 3。合计 × 3", t.say("地上呢"))
        self.assertIsNone(t.game.pending)

    def test_missing_floor_description(self):
        t = session(EMPTY)
        t.expect((":", screen(message="You can't see very well.")))
        reply = t.say("苹果一共有几个，分别在哪")
        self.assertIn("脚下未核实", reply)
        self.assertNotIn("合计 ×", reply)

    def test_turn_or_pet_change_expires_reference(self):
        for after in (screen(turn=2), screen(pets=[[4, 2]])):
            t = session(EMPTY, end=after)
            self.assertIn("未合计", t.say("苹果一共多少，分别在哪"))
            self.assertIsNone(t.game.stock_info)
            t.game.frame = screen()
            stock_count.remember(t.game, "苹果")
            t.game.frame = after
            self.assertIn("请先说清", t.say("三处加起来有多少"))
            self.assertIsNone(t.game.pending)

    def test_no_fallback_to_backpack_for_distant_objects(self):
        t = Script()
        t.game.stock_counts = True
        self.assertIn("只能核对", t.say("查看附近地面有几份口粮"))
        self.assertFalse(t.game.steps)
