"""Item resolution should keep visible descriptors but not grammatical classifiers."""

import unittest

import actions
from intents import parse


class ObjectPhrases(unittest.TestCase):
    def test_visible_names(self):
        for text, op, noun in (
            ("捡起那枚银戒指吧", "pickup", "银戒指"),
            ("拾取脚下的这枚金戒指", "pickup", "金戒指"),
            ("捡起这些金币", "pickup", "金币"),
            ("把那瓶紫色的药水捡起来", "pickup", "紫色的药水"),
            ("把这堆石头全放下", "drop", "石头"),
            ("把蜡烛全放下", "drop", "蜡烛"),
            ("把那叠绿色卷轴全部丢下", "drop", "绿色卷轴"),
            ("吃个苹果垫垫肚子", "eat", "苹果"),
            ("吃块口粮对付一下", "eat", "口粮"),
            ("吃份干粮充饥", "eat", "干粮"),
            ("从麻袋取出那本旧书", "retrieve", "旧书"),
            ("从麻袋里拿出这些衬衫", "retrieve", "衬衫"),
            ("把这些空白卷轴都塞进麻袋里", "stash", "空白卷轴"),
            ("把那本厚厚的法术书放进麻袋", "stash", "厚厚的法术书"),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse(text), {"op": op, "target": noun})
                self.assertIn(noun, text)

    def test_keep_explicit_amount(self):
        self.assertEqual(parse("把两块石头放下"), {"op": "drop_some", "target": "石头", "count": 2})
        self.assertEqual(parse("放下一份口粮"), {"op": "drop_some", "target": "口粮", "count": 1})

    def test_incomplete_or_multiple_actions(self):
        for text in (
            "把这个全放下",
            "把这堆都放下",
            "把几根蜡烛全放下",
            "把三份口粮全放下",
            "这回不要把这些苹果全放下",
            "捡起脚下的那枚",
            "捡起这些",
            "捡起那些东西",
            "捡起一枚金币",
            "捡起那枚戒指再戴上",
            "把这些金币和苹果都放下",
            "吃个垫垫肚子",
            "吃块口粮对付一下再休息",
            "吃那个充饥",
            "把这些都塞进麻袋",
            "把这些东西放进麻袋",
            "把那本放进麻袋",
            "把这些卷轴读掉再塞进麻袋",
            "把这些空白卷轴中的两张放进麻袋",
            "把一张卷轴塞进麻袋",
            "从麻袋取出那本",
            "从麻袋里拿出那个来",
            "从麻袋里拿出这个来",
            "从麻袋取出这些",
            "从麻袋取出那本旧书和苹果",
            "从麻袋取出两块石头",
            "别从麻袋取出这本书",
        ):
            with self.subTest(text=text):
                self.assertEqual(actions.normalize(parse(text)), {"op": "unknown"})
