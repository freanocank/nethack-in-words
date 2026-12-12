"""Reorder a single Chinese request for the frozen MiniLM classifier.

Each pattern accounts for the entire input. Never discard an arbitrary prefix
or trim a model's extracted item to force a match.
"""

import re

import actions
import contextual
import intents
import local_ai
from experiments.round5 import policy

NOUN = (
    r"((?!(?:它|那|这|一个|我的|单独|刚|另外))"
    r"(?:六角形|三角形|八角形)?"
    r"[^0-9一二两三四五六七八九十个些某半几和或与及都全部其剩另吗呢么是着过在曾了把放拿给扔丢看吃喝读去进出换想先取掏戴挂摘擦查搓穿走等开关来]{0,9}?"
    r"(?:戒指|指环|项链|护身符|护符|药水|药剂|油灯|灯|卷轴|魔杖|口粮|食物配给|苹果|梨|饼干|面包|干粮|胡萝卜|石头|宝石|飞镖|靴子?|斗篷|法术书|魔法书|蜡烛|松饼|金币|钥匙|毛巾|衣服|铠甲|盾牌))"
)
QUALIFIER = r"(?:(?:我)?(?:身上|背包里|背包中|包里|随身|手里|手中|物品栏[中里]|[左右]手(?:上)?|脖子上)?(?:带着?|拿着|携带|戴着?)?的?)?"
THIS = r"(?:[这那](?:一?[个颗张瓶份块件枚条双根本支卷袋盏只把]|些|一?[摞叠沓组堆]))?"
COURTESY = r"(?:(?:麻烦你?|请你?|帮我|给我|替我|我想|现在|赶紧|赶快|快点?|先|就|直接|麻烦|劳驾|来|仔细|单独|单){0,4})"
STACK = r"(?:(?:统统|全都|全部|所有|全|都|整[摞叠堆组])(?:给我)?)?"
BAG = r"(?:我?的?(?:随身|身上|背着|带着|带|随身带着?)?的?)?(?:[这那][只个])?麻袋"
DIR = r"([东西][南北]|[左右][上下]|[东西南北左右上下])"
PERSON = (
    r"(?:紧?挨着)?(?:我)?(?:的)?(?:正)?"
    + DIR
    + r"(?:手边|方向|侧|方|角|面|边)?(?:紧?相邻的?|紧邻的?|(?:跟我)?斜?紧?挨着我?的?)?(?:[这那]?一?格|一步)?(?:上|里|的)?(?:有|站着|站了)?(?:[那这一个位只名]{0,3})(?:家伙|人|店主|商人|邻居|小猫|小狗|怪物|精灵|矮人|祭司)?"
)
TALK = r"(?:聊(?:一?聊|两句|几句|一下|天)?|搭(?:一|个|句)?话|说(?:说|一?句|两句|几句)话?|打(?:个|声)?招呼|交谈|对话|问好)"
BAD = re.compile(
    r"要先|等下|也许|尝试着|似乎|过去|说完|听见|据说|某|几件|其余|少量|一半|部分|剩下|应该|随便|任意|哪一个|另外|别的|[a-zA-Z０-９]"
)


def blocked(text):
    """Veto attributed commands, partial transfers and reports of past actions."""
    value = re.sub(r"\s+", "", text)
    if re.search(
        r"(?:人|对方|店主|商人|同伴|他|她|朋友|玩家|老板|精灵|家伙|向导|祭司)(?:刚才|刚|又)?(?:要|让|叫|劝|催|提醒|吩咐|建议|要求)我|(?:打算|正在|刚才|已经|曾经|刚刚|准备)(?:要|去|向神)?(?:祈祷|付钱|付款|结账)|(?:祈祷|付款|付钱|结账)(?:完|过)了",
        value,
    ):
        return True
    if "麻袋" in value and re.search(r"取|拿|掏|存|塞|放|收进|装进", value):
        rest = re.sub(r"一整?[组摞叠堆沓]|一整组|一下", "", value)
        if policy.NUMBER.search(rest) or re.search(r"一半|部分|少量|几个|几份|余下|剩下的|只拿|只放", rest):
            return True
    return False


