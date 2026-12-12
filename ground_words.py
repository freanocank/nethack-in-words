"""Extract the named item and amount literally before considering a pickup score."""

import re
import unicodedata

import contextual
import intents
import inventory

HINT = "没有拾取。请只指定脚下的一种物品，例如「捡起一份口粮」。"
WHERE = r"(?:脚底?下|脚底|脚边|地上|地面上?|这里|这儿|本格|这一?格|(?:这|那)堆(?:东西)?里|脚旁|脚跟前)"
SOURCE = rf"(?:(?:从|在)?(?:我|当前)?{WHERE}的?)"
VERB = r"(?:捡(?:起来|起|走|取|回(?:来|去)?|上来)?|拾(?:起来|取|起|走|回)?|拣(?:起来|起|走)?)"
TAKE = r"(?:拿(?:走|上|回|起来|来|起|下)?|取走|带(?:上|走|回)|收(?:起来|进来|下|好|走|起|了)?|捞(?:起|起来|走)|(?:装|放|收|拿|塞|捡)(?:进|入|到)?(?:我的?)?(?:背包|包|行囊)里?)"
PICK = re.compile(VERB)
OTHER = re.compile(TAKE)
TRIGGER = re.compile(r"捡|拾|拣")
PREFIX = r"(?:请|麻烦|帮我|替我|劳驾|请你|给我|我想|我要|就|只|仅|光|先|现在|直接|把|将|一下|我|来|优先|顺手|只要|只想|仅仅|只用|就要|想要|给)"
TAIL = r"(?:吧|啊|呀|啦|就行了?|即可|就好|了|一下|来|给我|够了|就够了?)"
UNIT = r"[个件把只瓶卷张块份枚条双根面顶颗本柄支套盏袋粒盒副包]"
AMOUNT = re.compile(
    rf"(?P<value>[0-9零〇一二两三四五六七八九十百千万几半]+)(?P<unit>{UNIT})?"
)
VETO = re.compile(
    r"不|没|别|先等|取消|否|甭|禁|算了|退回|作废|改|错了|犹豫|等下|免了|停|不要|若|假如|如果|万一|的话|才|之前|以后|待会|过会|稍后|下次|明天|等到|之后|再|然后|并|和|或|还是|以及|接着|顺便|另外|剩|余|而且|同时|一起|先看|看看|查看|检查|建议|说|听|要求|提醒|叫|记得|刚才|原本|已|过了|打算|考虑|可能|好像|也许|能|会|可以|是否|[?吗呢么嘛怎咋哪啥何谁几]|为什么|从包|背包里(?:的|面)|身上|包里的|手上|麻袋里|附近|旁边|上面|下面|前面|左|右|对面|那边|远处|门口|东边|西边|北边|南边|走到|去捡|路上|方向|任意|随便|一共|其中|一部分|一些|少量|一点|左右|每|半|大约|至少|最多|全|所有|一堆|这堆|那堆|一组|一摞|些|其它|其他|装备|放下|丢|扔|取出|拿出|吃|喝|穿|脱|打开|使用|读|搜索|丢掉|存档|手持|举起|点燃|点亮|照明|用一下|放回|送给"
)
GENERIC = re.compile(
    rf"(?:请|帮我|请帮我|先)?(?:{VERB}|拿起来)(?:{WHERE}的?)?(?:东西|物品|道具)?(?:吧|一下)?"
)
NAMES = {}
for _en, _zh in {**inventory.NOUNS, **inventory.NAMES}.items():
    NAMES[_zh.casefold()] = _zh
    NAMES[_en.replace(" ", "")] = _zh
for _plural, _singular in inventory.PLURALS.items():
    if (_key := _singular.replace(" ", "")) in NAMES:
        NAMES[_plural.replace(" ", "")] = NAMES[_key]
for _en, _zh in inventory.QUALIFIERS.items():
    for _suffix in ("药水", "戒指", "魔杖", "宝石"):
        NAMES.setdefault(_zh + _suffix, _zh + _suffix)
