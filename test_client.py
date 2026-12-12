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


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class WebReviewTest(unittest.TestCase):
    """Exercise the actual UI handlers offline. No browser, game or HTTP."""

    def run_client(self, checks):
        script = Path(__file__).with_name("web") / "game.js"
        harness = """
        "use strict";
        const assert = require("node:assert/strict"), calls = [], nodes = {};
        function element() {
          return {
            value: "", style: {}, firstChild: {}, children: [],
            setAttribute(name, value) { this[name] = value; },
            addEventListener(name, fn) { this[name] = fn; },
            append(...children) { this.children.push(...children); },
            contains(child) { return this.children.includes(child); },
            focus() { document.activeElement = this; },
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
        helpers = """
        const confirm = $("confirmStep"), cancel = $("cancelStep"), choices = $("replies");
        const submit = () => $("commands").onsubmit({ preventDefault() {} });
        const click = (button, detail = 1) => { button.onpointerdown(); button.onclick({ detail }); };
        const input = text => { say.value = text; say.oninput(); };
        const key = key => say.onkeydown({ key, preventDefault() {} });
        """
        subprocess.run(
            ["node", "-"],
            input=harness + script.read_text(encoding="utf-8") + helpers + checks,
            check=True,
            text=True,
            timeout=15,
        )

    def test_key_help_fills_a_draft_without_sending_or_overwriting(self):
        self.run_client(
            """
        const card = $("keyTip"), example = "打开右边的门";
        const tip = {topic:"open", title:"开门", keys:["o", "l"], example};
        function display(id, extra = {}) {
          data = {revision:id, events:[{id,reviewable:true,prediction:{op:"unknown"}}],
                  frame:{mode:"play"}, map:{}, key_help:true, key_tip:tip, ...extra};
          renderChoices(data.frame);
          lockControls();
          return card.children.at(-1);
        }
        const old = display("a");
        assert.equal(card.hidden, false);
        assert.equal(card.children[0].textContent, "开门");
        assert.deepEqual(card.children[1].children.map(e => e.textContent), ["o", "→", "l"]);
        assert.equal(old.textContent, "填入例句");
        assert.equal($("editReply").children.length, 0);
        guide.showModal = () => { guide.open = true; };
        instruction();
        assert.ok($("details").children.some(b => b.textContent === "开右边的门按什么键"));
        click(old);
        guide.open = false;
        old.onpointerdown();
        const fill = display("b");
        old.onclick({detail:1}); click(old);
        assert.equal(say.value, "");
        index = historyList.push({text:"开右边的门按什么键", typed:true});
        input("我有自己的草稿"); click(fill);
        key("ArrowUp"); key("Escape"); click(fill);
        assert.equal(say.value, "");
        assert.equal(fill.disabled, true);
        key("ArrowDown");
        assert.equal(say.value, "我有自己的草稿");
        key("Escape");
        say.compositionstart(); fill.onpointerdown(); say.compositionend(); fill.onclick({detail:1});
        click(fill, 2);
        assert.equal(say.value, "");
        click(fill); click(fill);
        assert.equal(say.value, example);
        assert.equal(document.activeElement, say);
        assert.equal(fill.disabled, true);
        assert.equal(historyList.length, 1);
        let prevented = false;
        say.onkeydown({key:"Enter", repeat:true, preventDefault() { prevented = true; }});
        assert.equal(prevented, true);
        key("ArrowUp"); key("ArrowDown");
        assert.equal(say.value, example);
        assert.equal(typedInput, false);
        key("Escape");
        data.revision = "stale"; click(fill);
        assert.equal(say.value, "");
        for (const extra of [{pending:"confirm"}, {pending:"door"}, {key_help:false}, {key_tip:null},
                             {frame:{mode:"direction"}}, {revision:"stale"}]) {
          display("c", extra);
          assert.equal(card.hidden, true);
        }
        raw = true;
        display("d");
        assert.equal(card.hidden, true);
        raw = false;
        display("e", {key_tip:{title:"使用", keys:["a","物品字母","方向"], example:""}});
        assert.equal(card.children.length, 2);
        assert.deepEqual(card.children[1].children.map(e => e.textContent), ["a","→","物品字母","→","方向"]);
        click(display("f"));
        assert.deepEqual(calls, []);
        submit();
        assert.deepEqual(calls.map(c => [c.kind, c.text]), [["say", example]]);
            """
        )

    def test_door_shortcut_and_approval_are_separate_events(self):
        self.run_client(
            """
        const doors = $("doorPick"), route = $("previewRoute"), decision = $("stepDecision");
        function display(id, action = "", pending = null, extra = {}) {
          waiting = false;
          data = { revision:id, events:[{id, glance:{glyph:"+"}}], map:{}, frame:{mode:"play"},
                   pending, door_review:true, door_action:action, door_summary:"打开右边的门", ...extra };
          renderChoices(data.frame);
          lockControls();
        }
        display("a", "", null, {routes:true});
        assert.equal(route.hidden, false);
        assert.equal(doors.children.length, 0);
        display("b", "确定");
        assert.equal(doors.children.length, 0);
        display("c", "打开这扇门", null, {door_review:false});
        assert.equal(doors.children.length, 0);
        display("d", "打开这扇门", null, {routes:true});
        const old = doors.children[0];
        assert.equal(old.textContent, "打开这扇门");
        assert.equal(route.hidden, true);
        assert.equal(decision.hidden, true);
        old.onpointerdown();
        display("e", "打开这扇门");
        old.onclick({detail:1}); click(old);
        const open = doors.children[0];
        input("还没写完"); click(open); input("");
        say.compositionstart(); click(open); say.compositionend();
        click(open); click(open);
        display("f", "打开这扇门", "door");
        assert.equal(doors.children.length, 0);
        assert.equal(decision.hidden, false);
        assert.equal(confirm.title, data.door_summary);
        click(confirm, 2);
        confirm.onpointerdown();
        display("g", "", "door");
        confirm.onclick({detail:1});
        for (const text of ["确定", "确认"]) {
          index = historyList.push({ text });
          key("ArrowUp"); submit(); key("ArrowDown");
          input(" " + text); submit(); input("");
          void send(text);
        }
        input("确认"); display("h", "", "door"); submit(); input("");
        say.compositionstart(); input("确定"); say.compositionend(); submit(); input("");
        click(cancel);
        display("i", "关上这扇门");
        click(doors.children[0]);
        for (const bad of [{door_summary:"  "}, {door_review:false}, {map:null}, {revision:"stale"}]) {
          display("j", "", "door", bad);
          assert.equal(confirm.disabled, true);
          click(confirm); input("确认"); key("Enter"); submit(); input("");
        }
        display("k", "", "door", {door_summary:"关上左边的门"});
        click(confirm); click(confirm);
        display("l", "", "door");
        input("确认"); key("Enter"); submit();
        assert.deepEqual(calls.map(c => [c.revision, c.text]),
                         [["e", "打开这扇门"], ["h", "取消"], ["i", "关上这扇门"], ["k", "确定"], ["l", "确认"]]);
            """
        )

    def test_unexpected_door_direction_only_offers_cancel(self):
        self.run_client(
            """
        data = { revision:"a", events:[{id:"a"}], frame:{mode:"direction"}, map:{},
                 door_review:true, door_blocked:true };
        document.querySelectorAll = selector => selector.includes("#pad") ? $("pad").children : [];
        function drawPrompt() {
          waiting = false;
          renderChoices(data.frame);
          lockControls();
        }
        drawPrompt();
        assert.deepEqual(choices.children.map(b => b.textContent), ["取消"]);
        assert.equal($("directions").hidden, true);
        assert.ok($("pad").children.every(b => b.disabled));
        assert.equal($("rawButton").disabled, false);
        choices.children[0].onclick();
        raw = true;
        drawPrompt();
        assert.equal(choices.children.length, 0);
        document.keydown({ key:"ArrowRight", preventDefault() {} });
        assert.deepEqual(calls.map(c => [c.kind,c.text]), [["say","取消"],["key","l"]]);
        raw = false;
        data.door_blocked = false;
        drawPrompt();
        assert.equal($("directions").hidden, false);
        assert.ok($("pad").children.every(b => !b.disabled));
        assert.ok(choices.children.some(b => b.textContent === "右"));
            """
        )

    def test_door_preview_does_not_offer_an_inventory_check(self):
        self.run_client(
            """
        const requestAnimationFrame = fn => fn();
        guide.showModal = () => { guide.open = true; };
        data = { revision:"a", events:[{id:"a"}], frame:{mode:"play"}, map:{},
                 actions:[{op:"open",name:"开门"}], door_review:true };
        previewEnabled = true;
        async function check(door, followup) {
          const p = {revision:"a", preview_id:"p", door, followup, timing:{}, prediction:{op:"open"}};
          post = async path => ({ok:path === "/preview",json:async () => p});
          input("打开这扇门");
          await preview(say.value);
          const labels = $("details").children.map(e => e.textContent);
          if (door) {
            assert.ok(labels.includes("尚未执行。下一步还要核对相邻门的位置和状态。"));
            assert.equal(labels.at(-1), "核对相邻门");
            assert.ok(!labels.join("").includes("物品"));
          } else assert.equal(labels.at(-1), "核对物品");
        }
        check(true, true).then(() => check(true, false)).then(() => check(false, true));
            """
        )

    def test_meal_approval_stays_with_the_displayed_proposal(self):
        self.run_client(
            """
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
        )

    def test_numbered_food_buttons_only_propose_current_rows(self):
        self.run_client(
            """
        const box = $("mealPicks"), rows = [
          {index:1, letter:"d", name:"罐头", count:1, request:""},
          {index:2, letter:"e", name:"苹果", count:5, request:"吃第2项"},
          {index:3, letter:"f", name:"口粮", count:2, request:"吃第3项"},
        ];
        function display(id, n = 0, list = rows) {
          waiting = false;
          data = { revision:id, events:[{id}], map:{}, frame:{mode:"play"}, meal_rows:list,
                   meal_index:n, pending:n ? "confirm" : null, meal_pending:!!n, meal_summary:n ? "一份" : "" };
          renderChoices(data.frame);
          lockControls();
        }
        display("a");
        const [tin, apple, ration] = box.children;
        assert.equal(box.hidden, false);
        assert.deepEqual(tin.children.map(e => e.textContent), [1, "d · 罐头", "×1"]);
        assert.equal(tin.disabled, true);
        assert.equal(confirm.disabled, true);
        input("草稿");
        assert.equal(apple.disabled, true);
        click(apple);
        input("");
        say.compositionstart(); click(apple); say.compositionend();
        click(apple); click(apple);
        display("b", 2);
        assert.equal(confirm.disabled, false);
        assert.equal(box.children[1]["aria-pressed"], "true");
        assert.equal(box.children[1].disabled, true);
        assert.equal(box.children[0].disabled, true);
        ration.disabled = false; click(ration);
        click(box.children[2], 2);
        click(box.children[2]);
        display("c", 3);
        assert.equal(box.children[2]["aria-pressed"], "true");
        assert.equal(box.children[1].disabled, false);
        click(cancel);
        display("d", 0, []);
        assert.equal(box.children.length, 0);
        assert.equal(box.hidden, true);
        display("e", 1);
        assert.equal(confirm.disabled, true);
        display("f", 2, rows.slice(1));
        assert.equal(confirm.disabled, true);
        assert.ok(box.children.every(b => b.disabled));
        assert.deepEqual(calls.map(c => [c.revision, c.text]), [["a", "吃第2项"], ["b", "吃第3项"], ["c", "取消"]]);
            """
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
