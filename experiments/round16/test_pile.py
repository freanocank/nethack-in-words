"""Exercise named pickups against scripted vanilla screens, never a live TTY."""

import unittest
from collections import deque
from types import SimpleNamespace

import ground_pickup as pile
from adventure import Adventure
from experiments.round15.test_guard import screen
from nhtty import Frame
from study import Clock

PILE = ("3 apples", "a key")
STAIRS = "There is a staircase up here."
ESC = "\x1b"


def page(*rows, footer="(end)"):
    # A right-aligned window can leave arbitrary map content to its left.
    lines = [" " * 10 + rows[0]]
    lines.extend(".@......  " + row for row in (*rows[1:], footer))
    return Frame("\n".join(lines), 10, len(lines) - 1)


def look(*items):
    return page(pile.HEADER, *items, footer="--More--")


def menu(marker="-", *, other="-", title=pile.CHOICE, footer="(end)"):
    # Menu and look order differ. The key is an object on the ground and
    # its selection letter coincides with the apple stack in the inventory.
    return page(
        title,
        "Tools",
        f"a {other} a key",
        "Comestibles",
        f"J {marker} 3 apples",
        footer=footer,
    )


def bag(count):
    return page("Comestibles", f"a - {count} apples")


def one(raw):
    return screen(message=f"{STAIRS}  You see here {raw}.")


class Script:
    """An unexpected key, even a second confirm, is an immediate test failure."""

    def __init__(self, frame=None):
        game = self.game = Adventure.__new__(Adventure)
        game.tty = SimpleNamespace(send=self.send, read=lambda: game.frame)
        game.frame = frame or screen()
        game.clock = Clock()
        game.items = []
        game.steps = []
        game.pending = game.adviser = game.pickup_page = None
        game.ground_pickups = True
        game.native_menu = False
        game.source = "中文"
        game.intent = {}
        self.queue = deque()

    def expect(self, *events):
        self.queue.extend(events)

    def send(self, before, key):
        if not self.queue:
            raise AssertionError(f"Unexpected {key!r} after {before.message!r}")
        expected, result = self.queue.popleft()
        if key != expected:
            raise AssertionError(f"Expected {expected!r}, got {key!r}")
        if isinstance(result, Exception):
            raise result
        return result

    def say(self, text):
        reply = self.game.interpret(text)
        if self.queue:
            raise AssertionError(f"Missing key {self.queue[0][0]!r} after {reply!r}")
        return reply

    def offer(self, text="捡起苹果", rows=PILE):
        self.expect((":", look(*rows)), (" ", screen()))
        return self.say(text)

    def recheck(self, rows=PILE):
        self.expect(("i", bag(2)), (ESC, screen()), (":", look(*rows)), (" ", screen()))


