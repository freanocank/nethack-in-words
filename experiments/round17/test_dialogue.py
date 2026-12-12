"""Ensure a displayed ordinal and an edit can only change a pending proposal."""

import math
import unittest

import ground_dialogue as d
import ground_pickup as pile
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import Script, look, PILE
from study import Clock

ROWS = ("8 apples", "a key", "a sack")


def session():
    s = Script()
    g = s.game
    g.ground_followups = True
    g.dialogue_mode = True
    g.routes = True
    g.revision = "test"
    return s


def pending(n=4, rows=ROWS):
    s = session()
    s.offer("捡起" + str(n) + "个苹果", rows=rows)
    if not s.game.pending:
        raise AssertionError("No proposal")
    return s


class Ordered(unittest.TestCase):
    def test_sequence(self):
        s = session()
        s.expect((":", look(*ROWS)), (" ", screen()))
        self.assertIn("1. 苹果 × 8", s.say("看看脚下"))
        preview = s.game.preview("第一项只捡两个")
        self.assertTrue(preview["followup"])
        self.assertEqual(preview["prediction"]["count"], 2)
        s.offer("第一项只捡两个", rows=ROWS)
        self.assertIsNone(s.game.ground_snapshot)
        for text, n in (
            ("多拿一个", 3),
            ("全拿", 8),
            ("少拿一个", 7),
            ("地上留三个", 5),
            ("只拿两个", 2),
        ):
            s.say(text)
            self.assertEqual(s.game.pending["count"], n)
            self.assertEqual(s.game.pending["item"].noun, "苹果")
        s.say("取消")
        self.assertIsNone(s.game.pending)
        s.say("确定")

    def test_order_must_be_rechecked(self):
        s = session()
        s.game.ground_snapshot = (d.stamp(s.game.frame), ROWS)
        s.expect((":", look(*ROWS[::-1])), (" ", screen()))
        self.assertIn("停止", s.say("捡第二项"))
        self.assertIsNone(s.game.pending)

    def test_specific_ordinal_only(self):
        f = screen()
        for text, n in (
            ("捡编号三", 3),
            ("把第２行那把钥匙拿走", 2),
            ("最后一项我拿走", 3),
            ("头一项只捡走两个", 1),
        ):
            self.assertEqual(d.selection(text, (d.stamp(f), ROWS), f)["list_index"], n)
        for text in (
            "捡第一项和第三项",
            "拿走第二个的苹果",
            "捡第五行",
            "捡第零个",
            "捡起第一项两三个",
            "拿第一项前面那只",
            "别捡第三项",
            "从麻袋里拿第一项",
            "捡第1项里的九个",
            "第一项拿两个全拿",
            "第一项捡3个吗",
            "捡第一个或第二个",
            "清单上一个拿走",
            "拿第三行然后往北走",
        ):
            self.assertFalse(
                (d.selection(text, (d.stamp(f), ROWS), f) or {}).get("ground"), text
            )

    def test_no_list_and_same_noun(self):
        s = session()
        self.assertIn("先", s.say("捡第二行"))
        for rows in (
            ("5 apples", "an apple"),
            ("an apple (for sale, 2 zorkmids)", "a key"),
        ):
            s.game.ground_snapshot = (d.stamp(s.game.frame), rows)
            self.assertFalse(s.game.understand("拿走第一项", Clock())[0].get("ground"))
        s.game.ground_snapshot = (("different", ()), ROWS)
        self.assertFalse(s.game.understand("拿走第一项", Clock())[0].get("ground"))
        self.assertFalse(s.game.recognize("捡第一项", Clock())[0].get("ground"))


