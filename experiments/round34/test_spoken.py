"""Check actual offers with the language model unavailable and targeting unambiguous."""

import unittest
from unittest.mock import Mock

from experiments.round32.test_turn_watch import session
from experiments.round33.evaluate import frame
from experiments.round34.replay import NEGATIVES, REQUESTS


class Spoken(unittest.TestCase):
    def test_wounded(self):
        for text in REQUESTS:
            t = session(frame())
            t.game.adviser = Mock()
            self.assertIn("最多 20 回合", t.say(text))
            self.assertFalse(t.game.adviser.mock_calls)
            t.expect((".", frame(17, 2)), (".", frame(18, 3)))
            self.assertIn("2/20", t.say("确认"))
            self.assertFalse(t.game.pending)

    def test_do_not_turn_reports_into_proposals(self):
        for text in (
            *NEGATIVES,
            "别动，血满了",
            "在这儿满血",
            "站着血量满了",
            "我站着血满了",
            "原地休息到满血了",
            "大家都说站在这里就能回满血",
            "原地静养到满血，最多十轮，顺手开门",
            "歇会儿等到宠物血满",
            "等到HP满了还有多久",
        ):
            t = session(frame())
            t.say(text)
            self.assertFalse(t.game.pending, text)

    def test_cap_is_never_discarded(self):
        t = session(frame())
        self.assertIn("最多 3 回合", t.say("原地歇到满血，最多三轮"))
        t.say("取消")
        t.say("原地静养到满血，最多三轮")
        self.assertFalse(t.game.pending)

    def test_no_automatic_replay(self):
        for text in REQUESTS:
            t = session(frame(18))
            self.assertIn("已达到目标", t.say(text))
            t = session(frame())
            t.game.watch_turns = False
            self.assertIn("未开启", t.say(text))
            self.assertFalse(t.game.pending)
