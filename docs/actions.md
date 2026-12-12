# 指令、纠错和训练数据

## 边玩边核对

打开「实验」，勾选「提交前预览识别结果」。手动输入一条中文指令，先看识别结果，再决定是否继续。预览不会向游戏发送按键。你可以直接选「纠错，不执行」，改正动作及参数。普通模式也可以在「记录」里点「识别正确」或「纠错」。标注只影响数据，不能撤回已经发生的游戏动作。

- 每次预览只对本次输入和当前画面有效，五分钟后过期。后一次预览会替换前一次。提交时复用原预测，不重复推理。游戏中的消耗品和模型提出的行动仍须按游戏提示确认。
- 可标注范围为地图状态下主动输入的独立中文指令。快捷键、按钮、菜单回答和确认动作不作为训练句。右侧显示本次会话最近 100 条操作。撤销标注会从后续导出移除对应记录。
- 「实验」中的「下载 JSONL」从本机角色目录的 `labels.sqlite3` 读取所有已标注条目，包含往次启动留下的标注。普通日志仍按原来方式保存在本机，含实际按键和画面。导出文件保留原话，请检查原话中是否有个人信息。不会自动上传或用来训练。

## 结构化动作

[路线预览](../experiments/round14/README.md)使用 `path`。目的地 `target` 为 `down`、`up`、`gold`、`plus`、`food`、`potion`、`fountain` 或 `last`。成功时事件中的 `path.points` 从第一步开始记录地图坐标，`path.goal` 是目标，`path.adjacent` 为真时只到相邻格。已在旁边的成功结果步数为零。没有 `path` 字段表示没有画路线。`last` 依赖上一条远看或唯一定位及未变化的画面，不能独立导出为训练例句。路线预览不发送游戏按键。

[沿路线走一步](../experiments/round15/README.md)使用 `route_step`。该动作只依赖刚画出的路线，不接受模型提供的方向或步数。单步提议与确认是两个事件，只有待确认时输入「确定」才会用原版远看核对下一格，再决定是否发送一个移动键。剩余路线可能提前失效。此操作依赖实时画面，不作为独立例句导出。

[地图定位](../experiments/round13/README.md)使用 `locate` 和 `target` 记录所查类别。九个可选值为 `down`、`up`、`pet`、`gold`、`plus`、`food`、`potion`、`fountain` 和 `trap`。只从游戏画面查位置，不发送按键。日志的 `locate.cells` 保存所有对应位置，空列表表示当前地图未显示目标。点击其中一个符号会另外产生一次远看操作。

[远看试玩](../experiments/round11/README.md)增加 `glance`。标注只记录目标 `target`，可以是八个相邻方向的英文缩写、`pet`、`+`、`$` 或屏幕坐标 `x,y`。横坐标为 0 至 78，纵坐标为 1 至 21。只有实际查看成功时，日志才另存坐标、符号和原版描述。点击地图不会生成手输训练样本。

[指定拾取](../experiments/round16/README.md)沿用 `pickup` 表示整组，新增 `pickup_some` 表示按量拿取。后者必须给出 `target` 和 1 到 20 的整数 `count`。最新试玩会把俗称转换成物品名，例如「矿镐」记为「镐」。确认前按脚下实际物品复核，绝不沿用背包字母。`look` 事件的 `ground` 按原版查看顺序记录可见名称、数量和可用的文字指令。无名的「捡起来」仍走原版流程。

[连续改口试玩](../experiments/round10/README.md)沿用下面的数量动作。提议更新时记录新的绝对数量。例如原来有 6 份，已提议存入 2 份，说「多留一份」会得到 `stash_keep` 和 `count=5`。再说「多存一份」则为 `stash_some` 和 `count=2`。只有最后一次确认会执行。

`nhiw.action.v1` 的动作清单在 [actions.py](../actions.py)。网页的 `/state` 以 `actions` 返回当前模式的清单及各参数的适用范围。常规模式有 55 个动作和一个「不执行」标签。[分装试玩](../experiments/round8/README.md)另有两个按数量存取的动作，均须指定物品名称和 1 到 20 的整数数量。[余量试玩](../experiments/round9/README.md)另有三个以 `_keep` 结尾的动作，`count` 表示要留在来源处的数量。确认时按原堆叠数减去保留数计算移动量。两者都须在 1 到 20 之间。只指定保留量、未选择位置时，不给出移动提议。方向可选的动作留空后由原版询问。移动必须给方向。搜索、等待和移动必须给 1 到 20 的整数次数。按数量放下物品时，`count` 表示从一组中取出的数量，范围也是 1 到 20。普通背包操作的物品名按原文保留，执行前由客户端从当前游戏画面另行核对。

