import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from adventure import Adventure, question_matches
from inventory import parse_inventory
from nhtty import Frame, Tty
from test_real import finish_messages, isolated_game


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


class WebReviewTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_meal_approval_stays_with_the_displayed_proposal(self):
        """Exercise the actual UI handlers offline. No browser, game or HTTP."""
        script = Path(__file__).with_name("web") / "game.js"
        harness = """
        "use strict";
        const assert = require("node:assert/strict"), calls = [], nodes = {};
        function element() {
          return {
            value: "", style: {}, firstChild: {}, children: [], setAttribute() {},
            addEventListener(name, fn) { this[name] = fn; },
            append(child) { this.children.push(child); },
            replaceChildren() { this.children = []; },
            querySelectorAll() { return this.children; },
          };
        }
        const document = { ...element(), createElement: element, getElementById: id => nodes[id] ??= element() };
        class ResizeObserver { observe() {} }
        const setTimeout = () => {}, fetch = (url, options) => {
          if (url === "/act") calls.push(JSON.parse(options.body));
          return new Promise(() => {});
        };
        """
        checks = """
        const confirm = $("confirmStep"), cancel = $("cancelStep"), choices = $("replies");
        const submit = () => $("commands").onsubmit({ preventDefault() {} });
        const click = (button, detail = 1) => { button.onpointerdown(); button.onclick({ detail }); };
        const input = text => { say.value = text; say.oninput(); };
        const key = key => say.onkeydown({ key, preventDefault() {} });
        function display(id, pending = "confirm", meal_summary = "只吃背包 d 口粮 × 1") {
          waiting = false;
          data = { revision: id, events: [{ id }], frame: { mode: "play" }, map: {},
                   meal_pending: true, pending, meal_summary, choices: [{ letter: "d", name: "口粮" }] };
          renderChoices(data.frame);
          lockControls();
        }
        display("a", "choose");
        assert.equal(confirm.disabled, true);
        assert.deepEqual(choices.children.map(b => b.textContent), ["d · 口粮", "取消"]);
        const oldChoice = choices.children[0];
        input("确认"); submit(); input("");
        click(oldChoice);
        assert.deepEqual(calls.map(c => c.text), ["d"]);
        display("b");
        assert.equal(choices.children.length, 0);
        click(oldChoice);
        click(confirm, 2);
        confirm.onpointerdown();
        display("c");
        confirm.onclick({ detail: 1 });
        input("改吃苹果"); click(confirm); click(cancel);
        input("");
        say.compositionstart(); input("确认"); say.compositionend(); submit();
        input(" 确认 "); submit();
        input("确定"); display("d"); submit();
        input("");
        for (const text of ["确定", "确认"]) {
          index = historyList.push({ text });
          key("ArrowUp"); submit(); key("ArrowDown");
          void send(text);
        }
        input("改吃苹果"); key("ArrowUp"); key("Escape"); click(confirm);
        key("ArrowDown"); assert.equal(say.value, "改吃苹果"); input("");
        data.revision = "changed";
        click(confirm);
        display("e", "confirm", "   ");
        assert.equal(confirm.disabled, true);
        click(confirm); input("确认"); submit(); input("");
        click(cancel);
        display("f");
        assert.equal(confirm.title, data.meal_summary);
        click(confirm); click(confirm);
        display("g");
        input("确认"); key("Enter"); submit();
        display("h", "clause", "");
        input("");
        assert.equal(confirm.disabled, true);
        assert.equal(choices.children[0].textContent, "核对背包");
        click(choices.children[0]);
        display("i");
        input("确定"); key("Enter"); submit();
        assert.deepEqual(calls.map(c => [c.revision, c.text]),
                         [["a", "d"], ["e", "取消"], ["f", "确定"], ["g", "确认"], ["h", "确定"], ["i", "确定"]]);
        """
        subprocess.run(
            ["node", "-"],
            input=harness + script.read_text(encoding="utf-8") + checks,
            check=True,
            text=True,
            timeout=15,
        )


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
