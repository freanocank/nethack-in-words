"""Proposal-only tests with and without a deliberately overconfident head."""

import unittest

from experiments.round17.test_dialogue import pending


def model(index=1, role="move", score=1.0):
    def predict(_):
        return index, role, score

    predict.threshold = 0.925
    return predict


def propose(text, head=None, old=4):
    s = pending(old)
    g = s.game
    g.ground_roles = True
    g.ground_slot_filter = head
    before = g.frame.snapshot()
    g.steps = []
    s.say(text)
    if g.steps or before != g.frame.snapshot():
        raise AssertionError("An edit must never touch the TTY")
    return g


class Numerals(unittest.TestCase):
    def test_check_both_amounts(self):
        for text, n in (
            ("拿走两个，地上留六个", 2),
            ("留三个，另外五个带上", 5),
            ("加两个，总共拿六个", 6),
            ("少拿一个，最后拿三个", 3),
            ("我刚才要四个，现在只拿两个", 2),
            ("四个里面扣掉两个", 2),
            ("地上八个，就拿三个", 3),
            ("从这堆八个里面拿俩", 2),
            ("不是要四个，我要六个", 6),
        ):
            with self.subTest(text=text):
                g = propose(text)
                self.assertEqual((g.pending or {}).get("count"), n)
                self.assertEqual(g.pending["item"].noun, "苹果")
                self.assertFalse(g.intent.get("slot_model"))

    def test_bad_bases_and_repairs(self):
        for text in (
            "原来四个，现在加到两个",
            "之前拿了四个再拿两个",
            "刚才捡了四个再加一个",
            "刚说五个，改成拿两个",
            "脚下共六个，拿两个",
            "刚才四个，减到五个",
            "地上七个，我只拿两个",
            "捡三个，另外六个留地上",
            "拿八个再拿俩",
            "拿四个，地上留三个",
            "把七个旧数改成三个",
            "少拿一个，改成拿五个",
            "加俩，合计八个",
            "说的四个改成两根",
            "原来五个，现在减两个",
        ):
            for head in (None, model(), model(1, "less"), model(1, "more")):
                g = propose(text, head)
                self.assertIsNone(g.pending, text)

    def test_no_unaccounted_qualifiers(self):
        for text in (
            "四个改成留两个给自己",
            "包中的四个改成两个",
            "门外那四个再加两个",
            "朋友说四个改成六个",
            "我说的不是四个改成两个",
            "我定的五个不对改成两个",
            "聊天里说的是四个再加两个",
            "我听你说把四个改成一个",
            "我从来没叫你四个再多拿一个",
            "四个没错，地上再留两个好了",
            "地上八个，给我留三个",
            "四个改成两个，再拿钥匙",
            "四个改成两个，如果安全",
            "要是四个改成两个呢",
            "四个改成两个会超重吗",
            "四个还是两个",
            "明天把四个改成两个",
            "四个改成两个月",
            "这堆只有五个，捡两个",
            "门里有四个再拿俩",
            "四个改成三个以后北上",
        ):
            for role in ("move", "keep", "more", "less"):
                g = propose(text, model(1, role))
                self.assertIsNone(g.pending, text)

    def test_confident_head_is_not_the_authority(self):
        for p in (
            model(-1),
            model(2),
            model("1"),
            model(True),
            model(1, "all"),
            model(1, "stop"),
            model(1, "more"),
            model(1, "less"),
            model(0, "move"),
            model(score=0.9),
            model(score=1.1),
            model(score=float("nan")),
        ):
            g = propose("前面说四个有点少，还是拿六个吧", p)
            self.assertIsNone(g.pending)
        for head in (model(1, "move"), model(1, "more"), model(1, "keep")):
            self.assertIsNone(propose("前面说五个有点少，还是拿六个吧", head).pending)

    def test_index_and_operation(self):
        for text, i, role, n in (
            ("前面说四个有点少，还是拿六个吧", 1, "move", 6),
            ("改到一个吧，刚才说的是四个", 0, "move", 1),
            ("地上有八个，帮我留两个", 1, "keep", 6),
            ("比原来的四个少拿一个", 1, "less", 3),
            ("比原来的四个多拿一个", 1, "more", 5),
        ):
            with self.subTest(text=text):
                g = propose(text, model(i, role))
                self.assertEqual((g.pending or {}).get("count"), n)
                self.assertTrue(g.intent["slot_model"])
                self.assertEqual(g.intent["edit"], role)

    def test_broken_head_fails_closed(self):
        def fail(_):
            raise RuntimeError

        g = propose("前面说四个有点少，还是拿六个吧", fail)
        self.assertIsNone(g.pending)
        self.assertEqual(g.intent["error"], "RuntimeError")

    def test_old_default(self):
        s = pending()
        s.game.ground_slot_filter = model()
        s.say("前面说四个有点少，还是拿六个吧")
        self.assertIsNone(s.game.pending)