NAMES.update(
    {
        "紫色的药水": "紫色的药水",
        "魔法灯": "魔灯",
        "万能钥匙": "万能钥匙",
        "皮衣": "皮夹克",
        "皮外套": "皮夹克",
        "夹克衫": "皮夹克",
        "夹克": "皮夹克",
        "钱": "金币",
        "食物口粮": "口粮",
        "干粮": "口粮",
        "粮食": "口粮",
        "食粮": "口粮",
        "吃的": "食物",
        "食物": "食物",
        "食品": "食物",
        "能吃的": "食物",
        "配给口粮": "口粮",
        "矿镐": "镐",
        "镐子": "镐",
        "鹤嘴锄": "镐",
        "袋子": "袋子",
        "十字镐": "镐",
        "铁镐": "镐",
        "镐头": "镐",
        "pickaxe": "镐",
        "麻布袋": "麻袋",
        "钱币": "金币",
        "金子": "金币",
    }
)
NOUN = re.compile("|".join(map(re.escape, sorted(NAMES, key=lambda s: (-len(s), s)))))


def reject():
    return dict(op="unsafe", ground_error=True)


def parse(text):
    line = unicodedata.normalize("NFKC", text).casefold().replace(" ", "").strip("。!~")
    if line.startswith("pickup"):
        line = "捡起" + line[6:].removeprefix("the")
    if not TRIGGER.search(line):
        if re.search(
            r"门|从.{0,10}袋|袋子?里|(?:进|到|入|在|回|放|装)(?:麻袋|袋子)|拿.{0,6}(?:吃(?!的)|扔|丢|放地上|出来)|取出",
            line,
        ):
            return None
        if not OTHER.search(line):
            return None
        if not re.search(WHERE, line):
            if re.search(
                r"麻袋里|从.{0,8}袋|(?:放|塞|装|存|收)(?:进|到|入|在|回).{0,5}袋|拿(?:出|下|起)|开锁|解锁|钥匙.{0,3}门|手持|穿戴|收起(?:来)?$|拿着|背包里(?:的|面)",
                line,
            ):
                return None
            if not re.search(
                r"拿走|带(?:走|上)|收(?:了|下|走)|装(?:背)?包|进背包|捞起|给我收|拿上|取走|只拿|俩|仨|(?:拿|收|带)[0-9一二三四五六七八九十两]",
                line,
            ):
                return None
    if re.search(
        r"(?:刚|刚才|已经)捡|先不捡|(?:不|不要|不用|别)捡|捡.{0,16}(?:查看|看看|列一下|翻翻)",
        line,
    ) and re.search(r"看|列|翻|查|瞧|读", line):
        return None
    if not text.isprintable() or len(line) > 100:
        return reject()
    if re.fullmatch(
        rf"(?:顺手|帮我|请)?(?:{VERB}{WHERE}的?物件|(?:把)?{WHERE}的?(?:东西|物品)(?:拿上|捡起来|拾取|捡了))",
        line,
    ):
        return dict(op="pickup", plain_pickup=True)
    if GENERIC.fullmatch(line) or re.fullmatch(
        r"(?:把|将)(?:脚下|地上)的(?:东西|物品)(?:放|收|装)进(?:背包|包)里", line
    ):
        return dict(op="pickup", plain_pickup=True)
    if (
        "," in line
        and (scene := contextual.candidate(text))
        and scene["op"] == "pickup"
        and scene.get("target")
    ):
        clause = scene["clause"]
        if len(clause) < len(text):
            candidate = parse(clause)
            if (
                candidate
                and candidate.get("ground")
                and candidate.get("target") == scene["target"]
            ):
                return dict(candidate, background=True)
    if request := intents.request_after_background(text):
        if TRIGGER.search(request) and not TRIGGER.search(line.split(",")[0]):
            line = (
                unicodedata.normalize("NFKC", request)
                .casefold()
                .replace(" ", "")
                .strip("。!~")
            )
    line = line.replace("这些金币", "金币").replace("那些金币", "金币")
    nouns = list(NOUN.finditer(line))
    if len(nouns) != 1:
        return reject()
    m = nouns[0]
    noun = NAMES[m[0]]
    rest = line[: m.start()] + "@" + line[m.end() :]
    rest = re.sub(
        r",(?:剩下的|别的|其他(?:东西|的)|其余的)(?:不要|不碰|别碰|留在这|先不动|不动)$",
        "",
        rest,
    )
    rest = re.sub(r"(?<=[捡拿拾拣走收])个(?=@)", "一个", rest)
    rest = re.sub(r"^哎[,，]?|^诶|,?(?:谢谢|谢啦|备用)$", "", rest)
    rest = re.sub(r"^就地|^让我|^帮忙|^来,|^麻烦你|^咱们", "", rest)
    rest = re.sub(
        r"(?<=[@])(?:的话|也|要)(?=我|帮|只|拿|收|[0-9两一二三四五六七八九十])",
        "",
        rest,
    )
    rest = rest.replace("俩", "2").replace("仨", "3")
    rest = re.sub(r"(?<=@)[x×](?=[0-9])", "", rest)
    rest = (
        rest.replace("一下", "")
        .replace("这一格", "这格")
        .replace("这一堆", "这堆")
        .replace("这一堆里", "这堆里")
    )
    rest = re.sub(r"数量(?:设为)?([0-9零一二两三四五六七八九十]+)$", r"\1个", rest)
    if (
        rest.count("@") != 1
        or not re.fullmatch(r"[\u3400-\u9fff0-9@,]+", rest)
        or VETO.search(rest)
    ):
        return reject()
    amounts = list(AMOUNT.finditer(rest))
    intent = dict(op="pickup", target=noun, ground=True)
    if amounts:
        if len(amounts) != 1:
            return reject()
        a = amounts[0]
        value = a["value"]
        if value.startswith("0") or not a["unit"] and not value.isdecimal():
            return reject()
        intent = intents._repeat("pickup_some", value, target=noun, ground=True)
        if intent["op"] == "unsafe":
            return reject()
        rest = rest[: a.start()] + "#" + rest[a.end() :]
    rest = re.sub(rf"[这那]{UNIT}(?=@)|[这那](?=#@)", "", rest)
    rest = re.sub(
        r"(?<=[@#])(?:,|里(?=挑|抽))|,(?=[我只就先帮给捡拾拣带拿收装])", "", rest
    )
    rest = re.sub(r"(?:捡|拾)(?:进|到|入)(?:背包|包)里?", "捡起", rest)
    if re.fullmatch(
        rf"(?:{PREFIX}|{SOURCE}){{0,5}}{VERB}(?:{PREFIX}|{SOURCE}){{0,5}}(?:#?@|@#?){TAIL}*",
        rest,
    ) or re.fullmatch(
        rf"(?:{PREFIX}|{SOURCE}){{0,5}}#?@(?:{PREFIX}|{SOURCE}){{0,5}}{VERB}#?{TAIL}*",
        rest,
    ):
        return intent
    rest = re.sub(SOURCE, "", rest)
    rest = re.sub(r"^就地|^让我|^掉在|^掉的|^掉", "", rest)
    rest = (
        rest.replace("收回", "收")
        .replace("收到包里", "收")
        .replace("捡下", "捡")
        .replace("捡着", "捡")
    )
    if len(PICK.findall(rest)) + len(OTHER.findall(rest)) != 1:
        return reject()
    if re.fullmatch(
        rf"{PREFIX}{{0,5}}(?:{TAKE}(?:#?@|@#?)|#?@{PREFIX}{{0,5}}{TAKE}#?){TAIL}*", rest
    ):
        return intent
    if not re.fullmatch(r"[\u3400-\u9fff@#,]{2,36}", rest):
        return reject()
    return dict(intent, uncertain=True)
