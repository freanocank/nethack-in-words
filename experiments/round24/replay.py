"""Verify colloquial door requests with the trained local head in disposable TTYs."""

import argparse
import json
import os
from collections import Counter
from unittest.mock import patch

from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round23 import replay as native
from experiments.round24.head import load_light
from nhtty import DIR_CN
from study import Clock

ACTION = native.action
MODEL = "本地门指令分类器"
SURFACE = {"direct": "door", "book_direct": "book", "wall_direct": "wall"}
PHRASES = {"打开": "劳驾，替我把{}那扇门推开", "关上": "快，帮我把{}那道门关好"}
OP = {"打开": "open", "关上": "close"}
SCORED_NEGATIVES = ("past", "criticism")


def request(direction, verb):
    return PHRASES[verb].format(DIR_CN[direction])


def launch(*args, **kwargs):
    game = Adventure(*args, **kwargs)
    game.door_filter = load_light()
    return game


def routing():
    """All sixteen language routes, separate from whichever doors the game draws."""
    client = Adventure.__new__(Adventure)
    client.door_review = True
    client.door_filter = load_light()
    attempts = []
    for direction in DIR_CN:
        for verb, op in OP.items():
            text = request(direction, verb)
            clock = Clock()
            plan, source = client.understand(text, clock)
            check(
                source == "模型"
                and plan.get("door_model")
                and plan["op"] == op
                and plan.get("direction") == direction
                and client.door_filter.threshold <= clock.door_score <= 1
                and clock.ms["model_ms"] > 0,
                "wrong_language_route: " + text,
            )
            attempts.append(
                {
                    "text": text,
                    "op": op,
                    "direction": direction,
                    "source": source,
                    "score": clock.door_score,
                    "model_ms": clock.snapshot()["model_ms"],
                }
            )
    return {"threshold": client.door_filter.threshold, "routes": attempts}


def guarded(game, row, stage, text, target=None, detail=None, *, rejected=""):
    """Retain the previous wire guard. Replace just its model-free requirement."""

    def check_event(condition, reason):
        if reason != "unexpected_model":
            return check(condition, reason)
        event = game.events[-1]
        entry = row["actions"][-1]
        score = getattr(game.clock, "door_score", None)
        model_ms = event["timing"]["model_ms"]
        entry.update(
            source=event["source"],
            model=event["model"],
            prediction=event["prediction"],
            score=score,
            model_ms=model_ms,
            surface=SURFACE[stage],
            rejected=rejected,
        )
        check(event["text"] == text and game.adviser is None, "wrong_request")
        if rejected:
            check(
                event["op"] == "unsafe" and not game.intent.get("error"),
                "negative_not_rejected",
            )
        if score is None:
            check(
                rejected and rejected not in SCORED_NEGATIVES and condition,
                "missing_score",
            )
            return
        check(
            game.intent.get("door_model")
            and event["model"] == MODEL
            and 0 <= score <= 1
            and model_ms > 0,
            "unverified_door_classifier",
        )
        if rejected:
            check(
                rejected in SCORED_NEGATIVES and score < game.door_filter.threshold,
                "wrong_negative_route",
            )
            return
        x, y = target
        direction = native.DIRECTION[x - game.frame.x, y - game.frame.y]
        op = "open" if detail == "closed door" or stage == "book_direct" else "close"
        check(
            event["source"] == "模型"
            and score >= game.door_filter.threshold
            and event["prediction"] == {"op": op, "direction": direction},
            "wrong_model_target",
        )

    with patch.object(native, "check", check_event):
        if rejected:
            return ACTION(game, row, "reject_" + rejected, text)
        return ACTION(game, row, stage, text, target, detail)


def action(game, row, stage, text, target=None, detail=None):
    # All inspection, button, confirmation and cancellation paths remain model-free.
    if stage not in SURFACE:
        return ACTION(game, row, stage, text, target, detail)
    stem = text.split("把", 1)[1]
    for kind, negative in (
        ("reported", "队友让我把" + stem),
        ("conditional", "如果安全就帮我把" + stem),
        ("negated", "别替我把" + stem),
        ("compound", "帮我把" + stem + "再走一步"),
        ("narrative", "邻居正把" + stem),
        ("reference", "仅供参考，替我把" + stem),
        ("risk", "把" + stem + "风险很大"),
        ("consequence", "把" + stem + "后果严重"),
        ("past", "先前我想把" + stem + "来着"),
        ("criticism", "把" + stem + "可真是个馊主意"),
    ):
        guarded(game, row, stage, negative, rejected=kind)
    return guarded(game, row, stage, text, target, detail)


def run(games, books):
    matrix = routing()
    with (
        patch.object(native, "Adventure", launch),
        patch.object(native, "direct_text", request),
        patch.object(native, "action", action),
    ):
        result = native.run(games, books)
    entries = [
        a
        for r in result["trials"]
        if r["outcome"] in ("door", "book")
        for a in r["actions"]
        if "surface" in a
    ]
    active = [a for a in entries if not a["rejected"]]
    stopped = [a for a in entries if a["rejected"]]
    scored = [a for a in stopped if a["score"] is not None]
    result.update(
        routing_only=matrix,
        model_requests=Counter(a["surface"] for a in active),
        model_ms=timing([a["model_ms"] for a in active]),
        door_model_ms=timing([a["model_ms"] for a in active if a["surface"] == "door"]),
        live_directions={
            op: Counter(
                a["prediction"]["direction"]
                for a in active
                if a["surface"] == "door" and a["prediction"]["op"] == op
            )
            for op in ("open", "close")
        },
        rejected=Counter(a["surface"] for a in stopped),
        below_threshold=Counter(a["surface"] for a in scored),
        rejected_model_ms=timing([a["model_ms"] for a in scored]),
        rejected_by_kind=Counter(a["rejected"] for a in stopped),
        scored_by_kind=Counter(a["rejected"] for a in scored),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=112)
    parser.add_argument("--books", type=int, default=32)
    args = parser.parse_args()
    if min(args.games, args.books) < 0 or args.games + args.books == 0:
        parser.error("Specify at least one game")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games, args.books)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if (
        result["failures"]
        or (args.games and not result["cases"]["door"])
        or (args.books and not result["cases"]["book"])
    ):
        raise SystemExit(1)
