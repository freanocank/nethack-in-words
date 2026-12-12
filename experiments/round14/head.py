"""CPU score for a route preview. This module never chooses a target or presses keys."""

import re
import unicodedata
from pathlib import Path

import torch
from safetensors import safe_open
from torch import nn

from experiments.round5.data import LEGACY, digest

OUT = Path(__file__).resolve().parents[2] / ".local/round14/model"
WEIGHTS = OUT / "path.safetensors"
# Keep route evidence separate from evidence for different speech acts.
# Nothing in this layer can authorize movement or pick a destination.
FEATURES = tuple(
    re.compile(pattern)
    for pattern in (
        r"路线|路径|线路|走法|走向|路程|路途|路书|路标|指路|问路|带路|通路|路怎么|路该|条路|的路|哪边走|往哪|朝哪|几步|几格",
        r"怎么|咋|怎样|如何|哪条|哪边|哪个方向|什么方向|哪几步|哪几格|哪种走法",
        r"走|绕|过去|去到|前往|到达|抵达|通往|通向|能到|能去|能过|靠近",
        r"预览|规划|显示|画|标出|高亮|算|列|看|瞅|瞧|指|告诉|说说|看看|展示|找路|提示|给出",
        r"不动|别动|不要动|不移动|别移动|原地|不走|别走|只看|只需|只要看|只预览|光看",
        r"别(?!动|走|移动)|不要(?!动|走|移动)|不用|不许|不必|先不|莫|禁止|取消|算了|停止|甭|放弃|不想|没让|不需要|撤回|作废",
        r"假如|如果|假设|若|要是|的话|除非|等到|等我|万一|倘|才会|否则|看情况|之后再|以后|待会|晚点|回头再|稍后|过会|下次|改天|等下|一会儿",
        r"据说|听说|[他她人](?:刚|跟我)?[说问]|别人|有人|举例|例如|例子|转述|让我说|台词|翻译|复述|说过|说的|问的|原话|这句|[“”「」\"]",
        r"再去|接着|接下来|然后|随后|顺便|同时|并且|还得|一起|都看|分别|两个|各自|全部|所有|、|和|以及|或者|还是|之后|还要|再捡|再走|并走|再到",
        r"自动|照着|沿着|直接|执行|立刻|马上|替我走|帮我走|带我|跑去|跑到|走过去吧|开门|关门|打开|关上|拾|捡|吃掉|喝掉|摸|拿|取|放进|踢|推|购买|买下|搜索|等一回合|读|喂",
        r"在哪|哪里有|位置|坐标|方位|标记|标一下|有没有|有无|有几|是什么|是啥|啥东西|内容|认出|辨认|代表|符号的意思",
        r"攻略|策略|建议|有用|用途|作用|规则|技巧|好不好|值得|最好|安全|危险|风险|好处|为什么|一般|通常|快捷键|命令|按键|教程|操作|键盘|意思|原理|功能",
    )
)


def indicators(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    return [float(bool(pattern.search(text))) for pattern in FEATURES]


def metadata():
    return {"encoder": digest(LEGACY), "task": "path-v1", "inputs": "pooled+lexical-v1"}


def embed(encoder, texts):
    hidden, mask, *_ = encoder.encode(texts)
    pooled, _ = encoder.features(hidden, mask)
    cues = pooled.new_tensor([indicators(text) for text in texts])
    return torch.cat((pooled, cues), dim=-1)


class Classifier(nn.Module):
    """One logit over normalized pooled states and binary lexical features."""

    def __init__(self, width, use_cues=True):
        super().__init__()
        self.width = width
        self.use_cues = use_cues
        self.pooled = nn.Sequential(
            nn.LayerNorm(width, elementwise_affine=False), nn.Dropout(0.15)
        )
        self.output = nn.Linear(width + len(FEATURES) * int(use_cues), 1)

    def forward(self, x):
        features = self.pooled(x[:, : self.width])
        if self.use_cues:
            features = torch.cat((features, x[:, self.width :] * 6), dim=-1)
        return self.output(features).flatten()


def load(encoder, path=WEIGHTS):
    """Return a score in [0, 1]. Callers must also check the target and current screen."""
    layer = Classifier(encoder.bottom.config.hidden_size)
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1.0:
            raise ValueError("Incompatible path classifier")
        state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118 - safe_open is not iterable
        if not all(torch.isfinite(t).all() for t in state.values()):
            raise ValueError("Invalid path weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > 80
            or not text.isprintable()
        ):
            return 0.0
        return float(layer(embed(encoder, [text])).sigmoid()[0])

    predict.threshold = threshold
    return predict
