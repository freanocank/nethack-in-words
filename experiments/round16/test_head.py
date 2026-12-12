"""Named pickup classifier tests, including the standard-library-only runtime."""

import hashlib
import json
import os
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from experiments.round16.head import (
    LIGHT,
    OUT,
    VERSION,
    load_light,
    ngrams,
)


class CharacterTests(unittest.TestCase):
    def test_boundaries_and_cues(self):
        grams = ngrams("捡起 ２个梨", False)
        self.assertEqual(grams, ngrams("捡起2个梨", False))
        self.assertIn("^捡起", grams)
        self.assertIn("梨$", grams)
        self.assertFalse(any(k.startswith("cue:") for k in grams))
        self.assertGreater(len(ngrams("捡起2个梨")), len(grams))

    def test_reject_other_tasks_or_bad_weights(self):
        good = dict(
            version=VERSION,
            threshold=0.95,
            use_cues=True,
            weights={"拿": 0.4},
            bias=0.1,
        )
        for field, value in (
            ("threshold", float("nan")),
            ("threshold", 0.3),
            ("version", "route-step-v1"),
            ("weights", {"捡": float("inf")}),
            ("weights", []),
            ("bias", float("nan")),
            ("use_cues", 1),
        ):
            with (
                self.subTest(field=field),
                patch.object(
                    Path, "read_text", return_value=json.dumps({**good, field: value})
                ),
                self.assertRaises(ValueError),
            ):
                load_light()

    def test_invalid_input_is_never_accepted(self):
        mock = dict(
            version=VERSION,
            threshold=0.95,
            use_cues=False,
            weights={"捡": 100.0},
            bias=100.0,
        )
        with patch.object(Path, "read_text", return_value=json.dumps(mock)):
            score = load_light()
        self.assertGreaterEqual(score("捡起梨"), score.threshold)
        for text in (None, "", 1, "   ", "捡\n起", "捡" * 81):
            self.assertEqual(score(text), 0.0)


@unittest.skipUnless(
    os.getenv("NH_SIXTEEN") == "1", "requires local R16 training artifacts"
)
class TrainingTests(unittest.TestCase):
    def test_disjoint_subjects_templates_and_rows(self):
        from experiments.pilot import key
        from experiments.round16.train import (
            DEV,
            DEV_ITEMS,
            POSITIVE,
            TRAIN,
            TRAIN_ITEMS,
            generate,
        )

        self.assertTrue({n for _, n in TRAIN_ITEMS}.isdisjoint(n for _, n in DEV_ITEMS))
        self.assertTrue(
            {key(s) for group in TRAIN.values() for s in group}.isdisjoint(
                key(s) for group in DEV.values() for s in group
            )
        )
        self.assertEqual(set(TRAIN), set(DEV))
        seen = set()
        for name, rows, n, sha in zip(
            ("train", "dev"),
            generate(),
            (240, 60),
            (
                "7aa2c6d8699f275b26fb3a04c1aadcaf62c00e33c5b3045373ed40ccc01e8683",
                "f0c12045047e9df8e85a51f355e7712ed4035fae72b9f63afa2f65c84e660cc1",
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
            self.assertEqual((OUT / f"{name}.jsonl").read_bytes(), payload)
            for r in rows:
                k = key(r["text"])
                self.assertNotIn(k, seen)
                seen.add(k)
                self.assertEqual(r["label"], int(r["group"] in POSITIVE))
                self.assertLessEqual(len(r["text"]), 80)

    def test_selection_and_export(self):
        report = json.loads((OUT / "run.json").read_text())
        self.assertEqual(report["cost"], 25)
        candidates = report["models"]
        for info in candidates.values():
            selected = max(
                info["grid"],
                key=lambda t: (
                    info["grid"][t]["hits"] - 25 * info["grid"][t]["wrong"],
                    -info["grid"][t]["wrong"],
                    float(t),
                ),
            )
            self.assertEqual(info["threshold"], float(selected))
        expected = max(
            ("char", "char_cues"),
            key=lambda m: (candidates[m]["benefit"], -candidates[m]["wrong"]),
        )
        self.assertEqual(report["light"], expected)
        self.assertEqual(
            LIGHT.read_bytes(), (OUT / candidates[expected]["file"]).read_bytes()
        )
        for name, sha in report["sha256"].items():
            self.assertEqual(hashlib.sha256((OUT / name).read_bytes()).hexdigest(), sha)
        model = load_light()
        for text in ("把地上的苹果拾起来", "请把地上的蜡烛拿走", "拿走脚下的蜡烛"):
            self.assertGreaterEqual(model(text), model.threshold)
        for text in (
            "怎么捡起苹果",
            "如果可以就捡起苹果",
            "拿出背包里的苹果",
            "先别捡起苹果",
            "先把地上的苹果捡起来再存档",
            "拾取苹果或橙子",
            "他叫我把地上的金币拿走",
        ):
            self.assertLess(model(text), model.threshold)

    def test_all_scores(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round16.head import load

        torch.set_num_threads(1)
        mini = load(load_model(LEGACY, BASE).eval())
        for model in (mini, load_light(), load_light(OUT / "char.json")):
            self.assertTrue(0.5 <= model.threshold <= 1.0)
            for text in (None, "", 1, "   ", "捡\n起", "拿" * 81):
                self.assertEqual(model(text), 0.0)
            for text in ("把蜡烛捡起来", "地上的银戒指捡了", "地上有两颗钻石"):
                score = model(text)
                self.assertTrue(0 <= score <= 1)
                self.assertEqual(model(text), score)
