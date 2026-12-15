"""Execute fixed three-command openings with verified confirmations only."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import spoken_actions
from experiments.checkpoint53.preview import options
from experiments.round42.opening import client, play, say, supplies
from experiments.round54.evaluate import read
from test_real import isolated_game

QUERIES = dict(
    around="around",
    ground1="look",
    gear="gear",
    inventory="inventory",
    contents1="sack_contents",
)
EXPECTED = {
    "off": "takeoff",
    "on": "wear",
    "wait": "wait",
    "search": "search",
    "store1": "stash_some",
    "take1": "retrieve_some",
    "drop1": "drop_some",
    "pickup1": "pickup_some",
    "plan1": "stash_some",
    **QUERIES,
}


def step(g, task, text, row, initial):
    if not g.pending:
        preview = g.preview(text)
        plan = g.preview_cache["intent"]
        row.update(plan=plan, source=preview["source"])
        if plan["op"] != EXPECTED[task]:
            return False
        if task in ("wait", "search") and plan.get("count", 1) != (
            2 if task == "search" else 1
        ):
            return False
        if task in ("on", "off") and plan.get("target") != "软呢帽":
            return False
    events = row["events"]
    if task not in QUERIES:
        ok = play(g, task, text, events, initial)
        return ok and (task != "abort" or not g.pending)
    before = g.frame.stats["turn"]
    event = say(g, events, text)
    if (
        g.pending
        and g.pending["type"] == "clause"
        and g.pending["intent"]["op"] == QUERIES[task]
    ):
        event = say(g, events, "确定")
    if g.pending or before != g.frame.stats["turn"] or event["op"] != QUERIES[task]:
        return False
    reply = event["reply"]
    if task == "around":
        return bool(reply and not any(e["keys"] for e in events))
    if task == "gear":
        return "软呢帽" in reply and "皮夹克" in reply
    if task == "inventory":
        return f"{len(g.items)} 种物品" in reply
    return "口粮 × 1" in reply


def run(out):
    groups = defaultdict(list)
    for name, task, text in read("play"):
        groups[name].append((task, text))
    out.mkdir()
    for mode in ("off", "previous", "rules_off", "rules", "current"):
        enabled = mode in ("previous", "rules", "current")
        with client(
            enabled,
            **options(53, enabled),
            spoken_commands=mode not in ("previous", "off"),
            action_filter=spoken_actions.load() if mode == "current" else None,
        ) as adviser:
            passed = 0
            for name, tasks in groups.items():
                rows = []
                with isolated_game("archeologist") as g:
                    g.adviser = adviser
                    initial = supplies(g)
                    assert initial >= 3 and g.frame.mode == "play"
                    for task, text in tasks:
                        row = dict(task=task, text=text, events=[], initial=initial)
                        start = perf_counter()
                        row["ok"] = step(g, task, text, row, initial)
                        row["ms"] = round(1000 * (perf_counter() - start), 3)
                        row["rations"] = supplies(g)
                        rows.append(row)
                        if not row["ok"]:
                            break
                (out / f"{mode}-{name}.json").write_text(
                    json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
                )
                passed += int(rows[-1]["ok"])
                print(mode, name, sum(x["ok"] for x in rows), flush=True)
            print(mode, passed, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    run(p.parse_args().output)
