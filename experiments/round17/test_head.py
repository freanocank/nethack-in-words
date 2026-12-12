"""Standard-library reader tests and optional checks of the frozen local run."""

import hashlib
import json
import os
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from experiments.round17.head import (
    LABELS,
    LIGHT,
    OUT,
    VERSION,
    load_light,
    masked,
    ngrams,
)

BAD_INPUT = (None, "", " ", 1, "拿\n八份", "拿" * 81)


class CharacterTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "version": VERSION,
            "labels": list(LABELS),
            "threshold": 0.95,
            "bias": [0.0] * len(LABELS),
            "weights": {"改成#": [0, 1000, 0, 0, 0]},
            "use_cues": False,
        }

    def test_features_do_not_see_the_number(self):
        grams = ngrams("改成 八份", False)
        self.assertEqual(grams, ngrams("改成７份", False))
        self.assertIn("改成#", grams)
        self.assertGreater(len(ngrams("改成9份")), len(grams))

    def test_invalid_input_and_stable_softmax(self):
        with patch.object(Path, "read_text", return_value=json.dumps(self.doc)):
            predict = load_light()
        self.assertEqual(predict("改成八份"), ("move", 1.0))
        self.assertEqual(predict("九"), ("stop", 1 / len(LABELS)))
        for text in BAD_INPUT:
            self.assertEqual(predict(text), ("stop", 0.0))

    def test_incompatible_model(self):
        for key, value in (
            ("version", "named-pickup-v1"),
            ("threshold", 0.2),
            ("threshold", float("nan")),
            ("threshold", True),
            ("labels", list(reversed(LABELS))),
            ("weights", {"改": [1]}),
            ("weights", {"改": [float("inf")] * len(LABELS)}),
            ("bias", [0, 1, 2, 3]),
            ("use_cues", 0),
        ):
            with (
                self.subTest(field=key),
                patch.object(
                    Path, "read_text", return_value=json.dumps({**self.doc, key: value})
                ),
                self.assertRaises(ValueError),
            ):
                load_light()


@unittest.skipUnless(
    os.getenv("NH_SEVENTEEN") == "1", "requires local R17 training artifacts"
)
class TrainingTests(unittest.TestCase):
    def test_corpus(self):
        from experiments.pilot import key
        from experiments.round17.train import DEV, EDIT, NUMBERS, TRAIN, generate

        self.assertTrue(
            {key(t) for group in TRAIN.values() for t in group}.isdisjoint(
                key(t) for group in DEV.values() for t in group
            )
        )
        self.assertEqual(set(TRAIN), set(DEV))
        seen = set()
        for name, rows, size, sha in zip(
            ("train", "dev"),
            generate(),
            (180, 50),
            (
                "0b1cda54b351970f5dc62b5f9e10dd791c86b1103a587409c43a127cbfcb0a60",
                "865bf614d8b85fe95f21a65eaafe9a3451ba4eb2041664ac75a58df8b6c996d4",
            ),
        ):
            data = "".join(
                json.dumps(r, ensure_ascii=False) + "\n" for r in rows
            ).encode()
            self.assertEqual(hashlib.sha256(data).hexdigest(), sha)
            self.assertEqual(data, (OUT / f"{name}.jsonl").read_bytes())
            self.assertEqual(
                Counter(r["group"] for r in rows),
                {g: size * (3 if g in EDIT else 1) for g in TRAIN},
            )
            for row in rows:
                text, group = row["text"], row["group"]
                self.assertEqual(row["label"], group if group in EDIT else "stop")
                self.assertEqual(sum(c in NUMBERS for c in text), 1)
                self.assertLessEqual(len(text), 80)
                identity = key(masked(text))
                self.assertNotIn(identity, seen)
                seen.add(identity)

    def test_direction_costs_as_much_as_false_acceptance(self):
        import torch

        from experiments.round17.train import calibrate

        cut, grid = calibrate(
            torch.tensor([0.98, 0.97, 0.72, 0.99]),
            torch.tensor([1, 2, 1, 0]),
            torch.tensor([1, 3, 0, 3]),
        )
        self.assertEqual(grid[0.5]["wrong_direction"], 1)
        self.assertEqual(grid[0.5]["wrong"], 2)
        self.assertEqual(grid[0.5]["benefit"], 1 - 25 * 2)
        self.assertEqual(grid[cut]["benefit"], 1)

    def test_selection_and_exports(self):
        report = json.loads((OUT / "run.json").read_text())
        timing = json.loads((OUT / "latency.json").read_text())
        self.assertEqual(report["cost"], 25)
        self.assertEqual(timing["n"], report["dev"])
        models = report["models"]
        for name, info in models.items():
            grid = info["grid"]
            selected = max(
                grid,
                key=lambda t: (
                    grid[t]["hits"] - 25 * grid[t]["wrong"],
                    -grid[t]["wrong"],
                    float(t),
                ),
            )
            self.assertEqual(info["threshold"], float(selected))
            for field in ("threshold", "hits", "wrong", "wrong_direction"):
                self.assertEqual(timing["models"][name][field], info[field])
        winner = max(
            ("char", "char_cues"),
            key=lambda m: (models[m]["benefit"], -models[m]["wrong"]),
        )
        self.assertEqual(report["light"], winner)
        self.assertEqual(
            LIGHT.read_bytes(), (OUT / models[winner]["file"]).read_bytes()
        )
        for name, sha in report["sha256"].items():
            self.assertEqual(hashlib.sha256((OUT / name).read_bytes()).hexdigest(), sha)

    def test_light_semantics(self):
        predict = load_light()
        for text, expected in (
            ("改成八份", "move"),
            ("减到七", "move"),
            ("留八份在地上", "keep"),
            ("再多捡九个", "more"),
            ("少拿八份", "less"),
            ("改成八份吗", "stop"),
            ("现在别多捡九个", "stop"),
            ("我上次说过拿八个", "stop"),
            ("要是够用就少拿九个", "stop"),
            ("再拿八份然后存档", "stop"),
            ("我考虑留九个", "stop"),
        ):
            label, score = predict(text)
            self.assertEqual(
                label if score >= predict.threshold else "stop", expected, text
            )

    def test_interfaces(self):
        import torch

        from experiments.encoder.model import BASE, load_model
        from experiments.round5.data import LEGACY
        from experiments.round17.head import load

        torch.set_num_threads(1)
        mini = load(load_model(LEGACY, BASE).eval())
        for predict in (mini, load_light(), load_light(OUT / "char.json")):
            self.assertTrue(0.5 <= predict.threshold <= 1)
            for text in BAD_INPUT:
                self.assertEqual(predict(text), ("stop", 0.0))
            label, score = predict("少捡七份")
            self.assertIn(label, LABELS)
            self.assertTrue(0 <= score <= 1)
            self.assertEqual(predict("少捡９份"), (label, score))
