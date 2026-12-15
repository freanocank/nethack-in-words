"""A scorer can authorize a read, never supply a location, quantity or item."""

import math
import re
import unicodedata

import stock_count as stock

_SIGNAL = re.compile(r"多少|几|数量|总数|数[一下数]|清点|盘点")
_SCOPE = re.compile(stock._PLACE)
_ITEM = re.compile(stock._NOUN)
# Unknown scope, modifiers and instructions cannot be inferred from a count.
_CONFLICT = re.compile(
    r"这层|那层|房间|这边|那边|附近|远处|周围|周边|前面|后面|隔壁|旁边|楼上|楼下|左|右|"
    r"宠物|狗|猫|同伴|别人|店|箱|柜|抽屉|别处|其他|其它|另|所有地方|一共三处|分别在哪|"
    r"祝福|诅咒|未鉴定|已鉴定|普通|新的|旧的|没付|未付|腐烂|坏的|新鲜|"
    r"还是|或者|除[去开了]|只算|忽略|不要算|不算|不含|包括|加减|相比|[0-9]|"
    r"拿|取|捡|拾|掏|放下|放进|存入|扔|丢|吃|喝|穿|戴|买|卖|走|移动|打开|关上|"
    r"多了|(?<!多)少了|差[了几]|多出|少掉|增加|减少|变化|才算|一样|上层|下层|几种|"
    r"谁|何必|难道|凭什么|干[嘛吗]|哪有|哪里|何时|为什么|有必要|用得着|为啥|"
    r"[他她它人]说|[他她人]问|有人|转述|引[用述]|原话|听到|写着|比如|假定|"
    r"按键|怎么|如何|快捷键|命令|系统|[「」“”\"@#;:]"
)


# After a transfer, allow discourse and count words around the literal location.
# Unknown content could introduce a different item or a different unit of time.
_FILLER = re.compile(
    r"请|麻烦|劳驾|帮忙|帮|我|你|给|那|先|再|想知道|告诉|报个数|报一下|报下|说说|"
    r"看一看|看看|看|查查|查|确认|核对|清点|盘点|数数|数|一下|下|一眼|现在|目前|"
    r"到底|究竟|一共|总共|合计|加起来|各自|各|分别|合起来|算起来|一起|这下|"
    r"带着|放着|装着|存着|剩下|剩|还|有|是|了|的|来着|呀|呗|呢|啊|吧|吗|"
    r"之前|以前|刚才|刚刚|上次|稍后|等会|别|不用|不要|如果|假如|要是|应该|需要|"
    r"够|能|才|就|[?,!。]"
)


def omitted(line, locations):
    outer = line[: locations[0].start()] + "@" + line[locations[-1].end() :]
    tokens = list(re.finditer(rf"{stock.queries._HOW_MANY}|数量|总数", outer))
    if len(tokens) != 1:
        return False
    token = tokens[0]
    # Keep the boundaries so words on opposite sides cannot form a new word.
    residual = outer[: token.start()] + "#" + outer[token.end() :]
    return _FILLER.sub("", residual) in ("@#", "#@")


def candidate(text, recent=None):
    if not 0 < len(text) <= 64 or not text.isprintable():
        return
    line = unicodedata.normalize("NFKC", text).replace(" ", "")
    if not _SIGNAL.search(line) or _CONFLICT.search(line):
        return
    locations = list(_SCOPE.finditer(line))
    if not 1 <= len(locations) <= 3:
        return
    # Multiple locations need an explicit conjunction, e.g. 地上和麻袋里.
    for first, second in zip(locations, locations[1:]):
        if not re.fullmatch(stock._JOIN, line[first.end() : second.start()]):
            return
    tokens = [
        next(k for k, pattern in stock._PLACES.items() if re.fullmatch(pattern, loc[0]))
        for loc in locations
    ]
    sources = "".join(k for k in stock.LABELS if k in tokens)
    if len(sources) != len(tokens):
        return
    subject = _SCOPE.sub("@", line)
    items = _ITEM.findall(subject)
    if not items and recent and omitted(line, locations):
        if stock.wrong_unit(line, recent):
            return dict(
                op="unsafe",
                stock_error=f"刚才移动的是「{recent}」。请核对单位或指定其他物品。",
            )
        return dict(
            op="inspect", target=recent, stock_sources=sources, stock_reference=True
        )
    if len(items) != 1 or len(items[0]) < 2 or items[0] == "麻袋":
        return
    if re.search("背包|行囊|袋|脚|地上|包里|身上|物品栏", _ITEM.sub("#", subject)):
        return
    return dict(op="inspect", target=items[0], stock_sources=sources)


def recognize(text, clock, scorer, recent=None):
    plan = clock.measure("parse_ms", candidate, text, recent)
    if not plan or plan.get("stock_error"):
        return plan
    try:
        score = clock.measure("model_ms", scorer, text)
        if math.isfinite(score) and scorer.threshold <= score <= 1.0:
            return dict(plan, stock_model=True)
        # The generic adviser may turn a rejected question about an earlier
        # state into an unrelated inventory command. Keep this turn read-free.
        draft = f"{stock.title(plan['stock_sources'])}有多少{plan['target']}？"
        return dict(
            op="unsafe",
            stock_model=True,
            stock_draft=draft,
            stock_error=f"没有查看物品。如果想查当前数量，可以问「{draft}」。",
        )
    except Exception as error:
        return dict(
            op="unsafe",
            stock_error="没能核实清点请求，请换个说法。",
            error=type(error).__name__,
            stock_model=True,
        )
