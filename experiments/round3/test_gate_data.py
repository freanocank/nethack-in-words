"""Reproducibility and pair checks. No user, evaluation, or model files required."""

import hashlib
import unittest
from collections import Counter

from experiments.round3.gate_data import generate, serialize


class GatePairs(unittest.TestCase):
    def test_data_contract(self):
        for dev, counts, digest in (
            (False, {1: 1040, 0: 1046}, "dbd353d5772ebd0007794af744a296209cbdb744338cf271d3be79faed8a183e"),
            (True, {1: 117, 0: 119}, "691b28a1e818b8147673a75cbca46d3422eef38b449472757b2fc39d9c1fe249"),
        ):
            rows = generate(dev)
            self.assertEqual(hashlib.sha256(serialize(rows)).hexdigest(), digest)
            self.assertEqual(Counter(r["label"] for r in rows), counts)
            self.assertEqual(len(rows), len({r["text"] for r in rows}))
            for r in rows:
                self.assertEqual(set(r), {"text", "label"})
                self.assertIs(type(r["label"]), int)
                self.assertRegex(r["text"], r"^[^，,\s]+，[^，,\s]+$")

    def test_disjoint_clauses(self):
        train, dev = generate(False), generate(True)
        for side in (0, 1):
            known = {r["text"].split("，")[side] for r in train}
            self.assertTrue(known.isdisjoint(r["text"].split("，")[side] for r in dev))

    def test_same_requests_in_both_classes(self):
        for dev in (False, True):
            ends = {0: set(), 1: set()}
            for r in generate(dev):
                ends[r["label"]].add(r["text"].split("，")[1])
            self.assertGreaterEqual(len(ends[0] & ends[1]) / len(ends[1]), 0.9)
