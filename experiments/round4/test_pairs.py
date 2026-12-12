"""Offline fixtures only. Never inspect a user's review database or exports."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import actions
from experiments.pilot import key
from experiments.round4 import pairs
from study import Study

BASE = [{"text": "看背包", "label": {"op": "inventory"}}]


def review(text, op="inventory", **extra):
    label = {"op": op}
    return {
        "schema": actions.SCHEMA,
        "text": text,
        "label": label,
        "prediction": label,
        "review": "accepted",
    } | extra


class SplitTests(unittest.TestCase):
    def test_transitive_groups_and_order(self):
        rows = [
            review("看看包里", rewrite="查看行囊", practice="pack"),
            review("查看 行囊！", rewrite="清点背包", practice="second"),
            review("还有啥物品", practice="second"),
            review("包里有什么呀", practice="pack"),
            review("看看附近", "around"),
        ]
        train, test, stats = pairs.split(rows, BASE, set())
        self.assertEqual((train, test, stats), pairs.split(rows[::-1], BASE, set()))
        self.assertEqual(stats["groups"], 2)
        self.assertEqual(sorted([len(train), len(test)]), [1, 5])
        self.assertFalse({key(r["text"]) for r in train} & {key(r["text"]) for r in test})

    def test_base_rewrite_pins_whole_component(self):
        rows = [
            review("我的随身物品呢", rewrite="看 背包！", practice="a"),
            review("清点包裹", practice="a"),
            review("瞧四周", "around"),
        ]
        train, test, stats = pairs.split(rows, BASE, set())
        self.assertEqual({r["text"] for r in train}, {"我的随身物品呢", "清点包裹"})
        self.assertEqual([r["text"] for r in test], ["瞧四周"])
        self.assertEqual(stats["base_duplicates"], 1)

    def test_disputed_labels(self):
        rows = [
            review("望望这儿", rewrite="瞧这里"),
            review("瞧 这里？", "look"),
            review("往下看", "look", rewrite="看背包"),
        ]
        train, test, stats = pairs.split(rows, BASE, set())
        self.assertFalse(train or test)
        self.assertEqual(stats["conflicts"], 2)

    def test_review_and_boundaries(self):
        rows = [
            review("手里有啥", review="pending"),
            review("包里还有什么", schema="old"),
            review("随身都有啥", prediction={"op": "unknown"}),
            review("看物品", practice=3),
            review("再看看", rewrite=False),
            review("拿出苹果", "retrieve", label={"op": "retrieve", "target": "苹果"}, review="corrected"),
            review("开扇门", "open"),
            review("请" * 61),
            review("没选定的物品", "eat"),
            review(
                "吃苹果",
                "eat",
                label={"op": "eat", "target": "苹果"},
                review="corrected",
                rewrite="吃点水果",
            ),
            review("等六下", label={"op": "wait", "count": 6}, review="corrected"),
            review("请" * 60),
            review("等五下", label={"op": "wait", "count": 5}, review="corrected"),
        ]
        train, test, _ = pairs.split(rows, BASE, set())
        self.assertEqual({r["text"] for r in train + test}, {"请" * 60, "等五下"})

    def test_privacy_and_withdrawal(self):
        rows = [
            review("看包", id="one"),
            {"id": "one", "review": "withdrawn"},
            review("我的密码是小猫"),
            review("看包１３８ ００１３ ８０００"),
            review("看包吧", rewrite="看包abc@test.test"),
            review("清点物品", id="private", context="secret"),
        ]
        train, test, stats = pairs.split(rows, BASE, set())
        self.assertEqual(train, [{"text": "清点物品", "label": {"op": "inventory"}}])
        self.assertFalse(test)
        self.assertTrue(all(type(count) is int for count in stats.values()))

    def test_historical_exclusions(self):
        blocked = pairs.exclusions()
        for folder, suites in [("round2", pairs.LOCKED), ("round3", pairs.SETS)]:
            for suite in suites:
                cases = json.loads((pairs.HERE / folder / (suite + ".json")).read_bytes())
                self.assertTrue(all(key(r["text"]) in blocked for r in cases))
        for row in json.loads(pairs.PUBLIC.read_bytes()):
            for name in ("question", "command", "excerpt"):
                self.assertIn(key(row[name]), blocked)
        rows = [review("看背囊", rewrite="旧题！"), review("旧 题。")]
        self.assertEqual(pairs.split(rows, BASE, {"旧题"})[:2], ([], []))
        with self.assertRaises(ValueError):
            pairs.split([], BASE, {"看背包"})

    def test_snapshot_nonmutation_and_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            study = Study(home)
            event = {
                "id": "secret",
                "text": "清点一下家底",
                "prediction": {"op": "unknown"},
                "source": "secret",
                "timing": {},
                "context": {},
                "previewed": True,
                "review_only": True,
                "model": None,
            }
            study.review(event, {"op": "inventory"})
            source = home / "reviews.jsonl"
            source.write_bytes(study.export())
            before = study.path.read_bytes()
            self.assertEqual(pairs.snapshot(study.path), pairs.snapshot(source))
            self.assertEqual(before, study.path.read_bytes())
            self.assertEqual(set(home.iterdir()), {study.path, source})
            base = home / "base.jsonl"
            base.write_text(json.dumps(BASE[0]) + "\n")
            with (
                patch.object(pairs, "BASE", base),
                patch.object(pairs, "exclusions", return_value=set()),
            ):
                out = home / "new"
                stats = pairs.build(source, out)
                self.assertEqual(stats["additions"], 1)
                self.assertEqual(json.loads((out / "report.json").read_bytes()), stats)
                self.assertEqual(out.stat().st_mode & 0o777, 0o700)
                for file in out.iterdir():
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                    self.assertNotIn(b"secret", file.read_bytes())
                with self.assertRaises(FileExistsError):
                    pairs.build(source, out)
                study.forget("secret")
                empty = home / "empty"
                self.assertEqual(pairs.build(study.path, empty)["records"], 0)
                self.assertTrue(all(not f.read_bytes() for f in empty.glob("*.jsonl")))


if __name__ == "__main__":
    unittest.main()
