import unittest
from tempfile import TemporaryDirectory
from nhtty import Frame, Tty
from adventure import Adventure, question_matches
from inventory import parse_inventory
from test_real import isolated_game, finish_messages
import os


class ProfileTest(unittest.TestCase):
    def test_local_character_name(self):
        with TemporaryDirectory() as home:
            profile = Tty(home)
            self.assertEqual(profile.player, "Hero")
            path = profile.home / "player.txt"
            path.write_text("Rin\n", encoding="utf-8")
            self.assertEqual(Tty(home).player, "Rin")
            self.assertEqual(Tty(home, player="Test").player, "Test")
            path.write_text("../*", encoding="utf-8")
            with self.assertRaises(ValueError):
                Tty(home)


class FrameTest(unittest.TestCase):
    def test_pickup_feedback_after_message_pages(self):
        from types import SimpleNamespace

        def frame(mode, i):
            return SimpleNamespace(
                mode=mode, fingerprint=(mode, i), message="Extra message", dead=False, stats={"turn": 2}
            )

        g = Adventure.__new__(Adventure)
        g.items = []
        g.intent = {"op": "pickup"}
        g.frame = frame("more", 1)
        g.hint = lambda: "继续"
        g.feedback(frame("play", 0))
        sent = []

        def press(key):
            sent.append(key)
            g.frame = frame("more" if len(sent) == 1 else "play", len(sent) + 1)
            return g.frame

        def refresh():
            g.items = [{"letter": "a", "name": "苹果", "count": 1}]
            return True

        g.press, g.refresh = press, refresh
        g.intent = {"op": "more"}
        self.assertEqual(g.answer("继续", "more", g.intent), "继续")
        self.assertEqual(g.answer("继续", "more", g.intent), "已捡起苹果。")
        self.assertEqual(sent, [" ", " "])

    def test_slot_is_not_yes_no(self):
        for letter in "ynq":
            f = Frame(f"What do you want to eat? [{letter} or ?*]", 32, 0)
            self.assertEqual(f.mode, "item")
            self.assertTrue(question_matches("eat", f))
            self.assertFalse(question_matches("read", f))
        self.assertEqual(Frame("Really save? [yn] (n)", 21, 0).mode, "yesno")
        self.assertEqual(Frame("Eat it? [ynq] (n)", 21, 0).mode, "yesno")

    def test_ambiguous_suggestion(self):
        a = Adventure.__new__(Adventure)
        a.frame = Frame("\n  @\nDlvl:1 $:0 HP:18(18) Pw:1(1) AC:6 Xp:1 T:1", 2, 1)
        a.items = parse_inventory("Armor\na - a small shield\nb - a large shield\n(end)")
        a.refresh = lambda: True
        a.source = "模型"
        a.pending = None
        a.execute({"op": "wear", "target": "盾牌", "raw": "穿上 盾牌"}, model=True)
        self.assertEqual(a.pending["type"], "choose")
        a.interpret("小盾牌？")
        self.assertEqual(a.pending["type"], "choose")
        reply = a.interpret("a")
        self.assertIn("确定", reply)
        self.assertEqual(a.pending["type"], "confirm")
        a.interpret("取消")
        self.assertIsNone(a.pending)

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_prompt_return_and_pickup(self):
        with isolated_game() as g:
            g.act("i", "key")
            self.assertEqual(g.frame.mode, "menu")
            g.act("返回中文", "sync")
            g.act("脱盔甲")
            self.assertIn("T", [s["key"] for s in g.steps])
            finish_messages(g)
            g.act("穿上盾牌")
            finish_messages(g)
            self.assertEqual(g.act("放下匕首")["pending"], "confirm", g.events[-3:])
            g.act("确定")
            finish_messages(g)
            self.assertNotIn("b", [i["letter"] for i in g.items], g.events[-3:])
            g.act("捡起苹果")
            self.assertNotIn(",", [s["key"] for s in g.steps])
            g.act("捡起匕首")
            finish_messages(g)
            self.assertTrue(any("dagger" in i["raw"] for i in g.items), g.events[-2:])
            self.assertIn("捡起", g.events[-1]["reply"])
            g.act("观察周围")
            self.assertFalse(g.steps)
            g.act("开门")
            self.assertEqual(g.frame.mode, "direction")
            g.act("取消")
            self.assertEqual(g.frame.mode, "play")
            g.act("交谈")
            self.assertEqual(g.frame.mode, "direction")
            g.act("右边")
            self.assertIn("l", [s["key"] for s in g.steps])
