import os
import unittest
from unittest.mock import Mock

import actions
import intents
import inventory
import sacks
from nhtty import Frame
from test_real import finish_messages, isolated_game


class SackTests(unittest.TestCase):
    def test_stack_placement(self):
        for op, noun, phrases in (
            (
                "stash",
                "蓝色药水",
                [
                    "帮忙把背包里那一整组蓝色药水收进我随身的麻袋",
                    "蓝色药水这一组都放麻袋里",
                    "往麻袋里塞进整组蓝色药水",
                ],
            ),
            (
                "retrieve",
                "幸运饼干",
                [
                    "从麻袋里面把整叠幸运饼干拿出来",
                    "我随身携带的麻袋里头的幸运饼干全取出来备用",
                    "取回我身上麻袋里的幸运饼干",
                    "把幸运饼干从麻袋里拿回来",
                    "从麻袋里拿幸运饼干出来",
                ],
            ),
        ):
            for text in phrases:
                self.assertEqual(intents.parse(text), {"op": op, "target": noun}, text)
        for text in (
            "随身那只麻袋里都放了些什么？",
            "查查麻袋里头还剩啥",
            "只看看麻袋里面的清单，不取东西",
        ):
            self.assertEqual(intents.parse(text), {"op": "sack_contents"}, text)

    def test_ambiguous_and_chained_transfers_block_model(self):
        for text in (
            "把左手戒指摘了放进麻袋",
            "把斗篷脱下塞麻袋里",
            "把靴子穿上再装进麻袋",
            "把口粮吃掉后放进麻袋",
            "捡起苹果放在麻袋里",
            "我没说要把口粮全装进麻袋",
            "往麻袋里放半份口粮",
            "从麻袋里拿些口粮出来",
            "把背包里那几个苹果放回麻袋",
            "从麻袋里掏三颗宝石",
            "把那一叠放到麻袋中",
            "从麻袋里取出这整组",
            "从麻袋里取出我的那一组",
            "把它整组放进麻袋",
            "麻袋里的口粮都取出来吃",
            "从麻袋里取出剩下的口粮",
            "从麻袋里取出口粮和苹果",
            "从麻袋里取出整组试金石，算了",
        ):
            self.assertIn(intents.parse(text)["op"], ("unsafe", "info"), text)

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_real_natural_stack_forms(self):
        with isolated_game("archeologist") as g:
            original = next(i for i in g.items if "food ration" in i["raw"])
            for text in ("把左手戒指摘了放进麻袋", "把几份口粮放进麻袋", "把口粮吃掉放进麻袋"):
                self.assertIsNone(g.act(text, typed=True)["pending"])
                self.assertEqual(g.steps, [])
            self.assertEqual(g.act("口粮这整组都收进麻袋里", typed=True)["pending"], "confirm")
            self.assertEqual(g.pending["intent"]["expected"], original)
            g.act("确定")
            finish_messages(g)
            turn = g.frame.stats["turn"]
            self.assertNotIn(original, g.items)
            g.act("麻袋里头都装了什么？", typed=True)
            self.assertIn(f"口粮 × {original['count']}", g.events[-1]["reply"])
            for text in ("从麻袋里拿点口粮出来", "麻袋里头的口粮全拿出来吃掉", "从麻袋里取出这一组"):
                self.assertIsNone(g.act(text, typed=True)["pending"])
                self.assertEqual(g.steps, [])
            self.assertEqual(g.act("从麻袋里把口粮全拿出来备用", typed=True)["pending"], "confirm")
            self.assertEqual(g.frame.stats["turn"], turn)
            self.assertEqual(g.pending["intent"]["expected"]["count"], original["count"])
            g.act("确定")
            finish_messages(g)
            self.assertEqual(
                sum(i["count"] for i in g.items if "food ration" in i["raw"]), original["count"]
            )

    def test_requests(self):
        for text, expected in [
            ("把口粮放进麻袋", {"op": "stash", "target": "口粮"}),
            ("拿出麻袋里的食物再吃", {"op": "unsafe"}),
            ("从随身的麻袋里取出苹果，别的留在里面。", {"op": "retrieve", "target": "苹果"}),
            ("看看麻袋里有什么", {"op": "sack_contents"}),
            ("看看麻袋里有什么？", {"op": "sack_contents"}),
            ("打开我身上的麻袋", {"op": "apply", "target": "麻袋"}),
        ]:
            self.assertEqual(intents.parse(text), expected)
        for text in [
            "不要把口粮放进麻袋",
            "假设把口粮放进麻袋",
            "从麻袋里取出我的",
            "从麻袋里取出口粮的话",
            "从麻袋里取出口粮？",
            "从麻袋里拿出一个苹果",
            "把两份口粮放进麻袋",
            "如果把试金石放进麻袋呢？",
            "从麻袋里取出苹果然后吃掉",
            "把口粮和试金石放进麻袋",
        ]:
            self.assertEqual(actions.normalize(intents.parse(text)), {"op": "unknown"}, text)
        for op in sacks.OPS:
            with self.assertRaises(ValueError):
                actions.validate({"op": op})

    def test_no_guessing(self):
        for raw in [
            "a bag",
            "an oilskin sack",
            "a bag of tricks",
            "a bag named sack",
            "a sack (unpaid, 5 zorkmids)",
        ]:
            self.assertFalse(sacks._ordinary(inventory.parse_inventory("Tools\na - " + raw)[0]))
        g = Mock()
        g.items = inventory.parse_inventory("Tools\nh - a sack\nk - an empty sack\n(end)")
        self.assertIn("唯一", sacks.execute(g, {"op": "sack_contents"}, False, "a", Mock()))
        g.press.assert_not_called()

    def test_menu_mismatch_never_commits(self):
        g = Mock()
        prompt = "Take out what?"
        row = "b - a food ration"
        g.frame = Frame(prompt + "\n" + row + "\n(end)", 0, 2)
        g.press.return_value = Frame(prompt + "\nb + a tripe ration\n(end)", 0, 2)
        self.assertFalse(sacks._select(g, row, prompt))
        g.press.assert_called_once_with("b")
        for page in ["b + a food ration\n(end)", "b - a food ration\n(1 of 2)"]:
            g.press.reset_mock()
            g.frame = g.press.return_value = Frame(prompt + "\n" + page, 0, 2)
            self.assertIsNone(sacks._contents(g))
            g.press.assert_called_once_with("o")
        for extra in ["a - an apple", "b - an apple named foo (end)"]:
            g.frame = Frame(prompt + "\na - 3 food rations\n" + extra + "\nc - a food ration\n(end)", 0, 4)
            self.assertIsNone(sacks._contents(g))

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_sack_round_trip(self):
        with isolated_game("archeologist") as g:

            def request(text):
                plan = g.preview(text)
                return g.act(text, typed=True, preview_id=plan["preview_id"])

            def reply():
                return g.events[-1]["reply"]

            original = next(i for i in g.items if "food ration" in i["raw"])
            self.assertEqual(g.frame.mode, "play")
            request("看看麻袋里有什么")
            self.assertIn("空", reply())
            self.assertEqual(request("把口粮放进麻袋")["pending"], "confirm")
            for text in ("右", "继续"):
                self.assertEqual(g.act(text)["pending"], "confirm")
                self.assertEqual(g.steps, [])
            g.act("取消")
            self.assertIn(original, g.items)
            for name in ["口粮", "试金石"]:
                self.assertEqual(request(f"把{name}放进麻袋")["pending"], "confirm")
                self.assertIn(name, reply())
                g.act("确定")
                finish_messages(g)
                self.assertFalse(any(name in item["name"] for item in g.items))
            turn = g.frame.stats["turn"]
            request("看看麻袋里有什么")
            self.assertIn("口粮", reply())
            self.assertIn("试金石", reply())
            request("从麻袋里取出苹果")
            self.assertIn("没有取出", reply())
            self.assertEqual(request("从麻袋里拿出口粮")["pending"], "confirm")
            self.assertEqual(g.frame.mode, "menu")
            self.assertIn(str(original["count"]), reply())
            self.assertEqual(g.act("继续")["pending"], "confirm")
            self.assertEqual(g.steps, [])
            g.act("取消")
            self.assertEqual(g.frame.stats["turn"], turn)
            self.assertNotIn(original, g.items)
            self.assertEqual(request("从麻袋里拿出口粮")["pending"], "confirm")
            self.assertNotEqual(original["letter"], g.pending["intent"]["expected"]["letter"])
            g.act("确定")
            finish_messages(g)
            self.assertEqual(
                sum(i["count"] for i in g.items if "food ration" in i["raw"]), original["count"]
            )
            self.assertGreater(g.frame.stats["turn"], turn)
            request("看看麻袋里有什么")
            self.assertIn("试金石", reply())
            self.assertNotIn("口粮", reply())
            self.assertEqual(g.frame.mode, "play")
