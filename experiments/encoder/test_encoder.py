"""Offline unit tests. Local trained artifacts are optional."""

import unittest

try:
    import torch

    from .model import BASE, OUT, fields, load_predictor
    from .train import make_targets
except ModuleNotFoundError as exc:
    if exc.name not in {"torch", "transformers", "safetensors", "tokenizers"}:
        raise
    raise unittest.SkipTest("Install experiments/encoder/requirements.txt") from exc


class EncoderTests(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(
            fields("往左下走两格", "move", ""), {"op": "move", "direction": "sw", "count": 2}
        )
        self.assertEqual(fields("关上北边的门", "close", ""), {"op": "close", "direction": "n"})
        self.assertEqual(fields("等三轮", "wait", ""), {"op": "wait", "count": 3})
        self.assertEqual(fields("向东跑十步", "move", ""), {"op": "unknown"})
        self.assertEqual(fields("吃苹果", "eat", "胡萝卜"), {"op": "unknown"})
        self.assertEqual(fields("往北走再去南", "move", ""), {"op": "unknown"})

    def test_offset_supervision(self):
        rows = [
            {"text": "吃苹果", "label": {"op": "eat", "target": "苹果"}},
            {"text": "吃苹果", "label": {"op": "eat", "target": "苹果"}},
        ]
        keep = torch.tensor([[False, True, True], [False, True, True]])
        offsets = torch.tensor([[[0, 0], [0, 1], [1, 3]], [[0, 0], [0, 2], [2, 3]]])
        _, labels = make_targets(rows, keep, offsets)
        self.assertEqual(labels.tolist(), [[2, 2], [-100, -100]])

    @unittest.skipUnless(BASE.exists() and (OUT / "tuned.safetensors").exists(), "run training first")
    def test_inference(self):
        predict = load_predictor()
        self.assertEqual(predict("不要喝药水"), {"op": "unknown"})
        self.assertEqual(predict("看看背包"), {"op": "inventory"})
        self.assertEqual(predict("向东走一步"), {"op": "move", "count": 1, "direction": "e"})
