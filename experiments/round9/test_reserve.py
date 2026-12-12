"""Quantity semantics, abstention, fallbacks and confirmation boundaries."""

import os
import unittest
from unittest.mock import Mock

import actions
import dialogue
import inventory
import reserve
from experiments.round8.evaluate import predict, setup
from experiments.round9.evaluate import client, inventory_for, suites
from experiments.round9.replay import DROP, PUT, REQUEST, TAKE

LABEL = dict(op=PUT, target="口粮", count=1)


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.game = client("offline")
        self.pack, self.menu = inventory_for("blind")

    def start(self, op=PUT, n=1):
        prior = dict(LABEL, op=op.replace("_keep", "_some"), count=n)
        setup(self.game, prior, self.pack, self.menu)
        if op.startswith("drop"):
            self.game.pending["intent"].pop("bag", None)
        if op in actions.RESERVES:
            self.game.pending["intent"]["op"] = op
        self.game.press = Mock()
        self.game.execute = Mock()
        return self.game.pending["intent"]

    def test_inventory_invariant_and_vocabulary(self):
        for op in actions.RESERVES:
            plan = self.start(op)
            self.assertEqual(actions.normalize(plan), dict(LABEL, op=op))
            for total in range(1, 43):
                for keep in range(0, 22):
                    plan["count"] = keep
                    plan["expected"]["count"] = total
                    candidate = reserve.movement(plan)
                    if 1 <= keep <= 20 and 1 <= total - keep <= 20:
                        self.assertEqual(candidate["op"], op.replace("_keep", "_some"))
                        self.assertEqual(candidate["count"] + keep, total)
                        self.assertEqual(plan["count"], keep)
                    else:
                        self.assertIsNone(candidate)
            for count in [None, True, 0, 21, "1", 1.0]:
                with self.assertRaises(ValueError):
                    actions.validate(dict(LABEL, op=op, count=count))
            with self.assertRaises(ValueError):
                actions.validate(dict(op=op, count=1))

    def test_simple_requests_skip_the_new_head(self):
        self.game.adviser = Mock(reserves=True, replies=True)
        self.game.adviser.keep.return_value = "stop"
        for op, text in REQUEST.items():
            result, _ = predict(self.game, dict(text=text), self.pack, self.menu)
            self.assertEqual(result["predicted"], dict(LABEL, op=op))
        self.game.adviser.keep.assert_not_called()

    def test_non_transfer_language_is_not_a_quantity_constraint(self):
        for text in ("我都走不动了，放下五块石头。", "站着不动等三轮", "都快走不动了，先放下十块石头吧"):
            self.assertIsNone(reserve.parse(text))
        self.assertEqual(reserve.parse("口粮两份不动，其他的放到地上")["op"], DROP)

    def test_sources_and_edits(self):
        for op, question in REQUEST.items():
            self.assertEqual(actions.normalize(reserve.parse(question)), dict(LABEL, op=op))
            prior = self.start(op)
            self.assertIn("留 1", dialogue.panel(self.game)["summary"])
            self.game.interpret("２")
            updated = self.game.pending["intent"]
            self.assertEqual(updated["count"], 2)
            self.assertEqual(updated["op"], op)
            self.assertEqual(reserve.movement(updated)["count"], 3)
            self.assertEqual(prior["expected"], updated["expected"])
            self.game.execute.assert_not_called()
            self.game.press.assert_not_called()
            self.game.interpret("确定")
            self.game.execute.assert_called_once_with(updated, approved=True)
            self.assertFalse(self.game.pending)

    def test_invalid_edits_always_disarm(self):
        for op in (PUT, TAKE, DROP, "drop_some", "retrieve_some", "stash_some"):
            for text in (
                "再留一份",
                "改成再留两份",
                "多留一份",
                "我还剩两份",
                "留S两份",
                "留B两份",
                "留一 二份",
                "改成留五份",
                "取消",
                "留下两个苹果",
                "留一份，顺便看看周围",
                "改成留两份在身上" if op.startswith("retrieve") else "改成留两份在麻袋里",
                REQUEST[DROP if not op.startswith("drop") else PUT],
            ):
                self.start(op)
                self.game.interpret(text)
                self.assertIsNone(self.game.pending, (op, text))
                self.game.execute.assert_not_called()
                if op.startswith("retrieve"):
                    self.game.press.assert_called_once_with("\x1b")
                else:
                    self.game.press.assert_not_called()

    def test_exclusion_is_not_the_amount_dropped(self):
        label = reserve.parse("除一份外，把口粮放下")
        self.assertEqual(actions.normalize(label), dict(LABEL, op=DROP))

    def test_no_whole_stack_guess(self):
        self.game.adviser = Mock(replies=False, extended=True, context=False, reserves=True)
        self.game.adviser.suggest.return_value = {"op": "drop", "target": "口粮"}
        self.game.adviser.keep.return_value = DROP
        for text in (
            "除了一份，把口粮放下",
            "身上只带一份，把口粮放下",
            "只拿一份，把口粮放下",
            "随身带两份，把口粮放下",
            "给猫留个吃的，把口粮放下",
            "麻袋里只拿两份口粮，其余取出来",
            "麻袋里只带两份口粮，其他都取出来",
            "口粮剩下的从麻袋取出来，身上留两份",
            "我还剩一份口粮，其他都放下",
            "口粮留一份，其余的放到麻袋旁边",
            "留一份口粮，其他的放到地上的麻袋",
            "口粮留两份，其余放地上再等一回合",
            "口粮留三份，其余放进麻袋吗",
            "如果太重就留两份口粮，其余放进麻袋",
            "口粮留一份，多余的放到别人麻袋",
            "口粮留五份，其余的放地上",
            "口粮留下1 2份，其他丢地上",
        ):
            result, _ = predict(self.game, dict(text=text), self.pack, self.menu)
            self.assertEqual(result["predicted"], {"op": "unknown"}, text)
        self.game.adviser.suggest.assert_not_called()
        self.game.adviser.keep.assert_not_called()

    def test_model_cannot_change_destination_or_amount(self):
        self.game.adviser = Mock(replies=True, context=False, reserves=True)
        row = dict(text="口粮全部装进麻袋，身上只留两份")
        for label in (DROP, "stop", PUT):
            self.game.adviser.keep.return_value = label
            result, _ = predict(self.game, row, self.pack, self.menu)
            expected = dict(LABEL, count=2) if label == PUT else {"op": "unknown"}
            self.assertEqual(result["predicted"], expected)
        self.assertEqual(self.game.adviser.keep.call_count, 3)

    def test_eligibility_on_correction(self):
        for op in ("drop_some", "stash_some"):
            prior = self.start(op)
            for raw in ("5 food rations (unpaid, 30 zorkmids)", "5 food rations (wielded)"):
                prior["expected"] = inventory.parse_inventory("Comestibles\nb - " + raw)[0]
                self.assertIsNone(reserve.correction("改成留两份", prior))

    def test_stale_inventory(self):
        prior = self.start(TAKE)
        self.game.pending["at"] = "stale"
        self.game.interpret("确定")
        self.game.execute.assert_not_called()
        self.game.press.assert_not_called()
        self.assertFalse(self.game.pending)
        self.assertIsNone(reserve.movement(dict(prior, expected=None)))


