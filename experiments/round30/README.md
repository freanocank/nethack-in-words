# 第 30 轮 · 从角色的位置找到门

启用 `--door-review` 后，「我在门左边，先看看门」会查看右侧一格。「门在我左边，打开它」会核实左侧一格。游戏里的加号也可能是法术书。只有原版确认是状态匹配的相邻门，才显示操作和坐标。确认时再次核对，只试一次。锁住或推不动就停。方向冲突时保留整句供修改。问按键仍由[第 29 轮](../round29/README.md)的求助开关控制。

```sh
python3 -S -B server.py --no-ai --door-review --fast-tty --profile .local/relative-rules --port 18801 --open
# 如已准备第 24 轮的 .local/round24/model/light.json，可另开轻量版
python3 -S -B server.py --model light --door-review --light-doors --fast-tty --profile .local/relative-play --port 18800 --open
```

方向由文字规则推算。明确的指令和远看无需调用模型。省略宾语的口语候选交给[原有字符分类器](../round24/README.md)对整句打分，阈值为 0.99。本轮没有训练新权重。只支持有限句式和相邻一格，玩家仍需核对坐标。

## 首测

三批人工编写的题分别在改动前固定。对称地图的两侧都有状态相同的门，按确认框中的操作和方向计分。下表按「正确 / 方向或动作错误」计，余下为未提议。各批有等量的非操作请求，均无错误开关门提议或提前执行。版本随批次变化，[首测](first.json)保留了 1,328 条有序预测的复验摘要。

| 题组 | 正例 | 旧逻辑 | 新规则关模型 | 字符模型 | MiniLM | 版本 |
|---|---:|---:|---:|---:|---:|---|
| [相对位置](opposite.tsv) | 32 | 6 / 8 | 20 / 0 | 30 / 0 | 30 / 0 | b87f78a |
| [斜向](corners.tsv) | 32 | 9 / 3 | 21 / 0 | 29 / 0 | 29 / 0 | 0204c24 |
| [调换门状态](landing.tsv) | 24 | 7 / 3 | 15 / 0 | 22 / 0 | 22 / 0 | 9242549 |

最后一批暴露了「我站在门南边，先看看门」看反的问题。另行固定的[查看题](look.tsv)以实际光标按键判定。旧版查看正确 5/16，看反 8 次，16 条反例中误响应 2 次。新版开关模型均为 16/16，反例无按键。这是针对已知问题的测试。

## 同版回放与原版实测

[ba8f051 的记录](checks.json)中，88 条已见正例，旧逻辑正确 22、错误 14，新规则正确 59，加字符模型或 MiniLM 均正确 85、错误 0。三句「合起来」「关紧一点」一类请求被拦下。88 条反例无开关门提议，其中两条明确的查看请求正确移动了远看光标。第 24 轮 760 条旧题的提议、按键和写入尝试与旧逻辑逐条相同。

- 全部放行在本批得到 88/88，但在旧题误提议两次。把位置换成「门」再评分也得到 88/88，在最后一批首测只与整句打平。保留整句，避免根据回放调模型。三批首测中字符版的模拟分发 p95 均低于 0.1 ms，MiniLM 为 3.9 至 4.6 ms。
- 76 局隔离原版中有 21 局门和 7 局法术书完成验证，48 局不具备条件，原因见记录。没有验证失败。14 次直接指令确认后，开门 8 次、关门 4 次、上锁 1 次、推不动 1 次。七类反例共 525 次，没有发键。
- 47 次实际门请求的模型计时中位数 0.041 ms，包含原版核实的请求中位数 14.784 ms。33 次确认含按钮路径，中位数 26.713 ms。均不含用户思考和浏览器渲染时间。
- Chrome 控制连接不可用，改用内置浏览器。前两局确认了取消、冲突提示和重新提交。最后一局角色在 (9,6)，查看西北 (8,5) 和选择关门都停在第 2 回合，确认后原版返回 `The door closes.`，进入第 3 回合。以上结果不能估算真实玩家的成功率。

## 复验

需要前几轮的本机模型和依赖、Git 历史及原版游戏。评测输出目录须为新目录。随机生成的地牢会影响有效样本数量。

```sh
py=.local/encoder/venv/bin/python
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
NH_TWENTYFOUR=1 python3 -S -B -m unittest experiments.round30.test_positions
"$py" -B -m experiments.round30.evaluate --output .local/round30/check
"$py" -B -m experiments.round30.evaluate --history --repeats 1 --output .local/round30/older
"$py" -B -m experiments.round30.look
"$py" -B -m experiments.round30.snapshots
"$py" -B -m experiments.round30.replay --games 60 --books 16
```
