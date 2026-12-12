"use strict";
const $ = (id) => document.getElementById(id);
const glyphs = {
  book: "M12 6Q7 3 2 5V19Q8 17 12 20Q16 17 22 19V5Q17 3 12 6V20",
  save: "M4 3H16L21 8V21H3V3H4 M8 3V9H16V3 M7 21V14H17V21",
  shield: "M12 2L21 6V12Q20 18 12 22Q4 18 3 12V6Z",
  keys: "M2 5H22V19H2Z M6 9h.2M10 9h.2M14 9h.2M18 9h.2M6 12h.2M10 12h.2M14 12h.2M18 12h.2M8 15h8",
  coin: "M12 2a10 10 0 1 0 .01 0M12 7l4 5-4 5-4-5Z",
  bag: "M5 10Q5 5 12 5Q19 5 19 10V21H5Z M9 5V2H15V5 M5 14H19M9 14V16",
  scroll:
    "M5 3H18Q21 3 21 6V8H17M17 6V18Q17 21 14 21H4Q1 21 1 18V16H13V18Q13 21 16 20M5 16V6Q5 3 8 3 M8 8H14 M8 12H14",
  person: "M12 3a4.5 4.5 0 1 1-.01 0 M4 21Q4 15 12 15Q20 15 20 21Z",
  expand: "M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
  enter: "M20 5V15H4M10 9L4 15L10 21",
};
for (const i of document.querySelectorAll("[data-icon]")) {
  i.innerHTML =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
    glyphs[i.dataset.icon] +
    '"/></svg>';
}
const say = $("say"),
  canvas = $("map"),
  guide = $("guide");
const directions = ["左上", "上", "右上", "左", "等待", "右", "左下", "下", "右下"];
const arrows = ["↖", "↑", "↗", "←", "·", "→", "↙", "↓", "↘"];
const labels = {
  weapon: "武器",
  armor: "护具",
  food: "食物",
  tool: "工具",
  scroll: "卷轴",
  book: "法术书",
  potion: "药水",
  wand: "魔杖",
  amulet: "护身符",
  ring: "戒指",
  gem: "宝石",
  coin: "钱币",
  other: "其他",
};
let data = null,
  token = "",
  waiting = false,
  raw = false,
  full = false,
  historyList = [],
  index = 0,
  draft = "",
  toastId;
