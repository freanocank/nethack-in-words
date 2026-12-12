"""Route only an explicit map inspection and verify the native event with two roles."""

import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import actions
import glance
from adventure import Adventure
from experiments.round11.replay import unchanged
from nhtty import DIR_CN, OFFSET
from study import Clock
from test_real import isolated_game
from test_surroundings import scene


class CommandTests(unittest.TestCase):
    def test_targets(self):
        for target in (*OFFSET, "pet", "+", "$", "0,1", "78,21"):
            label = dict(op="glance", target=target)
            self.assertEqual(actions.validate(label), label)
        for target in (
            "@",
            "near",
            "",
            1,
            "0,0",
            "79,5",
            "12,22",
            "-1,2",
            "3,1\n",
            "1,3;",
        ):
            with self.assertRaises(ValueError):
                actions.validate(dict(op="glance", target=target))
        self.assertEqual(actions.normalize(dict(op="glance")), {"op": "unknown"})

    def test_directions(self):
        for d, label in DIR_CN.items():
            self.assertEqual(glance.parse(f"看看{label}边那一格")["target"], d)
        self.assertEqual(glance.parse("地图上的「+」是什么")["target"], "+")
        self.assertEqual(glance.parse("瞧瞧 ＄")["target"], "$")
        self.assertEqual(glance.parse("我养的那只是什么动物")["target"], "pet")
        self.assertEqual(
            glance.parse("远看坐标 ０，１"), dict(op="glance", target="0,1")
        )

    def test_one_location_or_two_actions(self):
        for horizontal, ew in (("左", "w"), ("东", "e")):
            for vertical, ns in (("上", "n"), ("南", "s")):
                target = ns + ew
                for a, b in ((horizontal, vertical), (vertical, horizontal)):
                    for join in ("再往", "，向", ""):
                        question = f"我往{a}一格{join}{b}一格，那儿是什么"
                        self.assertEqual(
                            glance.parse(question)["target"], target, question
                        )
                    text = f"往{a}走一格，再往{b}一格看看"
                    self.assertEqual(glance.parse(text), glance.rejected())
        for question in (
            "左一格再左一格是什么",
            "看看上面一格和右边一格",
            "往东一格再往西一格是什么",
            "左边一格上去两格是什么",
            "为什么有些门标成加号",
            "看看东边很远的东西",
            "右一格，向下两格，那里是什么",
            "右边一格再往下一格，左边一格是什么",
        ):
            self.assertEqual(glance.parse(question), glance.rejected(), question)

    def test_other_actions(self):
        for text in (
            "看下背包",
            "看看脚底下",
            "搜上五次",
            "看看地图",
            "列下我的随身物品",
            "右边开门",
            "往上面走",
            "看看身上有什么",
            "打量下四周",
            "上楼",
            "放下两份口粮",
            "我把地图看反了，往北走",
            "左边那片还是黑的，我往上走",
            "查看装备",
            "看看钱包",
        ):
            self.assertIsNone(glance.parse(text), text)

    def test_no_partial_match(self):
        for text in (
            "别看加号",
            "要是有宠物就帮我看看",
            "左边右边都是什么",
            "看看宠物然后走一步",
            "看看左边再拿出来",
            "等安全了帮我瞧瞧 $ 那格",
            "看看最南边墙角那个东西",
            "正上方隔了一格的那个是什么",
            "现在有必要看看右边那格是什么吗？",
            "查看地图上的 $ 会消耗回合吗",
            "瞧瞧右上第十一格",
            "右边12格是什么",
            "瞅瞅右边第二格",
            "远看坐标 9,0",
            "远看坐标 1,2，往上走",
            "“看看宠物”是啥意思",
            "看看地图右上角",
            "看看美元和加号",
            "我不是让你看左边",
            "看看西北\n存档",
            "右边有什么隐藏的陷阱",
        ):
            self.assertEqual(glance.parse(text), glance.rejected(), text)

    def test_only_discard_separate_no_motion_clauses(self):
        for text in ("别动，看看右边", "看看右边，别走过去", "先不捡，看看右边"):
            self.assertEqual(glance.parse(text)["target"], "e", text)
        for text in (
            "从右边进去看看",
            "不要看右边",
            "我没让你看看右边",
            "先看看右边，再进门",
        ):
            self.assertEqual(glance.parse(text), glance.rejected(), text)

    def test_modified_requests_do_not_trigger_an_inspection(self):
        import json
        from pathlib import Path

        variants = (
            "先别{}",
            "不要{}",
            "“{}”这句是例子",
            "{}然后往北走",
            "如果没怪就{}",
            "{}，算了",
            "他说{}",
            "假如我想{}，该怎么做",
            "过会儿{}",
            "{}，先别动手",
            "{}，顺便捡钱",
            "{}，我说错了",
            "先别急着{}",
            "快看！{}，接着开门",
        )
        for name in ("blind", "second", "third", "challenge"):
            cases = json.loads(Path(__file__).with_name(name + ".json").read_bytes())
            for row in cases:
                if not row["target"]:
                    continue
                for template in variants:
                    text = template.format(row["text"].strip("。！？，?"))
                    self.assertNotEqual(
                        (glance.parse(text) or {}).get("op"), "glance", text
                    )

    def test_never_pick_an_arbitrary_match(self):
        g = SimpleNamespace(
            frame=scene({(1, 1): "+", (2, 2): "+"}, pets=[[6, 3], [8, 4]]),
            press=Mock(side_effect=AssertionError),
        )
        for target in ("+", "pet"):
            self.assertIn("2 个", glance.inspect(g, target))
        self.assertIn("没有显示", glance.inspect(g, "$"))
        g.press.assert_not_called()

    def test_only_uncertain_phrasings_invoke_the_optional_classifier(self):
        g = Adventure.__new__(Adventure)
        g.glances = True
        g.adviser = SimpleNamespace(glances=True, glance=Mock(return_value=False))
        for text in ("看看宠物", "远看坐标 1,1", "右上角是什么", "看看下面"):
            self.assertEqual(g.recognize(text, Clock())[0]["op"], "glance", text)
        self.assertEqual(g.recognize("别看宠物", Clock())[0], glance.rejected())
        g.adviser.glance.assert_not_called()
        question = "帮忙辨认一下这个加号是什么意思"
        self.assertEqual(g.recognize(question, Clock())[0], glance.rejected())
        g.adviser.glance.assert_called_once_with(question)
        g.adviser.glance.side_effect = TimeoutError
        self.assertEqual(g.recognize(question, Clock())[0]["error"], "TimeoutError")


