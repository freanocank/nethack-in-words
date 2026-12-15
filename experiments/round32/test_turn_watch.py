"""Exercise the actual dispatch, confirmation, and per-key break conditions."""

import unittest
from unittest.mock import Mock

import dialogue
import turn_watch
from experiments.round15.test_guard import screen
from experiments.round18.test_reuse import Session

SEARCH = "搜索五次，有怪就停"
WAIT = "见到怪就停，原地等五回合"


def session(frame=None):
    t = Session()
    t.game.watch_turns = True
    t.game.frame = frame or screen(pets=[])
    return t


class WatchedTurns(unittest.TestCase):
    def test_each_visible_creature_and_known_pet(self):
        for c in "dXF@&:;,'~":
            f = screen(tiles={(27, 10): c}, pets=[])
            t = session(f)
            self.assertIn("疑似生物", t.say(WAIT))
            self.assertFalse(t.game.pending)
            t = session(screen(pets=[[8, 4]], tiles={(8, 4): "d"}))
            t.say(SEARCH)
            t.expect(
                ("s", screen(turn=2, pets=[[9, 4]], tiles={(9, 4): "d"})),
                (
                    "s",
                    screen(turn=3, pets=[[10, 4]], tiles={(10, 4): "d", (27, 10): c}),
                ),
            )
            reply = t.say("确定")
            self.assertIn("2/5", reply)
            self.assertIn("(27,10)", reply)
            self.assertFalse(t.game.pending)
            t.say("确定")

    def test_other_stops(self):
        hp = screen(turn=2)
        hp.stats["hp"] -= 1
        affected = screen(turn=2)
        affected.stats["effects"] = "Hungry"
        for changed in (
            hp,
            affected,
            screen(turn=2, message="You hear something."),
            screen(turn=2, message="--More--"),
            screen(turn=1),
            screen(turn=3),
            screen((6, 4), turn=2),
        ):
            t = session()
            t.say(WAIT)
            t.expect((".", changed))
            t.say("确认")
            self.assertEqual(len(t.game.steps), 1)
            self.assertFalse(t.game.pending)

    def test_no_followup_or_model_and_exact_maximum(self):
        t = session()
        g = t.game
        g.adviser = Mock()
        text = "等二十轮，有怪马上停"
        preview = g.preview(text)
        self.assertTrue(preview["watch"])
        self.assertFalse(g.pending)
        t.say(text, preview_id=preview["preview_id"])
        self.assertTrue(g.pending["intent"]["watch"])
        self.assertIsNone(dialogue.panel(g))
        t.expect(*((".", screen(turn=i, pets=[])) for i in range(2, 22)))
        self.assertIn("20/20", t.say("确定"))
        self.assertFalse(g.adviser.mock_calls)
        self.assertFalse(g.pending)

    def test_refuse_stale_confirmation_and_compound_replies(self):
        for reply in ("确定再走一步", "是", "取消", "改成十次", "别搜了"):
            t = session()
            t.say(SEARCH)
            t.say(reply)
            t.say("确定")
            self.assertFalse(t.game.pending)
        start = screen(tiles={(9, 4): "d"}, pets=[[9, 4]])
        for end in (screen(turn=2), screen(tiles={(9, 4): "d"}, pets=[])):
            t = session(start)
            t.say(SEARCH)
            self.assertTrue(t.game.pending)
            t.game.tty.read = lambda: end
            self.assertIn("改变", t.say("确定"))
            self.assertFalse(t.game.pending)

    def test_count_and_scope_boundaries(self):
        for word in (
            "半",
            "一二",
            "0",
            "-1",
            "21",
            "三十",
            "十两",
            "几",
            "3.5",
            "两三",
        ):
            self.assertTrue(
                turn_watch.parse("搜" + word + "次，有怪就停")["watch_error"]
            )
        for phrase in (
            "搜三次就停",
            "等五回合就停",
            "搜一下",
            "查看宠物",
            "有怪吗",
            "防御等级有点怪，给我看下当前装备",
            "等宠物过来才下楼。",
            "怪离我两格，咋在原地等一回合",
            "怪物等级，停一下",
        ):
            self.assertIsNone(turn_watch.parse(phrase))
        t = session()
        t.expect(("s", screen(turn=2, tiles={(6, 4): "x"}, pets=None)))
        self.assertIn("身旁", t.say("搜三次就停"))
        self.assertFalse(t.game.pending)

    def test_preview_cancel_and_plain_commands_when_disabled(self):
        t = session()
        t.game.watch_turns = False
        for text in (SEARCH, "有怪就停，原地搜索二十次", "看到怪物就停，帮我搜12遍"):
            self.assertIn("未开启", t.say(text))
            self.assertFalse(t.game.pending)
        self.assertEqual(t.game.frame.stats["turn"], 1)
        t.expect((".", screen(turn=2)), (".", screen(turn=3)))
        t.say("等两回合")
        self.assertEqual(t.game.frame.stats["turn"], 3)
