"""A model may classify the sentence. The client must identify the one food."""

import re
import unicodedata

import meals

NAME = re.compile(meals.NOUN)
INTENT = re.compile(
    r"吃|啃|咬|尝|嚼|咽下|食用|进食|垫.{0,2}肚|垫垫|填.{0,2}肚|充.{0,1}饥|顶顶饿|解饿|填饱|果腹|当(?:点心|午饭|晚饭|早饭)"
)
BLOCK = re.compile(
    r"听|记|叫|劝|传|翻译|理解|提醒|过去|下次|上回|上把|以为|猜|描述|刚|想起|上一|曾|看见|再说|上次|谁|哪|啥|如何|行不|怎么|怎样|效果|该|想知道|建议|若|要是|万一|如果|假|除非|的话|等|好像|可能|能否|能不能|能量|值|"
    r"看|查|提示|举例|讲|告诉|写|示范|复述|教|被|它|他|她|猫|狗|宠物|队友|同伴|旁边|店|朋友|小孩|怪物|伙伴|客人|给人|别人|递|交给|喂|"
    r"别|勿|甭|停|取消|算了|放弃|还没|改|换|反悔|放着|再|本来|先前|昨天|昨日|当时|打算|待|过会|晚点|将来|以后|下回|"
    r"或|和|然后|顺便|一起|同时|并且|另外|也要|拿起|拿走|扔|丢|给人|放下|收|装进|递|塞|保留|留|存|卖|喝|读|搜|开门|楼|休息|移动|走|"
    r"这些|那些|几|多|少|光|完了|所有|各|[半些]|好几|堆|组|部分|剩|第|[零〇壹贰叁肆伍陆柒捌玖拾百千万双对]|一一|[上下左右]边|地面|路边|门口|格子|容器|袋|箱|桶|"
    r"红|蓝|青|绿|黄|黑|白|紫|色的|腐|烂|诅咒|祝福|发霉|变质|有毒|安全|新鲜|免费|付钱|名字|叫做|味的|味道|做的|汁|酱|派|干的|核|果子"
)
AMOUNT = re.compile(r"(?:一|1)?([份根枚片块颗个只])")


def proposal(text):
    if not isinstance(text, str) or not text.isprintable() or len(text) > 60:
        return None
    s = unicodedata.normalize("NFKC", text).replace(" ", "").strip("。!~")
    if not INTENT.search(s) or not re.fullmatch(
        r"[\u3400-\u9fff1]+(?:,[\u3400-\u9fff1]+)?", s
    ):
        return None
    matches = list(NAME.finditer(s))
    if len(matches) != 1:
        return None
    noun = matches[0][0]
    target = meals.NAMES[noun]
    intent = dict(op="eat", target=target, meal=True, meal_model=True)
    if not meals.permits(s, intent) or meals.QUALIFIED_NOUN.findall(s) != [noun]:
        return None
    masked = s.replace(noun, "食材")
    if BLOCK.search(masked.replace("肚子叫了", "肚子饿了")):
        return None
    counting = (
        re.sub(r"这(?:个|只)|那(?:个|只)", "", masked)
        if re.search(r"食材.{0,8}[一1][个份根颗块片枚只]", masked)
        else masked
    )
    amounts = AMOUNT.findall(counting)
    if len(amounts) > 1 or not meals.compatible(target, *amounts):
        return None
    other = AMOUNT.sub("", counting)
    if re.search(r"[一1]", re.sub("一下|一口|一下子|一会", "", other)):
        return None
    return masked, intent


def fallback(text, intent):
    """A generic model must not silently undo the source and speech checks."""
    if intent["op"] != "eat":
        return True
    target = intent.get("target")
    if target in meals.NAMES:
        candidate = proposal(text)
        return bool(candidate and candidate[1]["target"] == meals.NAMES[target])
    # Keep a fully qualified span for inventory resolution. Never drop a qualifier.
    if not target or meals.QUALIFIED_NOUN.findall(text) != [target]:
        return False
    match = NAME.search(target)
    return bool(match and proposal(text.replace(target, match[0])))
