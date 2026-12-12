"""Interpret a retained amount, and convert it only against an approved source stack."""

import re
import unicodedata

import actions
import dialogue
import inventory
import portions
import sacks

KEEP = actions.RESERVES
_VERBS = {"stash_keep": "存入麻袋", "retrieve_keep": "取到身上", "drop_keep": "放到地上"}
_KEEP = re.compile(r"保留|留下来|留下|留着|留出|留住|留|只剩下?|随身带着?|只带着?|只拿着?")
_REST = re.compile(r"剩下来的?|剩下的?|余下的?|剩余的?|其余的?|其他的?|其它的?|多余的?|剩的|余者|余量")
_SOURCE = re.compile(r"我?(?:身上|手上|手头|手里|背包里?|包里|随身|身边|自己)")
_PREFIX = re.compile(r"^(?:麻烦你?|请你?|帮我|给我|替我|我想要?|我要|我得|先|就|只|把|将|我的|这次|现在|这回){0,6}")
_SIMPLE = r"(?:I|S|B|的|,|只|就|给我|我|在|把|将|先){0,9}"
_DIRECT = re.compile(rf"{_SIMPLE}KQ{_SIMPLE}R(?:都|全|全部|全都|统统|把|给我|就|直接|先|,)*([PTD])")
_STASH = re.compile(r"(?:放|装|存|塞|放置|搁|收|挪|移|丢|藏)(?:到|进|入|回|在)?B|(?:放|收|装)袋")
_TAKE = re.compile(r"(?:拿|取|掏|摸|抽)(?:出来?|回来?|回到?S|到S|走)|(?:挪|移|带)回S")
_DROP = re.compile(r"(?:放|丢|扔|搁|撂|抛|卸)(?:在|到|回|去)?(?:地上|地面上?|脚下|原地)|放下|丢下|扔下|丢掉|扔掉")
# Only known tokens in a complete request are allowed to reach the optional classifier.
_FILLER = re.compile(
    r"给我|替我|帮我|帮忙|我想|我要|让我|给自己|只要|仅仅|只需|只用|只想|"
    r"全部|全都|一律|统统|通通|全数|尽数|直接|都|全|就|先|只|仅|"
    r"这一组|这组|这些|这堆|把|将|从|往|在|的|我|来|,|备用|应急|随身|够了"
)
_HINT = re.compile(r"留|只剩|只带|随身带|只拿|余下|其余|剩下|剩余|多余|除.{0,8}外")
_EDIT = re.compile(
    r"(?:等等,?|不对,?|我改主意了,?|算了,?改成|改一下,?)?"
    r"(?:还是|那就|这次|现在|请|帮我|给我|把|我|先|就|只|改成|改为|改到|换成|换为|换到|改|得|要|再){0,6}"
    r"(?:在)?([SB])?(?:就|只|给我|还是|要|改为|改成|改到|改|换成|先){0,4}"
    r"(?:保留|留下|留出|留着|留|留的数量|保留量)(?:改成|改为|改到|换成|调到|为|成|到|在)?([SB])?Q"
    r"(?:留着|留在|在)?([SB])?(?:就够了?|就好|就行了?|不动|备用)?"
)


def rejected():
    return dict(op="unsafe", reserve_error=True)


def _clean(text):
    normalized = unicodedata.normalize("NFKC", text)
    if not text.isprintable() or len(text) > 160 or portions._NUM_GAP.search(normalized):
        return ""
    return portions._END.sub("", portions.compact(text))


def parse(text, broad=True):
    """A quantity of this kind must never fall through to a command to move that quantity."""
    if not _HINT.search(text):
        return None
    s = _clean(text)
    if not re.search(r"留|只剩", s) and not _REST.search(s):
        return None
    if not re.fullmatch(r"[\u3400-\u9fff0-9,]+", s):
        return rejected()
    amounts = list(portions._AMOUNT.finditer(s))
    nouns = list(portions._NOUN.finditer(s))
    if len(amounts) != 1 or len(nouns) != 1:
        return rejected()
    amount, target = portions.quantity(amounts[0]), nouns[0][0]
    generic = "麻袋" not in s
    s = portions._NOUN.sub("I", portions._AMOUNT.sub("Q", s))
    s = _REST.sub("R", s)
    s = _KEEP.sub("K", s)
    s = _SOURCE.sub("S", portions._BAG.sub("B", s))
    s = _PREFIX.sub("", s)
    if not s or s.count("I") != 1 or s.count("R") != 1 or s.count("K") != 1:
        return rejected()
    s = _DROP.sub("D", _STASH.sub("P", _TAKE.sub("T", s)))
    verbs = re.findall("[PTD]", s)
    if len(verbs) != 1:
        return rejected()
    verb = verbs[0]
    if (verb == "T" and s.count("B") != 1) or (verb != "T" and "B" in s):
        return rejected()
    # Do not conflate the current amount, the amount to move and the amount to keep.
    compact = _FILLER.sub("", s)
    core = re.sub("[ISB]", "", compact)
    if core not in ("KQR" + verb, "QKR" + verb, "R" + verb + "KQ", "R" + verb + "QK"):
        return rejected()
    if verb == "T" and "S" in compact.partition("R")[0]:
        return rejected()
    simple = bool(_DIRECT.fullmatch(s))
    if not simple and not broad:
        return rejected()
    op = {"P": "stash_keep", "D": "drop_keep", "T": "retrieve_keep"}[verb]
    plan = dict(op=op, count=amount, target=target)
    if generic and verb != "D":
        plan["generic_bag"] = True
    if not simple:
        plan["broad"] = True
    return plan


