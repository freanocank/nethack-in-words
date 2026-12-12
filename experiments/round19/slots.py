"""Jointly score abstention and every (quantity position, edit role) pair.

The model cannot see numbers. Only the caller has the scene and may interpret
the selected value, check the reference quantities or create a proposal.
"""

import json
import math
import re
from pathlib import Path

import ground_dialogue as gd

OUT = Path(__file__).resolve().parents[2] / ".local/round19/model"
WEIGHTS = OUT / "slots.safetensors"
LIGHT = OUT / "light.json"
VERSION = "pickup-slots-v1"
ROLES = ("move", "keep", "more", "less")
LIMIT = 3
SCALE = 5
STOP = (-1, "stop", 1.0)


def masked(text):
    """Keep the unit. Even incidental matches like 一 in 一下 consume a slot."""
    if not isinstance(text, str):
        return ""
    clean = gd.clean(text)
    if "#" in clean or "@" in clean:
        return ""
    return gd.QUANTITY.sub(lambda m: "#" + m[0][len(m[1]) :], clean)


def positions(s):
    return [m.start() for m in re.finditer("#", s)]


def mark(s, index):
    return s[:index] + "@" + s[index + 1 :]


# Features for competing hypotheses, never an acceptance rule. The plain
# character baseline sees the same marked text without these feature families.
GLOBAL = tuple(
    re.compile(p)
    for p in (
        r"[?吗么呢啥哪怎谁]|是否|可否|能否|好不好|该不该|行不行|会不会|能不能|问|建议|觉得|为啥|如何|要不要|要不|还是#",
        r"如果|假如|假设|要是|除非|倘若|万#|只要能|的话|能装|才拿|才捡|看情况",
        r"至少|至多|最多|最少|大概|大约|左右|差不多|随便|可能|没想|没决定|犹豫|等我|考虑|起码|以上|以内|上下|或|任选|二选",
        r"取消|撤销|作废|不捡了|不拿了|不要了|停|先别|别动|等等|等下|待会|稍后|晚点|以后|下回|下次|过会|回头|还没|算了$",
        r"他说|她说|听说|有人|别人|叫我|让我|建议|原话|翻译|转述|复述|例如|举例|例子|说过|写着|提示|[「“」”]",
        r"然后|之后|顺便|同时|接着|并且|再去|再把|还要|另外还|存档|吃|喝|休息|搜索|开门|关门|走路|扔|放回|丢|卖|买|交给|送给|转身",
        r"箱|袋|兜里|身上|手里|包里|背包|隔壁|门口|楼梯|远处|别处|旁边|左边|右边|那边|楼上|楼下|其他|另#|第#|#号",
        r"看看|查|告诉|说明|解释|显示|查看|核对|知道|演示|试试|想看|数数|确认|记录|记得|好像|听到|刚才是|以前|昨天|当时|上次",
        r"别把|别再|别改|不许|不能|不准|不要改|不想改|没让|不应该|不该|不需要|不要再|禁止|不用改|不要把|不改|不打算",
        r"刚才|刚刚|前面|先前|之前|原先|原来|原定|开始|起初|本来|报的|说的|那#",
        r"改|换|调|其实|现在|最后|实际|最终|这次|还是|不对|才对|口误|更正|说错|报错|算错|太多|不够|太少|嫌多|嫌少",
        r"地上|脚下|脚边|原地|这里|这堆|这格|地面|脚底|剩下的|其余的|全部|总共有",
    )
)
LOCAL = tuple(
    re.compile(p)
    for p in (
        r"(?:改|改成|改为|换成|改到|换为|调整到|调到|加到|加至|减至|减到|降到|增加到|减少到|增至|变成|定为|变为|改用|改作|改填|改设|合计|总数|最后|#共|总共|总计|最终|凑够|凑成|凑到)@",
        r"(?:捡|拣|拿|带|收|拾|取|捎|装|要|拿走|带上|带走|捡走|捡起|拾取|收下|拿上|捡上|取走|带回|按|就|只|选|填|是|用)@",
        r"(?:只|改|就|还是|实际|打算|现在|这次|最终|仅|最后|想|只用|总共|#共|改为|改成|决定|重新|干脆)[^#,]{0,4}@",
        r"(?:剩|留|留下|留在|留着|留出|保留|剩下|躺着|放着|留有|剩余|剩着|还得有|还要有|除去|除了|除开)(?:在?地上|脚下|原地)?@",
        r"@.{0,4}(?:留在|留着|别捡|不拿|别拿|别动|不要动|不动|不捡|放在原地|放着|别碰)",
        r"(?:再|多|另|额外|还要|追加|还得|再多|再另|另外)(?:给我|帮我)?(?:取|补|拿|捡|收|带|装|捎|要|来|拾|拣|拎|捞|拿走|带走|带上|捎上|拿上|加|添|带回|捡走|抓|拿起)?@",
        r"(?:加|添|加上|多拿|多带|捡多|拿多|增加|加捡|补|补上|再添|再加|往上调|上调|追加|多取|再多|另取|多捡|添上|增加了)@",
        r"(?:减|减去|减掉|减少|少|扣|扣除|扣掉|刨掉|去掉|少拿|少取|少捡|少带|少装|少要|少收|少拿走|少带上|少捡走|捡少|拿少|下调|往下调|去掉|缩减|少带走)@",
        r"@[^#,]{0,4}(?:就行|才对|足够|够|合适|正好|即可|就成|就好|好了|算|来|为准|对了|走|带上|归我|收下)",
        r"@[^#,]{0,5}(?:太|多了|少了|不够|多啦|嫌|算了|不要了|算错|不合适|改|换|说错|报错|不对|不算|打错|手滑|错了|不要|作废|不想|留多|省省|算多)",
        r"(?:刚才|刚说|刚刚|之前|原先|先前|原来|原定|本来|起初|开始|前面|报了|说的是|说的|说过|以前|上次|已经|从|比|按原|当时|先说|那)[^#,]{0,6}@",
        r"(?:地上|脚下|这儿|这里|这格|脚边|这堆|地面上|共有|总共有|有|那堆|这|这批|这组)@",
        r"@[^#,]{0,4}(?:里|中|当中|里头|里面|当中|之中|总共|基础|以外|之外|上面|当时|是刚才|是原来|是之前)",
        r"@(?:下|会|遍|次|格|层|步|堆|共|起|共|点|回|样|边|直|口|组|场|半|分之|个劲)",
        r"@(?:个|份|根|件|枚|只|盏|块|条|颗|瓶|张|支|卷|粒)",
        r"(?:不要|不是|不用|别拿|不拿|不想|不要拿|没说|不必|放弃|别捡|别要|不用拿|取消|别按|别用|不留|别留)[^#,]{0,2}@",
        r"@[^#,]{0,3}(?:都拿|全拿|全捡|都捡|都带|都要|全带|都收|里头|当中)",
        r"(?:地上|原地|脚下|地面|这格|这儿|留|剩)[^#,]{0,6}@",
        r"@.*(?:另|总共|其余|其他|剩下|原地|地上|脚下|这里|脚边)",
        r"@[^#]*$",
        r"^[^#]*@",
    )
)


