"""Exercise terminal isolation from the same public entry point as the browser."""

import unittest

import doors
from experiments.round15.test_guard import screen
from experiments.round23.evaluate import FOCUS, HALL, ROOM, Trial, line
from nhtty import DIR_CN, DIRECTIONS, OFFSET


class Doors(unittest.TestCase):
    def test_eight_directions_both_states(self):
        for d, (dx, dy) in OFFSET.items():
            pt = 7 + dx, 4 + dy
            for op, ch, glyph in (("open", "o", "+"), ("close", "c", "|")):
                with self.subTest(direction=d, op=op):
                    t = Trial({pt: (glyph, doors.DETAIL[op])})
                    t.say(doors.LABEL[op] + DIR_CN[d] + "方的门")
                    look = [";", DIRECTIONS[d], ";"]
                    self.assertEqual(t.keys, look)
                    self.assertEqual(t.game.pending["type"], "door")
                    self.assertEqual(t.game.pending["intent"]["direction"], d)
                    self.assertIn(f"{pt[0]},{pt[1]}", t.game.pending["summary"])
                    t.say("确认")
                    self.assertEqual(t.keys, look * 2 + [ch, DIRECTIONS[d]])
                    self.assertIsNone(t.game.pending)
                    t.say("确定")
                    self.assertEqual(t.keys, look * 2 + [ch, DIRECTIONS[d]])

    def test_compass_and_background(self):
        for word, d in zip("西南北东", "wsne", strict=True):
            self.assertEqual(
                doors.parse(f"风有点大，把{word}面的门关严实了")["direction"], d
            )
        self.assertEqual(doors.parse("把东南方那道门推开")["direction"], "se")
        self.assertEqual(doors.parse("关上面的门")["direction"], "n")
        self.assertEqual(doors.parse("关下边的门")["direction"], "s")
        self.assertTrue(doors.parse("关上门")["door_implicit"])

    def test_ambiguous_or_reported_commands(self):
        for text in (
            "打开左门还是关上右门",
            "开下门",
            "开下左门",
            "先别开左边的门",
            "关左门再搜索",
            "开门？",
            "门开了",
            "左边的门关了",
            "门已经关上啦",
            "要是安全，打开左门",
            "他正在追我，他说开门",
            "屏幕上写着开门",
            "开两扇门",
            "关门\n开门",
            "向左开门" * 32,
        ):
            with self.subTest(text=text):
                t = Trial()
                t.say(text)
                self.assertFalse(t.keys or t.game.pending)

    def test_multi_and_no_eligible(self):
        t = Trial({**ROOM, (8, 4): ("+", "closed door")})
        self.assertIn("多扇", t.say("开门"))
        self.assertFalse(t.writes or t.game.pending)
        for op, text in (("open", "打开左下的门"), ("close", "关左边的门")):
            t = Trial(HALL)
            t.say(text)
            self.assertEqual(len(t.keys), 3)
            self.assertFalse(t.writes or t.game.pending)
            self.assertIn(doors.DETAIL[op], t.game.native)

    def test_exclude_decoys_when_only_one_door_remains(self):
        for text, d in (("开门", "e"), ("关门", "s")):
            t = Trial(HALL)
            t.say(text)
            self.assertEqual(t.game.pending["intent"]["direction"], d)
            self.assertFalse(t.writes)

    def test_only_last_exact_door_can_be_reused(self):
        for target, (x, y) in FOCUS.items():
            for text in (
                "打开这道门",
                "把那扇门，先打开",
                "打开刚看过的那一扇门",
                "打开它",
                "我指的这道门，打开吧",
            ):
                t = Trial(HALL)
                t.say(f"远看坐标{x},{y}")
                t.keys.clear()
                t.say(text)
                self.assertFalse(t.keys)
                self.assertEqual(
                    bool(t.game.pending), target == "right", (target, text)
                )
                self.assertIsNone(t.game.door_focus)

    def test_preview_never_counts_as_approval(self):
        t = Trial()
        t.say("远看坐标6,4")
        t.keys.clear()
        p = t.game.preview("开这扇门")
        self.assertTrue(p["door"] and p["followup"])
        self.assertFalse(t.keys or t.game.pending)
        t.say("开这扇门", preview_id=p["preview_id"])
        self.assertEqual(t.game.pending["type"], "door")
        self.assertFalse(t.keys)
        t.say("取消")
        with self.assertRaises(ValueError):
            t.say("开这扇门", preview_id=p["preview_id"])

    def test_reference_expires_after_an_intervening_request(self):
        t = Trial()
        t.say("远看坐标6,4")
        self.assertEqual(doors.action(t.game), "打开这扇门")
        t.keys.clear()
        t.say("状态")
        self.assertFalse(doors.action(t.game))
        self.assertEqual(t.say("打开这扇门"), doors.LOST)
        self.assertFalse(t.keys or t.game.pending)

    def test_cancel_and_unexpected_words(self):
        for text in (
            "取消",
            "不",
            "确定，再关门",
            "确认一下",
            "确定？",
            "先往左",
            "开右门",
        ):
            t = Trial()
            t.say("开门")
            t.keys.clear()
            t.say(text)
            t.say("确定")
            self.assertFalse(t.keys or t.game.pending)

    def test_no_action_when_hero_or_pet_changed(self):
        for changed in (screen(turn=2), screen((8, 4)), screen(pets=[[8, 4]])):
            t = Trial()
            t.say("开门")
            t.keys.clear()
            t.game.tty.read = lambda: changed
            t.say("确定")
            self.assertFalse(t.keys or t.game.pending)

    def test_pet_on_target_or_impaired(self):
        t = Trial(pets=[[6, 4]])
        t.say("打开左门")
        self.assertFalse(t.game.pending or t.keys)
        t = Trial()
        t.game.frame.stats["effects"] = "Blind"
        t.say("开门")
        self.assertFalse(t.game.pending or t.keys)

    def test_glance_recheck_even_with_identical_glyph(self):
        t = Trial(dict(ROOM))
        t.say("打开左门")
        t.keys.clear()
        t.tiles[6, 4] = "+", "a spellbook"
        self.assertEqual(t.say("确定"), doors.CHANGED)
        self.assertEqual(t.keys, list(";h;"))
        self.assertFalse(t.game.pending)

    def test_odd_prompt_never_consumes_a_subsequent_move(self):
        t = Trial()
        t.say("打开左门")

        def send(frame, key):
            if key == "\x1b":
                t.keys.append(key)
                return t.start
            result = t.exchange(frame, key)
            return line(result, result.message, (18, 0)) if key == "o" else result

        t.game.tty.send = send
        t.keys.clear()
        self.assertEqual(t.say("确定"), doors.CANCEL)
        self.assertEqual(t.game.hint(), doors.CANCEL)
        for cmd in ("往下走一步", "左", "自己", "确定"):
            self.assertEqual(t.say(cmd), doors.CANCEL)
        self.assertEqual(t.keys, list(";h;o"))
        t.say("取消")
        self.assertEqual(t.keys, list(";h;o\x1b"))
        self.assertFalse(t.game.door_blocked)

    def test_locked_resisted_and_verified_changes(self):
        for text, message, glyph, point, answer in (
            ("开门", "This door is locked.", "+", (6, 4), "门锁着"),
            ("关门", "The door resists!", "|", (7, 3), "门没关上"),
            ("开门", "The door resists!  You hear something.", "+", (6, 4), "门没打开"),
            ("开门", "The door opens.", "|", (6, 4), "已打开"),
            ("关门", "The door closes.", "+", (7, 3), "已关上"),
            ("开门", "The door opens.", "d", (6, 4), "未核实"),
        ):
            t = Trial()
            t.say(text)

            def send(frame, key):
                result = t.exchange(frame, key)
                if frame.mode == "direction":
                    return screen(turn=2, tiles={point: glyph}, message=message)
                return result

            t.game.tty.send = send
            self.assertIn(answer, t.say("确定"))
            self.assertEqual(len(t.writes), 2)

    def test_legacy_toggle(self):
        t = Trial()
        t.game.door_review = False
        t.say("打开左边的门")
        self.assertEqual(t.writes, ["o", "h"])
