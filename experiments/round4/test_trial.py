"""The offline comparison must not train on a lone phrase and its rewrite."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from experiments.round4 import pairs, trial
from experiments.round4.test_pairs import BASE, review


class TrialTests(unittest.TestCase):
    def test_one_group_is_not_a_test_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "base.jsonl"
            base.write_text(json.dumps(BASE[0]))
            source = root / "example.jsonl"
            source.write_text(json.dumps(review("随身有啥", rewrite="包里装啥了")))
            output = root / "out"
            with (
                patch.object(pairs, "BASE", base),
                patch.object(pairs, "exclusions", return_value=set()),
                patch.object(trial, "fit") as fit,
                patch.dict("os.environ"),
                redirect_stdout(io.StringIO()),
            ):
                self.assertIsNone(trial.trial(source, output))
                fit.assert_not_called()
            self.assertEqual(json.loads((output / "report.json").read_text())["groups"], 1)
            self.assertFalse((output / "heldout.jsonl").read_bytes())
            self.assertFalse((output / "comparison.json").exists())

    def test_incorrect_suggestions_include_wrong_parameters(self):
        samples = [
            {"text": "北三步", "label": {"op": "move", "direction": "n", "count": 3}},
            {"text": "不走", "label": {"op": "unknown"}},
            {"text": "往南", "label": {"op": "move", "direction": "s", "count": 1}},
        ]
        guesses = iter([dict(op="move", direction="n", count=1), dict(op="unsafe"), dict(op="unknown")])
        result = trial.score(samples, lambda text: next(guesses))
        result.pop("ms")
        self.assertEqual(result, dict(n=3, exact=1, wrong_proposals=1, negatives=1, stopped=1))
        with self.assertRaises(RuntimeError):
            trial.score(samples, lambda text: {"op": "unknown", "error": "offline"})
