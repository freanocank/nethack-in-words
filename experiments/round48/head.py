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
