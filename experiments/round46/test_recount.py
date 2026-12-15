"""A verified transfer supports one read, never another unconfirmed transfer."""

import unittest

import inventory
import sacks
import stock_count
import stock_question
import stock_take
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, Script, bag
from nhtty import Frame


def setup():
    t = Script()
    g = t.game
    g.stock_counts = g.recount = g.stock_take = True
    g.items = inventory.parse_inventory("Comestibles\na - 3 apples")
    return t


class Recount(unittest.TestCase):
    def test_pages_only_establish_a_subject_after_matching_delta(self):
        for count in (2, 3):
            t = setup()
            g = t.game
            g.frame = Frame("One --More--", 4, 0)
            sacks._finish(g, dict(g.items[0], count=1), -1)
            self.assertIsNone(stock_count.recent(g))
            t.expect((" ", Frame("Two --More--", 4, 0)))
            t.say("继续")
            self.assertIsNone(stock_count.recent(g))
            end = screen(turn=2)
            t.expect((" ", end), ("i", bag(count)), (ESC, end))
            t.say("继续")
            self.assertIsNone(g.transfer_receipt)
            self.assertEqual(stock_count.recent(g), "苹果" if count == 2 else None)

    def test_drop_rechecks_only_the_confirmed_quantity(self):
        t = setup()
        g = t.game
        g.intent = dict(op="drop_some", count=1)
        before = g.frame
        g.frame = Frame("Drop --More--", 5, 0)
        g.feedback(before, g.items[0])
        end = screen(turn=2)
        t.expect((" ", end), ("i", bag(2)), (ESC, end))
        self.assertIn("已放下", t.say("继续"))
        self.assertEqual(stock_count.recent(g), "苹果")
        self.assertIn("stock_error", stock_take.recognize(g, "从地上捡一颗"))
        t.expect((":", screen(turn=2, message="You see here an apple.")))
        # The stock of apples on this tile comes from an actual look.
        self.assertIn("脚下 × 1", t.say("那脚下呢"))

    def test_foreign_page_or_escape_loses_the_delta(self):
        for cmd, key in (("继续", " "), ("取消", ESC)):
            t = setup()
            g = t.game
            g.frame = Frame("One --More--", 4, 0)
            sacks._finish(g, dict(g.items[0], count=1), -1)
            if cmd == "继续":
                g.frame = Frame("Other --More--", 6, 0)
            t.expect((key, Frame("Next --More--", 5, 0)))
            t.say(cmd)
            self.assertIsNone(g.transfer_receipt)
            self.assertIsNone(stock_count.recent(g))

    def test_ambiguous_remainder_without_a_subject_never_reaches_general_model(self):
        t = setup()
        t.game.adviser = object()
        self.assertIn("请说清", t.say("现在还剩多少？"))
        self.assertFalse(t.game.steps or t.game.pending)
        stock_count.remember(t.game, "苹果")
        self.assertEqual(
            stock_count.recognize(t.game, "现在还剩多少")["target"], "苹果"
        )
        self.assertIsNone(stock_count.recognize(t.game, "生命还剩多少"))

    def test_new_subject_expiry_and_units(self):
        g = setup().game
        stock_count.transferred(g, "2 apples")
        for s in stock_count.panel(g)["examples"]:
            self.assertEqual(stock_count.recognize(g, s)["target"], "苹果")
        self.assertEqual(stock_count.recognize(g, "现在还有几瓶")["op"], "unsafe")
        self.assertEqual(stock_count.recognize(g, "地上有多少口粮")["target"], "口粮")
        for s in ("帮我确认一下背包里还剩几卷", "麻袋里有几张"):
            self.assertEqual(stock_question.candidate(s, "苹果")["op"], "unsafe")
        for s in ("背包里还剩多少金币", "身上还有多少生命值", "背包里还剩几天"):
            self.assertIsNone(stock_question.candidate(s, "苹果"), s)
        g.frame = screen(turn=2)
        self.assertIsNone(stock_count.recent(g))
        self.assertEqual(stock_count.recognize(g, "还剩多少")["op"], "unsafe")
        stock_count.transferred(g, "an apple named lunch")
        self.assertIsNone(stock_count.recent(g))