| 表达 | 标注 |
|---|---|
| 往右下走两格 | `{"op":"move","direction":"se","count":2}` |
| 到金币怎么走 | `{"op":"path","target":"gold"}` |
| 宠物在哪 | `{"op":"locate","target":"pet"}` |
| 右上角是什么 | `{"op":"glance","target":"ne"}` |
| 看看宠物 | `{"op":"glance","target":"pet"}` |
| 看看脚下 | `{"op":"look"}` |
| 看看背包里的口粮 | `{"op":"inspect","target":"口粮"}` |
| 我欠店主多少钱？ | `{"op":"balance"}` |
| 捡起一份口粮 | `{"op":"pickup_some","target":"口粮","count":1}` |
| 放下一份口粮 | `{"op":"drop_some","target":"口粮","count":1}` |
| 放下口粮 | `{"op":"drop","target":"口粮"}` |
| 喝掉这瓶蓝色药水 | `{"op":"drink","target":"蓝色药水"}` |
| 把口粮放进麻袋 | `{"op":"stash","target":"口粮"}` |
| 从麻袋里拿出口粮 | `{"op":"retrieve","target":"口粮"}` |
| 把两份口粮放进麻袋 | `{"op":"stash_some","target":"口粮","count":2}` |
| 从麻袋里取出一份口粮 | `{"op":"retrieve_some","target":"口粮","count":1}` |
| 身上留一份口粮，剩下的放进麻袋 | `{"op":"stash_keep","target":"口粮","count":1}` |
| 麻袋里留两份口粮，其余的取出来 | `{"op":"retrieve_keep","target":"口粮","count":2}` |
| 口粮留一份，其余的放到地上 | `{"op":"drop_keep","target":"口粮","count":1}` |
| 看看麻袋里有什么 | `{"op":"sack_contents"}` |
| 等三轮 | `{"op":"wait","count":3}` |
| 不要开门 | `{"op":"unknown"}` |

八个方向依次为 `n ne e se s sw w nw`，从上方开始顺时针排列。动作标签不含终端按键或执行权限。编辑标签不会调用游戏执行器。

## 导出字段和计时

每行是一个 UTF-8 JSON 对象。包含 `schema`、事件 `id`、`text`、原预测 `prediction`、人工最终标签 `label`、`review`（accepted 或 corrected）、来源 `source`、调用的 `model`、`previewed`、`review_only`、`context` 和 `timing`。上下文是执行前的回合、生命、护甲、等级和物品类别及穿戴状态。没有导出完整屏幕、原版键盘记录、模型原文、角色资料或物品编号。

练习和游戏纠错都可以加一条可选的同义改写 `rewrite`，只记录玩家主动填写的内容。情境练习另含卡片编号 `practice`，`context` 为 `null`，不写游戏操作日志。`review` 只比较原话预测与玩家确认的目标，不能当作改写的识别结果。「本地样本」撤销后，新导出不再含这条标注。撤销不影响普通游戏日志、此前下载的文件和已生成的实验数据。导出含输入原文，请勿公开私有样本。

| 毫秒字段 | 含义 |
|---|---|
| parse_ms | 规则与周围观察语句匹配 |
| model_ms | 模型请求耗时，包含任务调度，零表示未请求 |
| game_ms | 核对终端画面、按键、等待画面稳定等调用 |
| total_ms | 服务端本次操作到构造记录，含业务逻辑，未计日志落盘和网络传输 |
| client_ms | 浏览器从提交到更新画面后的首次动画帧回调，异步回报，缺失时留空 |

有预览时合并两次请求的计时，排除玩家考虑的时间。确认物品等后续独立输入不计入原始指令。交互时间与离线模型推理时间请分开比较。

## 将人工标注整理成下一轮训练集

含改写或情境卡的标注请使用[第四轮的分组工具](../experiments/round4/README.md)，以免同一情境的两种说法分散在训练和评测中。以下流程用于早期单句标注，只读取原话。

```sh
python3 -m experiments.pilot
python3 -m experiments.merge /path/to/reviewed.jsonl
```

先生成固定样本，再把明确审核过的标签与基础训练集合并，写入本机 `.local/pilot/augmented.jsonl`。当前小模型实验只接收 20 个动作与 unknown，次数限制为 1 到 5，要求方向或物品时需写明，物品是输入中的连续子串。工具跳过未标注、超出试验范围、与留出测试集重复、存在标签冲突的输入，并打印统计。输出只含 `text` 和 `label`。请人工复核标注，尤其注意指代、否定和省略。不会改写原训练集、测试集或已训练模型。

在对应模型环境中可显式启动另一次训练，使用独立输出目录保护当前版本。

```sh
python3 -m experiments.encoder.train --train .local/pilot/augmented.jsonl --out .local/next-encoder
python3 -m experiments.lora.pilot train --train .local/pilot/augmented.jsonl --out .local/next-lora
```
