"""Use literal inventory rows to exercise stale and uncertain count follow-ups."""

import unittest

import inventory
import stock_count
import stock_take
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, Script, one, page
from nhtty import Frame


def counted():
    t = Script()
    g = t.game
    g.stock_counts = g.stock_take = g.dialogue_mode = g.portions = (
        g.ground_followups
    ) = True
    g.stock_info = None
    g.ground_snapshot = None
    rows = dict(
        P=inventory.parse_inventory("Tools\nh - an uncursed sack containing 1 item"),
        S=inventory.parse_inventory("Comestibles\na - 2 uncursed food rations"),
        F=[inventory._item("", "2 food rations", None)],
    )
    stock_count.remember(g, "口粮", stock_take.anchors(rows, "SF", "口粮"))
    return t


class Take(unittest.TestCase):
    def test_no_binding_for_ambiguous_or_unpaid_stacks(self):
        for target, items in (
            ("食物", "a - an apple"),
            ("苹果", "a - an apple\nb - a blessed apple"),
            ("苹果", "a - an apple (unpaid, 5 zorkmids)"),
            ("苹果", "a - an apple named lunch"),
        ):
            rows = dict(F=inventory.parse_inventory("Comestibles\n" + items))
            self.assertFalse(stock_take.anchors(rows, "F", target))

    def test_bind_only_in_scope_and_with_clear_quantities(self):
        g = counted().game
        choices = list(stock_take.examples(g.stock_focus))
        for draft, source in zip(choices, "SF", strict=True):
            plan = stock_take.recognize(g, draft)
            self.assertEqual((plan["stock_from"], plan["count"]), (source, 1))
        for text in ("从麻袋里拿一份", "从地上捡两份"):
            self.assertIsNotNone(stock_take.recognize(g, text))
        for text in (
            "从麻袋里拿",
            "捡地上的",
            "捡起地上的那一份全部",
            "拿一份",
            "地上那一份都拿起来",
            "从麻袋拿3份",
            "麻袋里拿一瓶",
            "从地上拿1 2份",
            "从地上拾取一袋",
        ):
            plan, _ = g.understand(text, g.clock)
            self.assertEqual(plan["op"], "unsafe", text)
            self.assertFalse(g.steps or g.pending, text)
        stock_count.remember(g, "口粮")
        self.assertIn("stock_error", stock_take.recognize(g, "从麻袋拿一份"))

    def test_recheck_ground_before_offering(self):
        t = counted()
        t.expect((":", one("a food ration")))
        self.assertIn("没有拾取", t.say("从脚下捡一份"))
        self.assertIsNone(t.game.pending)

    def test_no_reuse_after_pet_move_or_turn(self):
        for f in (screen(turn=2), screen(pets=[[6, 3]])):
            t = counted()
            t.game.frame = f
            self.assertIn("重新清点", t.say("从麻袋拿一份"))
            self.assertFalse(t.game.steps or t.game.pending)

    def test_changed_sack_or_menu_row(self):
        for changed in (True, False):
            t = counted()
            bag = "a sack" if changed else "an uncursed sack containing 1 item"
            t.expect(("i", page("Tools", "h - " + bag)), (ESC, screen()))
            if not changed:
                t.expect(
                    ("a", Frame("What do you want to use or apply? [h or ?*]", 0, 0)),
                    ("h", page("Do what with your sack?", "o - take something out")),
                    (
                        "o",
                        page(
                            "Take out what?",
                            "Comestibles",
                            "a - 2 blessed food rations",
                        ),
                    ),
                    (ESC, screen()),
                )
            self.assertIn("没有取出", t.say("从麻袋取一份"))
            self.assertFalse(t.game.pending)
