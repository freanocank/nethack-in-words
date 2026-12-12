"""Offline tests, including the inventory visible in Trial's first room."""

import unittest
from inventory import parse_inventory, candidates


TRIAL = """                                 Weapons
                                 a - a +1 dwarvish spear (weapon in right hand)
                                 b - a blessed +0 dagger (alternate weapon; not wielded)
                                 Armor
                                 c - an uncursed +3 small shield (being worn)
                                 Comestibles
                                 d - an uncursed food ration
                                 (end)
                                                                 |..(|
                                                                 |...|
                                                                 -----
Trial the Stripling            St:18 Dx:13 Co:17 In:10 Wi:8 Ch:9 Lawful
Dlvl:1 $:0 HP:18(18) Pw:1(1) AC:6 Xp:1 T:1
"""
MIXED = """ Coins
 $ - 17 gold pieces
 Armor  ('[')
 A - an uncursed +0 pair of leather gloves (being worn; slippery)
 B - a +2 leather armor (being worn)
 C - a +1 cloak of magic resistance
 Rings
 D - an uncursed brass ring (on left hand)
 d - a ring of free action (on right hand)
 E - a +1 ring of protection
 Amulets
 F - an oval amulet (being worn)
 Tools
 g - a blindfold
 h - an uncursed brass lantern (lit)
 i - a bag containing 3 items
 Potions
 j - an effervescent potion
 k - a brown potion
 L - a blessed potion of healing
 m - a potion called healing
 n - 3 sky blue potions
 p - a purple-red potion
 Scrolls
 q - an uncursed scroll labeled FNORD
 r - 2 scrolls of identify
 Wands
 s - an ebony wand
 t - a wand of cold (0:4)
 Comestibles
 u - 3 apples
 v - a lichen corpse
 w - an uncursed food ration
 z - a partly eaten food ration
 (1 of 2)"""


def keys(items, op, target=""):
    return "".join(i["letter"] for i in candidates(items, op, target))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.trial = parse_inventory(TRIAL)
        self.mixed = parse_inventory(MIXED)

    def test_trial_gear(self):
        a, b, c, d = self.trial
        self.assertEqual(
            [a["name"], b["name"], c["name"], d["name"]],
            ["+1 矮人长矛", "祝福 +0 匕首", "未诅咒 +3 小盾牌", "未诅咒 口粮"],
        )
        self.assertEqual([x["equipped"] for x in self.trial], [True, False, True, False])
        self.assertEqual(b["slot"], "备用")
        self.assertEqual(c["raw"], "an uncursed +3 small shield (being worn)")
        for text in (
            "小盾",
            "盾",
            "衣服",
            "盔甲",
            "我的盾牌",
            "身上穿着的那件衣服",
            "穿着的小盾",
            "这面盾牌",
            "c",
            "c号",
        ):
            self.assertEqual(keys(self.trial, "takeoff", text), "c", text)
        self.assertEqual(keys(self.trial, "wear"), "")
        self.assertEqual(keys(self.trial, "wield", "备用武器"), "b")
        self.assertEqual(keys(self.trial, "wield", "匕首"), "b")
        self.assertEqual(keys(self.trial, "eat", "一份口粮"), "d")
        self.assertEqual(keys(self.mixed, "eat", "东西"), "uvwz")
        self.assertEqual(keys(self.trial, "throw", "长矛"), "a")
        self.assertEqual(keys(self.trial, "takeoff", "头盔"), "")
        self.assertEqual(keys(self.trial, "takeoff", "盾牌？"), "")
        self.assertEqual(keys(self.trial, "takeoff", "c?"), "")
        self.assertEqual(keys(self.trial, "drink", "d"), "")

    def test_equipment_states(self):
        for op, text, result in (
            ("takeoff", "衣服", "AB"),
            ("takeoff", "皮甲", "B"),
            ("takeoff", "手套", "A"),
            ("wear", "斗篷", "C"),
            ("wear", "披风", "C"),
            ("remove", "项链", "F"),
            ("remove", "戒指", "Dd"),
            ("remove", "左手的戒指", "D"),
            ("remove", "右手", "d"),
            ("puton", "戒指", "E"),
            ("puton", "眼罩", "g"),
            ("remove", "眼罩", ""),
            ("takeoff", "诅咒的盔甲", ""),
            ("takeoff", "未诅咒的盔甲", "A"),
        ):
            self.assertEqual(keys(self.mixed, op, text), result, text)

    def test_visible_properties_only(self):
        for op, text, result in (
            ("drink", "一瓶棕色药水", "k"),
            ("drink", "棕色的那瓶", "k"),
            ("drink", "药水", "jkLmnp"),
            ("drink", "治疗药水", "L"),
            ("drink", "已经鉴定过的治疗药水", "L"),
            ("drink", "healing", "L"),
            ("drink", "睡眠药水", ""),
            ("drink", "红色的药水", ""),
            ("drink", "天蓝色的", "n"),
            ("zap", "魔杖", "st"),
            ("zap", "乌木魔杖", "s"),
            ("apply", "魔杖", ""),
            ("read", "鉴定卷轴", "r"),
            ("read", "卷轴", "qr"),
            ("offer", "尸体", "v"),
            ("eat", "口粮", "wz"),
            ("eat", "一个苹果", "u"),
            ("eat", "地衣", "v"),
            ("eat", "不要苹果", ""),
            ("drink", "不是棕色的", ""),
            ("tip", "袋子", "i"),
        ):
            self.assertEqual(keys(self.mixed, op, text), result, text)
        self.assertEqual(self.mixed[0]["count"], 17)
        self.assertEqual(next(i for i in self.mixed if i["letter"] == "n")["count"], 3)
        self.assertEqual(next(i for i in self.mixed if i["letter"] == "q")["name"], "未诅咒 卷轴「FNORD」")

    def test_case_and_letter_capacity(self):
        for letter in "z$DdLt":
            self.assertEqual(keys(self.mixed, "dip", letter), letter)
        self.assertEqual(keys(self.mixed, "dip", "Ｄ"), "D")
        self.assertEqual(keys(self.mixed, "dip", "ｔ"), "t")
        self.assertEqual(keys(self.mixed, "dip", "编号D"), "D")
        self.assertEqual(keys(self.mixed, "dip", "D号"), "D")

    def test_pages_and_cutoff(self):
        page = "....   j - a brown potion\n   |   k - a blessed potion of healing\n....   Armor\n....   Z - a +3 small shield (being wor\n....   (2 of 3)\ng - hidden row"
        items = parse_inventory(page)
        self.assertEqual([i["category"] for i in items], ["potion", "potion", "armor"])
        self.assertFalse(items[-1]["equipped"])
        self.assertEqual(keys(items, "takeoff"), "")
        self.assertEqual(keys(items, "drink", "治疗药水"), "k")
        self.assertEqual(parse_inventory("You are not carrying anything.\n--More--"), [])
        self.assertEqual(parse_inventory("a - an uncursed food ration.--More--")[0]["name"], "未诅咒 口粮")

    def test_colored_rows_and_stack(self):
        s = "Weapons\na - \033[33m6 daggers\033[0m (in quiver pouch)\nTools\nb - a key\n(end)"
        a, b = parse_inventory(s)
        self.assertEqual((a["name"], a["count"], a["slot"]), ("匕首", 6, "已备妥"))
        self.assertEqual(b["name"], "钥匙")


if __name__ == "__main__":
    unittest.main()
