"""Score an immediate personal request to rest until full health."""

import re
from pathlib import Path

from experiments.binary_head import BinaryHead

OUT = Path(__file__).resolve().parents[2] / ".local/round34/model"
CUES = tuple(
    map(
        re.compile,
        (
            r"等|歇|休|缓|待|站|停|原地|别动|不动|喘|挂机",
            r"血|生命值|hp",
            r"满",
            r"帮|请|麻烦|我要|我想|给我|我来|咱|劳驾",
            r"就行|吧|呗|好了|就好|为止",
            r"怎么|如何|怎样|什么|吗|么|嘛|为何|能否|可否|是否|好不好|行不行|要多久|[?？]",
            r"不(?!动)|没|别(?!动)|禁|甭|无需|避免",
            r"如果|只要|假如|万一|除非|要是|的话|否则|希望|假设",
            r"刚才|刚刚|已经|昨天|以前|之前|过去|上一|上局|曾经|那时|早就|过了",
            r"问|说|提醒|告诉|喊|建议|复述|听|写|这句|转述|提议|表示|指令|[「」“”]",
            r"再(?!说)|然后|顺便|接着|接下来|同时|之后|等会|待会|稍后|明天|下次|一会再",
            r"放弃|算了|取消|改|还是|或者|撤|作废|换成|说错",
            r"队友|他|它|她|同伴|伙伴|宠物|猫|狗|怪|敌|别人|朋友",
            r"走|喝|吃|药|搜|门|楼|存|退出|捡|拿|跑|装备|包|读|地上|丢|扔|施法",
            r"魔|法力|体力|精神|能量|耐力|饥|饿",
            r"[0-9%]|[两二三四五六七八九十半]|回合|轮|次|点血",
        ),
    )
)
HEAD = BinaryHead("rest-full-v1", OUT / "light.json", OUT / "rest.safetensors", CUES, 6)
