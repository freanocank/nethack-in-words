import unittest

import inventory
from intents import parse


class TestIntents(unittest.TestCase):
    def test_trial(self):
        for text in ("看看贝背包", "包里有啥？", "打开我的背包", "身上有什么东西?", "查看物品栏"):
            self.assertEqual(parse(text), {"op": "inventory"}, text)
        for target in ("衣服", "盔甲"):
            self.assertEqual(parse("脱" + target), {"op": "takeoff", "target": target})
        self.assertEqual(parse("往上走"), {"op": "move", "direction": "n", "count": 1})

    def test_directions(self):
        for a, b, d in zip(
            "上 下 左 右 左上 右上 左下 右下".split(),
            "北 南 西 东 西北 东北 西南 东南".split(),
            "n s w e nw ne sw se".split(),
        ):
            for text in (f"向{a}走两步", f"往{b}移动2格", f"请朝{b}方向走二格吧"):
                self.assertEqual(parse(text), {"op": "move", "direction": d, "count": 2}, text)
            for text, op in (
                (f"把{a}边的门打开", "open"),
                (f"踢开{a}边的门", "kick"),
                (f"关上{b}面的门", "close"),
                (f"解除{a}方的陷阱", "untrap"),
            ):
                self.assertEqual(parse(text), {"op": op, "direction": d}, text)
        self.assertEqual(parse("向左扔出 A"), {"op": "throw", "target": "A", "direction": "w"})

    def test_unlock_door(self):
        items = inventory.parse_inventory("Tools\na - a key\nb - a skeleton key\nc - a lock pick\n(end)")
        for text, direction, target, letters in (
            ("拿钥匙给右边那扇门解锁", "e", "钥匙", "ab"),
            ("用钥匙解锁左边的门", "w", "钥匙", "ab"),
            ("请用背包里的万能钥匙把东北方的房门解锁", "ne", "万能钥匙", "b"),
            ("用钥匙解开下方大门的锁", "s", "钥匙", "ab"),
            ("使用钥匙给右下角的门开锁", "se", "钥匙", "ab"),
        ):
            with self.subTest(text=text):
                intent = parse(text)
                self.assertEqual(intent, {"op": "apply", "target": target, "direction": direction})
                options = inventory.candidates(items, intent["op"], intent["target"])
                self.assertEqual("".join(item["letter"] for item in options), letters)

    def test_lock_requests_never_fall_through_to_model(self):
        for text in (
            "拿钥匙给那扇门解锁",
            "解锁右边那扇门",
            "用钥匙给右边解锁",
            "用钥匙开右边的门",
            "把右门锁上",
            "用钥匙给右门上锁",
            "拿钥匙给右边那扇门解锁？",
            "怎么用钥匙解锁右门",
            "别拿钥匙给右边那扇门解锁",
            "如果门锁着就开锁",
            "拿钥匙给右边那扇门解锁再打开",
            "用钥匙给左门解锁并上锁",
            "用钥匙解锁右边的门往东走",
            "用钥匙把左边右边的门解锁",
        ):
            self.assertIn(parse(text)["op"], ("unsafe", "info"), text)
        self.assertEqual(parse("使用钥匙"), {"op": "apply", "target": "钥匙"})
        self.assertEqual(parse("使用开锁器"), {"op": "apply", "target": "开锁器"})
        self.assertEqual(parse("穿上锁子甲"), {"op": "wear", "target": "锁子甲"})

    def test_look_only(self):
        for text in ("看脚下，别捡", "只看看脚下，别下楼", "看一下脚下有什么,不要拾取"):
            self.assertEqual(parse(text), {"op": "look"}, text)
        for text in ("别看脚下", "看脚下，别捡然后开门", "如果没事就看脚下，别下楼", "看脚下，捡起来"):
            self.assertEqual(parse(text), {"op": "unsafe"}, text)

    def test_repeat(self):
        for text, op, n in [
            ("搜索一下", "search", 1),
            ("找暗门三次", "search", 3),
            ("等一回合", "wait", 1),
            ("休息二十回合", "wait", 20),
            ("等待12轮", "wait", 12),
        ]:
            self.assertEqual(parse(text), {"op": op, "count": n}, text)
        for text in ("向左走21步", "向北走0步", "搜索百次", "等几回合", "右半步"):
            self.assertEqual(parse(text)["op"], "unsafe", text)

    def test_items(self):
        for text, op, target in [
            ("请把 A 脱下", "takeoff", "A"),
            ("穿上 +1 leather armor", "wear", "+1 leather armor"),
            ("戴上头盔", "wear", "头盔"),
            ("穿上眼镜", "puton", "眼镜"),
            ("装备我的矮人长矛", "wield", "我的矮人长矛"),
            ("摘下头盔", "takeoff", "头盔"),
            ("摘下戒指", "remove", "戒指"),
            ("穿上护身符", "puton", "护身符"),
            ("装备长剑", "wield", "长剑"),
            ("拿起油灯用一下", "apply", "油灯"),
            ("使用魔杖", "zap", "魔杖"),
            ("丢弃z", "drop", "z"),
            ("投掷匕首", "throw", "匕首"),
            ("喝水", "drink", "水"),
            ("吃苹果", "eat", "苹果"),
            ("读 scroll of Foo", "read", "scroll of Foo"),
            ("命名", "name", ""),
            ("施法", "cast", ""),
            ("浸泡", "dip", ""),
            ("献祭", "offer", ""),
            ("摩擦", "rub", ""),
            ("倒空", "tip", ""),
            ("穿上", "wear", ""),
            ("摘下", "remove", ""),
        ]:
            self.assertEqual(parse(text), {"op": op, "target": target}, text)

    def test_simple(self):
        for text, op in zip(
            "脚下有什么？ 上楼 下楼梯 捡起 打开箱子 刻字 祈祷 付款 交换武器 跳跃 坐下 擦脸 超度 旅行 状态 历史 发现 帮助 存档并退出 取消 继续 是 否 开门 关门 踢门 拆陷阱 交谈 骑马".split(),
            "look ascend descend pickup loot engrave pray pay swap jump sit wipe turn travel status history discoveries help save cancel more yes no open close kick untrap talk ride".split(),
        ):
            self.assertEqual(parse(text), {"op": op}, text)

    def test_guards(self):
        for text in (
            "不要往左",
            "别喝药",
            "如果开门",
            "吃苹果然后等一下",
            "捡起来后就吃",
            "喝完就睡",
            "关门之后往右走",
            "往左走，向右走",
            "吃掉A和B",
            "用刚才那个",
            "走左走右",
            "读A\n喝B",
            "把苹果吃了的话",
            "喝红药还是蓝药",
            "脱下A穿上B",
        ):
            self.assertEqual(parse(text), {"op": "unsafe"}, text)
        for text in ("存档？", "喝下药水吗", "怎样才能上楼", "可以吃什么", "咋开门"):
            self.assertEqual(parse(text), {"op": "info"}, text)
        for text in ("", "xyz", "随便聊聊"):
            self.assertEqual(parse(text), {"op": "unknown"}, text)
