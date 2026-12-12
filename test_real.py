"""Opt in with NH_REAL=1 python3 -m unittest -v test_real.

Runs the installed, unmodified game without a model. Every run gets a disposable
playground, save directory, and tmux server. No web client or existing session
is used.
"""

import json
import os
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from adventure import Adventure
from nhtty import DIR_CN, DIRECTIONS, OFFSET, Tty


@contextmanager
def isolated_game(role="valkyrie"):
    # Keep the private UNIX socket path short even on macOS. The random profile
    # also determines Tty's -L label. Establish cleanup before starting the game.
    with tempfile.TemporaryDirectory(prefix="nh-real-", dir="/tmp") as temp:
        home = Path(temp).resolve()
        with patch.dict(os.environ, TMUX_TMPDIR=str(home), HOME=str(home)):
            owner = Tty(home, player="Test")
            if owner.connected():
                raise RuntimeError("Expected an unused private tmux socket.")
            game = None
            try:
                game = Adventure(
                    home=home, ai=False, player="Test", fast_tty=os.getenv("NH_FAST_TTY") == "1", role=role
                )
                if game.tty.tmux != owner.tmux or game.tty.game != home / "game":
                    raise RuntimeError("Unexpected test playground.")
                for _ in range(3):
                    if game.frame.mode != "more":
                        break
                    game.act("继续")
                yield game
            finally:
                if game:
                    game.tty.close()
                # tmux can return while NetHack is still handling SIGHUP and
                # writing a save file. Wait for this isolated child before cleanup.
                pid = owner.run(
                    "display-message", "-pt", "play:0.0", "#{pane_pid}", check=False
                ).stdout.strip()
                owner.run("kill-session", "-t", "=play", check=False)
                if pid.isdecimal():
                    for _ in range(200):
                        try:
                            os.kill(int(pid), 0)
                        except ProcessLookupError:
                            break
                        time.sleep(0.01)


def finish_messages(game):
    # More prompts can appear during any turn, including a successful item
    # change. Never dismiss a real choice or re-send the turn-taking action.
    for _ in range(5):
        if game.frame.mode != "more":
            break
        game.act("继续")
    if game.frame.mode != "play":
        raise AssertionError(game.events[-3:])
    return game.state()


def log_rows(game):
    return [json.loads(s) for s in game.path.read_text(encoding="utf-8").splitlines()]


def shield(state):
    return next(i for i in state["items"] if i["category"] == "armor" and "shield" in i["raw"])


