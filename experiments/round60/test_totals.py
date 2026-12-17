"""Target the destination, never assume the destination starts empty."""

import unittest
from unittest.mock import Mock

import dialogue
from experiments.round15.test_guard import screen
from experiments.round59.test_preview import start


def pending(action="stash_some", n=1):
    s = start(action, n)
    s.game.stock_goals = True
    return s


class StockGoals(unittest.TestCase):
    def test_existing_destination_and_keep_proposal(self):
        s = pending("drop_keep", 4)
        s.expect((":", screen(message="You see here 2 food rations.")))
        s.say("地上补到五份")
        self.assertEqual(s.game.pending["intent"]["op"], "drop_some")
        self.assertEqual(s.game.pending["intent"]["count"], 3)
        self.assertEqual(dialogue.panel(s.game)["projection"]["after"], [2, 5])
        s.say("改成留一份")
        self.assertNotIn("projection", s.game.pending)
        self.assertEqual(s.game.pending["intent"]["op"], "drop_keep")

    def test_verified_empty_and_unchanged_move(self):
        s = pending()
        s.say("麻袋里凑够一份")
        self.assertEqual(s.game.pending["projection"]["after"], [4, 1])
        s.say("麻袋里补到5份")
        self.assertEqual(s.game.pending["projection"]["after"], [0, 5])
        s.say("取消")
        self.assertFalse(s.game.pending)
        self.assertFalse(s.game.steps)

    def test_bounds_and_unknown_floor(self):
        for n in ("一", "两", "八"):
            s = pending("drop_some")
            s.expect((":", screen(message="You see here 2 food rations.")))
            reply = s.say(f"脚下补到{n}份")
            self.assertIn("已有 2", reply)
            self.assertFalse(s.game.pending)
            s.say("确定")
            self.assertFalse(s.game.pending)
        s = pending("drop_some")
        s.expect((":", screen(message="There is something here.")))
        self.assertIn("没能核实", s.say("脚下补到三份"))
        self.assertFalse(s.game.pending)

    def test_reject_without_model(self):
        for text in (
            "麻袋里补到三份苹果",
            "麻袋里补到三根",
            "麻袋里补到三份？",
            "麻袋里一共有三份",
            "麻袋里现在总共有三份",
            "袋子里至少要有三份",
            "身上补到三份",
            "袋内还差三份",
            "袋里要补到三份还是四份",
            "麻袋里补到三份，确定",
            "麻袋里补到三份再放到地上",
            "地上的麻袋里凑够三份",
            "麻袋里补到1 2份",
            "麻袋里补到21份",
            "麻袋里总共再加三份",
            "麻袋里加上三份",
            "袋里一共要加上三份",
        ):
            with self.subTest(text=text):
                s = pending()
                f = s.game.total_filter = Mock(
                    return_value=("total", 1.0), threshold=0.5
                )
                s.say(text)
                self.assertFalse(s.game.pending)
                f.assert_not_called()

    def test_model_failure_or_abstention(self):
        for value in (
            ("stop", 1.0),
            ("total", 0.8),
            ("total", float("nan")),
            TimeoutError(),
        ):
            s = pending()
            f = s.game.total_filter = Mock(side_effect=[value], threshold=0.9)
            s.say("麻袋里最后要有三份")
            f.assert_called_once()
            self.assertFalse(s.game.pending)
            self.assertFalse(s.game.steps)

    def test_prior_move_and_preview_remain_available(self):
        s = pending()
        s.say("总共存两份")
        self.assertEqual(s.game.pending["intent"]["count"], 2)
        s.say("麻袋里一共有几份")
        self.assertEqual(s.game.pending["projection"]["after"], [3, 2])
        s.say("袋里补到四份")
        self.assertEqual(s.game.pending["projection"]["after"], [1, 4])