function el(tag, value, cls = "") {
  const e = document.createElement(tag);
  if (value !== undefined) e.textContent = value;
  if (cls) e.className = cls;
  return e;
}
function button(parent, label, action, cls = "") {
  const b = el("button", label, cls);
  b.type = "button";
  b.onclick = action;
  parent.append(b);
  return b;
}
for (let i = 0; i < 9; i++) {
  const dir = directions[i],
    title = i === 4 ? "等一回合" : "往" + dir + "走";
  const b = button($("pad"), arrows[i], () => send(title));
  b.title = title;
  b.setAttribute("aria-label", title);
}
function notify(message) {
  clearTimeout(toastId);
  $("alert").textContent = message;
  $("alert").hidden = false;
  toastId = setTimeout(() => ($("alert").hidden = true), 4100);
}
function tab(log) {
  $("items").hidden = log;
  $("logs").hidden = !log;
  $("bagTab").classList.toggle("on", !log);
  $("logTab").classList.toggle("on", log);
}
$("bagTab").onclick = () => tab(false);
$("logTab").onclick = () => tab(true);
function showDialog(title) {
  $("dtitle").textContent = title;
  $("details").replaceChildren();
  guide.showModal();
  return $("details");
}
function instruction() {
  const box = showDialog("用中文行动");
  box.append(el("p", "点击例句放入输入框。按回车发送，↑ ↓ 翻阅本次输入。地图上 @ 是你，薄荷色标记是宠物。"));
  const groups = [
    ["观察", ["包里有啥？", "看看装备", "看看脚下", "观察周围", "查看状态", "搜索三次", "已鉴定物品"]],
    ["走动", ["往右走两步", "左上", "等一回合", "开右边的门", "关门", "上楼", "下楼"]],
    ["物品", ["脱盔甲", "穿上盾牌", "捡起来", "放下匕首", "吃口粮", "阅读卷轴", "使用钥匙", "打开箱子"]],
    ["其他", ["交谈", "坐下", "祈祷", "刻字", "存档退出"]],
  ];
  for (const [name, options] of groups) {
    box.append(el("h3", name));
    for (const cmd of options)
      button(box, cmd, () => {
        guide.close();
        say.value = cmd;
        say.focus();
      });
  }
  box.append(
    el("h3", "当游戏提问时"),
    el(
      "p",
      "按提示选择方向、物品或确认。模型只为陌生说法提出建议。原版按键模式直接向游戏送键，按 Esc 可取消原版提示，点击「返回中文」退出该模式。",
    ),
  );
  box.append(el("p", "日志保存在本机 .local/中文游玩/记录/。关掉网页不会存档。退出前请点击「存档」并确认。"));
}
$("helpButton").onclick = instruction;
$("dismiss").onclick = () => guide.close();
guide.onclose = () => {
  if (!raw) say.focus();
};
function showItem(item) {
  const box = showDialog(item.name);
  box.append(el("p", item.letter + " · " + item.raw));
  let ops =
    {
      armor: [item.equipped ? "脱下" : "穿上"],
      weapon: ["手持", "投掷"],
      food: ["吃"],
      potion: ["喝"],
      tool: ["使用"],
      wand: ["挥动"],
      scroll: ["阅读"],
      book: ["阅读"],
      ring: [item.equipped ? "摘下" : "戴上"],
      amulet: [item.equipped ? "摘下" : "戴上"],
    }[item.category] || [];
  if (!item.equipped) ops.push("放下");
  if (data.frame.mode === "play") {
    for (const op of ops)
      button(box, op, () => {
        guide.close();
        send(op + " " + item.letter);
      });
  } else if (data.frame.mode === "item") {
    button(box, "选择 " + item.letter, () => {
      guide.close();
      send(item.letter);
    });
  }
}
$("stats").onclick = () => {
  const box = showDialog("角色属性"),
    f = data.map || data.frame;
  box.append(
    el("p", f.stats.attributes),
    el("p", "St 力量  ·  Dx 敏捷  ·  Co 体质  ·  In 智力  ·  Wi 感知  ·  Ch 魅力"),
    el("p", "防御等级 AC 越低，防护越强。"),
  );
};
function draw() {
  if (!data?.map) return;
  const f = data.map;
  const scale = window.devicePixelRatio || 1,
    w = canvas.clientWidth,
    h = canvas.clientHeight;
  if (!w || !h) return;
  canvas.width = w * scale;
  canvas.height = h * scale;
  const g = canvas.getContext("2d");
  g.scale(scale, scale);
  const [px, py] = f.cursor,
    rows = f.screen.split("\n");
  const cells = [];
  for (let y = 1; y <= 21; y++)
    for (let x = 0; x < (rows[y] || "").length; x++) {
      if (rows[y][x] !== " ") cells.push([x, y, rows[y][x]]);
    }
  const xs = cells.map((c) => c[0]),
    ys = cells.map((c) => c[1]);
  const minx = full ? 0 : Math.min(...xs),
    maxx = full ? 79 : Math.max(...xs);
  const miny = full ? 1 : Math.min(...ys),
    maxy = full ? 21 : Math.max(...ys);
  const size = full
    ? Math.min((w - 16) / 80, (h - 36) / 22)
    : Math.max(19, Math.min(43, (w - 20) / (maxx - minx + 3), (h - 45) / (maxy - miny + 3)));
  const cx = (maxx + minx) * 0.5,
    cy = (maxy + miny) * 0.5;
  const sx =
    w * 0.5 - size * (full ? cx : Math.max(px - (w / size / 2 - 2), Math.min(px + (w / size / 2 - 2), cx)));
  const sy =
    (h - 22) * 0.5 -
    size *
      (full ? cy : Math.max(py - ((h - 32) / size / 2 - 2), Math.min(py + ((h - 32) / size / 2 - 2), cy)));
  const light = g.createRadialGradient(
    sx + size * px,
    sy + size * py,
    0,
    sx + size * px,
    sy + size * py,
    Math.max(w, h) * 0.67,
  );
  light.addColorStop(0, "#213239");
  light.addColorStop(1, "#0c141a");
  g.fillStyle = light;
  g.fillRect(0, 0, w, h);
  const stride = full ? 32 : size;
  g.fillStyle = "#4d676959";
  for (let x = (sx - stride / 2) % stride; x < w; x += stride)
    for (let y = (sy - stride / 2) % stride; y < h - 33; y += stride) g.fillRect(x, y, 1.5, 1.5);
  const pets = new Set(f.pets.map((v) => v.join(",")));
  function inspect(ev) {
    const col = Math.round((ev.offsetX - sx) / size),
      row = Math.round((ev.offsetY - sy) / size);
    const c = rows[row]?.[col];
    let label = col === px && row === py ? "你" : pets.has(col + "," + row) ? "宠物" : data.legend?.[c];
    if (!c || c === " " || row < 1 || row > 21) label = "";
    canvas.title = label ? c + "  " + label + " · " + col + ", " + row : "";
    if (ev.type === "click" && label) notify(canvas.title);
  }
  canvas.onmousemove = inspect;
  canvas.onclick = inspect;
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.save();
  g.beginPath();
  g.rect(0, 0, w, h - 31);
  g.clip();
  for (const [col, row, c] of cells) {
    const x = sx + col * size,
      y = sy + row * size;
    const hero = col === px && row === py,
      pet = pets.has(col + "," + row);
    const wall = c === "-" || c === "|";
    g.fillStyle = wall ? "#35474e" : "#23353b";
    g.fillRect(x - size / 2 + 0.5, y - size / 2 + 0.5, size - 1, size - 1);
    if (hero || pet) {
      g.fillStyle = hero ? "#e9bb6a" : "#284d50";
      g.shadowColor = hero ? "#dcab5a66" : "transparent";
      g.shadowBlur = size * 0.6;
      g.beginPath();
      g.roundRect(x - size * 0.46, y - size * 0.46, size * 0.92, size * 0.92, size * 0.15);
      g.fill();
      g.shadowBlur = 0;
      if (pet) {
        g.strokeStyle = "#6ccabe";
        g.lineWidth = 1;
        g.stroke();
      }
    }
    const ink = hero
      ? "#1e2628"
      : pet
        ? "#8be0d3"
        : wall
          ? "#9fb0b3"
          : c === "."
            ? "#627f86"
            : c === "#"
              ? "#9cb4b5"
              : /[A-Za-z]/.test(c)
                ? "#f08c79"
                : c === "^"
                  ? "#ff9c7b"
                  : "#ffcf7c";
    g.fillStyle = ink;
    if (c === ".") {
      g.beginPath();
      g.arc(x, y, Math.max(0.9, size * 0.05), 0, Math.PI * 2);
      g.fill();
    } else if (wall) {
      const half = size * 0.36;
      g.fillRect(
        x - (c === "-" ? half : 1),
        y - (c === "|" ? half : 1),
        c === "-" ? 2 * half : 2,
        c === "|" ? 2 * half : 2,
      );
    } else {
      g.font = "600 " + size * 0.69 + "px Menlo,monospace";
      g.fillText(c, x, y + size * 0.03);
    }
  }
  g.restore();
  $("position").textContent = "X " + px + "   Y " + py;
}
new ResizeObserver(draw).observe(canvas);
$("zoom").onclick = () => {
  full = !full;
  $("zoom").querySelector("span").textContent = full ? "跟随" : "全图";
  draw();
};
function renderChoices(f) {
  const box = $("replies");
  box.replaceChildren();
  const option = (s, cls) => button(box, s, () => send(s), cls);
  if (raw || f.mode === "ended") return;
  if (data.pending === "confirm" || f.mode === "yesno") {
    option("确定", "primary");
    option("取消");
  } else if (data.pending === "choose") {
    for (const i of data.choices) button(box, i.letter + " · " + i.name, () => send(i.letter));
    option("取消");
  } else if (f.mode === "more") {
    option("继续", "primary");
    option("取消");
  } else if (f.mode === "direction") {
    for (const dir of directions) option(dir === "等待" ? "自己" : dir);
    option("取消");
  } else if (f.mode === "item") {
    const letters = f.prompt.match(/\[([^ \]]+)/)?.[1] || "";
    const expanded = letters.replace(/([a-zA-Z])-([a-zA-Z])/g, (_, a, b) => {
      let s = "";
      for (let n = a.charCodeAt(0); n <= b.charCodeAt(0); n++) s += String.fromCharCode(n);
      return s;
    });
    for (const i of data.items)
      if (expanded.includes(i.letter)) button(box, i.letter + " · " + i.name, () => send(i.letter));
    option("取消");
  } else if (f.mode === "menu") {
    option("继续", "primary");
    option("确定");
    option("取消");
  } else if (f.mode === "prompt") {
    option("取消");
    button(box, "用原版按键", toggleRaw);
  }
}
function render() {
  const { frame: f, items, events, map } = data;
  const ev = events.at(-1),
    s = f.stats?.hp !== undefined ? f.stats : map?.stats || {};
  const dead = f.mode === "ended";
  $("model").textContent =
    data.model.replace("-MLX-4bit", "") + " · " + (data.availability === "就绪" ? "本地" : data.availability);
  $("model").classList.toggle("off", data.availability !== "就绪");
  $("hero").textContent = s.hero?.split(" the ")[0] || "Hero";
  $("xp").textContent = "Lv. " + (s.xl ?? "—");
  $("level").textContent = s.depth?.replace(/Dlvl:(\d+)/, "地城  /  第 $1 层") || "地城";
  $("turn").textContent = "回合 " + (s.turn ?? "—");
  for (const key of ["hp", "pw"]) {
    $(key).textContent = (s[key] ?? "—") + " / " + (s["max" + key] ?? "—");
    $(key === "hp" ? "health" : "power").style.width =
      (100 * Math.max(0, s[key] || 0)) / (s["max" + key] || 1) + "%";
  }
  $("ac").textContent = s.ac ?? "—";
  $("gold").textContent = s.gold ?? "—";
  $("condition").textContent = s.effects || "";
  $("total").textContent = items.length;
  $("items").replaceChildren();
  for (const item of items) {
    const b = button($("items"), "", () => showItem(item), "item");
    b.title = item.raw;
    const span = el("span", item.name + (item.count > 1 ? " ×" + item.count : ""));
    span.append(el("small", labels[item.category] || "其他"));
    b.append(el("kbd", item.letter), span, el("em", item.slot));
  }
  if (!items.length) $("items").append(el("p", "没有显示的物品。", "log"));
  $("logs").replaceChildren();
  for (const event of events.slice().reverse()) {
    const line = el("div", undefined, "log");
    line.append(
      el("strong", event.text || "继续"),
      el("small", " · T" + (event.turn ?? "—") + " · " + event.source),
    );
    if (event.reply) line.append(el("p", event.reply));
    if (event.message) line.append(el("small", event.message));
    $("logs").append(line);
  }
  $("logs").append(el("div", "已记录在本机 " + data.log, "log"));
  if (ev.op === "inventory" || ev.op === "gear") tab(false);
  if (ev.op === "history") tab(true);
  $("badge").textContent = raw ? "键盘" : data.pending ? "请确认" : f.mode === "play" ? "回显" : "提示";
  $("response").textContent = raw
    ? "原版按键已开启，键盘将直接操作游戏。"
    : ev.reply || ev.message || data.hint;
  $("original").textContent = ev.message && ev.message !== $("response").textContent ? ev.message : "";
  $("console").hidden =
    !raw &&
    (["play", "ended"].includes(f.mode) ||
      (["yesno", "direction", "item", "more"].includes(f.mode) && map && f.y === 0));
  // A real terminal can use 116 columns. Remove only leading blank margin on right-aligned menus.
  if (!$("console").hidden) {
    let lines = f.screen.split("\n");
    if (!raw && f.mode === "menu") {
      const last = lines.findIndex((s) => /\((?:end|\d+ of \d+)\)\s*$/.test(s));
      if (last >= 0) lines = lines.slice(0, last + 1);
      const indent = lines.at(-1).search(/\S/);
      if (indent > 0) lines = lines.map((l) => l.slice(indent));
    }
    $("tty").textContent = lines.join("\n");
    $("tty").style.fontSize =
      Math.max(
        10,
        Math.min(16, ($("console").clientWidth - 30) / (0.61 * Math.max(1, ...lines.map((s) => s.length)))),
      ) + "px";
  }
  $("ended").hidden = !dead;
  $("endTitle").textContent = data.saved ? "进度已保存" : "本局结束";
  $("endNote").textContent = data.saved
    ? "下次可以从这里继续。"
    : f.screen
        .split("\n")
        .filter((l) => l.trim() && !l.includes("Pane is dead"))
        .slice(-3)
        .join(" ");
  $("resume").textContent = data.saved ? "继续冒险" : "再来一局";
  $("rawButton").setAttribute("aria-pressed", String(raw));
  $("rawButton").lastChild.textContent = raw ? "返回中文" : "原版按键";
  say.placeholder = raw
    ? "按键直达原版游戏"
    : data.pending
      ? "选择上方选项，或输入「取消」"
      : f.mode === "play"
        ? "想做什么？试试「往右走两步」"
        : data.hint;
  renderChoices(f);
  lockControls();
  draw();
}
function lockControls() {
  const dead = data?.frame.mode === "ended";
  for (const b of document.querySelectorAll("[data-say],#send,#pad button,#replies button"))
    b.disabled = waiting || raw || dead;
  $("resume").disabled = waiting;
  $("rawButton").disabled = waiting || dead;
  say.disabled = raw || dead;
  say.readOnly = waiting;
  $("send").firstChild.nodeValue = waiting ? "处理中 " : "执行 ";
}
async function load() {
  const r = await fetch("/state");
  if (!r.ok) throw new Error("连接失败");
  data = await r.json();
  token = data.token;
  render();
  if (data.availability === "加载中") setTimeout(pollModel, 1800);
}
async function pollModel() {
  if (waiting) {
    setTimeout(pollModel, 1800);
    return;
  }
  try {
    const current = await (await fetch("/state")).json();
    if (current.availability === "加载中") {
      setTimeout(pollModel, 1800);
      return;
    }
    data.availability = current.availability;
    $("model").textContent =
      data.model.replace("-MLX-4bit", "") +
      " · " +
      (data.availability === "就绪" ? "本地" : data.availability);
    $("model").classList.toggle("off", data.availability !== "就绪");
  } catch {
    notify("无法连接本地游戏。请重新打开启动器。");
  }
}
const keyQueue = [];
async function send(text, kind = "say") {
  if (!data || waiting) return;
  if (kind === "say" && text) {
    historyList.push(text);
    index = historyList.length;
    draft = "";
    say.value = "";
  }
  waiting = true;
  lockControls();
  try {
    const r = await fetch("/act", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Game-Token": token },
      body: JSON.stringify({ revision: data.revision, text, kind }),
    });
    if (!r.ok && r.status !== 409) throw new Error("本地服务未正常响应。请刷新并核对游戏状态。");
    data = await r.json();
    if (data.frame.mode === "ended") raw = false;
    render();
    if (r.status === 409) {
      keyQueue.length = 0;
      notify("另一个页面已操作过，已更新画面。刚才的指令没有重复执行。");
    }
  } catch (e) {
    keyQueue.length = 0;
    notify(e.message + " 未自动重试。");
  } finally {
    waiting = false;
    lockControls();
    if (!raw) keyQueue.length = 0;
    if (raw && keyQueue.length) void send(keyQueue.shift(), "key");
    if (!raw && !say.disabled) say.focus({ preventScroll: true });
  }
}
function toggleRaw() {
  if (waiting || !data || data.frame.mode === "ended") return;
  raw = !raw;
  render();
  if (raw) $("tty").focus();
  else send("返回中文", "sync");
}
$("rawButton").onclick = toggleRaw;
$("resume").onclick = () => send("继续游戏", "resume");
for (const b of document.querySelectorAll("[data-say]")) b.onclick = () => send(b.dataset.say);
$("commands").onsubmit = (e) => {
  e.preventDefault();
  if (!raw) send(say.value.trim());
};
say.onkeydown = (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    e.preventDefault();
    if (index === historyList.length) draft = say.value;
    index = Math.max(0, Math.min(historyList.length, index + (e.key === "ArrowUp" ? -1 : 1)));
    say.value = historyList[index] ?? draft;
  } else if (e.key === "Escape") {
    e.preventDefault();
    if (say.value) say.value = "";
    else send("取消");
  }
};
document.addEventListener("keydown", (e) => {
  if (guide.open || e.isComposing || e.metaKey || e.altKey) return;
  if (raw) {
    const keys = {
      ArrowUp: "k",
      ArrowDown: "j",
      ArrowLeft: "h",
      ArrowRight: "l",
      Enter: "Enter",
      Escape: "Escape",
      " ": "Space",
      Backspace: "Backspace",
    };
    const key = e.ctrlKey
      ? { d: "Ctrl-D", x: "Ctrl-X", p: "Ctrl-P", r: "Ctrl-R" }[e.key]
      : keys[e.key] || (/^[ -~]$/.test(e.key) ? e.key : null);
    if (key) {
      e.preventDefault();
      if (e.repeat) return;
      if (key === "Escape") keyQueue.length = 0;
      if (!waiting) void send(key, "key");
      else if (keyQueue.length < 16) keyQueue.push(key);
      else notify("请稍慢一点，游戏还在响应。");
    }
  }
});
load().catch(() => notify("无法连接本地游戏。请重新打开启动器。"));
