"""Only a full HP target may use the classifier. No number or key comes from it."""

import re

from experiments.round15.head import normalize, valid

_STILL = re.compile("等|待|歇|站|休|缓|喘|原地|不动|别动|挂机|停这|静养")
_GOAL = re.compile(
    "满血|(?:血[条量]?|生命值|hp)(?:自然)?(?:回|补|养|恢复|回到|到|全)?满"
)
_OTHER = re.compile(
    r"[^\u4e00-\u9fff,。!]|"
    r"不(?!动)|别(?!动)|没|禁止|甭|莫|无需|取消|改|错|算了|撤|或者|还是|"
    r"怎么|怎样|如何|何|啥|吗|么|呢|能否|是否|有没有|好不好|行不行|多久|"
    r"若|要是|如果|假|万一|除非|只要|的话|希望|想知道|但|应该|可以|想问|"
    r"刚|过了|已经|曾|之前|昨天|过去|当时|上次|前面|以后|之后|待会|稍后|"
    r"他|她|它|宠|伴|猫|狗|怪|敌|朋友|别人|有人|同学|队|"
    r"说|问|建议|告诉|教|写|举例|听|翻译|提示|提议|喊|示范|复述|叫|指令|"
    r"再|接着|然后|顺便|同时|继续|将来|走|动身|喝|药|吃|施法|跑|搜|门|楼|存|捡|取|丢|读|"
    r"魔|体力|法|治疗|道具|[零二两三四五六七八九十几半百千万]|轮|回合|点血|成|次|限制|最多|至多|一直|永远"
)


def candidate(text):
    if not valid(text):
        return False
    s = normalize(text).rstrip("。!")
    return bool(
        len(s) <= 36
        and _STILL.search(s)
        and _GOAL.search(s)
        and s.count("满") == 1
        and not _OTHER.search(s.replace("hp", "血量"))
    )


def suggest(text, score, clock):
    if not clock.measure("parse_ms", candidate, text):
        return None
    denied = dict(op="unsafe", watch_error=True, rest_error=True, rest_model=True)
    try:
        p = clock.measure("model_ms", score, text)
        if 0.5 <= score.threshold <= p <= 1:
            return dict(
                op="wait", count=20, hp_goal="full", watch=True, rest_model=True
            )
    except Exception as error:
        return dict(denied, error=type(error).__name__)
    return denied