def cues(marked):
    before, after = marked.split("@")
    local = before.rsplit("#", 1)[-1][-12:] + "@" + after.split("#", 1)[0][:12]
    sentence = marked.replace("@", "#")
    return (
        [int(bool(p.search(sentence))) for p in GLOBAL]
        + [int(bool(p.search(local))) for p in LOCAL[:-2]]
        + [int(bool(p.search(marked))) for p in LOCAL[-2:]]
    )


def grams(marked, use_cues):
    text = "^" + marked + "$"
    features = {text[i : i + n] for n in (1, 2, 3) for i in range(len(text) - n + 1)}
    if use_cues:
        features.update("cue:" + str(i) for i, on in enumerate(cues(marked)) if on)
    return sorted(features)


def decode(logits):
    # Stop is the fixed zero reference logit. Padded candidates never enter here.
    scores = [0.0] + [v for row in logits for v in row]
    top = max(scores)
    if not all(math.isfinite(v) for v in scores):
        raise ValueError("Invalid slot scores")
    label = scores.index(top)
    probability = 1.0 / math.fsum(math.exp(v - top) for v in scores)
    if not label:
        return -1, "stop", probability
    index, role = divmod(label - 1, len(ROLES))
    return index, ROLES[role], probability


def load_light(path=LIGHT):
    doc = json.loads(Path(path).read_bytes())
    threshold, bias, weights = doc["threshold"], doc["bias"], doc["weights"]
    use = doc["use_cues"]

    def vector(a):
        return (
            isinstance(a, list)
            and len(a) == len(ROLES)
            and all(type(v) in (float, int) and math.isfinite(v) for v in a)
        )

    if (
        doc["version"] != VERSION
        or doc["roles"] != list(ROLES)
        or type(threshold) not in (int, float)
        or not 0.5 <= threshold <= 1
        or type(use) is not bool
        or not vector(bias)
        or not isinstance(weights, dict)
        or not weights
        or not all(vector(row) for row in weights.values())
    ):
        raise ValueError("Incompatible slot classifier")

    def predict(text):
        s = masked(text)
        if not 1 <= s.count("#") <= LIMIT:
            return STOP
        scores = []
        for i in positions(s):
            rows = [weights[g] for g in grams(mark(s, i), use) if g in weights]
            scores.append([sum(column) for column in zip(bias, *rows)])
        return decode(scores)

    predict.threshold = float(threshold)
    predict.use_cues = use
    return predict


