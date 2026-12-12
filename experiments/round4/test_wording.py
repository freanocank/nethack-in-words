"""Standalone parser checks. No game, model, logs or inventory required."""

import unittest

import actions
from intents import parse


class WordingTests(unittest.TestCase):
    def test_named_objects(self):
        for text, op, target in (
            ("吃掉包里那份口粮吧", "eat", "口粮"),
            ("把我背包里这颗苹果吃掉", "eat", "苹果"),
            ("食用身上那份压缩口粮", "eat", "压缩口粮"),
            ("吃掉包里的那份祝福的口粮", "eat", "祝福的口粮"),
            ("读一下刚捡到的那本法术书", "read", "法术书"),
            ("读刚捡回来的这本治疗法术书", "read", "治疗法术书"),
            ("念我刚拾到的这张鉴定卷轴", "read", "鉴定卷轴"),
            ("请把刚捡的那本旧书读一下", "read", "旧书"),
            ("把那枚玉戒指戴上试试", "puton", "玉戒指"),
            ("戴上背包里的这枚银指环试试看吧", "puton", "银指环"),
            ("将这条护身符佩戴好试试", "puton", "护身符"),
            ("擦一下这盏魔灯", "rub", "魔灯"),
            ("请擦一擦背包里的那盏油灯", "rub", "油灯"),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse(text), {"op": op, "target": target})
                self.assertIn(target, text)

    def test_read_only(self):
        for text in ("帮我数数手头还剩多少金币", "数一数我身上还有多少枚金币？", "算算钱包里剩下多少钱"):
            self.assertEqual(parse(text), {"op": "balance"}, text)
        for text in ("先看一眼脚下这格", "瞧一眼我脚底下这一格", "低头看一眼脚下有啥？"):
            self.assertEqual(parse(text), {"op": "look"}, text)

    def test_immediate_prayer(self):
        for text in ("我决定了，现在就祈祷一次", "我已经决定了, 马上向神祷告。", "我决定了，立刻祈祷"):
            self.assertEqual(parse(text), {"op": "pray"}, text)

    def test_no_inferred_target_or_count(self):
        for text in (
            "吃掉包里那份",
            "把背包里那个吃掉",
            "吃掉包里那两份口粮",
            "吃掉包里两份口粮",
            "吃掉包里那半份口粮",
            "读一下刚捡的那个",
            "读刚拾起来的那个",
            "读刚捡到的那本",
            "读刚捡到的那本东西",
            "读刚捡到的两张卷轴",
            "读刚捡到的那本法术书三次",
            "把那枚戴上试试",
            "把那两枚戒指戴上试试",
            "戴上它试试看",
            "擦一下",
            "擦一下那盏",
            "擦一下这两盏油灯",
            "擦一下它",
        ):
            self.assertEqual(parse(text)["op"], "unsafe", text)

    def test_no_action_from_conditions_questions_or_reports(self):
        for request in (
            "读刚捡的那本魔法书",
            "把这枚玉戒指戴上试试",
            "擦一下油灯",
            "吃掉背包里那份干粮",
            "我决定了，现在就祈祷一次",
        ):
            for text in (
                "她说" + request,
                "如果没事就" + request,
                "别" + request,
                request + "？",
                request + "可以吗",
                request + "再看背包",
                request + "，然后等一下",
            ):
                self.assertIn(parse(text)["op"], ("unsafe", "info"), text)
        for text in (
            "我还没决定，立刻祈祷",
            "我决定了，等一会再祈祷",
            "我决定了，现在就祈祷两次",
            "我决定了，现在就祈祷一次还是等等",
            "他决定了，现在就祈祷一次",
            "先看一眼脚下这格然后捡起来",
            "数数手头还剩多少金币再付款",
            "如果没钱就数数手头还剩多少金币",
            "他让我看一眼脚下这格",
            "怎么擦一下那盏魔灯",
            "读刚捡到的那本书和卷轴",
            "把玉戒指戴上试试换成金戒指",
        ):
            self.assertEqual(actions.normalize(parse(text)), {"op": "unknown"}, text)

    def test_existing_item_and_face_actions(self):
        self.assertEqual(parse("擦一下脸")["op"], "unsafe")
        self.assertEqual(parse("擦擦脸"), {"op": "wipe"})
        self.assertEqual(parse("摩擦一下试金石"), {"op": "rub", "target": "试金石"})
        self.assertEqual(parse("放下两份口粮"), {"op": "drop_some", "target": "口粮", "count": 2})
