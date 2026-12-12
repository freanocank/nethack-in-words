import unittest

from nhtty import Frame
from surroundings import describe, legend, match


def scene(tiles, x=7, y=4, pets=None):
    rows = [[" "] * 80 for _ in range(21)]
    for (tx, ty), glyph in tiles.items():
        rows[ty - 1][tx] = glyph
    rows[y - 1][x] = "@"
    screen = ["You see a fountain here. > ^"]
    screen.extend("".join(row).rstrip() for row in rows)
    screen.extend(["Trial St:18", "Dlvl:1 $:50 HP:11(11) Pw:2(2) AC:8 Xp:1 T:1"])
    return Frame("\n".join(screen), x, y, pets=pets)


class TestSurroundings(unittest.TestCase):
    def test_read_only(self):
        for query in (
            "观察周围",
            "附近有什么？",
            "四处看看",
            "请看看周围环境",
            "环顾一下四周",
            "看看地图",
            "周边有啥呀",
        ):
            self.assertTrue(match(query), query)
        for query in (
            "",
            "搜索周围",
            "寻找暗门",
            "看看脚下",
            "往左走",
            "别环顾四周",
            "附近有什么怪物然后往左走",
            "观察周围\n开门",
        ):
            self.assertFalse(match(query), query)

    def test_adjacent(self):
        frame = scene(
            {(6, 4): "|", (7, 3): "-", (7, 5): ".", (8, 5): "d", (8, 3): "d", (8, 4): "+"}, pets=[[8, 5]]
        )
        before = frame.fingerprint
        result = describe(frame)
        self.assertIn("右下是宠物 d", result)
        self.assertIn("右上是生物或雕像 d", result)
        self.assertIn("上、左是墙或开着的门", result)
        self.assertIn("右是关着的门或法术书", result)
        self.assertIn("下是地面", result)
        self.assertEqual(frame.fingerprint, before)
        self.assertEqual(frame.pets, [[8, 5]])

    def test_points(self):
        result = describe(scene({(4, 2): ">", (7, 6): "f", (11, 4): "^", (5, 4): "$"}, pets=[[7, 6]]))
        self.assertIn("左3格上2格有向下楼梯", result)
        self.assertIn("下2格有宠物 f", result)
        self.assertIn("右4格有陷阱或传送门", result)
        self.assertIn("左2格有金币", result)

    def test_bounds_and_menu(self):
        for x, y in ((1, 1), (79, 21)):
            self.assertEqual(describe(scene({}, x, y)), "相邻八格都未知。")
        self.assertIn("菜单", describe(Frame("What?\n(end)", 0, 1)))

    def test_busy_room(self):
        tiles = {(x, 4): "d" for x in range(10, 40)}
        tiles.update({(43, 4): "<", (44, 4): "d"})
        summary = describe(scene(tiles, pets=[[44, 4]]))
        self.assertIn("向上楼梯", summary)
        self.assertIn("宠物 d", summary)
        self.assertLess(len(summary), 120)

    def test_tooltips(self):
        self.assertIn("法术书", legend("+"))
        self.assertIn("墙", legend("|"))
        self.assertIn("开着的门", legend("-"))
        self.assertEqual(legend("f"), "生物或雕像")
        self.assertEqual(legend("!"), "药水")
        self.assertEqual(legend(""), "未知符号")
