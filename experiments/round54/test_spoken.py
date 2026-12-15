import unittest

import spoken_actions as actions
from experiments.round15.test_guard import screen
from experiments.round18.test_reuse import Session
from study import Clock


class Spoken(unittest.TestCase):
    def test_wait_needs_fresh_confirmation(self):
        t = Session()
        t.game.spoken_commands = True
        text = "咱就原地待上一个回合吧"
        p = t.game.preview(text)
        self.assertEqual(p["prediction"], dict(op="wait", count=1))
        t.say(text, preview_id=p["preview_id"])
        self.assertEqual(t.game.pending["type"], "confirm")
        t.say("取消")
        self.assertFalse(t.game.pending)
        t.say(text)
        t.expect((".", screen(turn=2)))
        t.say("确定")
        self.assertEqual(t.game.frame.stats["turn"], 2)
        t.say("确定")

    def test_source_quantity_and_direction(self):
        for text, op, item, count in (
            ("帮我把两份口粮放到脚边吧", "drop_some", "口粮", 2),
            ("麻烦从麻袋里掏出三份口粮来", "retrieve_some", "口粮", 3),
            ("替我将两根香蕉装进麻袋", "stash_some", "香蕉", 2),
            ("脚下捡一个苹果", "pickup_some", "苹果", 1),
        ):
            with self.subTest(text=text):
                a = actions.recover(text, dict(op="unsafe"), Clock(), None)
                self.assertEqual((a["op"], a["target"], a["count"]), (op, item, count))
        for text in (
            "把两张口粮存到麻袋",
            "从麻袋里放一个苹果",
            "帮我捡起两份压缩口粮",
            "将两个苹果和一个橙子放地上",
            "从麻袋里拿两份口粮还是一份",
            "帮我在这儿等二十一轮",
            "咱等两三轮",
            "帮我把一个苹果放在地上再捡起",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    actions.recover(text, dict(op="unknown"), Clock(), None)
                )

    def test_reject_quoted_or_ambiguous_legacy_predictions(self):
        for text, plan in (
            ("有人提议在这里搜三次", dict(op="search", count=3)),
            ("我已经脱掉了皮甲", dict(op="takeoff", target="皮甲")),
            ("软呢帽和皮帽挑一个戴", dict(op="wear", target="皮帽")),
            ("把两张口粮塞进麻袋", dict(op="stash_some", target="口粮", count=2)),
            ("等到第六回合", dict(op="wait", count=6)),
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    actions.recover(text, plan, Clock(), None), dict(op="unsafe")
                )
        self.assertIsNone(
            actions.recover(
                "搜三次，有怪就停",
                dict(op="search", count=3, watch=True),
                Clock(),
                None,
            )
        )

    def test_equipment_and_classifier_disagreement(self):
        a = actions.recover(
            "现在把软呢帽给我戴回去吧",
            dict(op="takeoff", target="软呢帽"),
            Clock(),
            None,
        )
        self.assertEqual(a["op"], "wear")

        def wrong(_):
            return "drop_some", 1

        wrong.threshold = 0.85
        self.assertIsNone(
            actions.recover("帮我从麻袋里掏一份口粮", dict(op="unsafe"), Clock(), wrong)
        )
        self.assertIsNone(
            actions.recover(
                "帮我从麻袋里掏一份口粮",
                dict(op="unsafe", followup=True),
                Clock(),
                None,
            )
        )
