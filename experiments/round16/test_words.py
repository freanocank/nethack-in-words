"""Exercise the boundary between carried items, ground items and non-commands."""

import unittest
from unittest.mock import Mock

import actions
import ground_words
import intents
from adventure import Adventure
from experiments.round16.test_pile import Script
from study import Clock


def game():
    client = Adventure.__new__(Adventure)
    client.adviser = None
    client.ground_pickups = True
    client.glances = client.locates = client.routes = client.route_steps = True
    client.reserves = client.portions = client.revisions = client.dialogue_mode = True
    client.items = []
    client.native_menu = False
    return client


class GroundWords(unittest.TestCase):
    def test_named(self):
        client = game()
        for text, expected in [
            ("把脚底下的口粮捡起来", "口粮"),
            ("捡起地上的苹果", "苹果"),
            ("我想把这儿的灯带走", "灯"),
            ("拾起这盏油灯", "油灯"),
            ("捡那把十字镐", "镐"),
            ("捡起麻袋", "麻袋"),
            ("从地上拿起听诊器", "听诊器"),
            ("pick up the food ration", "口粮"),
        ]:
            proposal, _ = client.understand(text, Clock())
            self.assertTrue(proposal.get("ground"), text)
            self.assertEqual(
                actions.normalize(proposal), dict(op="pickup", target=expected), text
            )

    def test_amounts(self):
        client = game()
        for text, n in [
            ("拿仨口粮", 3),
            ("捡俩口粮", 2),
            ("只捡起一份口粮", 1),
            ("捡起２份口粮", 2),
            ("地上的口粮，拿四份", 4),
            ("口粮捡20份", 20),
            ("捡口粮×2", 2),
        ]:
            expected = dict(op="pickup_some", target="口粮", count=n)
            self.assertEqual(
                actions.normalize(client.understand(text, Clock())[0]), expected, text
            )
            self.assertEqual(actions.validate(expected), expected)
        for n in (False, None, 0, -1, 21, 1.5):
            with self.assertRaises(ValueError):
                actions.validate(dict(op="pickup_some", target="苹果", count=n))
        with self.assertRaises(ValueError):
            actions.validate(dict(op="pickup_some", count=1))

    def test_carry_and_floor(self):
        client = game()
        for text, op in [
            ("放下麻袋", "drop"),
            ("把麻袋放地上", "drop"),
            ("丢下麻袋", "drop"),
            ("打开麻袋", "apply"),
            ("把两份口粮放进麻袋", "stash_some"),
            ("从麻袋里拿两份口粮", "retrieve_some"),
            ("拿起油灯", "wield"),
            ("我只想看一下脚下的物品，不要捡起来。", "look"),
            ("去捡钱的路咋走", "path"),
            ("地上哪儿有金币捡？", "locate"),
            ("把左边的门带上", "close"),
        ]:
            intent = client.understand(text, Clock())[0]
            self.assertEqual(intent["op"], op, (text, intent))
        for text in (
            "不要放下麻袋",
            "放下麻袋里的口粮",
            "放下麻袋吗",
            "放下两个麻袋",
            "放下麻袋再捡起来",
        ):
            self.assertNotEqual(intents.parse(text)["op"], "drop")

    def test_bad_parameters_cannot_be_recovered_by_model(self):
        client = game()
        client.pickup_filter = Mock(return_value=1.0, threshold=0.5)
        for text in (
            "捡起a",
            "捡起an",
            "捡起背包里的口粮",
            "捡地上的红苹果",
            "别捡口粮",
            "口粮和苹果一起捡",
            "捡附近的苹果",
            "捡起被诅咒的口粮",
            "捡个标价的苹果",
            "捡起麻袋里的苹果",
            "捡起口粮和听诊器",
            "捡起来再吃",
            "捡三四份口粮",
            "捡一份或者两份口粮",
            "捡21份口粮",
            "捡0份口粮",
            "捡半份口粮",
            "捡3.5份口粮",
            "捡第2个苹果",
            "如果有口粮，捡两份",
            "能捡一份口粮吗",
            "他叫我捡苹果",
        ):
            plan, _ = client.understand(text, Clock())
            self.assertNotIn(plan["op"], ("pickup", "pickup_some"), (text, plan))
        client.pickup_filter.assert_not_called()

    def test_model_cannot_invent_target(self):
        client = game()
        client.adviser = Mock(extended=False, context=False, replies=False)
        client.adviser.suggest.return_value = {"op": "pickup"}
        plan, source = client.understand("来点新鲜的", Clock())
        self.assertEqual(source, "模型")
        self.assertEqual(actions.normalize(plan), {"op": "unknown"})
        client.adviser.suggest.assert_called_once()
        for command in ("捡起来", "拾取", "捡东西"):
            self.assertTrue(client.understand(command, Clock())[0]["plain_pickup"])

    def test_model_failure_is_safe(self):
        client = game()
        text = "把掉地上的口粮捡回来"
        self.assertTrue(ground_words.parse(text)["uncertain"])
        client.pickup_filter = Mock(side_effect=TimeoutError, threshold=0.9)
        self.assertEqual(client.understand(text, Clock())[0]["op"], "unsafe")
        client.pickup_filter = Mock(return_value=0.91, threshold=0.9)
        result, source = client.understand(text, Clock())
        self.assertEqual(actions.normalize(result), dict(op="pickup", target="口粮"))
        self.assertEqual(source, "模型")

    def test_read_only_shortcuts(self):
        script = Script()
        response = script.offer("看看脚下", ("3 apples", "a key", "an oil lamp"))
        self.assertIn("苹果 × 3", response)
        self.assertEqual(
            [o["request"] for o in script.game.ground_info],
            ["捡起苹果", "捡起钥匙", "捡起油灯"],
        )
        self.assertIsNone(script.game.pending)
        self.assertEqual([r["key"] for r in script.game.steps], [":", " "])
        script = Script()
        script.offer("看看脚下", ("3 apples", "a blessed apple", "a key (15 zorkmids)"))
        self.assertFalse(any(o["request"] for o in script.game.ground_info))