@unittest.skipUnless(os.getenv("NH_REAL") == "1", "local vanilla game")
class LiveCommandTests(unittest.TestCase):
    def test_preview_inspect_and_point(self):
        for role in ("valkyrie", "archeologist"):
            with self.subTest(role=role), isolated_game(role) as g:
                self.assertFalse(g.state()["glances"])
                self.assertNotIn("glance", {a["op"] for a in g.state()["actions"]})
                g.glances = g.dialogue_mode = g.reserves = g.revisions = g.portions = (
                    True
                )
                original, pack = g.frame, deepcopy(g.items)
                x, y = original.pets[0]
                direction = next(
                    d
                    for d, (dx, dy) in OFFSET.items()
                    if (original.x + dx, original.y + dy) == (x, y)
                )
                before = len(g.steps)
                preview = g.preview("看看宠物")
                self.assertEqual(
                    preview["prediction"], {"op": "glance", "target": "pet"}
                )
                self.assertEqual(len(g.steps), before)
                first = None
                for text, ticket in (
                    ("看看宠物", preview["preview_id"]),
                    (f"远看坐标 {x},{y}", None),
                    (f"看看{DIR_CN[direction]}边那一格", None),
                ):
                    state = g.act(text, typed=True, preview_id=ticket)
                    event = state["events"][-1]
                    result = event["glance"]
                    self.assertIn(result["detail"], ("tame kitten", "tame little dog"))
                    self.assertIn(result["detail"], event["reply"])
                    self.assertIn(result["detail"], event["message"])
                    self.assertEqual((result["x"], result["y"]), (x, y))
                    first = first or result
                    self.assertEqual(result, first)
                    self.assertEqual(g.steps[-1]["key"], ";")
                    unchanged(g, original)
                for text in (
                    "远看坐标 80,99",
                    "别看宠物",
                    f"远看坐标 {original.x},{original.y}",
                    "看看周围",
                ):
                    event = g.act(text)["events"][-1]
                    self.assertNotIn("glance", event)
                    self.assertEqual(g.steps, [])
                    unchanged(g, original)
                self.assertTrue(g.refresh())
                self.assertEqual(g.items, pack)
                unchanged(g, original)
