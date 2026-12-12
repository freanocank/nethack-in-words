"""CPU-only, read-only map locator. Predict a class, never coordinates or keys."""

import re
import unicodedata
from pathlib import Path

import torch
from safetensors import safe_open
from torch import nn

from experiments.round5.data import LEGACY, digest

OUT = Path(__file__).resolve().parents[2] / ".local/round13/model"
WEIGHTS = OUT / "locate.safetensors"
TARGETS = ("down", "up", "pet", "gold", "plus", "food", "potion", "fountain", "trap")
LABELS = (*TARGETS, "stop")
MAX_LEN = 80

# These are lexical observations, not an inventory of actual map cells. Two
# matches give separate bits. Identifying the real object is not this head's job.
_PATTERNS = (
    r">|大于号|右尖括号|下(?:楼|行|层|一层|去|一关|一级)|(?:往|朝|向)下(?:走|通|去|爬)?的?(?:楼?梯|台阶|阶梯|出口)|深一层|楼下|(?:往|到)(?:地城)?深处",
    r"<|小于号|左尖括号|楼上|原路返回|下来的楼梯|往地面|上(?:楼|行|层|一层|去|一关|一级)|(?:往|朝|向)上(?:走|通|去|爬)?的?(?:楼?梯|台阶|阶梯|出口)|回(?:去|程)的(?:楼?梯|台阶)",
    r"宠物|爱宠|跟宠|跟班|同伴|伙伴|随从|跟着我|跟在我|我带的那只|我养的|陪着我|小动物|高亮的那只|[猫狗犬]|小马",
    r"\$|美元|美金|金币|金块|金子|金钱|一堆金|钱|硬币|铜板",
    r"\+|加号|十字|(?<!送)门(?!户)|法术书|魔法书",
    r"%|百分号|食物|吃的|能吃|口粮|干粮|粮食|食品|食材|吃食|伙食|尸体|尸首|尸骸|遗体",
    r"叹号|!(?=[在图有标能的都哪藏所离符和「”」])|(?<=符号)!|药水|药剂|药瓶|瓶子|药液|药罐|(?<=找)!",
    r"\{|花括号|大括号|喷泉|水池|水槽|水盆|水龙头|洗手池|洗手台|水源|泉水|饮水|喝水",
    r"\^|尖号|尖帽|脱字符|帽子符|插入符|陷阱|机关|陷坑|地坑|传送门|传送点|传送阵",
)
_CUES = (
    r"在哪|在哪里|何处|哪儿|哪一?边|哪一?格|哪块|哪个位置|哪处|哪一?个方向|哪头|哪去了|哪一?带|哪一?个点|哪一?个地方|跑哪|哪一?侧|往哪|哪一?块|哪里|哪了|几格|坐标|方位|位置",
    r"亮出来|标出|标记|标上|标一|标下|圈|高亮|指出|指给|指一|指下|指个|指明|定位|找|寻|搜寻|点亮|亮出|显示|标注|划出",
    r"有没|有没有|有.{1,10}吗|有.{1,8}么|能看到|看得到|能见到|可见|还剩|找得到|能找到|有看到|有看见|能看见|有看到",
    r"地图|画面|地上|地面|屏幕|图里|图上|附近|周边|周围|这层|这一层|地城|身边|房间|边上|眼前|这里|视野|视线|探索过|看得见",
    r"东(?!西)|(?<!东)西|南|北|左|右|[上下][面方边侧]|远处|前方|最近|最远|距离|离我|身后|附近|旁边",
    r"是啥|什么|具体是|是谁|是不是|是什么|是个|长什么样|哪一?种|品种|认认|识别|分辨|远看|瞅瞅这|看清|辨认|盯着|还是",
    r"不(?!见|清|到|出|着|了|知道|记得|能|是在)|别(?!的)|无需|勿|甭|取消|算了|撤销|放弃|禁止|没说|没让|打错|撤回|说错",
    r"如果|假设|假如|的话|一旦|若|要是|万一|等到|等会|过会|待会|稍后|以后|之前(?!下来的楼梯)|之后|除非|明天|下回合|再说|碰到.{0,6}就",
    r"转述|原话|台词|举例|例子|例如|说过|说的|听说|[他她人]说|别人|有人|翻译|复述|引用|输入|复制|照着|[“「].{3,}[”」]",
    r"然后|随后|接着|顺便|同时|一起|还要|再去|分别|以及|也要|和|或者|还是|、|完了|之后|顺手|并且|再往",
    r"背包|包里|物品栏|行囊|随身|身上|装备|钱包|账单|余额|口袋|麻袋|背囊|箱子|背着|脚下|带了|库存|拿着|手里|口粮还剩",
    r"怎么|如何|该不该|是不是该|是否要|应该|该先|你建议|建议|攻略|有什么用|有用|用法|作用|含义|代表|为什么|为何|为啥|规则|能不能吃|危险|安全吗|值得|按键|快捷键|意思|优先",
    r"走到|跑到|过去|前往|去找|去拿|移动|带我去|赶去|去到|出发|走近|靠近|前进|靠过去|跑去|赶到|走近|离开|走几步|退后|挪|穿过|绕开|走一步",
    r"踢|打开|开门|关门|关上|捡|拿起|拾|丢|扔|放进|取出|购买|开锁|喝掉|喝下|吃掉|吃下|阅读|读一下|喂|检查|等待|搜索|解除|拆|穿上|脱下|爬上|爬下|跳",
    r"多少|数量|几个|几枚|几瓶|几份|重量|价值|价格|颜色|名字|属性|状态|生命|受伤|鉴定|隐藏|密门|暗门|没发现|未探|探测|排查|未知|还没见过",
)
_NOUN = tuple(re.compile(x) for x in _PATTERNS)
_CONTEXT = tuple(re.compile(x) for x in _CUES)
N_FEATURES = len(_NOUN) + len(_CONTEXT) + 2