@unittest.skipUnless(os.environ.get("NH_REAL") == "1", "set NH_REAL=1 to run NetHack")
class RealGame(unittest.TestCase):
    def check_log(self, game):
        rows = log_rows(game)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertEqual(rows[-1]["id"], game.state()["revision"])
        self.assertEqual(rows[-1]["inventory"], game.items)
        self.assertEqual(rows[-1]["after"], game.frame.snapshot())
        for index, row in enumerate(rows):
            with self.subTest(index=index, text=row["text"]):
                self.assertTrue(row["time"])
                self.assertIn("reply", row)
                if row["op"] != "start":
                    self.assertGreater(index, 0)
                    self.assertEqual(row["before"], rows[index - 1]["after"])
                for step in row["steps"]:
                    self.assertTrue(step["key"])
                    self.assertIn("screen", step["after"])
                if row["steps"]:
                    self.assertEqual(row["steps"][-1]["after"], row["after"])
                else:
                    self.assertEqual(row["before"], row["after"])

    def test_inventory_equipment_prompts_and_save(self):
        with isolated_game() as game:
            self.assertEqual(game.frame.mode, "play", game.frame.view)
            start = game.frame.stats.copy()
            self.assertIn("Test", start["hero"])
            original = shield(game.state())
            self.assertTrue(original["equipped"])
            for text in ("看看贝背包", "包里有啥？"):
                state = game.act(text)
                self.assertEqual(state["events"][-1]["op"], "inventory")
                self.assertEqual(shield(state), original)
                self.assertEqual(game.frame.mode, "play")
                self.assertEqual(game.frame.stats["turn"], start["turn"])
                self.assertTrue(any(s["after"]["mode"] == "menu" for s in game.steps))

            game.act("脱衣服")
            self.assertIn("T", [s["key"] for s in game.steps])
            undressed = finish_messages(game)
            self.assertFalse(shield(undressed)["equipped"], game.events[-3:])
            self.assertGreater(game.frame.stats["ac"], start["ac"])
            turn = game.frame.stats["turn"]
            game.act("脱盔甲")
            self.assertEqual(game.frame.stats["turn"], turn)
            self.assertNotIn("T", [s["key"] for s in game.steps])
            game.act("穿上盾牌")
            restored = finish_messages(game)
            self.assertTrue(shield(restored)["equipped"])
            self.assertEqual(game.frame.stats["ac"], start["ac"])
            self.assertEqual(game.frame.mode, "play")

            # A statement, a negation, a question and an absent item must not
            # cause a gameplay action. Inventory inspection itself costs no time.
            turn = game.frame.stats["turn"]
            for text in ("我饿了", "先别脱盔甲", "能吃口粮吗？", "喝已经鉴定过的治疗药水"):
                state = game.act(text)
                self.assertIsNone(state["pending"], text)
                self.assertEqual(game.frame.stats["turn"], turn, text)
                self.assertTrue(all(s["key"] in ("i", "\x1b", " ") for s in game.steps), text)
                self.assertTrue(shield(state)["equipped"])

            self.assertEqual(game.act("吃口粮")["pending"], "confirm")
            self.assertIsNone(game.act("取消")["pending"])
            self.assertEqual(game.frame.stats["turn"], turn)
            self.assertTrue(any("food ration" in i["raw"] for i in game.items))

            # Exercise a real NetHack prompt independently of the client's own
            # confirmation UI. No item is selected or consumed.
            game.act("d", kind="key")
            self.assertEqual(game.frame.mode, "item", game.frame.view)
            game.act("取消")
            self.assertEqual(game.frame.mode, "play", game.frame.view)
            self.assertEqual(game.frame.stats["turn"], turn)
            self.assertEqual(shield(game.state()), original)

            # Persist a non-default state: the shield is off and the game
            # clock has advanced. Restarting a fresh random world cannot pass.
            game.act("脱盔甲")
            saved = finish_messages(game)
            self.assertFalse(shield(saved)["equipped"], game.events[-3:])
            stats = saved["frame"]["stats"]
            self.assertGreater(stats["turn"], start["turn"])
            game.act("存档退出")
            self.assertEqual(game.frame.mode, "yesno")
            self.assertIn("Really save?", game.frame.prompt)
            ended = game.act("确定")
            self.assertTrue(ended["saved"], game.frame.view)
            self.assertTrue(game.tty.has_save())
            self.check_log(game)
            game.act("", kind="resume")
            state = finish_messages(game)
            self.assertEqual(game.frame.mode, "play", game.frame.view)
            self.assertEqual(state["frame"]["cursor"], saved["frame"]["cursor"])
            for field in ("turn", "ac", "depth", "hero"):
                self.assertEqual(game.frame.stats[field], stats[field])
            self.assertEqual(shield(state), shield(saved))
            game.act("穿上小盾牌")
            self.assertTrue(shield(finish_messages(game))["equipped"])
            self.check_log(game)

    def test_blocked_move(self):
        # Use adjacent straight walls only. A doorway uses the same glyph,
        # so require a continuous wall on both sides. Never step toward a
        # pet, unknown tile or monster just to construct a test fixture.
        for _ in range(10):
            with isolated_game() as game:
                f = game.frame
                self.assertEqual(f.mode, "play", f.view)
                for d in ("n", "s", "w", "e"):
                    dx, dy = OFFSET[d]
                    wall = "-" if dy else "|"
                    if not all(f.cell(f.x + dx + j * dy, f.y + dy + j * dx) == wall for j in (-1, 0, 1)):
                        continue
                    state = game.act("往" + DIR_CN[d] + "走")
                    self.assertIn(DIRECTIONS[d], [s["key"] for s in game.steps])
                    self.assertEqual(state["frame"]["cursor"], [f.x, f.y])
                    self.assertEqual(game.frame.stats["turn"], f.stats["turn"])
                    self.assertRegex(state["events"][-1]["reply"], "墙|无法通过")
                    self.check_log(game)
                    return
        self.skipTest("No immediate straight wall on ten randomized starting maps.")


if __name__ == "__main__":
    unittest.main()
