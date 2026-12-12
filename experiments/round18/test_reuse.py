"""One-use floor listings, including their lifetime across Adventure.act calls."""

import unittest

from experiments.round15.test_guard import screen
from experiments.round16.test_pile import ESC, PILE, Script, bag, look, menu, one


class Session(Script):
    """Run the real dispatch and cleanup paths with a strict scripted terminal."""

    def __init__(self, *, reuse=True, followups=True):
        super().__init__()
        game = self.game
        game.reuse_floor = reuse
        game.ground_followups = followups
        game.dialogue_mode = game.routes = True
        game.revision = "script"
        game.record = self.record
        game.state = lambda: self.reply

    def record(self, text, before, intent, source, reply, **kwargs):
        self.reply = reply

    def say(self, text, **kwargs):
        reply = self.game.act(text, typed=True, **kwargs)
        if self.queue:
            raise AssertionError(f"Missing {self.queue[0][0]!r} after {reply!r}")
        return reply

    def describe(self, rows=PILE):
        if len(rows) == 1:
            self.expect((":", one(rows[0])))
        else:
            self.expect((":", look(*rows)), (" ", screen()))
        self.say("看看脚下")
        if len(self.game.ground_info or []) != len(rows):
            raise AssertionError("Expected a complete listing")


class Lifetime(unittest.TestCase):
    def assert_expired(self, s):
        self.assertIsNone(s.game.pending)
        self.assertIsNone(s.game.ground_snapshot)
        s.say("捡第一项")
        self.assertIsNone(s.game.pending)
        # A new named request must inspect the current ground, not revive
        # either the previous list or the quantity of any cancelled offer.
        s.offer(rows=("2 apples", "a key"))
        self.assertEqual(s.game.pending["count"], 2)

    def test_ordinal_requires_a_list_but_name_can_start_fresh(self):
        self.assert_expired(Session())

    def test_disabled_reuse_keeps_the_second_read(self):
        for followups in (True, False):
            with self.subTest(followups=followups):
                s = Session(reuse=not followups, followups=followups)
                s.describe()
                s.offer()
                self.assertEqual(s.game.pending["count"], 3)

    def test_intervening_request_even_without_keys_consumes_list(self):
        for text in ("状态", "取消", "捡第七项"):
            with self.subTest(text=text):
                s = Session()
                s.describe()
                s.say(text)
                self.assert_expired(s)

    def test_native_key_and_inventory_sync_expire_even_on_identical_map(self):
        for kind, text, steps in (
            ("key", "Escape", ((ESC, screen()),)),
            ("sync", "", (("i", bag(2)), (ESC, screen()))),
        ):
            with self.subTest(kind=kind):
                s = Session()
                s.describe()
                s.expect(*steps)
                s.say(text, kind=kind)
                self.assert_expired(s)

    def test_new_game_cannot_inherit_an_identical_map(self):
        s = Session()
        s.describe()
        tty = s.game.tty
        tty.has_save = tty.connected = lambda: False
        tty.start = screen
        s.expect(("i", bag(2)), (ESC, screen()))
        s.game.start()
        self.assertFalse(s.queue)
        self.assert_expired(s)

    def test_external_change_drops_list_before_interpretation(self):
        for changed in (
            screen(turn=2),
            screen(tiles={(8, 4): "k"}),
            screen(pets=[[6, 4]]),
            screen(message="Something moved."),
        ):
            for text in ("捡第一项", "捡起苹果"):
                with self.subTest(text=text, change=changed.fingerprint[:1]):
                    s = Session()
                    s.describe()
                    s.game.tty.read = lambda: changed
                    s.say(text)
                    self.assertIsNone(s.game.pending)
                    self.assertIsNone(s.game.ground_snapshot)
                    # Returning to the same pixels must not revive it.
                    s.game.frame = screen()
                    s.game.tty.read = lambda: s.game.frame
                    self.assert_expired(s)

    def test_pet_highlight_change_also_expires_list_without_route_preview(self):
        # Pet highlights are not part of Frame.fingerprint. The live read
        # must compare them even if the unrelated route feature is off.
        s = Session()
        s.game.routes = False
        s.describe()
        s.game.tty.read = lambda: screen(pets=[[6, 4]])
        s.say("捡第一项")
        self.assertIsNone(s.game.pending)
        self.assertIsNone(s.game.ground_snapshot)

    def test_review_only_cannot_reserve_the_list_for_another_turn(self):
        s = Session()
        s.describe()
        text = "捡第一项"
        preview = s.game.preview(text)
        s.say(text, preview_id=preview["preview_id"], review_only=True)
        self.assert_expired(s)

    def test_cancelled_offer_is_not_reusable(self):
        s = Session()
        s.describe()
        s.say("捡起苹果")
        s.say("只拿一个")
        s.say("取消")
        s.say("确定")
        self.assert_expired(s)


