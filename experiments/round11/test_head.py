"""Opt-in consistency checks for the local map-inspection experiment."""

import os
import unittest
from collections import Counter


@unittest.skipUnless(os.getenv("NH_ELEVEN") == "1", "needs the encoder experiment environment")
class GlanceClassifierTests(unittest.TestCase):
    def test_independent_phrasings(self):
        from experiments.pilot import key
        from experiments.round11.train import GROUPS, generate

        both = generate()
        self.assertEqual(both, generate())
        seen = set()
        for rows, n in zip(both, (300, 60)):
            counts = Counter(r["group"] for r in rows)
            self.assertEqual(counts, {g: n * (2 if g in GROUPS[:4] else 1) for g in GROUPS})
            for row in rows:
                self.assertEqual(row["label"], int(row["group"] in GROUPS[:4]))
                self.assertLessEqual(len(row["text"]), 80)
                canonical = key(row["text"])
                self.assertNotIn(canonical, seen)
                seen.add(canonical)

    def test_threshold_cost(self):
        import torch

        from experiments.round11.train import calibrate

        cut, grid = calibrate(torch.tensor([0.96, 0.75, 0.82, 0.10]), torch.tensor([1, 1, 0, 0]))
        self.assertEqual(cut, 0.95)
        self.assertEqual(grid[0.5], dict(hits=2, wrong=1, benefit=-8))
        self.assertEqual(grid[cut], dict(hits=1, wrong=0, benefit=1))

    def test_load_local_binary_head(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round11.head import load

        torch.set_num_threads(1)
        encoder = load_model(LEGACY, BASE).eval()
        predict = load(encoder)
        self.assertTrue(0.5 <= predict.threshold <= 1)
        for invalid in (None, 3, "", " ", "看\n看", "看" * 81):
            self.assertEqual(predict(invalid), 0.0)
        for text in ("看清楚我的宠物", "西北这格是啥", "别查看我的宠物", "走到右边"):
            score = predict(text)
            self.assertTrue(0.0 <= score <= 1.0)
            self.assertEqual(predict(text), score)
