"""Does the user request a change to this pending walk? No access to the game."""

import re
from pathlib import Path

from experiments.binary_head import BinaryHead

OUT = Path(__file__).resolve().parents[2] / ".local/round37/model"
TUNED = OUT / "tuned.safetensors"
PATTERNS = tuple(
    map(
        re.compile,
        (
            r"走|迈|挪|前进|移动|赶路|行进",
            r"改|换|调|设|定|多|少|加|减|缩|增|添|扣|延长|修改",
            r"步|格|全程|半|路线|剩余|终点|这段|余下",
            r"请|帮|麻烦|劳驾|替我|给我|咱们|我要|我想|我来|我得",
            r"就行|好了|就好|吧|呗|啦|试试|就够|就成|即可|为止",
            r"先|只|暂时|还是|这次|这回|现在|本次|这趟|直接",
            r"不(?!对)|别|甭|莫|没有|没|取消|禁止|放弃|算了|作废|停手|无需",
            r"问|为什么|怎么|咋|如何|什么|几|吗|呢|么|嘛|是否|能否|该|可否|多少|能不能|[?？]",
            r"要是|假设|假如|如果|才会|的话|除非|万一|条件|一旦|就会|可能|也许|要不然",
            r"上次|已经|上回|原先|上局|刚刚|刚才|刚走|之前|以前|那时|曾|昨天|[迈挪走加减]了|[迈挪走]过",
            r"谁|别人|有人|听|让|叫|告诉|提到|说|写|原话|转述|台词|例子|[他她它]|[「」“”]",
            r"然后|接着|再去|一边|并且|顺便|还是要|或|先后|同时|明天|下次|下回|待会|再说|等|以后|稍后",
            r"左|右|东|西|北|南|后退|往[上下]|门|楼|搜|吃|喝|拿|捡|怪|背包|宠物|回合|血|危险|存档",
            r"预览|查看|解释|显示|告诉|标记|确认|确定|好像|考虑|担心|打算|记得|估计|大概|差不多",
        ),
    )
)
HEAD = BinaryHead(
    "walk-review-v1", OUT / "light.json", OUT / "frozen.safetensors", PATTERNS, 6
)
