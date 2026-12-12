"""Local one-step confirmation scores. No path, game state, or input device access."""

import json
import math
import re
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / ".local/round15/model"
WEIGHTS = OUT / "step.safetensors"
LIGHT = OUT / "light.json"
VERSION = "route-step-v1"

# Shared binary features. The pure character baseline does not receive these.
CUES = tuple(
    re.compile(p)
    for p in (
        r"路线|路径|线路|路程|这条|那条|这路|原路|规划|预览|标的路|指的路|导航|标线|走法|指引|路标|轨迹|路上|按图|照图|刚才的路",
        r"沿着?|按照?|照着?|顺着?|跟着?|依着?|循|根据|遵照",
        r"继续|接着|往下接|接下来|下一[步格]|下一?个格|下一?个方格",
        r"第[一1壹](?:个)?[步格]|头一[步格]|头个格|头步|首[步格]|开头那[步格]",
        r"(?<![\d十百一二三四五六七八九])[一1壹](?:个|小|大|次)?(?:步|格|方格)|单步|仅此一步",
        r"走|迈|跨|挪|前进|移动|行进|动身|踏|执行|落实|推进|进一格|出发|落脚|踩",
        r"就停|只|仅|先|为止|停下|一步就好|限一|就一|单步",
        r"往[东西南北左右]|朝[东西南北左右上下]|向[东西南北左右上下]|往[上下](?!接着|继续)|左[上下]?走|右[上下]?走|东|西|南|北|后退|退后|退一|倒退|回退|转弯|直走|向前|往前|朝前",
        r"[0-9]{2}|[0二两三四五六七八九十百半几多2-9]|一两|一下|一段|一会|一点|几格|再一|一[步格]一[步格]",
        r"自动|走完|走到底|整条|一路|全部|全程|全走|代走|剩下|终点|目的地|一直|直到|直接到|走到头|跑完|不停止|不停|别停|走光|代劳",
        r"不要|不能|先不|别(?!的)|不许|不必|不需要|不用|没让|不想|不走|不[动要执行]|莫|禁止|取消|算了|停掉|撤销|甭|放弃|作废|不准|免了",
        r"吗|么|呢|啥|怎么|如何|怎样|哪|什么|为何|应该|该不该|行不行|能否|是否|可不可以|能不能|好不好|可否|问问|建议|值不值|会不会|有没有|[?？]",
        r"看看|看下|显示|画|看一|预览一下|只看|预览第|预览一|查看|标出|告诉|解释|高亮|演示|模拟|展示|看看|提示|指出|想知道|报下|说明|标记",
        r"如果|假如|假设|倘|要是|万一|等我|等到|先等|之后再|待会|一会儿|以后|的话|稍后|过会|晚点|下次|明天|等下|回头再|有空再",
        r"说过|他说|她说|别人|有人|听说|台词|转述|复述|翻译|示例|例子|原话|这句话|打字|引用|提到|举例|写着|刚才说|说的是|[“”「」\"]",
        r"然后|顺便|再去|接下来再|同时|并且|之后|还要|并[拿捡走]|或者|还是|以及|接着再|再[搜拿走捡挪迈移动]|先搜索|开门|关门|捡|拾|搜索|拿|喝|吃|背包|存档|等待|休息|再来|重复|两次",
    )
)


def valid(text):
    return (
        isinstance(text, str)
        and 0 < len(text) <= 80
        and text.isprintable()
        and bool(text.strip())
    )


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def cues(text):
    clean = normalize(text)
    return [int(bool(p.search(clean))) for p in CUES]


def ngrams(text, use_cues):
    marked = "^" + normalize(text) + "$"
    grams = {marked[i : i + n] for n in (1, 2, 3) for i in range(len(marked) + 1 - n)}
    if use_cues:
        grams.update(f"cue:{i}" for i, bit in enumerate(cues(text)) if bit)
    return sorted(grams)


def load_light(path=LIGHT):
    """Standard library only. Exported cue weights already include any training scale."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    t, b, weights = doc["threshold"], doc["bias"], doc["weights"]
    use_cues = doc["use_cues"]
    if (
        doc["version"] != VERSION
        or not 0.5 <= t <= 1
        or type(use_cues) is not bool
        or not math.isfinite(b)
        or not weights
        or not all(math.isfinite(w) for w in weights.values())
    ):
        raise ValueError("Incompatible one-step character classifier")

    def predict(text):
        if not valid(text):
            return 0.0
        logit = b + sum(weights.get(g, 0.0) for g in ngrams(text, use_cues))
        return 1.0 / (1.0 + math.exp(-max(-60.0, logit)))

    predict.threshold = t
    predict.use_cues = use_cues
    return predict


def metadata():
    from experiments.round5.data import LEGACY, digest

    return {"task": VERSION, "encoder": digest(LEGACY), "inputs": "pooled+lexical-v1"}


def embed(encoder, texts):
    import torch

    hidden, mask, *_ = encoder.encode(texts)
    pooled, _ = encoder.features(hidden, mask)
    features = torch.nn.functional.layer_norm(pooled, (pooled.shape[-1],))
    flags = features.new_tensor([cues(t) for t in texts])
    return torch.cat([features, flags * 6], dim=1)


def load(encoder, path=WEIGHTS):
    """Frozen MiniLM with one linear logit and the same optional lexical indicators."""
    import torch
    from safetensors import safe_open

    layer = torch.nn.Linear(encoder.bottom.config.hidden_size + len(CUES), 1)
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1.0:
            raise ValueError("Incompatible one-step MiniLM classifier")
        state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118 - safe_open is not iterable
        if not all(torch.isfinite(t).all() for t in state.values()):
            raise ValueError("Invalid one-step weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not valid(text):
            return 0.0
        return float(layer(embed(encoder, [text])).sigmoid()[0, 0])

    predict.threshold = threshold
    return predict