class Offer(unittest.TestCase):
    def test_immediate_named_and_ordinal_offers_and_edits_send_no_keys(self):
        for rows in (PILE, ("3 apples",)):
            for text in ("捡起苹果", "捡第一项"):
                with self.subTest(rows=rows, text=text):
                    s = Session()
                    s.describe(rows)
                    s.say(text)
                    q = s.game.pending
                    self.assertEqual(q["type"], "ground_pickup")
                    self.assertEqual(q["rows"], rows)
                    self.assertEqual(q["item"].raw, "3 apples")
                    self.assertEqual(q["count"], 3)
                    self.assertIsNone(s.game.ground_snapshot)
                    for edit, amount in (("只拿一个", 1), ("再多拿一个", 2)):
                        s.say(edit)
                        self.assertEqual(s.game.pending["count"], amount)
                        self.assertEqual(s.game.pending["rows"], rows)
                        self.assertEqual(s.game.frame.stats["turn"], 1)

    def test_latest_list_replaces_the_previous_order(self):
        s = Session()
        s.describe()
        s.describe(PILE[::-1])
        s.say("捡第一项")
        self.assertEqual(s.game.pending["item"].raw, "a key")

    def test_reuse_still_rejects_unsafe_or_ambiguous_targets(self):
        for rows in (
            ("an apple", "a blessed apple"),
            ("an apple (unpaid, 5 zorkmids)", "a key"),
        ):
            with self.subTest(rows=rows):
                s = Session()
                s.describe(rows)
                s.say("捡起苹果")
                self.assertIsNone(s.game.pending)
                self.assertIsNone(s.game.ground_snapshot)

    def test_confirmation_rechecks_every_row_and_order_after_edit(self):
        for rows in (
            PILE[::-1],
            ("3 apples", "a banana"),
            ("2 apples", "a key"),
            (*PILE, "a banana"),
        ):
            for text in ("捡起苹果", "捡第一项"):
                with self.subTest(rows=rows, text=text):
                    s = Session()
                    s.describe()
                    s.say(text)
                    s.say("改成两个")
                    self.assertEqual(s.game.pending["count"], 2)
                    s.recheck(rows)
                    s.say("确定")
                    self.assertIsNone(s.game.pending)
                    self.assertIsNone(s.game.ground_snapshot)
                    s.say("确定")
                    self.assertEqual(s.game.frame.stats["turn"], 1)

    def test_single_stack_must_still_be_alone_and_unchanged(self):
        for current in (("2 apples",), PILE):
            with self.subTest(current=current):
                s = Session()
                s.describe(("3 apples",))
                s.say("捡起两个苹果")
                if len(current) == 1:
                    s.expect(("i", bag(2)), (ESC, screen()), (":", one(current[0])))
                else:
                    s.recheck(current)
                s.say("确定")
                self.assertIsNone(s.game.pending)
                self.assertEqual(s.game.frame.stats["turn"], 1)

    def test_single_and_multiple_confirm_only_after_fresh_native_inspection(self):
        for rows in (PILE, ("3 apples",)):
            with self.subTest(rows=rows):
                s = Session()
                s.describe(rows)
                text = "捡第一项"
                preview = s.game.preview(text)
                s.say(text, preview_id=preview["preview_id"])
                s.say("改成两个")
                done = screen(turn=2)
                if len(rows) == 1:
                    s.expect(
                        ("i", bag(2)),
                        (ESC, screen()),
                        (":", one(rows[0])),
                        ("2,", done),
                    )
                else:
                    s.recheck()
                    s.expect((",", menu()), ("2J", menu("#")), ("\r", done))
                s.expect(("i", bag(4)), (ESC, done))
                self.assertIn("已捡起苹果 × 2", s.say("确定"))
                s.say("确定")
                self.assertEqual(s.game.frame.stats["turn"], 2)
                self.assertIsNone(s.game.pending)


if __name__ == "__main__":
    unittest.main()
