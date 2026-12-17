"""Human-directed interpreter for a single, local vanilla NetHack session."""

import json
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from time import monotonic

import actions
import approach_words
import arrival_gold as landed
import collect_gold
import contextual
import dialogue
import door_position
import doors
import gear_dialogue as kit
import glance
import ground_dialogue
import ground_pickup
import ground_words
import howto
import intents
import inventory
import key_help
import letter_choice
import locate
import meal_choice
import meals
import menu_page
import pet_pause
import pickup_setting
import pack_topup
import portions as transfers
import predictors
import quantity_edit
import queries
import reserve
import route_steps as stepping
import route_walk
import route_words
import sacks
import spoken_actions
import stock_count
import stock_goal
import stock_request
import stock_question
import stock_take as taking_stock
import surroundings
import transfer_preview
import target_words
import rest_until
import turn_watch
import walk_resume
from actions import ITEMS, NAMES
from nhtty import DIR_CN, DIRECTIONS, OFFSET, Tty
from study import Clock, Study, compact_context

KEYS = dict(
    look=":",
    glance=";",
    inspect="i",
    autopickup="@",
    adjust="#adjust\r",
    balance="$",
    search="s",
    wait=".",
    open="o",
    close="c",
    kick="\x04",
    pickup=",",
    drop="d",
    drop_some="d",
    takeoff="T",
    wear="W",
    puton="P",
    remove="R",
    wield="w",
    apply="a",
    stash="a",
    retrieve="a",
    stash_some="a",
    retrieve_some="a",
    sack_contents="a",
    eat="e",
    drink="q",
    read="r",
    zap="z",
    throw="t",
    ascend="<",
    descend=">",
    engrave="E",
    pay="p",
    save="S",
    discoveries="\\",
    name="C",
    cast="Z",
    swap="x",
    travel="_",
    talk="#chat\r",
    status="\x18",
    history="\x10",
)
for _op in "jump sit wipe ride offer rub tip turn dip loot untrap pray".split():
    KEYS[_op] = "#" + _op + "\r"
# Retaining a quantity uses the same native action as moving its complement.
for _op in actions.RESERVES:
    KEYS[_op] = KEYS[_op.removesuffix("_keep") + "_some"]
CONFIRM = set("drop drop_some eat drink read throw zap pray offer tip dip rub".split())
# Never answer an unrelated prompt (e.g. eating off the floor) with a bag letter.
QUESTIONS = {
    "wear": "wear",
    "takeoff": "take off",
    "puton": "put on",
    "remove": "remove",
    "wield": "wield",
    "apply": "use|apply",
    "eat": "eat",
    "drink": "drink|quaff",
    "read": "read",
    "zap": "zap",
    "throw": "throw",
    "drop": "drop",
    "drop_some": "drop",
    "dip": "dip",
    "offer": "sacrifice|offer",
    "rub": "rub",
    "tip": "tip",
}
PROMPTS = {
    "direction": "请选择方向。",
    "item": "请按游戏提示选物品，可以输入背包字母。",
    "menu": "请在菜单中选一项或翻页。",
    "more": "还有下一页，按回车继续。",
    "yesno": "请确认游戏里的提问。",
    "prompt": "请按上面的游戏提示选择，可用原版按键。",
}
MESSAGES = {
    "You already found a monster.  Use 'm' prefix to force another search.": "身旁已有怪物，原版暂停了搜索。",
    "There is a staircase up out of the dungeon here.": "脚下是通往地城外的上行楼梯。",
    "You see no door there.": "那里没有门。",
    "That door is already open.": "门已经开了。",
    "The door opens.": "门打开了。",
    "The door closes.": "门关上了。",
    "This door is locked.": "门锁着。",
    "Never mind.": "已取消。",
    "There is nothing here to pick up.": "脚下没有可捡的物品。",
    "There is nothing here to loot.": "脚下没有可以打开的容器。",
    "You can't go down here.": "这里不能下楼。",
    "You can't go up here.": "这里不能上楼。",
    "You see no objects here.": "脚下没有物品。",
}
PROFILE = Path(__file__).resolve().parent / ".local" / "中文游玩"


class Adviser:
    # Keep all MLX calls on one thread. The game and its item letters never enter the prompt.
    def __init__(self, model, *, checkpoint=None, collect_gold=False):
        self.model = predictors.NAMES[model]
        self.extended = model in ("mini5", "mini6", "mini7", "mini7fast", "mini9", "mini11", "mini13", "mini14", "mini15")
        self.replies = model in ("mini7", "mini7fast", "mini9", "mini11", "mini13", "mini14", "mini15")
        self.route_steps = model == "mini15"
        self.routes = model in ("mini14", "mini15")
        self.locates = model == "mini13"
        self.glances = model == "mini11"
        self.reserves = model == "mini9"
        self.fast_replies = model == "mini7fast"
        self.context = model in ("context-mini", "context-qwen", "hybrid")
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="nl")
        self.loader = self.pool.submit(predictors.build, model, checkpoint=checkpoint, collect_gold=collect_gold)

    def status(self):
        if not self.loader.done():
            return "加载中"
        if self.loader.exception():
            return "仅规则"
        return "就绪"

    def pickup_classifier(self):
        return self._branch("build_pickup_settings")

    def request_classifier(self):
        return self._branch("build_stock_requests")

    def total_classifier(self):
        return self._branch("build_stock_goals")

    def forecast_classifier(self):
        return self._branch("build_forecast")

    def pair_classifier(self):
        return self._branch("build_pair_edits")

    def _branch(self, factory):
        loaded = self.pool.submit(lambda: getattr(self.loader.result(), factory)())

        def classify(text):
            prediction = self.pool.submit(lambda: loaded.result()(text)).result(timeout=5)
            classify.threshold = loaded.result().threshold
            return prediction

        classify.threshold = 1.0
        return classify

    def suggest(self, text):
        return self.pool.submit(lambda: self.loader.result()(text)).result(timeout=35)

    def reply(self, op, text):
        return self.pool.submit(lambda: self.loader.result().reply(op, text)).result(timeout=35)

    def step(self, text):
        def classify():
            head = self.loader.result().step
            return head(text) >= head.threshold

        return self.pool.submit(classify).result(timeout=5)

    def has_fetch(self):
        return self.status() == "就绪" and hasattr(self.loader.result(), "fetch")

    def fetch(self, text):
        def classify():
            head = self.loader.result().fetch
            return head.threshold <= head(text) <= 1

        return self.pool.submit(classify).result(timeout=5)

    def path(self, text):
        def classify():
            head = self.loader.result().path
            return head(text) >= head.threshold

        return self.pool.submit(classify).result(timeout=5)

    def locate(self, text):
        def classify():
            head = self.loader.result().locate
            kind, confidence = head(text)
            return kind if confidence >= head.threshold else "stop"

        return self.pool.submit(classify).result(timeout=5)

    def glance(self, text):
        def classify():
            head = self.loader.result().glance
            return head(text) >= head.threshold

        return self.pool.submit(classify).result(timeout=5)

    def keep(self, text):
        def classify():
            head = self.loader.result().keep
            kind, score = head(text)
            return kind if score >= head.threshold else "stop"

        return self.pool.submit(classify).result(timeout=5)

    def route(self, text):
        return self.pool.submit(lambda: self.loader.result().route(text)).result(timeout=35)


def item_label(i):
    return f"{i['letter']} · {i['name']}"


def question_matches(op, frame):
    return frame.mode == "item" and bool(
        re.search(
            r"(?:want to|like to|wish to) (?:" + QUESTIONS[op] + r")\b",
            frame.prompt,
            re.I,
        )
    )


def short_status(frame):
    s = frame.stats
    return (
        (
            f"生命 {s['hp']}/{s['maxhp']}，魔力 {s['pw']}/{s['maxpw']}，防御 AC {s['ac']}，"
            f"经验等级 {s['xl']}，第 {s['turn']} 回合。"
        )
        if s
        else "当前没有显示人物状态。"
    )


