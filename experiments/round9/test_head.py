"""Isolated checks for generated examples, calibration and optional offline inference."""

import os
import unittest
from collections import Counter

from experiments.pilot import key
from experiments.round9.corpus import CLASSES, generate


class CorpusTests(unittest.TestCase):
    def test_splits_and_reproducibility(self):
        rows = generate()
        self.assertEqual(rows, generate())
        known = set()
        for group, n in zip(rows, (1200, 240)):
            counts = Counter(r["kind"] for r in group)
            self.assertEqual(counts, {k: n * (3 if k == "stop" else 1) for k in CLASSES})
            for row in group:
                normalized = key(row["text"])
                self.assertTrue(0 < len(normalized) <= 80)
                self.assertNotIn(normalized, known)
                known.add(normalized)


@unittest.skipUnless(os.getenv("NH_NINE") == "1", "needs offline MiniLM and trained keep head")
class KeepHeadTests(unittest.TestCase):
    def test_threshold_penalizes_wrong_proposals(self):
        import torch

        from experiments.round9.train import calibrate

        threshold, grid = calibrate(
            torch.tensor([0.8, 0.7, 0.81, 0.85]),
            torch.tensor([1, 2, 3, 0]),
            torch.tensor([1, 0, 3, 0]),
        )
        self.assertEqual(grid[0.0]["wrong"], 1)
        self.assertEqual(threshold, 0.8)
        self.assertEqual(grid[threshold]["hits"], 2)
        self.assertEqual(grid[threshold]["wrong"], 0)

    def test_shared_encoder_and_rejected_inputs(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round9.head import load

        torch.set_num_threads(1)
        encoder = load_model(LEGACY, BASE).eval()
        predict = load(encoder)
        self.assertTrue(0.5 <= predict.threshold <= 1.0)
        for text in ("", "  ", "数\n量", "留" * 81, None):
            self.assertEqual(predict(text), ("stop", 1.0))
        text = "只留三张卷轴，多的放在脚下"
        label, score = predict(text)
        self.assertIn(label, CLASSES)
        self.assertTrue(0 < score <= 1)
        self.assertEqual(predict(text), (label, score))
