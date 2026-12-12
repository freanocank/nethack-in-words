"""Regression cases for Chinese-only play and confirmation boundaries."""

import os
import unittest
from unittest.mock import Mock

import actions
import intents
import inventory
import queries
from adventure import Adventure
from nhtty import Frame, Tty
from study import Clock
from test_inventory import MIXED, TRIAL
from test_real import finish_messages, isolated_game


class PhraseTests(unittest.TestCase):
    def test_startup_waits_for_a_playable_frame(self):
        tty = Tty.__new__(Tty)
        tty.persistent = True
        splash = Frame("NetHack", 0, 0)
        play = Frame("\n  @\nDlvl:1 $:0 HP:18(18) Pw:1(1) AC:6 Xp:1 T:1", 2, 1)
        tty.read = Mock(side_effect=[splash, splash, play, play])
        self.assertIs(tty.settle(None, 5), play)

    def test_background_does_not_authorize_a_second_action(self):
        agent = Adventure.__new__(Adventure)
        agent.adviser = Mock()
        for text in ("这间房好暗，帮我开东门", "包里太满了，丢下两颗苹果", "我有点累，等两轮"):
            intent, _ = agent.recognize(text, Clock())
            self.assertTrue(intent.get("background"), text)
        for text in (
            "脱下皮甲换上锁子甲",
            "把手套脱下换成新的",
            "要是包太重了，扔下八块石头",
            "怪物在附近，先开门再走",
            "关掉西门，帮我开东门",
            "要是包里太满了，丢下两颗苹果",
            "我有点累，先别走",
            "我有点累，怎么上楼？",
            "这里太黑了，往北走还是向南走",
            "这个房间很暗，往东走，开门",
            "别管我有点累，继续等两轮",
        ):
            intent, _ = agent.recognize(text, Clock())
            self.assertEqual(actions.normalize(intent), {"op": "unknown"}, text)
        agent.adviser.suggest.assert_not_called()

    def test_scene_and_action_combinations(self):
        agent = Adventure.__new__(Adventure)
        agent.adviser = None
        for prefix in ("我在门口", "石头太沉了", "伤口有点疼", "这扇门卡住了"):
            for request, expected in (
                ("扔下两份口粮", dict(op="drop_some", target="口粮", count=2)),
                ("仔细搜三遍", dict(op="search", count=3)),
                ("查看状态", dict(op="status")),
                ("先别穿靴子", dict(op="unknown")),
                ("关门然后往南走", dict(op="unknown")),
            ):
                intent, _ = agent.recognize(prefix + "，" + request, Clock())
                self.assertEqual(actions.normalize(intent), expected, (prefix, request))

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs game")
    def test_context_confirmation(self):
        with isolated_game() as g:
            before = g.frame.snapshot()
            text = "这里有点危险，往西挪一格"
            plan = g.preview(text)
            self.assertEqual(plan["prediction"], dict(op="move", count=1, direction="w"))
            g.act(text, typed=True, preview_id=plan["preview_id"])
            self.assertEqual(g.pending["type"], "confirm")
            self.assertFalse(g.steps)
            g.act("取消")
            self.assertEqual(before, g.frame.snapshot())
            g.act("刚进了房间，观察周围")
            self.assertEqual(g.events[-1]["prediction"], dict(op="around"))
            self.assertFalse(g.steps)

    def test_incomplete_reference_is_not_all_matching_items(self):
        items = inventory.parse_inventory(TRIAL)
        for phrase in ["我身上的", "穿着的", "这面", "那件", "背包里的这面"]:
            self.assertFalse(inventory.candidates(items, "takeoff", phrase))
            self.assertEqual(intents.parse("脱下" + phrase)["op"], "unsafe")
        self.assertEqual(len(inventory.candidates(items, "takeoff", "这面盾牌")), 1)

    def test_quantity(self):
        for text, count in (("放下一份口粮", 1), ("把背包里的两份口粮放下", 2), ("丢下12份口粮", 12)):
            expected = dict(op="drop_some", count=count, target="口粮")
            self.assertEqual(actions.validate(intents.parse(text)), expected)
        for text in (
            "放下半份口粮",
            "放下三份",
            "放下几份食物",
            "丢掉0瓶药",
            "放下21个苹果",
            "捡起一份口粮",
        ):
            self.assertEqual(intents.parse(text)["op"], "unsafe", text)
        for invalid in [dict(count=True, target="口粮"), dict(count=2), dict(target="口粮")]:
            with self.assertRaises(ValueError):
                actions.validate(dict(op="drop_some", **invalid))
        agent = Adventure.__new__(Adventure)
        agent.adviser = Mock()
        agent.adviser.suggest.return_value = {"op": "drop", "target": "口粮"}
        self.assertEqual(agent.recognize("留两份口粮在地上", Clock())[0]["op"], "unsafe")

    def test_reordered_requests(self):
        for text, expected in (
            ("我包里还带了些什么来着？", dict(op="inventory")),
            ("仔细查查包里的铜戒指", dict(op="inspect", target="铜戒指")),
            ("包里这枚戒指，给我看一下信息", dict(op="inspect", target="戒指")),
            ("请把这件斗篷给我穿上呗", dict(op="wear", target="斗篷")),
            ("把外层那件披风脱了吧", dict(op="takeoff", target="披风")),
            ("左手的指环先摘下来", dict(op="remove", target="左手的指环")),
            ("把东边那扇门带上", dict(op="close", direction="e")),
            ("在原地仔细搜三遍", dict(op="search", count=3)),
            ("用钥匙将西北门的锁解开", dict(op="apply", target="钥匙", direction="nw")),
        ):
            self.assertEqual(intents.parse(text), expected, text)

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs game")
    def test_counted_drop(self):
        with isolated_game("archeologist") as g:

            def stack():
                return next(i for i in g.items if "food ration" in i["raw"])

            start, letter, count = g.frame.stats["turn"], stack()["letter"], stack()["count"]
            self.assertGreater(count, 1)
            g.act("放下二十份口粮")
            self.assertIn("不足", g.events[-1]["reply"])
            self.assertIsNone(g.pending)
            g.act("放下口粮")
            self.assertIn(f"× {count}（整组）", g.events[-1]["reply"])
            g.act("取消")
            self.assertEqual(g.frame.stats["turn"], start)
            text = "把一份口粮放下"
            plan = g.preview(text)
            g.act(text, typed=True, preview_id=plan["preview_id"])
            self.assertEqual(g.pending["type"], "confirm")
            self.assertIn(f"× 1（共有 {count}）", g.events[-1]["reply"])
            self.assertEqual(g.frame.stats["turn"], start)
            g.act("确定")
            self.assertIn("1" + letter, [s["key"] for s in g.steps])
            finish_messages(g)
            self.assertTrue(g.refresh())
            self.assertEqual(stack()["count"], count - 1)
            self.assertEqual(g.frame.stats["turn"], start + 1)

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs game")
    def test_missing_target_keeps_shield(self):
        with isolated_game() as g:
            start = g.frame.snapshot()
            for text in ["脱下这面", "脱下身上的", "脱下我穿着的"]:
                g.act(text)
                self.assertFalse(g.steps)
                self.assertIsNone(g.pending)
                self.assertEqual(g.frame.snapshot(), start)

    def test_read_only(self):
        items = inventory.parse_inventory(MIXED)
        text = "我只是想看看这瓶药，别喝"
        self.assertEqual(intents.parse(text), {"op": "inspect", "target": "药"})
        summary = queries.describe(items, "治疗药水")
        self.assertIn("L ·", summary)
        self.assertNotIn("m ·", summary)
        self.assertIn("没找到", queries.describe(items, "消失药水"))
        self.assertIn("D ·", queries.describe(items, "左手的戒指"))
        self.assertNotIn("d ·", queries.describe(items, "左手的戒指"))
        for sentence in ("我欠店主多少钱？", "看看账单，别付款", "查账", "我有多少金币"):
            self.assertEqual(intents.parse(sentence), {"op": "balance"})
        self.assertNotIn("欠款", queries.balance("Your wallet is empty."))
        self.assertIn("本店没有余额或欠款", queries.balance("You have no credit or debt in here."))
        report = queries.balance(
            "Your wallet contains 10 zorkmids.  You have no credit in here.  You owe Izchak 9 zorkmids."
        )
        self.assertIn("10 枚金币", report)
        self.assertIn("欠 Izchak 9 枚金币", report)

    def test_question_cannot_become_action(self):
        agent = Adventure.__new__(Adventure)
        agent.adviser = Mock()
        agent.adviser.suggest.return_value = {"op": "drink", "target": "水"}
        query = "我还剩多少血啊？"
        result, source = agent.recognize(query, Clock())
        self.assertEqual(source, "模型")
        self.assertEqual(actions.normalize(result), {"op": "unknown"})
        agent.adviser.suggest.return_value = {"op": "status"}
        self.assertEqual(agent.recognize(query, Clock())[0], {"op": "status"})

    def test_one_request(self):
        for text in ["我已经站在楼梯上了，去下一层", "脚下是下行楼梯，下去"]:
            self.assertEqual(intents.parse(text), {"op": "descend"})
        for text in [
            "假如我站在楼梯上，去下一层",
            "先站在楼梯上，再去下一层",
            "脚下是上行楼梯，下去",
            "别打开我脚下那个箱子的菜单",
            "等我点头才下楼",
            "别看脚下，开门",
            "从麻袋里拿出它",
            "把之前的塞进麻袋",
            "不喝水，吃口粮",
            "她问我欠店主多少钱？",
        ]:
            self.assertEqual(actions.normalize(intents.parse(text)), {"op": "unknown"}, text)

    @unittest.skipUnless(os.getenv("NH_REAL") == "1", "needs game")
    def test_only_queries_and_confirm(self):
        with isolated_game() as g:
            start = g.frame.stats.copy()
            g.act("看看背包里的口粮")
            self.assertIn("口粮", g.events[-1]["reply"])
            self.assertEqual([s["key"] for s in g.steps], ["i", "\x1b"])
            g.act("我欠店主多少钱？")
            self.assertEqual([s["key"] for s in g.steps], ["$"])
            self.assertIn("钱包", g.events[-1]["reply"])
            self.assertEqual(g.frame.stats, start)
            g.act("看脚下")
            finish_messages(g)
            self.assertEqual(g.steps[0]["key"], ":")
            before = g.frame.snapshot()
            g.act("看脚下")
            self.assertEqual(g.frame.snapshot(), before)
            self.assertEqual(g.steps, [])
            g.act("查看背包")
            g.act("看脚下")
            self.assertEqual(g.steps[0]["key"], ":")
            finish_messages(g)
            self.assertEqual(g.act("吃口粮")["pending"], "confirm")
            for text in ("向南走", "继续", "确定吗？", "", "先别吃"):
                self.assertEqual(g.act(text)["pending"], "confirm")
                self.assertFalse(g.steps)
            self.assertIsNone(g.act("取消")["pending"])
            self.assertEqual(g.frame.stats, start)
