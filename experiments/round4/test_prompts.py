import json
import unittest
from pathlib import Path

import actions
from experiments.merge import eligible
from experiments.pilot import ITEMS, key


class PromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = json.loads(Path(__file__).with_name("prompts.json").read_text(encoding="utf-8"))

    def test_structure(self):
        self.assertIsInstance(self.cards, list)
        self.assertTrue(18 <= len(self.cards) <= 24)
        for card in self.cards:
            with self.subTest(card=card):
                self.assertEqual(set(card), {"id", "scene", "label"})
                self.assertRegex(card["id"], r"^[a-z]+(?:-[a-z]+)*\Z")
                scene = card["scene"]
                self.assertEqual(scene, scene.strip())
                self.assertTrue(actions.is_utterance(scene))
                self.assertTrue(12 <= len(scene) <= 60)
                self.assertNotRegex(scene, r"[你您？?「」“”`]|按键|示例|答案")
        for field in ("id", "scene"):
            self.assertEqual(len({key(card[field]) for card in self.cards}), len(self.cards))

    def test_labels_and_scope(self):
        extras = {"stash", "retrieve", "sack_contents", "drop_some"}
        allowed = {
            "around",
            "look",
            "status",
            "gear",
            "inventory",
            "pickup",
            "move",
            "search",
            "wait",
            "open",
            "close",
            "drop",
            "wear",
            "takeoff",
        }
        in_scope = 0
        outside = []
        for card in self.cards:
            with self.subTest(card=card["id"]):
                label = card["label"]
                self.assertEqual(actions.validate(label), label)
                op = label["op"]
                self.assertIn(op, allowed | extras)
                if op in actions.DIRECTED:
                    self.assertIn("direction", label)
                if op in actions.REPEATED:
                    self.assertIn("count", label)
                if op in set(ITEMS) | {"stash", "retrieve", "drop_some"}:
                    self.assertIn(label["target"], card["scene"])
                # The scene probes label compatibility only. Player wording is checked separately.
                if eligible(card["scene"], label):
                    in_scope += 1
                else:
                    self.assertIn(op, extras)
                    outside.append(op)
        self.assertGreaterEqual(in_scope, 16)
        self.assertTrue(3 <= len(outside) <= 4)
        self.assertEqual(len(set(outside)), len(outside))
