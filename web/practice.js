"use strict";

// A separate dialog and API. Never send practice input to the game command box.
function openPractice(library = false) {
  const details = showDialog("练一句");
  const panel = el("section", undefined, "practice-panel");
  details.append(panel);
  let cards = [], samples = [], current = 0, busy = false;
  const status = el("p", undefined, "lab-status");
  status.setAttribute("role", "status");
  function page(title) {
    $("dtitle").textContent = title;
    status.textContent = "";
    panel.replaceChildren();
    guide.scrollTop = 0;
  }
  async function request(path, body, done) {
    if (busy) return;
    busy = true;
    const controls = [...panel.querySelectorAll("input, button:not(:disabled)")];
    controls.forEach((b) => (b.disabled = true));
    status.textContent = path === "/practice/try" ? "正在本机识别…" : "正在处理…";
    try {
      const res = await post(path, body);
      const answer = await res.json();
      if (!res.ok) throw new Error(answer.error || "请刷新页面后重试。");
      if (panel.isConnected && guide.open) {
        status.textContent = "";
        done(answer);
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      controls.forEach((b) => (b.disabled = false));
      busy = false;
    }
  }
  function line(title, hint, value = "") {
    const label = el("label", title);
    const input = el("input");
    input.setAttribute("aria-label", title);
    Object.assign(input, { type: "text", placeholder: hint, value, maxLength: 160, autocomplete: "off" });
    label.append(input);
    panel.append(label);
    return input;
  }
  const seen = (card) => samples.some((s) => s.practice === card.id);
  function advance() {
    for (let i = 1; i <= cards.length; i++) {
      const next = (current + i) % cards.length;
      if (!seen(cards[next])) {
        current = next;
        return promptCard();
      }
    }
    current = (current + 1) % cards.length;
    promptCard();
  }
  function scene() {
    page("练一句");
    const card = cards[current];
    const row = el("div", undefined, "practice-row");
    row.append(el("span", "情境 " + String(current + 1).padStart(2, "0") + " / " + cards.length));
    button(row, "本地样本 " + samples.length, showSamples);
    const meter = el("div", undefined, "progress-track");
    for (const c of cards) meter.append(el("span", undefined, c === card ? "active" : seen(c) ? "done" : ""));
    panel.append(row, meter, el("p", card.scene, "scene"));
  }
  function promptCard(value = "") {
    scene();
    const input = line("你会怎么说？", "按平时的习惯写一句中文", value);
    const row = el("div", undefined, "practice-row");
    panel.append(el("small", "只测试识别，不操作游戏。确认保存前不会写入记录。"), row, status);
    button(row, "换个情境", advance);
    const submit = button(row, "看识别结果", () => {
      if (!input.value.trim()) {
        status.textContent = "请先写一句中文。";
        return input.focus();
      }
      request("/practice/try", { text: input.value.trim(), card: cards[current].id }, result);
    }, "primary");
    input.onkeydown = (e) => {
      if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
        e.preventDefault();
        submit.click();
      }
    };
    input.focus();
  }
  function result(draft) {
    scene();
    panel.append(el("p", draft.text, "utterance"));
    const actual = describe(draft.prediction);
    const expected = describe(draft.expected);
    const summary = el("div", undefined, "practice-result");
    summary.append(el("span", "识别结果"), el("b", actual, actual === expected ? "ok" : "mismatch"),
      el("span", "情境目标"), el("b", expected));
    panel.append(summary, el("small", sourceName(draft.source, draft.model) +
      " · 本地识别 " + ms(draft.timing.total_ms) + " ms · 未执行"));
    const rewrite = line("另一种说法（选填）", "同一个动作，换句话说");
    panel.append(el("small", "如果你的本意是「" + expected +
      "」，可将原话、改写和目标保存在本机。不会自动训练或上传。"));
    const row = el("div", undefined, "practice-row");
    panel.append(row, status);
    button(row, "修改原句", () => promptCard(draft.text));
    button(row, "跳过", advance);
    button(row, "按目标保存", () => {
      request("/practice/save", { id: draft.id, rewrite: rewrite.value.trim() }, (saved) => {
        const sample = { ...draft, ...saved };
        samples.unshift(sample);
        scene();
        panel.append(el("h3", "已保存到本机"), el("p", sample.text, "utterance"));
        if (sample.rewrite) panel.append(el("p", sample.rewrite, "utterance"));
        panel.append(el("p", "目标动作 · " + describe(sample.label)),
          el("small", "已完成 " + cards.filter(seen).length + " / " + cards.length + " 个情境。可以随时在「本地样本」撤销。"));
        const actions = el("div", undefined, "practice-row");
        panel.append(actions, status);
        button(actions, "撤销这条", () => forget(sample, () => promptCard(sample.text)));
        button(actions, "回到游戏", () => guide.close());
        button(actions, "下一题", advance, "primary").focus();
      });
    }, "primary");
    rewrite.focus();
  }
  function forget(sample, done) {
    request("/forget", { id: sample.id }, () => {
      samples = samples.filter((s) => s.id !== sample.id);
      const event = data.events.find((e) => e.id === sample.id);
      if (event) {
        event.label = event.rewrite = null;
        renderLogs();
      }
      done();
    });
  }
  function showSamples() {
    page("本地样本");
    const row = el("div", undefined, "practice-row");
    panel.append(row);
    button(row, "去练一句", () => promptCard());
    button(row, "下载 JSONL", (e) => downloadLabels(e.currentTarget, status), "primary").disabled = !samples.length;
    const pairs = samples.filter((s) => s.rewrite).length;
    panel.append(el("p", "已标注 " + samples.length + " 条 · 含改写 " + pairs + " 条"),
      el("small", "仅限当前角色目录。导出含原话，分享前请检查。撤销标注不会删除正常游戏的操作日志。"), status);
    for (const s of samples) {
      const part = el("article");
      const heading = el("div", undefined, "practice-row");
      heading.append(el("small", (s.practice ? "情境练习" : "游戏记录") + " · " + describe(s.label)));
      const undo = button(heading, "撤销标注", () => {
        if (undo.textContent === "确定撤销") forget(s, showSamples);
        else {
          undo.textContent = "确定撤销";
          button(heading, "取消", showSamples);
        }
      });
      part.append(heading, el("p", s.text));
      if (s.rewrite) part.append(el("p", "改写 · " + s.rewrite));
      if (describe(s.prediction) !== describe(s.label)) part.append(el("small", "原识别 · " + describe(s.prediction)));
      panel.append(part);
    }
  }
  panel.append(status);
  request("/practice", {}, (saved) => {
    ({ cards, samples } = saved);
    current = Math.max(0, cards.findIndex((c) => !seen(c)));
    if (library) showSamples();
    else promptCard();
  });
}
