"""Read-only procedural questions that do not mention a keyboard."""

import re
import unicodedata

import key_help
import route_words

QUERY = re.compile(
    r"怎么|如何|怎样|咋|教(?:一?下)?我|教教|操作方法|"
    r"(?:指令|命令|操作|口令).{0,5}(?:哪|什么|啥|叫)|"
    r"(?:什么|啥|哪个|哪条).{0,4}(?:指令|命令|操作|口令)|"
    r"(?:输|输入|敲).{0,4}(?:哪|什么|啥)|不会.{1,12}怎么办"
)
EXCLUDE = re.compile(
    r"为什|为啥|怎么(?:会|没|不|还|又|总|老|只|一直|这么|那么|回事)|"
    r"该不该|要不要|合适|安全吗|后果|危险|概率|失败|不成功|没法|为什么|"
    r"会怎样|怎么样|如何才能知道|多久|怎么知道|怎么判断|如何判断|怎么选|"
    r"示范|自动|设置|更改|修改|改名|切换|读档|恢复|记录|日志|"
    r"不用|别(?:给|再|说|教|回答|解释|动)|不想|没叫|没有问|问过|问我|问的是|"
    r"我会|我知道|我懂|已经会|听说|转述|引用|说过|怎么说|怎么翻译|"
    r"他说|她说|他问|她问|别人|朋友|例如|比如|原话|这句话|[「」『』“”《》]|"
    r"先.+再|同时|然后|接着|顺便|再把|两个|都讲|还是|或者|取消|算了|改口|不对|"
    r"直接(?:给我|帮我|替我)|(?:帮我|替我)直接|麻烦你执行"
)


def question(text):
    return (
        isinstance(text, str)
        and text.isprintable()
        and 1 <= len(text) <= 80
        and bool(QUERY.search(text))
    )


def candidate(text):
    """Fixed gate used to generate the smaller training split."""
    if not question(text) or key_help.KEY.search(text):
        return False
    s = unicodedata.normalize("NFKC", text).replace(" ", "")
    if EXCLUDE.search(s):
        return False
    route = route_words.parse(s)
    return not (route and (route["op"] == "path" or route.get("recover_path")))


SETTINGS = re.compile(r"目录|文件|备份|修改|改成|改变|切换|关闭自动")
UNSUPPORTED = re.compile(
    r"没让|没叫|不保留|丢给|交给|送给|递给|目录|文件|备份|加载|读出|"
    r"怎么.{0,10}没|怎么.{0,12}又|一直|连续|直到|满血|"
    r"修改|改成|改变|切换|关闭自动|退出.{0,5}不存|"
    r"重量|价值|价格|属性|安全|踢|箱|麻袋|锁|容量|上限|物品描述|"
    r"(?:别人|室友|同学|同事)问|谁告诉你|告诉过你|你说过|明白了|"
    r"是不是|能不能吃|如何知道|怎么有|咋看着|怎么变|怎么绕|"
    r"一起|同时|再(?:上|下|吃|捡|用|去|走|开|关|拿)"
)


def live_candidate(text):
    return candidate(text) and not UNSUPPORTED.search(
        unicodedata.normalize("NFKC", text).replace(" ", "")
    )


def combine(model):
    """A lexical match permits the lower, development-calibrated threshold."""

    def predict(text):
        topic, p = model(text)
        if topic == rules(text)[0] or p >= model.threshold:
            return topic, p
        return "none", p

    predict.kind = "combined"
    predict.threshold = 0.8
    return predict


def consensus(model):
    """A model can veto a rule, never replace its object with another one."""

    def predict(text):
        proposed = rules(text)[0]
        if proposed == "none":
            return "none", 1.0
        topic, p = model(text)
        return (topic if topic == proposed else "none"), p

    predict.kind = "consensus-" + model.kind
    predict.threshold = 0.8
    return predict


def rules(text):
    clean = unicodedata.normalize("NFKC", text).replace(" ", "")
    if re.search(r"盖住|压住", clean) and "格" in clean:
        return "look", 1.0
    return key_help.subject(clean) or "none", 1.0


rules.threshold = 1.0
rules.kind = "rules"


def resolve(text, guide, clock):
    """A missed, ambiguous or failed classification never dispatches an action."""
    request = dict(op="help", key_query=True)
    try:
        topic, score = clock.measure(
            "parse_ms" if guide is rules else "model_ms", guide, text
        )
        if guide is not rules:
            request["guide_model"] = guide.kind
        if topic not in key_help.GUIDE or not guide.threshold <= score <= 1:
            return request
        if topic in ("open", "close", "move"):
            focus = getattr(guide, "direction_text", None)
            side = key_help.direction(focus(text) if focus else text)
            if side:
                request["key_direction"] = side
    except ValueError:
        return request
    except Exception as exc:
        return dict(request, error=type(exc).__name__)
    return dict(request, key_topic=topic)
