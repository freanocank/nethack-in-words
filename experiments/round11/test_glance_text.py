"""Translate a verified location, keeping uncertain and unfamiliar details intact."""

import unittest

from farlook import Glance
from glance_text import describe


def report(glyph, detail):
    return describe(Glance(True, glyph, detail, f"{glyph}        map description ({detail})"))


class GlanceTextTests(unittest.TestCase):
    def test_same_map_symbol_different_features(self):
        for glyph, detail, label in (
            ("+", "closed door", "关着的门"),
            ("+", "a spellbook", "法术书"),
            ("-", "wall", "墙"),
            ("-", "open door", "开着的门"),
            ("|", "grave", "墓碑"),
            (".", "floor of a room", "房间地面"),
            (".", "doorway", "门口"),
            (".", "ice", "冰面"),
            ("{", "sink", "水槽"),
            ("{", "fountain", "喷泉"),
            (">", "staircase down", "向下楼梯"),
            ("<", "ladder up", "向上梯子"),
            ("<", "branch staircase up", "分支上行楼梯"),
            (">", "branch staircase down", "分支下行楼梯"),
            ("<", "branch ladder up", "分支上行梯子"),
            (">", "branch ladder down", "分支下行梯子"),
            ("(", "a chest", "宝箱"),
            ("(", "a large box", "大箱子"),
            ("!", "a red potion", "红色药水"),
            ("%", "2 food rations", "口粮 × 2"),
        ):
            with self.subTest(detail=detail):
                line = report(glyph, detail)
                self.assertIn(label, line)
                self.assertIn(detail, line)
        self.assertNotIn("锁", report("+", "closed door"))

    def test_no_effect_inferred_from_book_cover(self):
        self.assertEqual(report("+", "a dusty spellbook"), "蒙尘的法术书（a dusty spellbook）")
        self.assertEqual(report("+", "a cloth spellbook"), "布面法术书（a cloth spellbook）")
        self.assertEqual(report("+", "an orange spellbook"), "橙色法术书（an orange spellbook）")

    def test_only_visible_gold_amounts(self):
        self.assertEqual(report("$", "a gold piece"), "1 枚金币（a gold piece）")
        self.assertEqual(report("$", "17 gold pieces"), "17 枚金币（17 gold pieces）")
        unknown = report("$", "some gold pieces")
        self.assertIn("金币", unknown)
        self.assertIn("数量未注明", unknown)
        self.assertNotRegex(unknown, r"[0-9]")

    def test_only_tame_animals_are_called_pets(self):
        self.assertIn("宠物小狗", report("d", "tame little dog"))
        self.assertIn("宠物小猫", report("f", "tame kitten"))
        self.assertIn("和平的狗", report("d", "peaceful dog"))
        for detail in ("kitten", "a dog", "peaceful dog", "jackal", "a figurine of a tame kitten"):
            self.assertNotIn("宠物", report("d", detail))

    def test_creatures_and_their_statues_are_distinct(self):
        self.assertEqual(report("d", "a statue of a fox"), "狐狸雕像（a statue of a fox）")
        self.assertEqual(report("k", "kobold"), "狗头人（kobold）")
        self.assertEqual(report("d", "a fox"), "狐狸（a fox）")
        self.assertEqual(report("%", "2 orc corpses"), "兽人的尸体 × 2（2 orc corpses）")
        self.assertEqual(report("d", "a statue of a dog named Kit"), "雕像（a statue of a dog named Kit）")
        self.assertIn("守序阵营", report("_", "lawful altar"))
        self.assertIn("卷轴", report("?", "a scroll labeled VERR YED HORRE"))
        self.assertNotIn("宠物", report("f", "a statue of a tame kitten"))

    def test_unrecognized_descriptions_are_not_guessed(self):
        for detail in ("a scroll called Magic", "an unfamiliar shape", "a potion named closed door"):
            self.assertEqual(report("+", detail), f"原版显示「{detail}」。")
        result = Glance(False, "+", "closed door", "old message", "stale")
        self.assertNotIn("门", describe(result))
        self.assertNotIn("closed door", describe(result))
