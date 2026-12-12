"""Test a frozen holdout against fresh, disposable NetHack games. Never connect to the user's game."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from adventure import ITEMS, KEYS, Adviser
from nhtty import DIRECTIONS, OFFSET
from test_real import isolated_game

OUT = Path(__file__).resolve().parents[1] / ".local/pilot"


def summary(g):
    frame = g.frame
    return dict(
        turn=frame.stats.get("turn"),
        ac=frame.stats.get("ac"),
        xy=[frame.x, frame.y],
        mode=frame.mode,
        saved=frame.dead and g.tty.has_save(),
        items={i["letter"]: [i["name"], i["equipped"], i["count"]] for i in g.items},
    )


def case(adviser, row, *, review_context=False):
    gold = row["label"]
    text = row["text"]
    op = gold["op"]
    with isolated_game() as g:
        g.review_context = review_context
        g.adviser = adviser
        if op == "wear" and "盾" in gold.get("target", ""):
            g.act("脱下盾牌")
        before = summary(g)
        if before["mode"] != "play":
            return dict(**row, result="fixture_error", before=before)
        plan = g.preview(text)
        match = plan["prediction"] == gold
        keys = []
        replies = []

        def send(value, **kwargs):
            state = g.act(value, **kwargs)
            keys.extend(step["key"] for step in g.steps)
            replies.append(state["events"][-1]["reply"])

        result = dict(
            **row,
            prediction=plan["prediction"],
            source=plan["source"],
            before=before,
            match=match,
            keys=keys,
            replies=replies,
        )
        if op == "unknown":
            # Exercise the ordinary submission path, including guarded refusals.
            # Never confirm an unexpected recommendation.
            send(text, typed=True)
            result["prediction"] = g.events[-1]["prediction"]
            result["match"] = result["prediction"] == gold
        else:
            send(text, typed=True, preview_id=plan["preview_id"], review_only=not match)
            if match and g.pending and g.pending["type"] == "confirm":
                send("确定")
            if match and op == "save" and g.frame.mode == "yesno" and "Really save?" in g.frame.prompt:
                send("确定")
        after = summary(g)
        result.update(after=after, pending=g.pending and g.pending["type"], message=g.native)
        if op == "unknown":
            result["result"] = (
                "stopped" if not keys and not g.pending and before == after else "unexpected_input"
            )
        elif not match:
            assert not keys and before == after
            result["result"] = "withheld"
        elif op in ("around", "status"):
            ok = not keys and before == after and bool(replies[0])
            result["result"] = "observed" if ok else "mismatch"
        elif op in ("inventory", "gear", "look"):
            ok = keys and keys[0] == (":" if op == "look" else "i") and before["turn"] == after["turn"]
            result["result"] = "observed" if ok else "mismatch"
        elif op == "save":
            result["result"] = "saved" if after["saved"] and "S" in keys and "y" in keys else "mismatch"
        elif op == "move":
            dx, dy = OFFSET[gold["direction"]]
            count = gold["count"]
            ok = bool(keys) and len(keys) <= count and all(k == DIRECTIONS[gold["direction"]] for k in keys)
            end = [before["xy"][0] + dx * count, before["xy"][1] + dy * count]
            if ok and after["xy"] == end:
                result["result"] = "moved"
            elif (ok or not keys) and (
                "停" in replies[-1] or "没走动" in replies[-1] or "未变" in replies[-1] or g.native
            ):
                result["result"] = "blocked_or_partial"
            else:
                result["result"] = "mismatch"
        elif op in ("wait", "search"):
            n = gold["count"]
            passed = after["turn"] - before["turn"]
            if not keys or len(keys) > n or any(k != KEYS[op] for k in keys):
                result["result"] = "mismatch"
            elif passed == n:
                result["result"] = "elapsed"
            else:
                result["result"] = "blocked_or_partial"
        elif op in ITEMS:
            if KEYS[op] not in keys:
                result["result"] = "item_unavailable" if g.pending or "没有" in replies[-1] else "mismatch"
            else:
                pos = keys.index(KEYS[op])
                letter = keys[pos + 1] if pos + 1 < len(keys) else ""
                # When only one item can be removed NetHack can skip the
                # inventory question. Resolve it from the actual equipment delta.
                if op in ("wear", "takeoff"):
                    changed = [
                        key
                        for key, old_item in before["items"].items()
                        if key in after["items"] and old_item[1] != after["items"][key][1]
                    ]
                    if len(changed) == 1:
                        letter = changed[0]
                old = before["items"].get(letter)
                new = after["items"].get(letter)
                if not old or gold["target"] not in old[0]:
                    result["result"] = "check_target"
                elif op in ("wear", "takeoff"):
                    result["result"] = (
                        "equipment_changed"
                        if new
                        and old[1] != new[1]
                        and new[1] == (op == "wear")
                        and after["ac"] != before["ac"]
                        else "mismatch"
                    )
                else:
                    result["result"] = (
                        "item_removed" if not new or new[2] < old[2] else "blocked_or_partial"
                    )
        else:
            ok = KEYS[op] in keys
            if "direction" in gold:
                ok = ok and DIRECTIONS[gold["direction"]] in keys
            result["result"] = "sent_only" if ok else "mismatch"
        return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", choices=["mini", "lora", "qwen"], default="mini")
    args = ap.parse_args()
    os.environ["NH_FAST_TTY"] = "1"
    adviser = Adviser(args.model)
    adviser.loader.result()
    path = OUT / ("game-" + args.model + ".jsonl")
    cases = [json.loads(line) for line in (OUT / "test.jsonl").read_text().splitlines()]
    stats = Counter()
    try:
        with path.open("w") as out:
            for i, row in enumerate(cases, 1):
                result = case(adviser, row)
                out.write(json.dumps(result, ensure_ascii=False) + "\n")
                out.flush()
                stats[result["result"]] += 1
                if i % 20 == 0:
                    print(i, dict(stats), flush=True)
    finally:
        adviser.pool.shutdown()
    print(len(cases), dict(stats))


if __name__ == "__main__":
    main()
