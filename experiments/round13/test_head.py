"""Optional development checks for the local read-only map classifier."""

import os
import unittest
from collections import Counter


@unittest.skipUnless(
    os.getenv("NH_THIRTEEN") == "1", "requires the local CPU encoder experiment"
)
class HeadTests(unittest.TestCase):
    def test_splits_are_disjoint_and_reproducible(self):
        from experiments.pilot import key
        from experiments.round13.head import MAX_LEN, TARGETS
        from experiments.round13.train import ASK, GROUPS, generate

        self.assertFalse(set(ASK[0]) & set(ASK[1]))
        data = generate()
        self.assertEqual(data, generate())
        seen = set()
        for rows, size in zip(data, (450, 90)):
            self.assertEqual(
                Counter(r["group"] for r in rows), {g: size for g in GROUPS}
            )
            for row in rows:
                group = row["group"]
                self.assertEqual(row["label"], group if group in TARGETS else "stop")
                self.assertLessEqual(len(row["text"]), MAX_LEN)
                normalized = key(row["text"])
                self.assertNotIn(normalized, seen)
                seen.add(normalized)

    def test_hints_do_not_merge_different_labels(self):
        from experiments.round13.head import TARGETS, hints

        for glyph, target in zip("><宠$+%!{^", TARGETS):
            noun = "宠物" if glyph == "宠" else glyph
            self.assertEqual(hints(f"请指出{noun}在哪"), (target,))
        self.assertEqual(hints("高亮传送门所在的格子"), ("trap",))
        self.assertEqual(hints("看看加号跟药水各在哪里"), ("plus", "potion"))
        self.assertEqual(hints("金币在哪！"), ("gold",))
        self.assertEqual(hints("楼梯在哪"), ())

    def test_joint_confidence(self):
        import torch

        from experiments.round13.head import LABELS, N_FEATURES, Locator

        for cues in (True, False):
            layer = Locator(width=8, cues=cues).eval()
            inputs = torch.randn(3, 8 + N_FEATURES)
            probs = layer.probabilities(inputs)
            self.assertEqual(probs.shape, (3, len(LABELS)))
            torch.testing.assert_close(probs.sum(dim=1), torch.ones(3))
            torch.testing.assert_close(probs[:, -1], 1 - layer(inputs)[0].sigmoid())

    def test_calibration_counts_wrong_targets_and_false_activations(self):
        import torch

        from experiments.round13.head import LABELS
        from experiments.round13.train import COST, calibrate

        stop = LABELS.index("stop")
        probs = torch.zeros(4, len(LABELS))
        probs[:, 0] = torch.tensor([0.98, 0.65, 0.78, 0.02])
        probs[:, -1] = 1.0 - probs[:, 0]
        threshold, grid = calibrate(probs, torch.tensor([0, 1, stop, stop]))
        self.assertEqual(threshold, 0.975)
        self.assertEqual(
            grid[0.5],
            {"hits": 1, "wrong_target": 1, "false_accept": 1, "benefit": 1 - 2 * COST},
        )

    def test_saved_model_interface(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round13.head import LABELS, load

        torch.set_num_threads(1)
        encoder = load_model(LEGACY, BASE).eval()
        head = load(encoder)
        self.assertTrue(0.5 <= head.threshold <= 1.0)
        for invalid in (None, "", 0, " ", "找\n水", "找" * 81):
            self.assertEqual(head(invalid), ("stop", 1.0))
        for text in (
            "帮我找下地图上的金币",
            "标出下楼梯",
            "地图上哪里有喷泉",
            "不要再找宠物了",
        ):
            label, score = head(text)
            self.assertEqual(head(text), (label, score))
            self.assertIn(label, LABELS)
            self.assertTrue(0.0 <= score <= 1.0)