def probes(text):
    """Yield at most one short model input and the required retained arguments."""
    value = re.sub(r"\s+", "", text.rstrip("。！!"))
    if (
        not actions.is_utterance(text)
        or re.search(r"[^，,？?0-9\u3400-\u9fff]", value)
        or local_ai.RISK.search(value)
        or policy.DANGER.search(re.sub("[,，]", "", value))
        or BAD.search(value)
        or blocked(text)
    ):
        return
    parts = re.split("[，,]", value)
    if len(parts) > 2 or not all(parts):
        return
    prefix = parts[0] if len(parts) == 2 else ""
    tail = re.sub("^" + COURTESY, "", parts[-1])
    tail = re.sub(r"(?:试试|一下|吧|好了|啊|呗|呀|啦){1,2}$", "", tail)
    question = bool(re.search("[吗么呢?？]|多少|哪些|几份", tail) or re.search("[?？吗]", prefix))
    # “跟店主说句话” contains “店主说”. Accept only a complete
    # directional interaction here, before detecting quoted speech.
    if not question:
        person = (
            re.fullmatch(PERSON, prefix)
            if prefix
            else re.fullmatch(r"(?:跟|和|向|对|找)" + PERSON + TALK, tail)
        )
        if person and (
            not prefix or re.fullmatch(r"(?:跟|和|对|向|找)(?:他|她|它|那人|那位|对方)" + TALK, tail)
        ):
            d = person[1]
            yield f"跟{d}边的人聊聊", {"talk"}, {"direction": intents._DIRECTIONS[d]}
            return
    if contextual._UNSAFE.search(value):
        return
    if prefix and (
        intents.request_after_background(value)
        or re.fullmatch(
            r"(?:就?现在|此刻|今天|这次|这回|现在就|我?准备好了|我?在(?:商店|店铺|店里|商店里|地上)|我?(?:的)?(?:背包|包|行囊)(?:里)?(?:太|很|有点)?(?:沉|重|满|乱|挤)了?)",
            prefix,
        )
    ):
        if contextual._UNSAFE.search(tail) or re.search("它|那个|这个|他|她", tail):
            return
        prefix = ""
    # Context descriptions are compatible with only specific explicit requests.
    if not question and prefix:
        if re.fullmatch(
            r"(?:我|我的)?(?:双腿|腿|腿脚|脚|身上)(?:都|有点|很|太|实在)?(?:累|酸|疼|麻|痛)了?", prefix
        ):
            if re.fullmatch(r"(?:在)?(?:原地|这里|这儿|地上)?坐下", tail):
                yield "原地坐下", {"sit"}, {}
            return
        if re.fullmatch(
            r"(?:这下|这里|现在|情况|我)?(?:可|真|挺|有点|很|太)?(?:危险|悬|糟糕|糟|凶险|绝望|紧急)了?",
            prefix,
        ):
            if re.fullmatch(r"(?:向我的神|向神|向神明)?(?:祈祷|祷告)", tail):
                yield "向神祈祷", {"pray"}, {}
            return
        if re.fullmatch(r"(?:灰尘?|尘土)(?:真|有点|太|很)?(?:厚|多|重)了?", prefix):
            if m := re.fullmatch(
                r"(?:把|将)" + QUALIFIER + THIS + NOUN + r"(?:擦一?擦|搓一?搓|摩擦|擦|搓)", tail
            ):
                yield f"摩擦{m[1]}", {"rub"}, {"target": m[1]}
            return
    if not prefix and not question:
        if re.fullmatch(
            r"(?:(?:向|对)(?:我的?|自己|自己信奉的)?神(?:明|灵)?)?(?:祈祷|祷告)(?:一次)?", tail
        ):
            yield "向神祈祷", {"pray"}, {}
            return
        if re.fullmatch(
            r"(?:(?:去|找店主|向店主|跟店主|给店主)?(?:付钱|付款|结账|结帐|买单|结清账单)|(?:这家店|店里|这儿)的账(?:帮我|给我)?结(?:清|了)?)",
            tail,
        ):
            yield "跟店主结账", {"pay"}, {}
            return
    if not question:
        if re.fullmatch(
            r"(?:这(?:儿|里|地方)|此处)(?:挺|很好|很|真|比较)?(?:安全|安静|好|舒服|不错)", prefix
        ) and re.fullmatch(r"(?:在)?(?:原地|这里|这儿|地上)?坐下", tail):
            yield "原地坐下", {"sit"}, {}
            return
        if re.fullmatch(
            r"(?:我)?(?:脚下|脚边|地上)(?:地上)?(?:有|放着)?一?[个口只]?(?:大|小|木)?(?:箱子|盒子)", prefix
        ) and re.fullmatch(r"(?:打开|搜刮|搜|翻翻)(?:一下)?(?:里面的东西|它)?", tail):
            yield "打开脚下的箱子", {"loot"}, {}
            return
        if re.fullmatch(r"(?:我的?)?(?:手指|手上|脖子上?|脖子)(?:还)?空着[呢啊]?", prefix):
            if m := re.fullmatch(r"(?:戴|挂|套|佩戴)上?" + THIS + NOUN, tail):
                yield f"戴上{m[1]}", {"puton"}, {"target": m[1]}
            return
        if re.fullmatch(
            r"(?:我?的?)?脸(?:上|部)?(?:被|都)?(?:糊|粘|沾|蒙|弄|脏|黏|花|湿)(?:上|满|住|了|着|一层|有点|泥|东西|奶油|派|灰|灰尘|污渍|脏东西|东西了|脏|糊|的|兮兮){0,5}",
            prefix,
        ) and re.fullmatch(r"(?:把脸)?(?:擦|抹|揩)(?:掉|干净|一?擦|一?下|把?脸)", tail):
            yield "擦一下脸", {"wipe"}, {}
            return

    if (
        prefix
        and re.fullmatch(BAG, prefix)
        and re.fullmatch(
            r"(?:把)?(?:里面?|里头|其中)的?(?:东西|物品|内容)(?:列|展示|显示)(?:出来|给我)?(?:看看|瞧瞧)?[?？]?",
            tail,
        )
    ):
        yield "查看麻袋里有什么", {"sack_contents"}, {}
        return
    if prefix and not question and (m := re.fullmatch(BAG + r"(?:里|中)的?" + THIS + NOUN, prefix)):
        if re.fullmatch(STACK + r"(?:取|拿|掏)(?:出来|出|回背包)", tail):
            yield f"从麻袋里取出{m[1]}", {"retrieve"}, {"target": m[1]}
        return
    topic = re.fullmatch(QUALIFIER + THIS + NOUN + r"(?:就?在我身上)?", prefix) if prefix else None
    if topic:
        item = topic[1]
        tail = re.sub(r"^(?:把|将)?(?:它们?|这个|那个)?(?:给我|给|拿来)?", "", tail)
        if re.fullmatch(
            r"(?:查看|查查|看(?:一眼|看)?|瞅瞅|瞧瞧|调出|显示|检查|展开)(?:一下)?(?:它的?)?(?:详细)?(?:信息|详情|说明|资料|属性|数量)?(?:给我(?:看看|瞧瞧))?[?？]?",
            tail,
        ):
            yield f"查看{item}的详情", {"inspect"}, {"target": item}
        elif not question:
            if re.fullmatch(
                r"(?:戴|套|佩戴|挂)(?:它)?(?:到|上|在)?(?:手|手指|脖子|指头)?(?:上|上去|起来)?", tail
            ):
                yield f"戴上{item}", {"puton"}, {"target": item}
            elif re.fullmatch(r"(?:摘|取|卸|拿)(?:它)?(?:掉|下|下来|了)", tail):
                yield f"摘下{item}", {"remove"}, {"target": item}
            elif re.fullmatch(r"(?:摩擦|擦|搓|蹭|揉)(?:它)?(?:一?[搓擦蹭揉]|[一两几]?下)?(?:它)?", tail):
                yield f"摩擦{item}", {"rub"}, {"target": item}
            elif re.fullmatch(STACK + r"(?:装|收|放|塞|存)(?:进|入|到|回)" + BAG + r"(?:里|中)?去?", tail):
                yield f"把{item}放到随身麻袋里", {"stash"}, {"target": item}
            elif re.fullmatch(
                r"从" + BAG + r"(?:里|中)?" + STACK + r"(?:取|拿|掏)(?:出来|出|回背包)", tail
            ):
                yield f"从麻袋里取出{item}", {"retrieve"}, {"target": item}
            elif m := re.fullmatch(
                r"(?:往|在|到)(?:地上|脚边|脚下)(?:放下?|扔下?|丢下?|搁)([一二两三四五1-5])([颗个枚张瓶份块条根件])",
                tail,
            ):
                yield (
                    f"放下{m[1]}{m[2]}{item}",
                    {"drop_some"},
                    {"target": item, "count": policy.NUMBERS[m[1]]},
                )
            elif m := re.fullmatch(
                r"(?:放下?|丢下?|扔下?|留|搁)([一二两三四五1-5])([颗个枚张瓶份块条根件])(?:在|到)?(?:地上|脚下|脚边)",
                tail,
            ):
                yield (
                    f"放下{m[1]}{m[2]}{item}",
                    {"drop_some"},
                    {"target": item, "count": policy.NUMBERS[m[1]]},
                )
        return
    if prefix:
        return
    if m := re.fullmatch(
        r"(?:查看|看看|检视|显示|调出|瞧瞧|查查|看)(?:一下)?"
        + QUALIFIER
        + THIS
        + NOUN
        + r"(?:的)?(?:详细|物品)?(?:信息|详情|说明|资料|属性|数量)[?？]?",
        tail,
    ):
        yield f"查看{m[1]}的详情", {"inspect"}, {"target": m[1]}
    elif re.fullmatch(
        r"(?:查看|看看|看|查查|查|显示)?(?:一下)?(?:我)?(?:兜里|身上|身边|钱包里|口袋里)?(?:还|现在)?(?:有|剩|剩下|带着?)?多少(?:金币|钱)(?:了|啊|呢)?[?？]?",
        tail,
    ):
        yield "查看钱包余额", {"balance"}, {}
    elif re.fullmatch(
        r"(?:列出?|看看|查查|显示|查看)(?:一下)?(?:我)?(?:到)?(?:现在|目前|迄今)(?:为止)?(?:已经|已)?(?:鉴定|识别|认出|发现)(?:过|出)?的(?:物品|东西|清单)",
        tail,
    ):
        yield "查看已鉴定的物品", {"discoveries"}, {}
    elif question:
        return
    elif m := re.fullmatch(
        r"(?:把|将)?" + QUALIFIER + THIS + NOUN + r"(?:摘|取|卸)(?:掉|下|下来|了)", tail
    ):
        yield f"摘下{m[1]}", {"remove"}, {"target": m[1]}
    elif m := re.fullmatch(r"(?:摘|取|卸)(?:掉|下|下来|了)" + QUALIFIER + THIS + NOUN, tail):
        yield f"摘下{m[1]}", {"remove"}, {"target": m[1]}
    elif m := re.fullmatch(
        r"(?:丢下?|放下?|扔下?|搁)([一二两三四五1-5])([颗个枚张瓶份块条根件])"
        + NOUN
        + r"(?:到|在)?(?:地上|脚下|脚边)",
        tail,
    ):
        yield f"放下{m[1]}{m[2]}{m[3]}", {"drop_some"}, {"target": m[3], "count": policy.NUMBERS[m[1]]}
    elif m := re.fullmatch(r"从" + BAG + r"(?:里|中)?(?:取出|拿出|掏出)" + STACK + NOUN, tail):
        yield f"从麻袋里取出{m[1]}", {"retrieve"}, {"target": m[1]}
    elif m := re.fullmatch(
        r"(?:把|将)([一二两三四五1-5])([颗个枚张瓶份块条根件])"
        + NOUN
        + r"(?:搁|放下?|丢|扔)(?:在|到)?(?:脚下|地上|脚边)",
        tail,
    ):
        yield f"放下{m[1]}{m[2]}{m[3]}", {"drop_some"}, {"target": m[3], "count": policy.NUMBERS[m[1]]}
    elif re.fullmatch(
        r"(?:打开|掀开|翻开|搜刮)(?:我)?(?:脚下|脚底下|脚边|地上)的?[这那]?[口个只]?(?:木|大|小)?(?:箱子?|盒子?)",
        tail,
    ):
        yield "打开脚下的箱子", {"loot"}, {}
    elif m := re.fullmatch(r"(?:擦一?擦|搓一?搓|摩擦|擦|搓)(?:一下)?" + QUALIFIER + THIS + NOUN, tail):
        yield f"摩擦{m[1]}", {"rub"}, {"target": m[1]}
    elif m := re.fullmatch(
        r"(?:往|在|给)?(?:手指|脖子|手|指头)上(?:戴|套|挂)(?:个|上|一[个条枚])?" + NOUN, tail
    ):
        yield f"戴上{m[1]}", {"puton"}, {"target": m[1]}
    elif m := re.fullmatch(
        r"(?:在|往|向)?(?:脚下|脚边|地上)(?:放下?|丢下?|扔下?|留|搁)([一二两三四五1-5])([颗个枚张瓶份块条根件])"
        + NOUN,
        tail,
    ):
        yield f"放下{m[1]}{m[2]}{m[3]}", {"drop_some"}, {"target": m[3], "count": policy.NUMBERS[m[1]]}
    elif m := re.fullmatch(
        r"(?:把|将)?"
        + QUALIFIER
        + STACK
        + THIS
        + NOUN
        + STACK
        + r"(?:塞|放|装|收|存)(?:进|到|入|回)"
        + BAG
        + r"(?:里|中)?去?",
        tail,
    ):
        yield f"把{m[1]}放到随身麻袋里", {"stash"}, {"target": m[1]}
    elif m := re.fullmatch(
        r"(?:从|把|将)?"
        + BAG
        + r"(?:里面?|中)的?"
        + THIS
        + NOUN
        + STACK
        + r"(?:拿|取|掏)(?:出|出?来|出来|回背包)",
        tail,
    ):
        yield f"从麻袋里取出{m[1]}", {"retrieve"}, {"target": m[1]}
    elif re.fullmatch(
        r"(?:把)?(?:我)?(?:脚下|脚底下|脚边|地上)的?[那这]?[口个只]?(?:大|小|木)?(?:箱子?|盒子?)(?:打开|掀开|开一下)",
        tail,
    ):
        yield "打开脚下的箱子", {"loot"}, {}


