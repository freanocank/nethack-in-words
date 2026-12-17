"""Scripted screens fail on any unplanned input, including a stale confirmation."""

import unittest

import pack_topup
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, bag, look, one, page
from experiments.round18.test_reuse import Session

REQUEST = "从脚下把背包里的苹果补到两个"


def session():
    s = Session()
    s.game.pack_goals = True
    return s


def carried(s, count=1):
    s.expect(
        ("i", page("Comestibles", "a - an apple") if count == 1 else bag(count)),
        (ESC, screen()),
    )


def offer(s):
    carried(s)
    s.expect((":", one("3 apples")))
    return s.say(REQUEST)


class TopUp(unittest.TestCase):
    def test_changed_pack_aborts_before_any_pickup(self):
        s = session()
        self.assertIn("背包 1 → 2 · 脚下 3 → 2", offer(s))
        self.assertEqual(s.game.pending["count"], 1)
        carried(s, 2)
        self.assertIn("数量有变化", s.say("确定"))
        self.assertIsNone(s.game.pending)
        s.say("确定")

    def test_changed_floor_invalidates_confirm_or_edit(self):
        for q in ("确定", "背包里补到三个"):
            s = session()
            offer(s)
            carried(s)
            s.expect((":", one("4 apples")))
            s.say(q)
            self.assertIsNone(s.game.pending)
            s.say("确定")

    def test_existing_or_insufficient_stock(self):
        s = session()
        carried(s, 2)
        self.assertIn("无需", s.say(REQUEST))
        self.assertIsNone(s.game.pending)
        carried(s)
        s.expect((":", one("an apple")))
        self.assertIn("还需 2", s.say(REQUEST.replace("两个", "三个")))
        self.assertIsNone(s.game.pending)

    def test_ambiguous_stacks(self):
        s = session()
        carried(s)
        s.expect((":", look("3 apples", "a blessed apple")), (" ", screen()))
        s.say(REQUEST)
        self.assertIsNone(s.game.pending)

    def test_movement_edit_discards_old_total(self):
        s = session()
        offer(s)
        s.say("改成两个")
        self.assertEqual(s.game.pending["count"], 2)
        self.assertNotIn("pack_projection", s.game.pending)
        self.assertNotIn("pack_goal", s.game.pending["intent"])
        s.say("取消")
        s.say("确定")

    def test_unsafe_changes_revoke_consent(self):
        for q in (
            "背包补到两份",
            "背包里补到两个橙子",
            "背包补到三个再吃",
            "从麻袋把背包补到三个",
        ):
            s = session()
            offer(s)
            s.say(q)
            self.assertIsNone(s.game.pending)
            s.say("确定")

    def test_after_picking_vs_move_amount(self):
        self.assertEqual(
            pack_topup.parse("捡完后我手头总共要有三份", "口粮"), ("口粮", 3, False)
        )
        self.assertFalse(pack_topup.parse("背包里总共要拿三份", "口粮"))

    def test_failing_or_uncertain_model(self):
        for p in (None, 0.599, float("nan"), 1.1):

            def predict(_):
                if p is None:
                    raise ValueError()
                return "total", p

            predict.threshold = 0.6
            s = session()
            s.game.pack_goal_filter = predict
            s.say("从地上捡点苹果，背包里一共要有三个")
            self.assertIsNone(s.game.pending)

    def test_keep_other_routes_and_reject_ambiguity(self):
        for text in (
            "从麻袋里把背包里的口粮补到两份",
            "把背包里的苹果放到地上凑够两个",
            "捡起两个苹果",
        ):
            self.assertIsNone(pack_topup.parse(text))
        for text in (
            "从脚下把背包里的苹果补到两个吗",
            "从地上的麻袋把背包里的苹果补到两个",
            "从地上捡两个苹果让背包凑够三个",
            "从脚下给背包补到3 0个苹果",
            "从地上把背包里苹果补到两个以上",
            "从地上把背包里苹果补到两个，确定",
        ):
            self.assertFalse(pack_topup.parse(text), text)
