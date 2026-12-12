"""Offline intent score for one map inspection. No location, game state or execution."""

import re
import unicodedata
from pathlib import Path

import torch
from safetensors import safe_open
from torch import nn

from experiments.round5.data import LEGACY, digest

OUT = Path(__file__).resolve().parents[2] / ".local/round11/model"
WEIGHTS = OUT / "glance.safetensors"
# Features supply evidence, not decisions. Some questions include negatives,
# alternatives or prices, so keep these separate from cancellation and advice.
FEATURES = tuple(
    re.compile(pattern)
    for pattern in (
        r"看|瞧|瞅|识别|认|辨|观察|查看|查清|分清|检查|端详|打量|确定|搞清|弄清|解释|显示",
        r"什么|啥|谁|哪种|哪一|哪类|多少|是个|是不是|有几|到底|怎么回事|长相|样子",
        r"房门|门|书|钱|金币|金子|一堆|金块|小狗|小猫|猫咪|狗狗|还是",
        r"地图|屏幕|画面|这格|那格|方格|格子|图上|这里|那里|旁边|身旁|附近|相邻|贴着|角色",
        r"左|右|东(?!西)|西(?!瓜)|南|北|上方|下方|上边|下边|[上下]面|[上下]一格",
        r"宠物|跟班|伙伴|同伴|跟着|随从|带的|养的|高亮|伴侣",
        r"[+$]|加号|十字|美金|美元|钱币符|金钱符",
        r"别(?!的)|不要|不用|不许|不必|先不|莫看|禁止|取消|算了|停止|甭|放弃|不想|没让",
        r"假如|如果|假设|若|要是|的话|除非|只要|等到|万一|倘|才会|否则|之前|以后",
        r"据说|听说|[他她人](?:刚|跟我)?说|别人|有人|举例|例如|例子|转述|让我说|台词|翻译|复述|说过|说的|[“”「」\"]",
        r"再去|接着|接下来|然后|随后|顺便|同时|并且|也看|一起|都看|分别|两个|各自|全部|所有|、|和|以及|或者|之后|还要|再捡",
        r"走|移动|前进|去到|赶到|跑|开门|关门|打开|关上|拾|捡|过去|吃|喝|摸|拿|取|放进|踢|推|购买|买下|搜索|等一|读|叫|喂",
        r"怎么(?!回事)|如何|应该|攻略|建议|是否该|有用|用途|作用|规则|技巧|好不好|值得|最好|哪儿|在哪|哪里|含义|代表|通常|一般|快捷键|按键|总是",
        r"隐藏|密门|未探|看不到|背后|底下|下面藏|属性|价值|卖多少|价格|诅咒|状态|陷阱|背包|装备|血量|钱包|等级|名字|名字叫|脚下|周围|好感",
        r"(?:[2-9二两三四五六七八九十]|第[0-9一二两三四五六七八九十])(?:个)?[格步]|远处|尽头|隔着|最[上下左右]",
    )
)


def indicators(text):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    return [float(bool(pattern.search(text))) for pattern in FEATURES]


def metadata():
    return dict(encoder=digest(LEGACY), task="glance-v1", inputs="pooled+lexical-v1")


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
        self.pooled = nn.Sequential(nn.LayerNorm(width, elementwise_affine=False), nn.Dropout(0.15))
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
            raise ValueError("Incompatible glance classifier")
        state = {k: f.get_tensor(k) for k in f.keys()}
        if not all(torch.isfinite(t).all() for t in state.values()):
            raise ValueError("Invalid glance weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not isinstance(text, str) or not text.strip() or len(text) > 80 or not text.isprintable():
            return 0.0
        return float(layer(embed(encoder, [text])).sigmoid()[0])

    predict.threshold = threshold
    return predict
