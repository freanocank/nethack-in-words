"""Dataset checks independent of cached models and installed ML frameworks."""

import unittest

import actions
from experiments.pilot import key
from experiments.round2.score import LOCKED, rows
from experiments.round2.train_candidate import development, generate


class CandidateData(unittest.TestCase):
    def test_separate_evaluations(self):
        seen = {key(r["text"]) for group in development() for r in group}
        for name in LOCKED:
            for row in rows(name):
                with self.subTest(suite=name, text=row["text"]):
                    self.assertNotIn(key(row["text"]), seen)
                    seen.add(key(row["text"]))
                    self.assertIn(row["group"], {"stop", "core", "context"})
                    self.assertEqual(row["group"] == "stop", row["label"]["op"] == "unknown")

    def test_reproducible_expansion(self):
        dev, players = development()
        blocked = {key(r["text"]) for r in dev + players}
        base = [{"text": "请脱下已穿戴的帽子", "label": {"op": "takeoff", "target": "帽子"}}]
        for fluent in (False, True):
            with self.subTest(fluent=fluent):
                rows = generate(base, blocked, fluent=fluent)
                self.assertIn(base[0], rows)
                self.assertEqual(rows, generate(base, blocked, fluent=fluent))
                keys = {key(r["text"]) for r in rows}
                self.assertEqual(len(rows), len(keys))
                self.assertTrue(keys.isdisjoint(blocked))
                for row in rows:
                    text, label = row["text"], row["label"]
                    self.assertTrue(actions.is_utterance(text), row)
                    self.assertEqual(label, actions.validate(label))
                    if "target" in label:
                        self.assertIn(label["target"], text)
                    if "麻袋" in text or "开锁" in text:
                        self.assertEqual(label, {"op": "unknown"})

    def test_refuse_existing_collisions(self):
        row = {"text": "看看行囊！", "label": {"op": "inventory"}}
        with self.assertRaises(ValueError):
            generate([row], {key("看看行囊")})
        with self.assertRaises(ValueError):
            generate([row, row], set())
