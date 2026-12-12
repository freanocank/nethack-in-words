"""Verify that page selection never sends navigation or a commit."""

import os
import string
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import menu_page
from nhtty import ROLES, Frame, Tty
from test_real import finish_messages, isolated_game


def menu(rows):
    return Frame(rows, 0, len(rows.splitlines()) - 1)


def fake_game(rows):
    return SimpleNamespace(frame=menu(rows), pending=None, native_menu=False, press=Mock())


class PageTests(unittest.TestCase):
    def test_exclusions(self):
        for title in (
            "Tools",
            "Pick 2 of what?",
            "Do what with your sack?",
            "Take out what type of objects?",
        ):
            game = fake_game(title + "\n\na - an apple\n(end)")
            self.assertFalse(menu_page.supported(game))
            self.assertIn("没有发送按键", menu_page.handler(game, "全选本页"))
            game.press.assert_not_called()
        game = fake_game("Pick up what?\na - an apple\n(end)")
        for phrase in (
            "不要全选本页",
            "全选本页然后确认",
            "怎么全选?",
            "全选所有页",
            "取消本页全选，翻页",
            "全选\n本页",
        ):
            self.assertIn("没有改变", menu_page.handler(game, phrase))
        for phrase in ("取消", "确定", "选a"):
            self.assertIsNone(menu_page.handler(game, phrase))
        for phrase in ("继续", "", "下一页", "回车", "翻页", "请继续吧"):
            self.assertIn("没有提交", menu_page.handler(game, phrase))
        game.pending = {"type": "confirm"}
        self.assertFalse(menu_page.supported(game))
        game.pending = None
        game.native_menu = True
        self.assertFalse(menu_page.supported(game))
        game.press.assert_not_called()

    def test_page_identity_and_no_retry(self):
        game = fake_game("a - 3 apples\n(2 of 3)")
        self.assertFalse(menu_page.supported(game))
        menu_page.observe(game, menu("Put in what?\na - a key\n(1 of 3)"), ">", game.frame)
        self.assertTrue(menu_page.supported(game))
        game.press.side_effect = lambda key: setattr(game, "frame", menu("a + a different item\n(2 of 3)"))
        self.assertIn("已停止", menu_page.handler(game, "全选本页"))
        game.press.assert_called_once_with(",")
        self.assertFalse(menu_page.supported(game))

    def test_non_object_pages_need_explicit_confirmation(self):
        game = fake_game("Unrecognized prompt\nb + a category\n(1 of 2)")
        self.assertIsNone(menu_page.handler(game, "下一页"))
        for footer in ("(end)", "(2 of 2)", "(0 of 1)", "(3 of 2)"):
            game.frame = menu("Unrecognized prompt\nb + a category\n" + footer)
            for text in ("", "下一页", "空格", "继续"):
                self.assertIn("没有提交", menu_page.handler(game, text))
            for text in ("确定", "取消"):
                self.assertIsNone(menu_page.handler(game, text))
        game.native_menu = True
        game.frame = menu("Comestibles\na - 3 apples\n(end)")
        self.assertIn("取消", menu_page.handler(game, "继续"))
        self.assertIsNone(menu_page.handler(game, "取消"))
        game.press.assert_not_called()

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_inventory_explicit_cancel_and_raw_space(self):
        with isolated_game() as game:
            turn = game.frame.stats["turn"]
            for text, kind, key in (("取消", "say", "\x1b"), ("Space", "key", " ")):
                game.act("i", "key")
                self.assertTrue(game.native_menu)
                game.act("下一页")
                self.assertEqual(game.steps, [])
                game.act(text, kind)
                self.assertEqual(game.steps[0]["key"], key)
                self.assertEqual(game.frame.mode, "play")
                self.assertEqual(game.frame.stats["turn"], turn)

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_category_autoselect_waits_for_confirmation(self):
        with isolated_game("archeologist") as game:
            names = ("口粮", "试金石")

            def inventory():
                return {name: sum(i["count"] for i in game.items if name in i["name"]) for name in names}

            initial = inventory()
            for name in names:
                self.assertEqual(game.act(f"把{name}放进麻袋")["pending"], "confirm")
                game.act("确定")
                finish_messages(game)
            self.assertEqual(sum(inventory().values()), 0)
            turn = game.frame.stats["turn"]
            for choice in ("取消", "确定"):
                for text in ("打开麻袋", "o", "A", "a"):
                    game.act(text)
                self.assertEqual(game.frame.message, "Take out what type of objects?")
                self.assertIn("A + Auto-select every relevant item", game.frame.view)
                self.assertIn("a + All types", game.frame.view)
                before = game.frame.fingerprint
                for text in ("", "继续", "下一页", "回车", "空格", "请翻页"):
                    game.act(text)
                    self.assertEqual(game.steps, [])
                    self.assertEqual(game.frame.fingerprint, before)
                    self.assertIn("没有提交", game.events[-1]["reply"])
                game.act(choice)
                self.assertEqual(game.steps[0]["key"], "\x1b" if choice == "取消" else "\r")
                finish_messages(game)
                if choice == "取消":
                    self.assertEqual(game.frame.stats["turn"], turn)
                    self.assertEqual(sum(inventory().values()), 0)
            self.assertEqual(inventory(), initial)
            self.assertGreater(game.frame.stats["turn"], turn)

    def test_noop_and_partial_stacks(self):
        game = fake_game("Take out what?\nComestibles\na # 5 apples\nb * an orange\n(end)")
        self.assertIn("2 项", menu_page.handler(game, "全选本页"))
        game.press.assert_not_called()

    @unittest.skipUnless(os.environ.get("NH_REAL") == "1", "needs game")
    def test_real_two_pages(self):
        # A 24-line window and ordinary #adjust stack splits give us two
        # pages without wizard mode, changing the game or touching a save.
        run = Tty.run

        def short_window(tty, *args, **kwargs):
            if args[0] == "new-session":
                args = list(args)
                args[args.index("-y") + 1] = "24"
            return run(tty, *args, **kwargs)

        with (
            patch.dict(ROLES, {"monk": "-mon-hum-fem-law"}),
            patch.object(Tty, "run", short_window),
            isolated_game("monk") as game,
        ):
            turn = game.frame.stats["turn"]
            slots = iter(string.ascii_uppercase)
            for item in game.items:
                if item["category"] == "food":
                    for _ in range(item["count"] - 1):
                        self.assertEqual(
                            game.press("#adjust\r1" + item["letter"] + next(slots)).mode, "play"
                        )
            game.refresh()
            initial = game.items.copy()
            self.assertFalse(game.act("D", "key")["select_page"])
            game.act("全选本页")
            self.assertEqual(game.steps, [])
            game.act("a", "key")
            self.assertTrue(game.act("Enter", "key")["select_page"])
            self.assertIn("(1 of 2)", game.frame.prompt)

            def check(text, key, number, selected):
                state = game.act(text)
                self.assertTrue(state["select_page"])
                self.assertEqual([step["key"] for step in game.steps], [key] if key else [])
                self.assertIn(f"({number} of 2)", game.frame.prompt)
                items = menu_page._current(game).objects
                self.assertTrue(items)
                self.assertTrue(all((mark in "+*") == selected for name, mark in items.values()))

            check("把当前这一页能选的全选上，别翻页，先不提交。", ",", 1, True)
            check("全选本页", None, 1, True)
            check("下一页", " ", 2, False)
            check("全选本页", ",", 2, True)
            for text in ("", "继续", "下一页"):
                check(text, None, 2, True)
                self.assertIn("没有提交", game.events[-1]["reply"])
            check("取消本页全选", "\\", 2, False)
            self.assertTrue(game.act("<", "key")["select_page"])
            check("全选本页", None, 1, True)
            check("取消本页全选", "\\", 1, False)
            game.act("取消")
            self.assertEqual(game.frame.mode, "play")
            self.assertEqual(game.frame.stats["turn"], turn)
            self.assertEqual(game.items, initial)
