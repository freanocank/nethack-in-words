"use strict";
const $ = (id) => document.getElementById(id);
const glyphs = {
  flask: "M9 3H15 M10 3V9L4 19Q3 21 6 21H18Q21 21 20 19L14 9V3 M7 14H17",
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
  previewEnabled = false,
  typedInput = false,
  composing = false,
  full = false,
  historyList = [],
  index = 0,
  draft = { text: "", typed: false },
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
  if (log) renderLogs();
}
$("bagTab").onclick = () => tab(false);
$("logTab").onclick = () => tab(true);
function showDialog(title) {
  $("dtitle").textContent = title;
  $("details").replaceChildren();
  guide.showModal();
  return $("details");
}
function mapIdle() {
  return (
    !!data?.map &&
    data.frame.mode === "play" &&
    !raw &&
    !waiting &&
    !composing &&
    !say.value &&
    !hasDraftInHistory()
  );
}
function hasDraftInHistory() {
  return index < historyList.length && !!draft.text;
}
function mapReady() {
  return mapIdle() && !data.pending;
}
function walkPending() {
  return data?.route_walk === true && data.pending === "route_walk";
}
function petWaitPending() {
  return data?.pending === "pet_wait";
}
function stepPending() {
  return data?.route_steps === true && data.pending === "route_step";
}
function choosingGold() {
  return data?.gold_choice === true && data.pending === "gold_choice";
}
function pickupPending() {
  return data?.ground_pickups === true && data.pending === "ground_pickup";
}
function mealPending() {
  return data?.meal_pending === true && data.pending === "confirm";
}
function settingPending() {
  return data?.pending === "confirm" && !!data.setting_summary;
}
function gearPending() {
  return data?.pending === "confirm" && !!data.gear_summary;
}
function doorPending() {
  return data?.pending === "door";
}
function selectableMeal(row, index) {
  return Number.isSafeInteger(index) && index > 0 && row?.index === index && row.request === "吃第" + index + "项";
}
const pickupEdits = [
  ["groundLess", "少拿一个", (count) => count > 1 && count <= 20],
  ["groundMore", "多拿一个", (count, total) => count < Math.min(total, 20)],
  ["groundAll", "全拿", (count, total) => count < total],
];
const walkEdits = [
  ["walkLess", "少走一步", (n) => n > 1],
  ["walkMore", "多走一步", (n, total, cap) => n < Math.min(total, cap)],
  ["walkAll", "走完剩下的路线", (n, total, cap) => n < total && total <= cap],
];
function canEditWalk(allowed) {
  if (!walkPending() || !data.walk_edits || !canApprove() || raw) return false;
  const total = reviewEvent().path.points.length;
  const cap = data.walk_ceiling ?? 20;
  return total > 1 && cap > 1 && (!allowed || allowed(data.walk_length, total, cap));
}
function canEditPickup(allowed) {
  if (!pickupPending() || data.ground_followups !== true || !data.ground_summary) return false;
  const { ground_count: count, ground_total: total } = data;
  return (
    Number.isSafeInteger(count) &&
    Number.isSafeInteger(total) &&
    total > 1 &&
    count >= 1 &&
    count <= total &&
    (!allowed || allowed(count, total))
  );
}
function reviewPending() {
  return walkPending() || petWaitPending() || pickupPending() || stepPending() || mealPending() || doorPending() || gearPending() || settingPending();
}
// Choosing a meal or checking a clause can lead to a new proposal. Keep the
// same input guards, but never expose the fixed approval button in those states.
function guardedReply() {
  return reviewPending() || choosingGold() || data?.meal_pending === true;
}
function reviewEvent() {
  const current = data?.events.at(-1);
  return data?.revision && current?.id === data.revision ? current : undefined;
}
function isApproval(text) {
  return text === "确定" || text === "确认" || text === "确认拾取";
}
function currentSummary(summary) {
  return (
    data.frame.mode === "play" && !!data.map &&
    typeof summary === "string" && !!summary.trim() && !!reviewEvent()
  );
}
function canApprove() {
  if (petWaitPending()) return data.watch_pending && currentSummary(data.pet_wait_summary);
  if (walkPending()) {
    const n = data.walk_length;
    return currentSummary(data.walk_summary) && Number.isInteger(n) && n >= 1 && n <= 20 && n <= reviewEvent()?.path?.points?.length;
  }
  if (settingPending()) return currentSummary(data.setting_summary);
  if (gearPending()) return currentSummary(data.gear_summary);
  if (doorPending()) return data.door_review === true && currentSummary(data.door_summary);
  if (data?.meal_pending) {
    if (data.meal_index || data.meal_rows?.length) {
      const index = data.meal_index;
      if (!selectableMeal(data.meal_rows?.[index - 1], index)) return false;
    }
    return mealPending() && currentSummary(data.meal_summary);
  }
  return pickupPending() ? !!data.ground_summary : !!stepDirection();
}
function reviewSummary(step) {
  if (hasDraftInHistory()) return "按 ↓ 取回草稿";
  if (say.value || composing) return "回车发送，Esc 清空";
  if (petWaitPending()) return canApprove() ? data.pet_wait_summary : "无法核对等待，请取消";
  if (walkPending()) return canApprove() ? data.walk_summary : "路线已变化，请取消";
  if (settingPending()) return canApprove() ? data.setting_summary : "请重新核对自动拾取";
  if (gearPending()) return canApprove() ? data.gear_summary : "请取消后重新核对装备";
  if (doorPending()) return canApprove() ? data.door_summary : "无法核对门，请取消";
  if (mealPending()) return canApprove() ? data.meal_summary : "无法核对食物，请取消";
  if (pickupPending() && data.pack_projection) return data.pack_projection;
  if (pickupPending()) return "只捡" + data.ground_summary;
  return step ? "只向" + step + "走一步" : "路线已变化，请取消";
}
function stepDirection() {
  if (data?.route_steps !== true || !data.step_direction || !data.map || raw || data.frame.mode !== "play")
    return "";
  if (data.pending && !stepPending()) return "";
  const next = data.events.at(-1)?.path?.points?.[0];
  if (!next) return "";
  const [x, y] = data.map.cursor;
  const dx = next[0] - x,
    dy = next[1] - y;
  if (Math.max(Math.abs(dx), Math.abs(dy)) !== 1) return "";
  return directions[(dy + 1) * 3 + dx + 1] === data.step_direction ? data.step_direction : "";
}
function canGlance() {
  return data?.glances === true && mapReady();
}
function doorAction() {
  if (data?.door_review !== true || !data.map || raw || data.pending || data.frame.mode !== "play" || !reviewEvent())
    return "";
  return ["打开这扇门", "关上这扇门"].includes(data.door_action) ? data.door_action : "";
}
function routeContext() {
  if (data?.routes !== true || !data.map || raw || data.pending || data.frame.mode !== "play") return null;
  // A route to an adjacent closed door would stop where the player already is.
  if (doorAction()) return null;
  const event = data.events.at(-1);
  if (event?.glance && [".", "#", "$", "%", "!", "+", "{", "<", ">"].includes(event.glance.glyph))
    return event;
  const found = event?.locate;
  return found?.cells?.length === 1 && found.target !== "last" && Object.hasOwn(pathTargets, found.target)
    ? event
    : null;
}
function instruction() {
  const box = showDialog("用中文行动");
  box.append(el("p", "点击例句放入输入框。按回车发送，↑ ↓ 翻阅本次输入。地图上 @ 是你，薄荷色标记是宠物。"));
  function example(cmd, onMap = false) {
    const b = button(box, cmd, () => {
      if (onMap && !mapReady()) return;
      guide.close();
      say.value = cmd;
      typedInput = false;
      lockControls();
      say.focus();
    });
    b.disabled = onMap && !mapReady();
  }
  if (data?.key_help) {
    box.append(
      el("h3", "查原版按键"),
      el("p", "可以直接问「开右边的门按什么键」。按键从左到右排列。「填入例句」只写入草稿，按回车才会发送。"),
    );
    example("开右边的门按什么键", true);
  }
  if (data?.routes === true) {
    box.append(
      el("h3", "预览路线"),
      el("p", "青色虚线是根据现有地图估计的路线，金框标出目标。加号和喷泉的路线只到旁边。预览不会移动角色。"),
    );
    for (const cmd of ["到下楼梯怎么走", "到刚才那格怎么走"]) example(cmd, true);
  }
  if (data?.meal_review) {
    box.append(
      el("h3", "从背包里吃一份"),
      el(
        "p",
        data.meal_list
          ? "说「我饿了」查看食物。点选一项或说「吃第一项」，确认前可改选。数量是背包库存，每次只吃一份。"
          : "说「我饿了」可查状态和背包食物。只有一组时可接着说「吃它」。确认前先核对背包字母。",
      ),
      el("small", "确认只针对背包，地上的食物会跳过。清单不保证食物安全。遇到原版追问请自行决定。"),
    );
    for (const cmd of ["看看能吃什么", "吃一份口粮"]) example(cmd, true);
  }
  if (data?.ground_pickups) {
    box.append(
      el("h3", "只捡指定物品"),
      el(
        "p",
        data.ground_followups
          ? "点「看脚下」，接着说「捡第一项」或指定物品名。默认选整组。可以点按钮改数量，也可以说「地上留一份」。核对后再点「确定」。"
          : "先看脚下，再说名称和数量。点物品也会先显示数量，核对后再确定。没有写数量时会选整组。",
      ),
      el("small", "同名多组或原版菜单无法核对时会停下。「捡起来」仍使用原版拾取流程。"),
    );
    if (data.ground_roles)
      box.append(el("p", "地上有三份口粮时，可以说「拿两份，地上留一份」。两边数量对得上才会更新提议。"));
    for (const cmd of ["看看脚下", "捡起一份口粮", "捡起麻袋"]) example(cmd, true);
  }
  if (data?.route_steps === true) {
    box.append(
      el("h3", "沿路线试走一格"),
      el(
        "p",
        "预览后点「走一步」先看方向。核对亮框后，点或输入「确定」才会尝试走这一格。移动可能遇险，每步都要重新确认。",
      ),
      el("small", "输入「取消」或其他指令会放弃这一步。想改做别的事，请取消后重新输入。"),
    );
    example("沿路线走一步", true);
    if (data.route_walk) {
      box.append(el("h3", "沿预览路线走一段"),
        el("p", "确认一次，最多走 20 格。每格先查看，遇到疑似生物、阻挡、状态变化或新消息就停。隐藏陷阱仍可能造成伤害。走到楼梯不会自动换层。"));
      if (data.walk_edits)
        box.append(el("p", "确认前可说「改成两步」「少走一步」，或用按钮调整。只改这段步数，目的地和停止条件不变。改完还要确定。"));
      if (data.spoken_walk)
        box.append(el("p", "也可以说「先走一格看看」或「先走一半吧」。减半按当前显示的步数计算，奇数无法平分，会取消这次提议。"));
      if (data.resume_walk)
        box.append(el("p", "走到一半被打断时，下一句可说「继续去刚才那儿」。重新核对路线和步数后再确认，不会自动拾取或换层。"));
      if (data.door_walk) {
        box.append(el("p", "走到门旁前会先核实 + 是关着的门。多处符合时点选一格查看，再说「走到这扇门旁」。靠近后开门需单独确认。"));
        example("走到门边，有怪就停", true);
        example("去左边那扇门旁", true);
        if (data.light_approach) example("先帮我往门边挪过去", true);
      }
      if (data.gold_walk) {
        box.append(el("p", "可以走到金币所在格，最后一步不自动拾取。方位以角色为准。同一方向有多堆时请细分到左上、右下等方向。"));
        if (data.gold_choice) box.append(el("p", "多堆符合时，点选坐标或说「右上那堆」「第二堆」。选好后还要确认路线。"));
        example("走到金币，有怪就停", true);
        example("走到左边那堆金币，有怪就停", true);
        if (data.spoken_targets) example(data.light_approach ? "挪到金币那儿就行，别捡" : "走到金币那里，别捡", true);
        if (data.collect_gold) {
          box.append(el("p", "也可以直接要求去捡金币。先确认路线，安全抵达后会查看脚下。核对数量再点「确认拾取」。"));
          example("去捡右边那堆金币", true);
          example("去捡两枚金币", true);
        }
      }
      if (data.stair_walk) {
        box.append(el("p", "地图上只有一处目标楼梯时，可以直接要求走过去。先看虚线，核对本次终点后再确认。"));
        example("走到下楼梯，最多三步，有怪就停", true);
        if (data.spoken_targets) {
          box.append(el("p", "走到楼梯格后会停下。要换层，请单独说「上楼梯」或「下楼梯」。"));
          example(data.light_approach ? "带我走到下楼梯那里，先不下楼" : "走到下楼梯", true);
        }
      }
      example("沿路线走三步，有怪就停", true);
      example("沿路线走到下楼梯，最多四步，有怪就停", true);
    }
  }
  if (data?.locates === true) {
    box.append(
      el("h3", "在地图上找位置"),
      el("p", "青色圆圈标出本层地图上已有的符号。定位不会移动角色或消耗回合。点「全图」查看画面外的位置。"),
    );
    for (const cmd of ["下楼梯在哪", "标出地上的金币", "宠物在哪", "地图上有药水吗"]) example(cmd, true);
  }
  if (data?.glances) {
    box.append(
      el("h3", "远看地图"),
      el("p", "点击自己以外有符号的格子，金框会标出查看的位置。请先处理游戏提示或输入框里的草稿。"),
    );
    if (data.door_review)
      box.append(el("p", "点相邻的门，原版核实后可选「打开这扇门」或「关上这扇门」。核对方向后再确定。"));
    for (const cmd of ["看看宠物", "右上角是什么", "地图上的加号是门还是书", "地上的 $ 是什么"])
      example(cmd, true);
  }
  if (data?.pack_goals) {
    box.append(
      el("h3", "从脚下补足背包"),
      el("p", "背包已有一份，补到两份就只捡一份。确认前可以说「背包里补到三份」。"),
    );
    example("从脚下把背包里的口粮补到两份", true);
  }
  if (data?.direct_goals) {
    box.append(
      el("h3", "补到指定总数"),
      el("p", "袋里已有一份时，补到三份只需再存两份。核对两边的数量后再确认。往背包补时，请说清从麻袋取。"),
    );
    for (const cmd of ["麻袋里补到三份口粮", "从麻袋里把背包的口粮补到两份", "脚下的口粮凑够两份"])
      example(cmd, true);
  }
  if (data?.revisions) {
    box.append(
      el("h3", "确认前，随时改数量"),
      el("small", "把一份口粮放进麻袋 → 多存一份 → 多留一份 → 取消"),
      el("small", "身上留一份口粮，剩下的放进麻袋 → 改成只存一份 → 确定"),
      el("p", "每次都以刚显示的数量为准。「多留一份」会少移一份。「多存一份」会少留一份。只说「多一点」会取消旧提议。"),
    );
  }
  if (data?.reserves) {
    box.append(
      el("h3", "只说想留下多少"),
      el("small", "身上留一份口粮 → 放进麻袋 → 改成留两份 → 确定"),
      el("small", "麻袋里留一份口粮，其余的取出来 → 取消"),
      el("small", "口粮留一份，其余的放到地上 → 取消"),
      el("p", "先核对来源、保留量和要移动的数量。保留和移动都限 1 到 20 件。等待确认时，直接输入数字会修改当前显示的保留量。"),
    );
  }
  if (data?.portions) {
    box.append(
      el("h3", "只存取一部分"),
      el("small", "把一份口粮放进麻袋 → 改成两份 → 确定"),
      el("small", "从麻袋里拿出一份口粮 → 取消"),
      el("p", "每次只选一组物品，数量为 1 到 20。等确认时也可以直接输入新数量。取出前会打开原版菜单核对库存，取消就会退出。"),
    );
  }
  if (data?.dialogue) {
    box.append(
      el("h3", "接着上一句说"),
      el("p", "每次发一句。输入框上方会显示「它」指什么，或哪一步还在等你确认。点「填入」旁的例句可以先改再发。"),
      el("small", "查看口粮的详情 → 把它放进麻袋 → 取消"),
      el("small", "放下一份口粮 → 改成两份 → 确定"),
      el("p", "指代或改口后，只有「确定」或「确认」才能继续。若没能识别你的改口，原提议会自动取消。"),
    );
  }
  if (data?.reply_model) {
    box.append(
      el("h3", "用自己的说法改口"),
      el("small", "放下一份口粮 → 总共放两份吧 → 取消"),
      el("small", "查看口粮的详情 → 把它们都收进麻袋里头吧 → 取消"),
      el("p", "本地模型只在常用说法没有匹配时补充建议。请核对物品名和数量，尤其注意「整组」。"),
    );
  }
  const groups = [
    ["观察", ["包里有啥？", "看看装备", "看看脚下", "观察周围", "查看状态", "搜索三次", "已鉴定物品"]],
    ["走动", ["往右走两步", "左上", "等一回合", "开右边的门", "关门", "上楼", "下楼"]],
    ["物品", ["脱盔甲", "穿上盾牌", "捡起来", "放下匕首", "吃口粮", "阅读卷轴", "使用钥匙", "打开箱子"]],
    ["数量和账单", ["看看背包里的口粮", "放下一份口粮", "看看这瓶药，别喝", "我欠店主多少钱？"]],
    ["随身麻袋", data?.portions
      ? ["把一份口粮放进麻袋", "看看麻袋里有什么？", "从麻袋里取出一份口粮"]
      : ["把口粮放进麻袋", "看看麻袋里有什么？", "从麻袋里拿出口粮"]],
    ["其他", ["交谈", "坐下", "祈祷", "刻字", "存档退出"]],
  ];
  if (data?.reserves) groups.unshift(["按余量操作", [
    "身上留一份口粮，剩下的放进麻袋", "麻袋里留一份口粮，其余的取出来", "口粮留一份，其余的放到地上",
  ]]);
  for (const [name, options] of groups) {
    box.append(el("h3", name));
    for (const cmd of options) example(cmd);
  }
  box.append(
    el("h3", "当游戏提问时"),
    el(
      "p",
      "按提示选择方向、物品或确认。模型只为陌生说法提出建议。原版按键模式直接向游戏送键，按 Esc 可取消原版提示，点击「返回中文」退出该模式。",
    ),
  );
  box.append(el("p", "日志保存在本机角色目录的「记录」文件夹。关掉网页不会存档。退出前请点击「存档」并确认。"));
}
$("helpButton").onclick = instruction;
$("dismiss").onclick = () => guide.close();
guide.onclose = () => {
  if (!raw && !waiting && !guide.open && document.activeElement !== $("logTab"))
    say.focus({ preventScroll: true });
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
// Blurring the input can finish IME composition between pointerdown and click.
let pressedMap;
canvas.onpointerdown = () => {
  pressedMap = canGlance() ? data.map : null;
};
canvas.onpointercancel = () => {
  pressedMap = undefined;
};
function locationHint(text = "", outside = false, route = false) {
  const hint = $("locateHint");
  if (hint.textContent !== text) hint.textContent = text;
  hint.hidden = !text;
  hint.classList.toggle("route", route);
  $("zoom").classList.toggle("outside", outside);
}
function markPath(g, path, origin, sx, sy, size, width, height) {
  const { points, goal, adjacent } = path;
  const r = Math.max(3, size * 0.46);
  const center = ([col, row]) => [sx + col * size, sy + row * size];
  const clipped = (x, y) => x - r < 0 || x + r > width || y - r < 0 || y + r > height;
  const [gx, gy] = center(goal);
  let [x, y] = center(origin);
  let outside = clipped(gx, gy);
  g.strokeStyle = "#97f2e1";
  g.lineWidth = Math.max(1.25, Math.min(3, size * 0.11));
  g.lineCap = "round";
  g.shadowColor = "#60ead6";
  g.shadowBlur = Math.max(2, size * 0.17);
  g.beginPath();
  const limit = walkPending() ? data.walk_length : points.length;
  for (const [i, point] of points.entries()) {
    if (i === limit) {
      g.stroke();
      g.beginPath();
      g.strokeStyle = "#97f2e166";
      g.shadowBlur = 0;
    }
    const [nx, ny] = center(point);
    outside ||= clipped(nx, ny);
    // Cross the cell boundary, leaving the glyphs at both centers legible.
    const dx = (nx - x) * 0.36,
      dy = (ny - y) * 0.36;
    g.moveTo(x + dx, y + dy);
    g.lineTo(nx - dx, ny - dy);
    x = nx;
    y = ny;
  }
  g.stroke();
  if (adjacent && points.length) {
    g.beginPath();
    g.arc(x, y, r, 0, Math.PI * 2);
    g.stroke();
  }
  if (walkPending() && limit > 0 && limit < points.length) {
    const [lx, ly] = center(points[limit - 1]);
    g.strokeStyle = "#d2fff7";
    g.strokeRect(lx - r, ly - r, 2 * r, 2 * r);
  }
  const next = stepPending() && stepDirection();
  if (next) {
    const [nx, ny] = center(points[0]);
    g.fillStyle = "#97f2e14d";
    g.fillRect(nx - r, ny - r, r * 2, r * 2);
    g.strokeStyle = "#d2fff7";
    g.strokeRect(nx - r, ny - r, r * 2, r * 2);
  }
  g.shadowColor = "#e9bb6a";
  g.strokeStyle = "#ffcf7c";
  g.strokeRect(gx - r, gy - r, r * 2, r * 2);
  const title = walkPending() ? "待确认 · " + data.walk_summary : next
    ? "待确认 · 向" + next + "走一步"
    : points.length
      ? "预计 " + points.length + " 步到目标" + (adjacent ? "旁" : "")
      : "已在目标旁，无需移动";
  locationHint(!full && outside ? title + " · 点全图查看" : title, !full && outside, true);
}
function markLocations(g, rows, sx, sy, size, width, height) {
  const result =
    data.locates === true && !raw && (!data.pending || choosingGold()) && data.frame.mode === "play"
      ? data.events.at(-1)?.locate
      : null;
  if (!result?.cells?.length || !Object.hasOwn(locateTargets, result.target)) return locationHint();
  const seen = new Set();
  let outside = 0;
  const r = Math.max(3, size * 0.46);
  g.strokeStyle = "#97f2e1";
  g.lineWidth = Math.max(1.25, Math.min(2.5, size * 0.11));
  g.shadowColor = "#60ead6";
  g.shadowBlur = Math.max(3, size * 0.22);
  for (const [col, row] of result.cells) {
    const key = col + "," + row;
    if (seen.has(key) || col < 0 || col > 78 || row < 1 || row > 21 || !rows[row]?.[col]?.trim()) continue;
    seen.add(key);
    const x = sx + col * size,
      y = sy + row * size;
    if (x - r < 0 || x + r > width || y - r < 0 || y + r > height) outside++;
    g.beginPath();
    g.arc(x, y, r, 0, Math.PI * 2);
    g.stroke();
  }
  if (!seen.size) return locationHint();
  const title = locateTargets[result.target] + " ×" + seen.size;
  locationHint(
    !full && outside ? title + " · " + outside + " 处在画外，点全图查看" : title,
    !full && outside > 0,
  );
}
function draw() {
  if (!data?.map) {
    canvas.onmousemove = canvas.onclick = null;
    locationHint();
    return;
  }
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
    (h - (full && (data.locates === true || data.routes === true) ? 31 : 22)) * 0.5 -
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
  const glance = data.glances && data.events.at(-1)?.glance;
  const mapHeight = h - 31;
  function inspect(ev) {
    if (reviewPending()) return;
    const col = Math.round((ev.offsetX - sx) / size),
      row = Math.round((ev.offsetY - sy) / size);
    const c = rows[row]?.[col],
      hero = col === px && row === py,
      visible = ev.offsetY < mapHeight && row >= 1 && row <= 21 && !!c?.trim(),
      ready = visible && !hero && col < 79 && f === data.map && !guide.open && canGlance();
    const label = hero ? "你" : pets.has(col + "," + row) ? "宠物" : data.legend?.[c];
    const title = visible && label ? c + "  " + label + " · " + col + ", " + row : "";
    canvas.title = ready ? [title, "点击远看"].filter(Boolean).join(" · ") : title;
    canvas.style.cursor = ready ? "pointer" : "";
    if (ev.type !== "click") return;
    const sameMap = pressedMap === undefined || pressedMap === f;
    pressedMap = undefined;
    if (ready && sameMap) void send("远看坐标 " + col + "," + row);
    else if (title) notify(title);
  }
  canvas.onmousemove = inspect;
  canvas.onclick = inspect;
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.save();
  g.beginPath();
  g.rect(0, 0, w, mapHeight);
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
    if (glance?.x === col && glance.y === row) {
      g.strokeStyle = "#ffcf7c";
      g.lineWidth = Math.min(2, Math.max(1, size * 0.08));
      g.strokeRect(x - size * 0.45, y - size * 0.45, size * 0.9, size * 0.9);
    }
  }
  const path =
    data.routes === true && !raw && (!data.pending || stepPending() || walkPending()) && data.frame.mode === "play"
      ? data.events.at(-1)?.path
      : null;
  if (path?.goal && Array.isArray(path.points)) markPath(g, path, f.cursor, sx, sy, size, w, mapHeight);
  else markLocations(g, rows, sx, sy, size, w, mapHeight);
  g.restore();
  $("position").textContent = "X " + px + "   Y " + py;
}
new ResizeObserver(draw).observe(canvas);
$("zoom").onclick = () => {
  full = !full;
  $("zoom").querySelector("span").textContent = full ? "跟随" : "全图";
  draw();
};
function renderKeyTip() {
  const box = $("keyTip"), tip = data.key_tip, event = reviewEvent();
  box.replaceChildren();
  box.hidden = true;
  if (data.key_help !== true || raw || data.pending || data.frame.mode !== "play" || !event) return;
  if (!tip?.title || !Array.isArray(tip.keys) || !tip.keys.length) return;
  box.hidden = false;
  const title = el("strong", tip.title);
  title.title = tip.title;
  const sequence = el("span", undefined, "sequence");
  for (const [i, key] of tip.keys.entries()) {
    if (i) sequence.append(el("span", "→"));
    sequence.append(el("kbd", key));
  }
  box.append(title, sequence);
  const example = tip.example;
  if (typeof example !== "string" || !example.trim()) return;
  const fill = button(box, "填入例句");
  fill.title = "填入「" + example + "」，按回车发送";
  onReviewClick(fill, (current) => {
    if (current !== event || data.key_tip !== tip || !box.contains(fill) || !mapReady()) return;
    say.value = example;
    typedInput = false;
    index = historyList.length;
    updateSendButton();
    say.focus({ preventScroll: true });
  });
}
function renderFollowup() {
  const box = $("followup"), current = data.followup;
  box.replaceChildren();
  box.hidden =
    raw || data.door_blocked || data.frame.mode === "ended" || reviewPending() || !current?.summary || !$("keyTip").hidden;
  if (box.hidden) return;
  const summary = el("span", current.summary);
  summary.title = current.summary;
  box.append(summary);
  const examples = (current.examples || []).slice(0, 2);
  if (!examples.length) return;
  const options = el("div", "填入");
  box.append(options);
  for (const text of examples) {
    const b = button(options, text, () => {
      if (waiting || raw || composing || data.followup !== current) return;
      if (say.value && (typedInput || !examples.includes(say.value))) {
        notify("输入框里已有草稿。清空后再填入。");
        say.focus();
        return;
      }
      say.value = text;
      typedInput = false;
      index = historyList.length;
      updateSendButton();
      say.focus();
    });
    b.title = "填入「" + text + "」，按回车发送";
  }
}
function renderMealPicks(f) {
  const box = $("mealPicks"), rows = data.meal_rows, proposal = reviewEvent();
  box.replaceChildren();
  box.hidden = raw || f.mode !== "play" || !rows?.length || !proposal || (!!data.pending && !mealPending());
  if (box.hidden) return;
  let selected;
  for (const [offset, row] of rows.entries()) {
    const control = button(box);
    control.append(el("b", row.index), el("span", row.letter + " · " + row.name), el("small", "×" + row.count));
    const label = "第" + row.index + "项 " + row.letter + " " + row.name + "，背包有 " + row.count;
    control.setAttribute("aria-label", label);
    control.disabled = true;
    if (!selectableMeal(row, offset + 1)) {
      control.title = label + "，无法核对";
      continue;
    }
    const active = mealPending() && data.meal_index === row.index;
    control.setAttribute("aria-pressed", String(active));
    control.title = label + (active ? "，当前选择" : "，确认后吃一份");
    if (active) {
      selected = control;
      continue;
    }
    const request = row.request;
    control.value = request;
    onReviewClick(control, (current) => {
      if (current === proposal && data.meal_rows === rows) void send(request);
    });
  }
  // Keep the chosen row in view without scrolling the map or the page.
  if (!selected) box.scrollTop = 0;
  else if (selected.offsetTop < box.scrollTop) box.scrollTop = selected.offsetTop - 4;
  else if (selected.offsetTop + selected.offsetHeight > box.scrollTop + box.clientHeight)
    box.scrollTop = selected.offsetTop + selected.offsetHeight - box.clientHeight + 4;
}
function renderChoices(f) {
  renderKeyTip();
  renderMealPicks(f);
  const doors = $("doorPick");
  doors.replaceChildren();
  const action = doorAction();
  if (action) {
    const event = reviewEvent();
    const control = button(doors, action);
    control.title = "先核对方向，确定后才尝试" + action;
    onReviewClick(control, (current) => {
      if (event === current && action === doorAction()) void send(action);
    });
  }
  const picks = $("groundPicks");
  picks.replaceChildren();
  const editReply = $("editReply");
  editReply.replaceChildren();
  const box = $("replies");
  box.replaceChildren();
  const option = (s, cls) => button(box, s, () => send(s), cls);
  if (raw || f.mode === "ended" || !$("keyTip").hidden) return;
  if (data.door_blocked) {
    option("取消");
    return;
  }
  if (reviewPending()) return;
  if (choosingGold()) {
    const event = reviewEvent();
    const choice = (label, text) => {
      const b = button(box, label);
      onReviewClick(b, (current) => {
        if (event === current && choosingGold()) void send(text);
      });
    };
    for (const [i, p] of data.choices.entries())
      choice((i + 1) + " · " + p.side + " (" + p.x + "," + p.y + ")", "第" + (i + 1) + "堆");
    choice("取消", "取消");
    return;
  }
  if (data.meal_question) {
    option("取消");
    button(box, "用原版按键", toggleRaw);
    return;
  }
  if (data.meal_pending) {
    const proposal = reviewEvent();
    const reply = (label, text) => {
      const control = button(box, label);
      onReviewClick(control, (current) => {
        if (current === proposal) void send(text, "say", { approvalEvent: current });
      });
    };
    if (data.pending === "choose") {
      for (const i of data.choices) reply(i.letter + " · " + i.name, i.letter);
    } else if (data.pending === "clause") reply("核对背包", "确定");
    reply("取消", "取消");
    return;
  }
  if (data.pending === "confirm" || data.pending === "clause" || f.mode === "yesno") {
    if (data.followup?.transfer || data.watch_pending) {
      const proposal = reviewEvent();
      if (data.followup?.can_preview && data.pending === "confirm") {
        const inspect = button(box, "预览数量", () => {
          if (!proposal || proposal !== reviewEvent() || waiting || raw || guide.open) return;
          if (composing || say.value || hasDraftInHistory()) {
            notify("请先提交或清空草稿，再预览数量。");
            return;
          }
          void send("预览数量");
        });
        inspect.title = "查看当前和预计数量，暂不移动物品";
      }
      button(box, "确定", () => {
        if (!proposal || proposal !== reviewEvent() || raw || guide.open) return;
        if (hasDraftInHistory()) {
          notify("还有未发的草稿。按下箭头取回草稿后再确认。");
          return;
        }
        if (composing || (say.value.trim() && !["确定", "确认"].includes(say.value.trim()))) {
          notify("输入框里还有改动。按回车发送，或清空后确认当前选择。");
          say.focus();
          return;
        }
        void send("确定");
      }, "primary");
    } else option("确定", "primary");
    option("取消");
  } else if (data.pending === "keep_destination") {
    for (const where of ["放进麻袋", "放到地上"]) {
      button(box, where, () => {
        if (say.value.trim() || composing) {
          notify("输入框里还有改动。按回车发送，或清空后再选位置。");
          say.focus();
          return;
        }
        void send(where);
      });
    }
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
    if (data.select_page) {
      option("全选本页");
      option("取消本页全选");
    }
    const page = f.prompt.match(/\((\d+) of (\d+)\)\s*$/);
    if (page && Number(page[1]) >= 1 && Number(page[1]) < Number(page[2])) option("下一页");
    button(box, "确认提交", () => send("确定"), "primary");
    option("取消");
  } else if (f.mode === "prompt") {
    option("取消");
    button(box, "用原版按键", toggleRaw);
  } else if (f.mode === "play") {
    const event = data.events.at(-1);
    if (data.resume_cap && !data.pending && event === reviewEvent()) {
      const again = button(box, "重算到原目标的路线");
      again.title = "最多 " + data.resume_cap + " 步，重新确认后才会移动";
      onReviewClick(again, (current) => {
        if (event === current && data.resume_cap && !say.value && !composing && !hasDraftInHistory())
          void send("继续去刚才那儿");
      });
    }
    if (data.back_steps && !data.pending && event === reviewEvent()) {
      const back = button(box, "允许折返，重算路线");
      back.title = "全程 " + data.back_steps + " 步，核对步数上限后另行确认";
      onReviewClick(back, (current) => {
        if (event === current && data.back_steps && !say.value && !composing && !hasDraftInHistory())
          void send("允许走回头路，继续去刚才那儿");
      });
    }
    if (data.can_wait_pet && !data.pending && event === reviewEvent()) {
      const wait = button(box, "等宠物一回合，再重算路线");
      wait.title = "确认后只等待，走路需另行确认";
      onReviewClick(wait, (current) => {
        if (event === current && data.can_wait_pet && !say.value && !composing && !hasDraftInHistory())
          void send("等宠物一回合，再重算路线");
      });
    }
    if (data.letter_choices?.length && !data.pending && event === reviewEvent()) {
      for (const request of data.letter_choices) {
        const choice = button(box, request);
        choice.title = "重新核对物品和空位，确认后才调整";
        onReviewClick(choice, (current) => {
          if (event === current && data.letter_choices?.includes(request) && !say.value && !composing && !hasDraftInHistory())
            void send(request);
        });
      }
    }
    if (data.setting_shortcut && !data.pending && event === reviewEvent()) {
      const request = data.setting_shortcut;
      const control = button(box, request);
      control.title = "重新检查当前状态，确认后才切换";
      onReviewClick(control, (current) => {
        if (event === current && data.setting_shortcut === request && !say.value && !composing && !hasDraftInHistory())
          void send(request);
      });
    }
    if (data.armor_shortcut && !data.pending && event === reviewEvent()) {
      const request = data.armor_shortcut;
      const control = button(box, request);
      control.title = "核对刚才那件装备，确认后穿脱";
      onReviewClick(control, (current) => {
        if (event === current && data.armor_shortcut === request && !say.value && !composing && !hasDraftInHistory())
          void send(request);
      });
    }
    if (data.gold_arrival && !data.pending && event === reviewEvent()) {
      for (const text of ["只拿一枚", "地上留一枚", "这堆全拿走"]) {
        const choice = button(box, text);
        choice.title = "先核对脚下金币，再确认拾取";
        onReviewClick(choice, (current) => {
          if (event === current && data.gold_arrival && !say.value && !composing && !hasDraftInHistory())
            void send(text);
        });
      }
    }
    if (data.ground_pickups && event.ground && !data.pending) {
      const propose = (label, request) => {
        const control = button(picks, label, () => {
          if (event !== data.events.at(-1) || !mapReady() || guide.open) return;
          void send(request);
        });
        control.title = request + "，核对后再确定";
      };
      for (const item of event.ground) {
        if (!item.request) continue;
        const noun = item.request.slice(2);
        propose("捡" + noun + (item.count > 1 ? " ×" + item.count : ""), item.request);
        if (item.count > 1) propose("只捡" + noun + " ×1", "捡起1个" + noun);
      }
    }
    if (event.reviewable && event.prediction?.op === "unknown") {
      // Editing is entirely local. The player must submit the new text
      // through the normal preview, target checks and confirmations.
      function edit(text) {
        if (say.value && say.value !== event.text && say.value !== tail) {
          notify("输入框里已有草稿。清空后再填入。");
          return;
        }
        say.value = text;
        typedInput = true;
        updateSendButton();
        say.focus();
      }
      const tail = event.edit_clause || "";
      button(editReply, "修改原句", () => edit(event.text));
      if (
        tail.length >= 2 &&
        tail.length <= 22 &&
        !/不|别|勿|禁止|没让|假如|如果|要是|除非|的话|再|然后|还是|或者|顺便|接着|同时|算了|取消|说错|改成|[？?；;]/.test(event.text) &&
        !/^(?:确认|确定|好|可以|继续|它|那个|这个)/.test(tail)
      ) {
        button(box, "只填入「" + tail + "」", () => edit(tail));
      }
    }
  }
}
// Experiment controls are local to this page. Only explicit reviews become labels.
const headings = { n: "上", ne: "右上", e: "右", se: "右下", s: "下", sw: "左下", w: "左", nw: "左上" };
const glanceTargets = { ...headings, pet: "宠物" };
const locateTargets = {
  down: "下楼梯",
  up: "上楼梯",
  pet: "宠物",
  gold: "地上金币",
  plus: "加号",
  food: "食物或尸体",
  potion: "药水",
  fountain: "喷泉或水槽",
  trap: "陷阱或传送门",
};
const pathTargets = {
  last: "刚才那格",
  ...Object.fromEntries(Object.entries(locateTargets).filter(([key]) => key !== "pet" && key !== "trap")),
};
const stages = [
  ["parse_ms", "解析"],
  ["model_ms", "模型"],
  ["game_ms", "游戏"],
  ["total_ms", "服务端"],
  ["client_ms", "提交到显示"],
];
const reviewing = new Set();
function post(path, body) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Game-Token": token },
    body: JSON.stringify(body),
  });
}
function displayTarget(label) {
  if (label?.op === "path" && Object.hasOwn(pathTargets, label.target)) return pathTargets[label.target];
  if (label?.op === "locate" && Object.hasOwn(locateTargets, label.target))
    return locateTargets[label.target];
  return label?.op === "glance" && Object.hasOwn(glanceTargets, label.target)
    ? glanceTargets[label.target]
    : label?.target;
}
function describe(label) {
  if (!label || label.op === "unknown") return "不执行";
  return [
    data.actions.find((a) => a.op === label.op)?.name || (label.op === "glance" ? "远看" : label.op),
    headings[label.direction],
    displayTarget(label),
    label.count && (label.op.endsWith("_keep") ? "留 " : "× ") + label.count,
  ]
    .filter(Boolean)
    .join(" · ");
}
function sourceName(source, model) {
  return source === "模型" ? model?.replace("-MLX-4bit", "") || "模型" : source === "中文" ? "规则" : source;
}
function ms(n) {
  if (!Number.isFinite(n)) return "—";
  return n > 0 && n < 0.01 ? "<0.01" : String(+n.toFixed(n < 1 ? 2 : 1));
}
function timingTable(box, events) {
  const table = el("table", undefined, "times");
  const head = table.insertRow();
  for (const name of ["耗时 (ms)", "条数", "中位数", "P95"]) head.append(el("th", name));
  for (const [key, title] of stages) {
    const times = events
      .map((e) => e.timing?.[key])
      .filter((t) => Number.isFinite(t) && (key !== "model_ms" || t > 0))
      .sort((a, b) => a - b);
    const n = times.length;
    const median = n ? (times[Math.floor(n / 2)] + times[Math.floor((n - 1) / 2)]) / 2 : null;
    const row = table.insertRow();
    for (const t of [title, n, ms(median), ms(times[Math.ceil(n * 0.95) - 1])])
      row.insertCell().textContent = t;
  }
  box.append(table);
}
async function downloadLabels(control, status) {
  control.disabled = true;
  try {
    const res = await post("/export", {});
    if (!res.ok) throw new Error((await res.json()).error || "导出失败。");
    const file = await res.blob();
    if (!file.size) {
      status.textContent = "还没有标注。可先到记录里点「识别正确」或「纠错」。";
      return;
    }
    const link = el("a");
    link.href = URL.createObjectURL(file);
    link.download = "nethack-in-words-" + new Date().toISOString().slice(0, 10) + ".jsonl";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    status.textContent = "已请求下载。文件含输入原文，分享前请检查。";
  } catch (e) {
    status.textContent = e.message;
  } finally {
    control.disabled = false;
  }
}
$("lab").onclick = () => {
  const box = showDialog("指令实验");
  const toggle = el("input");
  toggle.type = "checkbox";
  toggle.checked = previewEnabled;
  toggle.onchange = () => {
    previewEnabled = toggle.checked;
    lockControls();
  };
  const field = el("label", undefined, "preview-option");
  field.append(toggle, "提交前预览识别结果");
  const samples = data.events.filter((e) => e.reviewable);
  box.append(
    field,
    el("p", "只预览手动输入的独立指令。快捷操作和游戏提问照常处理。刷新页面后关闭。"),
    el("h3", "最近 " + data.events.length + " 条记录 · 可标注 " + samples.length + " 条"),
  );
  timingTable(box, samples);
  box.append(
    el("small", "模型耗时只统计实际调用。提交到显示含预览与执行，不含等待确认的时间。"),
    el("h3", "本地标注"),
    el("p", "在记录中核对或纠错，也可以按情境练一句。标注不会改动游戏。"),
    el("small", "导出本角色目录全部已标注指令，含输入原文，不含原版按键、完整屏幕或角色名。"),
  );
  const status = el("p", undefined, "lab-status");
  status.setAttribute("role", "status");
  if (typeof openPractice === "function") {
    button(box, "练一句", () => openPractice());
    button(box, "本地样本", () => openPractice(true));
  }
  button(box, "查看记录", () => {
    guide.close();
    tab(true);
    $("logTab").scrollIntoView({ block: "nearest" });
    $("logTab").focus({ preventScroll: true });
  });
  button(
    box,
    "下载 JSONL",
    (e) => {
      if (reviewing.size) status.textContent = "请在当前标注保存后重新下载。";
      else void downloadLabels(e.currentTarget, status);
    },
    "primary",
  );
  box.append(status);
};
async function review(entry, label, dialogStatus = null, rewrite = null) {
  if (reviewing.has(entry.id)) return;
  reviewing.add(entry.id);
  const setDisabled = (busy) => {
    const panel = dialogStatus?.parentNode || document.getElementById("log-" + entry.id);
    panel?.querySelectorAll("button").forEach((b) => (b.disabled = busy));
  };
  setDisabled(true);
  try {
    const r = await post("/review", { id: entry.id, label, rewrite });
    const result = await r.json();
    if (!r.ok || result.id !== entry.id) throw new Error(result.error || "未能保存标注。");
    const current = data.events.find((e) => e.id === entry.id);
    if (current) Object.assign(current, { label: result.label, rewrite: result.rewrite });
    if (dialogStatus?.isConnected && guide.open) guide.close();
    if (current) document.getElementById("log-" + entry.id)?.replaceWith(logLine(current));
    notify(result.label ? "已保存标注，游戏没有变化。" : "已撤销标注。");
  } catch (e) {
    if (dialogStatus?.isConnected && guide.open) dialogStatus.textContent = e.message;
    else notify(e.message);
  } finally {
    reviewing.delete(entry.id);
    setDisabled(false);
  }
}
function correct(entry) {
  if (reviewing.has(entry.id) || !entry.reviewable) return;
  const box = showDialog("纠错");
  const label = entry.label || entry.prediction;
  const form = el("form", undefined, "correction");
  const status = el("p", "仅保存标注，不会执行或撤回游戏动作。");
  status.setAttribute("role", "status");
  box.append(
    el("p", "「" + entry.text + "」", "utterance"),
    el("small", "识别为 " + (entry.op === "route_walk" ? "沿预览路线走一段" : describe(entry.prediction))),
    form,
  );
  function field(title, tag) {
    const name = el("label", title);
    const control = el(tag);
    control.setAttribute("aria-label", title);
    name.append(control);
    form.append(name);
    return control;
  }
  const op = field("动作", "select");
  for (const a of data.actions) op.add(new Option(a.op === "unknown" ? "不执行" : a.name, a.op));
  if (!data.actions.some((a) => a.op === "unknown")) op.add(new Option("不执行", "unknown"));
  op.value = label?.op || "unknown";
  const dir = field("方向", "select");
  dir.add(new Option("未指定", ""));
  for (const [value, name] of Object.entries(headings)) dir.add(new Option(name, value));
  dir.value = label?.direction || "";
  const count = field("数量或次数", "input");
  Object.assign(count, { type: "number", min: 1, max: 20, value: label?.count || 1, required: true });
  const target = field("目标", "input");
  target.maxLength = 160;
  target.value = ["locate", "path"].includes(label?.op) ? "" : displayTarget(label) || "";
  target.autocomplete = "off";
  function mapTarget(action, title, options) {
    const select = field(title, "select");
    select.required = true;
    select.add(new Option("选择地图目标", ""));
    for (const [value, name] of Object.entries(options)) select.add(new Option(name, value));
    if (label?.op === action) select.value = label.target;
    return select;
  }
  const location = data.locates === true ? mapTarget("locate", "定位", locateTargets) : null;
  const destination = data.routes === true ? mapTarget("path", "目的地", pathTargets) : null;
  const rewrite = field("改写", "input");
  rewrite.placeholder = "选填，换种说法表达同一个动作";
  rewrite.maxLength = 160;
  rewrite.autocomplete = "off";
  rewrite.value = entry.rewrite || "";
  rewrite.parentElement.hidden = typeof openPractice !== "function";
  op.onchange = () => {
    const a = data.actions.find((item) => item.op === op.value);
    for (const [field, enabled] of [
      [dir, a?.direction],
      [count, a?.count],
      [target, a?.target && !["locate", "path"].includes(op.value)],
    ]) {
      field.disabled = field.parentNode.hidden = !enabled;
    }
    if (location) location.disabled = location.parentNode.hidden = op.value !== "locate";
    if (destination) destination.disabled = destination.parentNode.hidden = op.value !== "path";
    const caption = op.value.endsWith("_keep") ? "保留数量" : "数量或次数";
    count.parentNode.firstChild.textContent = caption;
    count.setAttribute("aria-label", caption);
    dir.required = op.value === "move";
    target.required = op.value === "glance";
    target.placeholder = target.required ? "方向、宠物、+、$ 或坐标 12,5" : "可选，保留原话中的物品名称";
  };
  op.onchange();
  form.append(status, el("button", "保存标注", "primary"));
  form.onsubmit = (e) => {
    e.preventDefault();
    const corrected = { op: op.value };
    if (!dir.disabled && dir.value) corrected.direction = dir.value;
    if (!count.disabled) corrected.count = count.valueAsNumber;
    if (location && !location.disabled) corrected.target = location.value;
    if (destination && !destination.disabled) corrected.target = destination.value;
    if (!target.disabled && target.value.trim()) {
      const value = target.value.trim();
      corrected.target =
        op.value === "glance"
          ? Object.keys(glanceTargets).find((k) => glanceTargets[k] === value) || value
          : value;
    }
    void review(entry, corrected, status, rewrite.value.trim());
  };
  op.focus();
}
function logLine(entry) {
  const line = el("div", undefined, "log");
  if (entry.id) line.id = "log-" + entry.id;
  line.append(
    el("strong", entry.text || "继续"),
    el(
      "small",
      " · T" +
        (entry.turn ?? "—") +
        " · " +
        (entry.reviewable ? sourceName(entry.source, entry.model) : entry.source) +
        (entry.review_only ? " · 仅标注" : entry.previewed ? " · 已预览" : ""),
    ),
  );
  if (entry.reply) line.append(el("p", entry.reply));
  if (entry.message) line.append(el("small", entry.message));
  if (!entry.reviewable || !data.actions?.length) return line;
  const details = el("details");
  details.append(el("summary", "识别为 " + (entry.op === "route_walk" ? "沿预览路线走一段" : describe(entry.prediction))));
  for (const [key, name] of stages) {
    const value = entry.timing?.[key];
    const txt = key === "model_ms" && !value ? "未调用" : ms(value) + " ms";
    details.append(el("small", name + " " + txt, key));
  }
  line.append(details);
  if (entry.label) line.append(el("p", "已标注 · " + describe(entry.label), "marked"));
  if (entry.rewrite) line.append(el("p", "另一种说法 · " + entry.rewrite));
  const edit = el("div", undefined, "review");
  if (!entry.label) button(edit, "识别正确", () => review(entry, entry.prediction));
  button(edit, "纠错", () => correct(entry)).disabled = waiting;
  if (entry.label) button(edit, "撤销标注", () => review(entry, null));
  line.append(edit);
  return line;
}
function renderLogs() {
  if (!data) return;
  $("logs").replaceChildren(...data.events.slice().reverse().map(logLine));
  $("logs").append(el("div", "已记录在本机 " + data.log, "log"));
}
function showModel() {
  const model = data.model.replace("-MLX-4bit", "");
  const status = data.availability === "就绪" ? "本地" : data.availability;
  let trial;
  if (data.route_steps) trial = data.light_steps ? "字符单步" : model.includes("单步") ? "" : "单步";
  else if (data.routes === true) trial = model.includes("路线") ? "" : "路线";
  else if (data.locates === true) trial = "定位";
  else if (data.glances) trial = "远看";
  else if (data.revisions) trial = data.edit_filter ? "改口实验" : "改口";
  else if (data.reserves) trial = "余量";
  else if (data.portions) trial = "分装";
  $("model").textContent = [model, trial, status].filter(Boolean).join(" · ");
}
function feedbackBadge(ev) {
  if (raw) return "键盘";
  if (choosingGold()) return "选金币";
  if (data.pending === "keep_destination") return "选位置";
  if (data.pending) return "请确认";
  if (data.frame.mode !== "play") return "提示";
  if (data.key_help && data.key_tip) return "键位";
  if (data.ground_pickups && ev.ground) return "脚下";
  if (data.routes === true && ev.path) return "路线";
  if (data.locates === true && ev.locate) return "定位";
  return data.glances && ev.glance ? "远看" : "回显";
}
function render() {
  const { frame: f, items, events, map } = data;
  const ev = events.at(-1),
    s = f.stats?.hp !== undefined ? f.stats : map?.stats || {};
  const dead = f.mode === "ended";
  showModel();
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
  $("lab").hidden = !data.actions?.length;
  $("practice").hidden = !data.actions?.length || typeof openPractice !== "function";
  if (ev.op === "inventory" || ev.op === "gear") tab(false);
  else if (ev.op === "history" || !$("logs").hidden) tab(true);
  $("badge").textContent = feedbackBadge(ev);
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
      ? data.followup?.keep
        ? "输入要留下的数量，或点「确定」「取消」"
        : data.followup?.transfer
          ? "直接输入新数量，或点「确定」「取消」"
          : data.followup
            ? "输入你的回复，或点上方选项"
            : "选择上方选项，或输入「取消」"
      : f.mode === "play"
        ? data.reserves
          ? "试试「身上留一份口粮，剩下的放进麻袋」"
          : data.portions
            ? "试试「把一份口粮放进麻袋」"
            : "想做什么？试试「往右走两步」"
        : data.hint;
  if (data.door_blocked && !raw) say.placeholder = "方向提示已变化，请取消或用原版按键";
  else if (choosingGold() && !raw) say.placeholder = "点选坐标，或说「第二堆」";
  else if (pickupPending() && data.arrival_pickup && !raw)
    say.placeholder = canEditPickup() ? "可说「地上留一枚」，再点「确认拾取」" : "输入「确认拾取」或「取消」";
  else if (canEditPickup() && !raw)
    say.placeholder = data.ground_count === 1 ? "可说「多拿一个」，核对后确定" : "可说「只拿一个」，核对后确定";
  else if (pickupPending() && !raw) say.placeholder = "输入「确定」拾取，或「取消」";
  else if (data.letter_choices?.length && !raw) say.placeholder = "指定新字母，或说「换个空位」";
  else if (settingPending() && !raw)
    say.placeholder = "核对自动拾取开关后确定或取消";
  else if (gearPending() && !raw)
    say.placeholder = data.gear_summary.includes("→") ? "可说「改成 Z 栏」，核对后确定" : "核对装备后确定或取消";
  else if (doorPending() && !raw)
    say.placeholder = canApprove() ? "核对方向后输入「确定」或「取消」" : "无法核对门，请取消后重选";
  else if (doorAction()) say.placeholder = "点选后核对方向，确定后才执行";
  else if (mealPending() && !raw)
    say.placeholder = !canApprove()
      ? "无法核对食物，请取消后重选"
      : data.meal_rows?.length > 1
        ? "可以改选，确定后只吃一份"
        : "输入「确定」吃一份，或「取消」";
  else if (data.meal_rows?.length && !raw && !data.pending) {
    const first = data.meal_rows.find((row, i) => selectableMeal(row, i + 1));
    say.placeholder = first ? "点选食物，或说「" + first.request + "」" : "这些食物无法核对";
  } else if (canEditWalk()) say.placeholder = "可说「改成两步」，再确认或取消";
  else if (petWaitPending() && !raw) say.placeholder = "只等一回合，确认或取消";
  else if (walkPending() && !raw) say.placeholder = "核对路线后输入「确定」或「取消」";
  else if (stepPending() && !raw) say.placeholder = "输入「确定」试走一步，或「取消」";
  else if (data.ground_pickups && ev.ground?.some((item) => item.request) && !raw)
    say.placeholder = data.ground_followups ? "试试「捡第一项」，或说出物品名" : "说出物品和数量，或点选上方物品";
  else if (stepDirection()) say.placeholder = "试试「沿路线走一步」";
  else if (data.routes === true && !raw && !data.pending && f.mode === "play")
    say.placeholder = routeContext() ? "试试「到刚才那格怎么走」" : "试试「到下楼梯怎么走」";
  else if (data.locates === true && !raw && !data.pending && f.mode === "play")
    say.placeholder = "试试「下楼梯在哪」或「标出地上的金币」";
  if (!raw && data.pending === "keep_destination") say.placeholder = "其余的放进麻袋，还是放到地上？";
  if (!raw && data.revisions && data.pending === "confirm" && data.followup?.transfer) {
    say.placeholder = data.followup.keep
      ? "数字表示留几份，也可以说「多留一份」"
      : "数字表示移几份，也可以说「改成留一份」";
  }
  renderChoices(f);
  renderFollowup();
  lockControls();
  draw();
}
function typedCommand() {
  return typedInput && /[\u3400-\u9fff]/u.test(say.value) && data?.frame.mode === "play" && !data.pending;
}
function shouldPreview() {
  return (
    previewEnabled &&
    !raw &&
    data?.actions?.length &&
    data.frame.mode === "play" &&
    !data.pending &&
    (typedCommand() || !say.value)
  );
}
function updateSendButton() {
  const action = shouldPreview() ? "预览" : "执行";
  $("send").firstChild.nodeValue = waiting ? "处理中 " : action + " ";
  $("send").setAttribute("aria-label", action + "指令");
  const ready = canGlance();
  $("glancePet").hidden = !data?.glances;
  $("glancePet").disabled = !ready;
  $("glanceHint").hidden = !ready;
  $("previewRoute").hidden = !routeContext();
  $("previewRoute").disabled = !mapReady();
  const step = stepDirection();
  $("routeStep").hidden = !step || !!data.pending;
  $("routeStep").disabled = !step || !mapReady();
  if (step) $("routeStep").textContent = "走一步 · " + step;
  for (const b of $("groundPicks").querySelectorAll("button")) b.disabled = !mapReady();
  for (const b of $("doorPick").querySelectorAll("button")) b.disabled = !mapReady() || !doorAction();
  for (const b of $("keyTip").querySelectorAll("button")) b.disabled = !mapReady() || !reviewEvent();
  for (const b of $("mealPicks").querySelectorAll("button")) b.disabled = !b.value || !mapIdle();
  if (data?.meal_pending || choosingGold())
    for (const b of $("replies").querySelectorAll("button")) b.disabled = !mapIdle();
  $("walkAdjust").hidden = !canEditWalk();
  for (const [id, , allowed] of walkEdits) $(id).disabled = !mapIdle() || !canEditWalk(allowed);
  $("groundAdjust").hidden = !canEditPickup() || raw || data.frame.mode !== "play";
  for (const [id, , allowed] of pickupEdits) $(id).disabled = !mapIdle() || !canEditPickup(allowed);
  $("stepDecision").hidden = !reviewPending() || raw || data.frame.mode !== "play";
  if (reviewPending()) $("stepSummary").textContent = reviewSummary(step);
  const arrived = pickupPending() && data.arrival_pickup === true;
  $("confirmStep").hidden = arrived;
  $("confirmPickup").hidden = !arrived;
  $("confirmPickup").disabled = !arrived || !canApprove() || !mapIdle();
  $("confirmPickup").title = $("stepSummary").textContent;
  $("confirmStep").title = $("stepSummary").textContent;
  $("confirmStep").disabled = !reviewPending() || !canApprove() || !mapIdle();
  $("cancelStep").disabled = !reviewPending() || !mapIdle();
  if (!ready) {
    canvas.title = "";
    canvas.style.cursor = "";
  }
}
function lockControls() {
  const dead = data?.frame.mode === "ended";
  // The native direction prompt no longer matches the door we reviewed.
  // Keep the raw keyboard available, but don't offer a second direction.
  const blocked = !raw && data?.door_blocked === true;
  $("directions").hidden = blocked;
  for (const b of document.querySelectorAll("[data-say],#pad button"))
    b.disabled = waiting || raw || dead || blocked;
  for (const b of document.querySelectorAll("#send,#replies button,#editReply button,#followup button"))
    b.disabled = waiting || raw || dead;
  $("resume").disabled = waiting;
  $("rawButton").disabled = waiting || dead;
  say.disabled = raw || dead;
  say.readOnly = waiting;
  for (const b of document.querySelectorAll("#lab,#practice,#helpButton,#stats,#items button,.review button"))
    b.disabled = waiting;
  updateSendButton();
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
    data.reply_model = current.reply_model;
    showModel();
    $("model").classList.toggle("off", data.availability !== "就绪");
  } catch {
    notify("无法连接本地游戏。请重新打开启动器。");
  }
}
const keyQueue = [];
function previewHint(p, unknown) {
  if (p.goal_error) return p.goal_error;
  if (p.stock_goal) return "先核对两个位置的现有数量，再确认实际要移动多少。";
  if (p.arrival_amount) {
    const [kind, n, left] = p.arrival_amount;
    const detail = { move: "拿 " + n + " 枚", keep: "地上留 " + n + " 枚", both: "拿 " + n + " 枚，地上留 " + left + " 枚", all: "拿整堆", half: "拿一半，不取整" }[kind];
    return "核对脚下的金币，" + detail + "。需要单独确认拾取。";
  }
  if (p.stock_from) return "先核对" + p.stock_from + "的物品与数量，再单独确认是否取用。";
  if (p.stock) return "只清点" + p.stock + "。不存取物品，也不拾取。";
  if (p.collect_gold) return "先确认路线，抵达后查看脚下，拾取数量需另行确认。";
  if (p.walk_door) return `先预览到门旁的路线，最多 ${p.walk_limit} 步。确认后先核实目标，走到门旁不会开门。`;
  if (p.walk_gold) return `先画出到金币的路线，最多 ${p.walk_limit} 步。确认后才移动，最后一步不拾取。`;
  if (p.walk_stairs) return `将先画出到${p.walk_stairs}楼梯的路线，最多 ${p.walk_limit} 步。再次确认后才会移动，不会上下楼。`;
  if (p.walk_limit) return "只走已预览的路线，最多 " + p.walk_limit + " 步。确认后逐格核对，有怪就停。";
  if (p.hp_goal) {
    const target = p.hp_goal === "full" ? "满血" : `${p.hp_goal} 点生命值`;
    return `等到${target}，最多 ${p.prediction.count} 回合。受伤、看到疑似生物或有新消息就停。`;
  }
  if (p.pet_wait) return "先核对原目标。确认后原地等一回合，移动要另行确认。";
  if (p.watch) return "次数是上限。确认后每回合检查地图，看到疑似生物或新消息就停。";
  if (p.door === true) return "尚未执行。下一步还要核对相邻门的位置和状态。";
  if (p.followup)
    return unknown
      ? "请先查看物品详情，确保只匹配到一项，再用「它」接着说。也可以直接说完整指令。"
      : "尚未执行。下一步还需要核对并确认具体物品。";
  return unknown ? "没有可执行的动作。可直接纠错，或记入记录后再标注。" : "尚未执行。若识别有误，可直接纠错。";
}
async function preview(text) {
  if (!data || waiting || !shouldPreview()) return;
  const start = performance.now();
  waiting = true;
  lockControls();
  try {
    const r = await post("/preview", { text, revision: data.revision });
    const p = await r.json();
    if (r.status === 409) await load();
    if (!r.ok || !p.preview_id || p.revision !== data.revision)
      throw new Error(p.error || "预览已失效，请检查游戏画面。");
    const box = showDialog("识别预览");
    const unknown = !p.walk_limit && (!p.prediction?.op || p.prediction.op === "unknown");
    box.append(
      el("p", "「" + text + "」", "utterance"),
      el("h3", p.stock_goal ? p.stock_goal : p.arrival_amount ? "核对脚下金币" : p.stock ? "清点「" + p.prediction.target + "」" : p.walk_limit ? "沿预览路线走一段" : describe(p.prediction)),
      el(
        "small",
        sourceName(p.source, data.model) +
          " · 解析 " +
          ms(p.timing.parse_ms) +
          " ms" +
          (p.timing.model_ms > 0 ? " · 模型 " + ms(p.timing.model_ms) + " ms" : ""),
      ),
      el("p", previewHint(p, unknown)),
    );
    button(box, "返回编辑", () => guide.close());
    if (p.goal_error || (p.followup && unknown)) return;
    let elapsed;
    function submit(reviewOnly) {
      guide.close();
      void send(text, "say", {
        typed: true,
        preview_id: p.preview_id,
        priorMs: elapsed,
        review_only: reviewOnly,
      });
    }
    const controls = [];
    if (!p.stock_goal && !p.stock_from && !p.stock && !p.followup && !p.watch && !p.walk_limit) controls.push(button(box, "纠错，不执行", () => submit(true)));
    const action = p.stock_goal ? "核对数量" : p.stock_from ? "核对来源" : p.stock ? "查看数量" : p.walk_limit ? "核对路线" : p.watch ? "核对停止条件" : p.door === true ? "核对相邻门" : p.followup ? "核对物品" : unknown ? "记入记录" : "继续执行";
    controls.push(button(box, action, () => submit(false), "primary"));
    for (const b of controls) b.disabled = true;
    requestAnimationFrame(() => {
      elapsed = performance.now() - start;
      for (const b of controls) b.disabled = false;
    });
  } catch (e) {
    notify(e.message);
  } finally {
    waiting = false;
    lockControls();
    if (!guide.open) say.focus({ preventScroll: true });
  }
}
function measureDisplay(entry, start, priorMs) {
  if (!entry?.id || !entry.reviewable || !entry.timing) return;
  requestAnimationFrame(() => {
    const client_ms = Math.round((priorMs + performance.now() - start) * 100) / 100;
    const active = data.events.find((e) => e.id === entry.id);
    if (active?.timing) active.timing.client_ms = client_ms;
    const display = document.getElementById("log-" + entry.id)?.querySelector(".client_ms");
    if (display) display.textContent = "提交到显示 " + ms(client_ms) + " ms";
    void post("/timing", { id: entry.id, client_ms }).catch(() => {});
  });
}
async function send(
  text,
  kind = "say",
  { typed = false, preview_id, priorMs = 0, review_only, approvalEvent } = {},
) {
  if (!data || waiting) return;
  if (guardedReply() && kind === "say") {
    if (!text || composing || raw || guide.open) return;
    if ((say.value && text !== say.value.trim()) || hasDraftInHistory()) {
      notify("还有未发的草稿。请先清空，或按下箭头取回草稿。");
      return;
    }
    // Only the current proposal can receive approval.
    if (isApproval(text.trim())) {
      const checkClause = data.meal_pending && data.pending === "clause";
      if (text !== text.trim() || !approvalEvent || approvalEvent !== reviewEvent()) return;
      if (!checkClause && !canApprove()) return;
    }
  }
  const start = performance.now();
  const revision = data.revision;
  waiting = true;
  lockControls();
  try {
    const r = await post("/act", { revision, text, kind, typed, preview_id, review_only });
    const payload = await r.json();
    if (!r.ok && !payload.frame) {
      if (r.status === 409) await load();
      throw new Error(payload.error || "本地服务未正常响应。请刷新并核对游戏状态。");
    }
    data = payload;
    if (r.ok && kind === "say" && text) {
      historyList.push({ text, typed });
      index = historyList.length;
      draft = { text: "", typed: false };
      say.value = "";
      typedInput = false;
    }
    if (data.frame.mode === "ended") raw = false;
    render();
    if (r.ok && typed && revision !== data.revision) {
      const event = data.events.at(-1);
      if (review_only) {
        tab(true);
        correct(event);
      }
      measureDisplay(event, start, priorMs);
    }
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
    if (!raw && !say.disabled && !guide.open) say.focus({ preventScroll: true });
  }
}
function toggleRaw() {
  if (waiting || !data || data.frame.mode === "ended") return;
  if (reviewPending()) return void send("取消");
  raw = !raw;
  render();
  if (raw) $("tty").focus();
  else send("返回中文", "sync");
}
$("rawButton").onclick = toggleRaw;
$("resume").onclick = () => send("继续游戏", "resume");
for (const b of document.querySelectorAll("[data-say]")) b.onclick = () => send(b.dataset.say);
$("glancePet").onclick = () => {
  if (!guide.open && canGlance()) void send("看看宠物");
};
let pressedRoute;
$("previewRoute").onpointerdown = () => {
  pressedRoute = mapReady() ? routeContext() : null;
};
$("previewRoute").onpointercancel = () => {
  pressedRoute = undefined;
};
$("previewRoute").onclick = () => {
  const event = routeContext();
  const sameTarget = pressedRoute === undefined || pressedRoute === event;
  pressedRoute = undefined;
  if (event && sameTarget && !guide.open && mapReady()) void send("到刚才那格怎么走");
};
function onReviewClick(control, action) {
  let pressed;
  control.onpointerdown = () => {
    pressed = mapIdle() && !control.disabled ? reviewEvent() : null;
  };
  control.onkeydown = (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    if (e.repeat || e.isComposing || !mapIdle()) return e.preventDefault();
    pressed = reviewEvent();
  };
  control.onpointercancel = () => {
    pressed = null;
  };
  control.onclick = (e) => {
    const current = reviewEvent();
    const fresh = (!e.detail && pressed === undefined) || (e.detail <= 1 && pressed === current);
    pressed = undefined;
    if (!fresh || !current || control.disabled || control.hidden || guide.open || !mapIdle()) return;
    action(current);
  };
}
function bindReviewButton(id, text, pending, editAllowed) {
  onReviewClick($(id), (current) => {
    if (pending !== reviewPending() || (!pending && data.pending)) return;
    if (editAllowed && !editAllowed()) return;
    if (text !== "取消" && !(pending ? canApprove() : stepDirection())) return;
    void send(text, "say", { approvalEvent: isApproval(text) ? current : undefined });
  });
}
bindReviewButton("routeStep", "沿路线走一步", false);
bindReviewButton("confirmStep", "确定", true);
bindReviewButton("confirmPickup", "确认拾取", true, () => pickupPending() && data.arrival_pickup);
bindReviewButton("cancelStep", "取消", true);
for (const [id, text, allowed] of pickupEdits) bindReviewButton(id, text, true, () => canEditPickup(allowed));
for (const [id, text, allowed] of walkEdits) bindReviewButton(id, text, true, () => canEditWalk(allowed));
let approvalInput, approvalComposition;
$("send").onpointerdown = () => {
  if (!composing) approvalComposition = undefined;
};
say.addEventListener("compositionstart", () => {
  composing = true;
  updateSendButton();
});
say.addEventListener("compositionend", () => {
  composing = false;
  // Choosing an IME candidate with Enter is not a second Enter to submit it.
  approvalComposition = guardedReply() ? reviewEvent() : undefined;
  updateSendButton();
});
say.oninput = () => {
  typedInput = true;
  approvalInput = guardedReply() ? reviewEvent() : undefined;
  if (
    previewEnabled || data?.glances || data?.routes || data?.route_steps || data?.ground_pickups ||
    data?.meal_pending || data?.meal_rows?.length || data?.door_review || doorPending() || data?.key_tip
  )
    updateSendButton();
};
$("commands").onsubmit = (e) => {
  e.preventDefault();
  if (raw || waiting || composing) return;
  if (guardedReply() && approvalComposition && approvalComposition === reviewEvent()) return;
  const text = say.value.trim();
  if (guardedReply() && isApproval(text)) {
    if (!approvalInput || approvalInput !== reviewEvent() || say.value !== text) {
      notify("请清空输入框，按当前提示重新确认。");
      return;
    }
    return void send(text, "say", { approvalEvent: approvalInput });
  }
  if (text && shouldPreview()) void preview(text);
  else void send(text, "say", { typed: typedCommand() });
};
say.onkeydown = (e) => {
  if ((guardedReply() || data?.key_tip) && e.key === "Enter" && e.repeat) return e.preventDefault();
  if (waiting || composing || e.isComposing || e.keyCode === 229) return;
  if (e.key === "Enter") approvalComposition = undefined;
  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    e.preventDefault();
    approvalInput = undefined;
    if (index === historyList.length) draft = { text: say.value, typed: typedInput };
    index = Math.max(0, Math.min(historyList.length, index + (e.key === "ArrowUp" ? -1 : 1)));
    const item = historyList[index] ?? draft;
    say.value = item.text;
    typedInput = item.typed;
    lockControls();
  } else if (e.key === "Escape") {
    e.preventDefault();
    if (say.value) {
      say.value = "";
      typedInput = false;
      lockControls();
    } else send("取消");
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
$("practice").onclick = () => openPractice();
load().then(() => {
  if (location.hash === "#practice" && typeof openPractice === "function") openPractice();
}).catch(() => notify("无法连接本地游戏。请重新打开启动器。"));