def _clean(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def hints(text):
    """Return possible target names. A match alone does not mean 'locate'."""
    line = _clean(text)
    return tuple(label for label, p in zip(TARGETS, _NOUN) if p.search(line))


def indicators(text):
    line = _clean(text)
    seen = [float(bool(p.search(line))) for p in _NOUN]
    count = sum(seen)
    return (
        seen
        + [float(count == 0), float(count > 1)]
        + [float(bool(p.search(line))) for p in _CONTEXT]
    )


def metadata():
    return {
        "encoder": digest(LEGACY),
        "task": "locate-v1",
        "labels": ",".join(LABELS),
        "inputs": "pooled-008+evidence-v1",
    }


def embed(encoder, texts):
    hidden, mask, *_ = encoder.encode(texts)
    pooled, _ = encoder.features(hidden, mask)
    return torch.cat(
        (pooled, pooled.new_tensor([indicators(line) for line in texts])), dim=1
    )


class Locator(nn.Module):
    """Separate locating intent from object identity, sharing one encoder pass."""

    def __init__(self, width, cues=True, scale=0.08):
        super().__init__()
        self.width = width
        self.scale = scale if cues else 1.0
        self.cues = cues
        self.features = nn.Sequential(
            nn.LayerNorm(width, elementwise_affine=False), nn.Dropout(0.20)
        )
        self.intent = nn.Linear(width + (len(_CONTEXT) + 2 if cues else 0), 1)
        self.object = nn.Linear(width + (len(_NOUN) if cues else 0), len(TARGETS))

    def forward(self, x):
        pooled = self.features(x[:, : self.width]) * self.scale
        see, kind = pooled, pooled
        if self.cues:
            nouns, context = x[:, self.width :].split(
                [len(_NOUN), len(_CONTEXT) + 2], dim=1
            )
            see = torch.cat((pooled, context * 8), dim=1)
            kind = torch.cat((pooled, nouns * 10), dim=1)
        return self.intent(see).flatten(), self.object(kind)

    def probabilities(self, x):
        intent, kind = self(x)
        locate = intent.sigmoid().unsqueeze(1)
        return torch.cat((locate * kind.softmax(dim=1), 1 - locate), dim=1)


def load(encoder, path=WEIGHTS):
    """Return (top label, joint confidence). The caller must check the threshold."""
    model = Locator(encoder.bottom.config.hidden_size)
    with safe_open(path, framework="pt", device="cpu") as f:
        config = f.metadata() or {}
        threshold = float(config.pop("threshold", "nan"))
        if metadata() != config or not 0.5 <= threshold <= 1.0:
            raise ValueError("Incompatible map locator")
        names = f.keys()
        state = {k: f.get_tensor(k) for k in names}
        if not all(torch.isfinite(v).all() for v in state.values()):
            raise ValueError("Nonfinite map locator weights")
    model.load_state_dict(state)
    model.eval()

    @torch.inference_mode()
    def predict(text):
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > MAX_LEN
            or not text.isprintable()
        ):
            return "stop", 1.0
        confidence, index = model.probabilities(embed(encoder, [text]))[0].max(0)
        return LABELS[int(index)], float(confidence)

    predict.threshold = threshold
    return predict
