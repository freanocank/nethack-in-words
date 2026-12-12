"""Independent tests for the stdlib classifier. No game, saved session or external corpus."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from experiments.round10 import micro, train


class CorpusTests(unittest.TestCase):
    def test_classes_and_disjoint_surfaces(self):
        splits = train.generate()
        self.assertEqual(splits, train.generate())
        strings, shapes = set(), set()
        for rows, count in zip(splits, (1800, 300)):
            self.assertEqual(
                Counter(r["kind"] for r in rows), {"keep": count, "move": count, "stop": 2 * count}
            )
            for kind in micro.CLASSES:
                self.assertEqual({r["prior"]["op"] for r in rows if r["kind"] == kind}, micro.OPS)
            for row in rows:
                text = micro.PUNCTUATION.sub("", row["text"])
                shape = micro.surface(row["text"], row["prior"]["target"])
                self.assertNotIn(text, strings)
                self.assertNotIn(shape, shapes)
                strings.add(text)
                shapes.add(shape)
        self.assertTrue(set(dict(train.TRAIN)).isdisjoint(dict(train.DEV)))

    def test_masks_preserve_quantity_position(self):
        self.assertEqual(micro.surface("留２块石头。", "石头"), micro.surface("留五枚金币", "金币"))
        self.assertNotEqual(micro.surface("留五枚金币", "金币"), micro.surface("五枚金币留下", "金币"))

    def test_calibration_penalizes_both_false_starts_and_reversed_units(self):
        cut, grid = train.calibrate([("move", "move", 0.91), ("stop", "keep", 0.71), ("keep", "move", 0.79)])
        self.assertEqual(grid[0.5], dict(hits=1, wrong=2, false_accept=1, benefit=-9))
        self.assertEqual(cut, 0.9)
        self.assertEqual(grid[cut]["benefit"], 1)

    def test_large_logits_remain_finite(self):
        for a, b in ((9000, -8000), (8000, 9000), (-8000, -9000), (8000, 8000)):
            probs = micro.probabilities(a, b)
            self.assertAlmostEqual(sum(probs), 1.0)
            self.assertTrue(all(0 <= x <= 1 for x in probs))


class ClassifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        micro.OUT.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=micro.OUT)
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.report = train.train(cls.root)
        cls.classify = staticmethod(micro.load(cls.root / "micro.json"))

    def test_retraining(self):
        repeated = train.train(self.root / "copy")
        for key in ("sha256", "dev_grid", "threshold", "epoch"):
            self.assertEqual(self.report[key], repeated[key])
        self.assertEqual(self.classify.threshold, self.report["threshold"])
        self.assertLess(self.report["bytes"], 300_000)
        selected = self.report["dev_grid"][self.report["threshold"]]
        self.assertGreaterEqual(selected["hits"], 400)
        self.assertEqual(selected["wrong"], 0)

    def test_unit_changes_with_context(self):
        for op in micro.OPS:
            prior = dict(op=op, count=1, target="石头")
            for text in ("３", "改成三块"):
                kind, score = self.classify(text, prior)
                self.assertEqual(kind, "keep" if op.endswith("_keep") else "move", op)
                self.assertGreaterEqual(score, self.classify.threshold, op)
            self.assertEqual(self.classify("改成留三块", prior)[0], "keep")
        for op, phrase in (("stash", "等下，装三块"), ("retrieve", "给我拿回三个"), ("drop", "这次只丢三块")):
            kind, score = self.classify(phrase, dict(op=op + "_keep", count=2, target="石头"))
            self.assertEqual(kind, "move")
            self.assertGreaterEqual(score, self.classify.threshold)

    def test_rejections(self):
        prior = dict(op="stash_some", count=2, target="石头")
        for text in (None, "", "先等等", "改成三块\n", "Q", "Ｑ", "三" * 161):
            self.assertEqual(self.classify(text, prior), ("stop", 1.0))
        for text in ("不要留两块", "多装两块", "如果改成留两块呢", "改成两个或者留一个"):
            self.assertEqual(self.classify(text, prior)[0], "stop", text)
        for invalid in (None, {}, dict(prior, op=[]), dict(prior, count=True), dict(prior, target="")):
            self.assertEqual(self.classify("留三块", invalid), ("stop", 1.0))

    def test_reject_malformed_checkpoint(self):
        path = self.root / "invalid.json"
        sample = dict(version=micro.VERSION, weights={"*": [0, 1]}, threshold=0.55, alphabet="Q")
        for broken in (
            {},
            [],
            dict(sample, weights={"*": [0]}),
            dict(sample, threshold=1.1),
            dict(sample, version=""),
        ):
            path.write_text(json.dumps(broken))
            with self.assertRaises(ValueError):
                micro.load(path)
