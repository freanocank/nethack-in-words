"""One human request at a time, through the vanilla game's terminal."""
from pathlib import Path
import os
import re
import subprocess
import sys
import time

ACTIONS = {
    "背包": "i", "脚下": ":", "搜索": "s", "等待": ".",
    "向上": "k", "向下": "j", "向左": "h", "向右": "l",
    "左上": "y", "右上": "u", "左下": "b", "右下": "n",
}
SYSTEM = """把玩家一句中文转成一个标签。只返回标签，不解释。
可用标签为 背包、脚下、搜索、等待、向上、向下、向左、向右、左上、右上、左下、右下、不支持。
查看携带物品用背包，查看所站位置用脚下，搜寻周围暗门用搜索。方向指在地图上走一格，北上南下西左东右。明确等待一回合用等待。
有多个动作、多步、上下楼、询问攻略、假设、取消、否定指令或不确定时输出不支持。"""
MODEL = Path.home() / "Models/mlx/Qwen3.5-4B-MLX-4bit"
HELP = "试试「看看背包」「看看脚下」「向左走一步」  ·  Tab 切换原版按键"
DIRECT = {"看看背包":"背包", "看看脚下":"脚下", "搜索一下":"搜索", "等一回合":"等待"}
DIRECT.update({name+"走一步": name for name in list(ACTIONS)[4:]})
DIRECT.update({name:name for name in ACTIONS})

def local_model():
    if not MODEL.is_dir():
        return None
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      TOKENIZERS_PARALLELISM="false")
    from mlx_vlm import load, generate
    model, proc = load(str(MODEL))
    def parse(text):
        prompt = proc.tokenizer.apply_chat_template(
            [{"role":"system","content":SYSTEM},{"role":"user","content":text}],
            tokenize=False, add_generation_prompt=True, enable_thinking=False)
        return generate(model, proc, prompt=prompt, max_tokens=12, temperature=0.0,
                        verbose=False).text.strip()
    return parse


def tmux(*args):
    return subprocess.run(["tmux", *args], capture_output=True, text=True, check=True).stdout


def screen(target):
    view = tmux("capture-pane", "-pt", target)
    x,y = map(int,tmux("display-message","-pt",target,"#{cursor_x} #{cursor_y}").split())
    lines = view.splitlines()
    if "--More--" in view or re.search(r"\(end\)|\(\d+ of \d+\)", view):
        mode = "page"
    elif "Really save? [yn]" in view:
        mode = "save"
    elif (0 < y < 22 and y < len(lines) and lines[y][x:x+1]=="@"
          and "HP:" in view and "T:" in view):
        mode = "play"
    else:
        mode = "other"
    return view, x, y, mode


def step(target, text, parse):
    before = screen(target)
    mode = before[-1]
    if mode == "save":
        if text not in ("确定","是","取消","否"):
            return "要存档并退出吗？输入「确定」或「取消」。"
        key = "y" if text in ("确定","是") else "n"
        label = "确认存档" if key=="y" else "取消存档"
    elif mode == "page":
        if text in ("取消","返回","关闭"):
            label,key="关闭","Escape"
        elif text in ("","继续","下一页"):
            label,key="继续","Space"
        else:
            return "游戏正在显示一页信息。回车继续，或按 Tab 手动选择。"
    elif mode != "play":
        return "游戏正在等待其他输入。按 Tab 切到原版，操作后再按 Tab 返回。"
    elif text in ("存档","保存退出","存档退出"):
        label,key="请求存档","S"
    else:
        label = DIRECT.get(text)
        if not label:
            if not text or not parse or len(text) > 120:
                return HELP
            label = parse(text)
            if label not in ACTIONS:
                return "这条指令暂不支持，没有发送按键。"
            if input(f"Qwen → {label}   回车执行，输入其他内容取消 › ").strip():
                return "已取消。"
        key = ACTIONS[label]
    if screen(target) != before:
        return "画面有变化，请重新输入。"
    tmux("send-keys", "-t", target, key)
    time.sleep(.14)
    mode = screen(target)[-1]
    hint = {"page":"回车继续，输入「关闭」退出菜单", "save":"输入「确定」存档退出，或「取消」返回",
            "play":"继续输入中文，或按 Tab 切换原版按键", "other":"按 Tab 切到原版处理提示"}[mode]
    return f"已发送 {label}  ·  {hint}"


def main(target):
    print("NetHack in Words · 终端版  ·  正在载入本地 Qwen3.5-4B…", flush=True)
    try:
        parse = local_model()
    except Exception as e:
        print(f"本地模型加载失败（{type(e).__name__}）。")
        parse = None
    print(("本地模型已就绪" if parse else "仅固定短语") + "  ·  输入「存档退出」可保存游戏")
    print(HELP)
    try:
        while True:
            text = input("中文 › ").strip()
            print(step(target, text, parse))
    except subprocess.CalledProcessError:
        print("游戏窗口已关闭。")
    except (EOFError, KeyboardInterrupt):
        print("已退出中文输入。")


if __name__ == "__main__":
    main(sys.argv[1])
