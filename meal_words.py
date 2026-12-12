"""A model may classify the sentence. The client must identify the one food."""

import re
import unicodedata

import meals

NAME = re.compile(meals.NOUN)
INTENT = re.compile(
    r"吃|啃|咬|尝|嚼|咽下|食用|进食|垫.{0,2}肚|垫垫|填.{0,2}肚|充.{0,1}饥|顶顶饿|解饿|填饱|果腹|当(?:点心|午饭|晚饭|早饭)"
)
# Keep vocabulary boundaries independent of the learned score. Scan from left
# to right so repeated particles never cause regex backtracking over a sentence.
WORDS = re.compile(
    r"食材|,|背包|背囊|物品栏|行囊|随身|身上|手头|带在|带来|带着|带的|自己|背着|里面|里头|那种|其中|个人|"
    r"我来|我想|我得|给角色|我要|我决定|我准备|给我|帮我|让我|让角色|角色|麻烦|请|咱们|咱|我|"
    r"现在|就地|原地|这里|这儿|赶快|赶紧|立刻|马上|干脆|直接|这回|这次|这层|这顿|这会儿|这趟|这下|此刻|"
    r"吃掉|吃上|吃下|开吃|吃|啃掉|啃完|啃|食用|进食|尝尝|尝|咬|嚼|咽下去|咽下|来|用|拆开|拆|翻出|翻|"
    r"出来|拿出|取出|掏出|剥开|剥|拿|取|掏|挑|选|找|消耗|带|从|里面|里|中|在|包|"
    r"肚子|又叫了|在叫了|叫了|饿坏|饿晕|饿得慌|饿得很|饿|有点|当点心|点心|当场|开饭|空了|嘴馋|解解馋|补充下|补充|补补|体力|果腹|充饥|充个饥|"
    r"充充饥|垫一垫|垫垫|垫下|垫|填饱|填填|填下|填|顶顶饿|解饿|缓|靠|试试|试|对付下|"
    r"一下子|一下|一口|[一1]?[颗枚份根个片块只]|好吧|好的|好了|好|成|就行|就够|可以了|得了|"
    r"把|将|这|那|的|就|只|先|点|要|想|快|有|嗯|啊|吧|呀|啦|哈|了|呗"
)
BLOCK = re.compile(
    r"吃的从|拿了|,我吃了$|吃了[一1]|吃了食材|食材的|给我给我|食材[里中](?!面?挑[一1])|食材[这那]种|一口|1口|嘴馋了就$"
)


def covered(text):
    pos = 0
    while pos < len(text):
        part = WORDS.match(text, pos)
        if not part:
            return False
        pos = part.end()
    return True


AMOUNT = re.compile(r"(?:一|1)?([份根枚片块颗个只])")


REPORT = re.compile(
    r"^(?:我|角色)?(?:(?:正在?|在|已经|刚刚?|刚才|曾经)(?:吃|啃|咬|尝)|吃过|吃了|啃了|咬了|尝了|有吃|有过)|"
    r"^(?:我|角色)(?:把|将)?.{0,12}(?:吃|啃|尝)(?:掉|下)?了[。!！]?$|"
    r"^(?:我|角色)?(?:吃|啃|尝).{1,10}(?<!好)了[。!！]?$|"
    r"^(?:我|角色)?(?:把|将)?.{0,10}(?:在吃|正在啃|有吃的|想起|吃过|吃着|吃的是)|"
    rf"^(?:我|角色)?{meals.NOUN}(?:吃|啃)(?:掉|下)?了$"
)


def report(text):
    if not NAME.search(text) or not INTENT.search(text):
        return False
    s = unicodedata.normalize("NFKC", text).replace(" ", "").rstrip("。!")
    return bool(REPORT.search(s)) and not re.search(
        r"我要|我想|请|先吃|现在吃|来吃|就吃|[，,]吃|^我在(?:这|原地)", s
    )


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
    if BLOCK.search(masked) or not covered(masked):
        return None
    masked_count = re.sub(
        r"(?:就|先|请|我)?只(?=吃|啃|食用|想|要|用|拿|来)", "", masked
    )
    counting = (
        re.sub(r"这(?:个|只)|那(?:个|只)", "", masked_count)
        if re.search(r"食材.{0,8}[一1][个份根颗块片枚只]", masked)
        else masked_count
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


# Only suppress a redundant generic classifier for a named meal. Do not
# intercept inventory queries, map requests, references or another action.
OTHER = re.compile(
    r"多少|几|查|看|显示|在哪|找|提示|解释|读|存|丢|扔|放|捡|拾|拿起|取出|整理|装|打开|收|走|移动|标记|搜索|等一|休息|帮[助忙]|它|那个|这个|[?？]|吗|么|怎么|如何|哪些|能吃|能否|是否"
)


def skip_generic(text):
    if not INTENT.search(text) or OTHER.search(text):
        return False
    names = meals.QUALIFIED_NOUN.findall(text)
    return len(names) == 1 and names[0] in meals.NAMES
