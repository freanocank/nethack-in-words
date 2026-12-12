"""Data separation and whole-sentence scoring for the optional local door model."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.round24 import data, head


class DoorTraining(unittest.TestCase):
    def test_distinct_balanced_splits(self):
        keys = set()
        for name, size in (("train", 4800), ("dev", 1200)):
            rows = data.generate(name)
            self.assertEqual(len(rows), size)
            self.assertEqual(sum(label for _, label in rows), size // 2)
            for text, label in rows:
                self.assertIn(label, (0, 1))
                self.assertTrue(text.isprintable() and 0 < len(text) <= 80)
                self.assertNotIn(data.key(text), keys)
                keys.add(data.key(text))
            rows.clear()
            self.assertEqual(len(data.generate(name)), size)
        with self.assertRaises(ValueError):
            data.generate("test")

    def test_overlap_ignores_spacing_and_punctuation(self):
        self.assertEqual(data.key("把  Ａ 门 合上！"), data.key("把a门，合上。"))
        self.assertNotEqual(data.key("推开门"), data.key("别推开门"))

    def test_light_sees_unmasked_text(self):
        grams = head.HEAD.ngrams("我没说，推开东北门！")
        for g in ("没说", "推开", "东北门", "!$"):
            self.assertIn(g, grams)
        self.assertEqual(grams, head.HEAD.ngrams("我没说, 推开 东北门!"))

    def test_other_task_and_invalid_input(self):
        doc = dict(
            version="inventory-meal-v1",
            weights={"推开": 1},
            bias=0,
            threshold=0.9,
            use_cues=False,
        )
        with (
            patch.object(Path, "read_text", return_value=json.dumps(doc)),
            self.assertRaises(ValueError),
        ):
            head.load_light()
        doc.update(version=head.HEAD.version)
        with patch.object(Path, "read_text", return_value=json.dumps(doc)):
            score = head.load_light()
        for text in ("", " ", "门" * 81, "开\n门", None):
            self.assertEqual(score(text), 0.0)
        self.assertGreater(score("推开"), score("等"))

    @unittest.skipUnless(
        os.getenv("NH_TWENTYFOUR") == "1", "requires local door weights"
    )
    def test_export_matches_development_result(self):
        doc = json.loads((head.OUT / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["cost"], 25)
        name = doc["light"]
        self.assertIn(name, ("char", "char_cues"))
        self.assertEqual(
            head.LIGHT.read_bytes(),
            (head.OUT / doc["models"][name]["file"]).read_bytes(),
        )
        for name in ("char", "char_cues"):
            result = doc["models"][name]
            score = head.load_light(head.OUT / result["file"])
            self.assertEqual(score.threshold, result["threshold"])
            self.assertEqual(score.use_cues, name == "char_cues")
            count = [0, 0]
            for text, label in data.generate("dev"):
                if score(text) >= score.threshold:
                    count[label] += 1
            self.assertEqual(count, [result["wrong"], result["hits"]])
            self.assertEqual(count[1] - 25 * count[0], result["benefit"])
