"""Opt-in consistency checks for the local route preview experiment."""

import os
import unittest
from collections import Counter


@unittest.skipUnless(
    os.getenv("NH_FOURTEEN") == "1", "needs the encoder experiment environment"
)
class RouteClassifierTests(unittest.TestCase):
    def test_independent_phrasings(self):
        from experiments.pilot import key
        from experiments.round14.train import DEV, GROUPS, POSITIVE, TRAIN, generate

        self.assertEqual(set(TRAIN), set(DEV))
        self.assertTrue(
            {key(frame) for group in TRAIN.values() for frame in group}.isdisjoint(
                key(frame) for group in DEV.values() for frame in group
            )
        )
        both = generate()
        self.assertEqual(both, generate())
        seen = set()
        for rows, n in zip(both, (300, 60)):
            counts = Counter(r["group"] for r in rows)
            self.assertEqual(
                counts, {g: n * (2 if g in POSITIVE else 1) for g in GROUPS}
            )
            for row in rows:
                self.assertEqual(row["label"], int(row["group"] in POSITIVE))
                self.assertLessEqual(len(row["text"]), 80)
                canonical = key(row["text"])
                self.assertNotIn(canonical, seen)
                seen.add(canonical)

    def test_threshold_cost(self):
        import torch

        from experiments.round14.train import calibrate

        cut, grid = calibrate(
            torch.tensor([0.96, 0.75, 0.82, 0.10]), torch.tensor([1, 1, 0, 0])
        )
        self.assertEqual(cut, 0.95)
        self.assertEqual(grid[0.5], {"hits": 2, "wrong": 1, "benefit": -8})
        self.assertEqual(grid[cut], {"hits": 1, "wrong": 0, "benefit": 1})

    def test_load_local_binary_head(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round14.head import load

        torch.set_num_threads(1)
        encoder = load_model(LEGACY, BASE).eval()
        predict = load(encoder)
        self.assertTrue(0.5 <= predict.threshold <= 1)
        for invalid in (None, 3, "", " ", "看\n看", "看" * 81):
            self.assertEqual(predict(invalid), 0.0)
        for text, expected in (
            ("去金币怎么走", True),
            ("预览去喷泉的路径", True),
            ("走到喷泉", False),
            ("地图上有喷泉吗", False),
        ):
            score = predict(text)
            self.assertTrue(0.0 <= score <= 1.0)
            self.assertEqual(predict(text), score)
            self.assertEqual(score >= predict.threshold, expected)

    def test_frozen_splits(self):
        import hashlib
        import json

        from experiments.round14.train import generate

        for rows, expected in zip(
            generate(),
            (
                "39b75b654fa21a2d106218e1aa3eede180cbe5383f8afddb44d39baca81fca56",
                "d420b29b31666757e032ab93d80c9d192817adb6a94658ce345aa60517c583d0",
            ),
        ):
            payload = "".join(
                json.dumps(r, ensure_ascii=False) + "\n" for r in rows
            ).encode()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), expected)
