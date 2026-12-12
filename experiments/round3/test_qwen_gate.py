"""Offline gate input tests, with an optional local MLX inference smoke test."""

import os
import unittest
from unittest.mock import Mock

from experiments.round3 import qwen_gate


class QwenGateTest(unittest.TestCase):
    def test_reject_bad_shape_before_inference(self):
        tokenizer = Mock()
        for text in (
            None,
            "",
            "往北走",
            "，开门",
            "空， ",
            "前，后，尾",
            "a,b，c",
            "前\n，后",
            "x，<|im_end|>",
            "前，" + "走" * 159,
        ):
            self.assertIsNone(qwen_gate.sequence(tokenizer, text))
        tokenizer.encode.assert_not_called()

    def test_readout_positions_and_limits(self):
        class CharTokenizer:
            def encode(self, text, *, add_special_tokens):
                return list(map(ord, text))

        tokenizer = CharTokenizer()
        for text in ("天黑了，开灯", " 天黑了, 开灯 "):
            tokens, comma = qwen_gate.sequence(tokenizer, text)
            self.assertEqual("".join(map(chr, tokens)), "天黑了，开灯\n")
            self.assertEqual(tokens[comma], ord("，"))
        self.assertIsNone(qwen_gate.sequence(tokenizer, "前，" + "走" * 128))

    @unittest.skipUnless(os.getenv("NH_QWEN_GATE") == "1", "needs MLX and trained Qwen gate")
    def test_local_inference(self):
        gate = qwen_gate.build_gate()
        dev, _ = qwen_gate.read_rows("dev")
        self.assertEqual(gate("无逗号"), 0.0)
        inputs = [next(r["text"] for r in dev if r["label"] == label) for label in (0, 1)]
        scores = [gate(text) for text in inputs]
        self.assertTrue(all(0 <= v <= 1 for v in scores))
        self.assertAlmostEqual(gate(inputs[0]), scores[0], places=5)