class Inspect(unittest.TestCase):
    def test_parse_only_complete_look_window(self):
        self.assertEqual(pile.list_rows(look(*PILE)), PILE)
        self.assertEqual(
            pile.list_rows(page(STAIRS, pile.HEADER, *PILE, footer="--More--")), PILE
        )
        for page_ in (
            page(pile.HEADER, *PILE),
            page("Things on your person:", *PILE, footer="--More--"),
            look("3 apples"),
            look("an apple", "<unknown>"),
            look("a key", "y - 3 apples"),
            page(pile.HEADER, *PILE, footer="--More-- extra"),
            page("You hear a sound.", pile.HEADER, *PILE, footer="--More--"),
            menu(),
        ):
            with self.subTest(message=page_.message):
                self.assertFalse(pile.list_rows(page_))

    def test_ambiguous_and_unsafe_never_offer(self):
        for rows in (
            ("an apple", "an apple"),
            ("3 apples", "a blessed apple"),
            ("an uncursed apple", "a cursed apple"),
            ("an apple (unpaid, 5 zorkmids)", "an orange"),
            ("an apple (for sale, 5 zorkmids)", "a key"),
            ("an apple (15 zorkmids)", "a key"),
            ("an apple (costly, 15 zorkmids)", "a key"),
            ("an apple", "an apple named Red"),
            ("an apple named test", "a key"),
            ("an apple called test", "a key"),
            ("a key", "an orange"),
        ):
            with self.subTest(rows=rows):
                s = Script()
                s.offer(rows=rows)
                self.assertIsNone(s.game.pending)
                self.assertEqual(s.game.frame.stats["turn"], 1)

    def test_categories_cannot_break_ties(self):
        for first, second, category in (
            ("a red potion", "a blessed potion of healing", "药水"),
            ("a sack", "a bag of tricks", "袋子"),
            ("an oil lamp", "a magic lamp", "灯"),
            ("an oil lamp", "a brass lantern", "灯"),
            ("an apple", "an orange", "食物"),
            ("a key", "an oil lamp", "工具"),
        ):
            self.assertEqual(pile.resolve((first,), category), pile.stack(first))
            self.assertIsNone(pile.resolve((first, second), category))
        self.assertIsNone(pile.resolve(("a touchstone",), "石头"))
        self.assertEqual(
            pile.resolve(("3 apples", "a blessed apple"), "祝福苹果"),
            pile.stack("a blessed apple"),
        )

    def test_bad_intent_never_opens_look(self):
        s = Script()
        for bad in (
            dict(op="pickup", target=" "),
            dict(op="pickup", target="苹果", count=1),
            dict(op="drop", target="苹果"),
            dict(op="pickup_some", target="苹果"),
            dict(op="pickup_some", target="苹果", count=True),
            dict(op="pickup_some", target="苹果", count=None),
            dict(op="pickup_some", target="苹果", count=21),
        ):
            self.assertIn(pile.LOST, pile.offer(s.game, bad))
            self.assertIsNone(s.game.pending)
        s.offer("捡起两个苹果")
        s.game.pending["intent"]["count"] = None
        self.assertIn(pile.LOST, s.say("确定"))
        self.assertIsNone(s.game.pending)

    def test_no_partial_match_slots_or_invalid_counts(self):
        for target in ("", "a", "an", "J", "果", "水果", "背包里的苹果"):
            self.assertIsNone(pile.resolve(PILE, target))
        for n in (True, False, 0, -1, 1.5, "1", 4):
            self.assertIsNone(pile.resolve(PILE, "苹果", n))
        self.assertIsNone(pile.resolve(("30 apples",), "苹果", 21))
        self.assertEqual(pile.resolve(("30 apples",), "苹果", 20).count, 30)
        self.assertIsNone(
            pile.resolve(("a lichen corpse",), pile.stack("a lichen corpse").name)
        )
        self.assertIsNone(pile.resolve(("a sack containing 2 items",), "麻袋"))

    def test_no_auto_page_through_unknown_screens(self):
        for frame in (
            look("an apple"),
            menu(),
            screen(message="You feel here an apple."),
            screen(turn=2, message="You see here an apple."),
        ):
            s = Script()
            s.expect((":", frame))
            self.assertIn(pile.LOST, s.say("捡起苹果"))
            self.assertIsNone(s.game.pending)
        s = Script()
        s.expect((":", look(*PILE)), (" ", look("a banana", "an orange")))
        self.assertIn(pile.LOST, s.say("捡起苹果"))
        self.assertIsNone(s.game.pending)

    def test_no_probe_when_impaired(self):
        for effects in ("Blind", "Conf", "Hallu", "Stun"):
            s = Script()
            s.game.frame.stats["effects"] = effects
            self.assertIn(pile.LOST, s.say("捡起苹果"))
            self.assertIsNone(s.game.pending)


