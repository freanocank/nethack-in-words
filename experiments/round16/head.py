"""Binary intent scores for a named pickup. Never infer an item or quantity."""

import json
import math
import re
from pathlib import Path

from experiments.round15.head import ngrams as character_ngrams
from experiments.round15.head import normalize, valid

OUT = Path(__file__).resolve().parents[2] / ".local/round16/model"
WEIGHTS = OUT / "pickup.safetensors"
LIGHT = OUT / "light.json"
VERSION = "named-pickup-v1"
SCALE = 6

# The character and encoder scorers see the same indicators. These cues
# describe the request, not the set of possible objects on any given map.
CUES = tuple(
    re.compile(p)
    for p in (
        r"捡|拣|拾|捞起|捞走|捞上来|捞回",
        r"脚下|脚底|脚边|脚旁|脚跟|地面|地板|地上|地里|脚踩|这(?:一)?格|原地|这里|这儿",
        r"带上|带走|拿走|拿起|拿上|拿来|拿回|收下|收起|收走|收了|收好|收回|揣上|捎上|捎走|带回|归我|带着|取走",
        r"(?:装|收|放|扔|塞|揣|拢|纳|丢|拿|放回|送)(?:进|到|入|回|在)(?:我|我的)?(?:背包|行囊|口袋|包|包裹|身上|物品栏|背囊)",
        r"仅|只|就要|单独|优先",
        r"把|将|给我|帮我|请|麻烦|想要|我要|我想|替我|我来",
        r"[一二三四五六七八九十两0-9]+[瓶个件颗张双枚根份块朵片把本袋支盏只条]|[这那][瓶个件颗张双枚根份块朵片把本袋支盏只条]",
        r"别(?!的)|不(?:要|许|能|必|准|用|行|想|会|[拾捡拣拿取收装带碰动])|莫|勿|禁止|没(?:有|叫|让|说|想)|甭|免了|不急|且慢|暂缓|算了|反悔|撤回|撤销|取消|放弃|作废|暂停|停手",
        r"什么|了吗|吗|么|呢|为啥|啥|怎么|如何|怎样|哪|为何|应该|该不该|行不行|能否|是否|可不可以|能不能|好不好|可否|请问|建议|值不值|会不会|有没有|咋|会怎样|[?？]",
        r"要是|倘|除非|才[捡拾]|如果|假设|假如|假若|假想|万一|等我|等到|等会|等下|先等|待会|回头再|以后|将来|的话|再说|稍后|晚点|有空|下次|明天|之后再|过会",
        r"告诉|解释|查查|检查|看一|看看|只看|显示|列出|演示|查询|介绍|说明|预览|路线|标出|看下|想知道|提示|附近|远处|远看|左边|右边|边上|朝[东西南北]|过去|走到|向[上下左右]",
        r"[他她][说让叫]|(?:叫|要求|嘱咐|让)我|有人|别人|队友|听说|台词|转述|复述|翻译|举例|例子|这句话|打字|引用|原话|示例|提到|说过|刚才|已经|刚刚|刚捡|过了|捡过|[“”「」\"]",
        r"然后|同时|还要|顺便|和|以及|还有|连同|也把|并[且捡拿拾收用]|一起|一块儿|另外|或|还是|二选一|再[拿拾捡拣用吃喝交开]|接着|之后|紧接|随后|[、;；]|[，,]再",
        r"零|[几半些多]|若干|一两|一小|全部|都要|所有|随便|随意|任意|各种|第[一二三\d]|一部分|一把抓|剩下|改成|改为|不对|说错|换成|分开|各[拿拾捡一二两]",
        r"地上放|放下|扔|丢|抛|取出|拿出|掏出|背包里[的有]|包中|袋里|身上的|手上的|装备|使用|鉴定|扔掉|拿在|戴上|穿[上好]|脱下|丢在|扔到|放在|放到地|放回地|[塞放装]进箱|打开|递给|交给|买|卖|吃|喝|读|搜索|等待|存档",
        r"那[个件样些]|这[个件样些]|东西|物品$|物件|它|相同的|一样的|刚才的|这一堆|这一摊|随便一件|拿点|捡点|收点",
    )
)


def cues(text):
    clean = normalize(text)
    return [int(bool(pattern.search(clean))) for pattern in CUES]


def ngrams(text, use_cues=True):
    grams = character_ngrams(text, False)
    if use_cues:
        grams.extend(f"cue:{i}" for i, flag in enumerate(cues(text)) if flag)
    return grams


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
        or not isinstance(weights, dict)
        or not all(math.isfinite(w) for w in weights.values())
    ):
        raise ValueError("Incompatible named pickup character classifier")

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
    return torch.cat([features, flags * SCALE], dim=1)


def load(encoder, path=WEIGHTS):
    """Frozen MiniLM with one linear logit and the same optional lexical indicators."""
    import torch
    from safetensors import safe_open

    layer = torch.nn.Linear(encoder.bottom.config.hidden_size + len(CUES), 1)
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1.0:
            raise ValueError("Incompatible named pickup MiniLM classifier")
        state = {k: f.get_tensor(k) for k in f.keys()}  # noqa: SIM118 - safe_open is not iterable
        if not all(torch.isfinite(t).all() for t in state.values()):
            raise ValueError("Invalid named pickup weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        if not valid(text):
            return 0.0
        return float(layer(embed(encoder, [text])).sigmoid()[0, 0])

    predict.threshold = threshold
    return predict
