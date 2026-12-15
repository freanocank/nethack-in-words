"""Determine whether the speaker requests an approach. No destination prediction."""

import re
from pathlib import Path

from experiments.binary_head import BinaryHead

OUT = Path(__file__).resolve().parents[2] / ".local/round48/model"
SEED = 48312
PATTERNS = tuple(
    map(
        re.compile,
        (
            r"带我|领我|帮我|请|麻烦|给我|咱|我想|我要",
            r"走|靠|前往|动身|挪|移动|过去|前进|去|抵达|到",
            r"停在|停住|站住|为止|就停|停下|就行|就好",
            r"别|不|没|无须|免了|莫|严禁|禁止|取消|算了|打住|作废|甭|撤销|放弃",
            r"吗|能否|是否|多少|能不能|可不可以|谁|哪|几|会不会|可否|怎么|什么|为啥|如何|有多|[?？]|应该|值得|多远|呢|多长|为何",
            r"说|提起|提过|让你|听见|复述|举例|原话|写|听到|转述|翻译|[他她它]|别人|喊|告诉|意思|[“”「」]",
            r"要是|假|等|如果|若|倘|以后|稍后|下次|待会|过会|明天|晚点|有空|万一|之前|刚才|刚刚|上次|的话|再来|再去",
            r"经过|路过|穿过|走过头|离开|远离|绕|退|避开|掉头|返回|回去|改|顺便|然后|接着|再|回来|之后|进去|进到",
            r"查|看|显示|问|标记|地图|画|距离|知道|建议|规划|预览|想想|觉得|考虑|检查|演示|看看|观察|搜索|找|解释|念|记得|危险|害怕|安全",
        ),
    )
)
HEAD = BinaryHead(
    "approach-v1", OUT / "light.json", OUT / "intent.safetensors", PATTERNS, 5
)

SECOND = BinaryHead(
    "approach-v2",
    OUT.parent / "contrast" / "char_cues.json",
    None,
    PATTERNS
    + tuple(
        map(
            re.compile,
            (
                r"貌似|似乎|估计|应该|好像|也许|或许|猜|该|以为|可能|觉得|看起来|大概|建议|打算|准备|应当|原来|之前",
                r"是(?!终点|目的地)|风险|有点|冒险|容易|困难|么|有用|太|比较|好处|划算|缓|队友|主意|命令|要求|计划|想法|意思|例子|提议|朋友|有意义",
                r"站定|停一下|就停|过去,|走过去|终点|带到|送我|站着|领我",
            ),
        )
    ),
    5,
)


def familiar(score, alphabet, allowance):
    """Reject utterances far outside the observed positive character vocabulary."""

    def predict(text):
        if len(set(text).difference(alphabet)) > allowance:
            return 0.0
        return score(text)

    predict.threshold = score.threshold
    return predict


def guarded(path=SECOND.light, score=None):
    import json

    data = json.loads(path.with_name("coverage.json").read_text())
    allowance = data["choice"]["allowance"]
    if (
        type(allowance) is not int
        or allowance not in range(3)
        or not isinstance(data["alphabet"], str)
    ):
        raise ValueError("Invalid vocabulary limit")
    return familiar(score or SECOND.load_light(path), data["alphabet"], allowance)