class Approval(unittest.TestCase):
    def test_only_exact_confirmation(self):
        for text in (
            "取消",
            "不",
            "好",
            "是",
            "确认",
            "确定！",
            "",
            "继续",
            "捡起苹果",
            "改成一个",
            "a",
        ):
            with self.subTest(text=text):
                s = Script()
                self.assertIn("整组", s.offer())
                self.assertEqual(s.game.pending["type"], "ground_pickup")
                self.assertIn("取消", s.say(text))
                self.assertIsNone(s.game.pending)
                s.say("确定")
                self.assertEqual(s.game.frame.stats["turn"], 1)

    def test_changed_frame_or_pet_invalidates_pending(self):
        for changed in (
            screen(turn=2),
            screen(tiles={(6, 4): "k"}),
            screen(pets=[[4, 5]]),
        ):
            s = Script()
            s.offer()
            s.game.frame = changed
            s.say("确定")
            self.assertIsNone(s.game.pending)

    def test_readback_must_match_through_final_read(self):
        for rows in (PILE[::-1], ("3 apples", "an orange"), ("4 apples", "a key")):
            s = Script()
            s.offer()
            s.recheck(rows)
            self.assertIn(pile.LOST, s.say("确定"))
        for late in (
            screen(turn=2),
            screen(message="You hear a sound."),
            screen(pets=[[7, 5]]),
        ):
            s = Script()
            s.offer()
            s.recheck()
            s.game.tty.read = lambda: late
            self.assertIn(pile.LOST, s.say("确定"))
            self.assertIsNone(s.game.pending)

    def test_abnormal_refresh_or_count_edit(self):
        for status in (
            screen(turn=2),
            screen(pets=[[5, 4]]),
            screen(tiles={(6, 4): "k"}),
        ):
            s = Script()
            s.offer()
            s.expect(("i", bag(2)), (ESC, status))
            self.assertIn(pile.LOST, s.say("确定"))
        s = Script()
        s.offer("捡起两个苹果")
        s.game.pending["intent"]["count"] = 1
        s.recheck()
        self.assertIn(pile.LOST, s.say("确定"))

    def test_timeout_does_not_reuse_consent(self):
        s = Script()
        s.offer()
        s.recheck()
        s.expect((",", TimeoutError("no update")))
        with self.assertRaises(TimeoutError):
            s.say("确定")
        self.assertIsNone(s.game.pending)
        s.say("确定")


class Pick(unittest.TestCase):
    def test_pile_order_count_and_feedback(self):
        for text, keys, marker, n in (
            ("捡起苹果", "J", "+", 3),
            ("捡起两个苹果", "2J", "#", 2),
        ):
            with self.subTest(text=text):
                s = Script()
                self.assertIn(f"苹果 × {n}", s.offer(text))
                s.recheck()
                done = screen(turn=2)
                s.expect(
                    (",", menu()),
                    (keys, menu(marker)),
                    ("\r", done),
                    ("i", bag(2 + n)),
                    (ESC, done),
                )
                self.assertIn(f"已捡起苹果 × {n}", s.say("确定"))
                self.assertIsNone(s.game.pending)
                s.say("确定")
                self.assertEqual(s.game.frame.stats["turn"], 2)

    def test_wrong_menu_or_page_never_toggles(self):
        for page_ in (
            menu(title="Take out what?"),
            menu(title="Pick 2 of what?"),
            menu(footer="(1 of 2)"),
            menu(footer="(2 of 2)"),
            screen(message="Nothing happens."),
        ):
            s = Script()
            s.offer()
            s.recheck()
            s.expect((",", page_))
            self.assertIn("停止", s.say("确定"))

    def test_wrong_rows_or_preselection_cancel(self):
        for page_ in (
            menu("+"),
            menu(other="#"),
            menu(other="*"),
            page(pile.CHOICE, "a - a key", "J - 2 apples"),
            page(pile.CHOICE, "a - a key", "a - 3 apples"),
            page(pile.CHOICE, "J - 3 apples"),
            page(pile.CHOICE, "a - a key", "J - 3 apples", "k - a key"),
            page(pile.CHOICE, "a - a key", "J - 3 apples", "an extra line"),
        ):
            s = Script()
            s.offer()
            s.recheck()
            s.expect((",", page_), (ESC, screen()))
            self.assertIn("停止", s.say("确定"))

    def test_toggle_must_change_just_one_marker(self):
        for text, key, after in (
            ("捡起苹果", "J", menu("#")),
            ("捡起苹果", "J", menu("+", other="+")),
            ("捡起苹果", "J", menu(other="+")),
            ("捡起苹果", "J", menu()),
            ("捡起苹果", "J", page(pile.CHOICE, "J + 3 apples", "a - a key")),
            ("捡起两个苹果", "2J", menu("+")),
            ("捡起两个苹果", "2J", menu("*")),
        ):
            s = Script()
            s.offer(text)
            s.recheck()
            s.expect((",", menu()), (key, after), (ESC, screen()))
            self.assertIn("停止", s.say("确定"))

    def test_unexpected_prompt_after_toggle_is_untouched(self):
        s = Script()
        s.offer()
        s.recheck()
        s.expect((",", menu()), ("J", Frame("Continue? [yn]", 12, 0)))
        self.assertIn("停止", s.say("确定"))
        self.assertEqual(s.game.frame.mode, "yesno")

    def test_single_stack_count_prefix_is_only_used_when_splitting(self):
        for text, key, n in (
            ("捡起苹果", ",", 3),
            ("捡起三个苹果", ",", 3),
            ("捡起两个苹果", "2,", 2),
        ):
            with self.subTest(text=text):
                s = Script()
                floor = one("3 apples")
                done = screen(turn=2)
                s.expect((":", floor))
                self.assertIn(f"苹果 × {n}", s.say(text))
                s.expect(
                    ("i", bag(2)),
                    (ESC, screen()),
                    (":", floor),
                    (key, done),
                    ("i", bag(2 + n)),
                    (ESC, done),
                )
                self.assertIn(f"已捡起苹果 × {n}", s.say("确定"))
        s = Script()
        s.expect((":", one("3 apples")))
        self.assertIn("只有", s.say("捡起四个苹果"))
        self.assertIsNone(s.game.pending)

    def test_repeat_single_look_clears_old_message_and_checks_map(self):
        floor = one("3 apples")
        s = Script(floor)
        s.expect(("i", bag(2)), (ESC, screen()), (":", floor))
        self.assertIn("整组", s.say("捡起苹果"))
        s = Script(floor)
        s.expect(("i", bag(2)), (ESC, screen(turn=2)))
        self.assertIn(pile.LOST, s.say("捡起苹果"))
        self.assertIsNone(s.game.pending)