class Corrections(unittest.TestCase):
    def test_scaled_exact(self):
        for text, n in (
            ("地上这一堆拿一半", 4),
            ("这堆的四分之一", 2),
            ("数量砍半", 2),
            ("把准备捡的数量翻倍", 8),
            ("从四个加到七个", 7),
            ("4个减到1个", 1),
            ("再加两个，凑够六个", 6),
            ("留五个，另外三个我要", 3),
        ):
            with self.subTest(text=text):
                s = pending()
                s.say(text)
                self.assertEqual(s.game.pending["count"], n)

    def test_ambiguous_clears(self):
        for text in (
            "等下再加一个",
            "等会儿，减一个",
            "等一下再拿一个",
            "晚点加两个",
            "改成两三个",
            "一两个",
            "我想吃三个",
            "少拿四个",
            "多拿五个",
            "改成钥匙",
            "第一个",
            "先看看",
            "确定拿五个",
            "捡两个，吃掉一个",
            "全拿吗",
            "换成六个，哦不",
            "地上留0个",
            "四个加到三个",
            "从三个改成两个",
            "加两个凑够七个",
            "地上这一堆的三分之一",
            "地上这六个的一半",
            "一半",
            "留四个，另外三个我要",
            "拿够三个就回去",
            "刚才我拿走一个",
            "确认",
        ):
            s = pending()
            s.say(text)
            self.assertIsNone(s.game.pending, text)
            s.say("确定")
        s = pending(3)
        s.say("数量砍半")
        self.assertIsNone(s.game.pending)

    def test_quantity_ownership_and_unit_survive_prefixes(self):
        def accept(_):
            return "move", 1.0

        accept.threshold = 0.6
        for text in (
            "给自己留两个苹果",
            "我只剩两个苹果",
            "我现在就剩三个了",
            "换成一把",
            "再拿一袋苹果",
            "减到六个",
            "加到两个",
            "这里就一个苹果",
            "再给我留俩苹果",
            "只剩下三个了",
            "地上还剩两个",
        ):
            s = pending()
            s.game.ground_edit_filter = accept
            s.say(text)
            self.assertIsNone(s.game.pending, text)
            self.assertFalse(s.game.intent.get("ground_edit_model"), text)
        f = screen()
        for text in ("捡第一项的两袋苹果", "只捡第一个苹果"):
            self.assertFalse(
                d.selection(text, (d.stamp(f), ROWS), f).get("ground"), text
            )

    def test_stale_binding(self):
        for k, v in (
            ("count", 1),
            ("item", pile.stack("a key")),
            ("rows", PILE),
            ("pets", ((1, 1),)),
        ):
            s = pending()
            s.game.pending[k] = v
            s.say("改成两个")
            self.assertIsNone(s.game.pending, k)

    def test_model_cannot_invent_amount_or_submit(self):
        for kind, score, expected in (
            ("stop", 1, None),
            ("move", 0.5, None),
            ("move", math.nan, None),
            ("move", 1.1, None),
            ("all", 1, None),
            ("move", 0.9, 3),
        ):
            s = pending()

            def predict(text):
                return kind, score

            predict.threshold = 0.6
            s.game.ground_edit_filter = predict
            s.say("数量填三就行")
            self.assertEqual((s.game.pending or {}).get("count"), expected)
        for text in (
            "吃一个",
            "不拿两个",
            "改成三个吗",
            "改捡另一堆",
            "我有三个",
            "别加两个",
            "留两个钥匙",
            "拿一半",
            "改成0个",
        ):
            s = pending()
            s.game.ground_edit_filter = predict
            s.say(text)
            self.assertIsNone(s.game.pending, text)
            self.assertFalse(s.game.intent.get("ground_edit_model"))

    def test_exception_cancels(self):
        s = pending()

        def fail(_):
            raise OSError

        s.game.ground_edit_filter = fail
        s.say("数量填三就行")
        self.assertEqual(s.game.intent["error"], "OSError")
        self.assertIsNone(s.game.pending)

    def test_disabled(self):
        s = pending()
        s.game.ground_followups = False
        s.say("改成两个")
        self.assertIsNone(s.game.pending)
