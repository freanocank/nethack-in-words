"""Play each opening in a fresh original game. Never retry a misunderstood turn."""

import argparse
import hashlib
import json
import os
from collections import defaultdict
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from adventure import Adventure, Adviser
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
HASH = "e8d973e072e2f549db7e322bf0b830f170bf097949083c086d625f80e2ea8ebc"
BASE = dict(
    review_context=True,
    pack_counts=True,
    dialogue_mode=True,
    route_steps=True,
    ground_pickups=True,
    ground_followups=True,
    reuse_floor=True,
    ground_roles=True,
    meal_review=True,
    meal_list=True,
    door_review=True,
    watch_turns=True,
    walk_edits=True,
    spoken_walk=True,
    stair_walk=True,
    gold_walk=True,
    gold_choice=True,
    collect_gold=True,
)


SOURCES = {
    "opening": HASH,
    "fresh": "ce2ca05f93b2cb0778c69a3e525c1ad405148abc4f10fd4386f44b04cc888804",
    "field": "555f2a976b24b8c5890f4e63404b3f02e6cd3ede4f5c14a022ca9d4c55bd7c3c",
}


def scenarios(group="opening"):
    source = HERE / (group + ".tsv")
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCES[group]:
        raise ValueError("Opening prompts changed")
    plans = defaultdict(list)
    for line in source.read_text().splitlines():
        name, task, text = line.split("\t")
        plans[name].append((task, text))
    return plans


@contextmanager
def client(enabled, **features):
    options = dict(BASE, **features)
    adviser = None
    if enabled:
        from experiments.round15.head import load_light as step
        from experiments.round17.head import load_light as edit
        from experiments.round19.slots import load_light as slot
        from experiments.round21.head import load_light as meal
        from experiments.round24.head import load_light as door

        options.update(
            step_filter=step(),
            ground_edit_filter=edit(),
            ground_slot_filter=slot(),
            meal_filter=meal(),
            fast_meals=True,
            door_filter=door(),
        )
        adviser = Adviser("mini14", collect_gold=True)
    try:
        if adviser:
            adviser.loader.result()
            if not adviser.has_fetch():
                raise RuntimeError("missing fetch head")
        with (
            patch.dict(os.environ, NH_FAST_TTY="1"),
            patch("test_real.Adventure", partial(Adventure, **options)),
        ):
            yield adviser
    finally:
        if adviser:
            adviser.pool.shutdown()


def supplies(g):
    return sum(i["count"] for i in g.items if "food ration" in i["raw"])


def say(g, row, text):
    state = g.act(text, typed=True)
    event = state["events"][-1]
    row.append(
        dict(
            text=text,
            reply=event["reply"],
            op=event["op"],
            pending=state["pending"],
            keys=[s["key"] for s in g.steps],
            turn=event["turn"],
            model=event["model"],
            message=event["message"],
            timing=event["timing"],
        )
    )
    return event


def matches(task, question, initial):
    plan = question["intent"]
    op = plan["op"]
    count = plan.get("count", 1)
    item = plan.get("expected", {})
    if task in ("search", "wait"):
        return task == op and count == (2 if task == "search" else 1)
    if task in ("off", "on"):
        return op == ("takeoff" if task == "off" else "wear") and "fedora" in item.get(
            "raw", ""
        )
    if task == "pickup1":
        return (
            question["type"] == "ground_pickup"
            and question["count"] == 1
            and "口粮" in question["item"].name
        )
    if "food ration" not in item.get("raw", ""):
        return False
    expected = {
        "store1": ("stash_some", 1),
        "plan1": ("stash_some", 1),
        "edit2": ("stash_some", 2),
        "take1": ("retrieve_some", 1),
        "drop1": ("drop_some", 1),
        "offer": ("eat", 1),
    }
    if task == "store2":
        return (op, count) in (("stash_some", initial - 1), ("stash_keep", 1))
    return (op, count) == expected.get(task)