class Receipt(unittest.TestCase):
    def test_message_pages_only_verify_inventory_once(self):
        s = Script()
        s.offer()
        s.recheck()
        done = screen(turn=2)
        s.expect((",", menu()), ("J", menu("+")), ("\r", Frame("First --More--", 6, 0)))
        self.assertNotIn("已捡起", s.say("确定"))
        self.assertIsNotNone(s.game.ground_receipt)
        s.expect((" ", Frame("Second --More--", 7, 0)))
        self.assertNotIn("已捡起", s.say("继续"))
        self.assertIsNotNone(s.game.ground_receipt)
        s.expect((" ", done), ("i", bag(5)), (ESC, done))
        self.assertIn("已捡起苹果 × 3", s.say("继续"))
        self.assertIsNone(s.game.ground_receipt)
        s.say("确定")

    def test_old_receipt_does_not_cross_unrelated_more_pages(self):
        for text, key in (("继续", " "), ("取消", ESC)):
            s = Script(Frame("First --More--", 6, 0))
            pile.feedback(s.game, pile.stack("3 apples"), 3, 2, 1)
            self.assertIsNotNone(s.game.ground_receipt)
            s.game.frame = Frame("Unrelated --More--", 10, 0)
            s.expect((key, Frame("Next --More--", 5, 0)))
            self.assertNotIn("已捡起", s.say(text))
            self.assertIsNone(s.game.ground_receipt)

    def test_wrong_quantity_or_missing_turn_never_report_success(self):
        for turn, qty in ((1, 5), (2, 4), (2, 6)):
            s = Script(screen(turn=turn))
            if turn > 1:
                s.expect(("i", bag(qty)), (ESC, screen(turn=turn)))
            self.assertIn(
                "未能核实", pile.feedback(s.game, pile.stack("3 apples"), 3, 2, 1)
            )
            self.assertFalse(s.queue)

    def test_gold_uses_status_not_inventory_letters(self):
        after = screen(turn=2)
        after.stats["gold"] = 53
        s = Script(after)
        s.expect(("i", bag(2)), (ESC, after))
        self.assertIn(
            "已捡起金币 × 3",
            pile.feedback(s.game, pile.stack("3 gold pieces"), 3, 50, 1),
        )
        self.assertFalse(s.queue)
