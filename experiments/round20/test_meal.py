"""Offline replay of inventory meals through Adventure and the native TTY prompts."""

import unittest

from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, Script, page
from nhtty import Frame

REQUEST = "吃背包里的一份口粮"
SINGLE = "There is an uncursed food ration here; eat it? [ynq] (n)"
DOUBLE = "There are 2 uncursed food rations here; eat one? [ynq] (n)"
COOKIE = "There are 2 uncursed fortune cookies here; eat one? [ynq] (n)"
ORANGE = "There are 2 uncursed oranges here; eat one? [ynq] (n)"
APPLE = "There are 2 uncursed apples here; eat one? [ynq] (n)"
BAG = "What do you want to eat? [d or ?*]"
CONTINUE = "Continue eating? [yn] (n)"
MORE = "You're having a hard time getting all of it down.--More--"


def frame(message="", *, turn=2, effects="", pets=None, tile="."):
    """Prompt cursors move to the message line. Keep dungeon, pet and status intact."""
    base = screen(turn=turn, tiles={(8, 4): "d", (6, 4): tile}, message=message)
    view = base.view + (" " + effects if effects else "")
    x, y = (len(message) + 1, 0) if message else (base.x, base.y)
    return Frame(view, x, y, pets=[[8, 4]] if pets is None else pets)


def inventory(letter="d", count=3):
    raw = "an uncursed food ration" if count == 1 else f"{count} uncursed food rations"
    rows = ["Comestibles", f"{letter} - {raw}"]
    if letter == "e":
        rows.extend(
            [
                "f - 5 uncursed apples",
                "g - 5 uncursed oranges",
                "h - 2 uncursed fortune cookies",
            ]
        )
    return page(*rows)


def meal(initial=None, *, enabled=True):
    script = Script(initial or frame())
    script.game.meal_review = enabled
    script.game.dialogue_mode = True
    return script


def offer(letter="d", count=3, *, enabled=True):
    s = meal(enabled=enabled)
    s.expect(("i", inventory(letter, count)), (ESC, s.game.frame))
    s.say(REQUEST)
    if not s.game.pending:
        raise AssertionError("Expected a meal proposal before any eating key")
    return s


def confirm(s, first, *rest, letter="d", count=3):
    # Script checks every key individually and rejects any extra key.
    s.expect(("i", inventory(letter, count)), (ESC, s.game.frame), ("e", first), *rest)
    s.say("确定")
    if s.game.pending:
        raise AssertionError("Confirmation must not remain armed")


def finish(letter="d", count=3):
    after = frame(turn=8, effects="Satiated")
    return ((letter, after), ("i", inventory(letter, count - 1)), (ESC, after))