class Adventure:
    walk_edits = False
    spoken_walk = False
    stair_walk = False
    spoken_targets = False
    avoid_retrace = False
    pet_wait = False
    resume_walk = False
    stopped_walk = None
    door_walk = False
    gold_walk = False
    gold_choice = False
    collect_gold = False
    watch_turns = False
    review_context = False
    dialogue_mode = False
    portions = False
    reserves = False
    broad_reserves = True
    quick_cursor = False
    walk_plan = None
    ground_receipt = None
    arrival_gold = False
    gold_arrival = None
    ground_info = None
    reuse_floor = False
    ground_followups = False
    ground_snapshot = None
    ground_edit_filter = None
    key_help = False
    guide = None
    key_tip = None
    door_filter = None
    pickup_settings = False
    setting_focus = setting_filter = None
    letter_edits = False
    letter_conflict = None
    gear_dialogue = False
    recent_armor = None
    armor_receipt = None
    spoken_commands = False
    action_filter = None
    approach_filter = None
    door_review = False
    door_focus = None
    door_blocked = False
    meal_review = False
    meal_list = False
    meal_snapshot = None
    meal_filter = None
    check_meal_spans = False
    meal_words = False
    fast_meals = False
    meal_blocked = None
    meal_receipt = None
    ground_roles = False
    ground_slot_filter = None
    ground_pickups = False
    pickup_filter = None
    route_steps = False
    step_filter = None
    broad_steps = True
    routes = False
    stock_take = False
    recount = False
    last_transfer = None
    transfer_receipt = None
    stock_filter = None
    stock_counts = False
    stock_focus = None
    stock_info = None
    pack_counts = False
    broad_routes = True
    check_routes = False
    path_info = None
    map_focus = None
    locates = False
    broad_locates = True
    check_locates = False
    locate_info = None
    glances = False
    broad_glances = True
    glance_info = None
    pack_goals = False
    pack_goal_filter = None
    pack_edit_filter = None
    direct_goals = False
    request_filter = None
    stock_goals = False
    total_filter = None
    transfer_previews = False
    preview_filter = None
    paired_edits = False
    pair_filter = None
    revisions = False
    edit_filter = None
    focus = None

    def __init__(
        self,
        home=PROFILE,
        ai=True,
        player=None,
        model="qwen",
        fast_tty=False,
        role="valkyrie",
        review_context=False,
        dialogue_mode=False,
        portions=False,
        reserves=False,
        revisions=False,
        transfer_previews=False,
        tuned_previews=False,
        pack_goals=False,
        pack_goal_filter=None,
        direct_goals=False,
        tuned_requests=False,
        stock_goals=False,
        tuned_goals=False,
        paired_edits=False,
        tuned_pairs=False,
        edit_filter=None,
        glances=False,
        locates=False,
        check_locates=False,
        routes=False,
        check_routes=False,
        route_steps=False,
        step_filter=None,
        ground_pickups=False,
        pickup_filter=None,
        ground_followups=False,
        reuse_floor=False,
        ground_edit_filter=None,
        meal_review=False,
        meal_filter=None,
        meal_words=False,
        fast_meals=False,
        ground_roles=False,
        ground_slot_filter=None,
        meal_list=False,
        door_review=False,
        door_filter=None,
        pickup_settings=False,
        tuned_settings=False,
        letter_edits=False,
        gear_dialogue=False,
        spoken_commands=False,
        action_filter=None,
        approach_filter=None,
        key_help=False,
        guide=None,
        watch_turns=False,
        walk_edits=False,
        spoken_walk=False,
        stair_walk=False,
        spoken_targets=False,
        resume_walk=False,
        pet_wait=False,
        avoid_retrace=False,
        door_walk=False,
        gold_walk=False,
        gold_choice=False,
        pack_counts=False,
        stock_counts=False,
        stock_take=False,
        recount=False,
        stock_filter=None,
        collect_gold=False,
        arrival_gold=False,
    ):
        self.watch_turns = watch_turns
        self.walk_edits = walk_edits and watch_turns and route_steps
        self.spoken_walk = self.walk_edits and spoken_walk
        self.stair_walk = stair_walk and route_steps and watch_turns
        self.door_walk = door_walk and door_review and route_steps and watch_turns
        self.gold_walk = gold_walk and route_steps and watch_turns
        self.gold_choice = gold_choice and self.gold_walk
        self.stock_counts = stock_counts
        self.recount = recount and stock_counts
        self.stock_filter = stock_filter if stock_counts else None
        self.pack_counts = pack_counts or stock_counts
        self.guide = guide
        self.key_help = key_help or guide is not None
        self.door_review = door_review
        self.door_filter = door_filter
        self.resume_walk = resume_walk and watch_turns and route_steps
        self.pet_wait = pet_wait and self.resume_walk
        self.avoid_retrace = avoid_retrace and self.resume_walk
        self.stopped_walk = None
        self.spoken_targets = spoken_targets and (self.stair_walk or self.gold_walk)
        self.pickup_settings = pickup_settings
        self.letter_edits = letter_edits
        self.gear_dialogue = gear_dialogue or letter_edits
        self.spoken_commands = spoken_commands or action_filter is not None
        self.action_filter = action_filter
        self.approach_filter = approach_filter if self.door_walk or self.spoken_targets else None
        self.meal_review = meal_review or meal_list
        self.meal_list = meal_list
        self.meal_filter = meal_filter
        self.meal_words = meal_words
        self.fast_meals = fast_meals
        self.ground_roles = ground_roles
        self.ground_slot_filter = ground_slot_filter
        self.reuse_floor = reuse_floor
        self.ground_followups = ground_followups or reuse_floor or ground_roles
        self.ground_edit_filter = ground_edit_filter
        self.ground_pickups = ground_pickups or self.ground_followups
        self.pack_goals = pack_goals and self.ground_followups
        self.collect_gold = collect_gold and self.gold_walk and self.ground_pickups
        self.arrival_gold = arrival_gold and self.collect_gold
        self.pickup_filter = pickup_filter
        self.route_steps = route_steps
        self.step_filter = step_filter
        routes = routes or route_steps
        self.routes = routes
        self.check_routes = check_routes
        locates = locates or routes
        self.locates = locates
        self.check_locates = check_locates
        glances = glances or locates or self.door_review
        self.quick_cursor = fast_tty and glances
        self.glances = glances
        revisions = revisions or glances
        self.transfer_previews = transfer_previews and revisions
        self.stock_goals = stock_goals and self.transfer_previews
        self.direct_goals = direct_goals and self.stock_goals
        self.paired_edits = paired_edits and revisions
        self.revisions = revisions
        self.edit_filter = edit_filter
        reserves = reserves or revisions
        self.review_context = review_context
        self.dialogue_mode = dialogue_mode or portions or reserves
        self.portions = portions or reserves
        self.stock_take = stock_take and stock_counts and self.ground_pickups and self.portions
        self.reserves = reserves
        self.tty = Tty(home, player, persistent=fast_tty, role=role)
        self.logs = self.tty.home / "记录"
        self.logs.mkdir(exist_ok=True, mode=0o700)
        self.path = self.logs / (
            datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2) + ".jsonl"
        )
        self.adviser = Adviser(model, collect_gold=self.collect_gold) if ai else None
        if tuned_goals and self.adviser and self.stock_goals:
            self.total_filter = self.adviser.total_classifier()
        if self.pack_goals:
            self.pack_goal_filter = pack_goal_filter or self.total_filter
            self.pack_edit_filter = self.total_filter or pack_goal_filter
        if self.direct_goals:
            self.request_filter = self.adviser.request_classifier() if tuned_requests and self.adviser else self.total_filter
        if tuned_previews and self.adviser and self.transfer_previews:
            self.preview_filter = self.adviser.forecast_classifier()
        if tuned_pairs and self.adviser and self.paired_edits:
            self.pair_filter = self.adviser.pair_classifier()
        if tuned_settings and self.adviser and self.pickup_settings:
            self.setting_filter = self.adviser.pickup_classifier()
        self.study = Study(self.tty.home)
        self.revision = secrets.token_hex(8)
        self.pending = None
        self.events = []
        self.items = []
        self.map_frame = None
        self.frame = None
        self.native = ""
        self.start()

    def start(self):
        self.setting_focus = None
        self.letter_conflict = None
        self.recent_armor = self.armor_receipt = None
        self.stock_focus = self.stock_info = self.last_transfer = None
        self.transfer_receipt = None
        self.key_tip = None
        self.door_focus = None
        self.door_blocked = False
        self.meal_blocked = None
        self.meal_snapshot = None
        self.meal_receipt = None
        self.walk_plan = None
        self.stopped_walk = None
        self.map_focus = None
        self.path_info = None
        self.ground_info = None
        self.locate_info = None
        self.glance_info = None
        self.focus = None
        self.clock = Clock()
        self.pickup_page = None
        self.ground_receipt = None
        self.gold_arrival = None
        self.ground_snapshot = None
        self.last_look = None
        self.preview_cache = None
        self.pending = None
        self.native_menu = False
        self.items = []
        self.map_frame = None
        self.steps = []
        resumed = self.tty.has_save() or self.tty.connected()
        self.frame = self.tty.start()
        before = self.frame
        self.native = self.frame.message
        if self.frame.mode == "play":
            self.refresh()
        welcome = (
            "冒险继续。背包和地图已更新。" if resumed else "已进入地城。试试「包里有啥」或「看看脚下」。"
        )
        if not resumed and any("麻袋" in i["name"] for i in self.items):
            welcome = "试试「把口粮放进麻袋」，确认后输入「看看麻袋里有什么」或「从麻袋里拿出口粮」。"
            if self.portions:
                welcome = "试试「把一份口粮放进麻袋」，再说「改成两份」。确认后，可以「从麻袋里取出一份口粮」。"
            if self.reserves:
                welcome = "试试「身上留一份口粮，剩下的放进麻袋」，再说「改成留两份」。核对要留和要存的数量后再确认。"
            if self.revisions:
                welcome = "试试「把一份口粮放进麻袋」，再说「多存一份」或「改成留两份」。核对变化后再确定。"
        if self.glances and not resumed:
            welcome = "试试「看看宠物」「右上角是什么」，也可以直接点击地图上的符号。"
        if self.locates and not resumed:
            welcome = "输入「宠物在哪」或「标出地上的金币」。点地图上标出的符号，还能查看这一格。"
        if self.routes and not resumed:
            welcome = "点地图上一格，试试「到那里怎么走」。也可以问「宠物在哪」或「到金币怎么走」。"
        self.record(
            "进入地城",
            before,
            {"op": "start"},
            "系统",
            welcome if self.frame.mode == "play" else self.hint(),
        )

    def press(self, key, *, cursor=False):
        self.setting_focus = None
        self.letter_conflict = None
        self.recent_armor = self.armor_receipt = None
        self.key_tip = None
        self.door_focus = None
        self.door_blocked = False
        self.meal_blocked = None
        self.meal_snapshot = None
        self.meal_receipt = None
        self.walk_plan = None
        self.stopped_walk = None
        self.map_focus = None
        before = self.frame
        self.pickup_page = None
        self.ground_receipt = None
        self.gold_arrival = None
        self.transfer_receipt = None
        self.ground_snapshot = None
        self.last_look = None
        sender = self.tty.move_cursor if cursor else self.tty.send
        try:
            self.frame = self.clock.measure("game_ms", sender, before, key)
        except TimeoutError:
            if cursor:
                self.steps.append({"key": key, "error": "cursor_timeout"})
            raise
        menu_page.observe(self, before, key, self.frame)
        if self.frame.mode != "menu":
            self.native_menu = False
        self.steps.append({"key": key, "after": self.frame.snapshot()})
        return self.frame

    def refresh(self):
        """Read an inventory through its own non-turn-taking pages, then return to play."""
        if self.frame.mode != "play":
            return False
        found = []
        view = self.press("i")
        for _ in range(10):
            found.extend(inventory.parse_inventory(view.view))
            if view.mode == "more" and found:
                view = self.press(" ")
                break
            if view.mode != "menu":
                break
            view = self.press(" " if re.search(r"\(\d+ of \d+\)\s*$", view.prompt) else "\x1b")
        if view.mode != "play":
            return False
        self.items = list({it["letter"]: it for it in found}.values())
        return True

    def hint(self):
        if self.door_blocked and self.frame.mode == "direction":
            return doors.CANCEL
        if self.meal_review and meals.meal_question(self):
            return meals.BUSY
        if self.frame.dead:
            return "已存档，可以继续冒险。" if self.tty.has_save() else "本局已结束，可开启新的一局。"
        if "Really save?" in self.frame.prompt:
            return "要保存当前进度并退出吗？"
        return PROMPTS.get(self.frame.mode, "")

    def record(
        self,
        text,
        before,
        intent,
        source,
        reply,
        *,
        context=None,
        previewed=False,
        review_only=False,
    ):
        now = datetime.now().astimezone().isoformat(timespec="milliseconds")
        self.revision = secrets.token_hex(8)
        frame = self.frame
        if frame.mode == "play":
            self.map_frame = frame
        meal_only = getattr(self.clock, "meal_ms", 0) == self.clock.ms["model_ms"]
        event = dict(
            time=now,
            id=self.revision,
            prediction=actions.normalize(intent),
            reviewable=context is not None,
            label=None,
            timing=self.clock.snapshot(),
            model=(
                "本地拾取补足分类器" if intent.get("pack_model") and self.clock.ms["model_ms"]
                else "本地补足库存分类器" if intent.get("request_model") and self.clock.ms["model_ms"]
                else "本地目标总数分类器" if intent.get("total_model") and self.clock.ms["model_ms"]
                else "本地数量预览分类器" if intent.get("projection") and self.clock.ms["model_ms"]
                else "本地双数量改口分类器" if intent.get("pair_model") and self.clock.ms["model_ms"]
                else "本地自动拾取分类器" if intent.get("setting_model") and self.clock.ms["model_ms"]
                else "本地靠近目标分类器" if intent.get("approach_model") and self.clock.ms["model_ms"]
                else "本地清点分类器" if intent.get("stock_model") and self.clock.ms["model_ms"]
                else "本地金币拾取分类器" if intent.get("fetch_model") and self.clock.ms["model_ms"]
                else "本地操作求助分类器" if intent.get("guide_model") and self.clock.ms["model_ms"]
                else "本地门指令分类器" if intent.get("door_model") and self.clock.ms["model_ms"]
                else "本地进食分类器" if (intent.get("meal_model") or meal_only) and self.clock.ms["model_ms"]
                else "本地数量角色分类器" if intent.get("slot_model") and self.clock.ms["model_ms"]
                else "本地拾取改量分类器" if intent.get("ground_edit_model") and self.clock.ms["model_ms"]
                else "本地拾取分类器" if intent.get("pickup_filter_used") and self.clock.ms["model_ms"]
                else "本地单步分类器" if intent.get("light_step") and self.clock.ms["model_ms"]
                else "本地改口分类器" if intent.get("edit_filter_used") and self.clock.ms["model_ms"]
                else self.adviser.model if self.adviser and self.clock.ms["model_ms"] else None
            ),
            previewed=previewed,
            review_only=review_only,
            context=context,
            text=text,
            source=source,
            op=intent.get("op"),
            turn=frame.stats.get("turn", before.stats.get("turn")),
            reply=reply,
            message=self.native,
        )
        if self.stock_info:
            event["stock"] = self.stock_info
        if self.ground_info:
            event["ground"] = self.ground_info
        if self.path_info:
            event["path"] = self.path_info
        if self.locate_info:
            event["locate"] = self.locate_info
        if self.glance_info:
            event["glance"] = self.glance_info
        if (
            event["reviewable"] and event["prediction"]["op"] == "unknown"
            and not intent.get("route") and not intent.get("door_error") and not intent.get("watch_error")
        ):
            # Never drop a condition, attribution, or disputed door position.
            if proposal := contextual.candidate(text):
                event["edit_clause"] = proposal["clause"]
        self.events = (self.events + [event])[-100:]
        entry = {
            **event,
            "intent": intent,
            "before": before.snapshot(),
            "steps": self.steps,
            "after": frame.snapshot(),
            "inventory": self.items,
        }
        with self.path.open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")

    def state(self):
        frame = self.frame
        saved = walk_resume.active(self)
        panel = self.pending or {}
        meal_pending = self.meal_review and panel.get("intent", {}).get("op") == "eat"
        food = panel.get("intent", {}).get("expected") if meal_pending else None
        meal_summary = ""
        if (food and panel.get("type") == "confirm" and panel["at"] == frame.fingerprint
                and panel["intent"].get("count", 1) == 1 and food in self.items
                and meals.ready(frame) and meals.supported(food)):
            meal_summary = f"只吃背包 {item_label(food)} × 1，跳过地上的食物"
        light = any((self.action_filter, self.approach_filter, self.stock_filter, self.guide and self.guide is not howto.rules, self.door_filter, self.meal_filter, self.ground_edit_filter, self.ground_slot_filter,
                     self.pickup_filter, self.step_filter, self.edit_filter))
        symbols = set("".join(self.map_frame.rows[1:22])) if self.map_frame else set()
        return {
            "revision": self.revision,
            "frame": frame.snapshot(),
            "legend": {s: surroundings.legend(s) for s in symbols},
            "map": self.map_frame.snapshot() if self.map_frame else None,
            "items": self.items,
            "events": self.events,
            "hint": self.hint(),
            "choices": panel.get("choices", []),
            "pending": panel.get("type"),
            "dialogue": self.dialogue_mode,
            "reply_model": self.supports_replies()
            and not self.adviser.fast_replies
            and self.adviser.status() == "就绪",
            "followup": stock_count.panel(self) or (dialogue.panel(self) if self.dialogue_mode else None),
            "select_page": frame.mode == "menu" and menu_page.supported(self),
            "saved": frame.dead and self.tty.has_save(),
            "model": self.adviser.model if self.adviser else "本地分类器" if light else "离线规则",
            "portions": self.portions,
            "reserves": self.reserves,
            "revisions": self.revisions,
            "direct_goals": self.direct_goals,
            "pack_goals": self.pack_goals,
            "pack_projection": panel.get("pack_projection"),
            "glances": self.glances,
            "key_help": self.key_help,
            "how_to": self.guide.kind if self.guide else None,
            "key_tip": self.key_tip if self.key_help and frame.mode == "play" and not panel else None,
            "door_review": self.door_review,
            "watch_pending": bool(panel.get("intent", {}).get("watch")),
            "light_doors": self.door_filter is not None,
            "door_blocked": self.door_blocked and frame.mode == "direction",
            "door_summary": panel.get("summary", "") if panel.get("type") == "door" else "",
            "door_action": doors.action(self) if self.door_review else "",
            "meal_review": self.meal_review,
            "meal_list": self.meal_list,
            "light_meals": self.meal_filter is not None,
            "meal_question": self.meal_review and meals.meal_question(self),
            "meal_pending": meal_pending,
            "meal_summary": meal_summary,
            "meal_rows": meal_choice.display(self) if self.meal_list else [],
            "meal_index": panel["intent"].get("meal_index", 0) if meal_summary else 0,
            "ground_roles": self.ground_roles,
            "reuse_floor": self.reuse_floor,
            "ground_followups": self.ground_followups,
            "ground_count": panel["count"] if panel.get("type") == "ground_pickup" else 0,
            "ground_total": panel["item"].count if panel.get("type") == "ground_pickup" else 0,
            "ground_pickups": self.ground_pickups,
            "ground_summary": f"{panel['item'].name} × {panel['count']}" if panel.get("type") == "ground_pickup" else "",
            "route_steps": self.route_steps,
            "route_walk": self.route_steps and self.watch_turns,
            "walk_edits": self.walk_edits,
            "spoken_walk": self.spoken_walk,
            "stair_walk": self.stair_walk,
            "spoken_targets": self.spoken_targets,
            "resume_walk": self.resume_walk,
            "can_wait_pet": self.pet_wait and bool(walk_resume.active(self, waiting=True)),
            "pet_wait_summary": panel.get("summary", "") if panel.get("type") == "pet_wait" else "",
            "resume_cap": saved.cap if saved and not saved.only_back else 0,
            "back_steps": saved.back_steps if saved else 0,
            "door_walk": self.door_walk,
            "setting_summary": panel.get("setting_summary", ""),
            "setting_shortcut": pickup_setting.shortcut(self),
            "gear_summary": panel.get("gear_summary", ""),
            "letter_choices": letter_choice.buttons(self),
            "armor_shortcut": kit.shortcut(self),
            "light_actions": self.action_filter is not None,
            "light_approach": self.approach_filter is not None,
            "gold_walk": self.gold_walk,
            "gold_choice": self.gold_choice,
            "collect_gold": self.collect_gold,
            "gold_arrival": landed.active(self),
            "arrival_pickup": panel.get("type") == "ground_pickup" and panel["intent"].get("after_walk", False),
            "walk_ceiling": panel.get("intent", {}).get("resume_cap", 20),
            "walk_length": panel.get("length", 0) if panel.get("type") == "route_walk" else 0,
            "walk_summary": panel.get("summary", "") if panel.get("type") == "route_walk" else "",
            "light_steps": self.step_filter is not None,
            "step_direction": stepping.direction(self),
            "routes": self.routes,
            "locates": self.locates,
            "edit_filter": self.edit_filter is not None,
            "actions": [
                a for a in actions.ACTIONS
                if (self.gear_dialogue or a["op"] != "adjust")
                and (self.pickup_settings or a["op"] != "autopickup")
                and (self.reserves or a["op"] not in actions.RESERVES)
                and (self.ground_pickups or a["op"] != "pickup_some")
                and (self.route_steps or a["op"] != "route_step")
                and (self.routes or a["op"] != "path")
                and (self.locates or a["op"] != "locate")
                and (self.glances or a["op"] != "glance")
                and (self.portions or a["op"] not in actions.PORTIONS)
            ],
            "availability": self.adviser.status() if self.adviser else "就绪" if light else "仅规则",
            "log": self.path.name,
        }

    def ask(self, kind, intent, choices=None):
        self.pending = dict(type=kind, intent=intent, choices=choices or [], at=self.frame.fingerprint)

    def sample(self, event_id):
        for event in reversed(self.events):
            if event["id"] == event_id and event["reviewable"]:
                return event
        raise ValueError("找不到可标注的独立中文指令。")

    def supports_replies(self):
        return self.dialogue_mode and getattr(self.adviser, "replies", False) is True

    def _recover_reply(self, text, prior, clock, focus=None):
        import reply_policy

        try:
            if getattr(self.adviser, "fast_replies", False) is True:
                return clock.measure("parse_ms", reply_policy.resolve, text, prior, self.items, focus)
            return self._propose(clock, reply_policy.resolve, text, prior, self.items, focus, reply=True)
        except Exception as error:
            return dict(op="unsafe", followup=True, error=type(error).__name__)

    def _propose(self, clock, resolver, *args, reply=False):
        """Time local parsing separately from optional inference inside a resolver."""

        def suggest(*args):
            fn = self.adviser.reply if reply else self.adviser.suggest
            return clock.measure("model_ms", fn, *args)

        model_before = clock.ms["model_ms"]
        started = monotonic()
        try:
            return resolver(*args, suggest if self.adviser else None)
        finally:
            elapsed = 1000 * (monotonic() - started)
            clock.ms["parse_ms"] += max(0, elapsed - (clock.ms["model_ms"] - model_before))

    def _step(self, text, clock, *, live=False):
        kind = clock.measure("parse_ms", stepping.parse, text, live and self.walk_plan is not None)
        if not kind:
            return None
        if not live or not self.walk_plan:
            return stepping.rejected(stepping.LOST), "中文"
        if kind == "reject" or (not self.broad_steps and kind != "exact"):
            return stepping.rejected(), "中文"
        if kind == "uncertain":
            if not self.step_filter and getattr(self.adviser, "route_steps", False) is not True:
                return stepping.rejected(), "中文"
            try:
                if self.step_filter:
                    ok = clock.measure("model_ms", self.step_filter, text) >= self.step_filter.threshold
                else:
                    ok = clock.measure("model_ms", self.adviser.step, text)
            except Exception as error:
                return dict(stepping.rejected(), error=type(error).__name__), "模型"
            plan = {"op": "route_step"} if ok else stepping.rejected()
            return dict(plan, light_step=bool(self.step_filter)), "模型"
        return {"op": "route_step"}, "中文"

    def _path(self, text, clock, *, live=False, keyboard=False):
        plan = clock.measure("parse_ms", route_words.parse, text, self.broad_routes, keyboard)
        if not plan:
            return None
        recover = plan.get("recover_path")
        target = recover or plan.get("target")
        if target == "last" and (not live or not route_words.last(self)):
            return dict(route_words.rejected(), no_focus=True), "中文"
        if (recover or self.check_routes and plan.get("broad")) and getattr(self.adviser, "routes", False) is True:
            try:
                if clock.measure("model_ms", self.adviser.path, text):
                    return {"op": "path", "target": target, "learned": True}, "模型"
            except Exception as error:
                return dict(route_words.rejected(), error=type(error).__name__), "模型"
            return route_words.rejected(), "模型"
        return plan, "中文"

    def _locate(self, text, clock):
        plan = clock.measure("parse_ms", locate.parse, text, self.broad_locates)
        if not plan:
            return None
        recover = plan.get("recover_location")
        if (recover or self.check_locates and plan.get("broad")) and getattr(self.adviser, "locates", False) is True:
            try:
                label = clock.measure("model_ms", self.adviser.locate, text)
            except Exception as error:
                return dict(locate.rejected(), error=type(error).__name__), "模型"
            if label not in locate.TARGETS or (not recover and label != plan["target"]):
                return locate.rejected(), "模型"
            return {"op": "locate", "target": label, "learned": True}, "模型"
        return plan, "中文"

    def _glance(self, text, clock):
        plan = clock.measure("parse_ms", glance.parse, text, self.broad_glances)
        if not plan:
            return None
        if plan.get("broad") and getattr(self.adviser, "glances", False) is True:
            try:
                if not clock.measure("model_ms", self.adviser.glance, text):
                    return glance.rejected(), "模型"
            except Exception as error:
                return dict(glance.rejected(), error=type(error).__name__), "模型"
            return plan, "模型"
        return plan, "中文"

    def _reserve(self, text, clock, *, live=False):
        plan = clock.measure("parse_ms", reserve.parse, text, self.broad_reserves)
        if not plan:
            return None
        if live and plan["op"] in actions.RESERVES and not reserve.carried(plan, self.items):
            return dict(reserve.rejected(), inventory_error=True), "中文"
        if plan.get("broad") and getattr(self.adviser, "reserves", False) is True:
            try:
                if clock.measure("model_ms", self.adviser.keep, text) != plan["op"]:
                    return reserve.rejected(), "模型"
            except Exception as error:
                return dict(reserve.rejected(), error=type(error).__name__), "模型"
            return dict(plan, learned=True), "模型"
        return plan, "中文"

    def _ground(self, text, clock):
        plan = clock.measure("parse_ms", ground_words.parse, text)
        if not plan or not plan.get("uncertain"):
            return (plan, "中文") if plan else None
        head = self.pickup_filter
        if not head:
            return ground_words.reject(), "中文"
        try:
            if clock.measure("model_ms", head, text) >= head.threshold:
                return dict(plan, pickup_filter_used=True), "模型"
            return dict(ground_words.reject(), pickup_filter_used=True), "模型"
        except Exception as error:
            return dict(ground_words.reject(), error=type(error).__name__), "模型"

    def _meal(self, text, clock):
        if self.meal_filter or self.check_meal_spans or self.meal_words or self.meal_list:
            import meal_words

            if clock.measure("parse_ms", meal_words.report, text):
                return dict(op="unsafe", meal_error=True), "中文"
        if known := clock.measure("parse_ms", meals.parse, text):
            return known, "中文"
        if self.meal_filter or self.meal_words:
            candidate = clock.measure("parse_ms", meal_words.proposal, text)
            if candidate:
                masked, meal = candidate
                if not self.meal_filter:
                    meal.pop("meal_model")
                    return dict(meal, meal_words=True), "中文"
                try:
                    score = clock.measure("model_ms", self.meal_filter, masked)
                    clock.meal_ms = clock.ms["model_ms"]
                    clock.meal_score = score
                    if score >= self.meal_filter.threshold:
                        return meal, "模型"
                except Exception as error:
                    return dict(op="unsafe", meal_error=True, error=type(error).__name__), "模型"
        return None

    def understand(self, text, clock):
        if self.pack_goals and not self.pending and self.frame.mode == "play":
            if plan := pack_topup.recognize(self, text, clock):
                return plan, "模型" if plan.get("pack_model") else "中文"
        if self.direct_goals and not self.pending and self.frame.mode == "play":
            if plan := stock_request.recognize(self, text, clock):
                return plan, "模型" if plan.get("request_model") else "中文"
        if self.pickup_settings and (plan := pickup_setting.recognize(self, text, clock)):
            return plan, "模型" if plan.get("setting_model") else "指代" if plan.get("setting_reference") else "中文"
        if self.gear_dialogue and (plan := clock.measure("parse_ms", kit.recognize, self, text)):
            return plan, "指代" if plan.get("anchor") or plan.get("armor_reference") else "中文"
        prior, source = self._understand(text, clock)
        if self.spoken_commands and not self.pending and self.frame.mode == "play":
            plan = spoken_actions.recover(text, prior, clock, self.action_filter)
            if plan:
                return plan, "模型" if self.action_filter and plan.get("spoken_action") else "中文"
        return prior, source

    def _understand(self, text, clock):
        """Only the live game can bind a reference. Practice uses recognize directly."""
        if self.stock_counts and (plan := clock.measure("parse_ms", stock_count.recognize, self, text)):
            return plan, "指代" if plan.get("stock_reference") else "中文"
        if self.stock_take and (plan := clock.measure("parse_ms", taking_stock.recognize, self, text)):
            return plan, "指代"
        if self.pack_counts and (request := clock.measure("parse_ms", queries.pack_count, text)):
            return request, "中文"
        if self.stock_filter and (request := stock_question.recognize(
            text, clock, self.stock_filter, stock_count.recent(self)
        )):
            return request, "模型" if request.get("stock_model") else "指代"
        if self.key_help and (request := clock.measure("parse_ms", key_help.parse, text)):
            correct = getattr(self.guide, "correct_key", None)
            if correct:
                request = clock.measure("parse_ms", correct, text, request)
            reject = getattr(self.guide, "reject_key", None)
            if self.guide and (
                howto.SETTINGS.search(text)
                or (reject and reject(text, request.get("key_topic")) is True)
            ):
                return dict(op="help", key_query=True), "中文"
            path = request.pop("key_path", None)
            if path and self.routes:
                if plan := self._path(path, clock, live=True, keyboard=True):
                    intent, source = plan
                    if intent["op"] == "path":
                        intent = dict(intent, show_keys=True)
                    return intent, source
            return request, "中文"
        if self.guide and clock.measure("parse_ms", howto.live_candidate, text):
            request = howto.resolve(text, self.guide, clock)
            return request, "模型" if self.guide is not howto.rules else "中文"
        if self.arrival_gold and (plan := landed.recognize(self, text, clock)):
            return plan, "模型" if plan.get("ground_edit_model") else "指代"
        if self.pet_wait and (plan := pet_pause.recognize(self, text, clock)):
            return plan, "模型" if plan.get("approach_model") else "指代"
        if self.resume_walk and (plan := walk_resume.recognize(self, text, clock, route_walk._STOP)):
            return plan, "模型" if plan.get("approach_model") else "指代"
        if self.door_walk and (plan := approach_words.recognize(
            text, route_walk._STOP, clock, self.approach_filter
        )):
            return plan, "模型" if plan.get("approach_model") else "中文"
        if self.spoken_targets and (plan := target_words.recognize(self, text, clock)):
            return plan, "模型" if plan.get("approach_model") else "中文"
        if self.collect_gold:
            if text == "确认拾取":
                return stepping.rejected("当前没有待确认的拾取。"), "中文"
            if plan := collect_gold.recognize(text, clock, self.adviser):
                return plan, "模型" if plan.get("fetch_model") else "中文"
        if self.gold_walk and (plan := clock.measure("parse_ms", route_walk.gold_request, text)):
            return plan, "中文"
        if self.stair_walk and (plan := clock.measure("parse_ms", route_walk.stair_request, text)):
            return plan, "中文"
        if plan := clock.measure("parse_ms", route_walk.parse, text):
            if not (self.route_steps and self.watch_turns):
                return stepping.rejected(route_walk.DISABLED), "中文"
            return plan, "中文"
        if plan := (clock.measure("parse_ms", rest_until.parse, text)
                    or clock.measure("parse_ms", turn_watch.parse, text)):
            if not self.watch_turns:
                return dict(op="unsafe", watch_error=True), "中文"
            return plan, "中文"
        if self.door_review and ("门" in text or "扇" in text or self.door_focus):
            relative = clock.measure("parse_ms", door_position.read, text)
            if relative is not None:
                plan, extra = relative
            else:
                plan = clock.measure("parse_ms", doors.parse, text, bool(self.door_focus))
                extra = None
                if self.door_filter and plan and plan.get("door_error"):
                    import door_words

                    extra = clock.measure("parse_ms", door_words.candidate, text)
            if self.door_filter and extra:
                try:
                    # A relative request may have a verified subject substituted
                    # for scoring only. Keep the full text in the event log.
                    model_text = door_position.model_input(text, extra)
                    score = clock.measure("model_ms", self.door_filter, model_text)
                    clock.door_score = score
                    plan = dict(plan, door_model=True)
                    if self.door_filter.threshold <= score <= 1.0:
                        return dict(extra, door_model=True), "模型"
                except Exception as error:
                    return dict(plan, error=type(error).__name__), "模型"
            if plan:
                return plan, "指代" if plan.get("door_reference") else "中文"
        if self.meal_list and (result := clock.measure("parse_ms", meal_choice.resolve, self, text)):
            return result, "指代"
        if (self.dialogue_mode or self.meal_list) and self.meal_review and (plan := self._meal(text, clock)):
            if self.meal_list and self.meal_snapshot:
                return meal_choice.named(self, plan[0]), plan[1]
            return plan
        if self.ground_followups and (proposal := clock.measure(
            "parse_ms", ground_dialogue.selection, text, self.ground_snapshot, self.frame
        )):
            return proposal, "指代"
        if not self.dialogue_mode:
            return self.recognize(text, clock)
        if self.route_steps and (plan := self._step(text, clock, live=True)):
            return plan
        if self.routes and (plan := self._path(text, clock, live=True)):
            return plan
        if self.locates and (plan := self._locate(text, clock)):
            return plan
        if self.glances and (plan := self._glance(text, clock)):
            return plan
        if self.ground_pickups and ground_words.TRIGGER.search(text) and (plan := self._ground(text, clock)):
            return plan
        if self.reserves and (plan := self._reserve(text, clock, live=True)):
            return plan
        if self.portions and "袋" in text:
            focus = self.focus if self.focus and self.focus["at"] == self.frame.fingerprint else None
            portion = clock.measure("parse_ms", transfers.parse, text, focus, self.items)
            if portion:
                return portion, "指代" if portion.get("followup") else "中文"
        if self.ground_pickups and not ground_words.TRIGGER.search(text) and (plan := self._ground(text, clock)):
            return plan
        referred = clock.measure("parse_ms", dialogue.is_reference, text)
        if self.supports_replies() and not referred and self.focus:
            import reply_policy

            referred = clock.measure("parse_ms", reply_policy.references, text)
        if referred:
            focus = self.focus
            if focus and focus["at"] == self.frame.fingerprint:
                try:
                    proposal = self._propose(clock, dialogue.reference, text, focus, self.items)
                except Exception as error:
                    return dict(op="unsafe", followup=True, error=type(error).__name__), "模型"
                if proposal:
                    return dict(proposal, followup=True), "模型" if proposal.get("via_model") else "指代"
                if self.supports_replies():
                    if self.portions and "麻袋" in text and not transfers.direct_destination(text):
                        return dict(op="unsafe", followup=True), "指代"
                    extra = self._recover_reply(text, dict(op="inspect"), clock, focus)
                    if extra:
                        return extra, "模型" if extra.get("learned") or "error" in extra else "指代"
            return dict(op="unsafe", followup=True), "指代"
        result, source = self._recognize(text, clock)
        if self.meal_list and self.meal_snapshot and result["op"] == "eat" and not result.get("clause"):
            return meal_choice.named(self, result), source
        return result, source

    def recognize(self, text, clock):
        if self.pack_counts and (request := clock.measure("parse_ms", queries.pack_count, text)):
            return request, "中文"
        if self.meal_review and (plan := self._meal(text, clock)):
            return plan
        if self.route_steps and (plan := self._step(text, clock)):
            return plan
        if self.routes and (plan := self._path(text, clock)):
            return plan
        if self.locates and (plan := self._locate(text, clock)):
            return plan
        if self.glances and (plan := self._glance(text, clock)):
            return plan
        if self.ground_pickups and ground_words.TRIGGER.search(text) and (plan := self._ground(text, clock)):
            return plan
        if self.reserves and (plan := self._reserve(text, clock)):
            return plan
        if self.portions and "袋" in text:
            if portion := clock.measure("parse_ms", transfers.parse, text):
                return portion, "中文"
        if self.ground_pickups and not ground_words.TRIGGER.search(text) and (plan := self._ground(text, clock)):
            return plan
        return self._recognize(text, clock)

    def _recognize(self, text, clock):
        intent, source = self._fallback(text, clock)
        if (self.spoken_targets and self.stair_walk and "楼梯" in text
                and intent["op"] in ("ascend", "descend")
                and intents.parse(text)["op"] != intent["op"]):
            # A mention of stairs is not sufficient permission to change levels.
            return stepping.rejected(target_words.HINT), "中文"
        if self.meal_review and intent["op"] == "eat":
            if not meals.permits(text, intent, model=source == "模型"):
                return {"op": "unsafe", "meal_error": True}, source
            if (self.meal_filter or self.meal_words or self.check_meal_spans) and source == "模型":
                import meal_words

                if not clock.measure("parse_ms", meal_words.fallback, text, intent):
                    return {"op": "unsafe", "meal_error": True}, source
        return intent, source

    def _fallback(self, text, clock):
        if not self.dialogue_mode:
            return self._single(text, clock)
        import rephrase

        if rephrase.blocked(text) or dialogue.is_reference(text) or dialogue.edit_only(text):
            return {"op": "unsafe"}, "中文"
        result, source = self._single(text, clock)
        if result.get("meal_error"):
            return result, source
        result = clock.measure("parse_ms", rephrase.item_span, result)
        target = result.get("target", "")
        if "error" in result:
            return result, source
        malformed = "它" in target or rephrase.incomplete(text, target)
        if result["op"] in ("unsafe", "unknown", "info") or malformed:
            if getattr(self.adviser, "extended", False) is True:
                try:
                    proposal = self._propose(clock, rephrase.recover, text)
                except Exception as error:
                    return {"op": "unknown", "error": type(error).__name__}, "模型"
                if proposal:
                    return dict(proposal, clause=text, model_review=True, recovered=True), "模型"
            if malformed:
                return {"op": "unsafe"}, "中文"
        return result, source

    def _single(self, text, clock):
        def parse(sentence):
            return {"op": "around"} if surroundings.match(sentence) else intents.parse(sentence)

        intent = clock.measure("parse_ms", parse, text)
        if (self.meal_filter or self.meal_words) and self.fast_meals and self.meal_review and intent["op"] == "unknown":
            import meal_words

            if getattr(clock, "meal_score", 0) < 0.5 and clock.measure("parse_ms", meal_words.skip_generic, text):
                return {"op": "unsafe", "meal_error": True}, "中文"
        if intent["op"] in ("unsafe", "info", "unknown"):
            request = clock.measure("parse_ms", intents.request_after_background, text)
            if request:
                candidate = clock.measure("parse_ms", parse, request)
                # Only a complete, rule-parsed request may follow a background
                # statement. Do not offer a guessed action for a trailing clause.
                if actions.normalize(candidate)["op"] != "unknown":
                    candidate["background"] = True
                    return candidate, "中文"
            gated = self.adviser and getattr(self.adviser, "context", False) is True
            if gated or self.review_context:
                proposal = clock.measure("parse_ms", contextual.candidate, text)
                if proposal:
                    if not gated:
                        return dict(proposal, route={"accepted": True}), "中文"
                    try:
                        route = clock.measure("model_ms", self.adviser.route, text)
                    except Exception as error:
                        return {"op": "unknown", "error": type(error).__name__}, "模型"
                    if route["accepted"]:
                        return dict(proposal, route=route), "模型"
                    return {"op": "unsafe", "route": route}, "模型"
            if request:
                return {"op": "unsafe"}, "中文"
        topic = queries.topic(text) if intent["op"] in ("info", "unknown") and text else None
        extended = getattr(self.adviser, "extended", False) is True
        if extended and intent["op"] == "info":
            from experiments.round5.policy import scope

            # A question can request a matching read-only view, never a mutation.
            topic = scope(text) or topic
        if (intent["op"] == "unknown" or topic) and self.adviser and text:
            try:
                suggestion = clock.measure("model_ms", self.adviser.suggest, text)
                if self.ground_pickups and suggestion.get("op") in ("pickup", "pickup_some"):
                    return ground_words.reject(), "模型"
                if suggestion.get("op") in ("drop", "pickup") and intents.has_amount(text):
                    return {"op": "unsafe"}, "模型"
                if topic and suggestion.get("op") != topic:
                    return {"op": "info"}, "模型"
                if extended:
                    from experiments.round5.data import EXTRA

                    if suggestion["op"] in EXTRA:
                        # Resolve the proposed action before any inventory,
                        # sack menu, or gameplay keys are sent.
                        suggestion = dict(suggestion, clause=text, model_review=True)
                return suggestion, "模型"
            except Exception as error:
                return {"op": "unknown", "error": type(error).__name__}, "模型"
        return intent, "中文"

    def preview(self, text):
        text = text.strip()
        if self.pending or self.frame.mode != "play" or not actions.is_utterance(text):
            raise ValueError("请在地图上输入一条独立的中文指令。")
        clock = Clock()
        intent, source = self.understand(text, clock)
        preview_id = secrets.token_hex(16)
        timing = clock.snapshot()
        self.preview_cache = dict(
            id=preview_id,
            text=text,
            revision=self.revision,
            at=monotonic(),
            intent=intent,
            source=source,
            timing=timing,
        )
        return dict(
            revision=self.revision,
            preview_id=preview_id,
            door=bool(intent.get("door")),
            watch=bool(intent.get("watch")),
            pet_wait=bool(intent.get("next_walk")),
            hp_goal=intent.get("hp_goal"),
            stock=stock_count.title(intent.get("stock_sources", "")),
            stock_from=stock_count.title(intent.get("stock_from", "")),
            stock_goal=(f"从脚下拾取 · 背包{intent['target']}补到 {intent['pack_goal']}" if intent.get("pack_goal") else stock_request.title(intent)),
            goal_error=intent.get("stock_error") if intent.get("goal_error") else None,
            walk_door="door_side" in intent,
            walk_gold="gold_side" in intent,
            collect_gold="collect_count" in intent,
            arrival_amount=intent.get("arrival_amount"),
            walk_stairs=intent.get("stairs") if intent.get("direct") else None,
            walk_limit=intent.get("limit") if intent.get("op") == "route_walk" else None,
            followup=any(intent.get(k) for k in ("setting_reference", "armor_reference", "anchor", "followup", "floor_reference", "door_reference", "door_implicit")),
            prediction=actions.normalize(intent),
            timing=timing,
            source=source,
        )

    def act(self, text, kind="say", *, typed=False, preview_id=None, review_only=False):
        before = self.frame
        listing = self.meal_snapshot
        prior_stock = self.stock_focus
        prior_transfer = self.last_transfer
        previous_walk = self.stopped_walk
        conflict = self.letter_conflict
        prior_setting = self.setting_focus
        prior_armor = self.recent_armor
        prior_arrival = self.gold_arrival
        cache = None
        if review_only and not preview_id:
            raise ValueError("仅标注需要先预览。")
        if preview_id is not None:
            cache = self.preview_cache
            if (
                not typed
                or kind != "say"
                or not cache
                or preview_id != cache["id"]
                or cache["revision"] != self.revision
                or cache["text"] != text.strip()
                or monotonic() - cache["at"] > 300
            ):
                raise ValueError("预览已变化或失效，请重新预览。")
        self.preview_cache = None
        self.stock_info = None
        self.key_tip = None
        self.path_info = None
        self.ground_info = None
        self.locate_info = None
        self.glance_info = None
        self.clock = Clock(cache["timing"] if cache else None)
        context = None
        if kind == "resume" and before.dead:
            self.start()
            return self.state()
        if before.dead:
            return self.state()
        self.steps = []
        self.native = ""
        self.source = "中文"
        self.intent = {}
        self._next_focus = None
        current = self.clock.measure("game_ms", self.tty.read)
        if current.fingerprint != before.fingerprint or ((self.routes or self.ground_followups or self.meal_list or self.door_review or self.watch_turns) and current.pets != before.pets):
            self.frame = current
            self.pending = None
            reply = "游戏画面已改变，请重新确认。"
        elif kind == "key":
            self.pending = None
            self.source = "原版"
            self.intent = {"op": "key"}
            special = {
                "Space": " ",
                "Escape": "\x1b",
                "Enter": "\r",
                "Backspace": "\x7f",
                "Ctrl-D": "\x04",
                "Ctrl-X": "\x18",
                "Ctrl-P": "\x10",
                "Ctrl-R": "\x12",
            }
            key = special.get(text, text)
            if (
                len(key) != 1
                or not key.isascii()
                or (key not in special.values() and not key.isprintable())
            ):
                reply = "请选择一个原版按键。"
            else:
                # No inventory probes while a human types raw NetHack commands.
                self.press(key)
                self.native_menu = (
                    key == "i" and before.mode == "play" or self.native_menu
                ) and self.frame.mode == "menu"
                self.native = self.frame.message
                reply = self.hint()
        elif kind == "sync":
            self.intent = {"op": "sync"}
            if self.frame.mode == "play":
                if self.dialogue_mode or self.meal_review or self.door_review or self.pickup_settings:
                    self.pending = None
                self.refresh()
            reply = self.hint() or "已返回中文输入。"
        elif kind == "say":
            if typed and not self.pending and before.mode == "play" and actions.is_utterance(text.strip()):
                context = compact_context(before, self.items)
            if cache and (review_only or (cache["intent"]["op"] != "route_walk"
                                         and actions.normalize(cache["intent"])["op"] == "unknown")):
                self.intent, self.source = cache["intent"], cache["source"]
                reply = "仅记录识别结果，没有执行。"
            else:
                reply = self.interpret(text.strip(), cache)
        else:
            reply = "无效输入。"
        if self.meal_list and listing is self.meal_snapshot and not (
            self.pending and self.pending.get("intent", {}).get("meal_index")
        ):
            self.meal_snapshot = None
        if self.door_review:
            self.door_focus = doors.remember(self)
            if self.intent.get("door_reference") or self.intent.get("door_implicit"):
                context = None
        if self.ground_followups and not self.ground_info:
            self.ground_snapshot = None
        if self.letter_conflict is conflict:
            self.letter_conflict = None
        if self.setting_focus is prior_setting:
            self.setting_focus = None
        if self.intent.get("setting_reference"):
            context = None
        if self.recent_armor is prior_armor:
            self.recent_armor = None
        if self.intent.get("armor_reference") or self.intent.get("anchor"):
            context = None
        if self.gold_arrival is prior_arrival:
            self.gold_arrival = None
        if self.stopped_walk is previous_walk:
            self.stopped_walk = None
        if self.last_transfer is prior_transfer:
            self.last_transfer = None
        if self.stock_focus is prior_stock:
            self.stock_focus = None
        if self.intent.get("pack_goal") or self.intent.get("standalone_goal") or self.intent.get("goal_action"):
            context = None
        if self.intent.get("floor_reference") or self.intent.get("stock_sources") or self.intent.get("stock_from") or self.intent.get("stock_error"):
            context = None
        self.focus = self._next_focus
        if self.routes:
            self.map_focus = route_words.focus(self)
        if self.route_steps:
            self.walk_plan = stepping.remember(self)
            if self.walk_plan and self.intent.get("op") == "path":
                _, reason = stepping.check(self)
                if reason:
                    reply += reason
            if self.intent.get("op") in ("route_step", "route_walk") or self.intent.get("step_error"):
                context = None
        if self.intent.get("followup") or (self.intent.get("op") == "path" and self.intent.get("target") == "last"):
            context = None
        # A plain search/wait label cannot represent a stop condition.
        if self.intent.get("watch"):
            context = None
        self.record(
            text,
            before,
            self.intent,
            self.source,
            reply,
            context=context,
            previewed=bool(cache),
            review_only=review_only,
        )
        return self.state()

    def interpret(self, text, cache=None):
        if self.key_help and (self.pending or self.frame.mode != "play") and (
            key_help.parse(text) or self.guide and howto.question(text)
        ):
            self.intent = dict(op="help", key_query=True)
            return key_help.BUSY
        if cache:
            intent, self.source = cache["intent"].copy(), cache["source"]
        elif self.frame.mode == "play" and not self.pending:
            intent, self.source = self.understand(text, self.clock)
        else:
            # A direction, item letter or confirmation is a response to the game.
            intent = intents.parse(text)
        self.intent = intent
        op = intent["op"]
        if not text and self.frame.mode in ("menu", "more"):
            op = "more"
        if self.pending:
            question = self.pending
            self.pending = None
            if self.frame.fingerprint != question["at"]:
                return "画面有变化，请重新选择。"
            if self.pickup_settings and question["intent"].get("op") == "autopickup":
                return pickup_setting.confirm(self, question, text)
            if self.gear_dialogue and question["intent"].get("op") == "adjust":
                return kit.confirm(self, question, text, KEYS["adjust"])
            if self.gear_dialogue and question["intent"].get("armor_reference"):
                if text not in ("确定", "确认"):
                    return "已取消，没有穿脱装备。"
                self.intent, self.source = question["intent"], "确认"
                return self.execute(self.intent, approved=True)
            if question["type"] == "pet_wait":
                return pet_pause.confirm(self, question, text)
            if question.get("intent", {}).get("watch"):
                return turn_watch.confirm(self, question, text) if self.watch_turns else turn_watch.HINT
            if question["type"] == "ground_pickup":
                if question["intent"].get("after_walk"):
                    if not self.collect_gold:
                        return "已取消，没有拾取。"
                    if text in ("确定", "确认"):
                        self.pending = question
                        return f"还没有拾取。只拿金币 × {question['count']}，请单独点「确认拾取」或「取消」。"
                    if text == "确认拾取":
                        return ground_pickup.confirm(self, question, "确定")
                if self.ground_followups and self.ground_pickups and text not in ("确定", "取消", "不"):
                    if self.pack_goals and not question["intent"].get("after_walk"):
                        answer = pack_topup.revise(self, text, question)
                        if answer is not None:
                            return answer
                    return ground_dialogue.change(self, question, text)
                return ground_pickup.confirm(self, question, text) if self.ground_pickups else "没有拾取。"
            if question["type"] == "door":
                return doors.confirm(self, question, text) if self.door_review else doors.HINT
            if question["type"] == "gold_choice":
                return route_walk.choose(self, question, text)
            if question["type"] == "route_walk":
                return route_walk.confirm(self, question, text)
            if question["type"] == "route_step":
                if not self.route_steps:
                    return "未开启路线单步。"
                return stepping.confirm(self, question, text)
            prior = question["intent"]
            if (
                self.meal_review and prior.get("op") == "eat"
                and question["type"] in ("confirm", "clause")
                and not self.dialogue_mode and not prior.get("meal_index")
                and text not in ("确定", "确认")
            ):
                return "已取消，没有进食。"
            if self.meal_list and prior.get("meal_index") and text not in ("确定", "确认"):
                if op in ("cancel", "no"):
                    return "已取消，没有进食。"
                changed = self.clock.measure("parse_ms", meal_choice.resolve, self, text, prior)
                self.intent, self.source = changed, "改口"
                if changed.get("list_error"):
                    return changed["list_error"]
                return self.execute(changed)
            if self.reserves and question["type"] == "keep_destination":
                return reserve.destination(self, text, prior)
            if (
                self.revisions
                and question["type"] == "confirm"
                and prior["op"] in quantity_edit.COUNTED
                and text not in ("确定", "确认")
            ):
                if self.stock_goals:
                    answer = stock_goal.handle(self, text, prior, KEYS["apply"], question_matches)
                    if answer is not None:
                        return answer
                if self.transfer_previews:
                    answer = transfer_preview.handle(self, text, prior, KEYS["apply"], question_matches)
                    if answer is not None:
                        return answer
                answer = quantity_edit.handle(self, text, prior)
                if answer is not None:
                    return answer
            if self.reserves and question["type"] == "confirm" and reserve.handles(prior, text):
                if text not in ("确定", "确认"):
                    return reserve.reply(self, text, prior, op)
            if self.portions and question["type"] == "confirm" and prior["op"] in sacks.OPS:
                taking = prior["op"] in ("retrieve", "retrieve_some")
                if taking and not sacks._menu(self.frame, "Take out what?"):
                    return "取出菜单有变化，请重新选择。"
                if not taking and self.frame.mode != "play":
                    return "画面有变化，请重新选择。"
                if text not in ("确定", "确认"):
                    changed = self.clock.measure("parse_ms", transfers.correct, text, prior)
                    if changed:
                        self.intent, self.source = changed, "改口"
                        self.ask("confirm", changed)
                        return f"改为「{dialogue.describe(changed)}」。请重新确认或取消，尚未转移。"
                    if taking:
                        self.press("\x1b")
                    self.intent = {"op": "cancel" if op in ("no", "cancel") else "unsafe"}
                    if op in ("no", "cancel"):
                        return "已取消，没有移动物品。"
                    return "未能确认新数量，已取消原提议。没有移动物品。"
            if (
                self.dialogue_mode
                and self.frame.mode == "play"
                and question["type"] in ("clause", "confirm", "choose")
                and text not in ("确定", "确认")
                and op not in ("no", "cancel")
            ):
                updated = self.clock.measure(
                    "parse_ms",
                    dialogue.correction,
                    text,
                    question["intent"],
                    self.items,
                    question["choices"],
                )
                if not updated and question["type"] != "choose" and self.supports_replies():
                    updated = self._recover_reply(text, question["intent"], self.clock)
                    if updated and "error" in updated:
                        self.source, self.intent = "模型", updated
                        return "口语模型暂时不可用，原提议已取消。"
                if updated:
                    self.intent = dict(updated, followup=True)
                    self.source = "模型" if updated.get("learned") else "改口"
                    if self.meal_review and self.intent["op"] == "eat":
                        return self.execute(self.intent, model=self.source == "模型")
                    self.ask("confirm", self.intent)
                    prefix = "模型建议改为" if updated.get("learned") else "改为"
                    return f"{prefix}「{dialogue.describe(updated)}」。请重新确认或取消，尚未执行。"
                if question["type"] != "choose" or not re.fullmatch(r"[a-zA-Z$]", text):
                    return "没有确认新的动作，原提议已取消。请重新说完整指令。"
            if (
                (self.dialogue_mode or self.meal_review and prior["op"] == "eat")
                and question["type"] == "confirm"
                and op == "yes"
                and text not in ("确定", "确认")
            ):
                self.pending = question
                return "请明确输入「确定」或「取消」。"
            if question["type"] == "clause":
                if op in ("no", "cancel"):
                    return "已取消，没有执行。"
                if text not in ("确定", "确认"):
                    self.pending = question
                    return "请核对提取出的指令，输入「确定」或「取消」。"
                chosen = question["intent"].copy()
                chosen.pop("clause")
                if chosen.pop("model_review", False):
                    self.intent = chosen
                    self.source = "确认"
                    return self.execute(chosen, model=chosen["op"] in ITEMS)
                # Only approve the interpretation. Item and game confirmations
                # must still run in the ordinary command path.
                return self.interpret("", {"intent": chosen, "source": "确认"})
            if question["type"] == "confirm" and op != "yes":
                if op not in ("no", "cancel"):
                    self.pending = question
                    return "请确认上一个动作，或输入「取消」。"
                if question["intent"]["op"] == "retrieve":
                    self.press("\x1b")
                    return "已取消，没有取出任何东西。"
            if op in ("no", "cancel"):
                return "已取消，没有执行。"
            chosen = question["intent"].copy()
            if question["type"] == "confirm" and op == "yes":
                self.source = "确认"
                self.intent = chosen
                return self.execute(chosen, approved=True)
            if question["type"] == "choose":
                if op in ("unsafe", "info") or "?" in text or "？" in text:
                    self.pending = question
                    return "尚未选择物品。请点击物品或输入「取消」。"
                target = re.sub(r"^(?:我选|选择|选)\s*", "", text)
                if chosen["op"] in ("drop", "drop_some") and intents.has_amount(target):
                    self.pending = question
                    return "请只选择物品。要改数量，请先取消，重新说「放下一份口粮」。"
                picked = inventory.candidates(question["choices"], chosen["op"], target)
                if len(picked) == 1 and target:
                    chosen.update(target=picked[0]["letter"])
                    self.intent = chosen
                    return self.execute(chosen, model=question.get("model", False))
                self.pending = question
                return "请点选具体物品，或输入「取消」。"
        if self.frame.mode == "menu" and (reply := menu_page.handler(self, text)) is not None:
            return reply
        if self.frame.mode == "menu" and self.native_menu and op not in ("yes", "no", "cancel", "more"):
            self.press("\x1b")
            self.native_menu = False
        if self.frame.mode != "play":
            return self.answer(text, op, intent)
        if self.pickup_settings and intent.get("setting_error"):
            return intent["setting_error"]
        if op == "autopickup":
            return pickup_setting.offer(self, intent) if self.pickup_settings else pickup_setting.HINT
        if self.gear_dialogue and intent.get("gear_error"):
            return intent["gear_error"]
        if op == "adjust":
            return kit.offer(self, intent) if self.gear_dialogue and intent.get("destination") else kit.HINT
        if op == "route_walk":
            return route_walk.begin(self, intent)
        if self.pack_goals and intent.get("pack_goal"):
            return pack_topup.offer(self, intent)
        if self.direct_goals and intent.get("goal_action"):
            return stock_request.offer(self, intent, KEYS["apply"], question_matches)
        if intent.get("stock_error"):
            return intent["stock_error"]
        if intent.get("rest_error"):
            return rest_until.HINT
        if intent.get("watch_error"):
            return turn_watch.HINT if self.watch_turns else turn_watch.DISABLED
        if intent.get("next_walk"):
            return pet_pause.offer(self, intent)
        if intent.get("watch"):
            return turn_watch.offer(self, intent) if self.watch_turns else turn_watch.HINT
        if self.key_help and intent.get("key_query"):
            self.key_tip, reply = key_help.describe(intent, KEYS)
            return reply
        if intent.get("door_error"):
            return intent["door_error"]
        if intent.get("meal_error"):
            return meals.HELP
        if intent.get("list_error"):
            return intent["list_error"]
        if intent.get("ground_error"):
            return ground_words.HINT
        if intent.get("step_error"):
            return intent["step_error"]
        if intent.get("path_error"):
            return route_words.LOST if intent.get("no_focus") else route_words.HINT
        if intent.get("locate_error"):
            return locate.UNSUPPORTED if intent.get("unsupported") else locate.HINT
        if intent.get("glance_error"):
            return glance.HINT
        if intent.get("inventory_error"):
            return "请核对随身物品。需要唯一匹配的一组，留在身上和移走的数量都须为 1 到 20。没有执行。"
        if intent.get("reserve_error"):
            if question := reserve.clarify(self, text):
                return question
            return "没有移动物品。请说清留在哪里、留几份、其余放到哪里。例如「口粮留一份，其余的放到地上」。"
        if intent.get("portion_error"):
            return "没有移动物品。请说清一项物品和存取数量，例如「把两份口粮放进麻袋」。"
        if intent.get("followup"):
            if not intent.get("bound"):
                return "没有执行。请先查看一件物品的详情，再明确说要对它做什么。"
            if op == "eat" and self.meal_review:
                return self.execute(intent, model=self.source == "模型")
            self.ask("confirm", intent)
            if intent.get("learned"):
                return f"模型建议「{dialogue.describe(intent)}」。请确认或取消，尚未执行。"
            return f"你指的是「{dialogue.describe(intent)}」吗？请确认或取消，尚未执行。"
        if intent.get("clause"):
            self.ask("clause", intent)
            parts = [NAMES[op], DIR_CN.get(intent.get("direction")), intent.get("target")]
            desc = " · ".join(p for p in parts if p)
            if "count" in intent:
                desc += f" × {intent['count']}"
            if intent.get("model_review"):
                return f"模型建议「{desc}」。确定要继续吗？尚未发送按键。"
            return f"只处理「{intent['clause']}」吗？预计动作是{desc}。尚未发送按键。"
        if op == "around" or (not cache and surroundings.match(text)):
            self.intent = {"op": "around"}
            return surroundings.describe(self.frame)
        if op == "history":
            return "展开「记录」可查看本次输入和游戏回显。"
        if op == "help" or op == "info":
            return self.help(text)
        if op in ("yes", "no", "cancel", "more"):
            return "当前没有需要处理的提示。"
        if op == "unsafe":
            return "没有执行。请每次只说一个明确动作。例如「往东走三步」。"
        if op == "unknown":
            if "error" in intent:
                return "本地模型暂时不可用。常用中文指令仍可使用。"
            if self.source == "模型":
                return "没有识别出单一动作。试试「帮助」，或切换到原版按键。"
            return self.help(text)
        return self.execute(intent, model=self.source == "模型")

    def help(self, text):
        if re.search("穿|脱|装备|盔甲|盾", text):
            return "输入「脱下盾牌」或「穿上盾牌」。有多件时，可以直接选背包里的字母。"
        if re.search("门", text):
            if self.door_review:
                return "点击相邻的门核对，或说「打开左边的门」。请确认方向后再执行。"
            return "靠近门后说「开右边的门」，也可以先说「开门」，再指方向。"
        if re.search("吃|食物", text):
            return (
                "背包食物有 " + "、".join(i["name"] for i in self.items if i["category"] == "food")
                if any(i["category"] == "food" for i in self.items)
                else "背包里没有认出的食物。"
            )
        return (
            "试试「查看背包」「往左走两步」「搜索三次」「脱下盾牌」「捡起来」。更多说法可点右上角「指令」。"
        )

    def answer(self, text, op, intent):
        frame = self.frame
        key = None
        if self.door_blocked and frame.mode == "direction":
            if op != "cancel":
                return doors.CANCEL
            self.press("\x1b")
            return self.hint() or "已取消，没有选择方向。"
        if self.meal_review and meals.meal_question(self):
            if op not in ("cancel", "no"):
                return meals.BUSY + "可取消或切换到原版按键。"
            key = "q" if meals.floor(frame) else "\x1b"
        elif op == "cancel":
            key = "n" if frame.mode == "yesno" else "\x1b"
        elif frame.mode == "yesno" and op in ("yes", "no"):
            key = "y" if op == "yes" else "n"
        elif frame.mode in ("more", "menu") and op == "more":
            key = " "
        elif frame.mode == "direction":
            if op == "move" and intent.get("count", 1) == 1:
                key = DIRECTIONS.get(intent.get("direction"))
            if text in ("自己", "脚下", "原地"):
                key = "."
        elif frame.mode in ("item", "menu"):
            m = re.fullmatch(r"(?:选|选择)?\s*([a-zA-Z$?*])", text)
            if m:
                key = m[1]
            elif op == "yes" and frame.mode == "menu":
                key = "\r"
        if not key:
            return self.hint() + " 输入「取消」可尝试返回。"
        # A pickup can span multiple message pages. Carry only the feedback
        # check through explicit page advances, never replay the action.
        pickup_page = frame.mode == "more" and key == " " and frame.fingerprint == self.pickup_page
        receipt = self.ground_receipt
        transfer = self.transfer_receipt
        meal = self.meal_receipt
        armor = self.armor_receipt
        self.press(key)
        if armor and frame.mode == "more" and key == " " and armor[0] == frame.fingerprint:
            _, initial, item, self.intent = armor
            return self.feedback(initial, item)
        if transfer and frame.mode == "more" and key == " " and transfer[0] == frame.fingerprint:
            _, item, change, drop = transfer
            if drop:
                self.intent = drop
                return self.feedback(frame, item)
            return sacks._finish(self, item, change)
        if meal and frame.mode == "more" and key == " " and meal[0] == frame.fingerprint:
            return meals.feedback(self, *meal[1:])
        if receipt and frame.mode == "more" and key == " " and receipt[0] == frame.fingerprint:
            return ground_pickup.feedback(self, *receipt[1:])
        return self.feedback(frame, pickup_page=pickup_page)

    def execute(self, intent, model=False, approved=False):
        op = intent["op"]
        direction = intent.get("direction", "")
        target = intent.get("target", "")
        count = intent.get("count", 1)
        if op == "autopickup":
            return pickup_setting.HINT
        if op == "adjust":
            return kit.HINT
        if self.door_review and op in ("open", "close"):
            return doors.offer(self, intent) if not approved else doors.HINT
        if self.meal_review:
            if intent.get("meal_query"):
                return meals.food_list(self)
            if op == "eat" and (count != 1 or not meals.ready(self.frame)):
                return (meals.hunger(self.frame) or "无法核对进食条件") + "，没有进食。"
        if self.ground_pickups and op == "look":
            return ground_pickup.describe(self)
        if self.ground_pickups and op in ("pickup", "pickup_some"):
            if target and intent.get("ground"):
                return ground_pickup.offer(self, intent)
            if not intent.get("plain_pickup") or target or op != "pickup":
                return ground_words.HINT
        if op == "route_step":
            return stepping.propose(self) if self.route_steps else "未开启路线单步。"
        if op == "path":
            if not self.routes:
                return "未开启路线预览。"
            return route_words.describe(self, target, show_keys=intent.get("show_keys", False))
        if op == "locate":
            return locate.describe(self, target) if self.locates else "未开启地图定位。"
        if op == "glance":
            return glance.inspect(self, target) if self.glances else "未开启地图远看。"
        if op == "help":
            return self.help("")
        if self.stock_counts and intent.get("stock_sources"):
            return stock_count.describe(self, intent, KEYS["apply"], question_matches)
        if op == "balance":
            frame = self.press(KEYS[op])
            self.native = frame.message
            return queries.balance(self.native) + self.hint()
        if op in ("inventory", "gear", "inspect"):
            if not self.refresh():
                return self.hint()
            if not self.items:
                return "没有读到背包物品。"
            if op == "inspect":
                if self.dialogue_mode and (item := dialogue.resolve_item(self.items, op, target)):
                    self._next_focus = dict(target=target, item=item.copy(), at=self.frame.fingerprint)
                if self.stock_counts and intent.get("pack_count"):
                    stock_count.remember(self, target)
                    self.stock_info = dict(target=target, counts={"P": sum(i["count"] for i in inventory.candidates(self.items, "inspect", target))})
                reply = queries.describe(self.items, target)
                return reply + "只统计背包清单，不含容器里的物品。" if intent.get("pack_count") else reply
            if op == "gear":
                worn = [item_label(i) + "（" + i["slot"] + "）" for i in self.items if i["equipped"]]
                return "当前装备有" + "、".join(worn) + "。" if worn else "没有装备在身的物品。"
            names = "、".join(i["name"] for i in self.items[:6])
            return f"背包里有 {len(self.items)} 种物品。{names}" + (
                " 等。" if len(self.items) > 6 else "。"
            )
        if op == "status":
            status = meals.hunger(self.frame) if self.meal_review else ""
            return short_status(self.frame) + (status + "。" if status else "")
        if op in actions.RESERVES:
            if not self.reserves:
                return "请在余量试玩中使用保留数量。"
            if approved:
                move = reserve.movement(intent)
                if not move:
                    return "无法核实要移动的数量，已停止。"
                return self.execute(move, approved=True)
            if op == "drop_keep":
                return reserve.offer_drop(self, intent)
            return sacks.execute(self, intent, False, KEYS[op], question_matches)
        if op in sacks.COUNTED and not self.portions:
            return "请在分装试玩中按数量存取物品。"
        if op in sacks.OPS or op == "sack_contents":
            return sacks.execute(self, intent, approved, KEYS[op], question_matches)
        if op not in KEYS and op != "move":
            return "暂不支持这个动作。"
        if op == "move" and direction not in DIRECTIONS:
            return "请指定移动方向。"
        if not isinstance(count, int) or not 1 <= count <= 20:
            return "每次最多 20 步。"
        if op == "pickup" and target:
            floor = self.press(":")
            self.native = floor.message
            if floor.mode != "play":
                return self.hint()
            desc = re.search(r"(?:^|  )You (?:see|feel) here (.+?)\.$", floor.message)
            if not desc or not inventory.candidates(
                inventory.parse_inventory("a - " + desc[1]), "pickup", target
            ):
                return "无法确认脚下只有指定物品。可以输入「捡起来」进入原版拾取流程。"
        if op in ("cast", "name") and target:
            return "请先输入「施法」或「命名」，再在游戏里选择目标。"
        item = None
        if op in ITEMS:
            if op == "drop_some" and (not target or "count" not in intent):
                return "请指明物品和数量。"
            previous = self.frame
            listed = op == "eat" and "meal_index" in intent
            listing = self.meal_snapshot if listed and self.meal_list else None
            if listed and (not listing or not listing.valid(self) or not listing.matches(intent)):
                return meal_choice.EXPIRED
            if (not listed or approved) and not self.refresh():
                return self.hint()
            if listed and not listing.valid(self):
                return meal_choice.EXPIRED
            if self.meal_review and op == "eat" and not meals.same_turn(previous, self.frame):
                return "核对背包时画面发生变化。没有进食。"
            options = inventory.candidates(self.items, op, target)
            if self.meal_review and op == "eat" and target in meals.NAMES:
                options = [i for i in options if meals.visible_name(i) == meals.NAMES[target]]
            if intent.get("bound") and options != [intent.get("expected")]:
                return "物品信息已变化，请重新选择。"
            if not options:
                return f"背包里没有可{NAMES[op]}的「{target or '物品'}」。没有执行。"
            if len(options) > 1 or (not target and op in CONFIRM):
                self.ask("choose", intent, options)
                self.pending["model"] = model
                return f"要{NAMES[op]}哪一件？请点选物品或输入背包字母。"
            item = options[0]
            if approved and intent.get("expected") != item:
                return "物品信息已变化，请重新选择。"
            if op == "drop_some" and count > item["count"]:
                return f"只有 {item['name']} × {item['count']}，不足 {count}。没有放下物品。"
            intent["expected"] = item.copy()
        desc = NAMES[op] + (" " + item_label(item) if item else "")
        if op == "eat" and self.meal_review:
            if intent.get("meal_stock", item["count"]) != item["count"]:
                return "背包里的数量和描述不符。没有进食。"
            if not meals.ready(self.frame) or not meals.supported(item):
                return "无法核对背包食物或角色状态。请用原版按键自行选择。"
            if approved:
                return meals.consume(self, item)
            desc = f"只吃背包 {item_label(item)} × 1，跳过地上的食物"
        if direction in DIR_CN:
            desc += " · 向" + DIR_CN[direction]
        if op == "drop_some":
            desc += f" × {count}（共有 {item['count']}）"
        elif op == "drop":
            desc += f" × {item['count']}（整组）"
        elif count > 1:
            desc += f" × {count}"
        if not approved and (
            model
            or intent.get("armor_reference")
            or intent.get("spoken_action")
            or intent.get("background")
            or op in CONFIRM
            or op == "ascend"
            and self.frame.stats["depth"] == "Dlvl:1"
        ):
            self.ask("confirm", intent)
            if intent.get("armor_reference"):
                self.pending["gear_summary"] = desc
            why = "离开第一层可能结束本局。" if op == "ascend" else ""
            return ("模型建议 " if model else "") + desc + "。" + why + "确定执行吗？"
        before = self.frame
        if op in ("move", "wait", "search"):
            return self.repeat(op, direction, count)
        # act() has already re-read the live screen. Only reuse a completed
        # look on that exact frame object. Every game key invalidates it.
        if op == "look" and self.last_look is before:
            return self.feedback(before)
        self.press(KEYS[op])
        if op == "look" and self.frame.mode == "play" and self.frame.message:
            self.last_look = self.frame
        if item and question_matches(op, self.frame):
            # The quantity and letter form one answer to getobj's drop prompt.
            prefix = str(count) if op == "drop_some" and count < item["count"] else ""
            self.press(prefix + item["letter"])
        if direction in DIRECTIONS and self.frame.mode == "direction":
            self.press(DIRECTIONS[direction])
        return self.feedback(before, item)

    def repeat(self, op, direction, count):
        start = self.frame
        steps = 0
        reason = ""
        for n in range(count):
            prev = self.frame
            if op == "move":
                dx, dy = OFFSET[direction]
                tile = prev.cell(prev.x + dx, prev.y + dy)
                if count > 1 and tile not in (".", "#", " ", "", "|", "-", "+"):
                    reason = "前方有目标，已在接触前停下。"
                    break
                self.press(DIRECTIONS[direction])
                if self.frame.mode == "play" and (prev.x, prev.y) == (
                    self.frame.x,
                    self.frame.y,
                ):
                    if self.frame.stats["turn"] == prev.stats["turn"]:
                        reason = {
                            "-": "前方是墙或门框，没走动。",
                            "|": "前方是墙或门框，没走动。",
                            "+": "门还关着，试试「开门」。",
                        }.get(tile, "前方无法通过，没走动。")
                    else:
                        reason = "位置未变，游戏回合已推进。"
                    break
            else:
                self.press(KEYS[op])
            if self.frame.mode != "play":
                break
            steps += 1
            if self.frame.message or self.frame.stats["hp"] != prev.stats["hp"]:
                break
            if count > 1 and any(
                self.frame.cell(self.frame.x + dx, self.frame.y + dy).isalpha()
                and [self.frame.x + dx, self.frame.y + dy] not in (self.frame.pets or ())
                for dx, dy in OFFSET.values()
            ):
                reason = "身旁出现生物，已停下。"
                break
        self.native = self.frame.message
        if self.frame.mode != "play":
            return self.hint()
        if op == "move":
            msg = f"向{DIR_CN[direction]}走了 {steps} 步。" if steps else ""
        else:
            elapsed = self.frame.stats["turn"] - start.stats["turn"]
            if not elapsed and self.native in MESSAGES:
                return MESSAGES[self.native] + "没有消耗回合。"
            msg = f"{NAMES[op]}了 {elapsed} 回合。"
        return msg + reason + MESSAGES.get(self.native, "")

    def feedback(self, before, item=None, *, pickup_page=False):
        result = self.frame
        self.native = result.message
        op = "pickup" if pickup_page else self.intent["op"]
        if result.mode != "play":
            if self.gear_dialogue and item and result.mode == "more" and op in ("wear", "takeoff"):
                self.armor_receipt = (result.fingerprint, before, item.copy(), self.intent.copy())
            if self.recount and item and result.mode == "more" and op in ("drop", "drop_some", "drop_keep"):
                drop = dict(op=op, count=self.intent.get("count", item["count"]))
                self.transfer_receipt = (result.fingerprint, item, None, drop)
            if result.mode == "more" and op == "pickup":
                self.pickup_page = result.fingerprint
            return self.hint()
        line = MESSAGES.get(result.message, "")
        old_inventory = self.items
        if op not in ("look", "search", "wait", "open", "close", "kick"):
            if not self.refresh():
                return self.hint()
        if op == "pickup":
            counts = {i["letter"]: i["count"] for i in old_inventory}
            picked = [i["name"] for i in self.items if i["count"] > counts.get(i["letter"], 0)]
            if picked:
                return "已捡起" + "、".join(picked) + "。"
        if item and op in ("takeoff", "wear", "puton", "remove", "wield"):
            after = next((i for i in self.items if i["letter"] == item["letter"]), None)
            if after and after["equipped"] == (op in ("wear", "puton", "wield")):
                if op in ("wear", "takeoff"):
                    kit.remember(self, item, after)
                change = ""
                if (ac := before.stats.get("ac")) != result.stats["ac"]:
                    change = f" 防御 AC {ac} → {result.stats['ac']}。"
                return f"已{NAMES[op]}{item['name']}。" + change
            return line or "未确认装备发生变化，请查看游戏消息。"
        if item and op in ("drop", "drop_some", "drop_keep"):
            count = self.intent.get("count", item["count"])
            if op == "drop_keep":
                count = item["count"] - count
            remaining = next((i["count"] for i in self.items if i["letter"] == item["letter"]), 0)
            if item["count"] - remaining == count:
                if self.recount:
                    stock_count.transferred(self, item["raw"])
                return f"已放下{item['name']} × {count}，该组还剩 {remaining}。"
            return "未核实放下的数量，请查看背包和原版消息。"
        if op in ("pickup", "eat", "drink", "read", "throw"):
            after = {i["letter"]: i for i in self.items}
            if item and (item["letter"] not in after or after[item["letter"]]["count"] < item["count"]):
                return f"已{NAMES[op]}{item['name']}。"
        if line:
            return line
        if self.native:
            return ""
        if before.stats and result.stats.get("turn") == before.stats["turn"]:
            return "游戏回合未变。"
        return short_status(result)
