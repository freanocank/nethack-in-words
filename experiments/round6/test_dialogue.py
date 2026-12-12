"""Turn boundaries and acceptance tests for the opt-in client."""

import os
import unittest
from unittest.mock import Mock

import actions
import dialogue
import inventory
import rephrase
from adventure import Adventure, Adviser
from experiments.game_check import summary
from experiments.round6.evaluate import PACK, datasets, no_keys, prepare
from nhtty import Frame
from study import Clock
from test_real import isolated_game


def client():
    game = Adventure.__new__(Adventure)
    game.frame = Frame("\n @", 1, 1)
    game.frame.mode = "play"
    game.dialogue_mode = game.review_context = True
    game.adviser = None
    game.items = inventory.parse_inventory(PACK)
    game.press = no_keys
    game.execute = Mock(side_effect=no_keys)
    prepare(game, None)
    return game


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.g = client()

    def test_multi_edit(self):
        g = self.g
        g.ask("clause", dict(op="move", direction="n", count=2, clause="往北走两步"))
        for text, expected in [
            ("改成西南", ("sw", 2)),
            ("步数改成四步", ("sw", 4)),
            ("方向改成左边", ("w", 4)),
        ]:
            g.interpret(text)
            self.assertEqual(g.pending["type"], "confirm")
            self.assertEqual((g.intent["direction"], g.intent["count"]), expected)
        self.assertIn("4", dialogue.panel(g)["summary"])
        g.interpret("取消")
        g.interpret("确定")
        self.assertIsNone(g.pending)
        g.execute.assert_not_called()

    def test_unclear_or_invalid_disarms(self):
        g = self.g
        for text in (
            "我想确认一下",
            "是吧",
            "再确认一下",
            "不要了",
            "请别执行了",
            "请改成五份",
            "多来一点",
            "如果没事就改两份",
            "换成梨再丢两份",
            "改成两份，改成苹果",
            "三份还是四份",
            "等两次",
            "我确认吗",
            "他说确定",
            "确认一下",
            "好的",
            "0",
            "改成-5",
            "改成二十一步",
            "换成另一件",
        ):
            with self.subTest(text=text):
                prepare(g, dict(op="drop_some", count=1, target="苹果"))
                g.interpret(text)
                self.assertIsNone(g.pending)
                g.interpret("确定")
                g.execute.assert_not_called()

    def test_change_one_parameter(self):
        g = self.g
        prepare(g, dict(op="drop_some", count=2, target="口粮"))
        g.interpret("换成苹果，数量不变")
        self.assertEqual(actions.normalize(g.intent), dict(op="drop_some", count=2, target="苹果"))
        self.assertEqual(g.pending["intent"]["expected"], g.items[0])
        g.interpret("换成梨")
        self.assertEqual(g.pending["intent"]["expected"], g.items[2])
        g.execute = Mock()
        g.interpret("确认")
        g.execute.assert_called_once_with(g.intent, approved=True)
        self.assertEqual(g.intent["target"], "梨")
        g.interpret("确认")
        g.execute.assert_called_once()

    def test_unique_alternative_and_choose(self):
        g = self.g
        prepare(g, dict(op="eat", target="苹果"))
        g.items = g.items[:2]
        g.interpret("换成另一件")
        self.assertEqual(g.intent["target"], "口粮")
        g.ask("choose", dict(op="eat"), g.items)
        self.assertEqual(dialogue.panel(g)["examples"], ["第一个", "第二个"])
        g.interpret("第二个")
        self.assertEqual(g.pending["type"], "confirm")
        self.assertEqual(g.intent["expected"], g.items[1])
        self.assertIn("口粮", dialogue.describe(g.intent))
        g.execute.assert_not_called()

    def test_mismatched_stack(self):
        g = self.g
        prepare(g, dict(op="inspect", target="苹果"))
        g.interpret("把它放下")
        self.assertIn("整组", dialogue.describe(g.intent))
        del g.execute
        g.refresh = Mock(return_value=True)
        g.items[0]["count"] -= 1
        self.assertIn("变化", g.interpret("确定"))
        self.assertIsNone(g.pending)

    def test_stale_frame_and_inventory(self):
        g = self.g
        prepare(g, dict(op="inspect", target="苹果"))
        g.focus["at"] = "changed"
        g.interpret("吃掉它")
        self.assertIsNone(g.pending)
        prepare(g, dict(op="inspect", target="苹果"))
        g.items.append(dict(g.items[0], letter="f"))
        g.interpret("吃掉它")
        self.assertIsNone(g.pending)
        prepare(g, dict(op="inspect", target="苹果"))
        g.items.append(dict(g.items[-1], letter="f"))
        g.interpret("把它放进麻袋")
        self.assertIsNone(g.pending)
        prepare(g, dict(op="wait", count=3))
        g.pending["at"] = "old"
        g.interpret("改成两回合")
        self.assertIsNone(g.pending)
        g.execute.assert_not_called()

    def test_only_explicit_reference(self):
        g = self.g
        prepare(g, dict(op="inspect", target="苹果"))
        for text in (
            "把它留两份",
            "它里面放两份",
            "把它吃了再搜一下",
            "把它和梨一起放进麻袋",
            "把它们吃了",
            "把它丢五个",
            "把刚才那份放下",
            "把其中五个放地上",
            "把它扔掉一半",
            "你觉得吃它有用吗",
            "把它给我",
            "如果饿了就吃它",
            "把它放麻袋还是扔掉",
        ):
            with self.subTest(text=text):
                g.interpret(text)
                self.assertIsNone(g.pending)
        g.focus = None
        for text in ("把它放下", "我饿了，吃了它吧", "换成向东", "把其中一个搁地上"):
            g.interpret(text)
            self.assertIsNone(g.pending)
        g.execute.assert_not_called()

    def test_attribution_and_container_amount(self):
        for text in (
            "麻袋里那一瓶绿色药水拿出来",
            "把那一瓶红色药水统统放进麻袋里去",
            "有人让我付款",
            "就现在，店主催我付款",
            "今天，祈祷过了",
            "就现在，我已经付款了",
            "今天，正在祈祷",
            "就现在，打算祈祷",
            "如果门开着，跟东边的人聊聊",
        ):
            with self.subTest(text=text):
                model = Mock(return_value=dict(op="pray"))
                self.assertIsNone(rephrase.recover(text, model))
                model.assert_not_called()

    def test_model_veto(self):
        text = "这枚翡翠戒指，帮我戴上"
        for label in (
            dict(op="unknown"),
            dict(op="remove", target="翡翠戒指"),
            dict(op="puton", target="银戒指"),
        ):
            self.assertIsNone(rephrase.recover(text, lambda _: label))
        self.assertEqual(
            rephrase.recover(text, lambda _: dict(op="puton", target="戒指")),
            dict(op="puton", target="翡翠戒指"),
        )

    def test_model_review_and_practice(self):
        g = self.g
        g.adviser = Mock(extended=True, context=False)
        g.adviser.suggest = lambda t: dict(op="pray") if t == "向神祈祷" else dict(op="unknown")
        g.interpret("就现在，向神祈祷吧")
        self.assertEqual(g.pending["type"], "clause")
        self.assertTrue(g.intent["model_review"] and g.intent["recovered"])
        g.interpret("取消")
        prepare(g, dict(op="inspect", target="口粮"))
        self.assertEqual(actions.normalize(g.recognize("吃掉它", Clock())[0]), {"op": "unknown"})
        self.assertEqual(g.understand("吃掉它", Clock())[0]["target"], "口粮")
        g.execute.assert_not_called()

    def test_incompatible_parameter_and_changed_stack(self):
        g = self.g
        for text in ("方向改成四步", "数量改成左边", "方向不变，改成向西", "步数不变，改成五步"):
            prepare(g, dict(op="move", direction="n", count=2))
            g.interpret(text)
            self.assertIsNone(g.pending, text)
        prepare(g, dict(op="drop_some", target="苹果", count=1))
        g.items[0]["count"] -= 1
        g.interpret("改成两份")
        self.assertIsNone(g.pending)
        g.execute.assert_not_called()

    def test_mode_off(self):
        g = self.g
        g.dialogue_mode = False
        prepare(g, dict(op="wait", count=3))
        previous = g.pending
        g.interpret("改成两回合")
        self.assertIs(g.pending, previous)
        self.assertEqual(g.pending["intent"]["count"], 3)


