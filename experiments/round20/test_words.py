"""Test meal boundaries and the read-only floor list under hunger conditions."""

import unittest

import dialogue
import meals
from experiments.round16.test_pile import ESC, look, page
from experiments.round20.test_meal import (
    BAG,
    CONTINUE,
    DOUBLE,
    MORE,
    REQUEST,
    confirm,
    frame,
    inventory,
    meal,
    offer,
)


class Words(unittest.TestCase):
    def test_queries_never_propose(self):
        for s in (
            "我饿了",
            "我饿了吗？",
            "看看能吃什么",
            "背包里有什么吃的？",
            "饿不饿",
        ):
            with self.subTest(s=s):
                self.assertTrue(meals.parse(s)["meal_query"])
        self.assertIsNone(meals.parse("如果饿了就吃苹果"))
        self.assertIsNone(meals.parse("吃苹果？"))

    def test_stock_must_agree(self):
        text = "背包里那两份口粮吃一份"
        for n in (2, 3):
            s = meal()
            s.expect(("i", inventory(count=n)), (ESC, s.game.frame))
            s.say(text)
            self.assertEqual(bool(s.game.pending), n == 2)
        s = meal()
        s.expect(("i", inventory()), (ESC, s.game.frame))
        s.say("吃掉包里最后那份口粮")
        self.assertIsNone(s.game.pending)

    def test_boundaries_on_suggested_spans(self):
        for text in (
            "苹果吃俩",
            "朋友说吃苹果",
            "差点把苹果吃了",
            "吃过苹果了",
            "可不可以吃苹果",
            "从地上捡个苹果吃",
            "吃红苹果",
            "下楼之后吃苹果",
        ):
            self.assertFalse(
                meals.permits(text, dict(op="eat", target="苹果"), model=True), text
            )
        self.assertTrue(
            meals.permits("吃红苹果", dict(op="eat", target="红苹果"), model=True)
        )

    def test_names_stay_exact(self):
        for raw in (
            "a cram ration",
            "a tripe ration",
            "a cursed food ration",
            "an uncursed partly eaten food ration",
            "an unpaid food ration",
            "a food ration named stuff",
            "an uncursed lichen corpse",
        ):
            s = meal()
            s.expect(("i", page("Comestibles", "d - " + raw)), (ESC, s.game.frame))
            s.say("吃一份口粮")
            self.assertIsNone(s.game.pending, raw)
        s = meal()
        s.expect(
            ("i", page("Comestibles", "d - a cram ration", "j - a food ration")),
            (ESC, s.game.frame),
        )
        s.say("吃一份口粮")
        self.assertEqual(s.game.pending["intent"]["expected"]["letter"], "j")

    def test_query_focus_and_hunger(self):
        for effect, phrase in meals.LEVELS.items():
            s = meal(frame(effects=effect))
            g = s.game
            g._next_focus = None
            s.expect(("i", inventory()), (ESC, g.frame))
            self.assertIn(phrase, s.say("我饿了"))
            self.assertEqual(g._next_focus is not None, effect in ("Hungry", "Weak"))
            if g._next_focus:
                g.focus = g._next_focus
                self.assertEqual(dialogue.panel(g)["examples"], ["吃它"])
                s.expect(("i", inventory()), (ESC, g.frame))
                self.assertIn("背包", s.say("吃它"))
                self.assertEqual(g.pending["intent"]["expected"]["letter"], "d")

    def test_stale_refresh(self):
        for f in (
            frame(turn=5),
            frame(pets=[]),
            frame(tile="+"),
            frame(effects="Hungry"),
        ):
            s = offer()
            s.expect(("i", inventory()), (ESC, f))
            self.assertIn("变化", s.say("确定"))
            self.assertIsNone(s.game.pending)

    def test_ambiguous_prompt_blocks_ordinary_answers(self):
        for question in (
            "Really save? [yn] (n)",
            CONTINUE,
            DOUBLE.replace("ynq", "yn"),
            "What do you want to eat? [abc or ?*]",
        ):
            s = offer()
            confirm(s, frame(question))
            self.assertTrue(meals.meal_question(s.game))
            for text in ("确定", "确认", "d", "是"):
                self.assertIn("原版", s.say(text))

    def test_no_hunger_automation_on_multi_effect(self):
        for effect in ("Hungry Blind", "Satiated", "Fainting", "Hallu", "Stun", "Conf"):
            s = meal(frame(effects=effect))
            s.say(REQUEST)
            self.assertIsNone(s.game.pending)
            self.assertEqual(s.game.steps, [])

    def test_receipt_carries_interruption_across_pages_only(self):
        s = offer()
        after = frame(turn=4)
        confirm(
            s,
            frame(BAG),
            ("d", frame("You stop eating the food ration.--More--", turn=4)),
        )
        s.expect((" ", frame(MORE, turn=4)))
        self.assertIn("翻页", s.say("继续"))
        s.expect((" ", after), ("i", inventory(count=2)), (ESC, after))
        self.assertIn("打断", s.say("继续"))
        self.assertIsNone(s.game.meal_receipt)
        s.say("确定")

    def test_item_ranges_and_malformed_options(self):
        for span, valid in (
            ("ad-g", True),
            ("a-f", True),
            ("a-cd-f", True),
            ("d-", False),
            ("d-d", False),
            ("dD-d", False),
            ("ad-d", False),
            ("a-fd", False),
            ("D", False),
        ):
            self.assertEqual(
                meals.eligible(frame(f"What do you want to eat? [{span} or ?*]"), "d"),
                valid,
                span,
            )

    def test_read_only_floor(self):
        for effect in ("Satiated", "Hungry", "Weak"):
            s = meal(frame(effects=effect))
            s.game.ground_followups = True
            s.expect(
                (":", look("2 uncursed food rations", "a sack")), (" ", s.game.frame)
            )
            self.assertIn("口粮 × 2", s.say("看看脚下"))
            self.assertFalse(any(i["request"] for i in s.game.ground_info))
            self.assertIsNone(s.game.ground_snapshot)
            s.say("捡第一项")
            s.say("捡起口粮")
            self.assertIsNone(s.game.pending)
        for effect in (
            "Satiated Blind",
            "Hungry Hallu",
            "Fainting",
            "Blind",
            "Conf",
            "Stun",
        ):
            s = meal(frame(effects=effect))
            self.assertIn("特殊状态", s.say("看看脚下"))
            self.assertFalse(s.game.steps)
