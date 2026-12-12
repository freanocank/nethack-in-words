"""Synthetic-only contracts for selection, split isolation and model export."""

import json
import unittest
from unittest.mock import patch

import ground_dialogue as gd
from experiments.pilot import key
from experiments.round19 import slots


class Slots(unittest.TestCase):
    def test_mask_preserves_number_order(self):
        text = "给我改一下，原来 １２个，改成 俩苹果。"
        raw = list(gd.QUANTITY.finditer(gd.clean(text)))
        self.assertEqual([m[1] for m in raw], ["一", "12", "俩"])
        masked = slots.masked(text)
        self.assertEqual(masked, "给我改#下,原来#个,改成#苹果")
        self.assertEqual(
            slots.mark(masked, slots.positions(masked)[1]),
            "给我改#下,原来@个,改成#苹果",
        )
        self.assertFalse(gd.QUANTITY.search(masked))
        self.assertEqual(
            slots.masked("再少捡仨，原来三十个"), slots.masked("再少捡2，原来五个")
        )

    def test_abstention_softmax(self):
        self.assertEqual(slots.decode([[-1] * 4])[0:2], (-1, "stop"))
        self.assertAlmostEqual(slots.decode([[0] * 4, [0] * 4])[-1], 1 / 9)
        for n in range(1, slots.LIMIT + 1):
            for k in range(n):
                for role in slots.ROLES:
                    matrix = [[-1000.0] * len(slots.ROLES) for _ in range(n)]
                    matrix[k][slots.ROLES.index(role)] = 1000.0
                    self.assertEqual(slots.decode(matrix), (k, role, 1.0))
        with self.assertRaises(ValueError):
            slots.decode([[float("nan")] * 4])

    def test_reject_malformed_model(self):
        doc = {
            "version": slots.VERSION,
            "roles": list(slots.ROLES),
            "threshold": 0.6,
            "bias": [0] * 4,
            "weights": {"@": [1] * 4},
            "use_cues": False,
        }
        for change in (
            {"version": "x"},
            {"roles": ["move"]},
            {"threshold": 0.1},
            {"weights": {"@": [float("inf")] * 4}},
            {"bias": [0] * 3},
        ):
            with (
                patch.object(
                    slots.Path,
                    "read_bytes",
                    return_value=json.dumps({**doc, **change}).encode(),
                ),
                self.assertRaises(ValueError),
            ):
                slots.load_light()

    @unittest.skipUnless(slots.LIGHT.is_file(), "Train local slot artifacts first")
    def test_light_invariance(self):
        for file in ("light.json", "char.json", "char_cues.json"):
            predict = slots.load_light(slots.OUT / file)
            self.assertTrue(0.5 <= predict.threshold <= 1.0)
            for t in (
                "",
                "不是数量",
                "3个\n4个",
                "8" * 101,
                "1个2个3个4个",
                "@数字4",
                "#号4",
                None,
            ):
                self.assertEqual(predict(t), slots.STOP)
            self.assertEqual(predict("先前二个改为四个"), predict("先前９个改为十一个"))

    @unittest.skipUnless(
        (slots.OUT / "dev.jsonl").exists(), "Generate synthetic data first"
    )
    def test_split_integrity(self):
        seen, literal = set(), set()
        for name in ("train", "dev"):
            rows = [
                json.loads(line)
                for line in (slots.OUT / f"{name}.jsonl").read_text().splitlines()
            ]
            self.assertEqual({r["role"] for r in rows}, set(slots.ROLES) | {"stop"})
            self.assertGreater(sum(r["count"] == 2 for r in rows), len(rows) * 0.75)
            self.assertEqual({r["index"] for r in rows}, {-1, 0, 1, 2})
            for r in rows:
                masked = slots.masked(r["text"])
                self.assertNotIn(key(masked), seen)
                self.assertNotIn(key(r["text"]), literal)
                seen.add(key(masked))
                literal.add(key(r["text"]))
                self.assertEqual(masked.count("#"), r["count"])
                self.assertIsNone(gd.QUANTITY.search(masked))
                if r["role"] == "stop":
                    self.assertEqual(r["index"], -1)
                else:
                    self.assertTrue(0 <= r["index"] < r["count"])

    @unittest.skipUnless(slots.WEIGHTS.exists(), "Train encoder slot head first")
    def test_mini_contract(self):
        try:
            from experiments.round19 import train
        except ModuleNotFoundError as exc:
            self.skipTest(str(exc))
        train.torch.set_num_threads(1)
        model = train.encoder()
        before = {k: v._version for k, v in model.named_parameters()}
        predict = slots.load(model)
        self.assertEqual(predict("全拿"), slots.STOP)
        self.assertEqual(
            predict("改成四个，刚刚三个太少了"), predict("改成９个，刚刚八个太少了")
        )
        self.assertEqual(before, {k: v._version for k, v in model.named_parameters()})
        self.assertFalse(any(p.requires_grad for p in model.parameters()))

    def test_cost(self):
        try:
            from experiments.round19 import train
        except ModuleNotFoundError as exc:
            self.skipTest(str(exc))
        t = train.torch
        result = train.metrics(
            t.ones(5, dtype=t.bool),
            t.tensor([1, 1, 2, 5, 6]),
            t.tensor([1, 0, 1, 1, 1]),
        )
        self.assertEqual(result["benefit"], 1 - 4 * 25)
        for k in ("false_accept", "wrong_index_only", "wrong_role_only", "wrong_both"):
            self.assertEqual(result[k], 1)
        cut, grid = train.calibrate(
            t.tensor([0.95, 0.75]), t.tensor([1, 1]), t.tensor([1, 0])
        )
        self.assertEqual(grid[cut]["benefit"], 1)


if __name__ == "__main__":
    unittest.main()