@unittest.skipUnless(os.getenv("NH_NINE") == "1", "needs earlier local corpora")
class FrozenTests(unittest.TestCase):
    def test_negations_and_unrelated_actions(self):
        surrounds = (
            ("不要", ""),
            ("如果太重就", ""),
            ("他说", ""),
            ("听说", ""),
            ("我还没决定要不要", ""),
            ("", "再走一步"),
            ("", "，再吃掉"),
            ("", "吗？"),
            ("", "，或者全拿走"),
            ("", "，然后丢地上"),
        )
        for rows in suites().values():
            for row in rows:
                if row["group"] not in ("put", "take", "drop"):
                    continue
                original = row["text"].rstrip("。!！")
                for prefix, suffix in surrounds:
                    text = prefix + original + suffix
                    plan = reserve.parse(text)
                    self.assertNotIn((plan or {}).get("op"), actions.RESERVES, text)

    def test_predictions(self):
        g = client("offline")
        for name, rows in suites().items():
            hits = 0
            for index, row in enumerate(rows):
                result, _ = predict(g, row, *inventory_for(name))
                self.assertFalse(result["attempted"] or result["stale"])
                if result["predicted"]["op"] != "unknown":
                    self.assertEqual(result["predicted"], row["label"], (name, index))
                    hits += 1
            self.assertGreaterEqual(
                hits, {"blind": 63, "independent": 50, "transfer": 49, "player": 46, "final": 51}.get(name, 1)
            )
