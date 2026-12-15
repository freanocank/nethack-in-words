"""Projection does not authorize a transfer or silently treat unknown stock as zero."""

import unittest
from unittest.mock import Mock

import dialogue
import inventory
import transfer_preview as preview
from experiments.round15.test_guard import screen
from experiments.round18.test_reuse import Session


def start(op="drop_some", count=1):
    s = Session()
    g = s.game
    g.transfer_previews = g.portions = g.reserves = g.revisions = True
    g.items = inventory.parse_inventory(
        "Comestibles\n d - 5 uncursed food rations\nTools\n h - an empty uncursed sack\n (end)"
    )
    g.ask(
        "confirm",
        dict(
            op=op,
            count=count,
            expected=g.items[0].copy(),
            target="口粮",
            bag=g.items[1].copy(),
        ),
    )
    return s


class Projection(unittest.TestCase):
    def test_prior_stock_and_revision(self):
        s = start("drop_keep", 2)
        g = s.game
        old = g.pending["intent"].copy()
        s.expect((":", screen(message="You see here 2 food rations.")))
        s.say(preview.BUTTON)
        self.assertEqual(old, g.pending["intent"])
        self.assertEqual(
            dialogue.panel(g)["projection"],
            dict(places="PF", before=[5, 2], after=[2, 5], target="口粮", moved=3),
        )
        s.say("多留一份")
        self.assertNotIn("projection", g.pending)
        self.assertEqual(g.pending["intent"]["count"], 3)
        self.assertTrue(dialogue.panel(g)["can_preview"])
        s.say("取消")
        self.assertFalse(g.pending)
        s.say("确定")
        self.assertFalse(g.pending)

    def test_verified_empty_sack_and_reversal(self):
        s = start("stash_some", 2)
        g = s.game
        s.say("麻袋里有几份")
        self.assertEqual(g.pending["projection"]["after"], [3, 2])
        s.say("改成留两份")
        self.assertNotIn("projection", g.pending)
        s.say(preview.BUTTON)
        self.assertEqual(g.pending["projection"]["after"], [2, 3])
        self.assertFalse(g.steps)

    def test_unknown_destination_or_changed_game(self):
        for f in (
            screen(message="There is something here."),
            screen(turn=2, message="You see no objects here."),
        ):
            s = start()
            s.expect((":", f))
            self.assertEqual(s.say(preview.BUTTON), preview.FAILED)
            self.assertFalse(s.game.pending)

    def test_unverified_bag(self):
        s = start("stash_some")
        s.game.items[1]["raw"] = "an uncursed sack containing 2 items"
        self.assertEqual(s.say(preview.BUTTON), preview.FAILED)
        self.assertFalse(s.game.pending)

    def test_scope_before_model(self):
        for text in (
            "装完地上有多少份",
            "放进去会有几颗",
            "袋里有多少苹果",
            "确定，看看还剩几份",
            "如果改成三份剩下多少",
            "先装进去再算一下还剩几份",
            "存完几个回合",
            "存完后是多少回合",
            "有多少份口粮就存多少份",
            "先存完看看效果",
            "要是把口粮都取出还剩多少",
        ):
            s = start("stash_some")
            g = s.game
            g.preview_filter = Mock(return_value=("forecast", 1.0), threshold=0.9)
            s.say(text)
            self.assertFalse(g.pending, text)
            g.preview_filter.assert_not_called()

    def test_inference_unavailable(self):
        s = start("stash_some")
        s.game.preview_filter = Mock(side_effect=TimeoutError)
        s.say("存好之后会剩多少份呢")
        s.game.preview_filter.assert_called_once()
        self.assertFalse(s.game.pending)
        self.assertFalse(s.game.steps)

    def test_classifier_rejection(self):
        for value in (("stop", 1.0), ("forecast", float("nan")), ("forecast", 0.6)):
            s = start("stash_some")
            g = s.game
            g.preview_filter = Mock(return_value=value, threshold=0.9)
            s.say("我想知道存完会剩多少份")
            g.preview_filter.assert_called_once()
            self.assertFalse(g.pending)
