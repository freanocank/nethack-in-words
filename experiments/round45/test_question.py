"""The scorer can approve only a literal, read-only request or produce a draft."""

import unittest
from unittest.mock import Mock

import queries
import stock_count
import stock_question
from experiments.round16.test_pile import Script, one
from experiments.round43.test_stock import EMPTY, session


class StockQuestion(unittest.TestCase):
    def test_scope_and_item_are_not_guessed(self):
        for text in (
            "查查脚下的麻袋有几份口粮",
            "脚边和地上有几个苹果",
            "地上的口粮和背包的苹果有多少",
            "谁让你去查地上的口粮有多少",
            "麻袋里拿几份口粮",
            "我身上比以前少了几份口粮",
            "箱子里和麻袋里一共有几份口粮",
            "脚下有几份被诅咒的口粮",
            "我有多少份口粮",
            "我身上的口粮有几份就吃几份",
        ):
            self.assertIsNone(stock_question.candidate(text), text)

    def test_read_count_then_follow_up(self):
        t = session(EMPTY)
        score = t.game.stock_filter = Mock(threshold=0.95, return_value=0.99)
        self.assertIn(
            "背包 × 2、随身麻袋 × 0", t.say("报个数，背包和麻袋里的苹果有几个")
        )
        t.expect((":", one("3 apples")))
        self.assertIn("脚下 × 3", t.say("那脚下呢"))
        score.assert_called_once()
        self.assertFalse(t.game.pending)

    def test_rejected_question_cannot_fall_through_to_adviser(self):
        for places in ("背包", "脚下", "麻袋和地上", "麻袋和背包跟地上"):
            t = Script()
            g = t.game
            g.stock_counts = g.pack_counts = True
            g.stock_filter = Mock(threshold=0.95, return_value=0.4)
            g.adviser = Mock()
            self.assertIn("没有查看", t.say(f"刚开局时{places}有几份口粮"))
            g.adviser.suggest.assert_not_called()
            (draft,) = stock_count.panel(g)["examples"]
            parsed = stock_count.request(draft) or queries.pack_count(draft)
            self.assertEqual(parsed["target"], "口粮")
            self.assertFalse(g.steps or g.pending or g.stock_focus)

    def test_existing_requests_skip_the_new_scorer(self):
        t = session(EMPTY)
        score = t.game.stock_filter = Mock()
        self.assertIn("合计 × 2", t.say("背包和麻袋里有几个苹果"))
        score.assert_not_called()
