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
