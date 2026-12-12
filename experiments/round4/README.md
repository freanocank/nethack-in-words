# 用自己的话试一条指令

双击[表达练习.command](表达练习.command)，打开[本机练习局](http://127.0.0.1:18772/#practice)。独立存档和标注在 `.local/表达练习/`。启动器优先加载第二轮 MiniLM，缺少本地环境或权重时用规则。其他新启动的网页对局也可以从「实验」进入「练一句」，沿用各自的识别器和存档目录。

1. 读一张[情境卡](prompts.json)，按自己的习惯写一句。卡片描述的是想象中的局面，识别器只收到你的输入。练习不查看实际背包，不给游戏发键，也不会消耗回合或覆盖待确认的指令。
2. 点「看识别结果」，对照动作、方向、数量和物品。目标符合你的本意才点「按目标保存」。可以补一句意思相同的改写。目标不对就跳过。无论识别是否正确，都能保留原始预测。
3. 打开「本地样本」查看、撤销或导出。普通游戏的「记录 → 纠错」也能补充改写。相邻输入不会被自动配成一对。

未保存的练习仅留在内存中，最多保留 16 条，5 分钟后无法提交。标注写入本机 `labels.sqlite3`。撤销影响当前数据库和之后的导出，之前的下载、实验副本及普通对局日志仍会保留。[导出格式](../../docs/actions.md)含输入原文。不要在输入里写隐私信息。练习不会自动上传、训练或替换模型。

## MiniLM 在哪里有用

2026-12-12 在同一台 Mac 上比较两个客户端。两者都启用语境核对，只有后者在规则无法确定短句时调用本地 MiniLM。沿用[第二轮权重](../round2/README.md)。动作、物品、方向和次数全部一致才算匹配。应停下的句子只有未提议动作才算对。这里衡量指令识别，物品存在与否、动作是否成功和攻略回答质量另计。

| 测试与版本 | 纯规则匹配的指令 | 加 MiniLM 后匹配的指令 | 两版各自停下 | 错误提议数（规则 / 加模型） |
| --- | ---: | ---: | ---: | ---: |
| 公开求助衍生，首次测试 `9d955ed` | 3/12 | 4/12 | 16/16 | 2 / 2 |
| 同一批，调整规则后复测 | 10/12 | 10/12 | 16/16 | 0 / 0 |
| 另出新题，回放 `9d955ed` | 11/20 | 13/20 | 10/10 | 1 / 1 |
| 另出新题，修订版首次测试 | 12/20 | 14/20 | 10/10 | 0 / 0 |

[公开样本](public.json)逐条保留出处。4 个中文情境取自 [TapTap](https://www.taptap.cn/moment/367991795956581870?group_id=51167)，8 个英文情境取自 [Arqade](https://gaming.stackexchange.com/questions/10956/how-can-i-tell-if-food-is-rotten) 和 [Reddit](https://www.reddit.com/r/nethack/comments/utgwlu/djinni_in_a_lamp/)。只把 4 条中文原话直接交给中文客户端。另按各帖情境撰写 12 个中文问题和 12 条中文操作指令。所有原话与改写均排除在训练之外。这些操作指令不能代表玩家在本项目里实际输入的内容。

首次误提议把「包里那份口粮」和「刚捡到的那本法术书」整个当成物品名。修订后提取物品名，再由游戏检查背包、核对目标。没有实现按拾取先后选物。仍拒绝打开次元袋并停在菜单、确认脚下是王座再坐下这两条请求。对魔灯、玉戒指的匹配只用可见物品信息，摩擦与祈祷需要确认。

[另出的 30 题](fresh.json)由未看代码和题库的独立助手编写，预测前固定内容并排除与训练及旧题相同的输入。这里的 20 条指令里，MiniLM 多识别出「翻开那本法术书读一读」和「把鉴定卷轴念了吧」。6 条漏识别中，5 条涉及戴首饰、摩擦、查余额和祈祷，这四个类别不在[当前分类头](../encoder/model.py)中。其余 1 条「脚底下好像有东西，低头看看」没有识别为观察脚下。样本由助手编写，数量也少，不能据此估计新玩家的成功率。

[分组结果](scores.json)中，`before` 对应 `9d955ed`，`current` 是本轮修订版。`split-only` 为纯规则，`split` 加入 MiniLM。错题序号从 0 开始，指向各自题库中的记录顺序。

合并旧题 587 条及本轮 58 条，纯规则匹配 541/645，加上 MiniLM 匹配 605/645。共 83 条走模型路径，64 条由错变对，没有由对变错的输入。仍有一处「左手的戒指」和「左手戒指」的目标文本不完全一致。预热后每句重复三次，混合路径的识别耗时中位数 0.026 毫秒，P95 为 3.58 毫秒。多数请求只走规则。计时不含模型加载、浏览器、原版终端和人工确认。此处汇总包含已看过的题，适合做回归检查。

[对局回放](replay.py)将 217 条应停下的输入逐一提交到不同的临时 NetHack 5.0.0 对局，检查实际发键、待确认项以及回合、位置、护甲和物品。217 条都没有发键或改变这些状态。另用[集成测试](test_practice.py)核对查询金币、看脚下、取消吃口粮和祈祷，以及练习期间的待确认指令和日志。

## 复现

按[第二轮说明](../round2/README.md)准备游戏、训练集和权重。从仓库根目录执行下列命令。结果写入 `.local/round4/` 下按题库命名的目录。文件含逐题预测及计时，同名评测文件会被覆盖。题库摘要或训练集重叠检查失败时会中止。

```sh
source .local/encoder/venv/bin/activate
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
python -B -m experiments.round3.gate_data
for suite in public fresh all
do
  python -B -m experiments.round4.public_eval --suite "$suite"
done
python -B -m experiments.round4.replay
NH_REAL=1 NH_FAST_TTY=1 python -B -m unittest -q experiments.round4.test_prompts experiments.round4.test_practice experiments.round4.test_wording experiments.round4.test_pairs experiments.round4.test_trial
```

复核旧代码可在临时目录解压，仅链接实验依赖和权重。

```sh
old=$(mktemp -d)
git archive 9d955ed | tar -x -C "$old"
mkdir -p "$old/.local" "$old/experiments/round4"
for name in encoder pilot round2 round3
do
  ln -s "$PWD/.local/$name" "$old/.local/$name"
done
cp experiments/round4/public_eval.py experiments/round4/public.json experiments/round4/fresh.json "$old/experiments/round4/"
root="$PWD"
for suite in public fresh
do
  (cd "$old" && python -B -m experiments.round4.public_eval --suite "$suite" --out "$root/.local/round4/$suite-before")
done
```

## 可选的本机训练对照

先审核新导出的标注，或使用已关闭的练习局数据库。每次提供一个新输出目录，使用同一份最新快照，勿拼接多次导出。以下第一条命令只整理数据，第二条会显式发起离线训练。

```sh
python -B -m experiments.round4.pairs /path/to/reviewed.jsonl --out .local/review-split
python -B -m experiments.round4.trial /path/to/reviewed.jsonl --out .local/review-trial
```

[整理工具](pairs.py)排除历史评测、重复事件、标签冲突以及超出训练范围的样本。目标必须是原文和改写中都出现的连续子串。21 张卡中有 17 张的目标属于当前训练范围，4 张用于测试容器和指定份数。文字过滤无法保证匿名。所有导出、整理结果及基于个人数据训练的权重都应保留在本机。

同一情境、原话和改写、重复文本及经它们关联的样本归在一组。关联到基础训练集的组只能进训练，其余组按文本摘要排序，尽量留出约五分之一的组。只有一个组或无法独立留出时，工具仅输出整理结果。同一快照的分组可复现，数据增长后需重新划分。不同实验之间不要把已经参与过训练或调参的样本称为新测试。

[训练脚本](trial.py)校验基础数据和当前权重，使用原来的 3,821 条训练数据加上新训练组，冻结编码器，只训练 11,927 个任务头参数。`comparison.json` 分别报告模型建议、完整客户端在留出组的匹配和客户端在旧题上的回归。检查错误提议、漏识别和耗时，尤其留意样本量和实际独立组数。候选权重只写入新目录，不会部署到游戏。