def metadata():
    from experiments.round5.data import LEGACY, digest

    return {
        "task": VERSION,
        "roles": ",".join(ROLES),
        "encoder": digest(LEGACY),
        "features": "mean+slot+lexical-v1",
    }


def embed(encoder, texts):
    """One frozen encoder call per batch, sentence mean and each mask token."""
    import torch

    strings = [masked(text) for text in texts]
    indices = [positions(s) for s in strings]
    hidden, mask, keep, offsets = encoder.encode(strings)
    pooled, tokens = encoder.features(hidden, mask)
    width = pooled.shape[-1]
    slots = pooled.new_zeros(
        (len(strings), LIMIT, 2 * width + len(GLOBAL) + len(LOCAL))
    )
    for b, (s, positions_b) in enumerate(zip(strings, indices)):
        for j, p in enumerate(positions_b):
            covering = keep[b] & (offsets[b, :, 0] <= p) & (offsets[b, :, 1] > p)
            if not covering.any():
                raise ValueError("Missing mask token")
            slot = tokens[b, covering, -width:].mean(0)
            slots[b, j, :width] = torch.nn.functional.layer_norm(pooled[b], (width,))
            slots[b, j, width : 2 * width] = torch.nn.functional.layer_norm(
                slot, (width,)
            )
            slots[b, j, 2 * width :] = pooled.new_tensor(cues(mark(s, p))) * SCALE
    return slots


def load(encoder, path=WEIGHTS):
    import torch
    from safetensors import safe_open

    width = encoder.bottom.config.hidden_size
    layer = torch.nn.Linear(width * 2 + len(GLOBAL) + len(LOCAL), len(ROLES))
    with safe_open(path, framework="pt", device="cpu") as file:
        meta = file.metadata() or {}
        threshold = float(meta.pop("threshold", "nan"))
        if meta != metadata() or not 0.5 <= threshold <= 1:
            raise ValueError("Incompatible MiniLM slots")
        state = {k: file.get_tensor(k) for k in file.keys()}  # noqa: SIM118 - safe_open is not iterable
        if not all(torch.isfinite(v).all() for v in state.values()):
            raise ValueError("Invalid slot weights")
        layer.load_state_dict(state)
    layer.eval()

    @torch.inference_mode()
    def predict(text):
        n = masked(text).count("#")
        if not 1 <= n <= LIMIT:
            return STOP
        return decode(layer(embed(encoder, [text]))[0, :n].tolist())

    predict.threshold = threshold
    return predict
