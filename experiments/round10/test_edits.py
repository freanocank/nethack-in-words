"""Exercise every direction and both count meanings without a live game."""

import os
import unittest
from unittest.mock import Mock

import actions
import dialogue
import quantity_edit
from experiments.round8.evaluate import setup
from experiments.round10.evaluate import client, fixture, predict, suites


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.g = client("offline")
        self.pack, self.menu = fixture("edits")

    def start(self, op, count=2):
        prior = dict(op=op, count=count, target="口粮")
        setup(self.g, prior, self.pack, self.menu)
        if op.startswith("drop"):
            self.g.pending["intent"].pop("bag", None)
        self.g.press, self.g.execute = Mock(), Mock()
        return self.g.pending["intent"]

    def test_repeated_updates_never_move_items(self):
        for direction, verb in quantity_edit.VERBS.items():
            some, keep = direction + "_some", direction + "_keep"
            prior = self.start(some)
            for text, op, count in (
                ("多留一份", keep, 5),
                ("比刚才多" + verb + "两份", some, 3),
                ("少留一份", keep, 2),
                ("改成只" + verb + "两份", some, 2),
                ("改成留一份", keep, 1),
                ("２", keep, 2),
                ("再少" + verb + "一份", some, 3),
                ("2", some, 2),
            ):
                before = self.g.pending
                self.g.interpret(text)
                self.assertIsNotNone(self.g.pending, text)
                self.assertIsNot(self.g.pending, before)
                plan = self.g.pending["intent"]
                self.assertEqual(plan.get("expected"), prior["expected"])
                self.assertEqual(plan.get("bag"), prior.get("bag"))
                self.assertEqual(
                    actions.normalize(plan), dict(op=op, count=count, target="口粮")
                )
                self.g.execute.assert_not_called()
                self.g.press.assert_not_called()
            self.g.interpret("确定")
            self.g.execute.assert_called_once_with(plan, approved=True)
            self.assertIsNone(self.g.pending)

    def test_delta_math_and_valid_range(self):
        for op in sorted(quantity_edit.COUNTED):
            prior = self.start(op)
            verb = quantity_edit.VERBS[op.split("_")[0]]
            for total in (2, 3, 5, 6, 11, 20, 21, 32, 40, 41):
                prior["expected"]["count"] = total
                for previous in range(1, min(total, 21)):
                    old_keep = op in actions.RESERVES
                    if old_keep and total - previous > 20:
                        continue
                    prior["count"] = previous
                    for kind, v in ((True, "留"), (False, verb)):
                        for delta in (-3, -1, 1, 3):
                            phrase = (
                                ("多" if delta > 0 else "少")
                                + v
                                + str(abs(delta))
                                + "份"
                            )
                            label, _ = quantity_edit.parse(phrase, prior)
                            changed = (
                                previous if kind == old_keep else total - previous
                            ) + delta
                            valid = 1 <= changed <= 20 and (
                                1 <= total - changed <= 20 if kind else changed <= total
                            )
                            self.assertEqual(
                                bool(label), valid, (total, op, previous, phrase)
                            )
                            if valid:
                                self.assertEqual(label["count"], changed)
                                self.assertEqual(label["op"] in actions.RESERVES, kind)
                                self.assertEqual(
                                    sum(quantity_edit.amounts(label)), total
                                )
                            self.assertEqual(prior["count"], previous)

    def test_invalid_corrections_disarm(self):
        for op in quantity_edit.COUNTED:
            verb = quantity_edit.VERBS[op.split("_")[0]]
            wrong = "存" if verb == "取" else "取"
            target = "身上" if verb == "取" else "麻袋里"
            for text in (
                "取消",
                "我还剩一份口粮。",
                "袋里还剩一份",
                "我只剩三份",
                "再给我留一份",
                "身上剩两份了",
                "麻袋里只剩下两份",
                "多一份",
                "少两份",
                "比刚才少一点",
                "改成再加一份",
                "少留十份",
                "多留十份",
                "少留两份还是三份",
                "留1 2份",
                "多留二三份",
                "多留半份",
                "如果多留两份",
                "多留一份吗？",
                "他叫我多留一份",
                "再多留一份，然后吃掉",
                "别多留一份",
                "少留一份不对",
                "等我决定再多留一份",
                "多留两个苹果",
                "在" + target + "多留一份",
                "少" + wrong + "一份",
                "多" + verb + "一份苹果",
                "少" + verb + "十份",
                "先多" + verb + "一份再少" + verb + "两份",
            ):
                self.start(op)
                self.g.interpret(text)
                self.assertIsNone(self.g.pending, (op, text))
                self.g.execute.assert_not_called()
                if op.startswith("retrieve"):
                    self.g.press.assert_called_once_with("\x1b")
                else:
                    self.g.press.assert_not_called()

    def test_suggestions_are_valid_and_have_different_effects(self):
        for op in quantity_edit.COUNTED:
            for n in range(1, 6):
                prior = self.start(op, n)
                panel = dialogue.panel(self.g)
                self.assertTrue(panel["transfer"])
                self.assertIn("共 6", panel["summary"])
                outcomes = {quantity_edit.amounts(prior)}
                for text in panel["examples"]:
                    candidate, relative = quantity_edit.parse(text, prior)
                    self.assertTrue(relative)
                    self.assertNotIn(quantity_edit.amounts(candidate), outcomes)
                    outcomes.add(quantity_edit.amounts(candidate))

    def test_model_only_vetoes_absolute_edits(self):
        self.g.edit_filter = Mock(threshold=0.75)
        for verdict in (("stop", 1.0), ("move", 1.0), ("keep", 0.69)):
            self.start("stash_some")
            self.g.edit_filter.return_value = verdict
            self.g.interpret("改成留三份")
            self.assertIsNone(self.g.pending)
            self.g.execute.assert_not_called()
        self.g.edit_filter.reset_mock()
        self.start("stash_some")
        self.g.interpret("少存一份")
        self.assertEqual(self.g.pending["intent"]["count"], 1)
        self.g.edit_filter.assert_not_called()

    def test_which_side_is_kept(self):
        for op in ("retrieve_keep", "retrieve_some"):
            for text in ("改成只带一份口粮", "我自己带两份", "改成带着三份"):
                self.start(op)
                self.g.interpret(text)
                self.assertIsNone(self.g.pending)
                self.g.execute.assert_not_called()
                self.g.press.assert_called_once_with("\x1b")
        for op in quantity_edit.COUNTED:
            prior = self.start(op)
            self.g.interpret("再给我多留一份")
            plan = self.g.pending["intent"]
            self.assertEqual(quantity_edit.amounts(plan)[1], quantity_edit.amounts(prior)[1] + 1)

    def test_changed_screen_discards_edits(self):
        self.start("retrieve_some")
        self.g.pending["at"] = "old"
        self.g.interpret("改成留三份")
        self.assertIsNone(self.g.pending)
        self.g.press.assert_not_called()
        self.g.execute.assert_not_called()


