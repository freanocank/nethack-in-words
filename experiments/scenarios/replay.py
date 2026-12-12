"""Replay original Chinese paraphrases of public questions. No keys go to the game."""

import csv
import json
from pathlib import Path

import actions
from adventure import Adventure, Adviser
from experiments.merge import eligible
from experiments.pilot import OUT, key
from study import Clock


def cases():
    training = {key(json.loads(line)["text"]) for line in (OUT / "train.jsonl").read_text().splitlines()}
    with Path(__file__).with_name("players.tsv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            text = row["text"]
            if not actions.is_utterance(text) or key(text) in training:
                raise ValueError(row["id"])
            training.add(key(text))
            # Preserve the original task scope. Multi-step goals must never earn
            # a point merely because a model did not propose an action.
            label = row["label"]
            if label == "gap":
                group = "gap"
            else:
                label = actions.validate(json.loads(label))
                group = "query" if label["op"] == "unknown" else "single"
            yield dict(row, label=label, group=group)


def main():
    batch = list(cases())
    agent = Adventure.__new__(Adventure)
    agent.adviser = Adviser("mini")
    try:
        agent.adviser.loader.result()
        for r in batch:
            sentence = r["text"]
            r["mini"] = actions.normalize(agent.adviser.suggest(sentence))
            clock = Clock()
            intent, source = agent.recognize(sentence, clock)
            if "error" in intent:
                raise RuntimeError(intent["error"])
            r.update(pred=actions.normalize(intent), source=source)
            print(r["id"], sentence, r["mini"], source, r["pred"])
    finally:
        agent.adviser.pool.shutdown()
    single = [r for r in batch if r["group"] == "single"]
    query = [r for r in batch if r["group"] == "query"]
    for field in ["mini", "pred"]:
        for group, rows in [
            ("single", single),
            ("within pilot", [r for r in single if eligible(r["text"], r["label"])]),
            ("query abstained", query),
        ]:
            print(field, group, sum(r[field] == r["label"] for r in rows), "/", len(rows))
    print("unscored scenarios", len(batch) - len(single) - len(query))
    path = OUT.parent / "web-study" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
