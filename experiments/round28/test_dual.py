"""Separation, quantized scoring and read-only integration."""

import hashlib
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import howto
import key_help
from experiments.round23.evaluate import Trial
from experiments.round28 import data, model

HERE = Path(__file__).parent


class DualTests(unittest.TestCase):
    def test_disjoint(self):
        train, dev = data.splits()
        self.assertEqual(
            [sum(howto.live_candidate(t) for t, _ in rows) for rows in (train, dev)],
            [14017, 1225],
        )
        self.assertEqual(set(model.LABELS), set(key_help.GUIDE))
        seen = {data.earlier.key(t) for t, _ in train + dev}
        self.assertEqual(len(seen), len(train) + len(dev))
        for path in HERE.glob("*.tsv"):
            for line in path.read_text().splitlines():
                key = data.earlier.key(line.split("\t")[1])
                self.assertNotIn(key, seen)
                seen.add(key)

    def test_quantized_format(self):
        size = len(model.LABELS) + 1
        doc = dict(
            version=model.VERSION,
            labels=model.LABELS,
            cues=False,
            bias=[0.0] * size,
            scale=0.1,
            weights={"看": [100] + [0] * (size - 2) + [100]},
            cutoffs=dict(topic=0.5, scope=0.8, novel=0.99),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            path.write_text(json.dumps(doc))
            pred = model.load(path, mode="checked")
            self.assertEqual(pred("怎么看背包")[0], "inventory")
            self.assertEqual(pred("怎么查看脚下")[0], "none")
            for change in (
                dict(cues=1),
                dict(scale=0),
                dict(bias=[float("nan")] * size),
                dict(weights={"x": [128] * size}),
                dict(cutoffs=dict(topic=0.5, scope=-1, novel=0.99)),
            ):
                path.write_text(json.dumps(doc | change))
                with self.assertRaises(ValueError):
                    model.load(path)

    def test_independent_cutoffs(self):
        cuts = dict(scope=0.9, topic=0.5, novel=0.99)
        with patch.object(model, "read") as read:
            scores = read.return_value[0]
            read.return_value = (scores, cuts)
            pred = model.load(mode="checked")
            for c, s, want in (
                (0.99, 0.89, "none"),
                (0.49, 1, "none"),
                (0.5, 0.9, "drop"),
            ):
                scores.return_value = ("drop", c, s)
                self.assertEqual(pred("怎么放下口粮")[0], want)
            scores.return_value = ("drop", 0.98, 1)
            self.assertEqual(pred("怎么做")[0], "none")
            scores.return_value = ("drop", 0.99, 1)
            self.assertEqual(pred("怎么做")[0], "drop")
            self.assertEqual(pred("怎么上楼")[0], "none")

    @unittest.skipUnless(os.getenv("NH_GUIDE28") == "1", "requires local guide weights")
    def test_native_dispatch(self):
        report = json.loads((HERE / "training.json").read_text())
        for name, stamp in report.items():
            path = model.OUT.parent / name / model.WEIGHTS.name
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), stamp["sha256"]
            )
        trial = Trial()
        g = trial.game
        g.key_help = True
        g.guide = model.load(mode="checked")
        for t, keys in (
            ("怎么开我左下方那个门啊", ["o", "b"]),
            ("怎么把背包内一个物品的字母换掉", None),
            ("忘了捡东西是哪个操作了", [","]),
            ("怎么让角色自己找到上楼的楼梯", None),
            ("如何推开门口的石头", None),
            ("之前那局忘记存盘了怎么办呀", None),
        ):
            trial.say(t)
            self.assertEqual(g.key_tip and g.key_tip["keys"], keys, t)
            self.assertFalse(trial.keys)
            self.assertFalse(g.steps)
            self.assertIsNone(g.pending)
