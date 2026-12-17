"""Optional predictors are loaded lazily and never receive any game state."""

import re
from pathlib import Path

import actions
import local_ai

RUN = Path(__file__).resolve().parent / ".local"
NAMES = {
    "qwen": local_ai.MODEL_NAME,
    "mini": "MiniLM · 118M",
    "mini2": "MiniLM · 118M · 第二轮",
    "mini7fast": "MiniLM · 118M · 快速追问",
    "mini15": "MiniLM · 118M · 路线单步",
    "mini14": "MiniLM · 118M · 路线预览",
    "mini13": "MiniLM · 118M · 地图定位",
    "mini11": "MiniLM · 118M · 远看",
    "mini9": "MiniLM · 118M · 余量分类",
    "mini7": "MiniLM · 118M · 口语",
    "mini6": "MiniLM · 118M · 对话",
    "mini5": "MiniLM · 118M · 36 动作",
    "context-mini": "MiniLM · 118M · 语境",
    "context-qwen": "MiniLM + Qwen 0.5B · 语境",
    "hybrid": "MiniLM + Qwen 0.5B · 分流",
    "lora": "Qwen2.5 · 0.5B LoRA",
}


def build(name, *, checkpoint=None, collect_gold=False):
    if name == "qwen":
        return local_ai.build_parser()
    context = name in ("context-mini", "context-qwen", "hybrid")
    if name in ("mini", "mini2", "mini5", "mini6", "mini7", "mini7fast", "mini9", "mini11", "mini13", "mini14", "mini15") or context:
        import torch

        from experiments.encoder.model import BASE, load_model

        torch.set_num_threads(1)
        weights = (
            "round2/candidate/fluent/frozen.safetensors" if name != "mini" else "encoder/frozen.safetensors"
        )
        if name in ("mini5", "mini6", "mini7", "mini7fast", "mini9", "mini11", "mini13", "mini14", "mini15"):
            from experiments.round5.head import WEIGHTS
            from experiments.round5.head import build as build_wide

            encoder = load_model(RUN / weights, BASE)
            predictor = build_wide(encoder, checkpoint or WEIGHTS)
        else:
            encoder = load_model(checkpoint or RUN / weights, BASE)
            predictor = encoder.predict
    elif name == "lora":
        from experiments.lora.pilot import build_parser

        predictor = build_parser(adapter=RUN / "lora/adapter.safetensors")
    else:
        raise ValueError("Unknown model")

    def suggest(text):
        if not actions.is_utterance(text) or local_ai.RISK.search(text) or local_ai.LIMIT.search(text):
            return {"op": "unknown"}
        candidate = actions.normalize(predictor(text))
        target = candidate.get("target")
        if target is not None and (target not in text or re.fullmatch("[A-Za-z]", target)):
            return {"op": "unknown"}
        return candidate

    if name in ("mini7", "mini9", "mini11", "mini13", "mini14", "mini15"):
        from experiments.round7.head import build as build_reply

        suggest.reply = build_reply(encoder)
        suggest.reply("wait", "改成两回合")
    if name == "mini15":
        from experiments.round15.head import load

        suggest.step = load(encoder)
        suggest.step("沿路线走一步")
    if name in ("mini14", "mini15"):
        from experiments.round14.head import load

        def build_pickup_settings():
            from experiments.round57.train import load as settings
            return settings(RUN / "round57/extra", "tuned", shared=encoder)

        def build_pair_edits():
            from experiments.round58.train import load as pairs
            return pairs(RUN / "round58/extra", "tuned", shared=encoder)

        def build_forecast():
            from experiments.round59.train import load as forecast
            return forecast(RUN / "round59/contrast", "tuned", shared=encoder)

        def build_stock_goals():
            from experiments.round60.train import load as totals
            return totals(RUN / "round60/contrast", "tuned", shared=encoder)

        def build_stock_requests():
            from experiments.round61.train import load as requests
            return requests(RUN / "round61/base", "tuned", shared=encoder)

        suggest.build_stock_requests = build_stock_requests
        suggest.build_stock_goals = build_stock_goals
        suggest.build_forecast = build_forecast
        suggest.build_pair_edits = build_pair_edits
        suggest.build_pickup_settings = build_pickup_settings
        suggest.path = load(encoder)
        suggest.path("到金币怎么走")
        if collect_gold and (RUN / "round40/model/fetch.safetensors").is_file():
            from experiments.round40.train import HEAD

            suggest.fetch = HEAD.load(encoder)
    if name == "mini13":
        from experiments.round13.head import load

        suggest.locate = load(encoder)
        suggest.locate("地图上哪里有下楼梯")
    if name == "mini11":
        from experiments.round11.head import load

        suggest.glance = load(encoder)
        suggest.glance("看看宠物")
    if name == "mini9":
        from experiments.round9.head import load

        suggest.keep = load(encoder)
        suggest.keep("口粮留一份，其余的放到地上")
    if context:
        from contextual import build_router

        suggest.route = build_router(name, encoder)
    # Warm up separately from the first in-game request.
    suggest("看看背包")
    return suggest