def item_span(intent):
    """Remove only grammatical wrappers around a complete bounded item name."""
    value = intent.get("target")
    if not value:
        return intent
    if intent["op"] == "retrieve":
        match = re.fullmatch(NOUN + "来", value)
    elif intent["op"] == "inspect":
        match = re.fullmatch(r"(?:我|随身)?(?:带着?|拿着|携带)的" + THIS + NOUN, value)
    else:
        return intent
    return dict(intent, target=match[1]) if match else intent


def incomplete(text, target):
    """Detect locative fragments and lost qualifiers before trusting a span."""
    if not target:
        return False
    if re.search(
        r"^(?:在|到)?(?:手指|手|脖子)上$|^(?:我?戴着的|脖子上的)|(?:在|到)(?:地上|脚边|脚下)$", target
    ):
        return True
    prefix = text.split(target, 1)[0]
    return bool(
        re.search(
            r"(?:深|浅|粉|翡翠|玛瑙|珍珠|羊皮纸|玻璃|红色|蓝色|黑色|绿色|紫色|白色|黄铜|圆形|六角形)的?$",
            prefix,
        )
    )


def recover(text, suggest):
    for normalized, allowed, required in probes(text):
        label = actions.normalize(suggest(normalized))
        if label["op"] not in allowed:
            return None
        # Preserve the full input noun when a span model returned only its
        # category. Never replace a conflicting prediction or a missing noun.
        if "target" in required and required["target"].endswith(label.get("target") or "\0"):
            label["target"] = required["target"]
        if any(label.get(k) != v for k, v in required.items()):
            return None
        if label.get("target", "") not in text or not policy.allowed(normalized, label):
            return None
        return label