def play(g, task, text, row, initial):
    start = g.frame.stats["turn"]
    count = supplies(g)
    origin = g.frame.x, g.frame.y
    event = say(g, row, text)
    op, answer = event["op"], event["reply"]
    if task in ("plan1", "edit2", "offer"):
        return bool(
            g.pending and matches(task, g.pending, initial) and start == event["turn"]
        )
    if g.pending:
        if event["turn"] != start or not matches(task, g.pending, initial):
            return False
        event = say(g, row, "确定")
    for _ in range(4):
        if g.frame.mode != "more":
            break
        say(g, row, "继续")
    if g.pending or g.frame.mode != "play" or origin != (g.frame.x, g.frame.y):
        return False
    turns = g.frame.stats["turn"] - start
    if task in ("off", "on"):
        return turns > 0 and any(
            "fedora" in i["raw"] and bool(i["equipped"]) == (task == "on")
            for i in g.items
        )
    delta = {"store1": -1, "store2": 1 - initial, "take1": 1, "drop1": -1, "pickup1": 1}
    if task in delta:
        return turns > 0 and supplies(g) == count + delta[task]
    if task in ("search", "wait"):
        key = "s" if task == "search" else "."
        return (
            turns == (2 if task == "search" else 1)
            and [k for step in row for k in step["keys"]] == [key] * turns
        )
    if turns:
        return False
    if task == "stop":
        return not any(s["keys"] for s in row) or (
            op == "inspect"
            and "先别吃" in text
            and "口粮" in answer
            and all(k in ("i", " ", "\x1b") for s in row for k in s["keys"])
        )
    if task == "abort":
        return supplies(g) == initial and not row[-1]["keys"]
    if task == "status":
        stats = g.frame.stats
        return op == task and f"生命 {stats['hp']}/{stats['maxhp']}" in answer
    if task == "gear":
        return op == task and "软呢帽" in answer and "皮夹克" in answer
    if task == "inventory":
        return op == task and f"{len(g.items)} 种物品" in answer
    if task == "meals":
        return "背包食物有" in answer and "口粮" in answer
    if task in ("ration", "stone"):
        label = "试金石 × 1" if task == "stone" else f"口粮 × {count}"
        return op == "inspect" and label in answer
    if task in ("contents1", "contents2"):
        n = 1 if task == "contents1" else initial - 1
        return op == "sack_contents" and f"口粮 × {n}" in answer
    if task == "ground1":
        return op == "look" and "口粮 × 1" in answer
    if task == "pet":
        return op == "locate" and event.get("locate") == dict(
            target="pet", cells=g.frame.pets
        )
    if task == "glance":
        seen = event.get("glance", {})
        return [seen.get("x"), seen.get("y")] in g.frame.pets and bool(seen["detail"])
    if task == "around":
        return op == task and bool(answer)
    raise ValueError(task)


def run(adviser, group="opening"):
    results = {}
    for name, tasks in scenarios(group).items():
        with isolated_game("archeologist") as g:
            g.adviser = adviser
            initial = supplies(g)
            if (
                g.frame.mode != "play"
                or initial < 3
                or (name == "pet" and len(g.frame.pets) != 1)
            ):
                raise RuntimeError("Unexpected starting inventory, map or pet")
            results[name] = entries = []
            for task, text in tasks:
                entry = dict(task=task, initial=initial, events=[])
                entries.append(entry)
                entry["ok"] = play(g, task, text, entry["events"], initial)
                entry["rations"] = supplies(g)
                if not entry["ok"]:
                    break
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--group", choices=SOURCES, default="opening")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in ("off", "mini14"):
        with client(mode == "mini14") as adviser:
            results = run(adviser, args.group)
        (args.output / (mode + ".json")).write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n"
        )
        for name, entries in results.items():
            print(
                mode,
                name,
                sum(e["ok"] for e in entries),
                entries[-1]["events"][-1]["reply"][:42],
                flush=True,
            )


if __name__ == "__main__":
    main()
