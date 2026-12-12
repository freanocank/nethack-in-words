# 在游戏里问原版按键

键位卡片是可选实验。正常启动器保持原来的操作方式。完成[项目安装](../../README_ZH.md)后，在项目目录运行以下命令，可以用独立存档试用。

```sh
python3 -B server.py --key-help --door-review --no-ai --fast-tty --profile .local/key-help --port 18790 --open
```

问「开右边的门按什么键」，会显示 `o`，接着是向右的 `l`。原版要等方向提示出现再选方向。点「填入例句」只把「打开右边的门」写进输入框。你可以改写、按 Esc 清空，或按回车提交。问「游戏存档快捷键」会显示大写 `S`。这两次提问和填入草稿已在独立 Chrome 游戏中验证，角色一直处于第 1 回合，提问日志中均无游戏按键。

目前覆盖查看背包、查看脚下、远看、搜索、等待、拾取、放下、进食、上下楼、存档、开关门和移动。只解释本项目使用的默认终端布局。例句不保证符合当前地图或物品状态。

## 暂未默认开启的原因

[三组首测](first.json)每组各有 80 个键位问题和 80 条反例。每个场景使用引入该组输入的 Git 版本。只有动作、方向、显示的按键顺序全部正确才算答对。错误提示是显示了不合适的卡片，不代表执行了动作。旧版没有键位卡片，下表另列模拟终端截获的旧版发键尝试，包含读背包等操作。

| 题组和版本 | 答对 | 答错 | 漏答 | 反例显示卡片 | 旧版提问尝试发键 |
|---|---:|---:|---:|---:|---:|
| blind · 2cb9075 | 60 | 3 | 17 | 17 | 2 |
| desk · 94e598b | 51 | 4 | 25 | 19 | 0 |
| field · b86a15d | 67 | 2 | 11 | 18 | 2 |

启用实验后，三组问题都没有发键、建立待确认操作或调用模型。关闭通用模型结果相同。最后一组仍有 2 个错误答案和 18 条多余卡片。5,771 条历史输入中，30 条预测发生变化，其中 3 条原标为不执行、6 条原标为路线查询的输入改为帮助。另对 3,020 条较晚样本筛查，12 条匹配帮助，均没有原任务的正例目标。详情见[检查摘要](checks.json)。

使用原版 `&` 功能独立核对 13 个动作键与 8 个方向键。快速终端 8 局、普通终端 2 局，覆盖两个角色。210 次原版按键查询均匹配，前后回合和地图未变。这里只验证游戏给出的按键含义。

## 复验

两种终端的核验只需要已安装的原版游戏。重放首测需要[上轮](../round24/README.md)实验权重、Git 历史和新的输出目录。

```sh
NH_FAST_TTY=1 python3 -B -m experiments.round25.bindings --games 8
NH_FAST_TTY=0 python3 -B -m experiments.round25.bindings --games 2
py=.local/encoder/venv/bin/python
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
"$py" -B -m experiments.round25.evaluate --output .local/round25/check
"$py" -B -m experiments.round25.snapshots
"$py" -B -m experiments.round25.history
```
