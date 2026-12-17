"""A request may inspect stock, but it must not select a menu row."""

import unittest
from unittest.mock import Mock

import stock_request
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, page
from experiments.round18.test_reuse import Session


def game():
    s = Session()
    g = s.game
    g.direct_goals = g.stock_goals = g.transfer_previews = g.revisions = g.reserves = (
        g.portions
    ) = True
    return s


def pack(n=4, extra=()):
    return page(
        "Comestibles",
        f"d - {n} uncursed food rations",
        "Tools",
        "h - an empty uncursed sack",
        *extra,
    )


class Requests(unittest.TestCase):
    def test_preview_then_correct(self):
        s = game()
        g = s.game
        text = "麻袋里补到三份口粮"
        p = g.preview(text)
        self.assertEqual(p["stock_goal"], "随身麻袋 · 口粮补到 3")
        self.assertFalse(g.steps or g.pending)
        s.expect(("i", pack()), (ESC, screen()))
        s.say(text, preview_id=p["preview_id"])
        self.assertEqual(g.pending["projection"]["after"], [1, 3])
        self.assertEqual(g.pending["intent"]["count"], 3)
        s.say("改成留两份")
        self.assertNotIn("projection", g.pending)
        self.assertFalse(g.steps)
        s.say("取消")
        self.assertFalse(g.pending)

    def test_wrong_goal_or_source(self):
        for text in (
            "从地上给背包补到三份口粮",
            "把背包里的口粮补到三份",
            "从背包里放些口粮到地上，总共两份就行",
            "脚下的口粮补到两份，确认",
            "把地上的麻袋里的口粮补到两份",
            "从袋子里把背包里的口粮凑到三份还是五份",
            "脚下口粮补到三根",
            "地上补到三份口粮再吃掉",
            "从背包里把地上的口粮补到两份半",
            "从麻袋取口粮补到地上三份",
            "给我把麻袋里的口粮补到1 2份",
            "把口粮凑够三份放进左边的麻袋",
        ):
            with self.subTest(text=text):
                s = game()
                f = s.game.request_filter = Mock(
                    return_value=("total", 1), threshold=0.5
                )
                p = s.game.preview(text)
                self.assertEqual(p["prediction"]["op"], "unknown")
                self.assertFalse(s.game.steps or s.game.pending)
                f.assert_not_called()

    def test_goal_already_met_and_unavailable_food(self):
        for n in (2, 4, 10):
            s = game()
            s.expect(
                ("i", pack()),
                (ESC, screen()),
                (":", screen(message="You see here 4 food rations.")),
            )
            s.say(f"地上口粮凑够{n}份")
            self.assertFalse(s.game.pending)
            s.say("确定")
            self.assertFalse(s.game.pending)
        s = game()
        s.expect(("i", pack()), (ESC, screen()))
        s.say("麻袋里补到两个苹果")
        self.assertFalse(s.game.pending)

    def test_multiple_bags_and_stale_inventory(self):
        for inv, frame in (
            (pack(extra=("k - an uncursed bag of holding",)), screen()),
            (pack(), screen(turn=2)),
        ):
            s = game()
            s.expect(("i", inv), (ESC, frame))
            s.say("袋子里补到两份口粮")
            self.assertFalse(s.game.pending)

    def test_polite_end_and_read_only_review(self):
        s = game()
        text = "把脚下的口粮补到两份就行了"
        p = s.game.preview(text)
        self.assertEqual(p["stock_goal"], "脚下 · 口粮补到 2")
        s.say(text, preview_id=p["preview_id"], review_only=True)
        self.assertFalse(s.game.pending or s.game.steps)
        self.assertTrue(s.game.preview("背包里的口粮补到两份")["goal_error"])

    def test_classifier_refusal(self):
        for value in (
            TimeoutError(),
            ("total", 0.5),
            ("total", float("nan")),
            ("stop", 1.0),
        ):
            s = game()
            f = s.game.request_filter = Mock(side_effect=[value], threshold=0.99)
            s.say("我想把麻袋里的口粮补到三份")
            self.assertFalse(s.game.pending or s.game.steps)
            f.assert_called_once()

    def test_unrelated_requests_delegate(self):
        for text in (
            "把两份口粮放进麻袋",
            "从麻袋取一份口粮",
            "放下一份口粮",
            "身上留一份口粮，其余放进麻袋",
            "背包和地上一共有几份口粮",
        ):
            self.assertIsNone(stock_request.parse(text), text)
