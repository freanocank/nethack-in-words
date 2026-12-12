"""Render a searchable, self-contained view of the local game replay and reference labels."""

import json
from collections import Counter
from html import escape
from pathlib import Path

from actions import NAMES
from experiments.summarize import OUT, jsonl
from nhtty import DIR_CN

DEST = Path(__file__).resolve().parents[1] / "output"
RESULTS = {
    "observed": "已查看",
    "saved": "存档成功",
    "moved": "移动到位",
    "elapsed": "回合吻合",
    "equipment_changed": "装备变化",
    "item_removed": "物品减少",
    "withheld": "预测有误，拦截",
    "blocked_or_partial": "受阻或提前停下",
    "item_unavailable": "缺少物品或待选择",
    "sent_only": "已发指令，效果未核实",
    "stopped": "未操作",
    "unexpected_input": "出现意外按键",
    "check_target": "待复核目标",
    "mismatch": "执行待核对",
    "fixture_error": "开局异常",
}


def name(value):
    if value is None:
        return "格式无效"
    return " ".join(
        filter(
            None,
            [
                NAMES.get(value["op"], value["op"]),
                DIR_CN.get(value.get("direction")),
                value.get("target"),
                str(value["count"]) + " 次" if "count" in value else "",
            ],
        )
    )


def same(rows, base):
    assert [(r["text"], r["label"]) for r in rows] == [(r["text"], r["label"]) for r in base]


def render():
    test = jsonl(OUT / "test.jsonl")
    rows = jsonl(OUT / "game-mini.jsonl")
    first = jsonl(OUT / "game-mini-first.jsonl") if (OUT / "game-mini-first.jsonl").exists() else rows
    enc = jsonl(OUT.parent / "encoder/frozen.predictions.jsonl")
    lora = json.loads((OUT.parent / "lora/eval.json").read_text())["predictions"]
    for data in (rows, first, enc, lora):
        same(data, test)
    results = Counter(r["result"] for r in rows)
    model = [r for r in rows if r["source"] == "模型"]
    header = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NetHack in Words · 逐句复查</title>
<style>
*{{box-sizing:border-box}}body{{background:#0c151b;color:#e9edec;margin:0;font:15px/1.6 system-ui,sans-serif}}main{{max-width:1190px;width:94%;margin:35px auto}}
h1{{font-size:clamp(24px,4vw,35px);margin:4px 0}}p,small{{color:#adc0c4}}header,nav,.row{{display:flex;gap:12px;align-items:center;flex-wrap:wrap}}header{{margin:25px 0}}header div{{background:#15242d;border:1px solid #293944;border-radius:10px;flex:1;padding:14px 20px;min-width:150px}}b{{color:#86d5ca}}header b{{display:block;font-size:26px}}nav{{padding:13px 0;background:#0c151b;position:sticky;top:0;z-index:2}}input,select{{color:inherit;border:1px solid #364f59;background:#192a34;border-radius:7px;padding:10px;font:inherit;min-width:140px}}input{{flex:1}}
details{{border-top:1px solid #2b4048;padding:14px 0}}summary{{cursor:pointer;display:grid;grid-template-columns:34px 1.5fr 1fr 1fr 1fr;gap:10px;align-items:center}}.alert{{color:#f6ad97}}.gold{{color:#f2c477}}article{{background:#15242d;padding:15px 22px;margin-top:12px;border-radius:10px}}article p{{margin:6px 0}}code{{color:#f2c477}}@media(max-width:760px){{summary{{grid-template-columns:1fr 1fr}}summary small{{display:none}}nav{{position:static}}}}
</style>
<main><b>NetHack in Words　/　MiniLM</b><h1>每句话，游戏到底做了什么？</h1>
<p>每条指令使用一局独立的原版游戏。点开可比较预期、两款小模型的单独判断、客户端最终选择、实际按键和游戏变化。正例预测不符时拦截，负例按普通输入处理，不确认意外建议。预测匹配不等于游戏动作完成。</p>
<header><div>首轮全部匹配<b>{sum(r["match"] for r in first)} / {len(rows)}</b></div><div>本次回归匹配<b>{sum(r["match"] for r in rows)} / {len(rows)}</b></div><div>其中模型接手并答对<b>{sum(r["match"] for r in model)} / {len(model)}</b></div><div>应停手且未发按键<b>{results["stopped"]} / {sum(r["label"]["op"] == "unknown" for r in rows)}</b></div></header>
<nav><input id="query" placeholder="搜指令、物品或游戏提示" aria-label="搜索"><select id="type"><option value="">所有来源</option><option>模型</option><option>规则</option></select><select id="status"><option value="">全部结果</option><option value="wrong">只看误判</option><option value="changed">修复前后不同</option>{"".join(f'<option value="{v}">{RESULTS[v]} · {n}</option>' for v, n in results.items())}</select><b id="count"></b></nav>
<p>原话　·　预期动作　·　客户端识别　·　实际结果</p>"""
    body = []
    for i, (r, prior, m, adapter) in enumerate(zip(rows, first, enc, lora), 1):
        previous = r["before"]
        post = r["after"]
        src = "模型" if r["source"] == "模型" else "规则"
        tag = r["result"]
        color = (
            "alert"
            if not r["match"] or tag in ("mismatch", "unexpected_input", "check_target")
            else "gold"
            if tag in ("sent_only", "blocked_or_partial", "item_unavailable")
            else ""
        )
        different = prior["prediction"] != r["prediction"]
        flags = " ".join([tag, "wrong" if not r["match"] else "", "changed" if different else ""])

        def keys(row):
            return escape(" ".join("Esc" if k == "\x1b" else k for k in row["keys"]) or "无")

        body.append(f"""<details data-src="{src}" data-status="{flags}"><summary><small>{i:02}</small><strong>{escape(r["text"])}</strong>
<span>{escape(name(r["label"]))}</span><span class="{color}">{escape(name(r["prediction"]))}</span>
<b class="{color}">{RESULTS[tag]}</b></summary><article>
<div class="row"><b>MiniLM 加校验</b>{escape(name(m["guarded"]))}　<b>0.5B LoRA</b>{escape(name(adapter["pred"]))}</div>
<p>客户端采用{src}　·　按键 <code>{keys(r)}</code>　·　回合 {previous["turn"]} → {post["turn"]}　·　AC {previous["ac"]} → {post["ac"]}　·　位置 {previous["xy"]} → {post["xy"]}</p>
{('<p class="gold">首轮识别为 ' + escape(name(prior["prediction"])) + "，按键 " + keys(prior) + "</p>") if different else ""}
{escape("　".join(r["replies"]))}<p>{escape(r["message"])}</p></article></details>""")
    footer = """</main><script>
const q=document.querySelector("#query"),src=document.querySelector("#type"),s=document.querySelector("#status"),rows=[...document.querySelectorAll("details")];
function update(){let n=0;for(const r of rows){r.hidden=(src.value&&r.dataset.src!==src.value)||(s.value&&!r.dataset.status.split(" ").includes(s.value))||!r.textContent.toLowerCase().includes(q.value.trim().toLowerCase());if(!r.hidden)n++}document.querySelector("#count").textContent=n+" 条"}
for (const field of [q,src,s])field.addEventListener("input",update);update()
</script></html>"""
    DEST.mkdir(exist_ok=True)
    target = DEST / "动作复查.html"
    target.write_text(header + "".join(body) + footer)
    print(target, results)


if __name__ == "__main__":
    render()
