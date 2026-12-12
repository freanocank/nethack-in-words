# 中文指令的 CPU 编码器实验

**输入一句中文，输出一个动作建议。** 例如「往左下走两格」对应 `{"op":"move","direction":"sw","count":2}`。范围为 20 个动作和拒答，次数为 1 至 5。推理只读文本和本地权重，没有接入游戏控制器。

## 2026-12-12 的实验

在 M5 Pro 上，用同一批 1,342 条合成指令各训练 8 轮。先确定超参数、规则和分类阈值，再用 114 条留出样本评估。下表中的「完整匹配」要求动作、物品原文、方向和次数等所有字段与期望一致，含应拒答样本。热推理时延以毫秒计。

| 训练范围 | 附加校验 | 完整匹配 | 有效指令正确 | 有效指令误拒 | 有效指令错提 | 应拒答正确 | P50 / P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 任务头 | 关 | 97/114 | 79/90 | 6 | 5 | 18/24 | 5.64 / 8.69 |
| 任务头 | 开 | 99/114 | 75/90 | 11 | 4 | 24/24 | 5.47 / 8.72 |
| 任务头与末两层 | 关 | 98/114 | 79/90 | 6 | 5 | 19/24 | 5.27 / 8.33 |
| 任务头与末两层 | 开 | 98/114 | 74/90 | 11 | 5 | 24/24 | 5.35 / 7.88 |

两组在需要物品的 24 条指令中都完整答对 19 条。「灌一瓶治疗药水」只提取出「药水」，「脱下手套！」提取成「套」。两者都可能改变物品选择。附加校验也会误拒「站着不动等三轮」等明确要求。24 条应拒答样本全部拒答仍不足以保证实战可靠性。若让人类玩家使用，需核对目标和游戏状态，保留操作确认。

- 基座为 [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42)。去掉池化层、增加任务头后共 117,517,847 个参数。两组分别训练 11,927 和 3,560,855 个参数。两线程 CPU 实测耗时约 4.51 和 10.23 秒，包含本地权重加载和训练数据编码。
- 动作分类用末层按注意力掩码平均池化的表示。物品提取用第 10 和第 12 层的逐词元表示，分别预测起点与终点，再复制输入子串。360 个带目标的训练样本中，355 个与词元边界对齐，其余 5 个仅参加动作分类训练。方向和次数均由规则从文本提取。
- 两组都做结构校验。附加校验还会拒绝最高类别概率低于 0.60 的预测、否定或复合意图以及部分与动作缺乏对应词的请求。此阈值没有经过置信度校准。
- 输入样本用种子 1205 控制批次顺序，批大小 32，AdamW。任务头学习率 0.002，末两层微调学习率 0.00005。训练集和测试集 SHA-256 分别为 `f4d5bcbb034bc2c0e2ca774fe6eb44374b673d4d40d427a660689737bf42b744`、`55cdd57532008bfc7b2e5ecf806c620837d84e65a3d14cc4791cdc8b72643d9c`。
- 单线程推理，预热 10 次。每句各跑一次关闭和开启附加校验的完整推理，按此顺序计时。包含分词、CPU 前向、字段提取和相应校验，不含进程启动、加载、网络、界面与游戏。耗时受其他负载影响，微小差异不宜解读为性能优势。

## 从项目根目录复跑

实验依赖独立于游戏客户端。示例使用 Python 3.14 和本地已有的基座快照。默认从 Hugging Face 的用户缓存读取上述版本，可将 `--base` 指向包含配置、分词器和 `model.safetensors` 的本地目录。训练和评估都不会自动联网下载，重跑会覆盖相应输出。

```sh
python3 -m venv .local/encoder/venv
source .local/encoder/venv/bin/activate
python -m pip install -r experiments/encoder/requirements.txt
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
python -m experiments.pilot
python -m experiments.encoder.train
python -m experiments.encoder.evaluate
python -m unittest experiments.encoder.test_encoder
```

结果写入 `.local/encoder/`。每组的 `.safetensors` 文件只保存任务头和末两层，使用时仍需基座。`frozen.json` 与 `tuned.json` 保存训练参数和校验和。`metrics.json` 保存评估汇总。`*.predictions.jsonl` 逐条给出输入、标签、预测和耗时。

```python
import torch
from experiments.encoder.model import load_predictor

torch.set_num_threads(1)
predict = load_predictor(".local/encoder/frozen.safetensors")
print(predict("看看背包"))
```
