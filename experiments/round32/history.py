"""Count older text samples intercepted before ordinary command recognition."""

import json
from pathlib import Path

import turn_watch


def samples():
    texts = set()
    for i in range(1, 32):
        root = Path(__file__).resolve().parents[1] / f"round{i}"
        for path in root.glob("*"):
            if path.suffix == ".tsv":
                texts.update(
                    line.split("\t")[-1]
                    for line in path.read_text().splitlines()
                    if line
                )
            elif path.suffix in (".json", ".jsonl"):
                data = (
                    json.loads(path.read_text())
                    if path.suffix == ".json"
                    else [json.loads(t) for t in path.read_text().splitlines() if t]
                )
                if isinstance(data, list):
                    texts.update(
                        r["text"]
                        for r in data
                        if isinstance(r, dict)
                        and isinstance(r.get("text"), str)
                        and r["text"]
                    )
    return texts


if __name__ == "__main__":
    texts = samples()
    matched = sorted(t for t in texts if turn_watch.parse(t))
    print(json.dumps(dict(count=len(texts), matched=matched), ensure_ascii=False))
    if matched:
        raise SystemExit(1)
