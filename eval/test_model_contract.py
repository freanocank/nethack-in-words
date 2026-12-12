"""Offline regression checks, no model loading or game access."""

import hashlib
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import local_ai as model


class Suggestions(unittest.TestCase):
    def test_declines(self):
        for text, reply in (
            ("先别动", "移动 西 1"),
            ("放弃这次穿戴", "wear a"),
            ("往左走", "移动 东 1"),
            ("往上走", "上楼"),
            ("往北走两步", "移动 北 20"),
            ("往南移一格", "移动 南 21"),
            ("往东一步", "移动 东 1\n存档"),
            ("脱盔甲", "脱下 斗篷"),
            ("我带了苹果吗", "吃 苹果"),
            ("丢掉 D", "丢下 D"),
            ("北边的门开了应该怎么办", "开门 北"),
            ("等待一轮", "搜索 1"),
            ("我饿了", "吃 食物"),
            ("看看包里的食物", "吃 食物"),
            ("怎么喝药", "喝 药"),
            ("你说说看", "i"),
            ("想一想", ""),
        ):
            with self.subTest(text=text, reply=reply):
                self.assertEqual(model.decode(reply, text), {"op": "unknown", "raw": reply})

    def test_structured_outputs(self):
        for text, reply, expected in (
            ("翻翻包", "背包", {"op": "inventory"}),
            ("头盔取下来", "脱下 头盔", {"op": "takeoff", "target": "头盔"}),
            ("朝右上走三步", "移动 东北 3", {"op": "move", "direction": "ne", "count": 3}),
            ("把东边的门推开", "开门 东", {"op": "open", "direction": "e"}),
            ("等一轮", "等待 1", {"op": "wait", "count": 1}),
        ):
            with self.subTest(text=text):
                self.assertEqual(model.decode(reply, text), {**expected, "raw": reply})

    def test_saved_model_outputs_can_be_replayed(self):
        for collection in ("cases", "fallback"):
            base = HERE if collection == "cases" else HERE / collection
            suite = HERE / f"{collection}.json"
            samples = json.loads(suite.read_text())
            for name in model.MODELS:
                with self.subTest(collection=collection, name=name):
                    data = json.loads((base / f"{name}.json").read_text())
                    self.assertEqual(data["model"], name)
                    self.assertEqual(
                        data["prompt_sha256"], hashlib.sha256(model.SYSTEM.encode()).hexdigest()
                    )
                    self.assertEqual(
                        data["cases_sha256"], hashlib.sha256(suite.read_bytes()).hexdigest()
                    )
                    for (group, text, label), row in zip(samples, data["rows"], strict=True):
                        self.assertEqual((row["group"], row["text"]), (group, text))
                        self.assertEqual(
                            model.decode(label, text, guard=False), dict(row["expected"], raw=label)
                        )
                        self.assertEqual(
                            model.decode(row["raw"], text), dict(row["guarded"], raw=row["raw"])
                        )
                        self.assertGreater(row["ms"], 0)


if __name__ == "__main__":
    unittest.main()
