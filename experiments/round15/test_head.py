"""Offline checks for the route-step heads, including the no-Torch runtime."""

import hashlib
import json
import os
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from experiments.round15.head import LIGHT, OUT, VERSION, load_light, ngrams


class CharacterTests(unittest.TestCase):
    def test_full_width_and_boundary_grams(self):
        grams = ngrams("走 第１步", False)
        self.assertEqual(grams, ngrams("走第1步", False))
        self.assertIn("^走", grams)
        self.assertIn("步$", grams)
        self.assertFalse(any(k.startswith("cue:") for k in grams))
        self.assertGreater(len(ngrams("走第1步", True)), len(grams))

    def test_bad_metadata_or_nonfinite_weights(self):
        valid = {
            "version": VERSION,
            "threshold": 0.8,
            "use_cues": True,
            "weights": {"步": 0.5},
            "bias": 0,
        }
        for field, value in (
            ("threshold", float("nan")),
            ("threshold", 0.3),
            ("weights", {"步": float("inf")}),
            ("version", "bad"),
            ("use_cues", None),
            ("bias", float("nan")),
        ):
            with (
                self.subTest(field=field),
                patch.object(
                    Path, "read_text", return_value=json.dumps({**valid, field: value})
                ),
                self.assertRaises(ValueError),
            ):
                load_light()


@unittest.skipUnless(
    os.getenv("NH_FIFTEEN") == "1", "requires local training artifacts"
)
class TrainingTests(unittest.TestCase):
    def test_frozen_templates_and_counts(self):
        from experiments.pilot import key
        from experiments.round15.train import DEV, POSITIVE, TRAIN, generate

        copies = generate()
        self.assertEqual(copies, generate())
        self.assertEqual(set(TRAIN), set(DEV))
        self.assertTrue(
            {key(t) for group in TRAIN.values() for t in group}.isdisjoint(
                key(t) for group in DEV.values() for t in group
            )
        )
        seen = set()
        for rows, n, sha in zip(
            copies,
            (240, 60),
            (
                "6e44634e1047c881e89daf305cb35d3140dc68457c9de648a1af313580161a6d",
                "90fc1743cc839fb8ca65010c8c1b289b4a184db32649ea14ad6f0eb6d93cadd0",
            ),
        ):
            self.assertEqual(
                Counter(r["group"] for r in rows),
                {g: n * (3 if g in POSITIVE else 1) for g in TRAIN},
            )
            payload = "".join(
                json.dumps(r, ensure_ascii=False) + "\n" for r in rows
            ).encode()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), sha)
            for row in rows:
                canonical = key(row["text"])
                self.assertNotIn(canonical, seen)
                seen.add(canonical)
                self.assertEqual(row["label"], int(row["group"] in POSITIVE))
                self.assertLessEqual(len(row["text"]), 80)

    def test_conservative_threshold(self):
        import torch

        from experiments.round15.train import calibrate

        threshold, grid = calibrate(
            torch.tensor([0.92, 0.82, 0.81, 0.40]), torch.tensor([1, 1, 0, 0])
        )
        self.assertEqual(threshold, 0.9)
        self.assertEqual(grid[0.5], {"hits": 2, "wrong": 1, "benefit": -23})

    def test_light_selection_and_scores(self):
        report = json.loads((OUT / "run.json").read_text())
        default = load_light()
        best = report["models"][report["light"]]
        self.assertEqual(LIGHT.read_bytes(), (OUT / best["file"]).read_bytes())
        for text in ("走第一步", "沿着这条路挪一格", "往下接着走一格"):
            self.assertGreaterEqual(default(text), default.threshold)
        for text in (
            "先走一步",
            "继续",
            "别走第一步",
            "预览第一步",
            "往左走一步",
            "按这条路线走两格",
            "接着走一步吗",
        ):
            self.assertLess(default(text), default.threshold)

    def test_load_and_validate(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round15.head import load

        torch.set_num_threads(1)
        mini = load(load_model(LEGACY, BASE).eval())
        for predict in (mini, load_light(), load_light(OUT / "char.json")):
            self.assertTrue(0.5 <= predict.threshold <= 1.0)
            for text in (None, "", 2, " ", "走\n一步", "走" * 81):
                self.assertEqual(predict(text), 0.0)
            for text in ("走第一步", "照着路线再走一格", "往右一步"):
                score = predict(text)
                self.assertTrue(0 <= score <= 1)
                self.assertEqual(predict(text), score)
