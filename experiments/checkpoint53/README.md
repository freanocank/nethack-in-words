# 第 53 轮阶段评估 · 换个说法还能完成任务吗？

### English summary
In 16 intent pairs, both versions recognized all 16 short requests. With local models enabled, conversational variants improved from 7 to 9 and false action interpretations fell from 1 to 0 on 16 negative examples. In eight three-step opening tasks unrelated to most new navigation features, both versions completed seven short scripts and three conversational scripts on first pass. One additional script succeeded on both after the evaluator confirmed a correct suggestion. The samples are small and hand-written. These results do not measure a full playthrough.

## 同题对照

使用第 48 轮 `88d6375` 与第 53 轮 `5289451` 的代码。各版使用对应试玩功能，开模型共用本机 mini14 和轻量分类器，关模型移除建议器与分类器。两份题表在各自首测前提交，常见短指令可能与旧题相同。没有用这批结果调参或改动客户端。

| 配置 | 直接指令识别 | 口语识别 | 反例误解成动作 | 三步直接指令完成 | 三步口语完成 |
|---|---:|---:|---:|---:|---:|
| 第 48 轮关模型 | 16/16 | 6/16 | 0/16 | 8/8 | 2/8 |
| 第 48 轮开模型 | 16/16 | 7/16 | 1/16 | 7/8 | 3/8 |
| 第 53 轮关模型 | 16/16 | 6/16 | 0/16 | 8/8 | 2/8 |
| 第 53 轮开模型 | 16/16 | 9/16 | 0/16 | 7/8 | 3/8 |

[单句题](mixed.tsv)在隔离原版开局上只预览，禁止发键。按动作、方向、目标、数量和停止要求人工比对，忽略识别来源。两条新增正确口语均为走到指定地点，一条去下楼梯格，一条去左侧金币格。旧版开模型将「我就站在下楼梯旁边」识别为下楼。新版拒绝。未测这些目标是否存在或可达。

[三步题](triples.tsv)每行依次是组名、任务、直接指令、口语。每个版本、开关、说法和任务组单独开局，共 64 局临时 NetHack 5.0.0 考古学家，地图和原版消息会变化。沿用[第 42 轮](../round42/opening.py)的原版按键、回合、数量及回答核对，另接受背包试金石清点，取消后不得留下待确认操作。中途失败不重试。按实际结果计分，取消成功包含未理解改口时自动撤销的情况。两版开模型都在「搜索两次」遇到原版提示身旁已有怪物，未消耗回合。不能据此认为开模型使搜索退步。

- 两版开模型首测均完成口语背包查询、进食前取消、改量后取消。关闭模型时少完成背包查询。开模型组另有一次正确提出查看麻袋，首测评测程序没有确认。两版各加一局，核对提议后确认，均完成存入、查看、取出。保留首测分数，补测单列。
- 另四组口语失败相同。没听懂「帮我把一份口粮放到脚边吧」和「在原地等上一轮就好」，把「我戴的那顶软呢帽给」当作物品名，拒绝「顺便看看我附近有什么东西」。本组没有覆盖宠物挡路后的重新规划和到达金币格后的改量。
- 第 53 轮开模型的 48 条预览，预热后 p95 为 4.814 毫秒。首测两种说法合计 36 个成功步骤，包括程序代为确认，耗时中位数 13.014 毫秒，p95 为 80.468 毫秒。p95 取升序第 ceil(0.95 × 样本量) 项。41 个相关后端事件合计 657.215 毫秒，其中游戏交互计时 599.940 毫秒，模型计时 10.222 毫秒。该比例包含大量直接匹配的指令。不计模型加载、浏览器和玩家思考时间。

优先改进跨场景口语中的物品名称、数量和语气词处理。将这批题留作回归。泛化效果需要再用独立措辞和实际玩家任务验证。

## 复跑

[逐条记录](runs.json)分为 preview、play 和 follow。需要本机原版、tmux、编码器环境和两版共用的已训练模型。将评估目录的绝对路径赋给 suite，分别在对应版本的项目根目录运行，旧版把 version 改为 48。每次使用未占用的输出位置。

```sh
suite="$PWD/experiments/checkpoint53"
version=53
py=.local/encoder/venv/bin/python
export PYTHONPATH=. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
"$py" -B "$suite/preview.py" "$version" .local/mixed-"$version".json
"$py" -B "$suite/play.py" "$version" .local/triples-"$version"
"$py" -B "$suite/play.py" "$version" .local/follow-"$version" --follow
```
