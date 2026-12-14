"""Read-only behavior, split separation and optional local export checks."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

import howto
import key_help
from experiments.round5.data import digest
from experiments.round23.evaluate import Trial
from experiments.round27 import data, head


class GuideTests(unittest.TestCase):
    def test_data(self):
        train, dev = data.contrasts()
        self.assertEqual((len(train), len(dev)), (6234, 838))
        self.assertEqual(set(head.LABELS[1:]), set(key_help.GUIDE))
        seen = {data.key(t) for t, _ in train + dev}
        self.assertEqual(len(seen), len(train) + len(dev))
        for path in Path(__file__).parent.glob("*.tsv"):
            for line in path.read_text().splitlines():
                text = data.key(line.split("\t")[1])
                self.assertNotIn(text, seen)
                seen.add(text)

    def setUp(self):
        self.t = Trial()
        self.g = self.t.game
        self.g.key_help = True
        self.model = Mock(kind="test", threshold=0.9, return_value=("drop", 0.99))
        self.g.guide = howto.consensus(self.model)

    def tearDown(self):
        self.assertEqual(self.t.keys, [])
        self.assertFalse(self.g.steps)

    def test_conflict_abstains_despite_confidence(self):
        self.model.return_value = ("eat", 1.0)
        self.t.say("想放下一份干粮要用什么命令")
        self.model.assert_called_once()
        self.assertIsNone(self.g.key_tip)
        self.assertIsNone(self.g.pending)

    def test_low_score_bad_class_or_exception_is_read_only(self):
        for result in [
            ("drop", 0.799),
            ("drop", float("nan")),
            ("save", 0.99),
            ("move", 1.0),
            ("unknown", 1),
        ]:
            self.model.return_value = result
            self.t.say("怎么放下背包里的东西")
            self.assertIsNone(self.g.key_tip)
            self.assertEqual(self.g.intent["op"], "help")
        self.model.side_effect = RuntimeError()
        self.t.say("怎么放下背包里的东西")
        self.assertEqual(self.g.intent.get("error"), "RuntimeError")

    def test_preview_only_scores_once(self):
        text = "如何丢掉这块口粮"
        p = self.g.preview(text)
        self.assertEqual(p["prediction"], {"op": "help"})
        self.t.say(text, preview_id=p["preview_id"])
        self.model.assert_called_once_with(text)
        self.assertEqual(self.g.key_tip["keys"], ["d", "物品字母"])
        self.assertIsNone(self.g.pending)

    def test_explicit_keys_and_routes_keep_precedence(self):
        self.t.say("卸点重量，丢东西按啥")
        self.assertEqual(self.g.key_tip["keys"], ["d", "物品字母"])
        self.t.say("开右边的门按什么键")
        self.assertEqual(self.g.key_tip["keys"], ["o", "l"])
        self.t.say("到金币怎么走")
        self.assertEqual(self.g.intent["op"], "path")
        self.assertIsNone(self.g.key_tip)
        self.model.assert_not_called()

    def test_pending_and_menu(self):
        pending = self.g.pending = {"type": "confirm", "intent": {"op": "save"}}
        self.assertEqual(self.t.say("教我怎么存档"), key_help.BUSY)
        self.assertIs(self.g.pending, pending)
        self.g.pending = None
        from experiments.round16.test_pile import menu

        self.g.frame = menu()
        self.assertEqual(self.t.say("怎样才能吃东西"), key_help.BUSY)
        self.model.assert_not_called()

    def test_route_and_multiple_requests_not_topics(self):
        for text in (
            "帮我捡起苹果",
            "打开左边的门",
            "到金币怎么走",
            "我知道怎么保存了",
            "先捡再吃怎么操作",
            "问的是怎么开门",
            "如何关闭自动拾取",
        ):
            self.assertFalse(howto.live_candidate(text), text)

    @unittest.skipUnless(os.getenv("NH_GUIDE") == "1", "requires local guide weights")
    def test_export_and_examples(self):
        training = json.loads(Path(__file__).with_name("training.json").read_text())
        for name in ("char", "topic", "contrast", "mini"):
            self.assertEqual(
                digest(head.OUT / f"{name}.json"), training[name]["sha256"]
            )
        self.g.guide = howto.consensus(head.load("contrast"))
        for text, keys in (
            ("西南方向迈一步要输啥？", ["b"]),
            ("怎么把右上这个门打开呀", ["o", "u"]),
            ("说一下存盘怎么弄，我自己来", ["S"]),
        ):
            self.t.say(text)
            self.assertEqual(self.g.key_tip["keys"], keys)
            self.assertIsNone(self.g.pending)
