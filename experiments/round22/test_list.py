"""Lifetime, stale confirmation, quantities, menu order and one-turn fruit."""

import itertools
import unittest

import meal_choice
import meals
from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, page
from experiments.round18.test_reuse import Session
from experiments.round20.test_meal import frame, inventory

ROWS = (
    "e - 4 uncursed food rations",
    "f - 5 uncursed apples",
    "g - 5 uncursed oranges",
    "h - 2 uncursed fortune cookies",
)
NAMES = ("口粮", "苹果", "橙子", "幸运饼干")
APPLE = "Delicious!  Must be a Macintosh!"
PROMPT = "What do you want to eat? [efgh or ?*]"


def packed(rows=ROWS):
    return page("Comestibles", *rows)


def listed(rows=ROWS, initial=None):
    s = Session()
    g = s.game
    g.meal_list = g.meal_review = True
    g.frame = initial or frame()
    s.expect(("i", packed(rows)), (ESC, g.frame))
    s.say("看看能吃什么")
    return s


class Meals(unittest.TestCase):
    def choose(self, s, text, n):
        s.say(text)
        g = s.game
        self.assertFalse(g.steps)
        self.assertEqual(g.pending["type"], "confirm")
        self.assertEqual(g.intent["meal_index"], n)
        self.assertEqual(g.intent["expected"], g.items[n - 1])
        self.assertIsNot(g.intent["expected"], g.items[n - 1])
        self.assertTrue(g.intent["followup"])

    def expired(self, s):
        self.assertIsNone(s.game.pending)
        self.assertIsNone(s.game.meal_snapshot)
        s.say("确定")
        s.say("吃第二项")
        self.assertIsNone(s.game.pending)
        self.assertFalse(s.game.steps)

    def test_every_order_keeps_original_letters(self):
        for indices in itertools.permutations(range(4)):
            s = listed([ROWS[i] for i in indices])
            self.assertEqual(
                [m["letter"] for m in meal_choice.display(s.game)],
                ["efgh"[i] for i in indices],
            )
            self.choose(s, "吃第二项", 2)
            self.choose(s, "换下一个吃", 3)
            self.choose(s, "吃倒数第四项", 1)
            self.choose(s, "吃" + NAMES[indices[2]] + "上面那个", 2)
            self.choose(s, "换成" + NAMES[indices[3]], 4)
            self.choose(s, "还是吃它", 4)
            s.say("取消")
            self.expired(s)

    def test_named_and_single_stack(self):
        self.choose(listed(), "吃一颗苹果", 2)
        self.choose(listed(ROWS[:1]), "吃它", 1)
        s = listed()
        s.say("吃它")
        self.expired(s)

    def test_reference_lifetime(self):
        for text in (
            "取消",
            "状态",
            "吃第五行",
            "吃第一项或第二项",
            "第三项吃一份",
            "吃第二项的口粮",
            "把第一项和第二项吃了",
            "先吃地上第二个",
            "吃第2项确定",
        ):
            with self.subTest(text=text):
                s = listed()
                s.say(text)
                self.expired(s)
        for text in (
            "别吃它了",
            "吃了一个苹果",
            "先别吃第3项",
            "换第一项还是第二项",
            "改吃两个",
            "第二项的苹果，不，第四项的橙子",
        ):
            with self.subTest(text=text):
                s = listed()
                self.choose(s, "吃第二项", 2)
                s.say(text)
                self.expired(s)

    def test_stock_is_not_a_serving(self):
        for text, n in (
            ("吃2号那五个里的一个苹果", 2),
            ("第一行那四份，吃掉一份", 1),
            ("吃橙子和口粮中间那个", 2),
            ("从第二项往后移两项，吃它", 4),
        ):
            self.choose(listed(), text, n)
        for text in (
            "吃2号那四个里的一个苹果",
            "吃2号那五个里的两个苹果",
            "第一行那五份，吃一份",
            "吃第3项那一份口粮",
            "吃橙子和苹果中间那个",
            "从第6项往前移两项，吃它",
        ):
            with self.subTest(text=text):
                s = listed()
                s.say(text)
                self.expired(s)

    def test_unsupported_rows_keep_their_number(self):
        rows = ("k - a cursed apple", *ROWS)
        s = listed(rows)
        shown = meal_choice.display(s.game)
        self.assertEqual(shown[0]["request"], "")
        self.assertEqual(shown[1]["request"], "吃第2项")
        s.say("吃第一项")
        self.expired(s)
        self.choose(listed(rows), "吃第二项", 2)

    def test_duplicate_names_cannot_bind_a_name(self):
        s = listed((*ROWS, "j - a blessed apple"))
        s.say("吃苹果")
        self.expired(s)
        self.choose(listed((*ROWS, "j - a blessed apple")), "吃第5项", 5)

    def test_all_rows_are_frozen_and_rechecked(self):
        for rows in (
            ROWS[::-1],
            ROWS[1:],
            (*ROWS, "k - an apple"),
            (ROWS[0].replace("4", "3"), *ROWS[1:]),
            (ROWS[0], ROWS[1].replace("f -", "j -"), *ROWS[2:]),
            (*ROWS[:3], ROWS[3].replace("uncursed", "blessed")),
        ):
            s = listed()
            self.choose(s, "吃第二项", 2)
            s.expect(("i", packed(rows)), (ESC, s.game.frame))
            s.say("确定")
            self.expired(s)

    def test_modified_objects_stop_before_recheck(self):
        for what in ("items", "intent", "letter", "index"):
            s = listed()
            self.choose(s, "吃第二项", 2)
            if what == "items":
                s.game.items[0]["count"] -= 1
            if what == "intent":
                s.game.intent["expected"]["count"] -= 1
            if what == "letter":
                s.game.intent["target"] = "e"
            if what == "index":
                s.game.intent["meal_index"] = 1
            s.say("确认")
            self.expired(s)

    def test_focus_and_preview(self):
        s = listed()
        g = s.game
        self.assertIsNone(g.focus)
        p = g.preview("吃第二项")
        self.assertTrue(p["followup"])
        s.say("吃第二项", preview_id=p["preview_id"])
        self.assertEqual(g.intent["meal_index"], 2)
        self.assertFalse(g.steps)
        for change in ("pets", "items", "review"):
            s = listed()
            g = s.game
            p = g.preview("吃第二项")
            if change == "pets":
                g.tty.read = lambda: frame(pets=[])
            if change == "items":
                g.items[0]["count"] += 1
            s.say(
                "吃第二项", preview_id=p["preview_id"], review_only=change == "review"
            )
            self.expired(s)

    def test_key_sync_and_pet_change_clear_pending(self):
        for kind in ("key", "sync", "say"):
            s = listed()
            self.choose(s, "吃第二项", 2)
            if kind == "key":
                s.expect((ESC, s.game.frame))
            if kind == "sync":
                s.expect(("i", packed()), (ESC, s.game.frame))
            if kind == "say":
                s.game.tty.read = lambda: frame(pets=[])
            s.say("Escape" if kind == "key" else "确定", kind=kind)
            self.expired(s)

    def test_confirm_rechecks_once_and_consumes_last_choice_only(self):
        s = listed()
        self.choose(s, "吃第三项", 3)
        self.choose(s, "换上一项", 2)
        s.expect(
            ("i", packed()),
            (ESC, s.game.frame),
            ("e", frame(PROMPT)),
            ("f", screen(message=APPLE, turn=3)),
            ("i", packed((ROWS[0], "f - 4 uncursed apples", *ROWS[2:]))),
            (ESC, frame(turn=3)),
        )
        self.assertIn("吃完", s.say("确定"))
        self.expired(s)

    def test_same_turn_needs_exact_message_and_unique_delta(self):
        for message, count, other, turn in (
            (APPLE, 4, 4, 2),
            (APPLE, 4, 3, 2),
            (APPLE, 5, 4, 2),
            (APPLE, 4, 4, 1),
            (APPLE + "x", 4, 4, 2),
            ("This orange is delicious!", 4, 4, 2),
            (APPLE + "  You stop eating.", 4, 4, 2),
        ):
            with self.subTest(message=message, count=count, other=other, turn=turn):
                s = listed()
                g = s.game
                item = g.items[1]
                g.frame = screen(message=message, turn=turn)
                after = packed(
                    (
                        f"e - {other} uncursed food rations",
                        f"f - {count} uncursed apples",
                        *ROWS[2:],
                    )
                )
                s.expect(("i", after), (ESC, screen(turn=turn)))
                reply = meals.feedback(g, 2, item, (g.frame.x, g.frame.y))
                self.assertEqual(
                    "吃完了背包" in reply,
                    (message, count, other, turn) == (APPLE, 4, 4, 2),
                )
                self.assertFalse(s.queue)

    def test_legacy_still_reads_inventory_again(self):
        s = Session()
        s.game.meal_review = True
        for text in ("我饿了", "吃它"):
            s.expect(("i", inventory()), (ESC, s.game.frame))
            s.say(text)
        self.assertEqual(s.game.pending["type"], "confirm")

    def test_refusal_drops_confirmation_in_standalone_mode(self):
        for text, kind in (
            ("先别吃苹果", "say"),
            ("好", "say"),
            ("还是等等", "say"),
            ("", "sync"),
        ):
            s = Session()
            g = s.game
            g.dialogue_mode = False
            g.meal_list = g.meal_review = True
            s.expect(("i", packed()), (ESC, g.frame))
            s.say("吃一个苹果")
            self.assertEqual(g.pending["type"], "confirm")
            if kind == "sync":
                s.expect(("i", packed()), (ESC, g.frame))
            s.say(text, kind=kind)
            self.expired(s)

    def test_wrong_relative_units_report_and_retraction(self):
        for text in (
            "吃苹果下面那根",
            "不换了，换第三项",
            "不换了，还是改吃第三项",
            "吃第一项那颗",
            "吃完了一个苹果",
        ):
            s = listed()
            self.choose(s, "吃第二项", 2)
            s.say(text)
            self.expired(s)
        s = listed()
        s.say("我吃了一个苹果")
        self.expired(s)

    def test_inventory_totals_and_qualifiers(self):
        for text in (
            "苹果有五个，先吃掉一个",
            "拿一个包里的苹果吃掉",
            "第二行拿一个吃",
        ):
            self.choose(listed(), text, 2)
        for text in (
            "苹果有四个，先吃一个",
            "苹果有五个，先吃两颗",
            "苹果有五份，先吃一个",
            "苹果有五个，先吃一份",
        ):
            s = listed()
            s.say(text)
            self.expired(s)

    def test_altered_status_and_pet_from_refresh_refuse(self):
        for changed in (
            frame(effects="Satiated"),
            frame(pets=[]),
            frame(turn=3),
            frame(tile="+"),
        ):
            s = listed()
            self.choose(s, "吃第二项", 2)
            s.expect(("i", packed()), (ESC, changed))
            s.say("确定")
            self.expired(s)

    def test_not_ready_does_not_offer_a_list(self):
        for effect in ("Satiated", "Blind", "Conf"):
            s = listed(initial=frame(effects=effect))
            self.assertFalse(meal_choice.display(s.game))
            self.expired(s)