@unittest.skipUnless(os.getenv("NH_SIX") == "1", "run with local round 5 weights")
class LocalModel(unittest.TestCase):
    def test_sealed_sets_and_no_attempt(self):
        from experiments.round6.evaluate import predict

        sets = datasets(validation=True)
        self.assertEqual([len(v) for v in sets.values()], [795, 72, 60, 24, 40, 34, 46])
        g = client()
        g.adviser = Adviser("mini6")
        self.addCleanup(g.adviser.pool.shutdown)
        g.adviser.loader.result()
        for group in ("dialogues", "new_dialogues", "final_dialogues"):
            for i, row in enumerate(sets[group]):
                result = predict(g, row)[0]
                self.assertFalse(result["attempted"], (group, i))
                if result["predicted"]["op"] != "unknown":
                    self.assertTrue(result["review"])
                    self.assertEqual(result["predicted"], row["label"], (group, i))


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "run with local game")
class RealTurns(unittest.TestCase):
    def test_reference_preview_is_read_only_and_expires(self):
        with isolated_game("archeologist") as g:
            g.dialogue_mode = True
            g.act("查看口粮的详情")
            before = summary(g)
            plan = g.preview("把它放进麻袋")
            self.assertTrue(plan["followup"])
            self.assertGreater(plan["timing"]["parse_ms"], 0)
            self.assertEqual(plan["prediction"], dict(op="stash", target="口粮"))
            self.assertIsNone(g.pending)
            self.assertEqual(g.state()["followup"]["kind"], "refer")
            g.act("查看状态")
            self.assertIsNone(g.focus)
            with self.assertRaises(ValueError):
                g.act("把它放进麻袋", typed=True, preview_id=plan["preview_id"])
            g.act("把它放进麻袋", typed=True)
            self.assertFalse(g.steps or g.pending or g.events[-1]["reviewable"])
            self.assertEqual(summary(g), before)

    def test_reject_implicit_confirmation(self):
        with isolated_game("archeologist") as g:
            g.dialogue_mode = True
            before = summary(g)
            # Starting rations can vary. Test both sides of this game's stack limit.
            count = next(item["count"] for item in g.items if "food ration" in item["raw"])
            self.assertGreater(count, 1)
            g.act("放下一份口粮")
            g.act(f"改成{count}份")
            self.assertEqual(g.pending["intent"]["count"], count)
            self.assertFalse(g.steps)
            g.act("取消")
            self.assertEqual(summary(g), before)
            for reply in ("再确认一下", "取消", f"改成{count + 1}份", "不要了", "如果安全就改成两份"):
                g.act("放下一份口粮")
                self.assertEqual(g.state()["pending"], "confirm")
                g.act(reply)
                self.assertFalse(g.pending or g.steps)
                g.act("确定")
                self.assertFalse(g.pending or g.steps)
                self.assertEqual(summary(g), before)