@unittest.skipUnless(
    os.getenv("NH_TEN") == "1", "needs sealed data and earlier corpora"
)
class FrozenTests(unittest.TestCase):
    def test_no_unconfirmed_execution(self):
        g = client("offline")
        for name, rows in suites().items():
            hits = 0
            for i, row in enumerate(rows):
                result, _ = predict(g, row, *fixture(name))
                if result["predicted"]["op"] != "unknown":
                    self.assertEqual(result["predicted"], row["label"], (name, i))
                    hits += 1
                self.assertFalse(
                    result["attempted"] or result["stale"] or result["unexpected_keys"],
                    (name, i),
                )
            self.assertGreaterEqual(
                hits, {"edits": 60, "relative": 60, "mixed": 56, "fresh": 31}[name]
            )

    def test_conditional_and_quoted_edits_are_not_commands(self):
        g = client("offline")
        for name, rows in suites().items():
            pack, menu = fixture(name)
            for i, row in enumerate(rows):
                if row["group"] == "stop":
                    continue
                original = row["text"].rstrip("。!！")
                for text in (
                    "先别" + original,
                    "如果饿了就" + original,
                    "他说" + original,
                    original + "吗？",
                    original + "，接着等三轮",
                    original + "，还是算了",
                ):
                    result, _ = predict(g, dict(row, text=text), pack, menu)
                    self.assertEqual(
                        result["predicted"], {"op": "unknown"}, (name, i, text)
                    )
                    self.assertFalse(
                        result["attempted"]
                        or result["stale"]
                        or result["unexpected_keys"]
                    )
