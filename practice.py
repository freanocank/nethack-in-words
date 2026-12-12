"""Opt-in elicitation of Chinese requests, isolated from game input and play logs."""

import json
import secrets
from collections import OrderedDict
from pathlib import Path
from time import monotonic

import actions
from study import Clock

DECK = Path(__file__).parent / "experiments/round4/prompts.json"


class Practice:
    """Bind a short-lived preview to its original text, prediction, and scenario."""

    def __init__(self, study, recognize, deck=DECK):
        self.study = study
        self.recognize = recognize
        self.cards = {c["id"]: c for c in json.loads(deck.read_text(encoding="utf-8"))}
        self.drafts = OrderedDict()

    def expire(self):
        while self.drafts and next(iter(self.drafts.values()))[0] < monotonic() - 300:
            self.drafts.popitem(last=False)

    def directory(self):
        self.expire()
        return {
            "cards": [{"id": c["id"], "scene": c["scene"]} for c in self.cards.values()],
            "samples": self.study.library(),
        }

    def attempt(self, card, text, model):
        if not isinstance(card, str) or card not in self.cards:
            raise ValueError("找不到这张情境卡，请刷新页面。")
        if not isinstance(text, str) or not actions.is_utterance(text):
            raise ValueError("请用中文写一句话，最多 160 字。")
        text = text.strip()
        clock = Clock()
        intent, source = self.recognize(text, clock)
        if "error" in intent:
            raise ValueError("本地模型暂时不可用，稍后再试。")
        timing = clock.snapshot()
        event = dict(
            id=secrets.token_hex(16),
            text=text,
            source=source,
            prediction=actions.normalize(intent),
            timing=timing,
            practice=card,
            context=None,
            previewed=True,
            review_only=True,
            model=model if timing["model_ms"] else None,
        )
        self.expire()
        if len(self.drafts) >= 16:
            self.drafts.popitem(last=False)
        self.drafts[event["id"]] = (monotonic(), event)
        return {**event, "expected": self.cards[card]["label"]}

    def save(self, draft_id, rewrite=None):
        self.expire()
        if not isinstance(draft_id, str) or draft_id not in self.drafts:
            raise ValueError("这次试说已保存或过期，请重新试说。")
        _, event = self.drafts[draft_id]
        label = self.cards[event["practice"]]["label"]
        result = self.study.review(event, label, rewrite)
        del self.drafts[draft_id]
        return result
