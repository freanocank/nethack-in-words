"""Coverage for the two frames of reference and the independent CPU export."""

import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import howto
import key_help
from experiments.round23.evaluate import Trial
from experiments.round29 import data, model, positions

HERE = Path(__file__).parent
SIDES = {
    "北": ("k", "j"),
    "南": ("j", "k"),
    "西": ("h", "l"),
    "东": ("l", "h"),
    "西北": ("y", "n"),
    "东南": ("n", "y"),
    "东北": ("u", "b"),
    "西南": ("b", "u"),
}


class ContextTests(unittest.TestCase):
    def test_separation(self):
        train, dev = data.splits()
        self.assertEqual(
            [sum(howto.live_candidate(t) for t, _ in rows) for rows in (train, dev)],
            [36989, 2024],
        )
        seen = {data.key(t) for t, _ in train + dev}
        self.assertEqual(len(seen), len(train) + len(dev))
        for path in HERE.glob("*.tsv"):
            for line in path.read_text().splitlines():
                key = data.key(line.split("\t")[1])
                self.assertNotIn(key, seen)
                seen.add(key)

    def test_background(self):
        for lead in (
            "如果向右走了",
            "他往右走了",
            "我说过往右走了",
            "别往右了",
            "我想往右走",
        ):
            text = lead + "，怎么往左走"
            self.assertEqual(model.focus(text), text)
        self.assertEqual(model.focus("刚往左走了，怎样往右走一格"), "怎样往右走一格")

    def test_bad_limits(self):
        for bad in [None, False, 0, 1.2, float("nan")]:
            with self.assertRaises(ValueError):
                model.load(limits=dict(topic=bad, scope=0.7, novel=0.95))

    def test_counts(self):
        self.assertFalse(model.unavailable("怪离我两格，咋在原地等一回合", "wait"))
        self.assertTrue(model.unavailable("怎么往右走两格", "move"))
        self.assertTrue(model.unavailable("怎样等15个回合", "wait"))
        self.assertTrue(model.unavailable("光标如何复位", "glance"))

    def test_perspective(self):
        t = Trial()
        t.game.key_help = True
        t.game.guide = positions.bind(howto.rules)
        for side, (forward, back) in SIDES.items():
            for sep in ("，", "", ",", "。"):
                for action, key in (("开门", "o"), ("关门", "c")):
                    for lead, expected in (
                        ("我站在门的" + side + "面", back),
                        ("门在我的" + side + "面", forward),
                    ):
                        text = lead + sep + action + "按哪个键。"
                        t.say(text)
                        self.assertEqual(
                            (t.game.key_tip or {}).get("keys"), [key, expected], text
                        )
                        self.assertFalse(t.keys)
                        self.assertIsNone(t.game.pending)
        for text in (
            "我站在门东面，往东开门按哪个键",
            "我在门下方，怎么向下开门",
            "我可能在门上边，开门按什么键",
            "我在门东边三格，关门按哪个键",
        ):
            t.say(text)
            self.assertIsNone(t.game.key_tip, text)
            self.assertFalse(t.keys)

    def test_original_explicit_query_is_unchanged(self):
        text = "我在门右边，开门按哪个键"
        before = key_help.parse(text)
        self.assertEqual(positions.corrected(text, before)["key_direction"], "w")
        self.assertEqual(before, key_help.parse(text))

    @unittest.skipUnless(os.getenv("NH_GUIDE29") == "1", "requires local guide weights")
    def test_export(self):
        record = json.loads((HERE / "training.json").read_text())
        self.assertEqual(
            hashlib.sha256(model.WEIGHTS.read_bytes()).hexdigest(), record["sha256"]
        )
        self.assertEqual(json.loads(model.LIMITS.read_bytes()), record["policy"])
        with patch.object(model.old, "read", wraps=model.old.read) as reader:
            guide = positions.load()
            reader.assert_called_once_with(model.WEIGHTS)
        trial = Trial()
        g = trial.game
        g.key_help = True
        g.guide = guide
        for text, keys in (
            ("我就在门的右下方，要怎么开门", ["o", "y"]),
            ("我从北面过来了，现在朝西挪一步怎么操作", ["h"]),
            ("原地等的时候想快点过去，怎么一次等十轮啊", None),
            ("我在门左上方，朝东北关这扇门按什么键", None),
        ):
            trial.say(text)
            self.assertEqual(g.key_tip and g.key_tip["keys"], keys, text)
            self.assertFalse(g.steps)
            self.assertFalse(trial.keys)
            self.assertIsNone(g.pending)
