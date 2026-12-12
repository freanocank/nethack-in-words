"""Score fresh utterances before inspecting them. No keys, terminal or live profile."""

import argparse
import json
import os
from pathlib import Path

import reply_policy
from adventure import Adventure, Adviser
from experiments.pilot import key
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round6.evaluate import PACK, no_keys, predict, summarize
from experiments.round7.corpus import CLASSES, OUT, frozen, historical
from nhtty import Frame

TRANSFER = "Comestibles\n a - 6 oranges\n b - 6 carrots\n c - 6 bananas\nTools\n d - an empty uncursed sack\n (end)"


def verify():
    sets, blocked = frozen()
    manifest = json.loads((OUT / "run.json").read_bytes())
    for path, sha in manifest["sha256"].items():
        if digest(OUT / path) != sha:
            raise ValueError("Manifest mismatch: " + path)
        if path.endswith(".jsonl"):
            for line in (OUT / path).read_text().splitlines():
                k = key(json.loads(line)["text"])
                if k in blocked:
                    raise ValueError("Training/dev overlap")
                blocked.add(k)
    groups = historical()
    groups["retained"] = [r for rows in groups.values() for r in rows if "prior" in r]
    sets["history"] = groups.pop("retained")
    sets["single"] = [r for rows in groups.values() for r in rows if "prior" not in r]
    if [len(sets[k]) for k in ("blind", "transfer", "caution", "history", "single")] != [
        100,
        80,
        60,
        146,
        925,
    ]:
        raise ValueError("Unexpected suite size")
    return sets


def build(mode):
    g = Adventure.__new__(Adventure)
    g.dialogue_mode = g.review_context = True
    g.frame = Frame("\n @", 1, 1)
    g.frame.mode = "play"
    g.items, g.press = [], no_keys
    g.adviser = Adviser("mini6" if mode == "mini6" else "mini7")
    g.adviser.loader.result()
    if mode == "checks":
        # Offline ablation: try every relation. Abstain unless exactly one
        # satisfies the same constraints. This cannot be selected in-game.
        def enumerate_types(text, prior, clock, focus=None):
            options = [
                reply_policy.resolve(text, prior, g.items, focus, lambda *_: (kind, 1.0))
                for kind in CLASSES[1:]
            ]
            unique = [opt for opt in options if opt]
            return unique[0] if len(unique) == 1 else None

        g._learned = enumerate_types
    return g


def relation(row):
    if row["group"] == "stop":
        return "stop"
    gold = row["label"]
    if row["group"] == "refer":
        return gold["op"]
    changed = [k for k in ("direction", "count", "target") if gold.get(k) != row["prior"].get(k)]
    if len(changed) != 1:
        raise ValueError("Multiple or missing edits")
    return changed[0]


def measure(mode, sets, repeats):
    g = build(mode)
    try:
        for t in ("看看背包", "查看口粮的详情", "看看附近"):
            predict(g, dict(text=t))
        if mode == "mini7":
            g.adviser.reply("wait", "改到五回合")
        report = {}
        for name, rows in sets.items():
            elapsed, learned, records = [], [], []
            if name == "single" and mode == "checks":
                continue
            for repeat in range(repeats):
                for i, r in enumerate(rows):
                    result, ms, model = predict(g, r, TRANSFER if name == "transfer" else PACK)
                    result["learned"] = bool(g.intent.get("learned")) if "prior" in r else False
                    if result["learned"]:
                        learned.append(ms)
                    elapsed.append(ms)
                    record = dict(index=i, **r, **result)
                    if not repeat:
                        records.append(record)
                    elif record != records[i]:
                        raise ValueError(f"Prediction changed on {name} {i}")
            metrics = summarize(records)
            metrics.update(
                ms=timing(elapsed),
                accepted_fallback_ms=timing(learned),
                accepted_fallback=len(learned) // repeats,
            )
            if name != "single":
                metrics["by_group"] = {
                    k: summarize([r for r in records if r["group"] == k])
                    for k in sorted({r["group"] for r in records})
                }
                if mode == "mini7":
                    for r in records:
                        r["kind"], score = g.adviser.reply(r["prior"]["op"], r["text"])
                        r["score"] = round(score, 6)
                        r["relation"] = relation(r)
                    metrics["head_only"] = {
                        "correct": sum(r["kind"] == r["relation"] for r in records),
                        "false_accept": sum(r["kind"] != "stop" and r["group"] == "stop" for r in records),
                        "false_accept_at_threshold": sum(
                            r["kind"] != "stop"
                            and r["score"] >= reply_policy.THRESHOLD
                            and r["group"] == "stop"
                            for r in records
                        ),
                    }
            print(
                mode,
                name,
                {k: v for k, v in metrics.items() if k not in ("by_group", "items", "op", "parameters")},
                flush=True,
            )
            report[name] = dict(stats=metrics, rows=records)
        return report
    finally:
        g.adviser.pool.shutdown()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument(
        "--modes", nargs="+", choices=("mini6", "checks", "mini7"), default=["mini6", "checks", "mini7"]
    )
    a = p.parse_args()
    if a.repeats < 1:
        p.error("Positive repetition count required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    sets = verify()
    a.output.mkdir(parents=True, exist_ok=False)
    for mode in a.modes:
        scored = measure(mode, sets, a.repeats)
        (a.output / (mode + ".json")).write_text(json.dumps(scored, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