def movement(intent):
    """Bind the retained amount to a verified stack. The public label always records the remainder."""
    op, n = intent["op"], intent.get("count")
    item = intent.get("expected")
    if op not in KEEP or type(n) is not int or not 1 <= n <= 20 or not item:
        return None
    moved = item["count"] - n
    if not 1 <= moved <= 20 or not intent.get("target") or (op != "drop_keep" and not intent.get("bag")):
        return None
    return dict(intent, op=op.removesuffix("_keep") + "_some", count=moved, bound=True)


def describe(intent):
    item, n, op = intent["expected"], intent["count"], intent["op"]
    source = "袋内" if op == "retrieve_keep" else "身上"
    return (
        f"{item['name']} · {source}共 {item['count']} · 留 {n} · "
        f"{_VERBS[op]} {item['count'] - n}"
    )


def panel(intent):
    n, limit = intent["count"], intent["expected"]["count"]
    choices = [
        f"改成留{k}份"
        for k in (1, 2, 3, 4)
        if k != n and 1 <= limit - k <= 20
    ]
    return dict(kind="edit", transfer=True, keep=True, summary="待确认 · " + describe(intent), examples=choices[:2])


def offer(game, intent, item, bag=None):
    plan = dict(intent, expected=item.copy())
    if bag:
        plan["bag"] = bag.copy()
    if not movement(plan):
        if plan["op"] == "retrieve_keep":
            game.press("\x1b")
        return f"这组共有 {item['count']}。保留和移动的数量都要在 1 到 20 之间。没有移动物品。"
    game.ask("confirm", plan)
    prefix = "模型建议" if intent.get("learned") else "请核对"
    return f"{prefix}「{describe(plan)}」。确定执行吗？"


def offer_drop(game, intent):
    if not game.refresh():
        return game.hint()
    matches = inventory.candidates(game.items, "drop", intent.get("target"))
    if len(matches) != 1 or matches[0]["slot"] or "unpaid" in matches[0]["raw"]:
        return "无法确认唯一且可放下的物品。没有执行。"
    return offer(game, intent, matches[0])


def handles(prior, text):
    return prior["op"] in KEEP or (
        prior["op"] in sacks.OPS | {"drop_some", "drop"} and _HINT.search(text)
    )


def correction(text, prior):
    """Switch from a moved quantity only on explicit keep wording. Never infer the other way."""
    s = _clean(text)
    if not s:
        return None
    op = prior["op"].split("_")[0] + "_keep"
    n = dialogue.amount(s) if prior["op"] in KEEP else None
    if n is None:
        quantities = list(portions._AMOUNT.finditer(s))
        if len(quantities) != 1:
            return None
        shape = _SOURCE.sub("S", portions._BAG.sub("B", portions._AMOUNT.sub("Q", s)))
        m = _EDIT.fullmatch(shape)
        if not m or ("S" in shape if op == "retrieve_keep" else "B" in shape):
            return None
        n = portions.quantity(quantities[0])
    plan = dict(prior, op=op, count=n, followup=True)
    if movement(plan) and not (op == prior["op"] and n == prior.get("count")):
        return plan
    return None


def reply(game, text, prior, answer):
    taking = prior["op"].startswith("retrieve")
    if taking and not sacks._menu(game.frame, "Take out what?"):
        return "取出菜单有变化，请重新选择。"
    if not taking and game.frame.mode != "play":
        return "画面有变化，请重新选择。"
    changed = game.clock.measure("parse_ms", correction, text, prior)
    if changed:
        game.intent, game.source = changed, "改口"
        game.ask("confirm", changed)
        return f"改为「{describe(changed)}」。请重新确认或取消，尚未转移。"
    if taking:
        game.press("\x1b")
    cancelled = answer in ("cancel", "no")
    game.intent = dict(op="cancel" if cancelled else "unsafe")
    if cancelled:
        return "已取消，没有移动物品。"
    return "未能核实要保留的数量，原提议已取消。没有移动物品。"
