"""Score edits to a pending pickup. The caller resolves counts and game state."""

import json
import math
import re
from pathlib import Path

from experiments.round15.head import ngrams as character_ngrams
from experiments.round15.head import normalize, valid

OUT = Path(__file__).resolve().parents[2] / ".local/round17/model"
WEIGHTS = OUT / "edit.safetensors"
LIGHT = OUT / "light.json"
VERSION = "pickup-edit-v1"
LABELS = ("stop", "move", "keep", "more", "less")
SCALE = 6
NUMBER = re.compile(r"[0-9零〇一二两三四五六七八九十百千万]+")
# Shared binary inputs. None of the indicators can override a prediction.
CUES = tuple(
    re.compile(p)
    for p in (
        r"拿|取|捡|拣|拾|带|捞|收|要|捎|揣|装",
        r"改|换|调|变|算|定|设|数量|数目|总数|合计|共|总共|加起来|凑够",
        r"只|光|仅|就|够|行了|好了|定了|而已",
        r"成#|到#|为#|至#|按#|共#|总计#",
        r"剩|留|余|存下|不[拿捡带拾动取要]|放着|别动",
        r"地上|原地|地面|脚下|这格|脚边|地板|原处|那里",
        r"多(?!少)|追加|加(?!起)|增|另|补|额外|再[拿取捡拣拾带收要捎来]|还要",
        r"少(?!量)|减|扣|降|缩|去掉|去除|刨掉",
        r"[加减增降缩]到|[加减]至|[增减]为|[增减][加少]到",
        r"别(?!的)|不(?!对)|没|莫|勿|停|缓|甭|算了|取消|撤|免了|作废|放弃|禁止|反悔|打住",
        r"[?？吗么呢啥哪咋]|能否|是否|如何|怎样|该|为何|行不行|好不好|可否|问|多少|会不会|能不能|够不够|合适|建议|真要|要不要",
        r"可能|也许|大概|大约|或许|差不多|左右|约|上下|几|半|多一点|随便|随意|起码|至少|至多|最多|最少|以上|以内|以外|以下|超过|不到|将近|估计|看情况|第#|每",
        r"要是|假|倘|如果|除非|万一|才|等|再说|到时|之后|的话|过会|下次|稍|晚点|待会|以后|回头|明天|下回|有空",
        r"说(?!错)|听|讲|别人|[他她]们?|队友|有人|叫我|让我|台词|转述|复述|引用|告诉|原话|疑问|写|打字|这句|翻译|例子|举例|[“”‘’「」\"]",
        r"刚才|刚刚|先前|之前|已经|上次|原本|原来|昨天|过了|[拿捡拣拾带要收留]了|[拿捡拣拾带收]过|本来|曾经|有#",
        r"然后|再去|再[看搜走丢扔开关存吃喝读用]|接着|顺便|同时|并|还有|以及|一块|一起|又|还是|或者?|[;；、]|要么",
        r"看|查|列出|解释|说明|显示|提示|示范|演示|预览|模拟|打算|考虑|研究|计划|想知道|找|数数",
        r"放回|放下|扔|丢|弃|拿出|取出|掏出|背包|包里|箱里|身上|手里|给他|送|交|买|卖|穿|戴|用|吃|喝|读|搜|休息|等待|存档|开门|关门|回合|步|向[上下左右东西南北]|旁边|远处",
    )
)


def masked(text):
    # The value and its range do not belong to the direction classifier.
    return NUMBER.sub("#", normalize(text))


def cues(clean):
    return [int(bool(p.search(clean))) for p in CUES]


def ngrams(text, use_cues=True):
    clean = masked(text)
    grams = character_ngrams(clean, False)
    if use_cues:
        grams.extend(f"cue:{i}" for i, bit in enumerate(cues(clean)) if bit)
    return grams


def load_light(path=LIGHT):
    """Load a standard-library softmax model. Reject stop or low confidence outside."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    threshold, bias, weights = doc["threshold"], doc["bias"], doc["weights"]
    use_cues = doc["use_cues"]

    def vector(row):
        return (
            isinstance(row, list)
            and len(row) == len(LABELS)
            and all(type(v) in (int, float) and math.isfinite(v) for v in row)
        )

    if (
        doc["version"] != VERSION
        or doc["labels"] != list(LABELS)
        or type(threshold) not in (int, float)
        or not 0.5 <= threshold <= 1
        or type(use_cues) is not bool
        or not vector(bias)
        or not isinstance(weights, dict)
        or not weights
        or not all(vector(row) for row in weights.values())
    ):
        raise ValueError("Incompatible pickup edit character classifier")

    def predict(text):
        if not valid(text):
            return "stop", 0.0
        rows = [weights[g] for g in ngrams(text, use_cues) if g in weights]
        logits = [sum(column) for column in zip(bias, *rows)]
        top = max(logits)
        return LABELS[logits.index(top)], 1.0 / sum(math.exp(v - top) for v in logits)

    predict.threshold = threshold
    predict.use_cues = use_cues
    return predict


def metadata():
    from experiments.round5.data import LEGACY, digest

    return {
        "task": VERSION,
        "labels": ",".join(LABELS),
        "encoder": digest(LEGACY),
        "inputs": "masked-pooled+lexical-v1",
    }


def embed(encoder, texts):
    import torch

    clean = [masked(t) for t in texts]
    hidden, mask, *_ = encoder.encode(clean)
    pooled, _ = encoder.features(hidden, mask)
    features = torch.nn.functional.layer_norm(pooled, (pooled.shape[-1],))
    flags = features.new_tensor([cues(t) for t in clean])
    return torch.cat([features, flags * SCALE], dim=1)


def load(encoder, path=WEIGHTS):
    """Same interface as load_light, using an existing frozen CPU encoder."""
    import torch
    from safetensors import safe_open

    layer = torch.nn.Linear(encoder.bottom.config.hidden_size + len(CUES), len(LABELS))
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1:
            raise ValueError("Incompatible pickup edit MiniLM classifier")
        state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118
        if not all(torch.isfinite(t).all() for t in state.values()):
            raise ValueError("Invalid pickup edit weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not valid(text):
            return "stop", 0.0
        prob, idx = layer(embed(encoder, [text]))[0].softmax(0).max(0)
        return LABELS[int(idx)], float(prob)

    predict.threshold = threshold
    return predict