class Meal(unittest.TestCase):
    def test_decline_single_and_plural_floor_then_eat_carried_ration(self):
        for prompt, n in ((SINGLE, 3), (DOUBLE, 2)):
            with self.subTest(prompt=prompt):
                s = offer(count=n)
                confirm(s, frame(prompt), ("n", frame(BAG)), *finish(count=n), count=n)
                self.assertEqual(s.game.items[0]["count"], n - 1)
                self.assertEqual(s.game.frame.stats["turn"], 8)
                s.say("确定")

    def test_each_distinct_pile_needs_its_own_no(self):
        # In the monk's starting inventory 'e' is both the action and the slot.
        s = offer("e", 4)
        confirm(
            s,
            frame(COOKIE),
            ("n", frame(ORANGE)),
            ("n", frame(APPLE)),
            ("n", frame("What do you want to eat? [efgh or ?*]")),
            *finish("e", 4),
            letter="e",
            count=4,
        )
        self.assertEqual(s.game.items[0]["count"], 3)

    def test_no_floor_question_means_no_n(self):
        s = offer()
        confirm(s, frame(BAG), *finish())

    def test_legacy_stops_at_the_first_floor_prompt(self):
        s = offer(enabled=False)
        confirm(s, frame(SINGLE))
        self.assertEqual(s.game.frame.mode, "yesno")

    def test_cancel_proposal_never_opens_native_prompt(self):
        s = offer()
        s.say("取消")
        self.assertIsNone(s.game.pending)
        s.say("确定")

    def test_cancel_native_floor_question_quits_all_piles(self):
        for message in (SINGLE, DOUBLE, APPLE):
            with self.subTest(message=message):
                s = meal(frame(message))
                # q leaves the meal action. An inventory refresh may follow.
                s.expect(("q", frame()), ("i", inventory()), (ESC, frame()))
                s.game.interpret("取消")
                self.assertEqual(s.game.steps[0]["key"], "q")
                self.assertEqual(s.game.frame.mode, "play")
                self.assertEqual(s.game.frame.stats["turn"], 2)

    def test_bad_or_unrelated_prompt_stays_with_player(self):
        for message in (
            "Eat it? [ynq] (n)",
            "There is an apple here; pick it up? [ynq] (n)",
            "There is an apple here; eat it? [yn] (n)",
            "There is an apple here; eat it? [ynq] (y)",
            "There is an apple here; eat it? [ynq]",
            "Really save? [yn] (n)",
            "What do you want to drink? [d or ?*]",
            "What do you want to eat? [d",
            "The dog barks.  " + SINGLE,
            CONTINUE,
        ):
            with self.subTest(message=message):
                s = offer()
                confirm(s, frame(message))
                self.assertEqual(s.game.frame.message, message)

    def test_unknown_question_after_no_cannot_consume_the_slot(self):
        for message in (
            CONTINUE,
            "Do you want to pay? [yn] (n)",
            "What do you want to drop? [d or ?*]",
        ):
            with self.subTest(message=message):
                s = offer()
                confirm(s, frame(SINGLE), ("n", frame(message)))
                self.assertEqual(s.game.frame.prompt, message)

    def test_missing_slot_with_or_without_floor(self):
        for offered in ("a", "D", "abc", "a-cf", "f-h"):
            for floor in (True, False):
                with self.subTest(offered=offered, floor=floor):
                    s = offer()
                    item = frame(f"What do you want to eat? [{offered} or ?*]")
                    if floor:
                        confirm(s, frame(SINGLE), ("n", item))
                    else:
                        confirm(s, item)
                    self.assertEqual(s.game.frame.mode, "item")

    def test_changed_inventory_letter_cannot_rebind(self):
        s = offer()
        s.expect(("i", inventory("e")), (ESC, s.game.frame))
        s.say("确定")
        self.assertIsNone(s.game.pending)

    def test_repeated_floor_question_stops(self):
        s = offer()
        confirm(s, frame(DOUBLE), ("n", frame(DOUBLE)))
        self.assertEqual(s.game.frame.message, DOUBLE)
        s = offer()
        confirm(s, frame(APPLE), ("n", frame(ORANGE)), ("n", frame(APPLE)))
        self.assertEqual(s.game.frame.message, APPLE)

    def test_changed_turn_map_or_pet_stops_before_reply(self):
        for changed in (
            dict(turn=3),
            dict(tile="+"),
            dict(pets=[]),
            dict(effects="Satiated"),
        ):
            for message in (SINGLE, BAG):
                with self.subTest(changed=changed, message=message):
                    s = offer()
                    confirm(s, frame(message, **changed))
                    s = offer()
                    confirm(s, frame(COOKIE), ("n", frame(message, **changed)))

    def test_more_and_continue_are_not_approved_by_the_meal(self):
        s = offer()
        confirm(
            s, frame(SINGLE), ("n", frame(BAG)), ("d", frame(MORE, effects="Satiated"))
        )
        self.assertEqual(s.game.frame.mode, "more")
        s.expect((" ", frame(CONTINUE, effects="Satiated")))
        s.say("继续")
        self.assertEqual(s.game.frame.mode, "yesno")
        self.assertEqual(s.game.frame.prompt, CONTINUE)

    def test_already_satiated_never_enters_eat(self):
        before = frame(effects="Satiated")
        s = meal(before)
        # The refusal may be made before or after a read-only inventory refresh.
        s.expect(("i", inventory()), (ESC, before))
        s.game.interpret(REQUEST)
        self.assertIsNone(s.game.pending)
        self.assertEqual(s.game.frame.mode, "play")
        self.assertEqual(s.game.frame.stats["turn"], 2)
