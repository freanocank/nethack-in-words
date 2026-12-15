"""Choose the largest development recall with no false proposals from three vocabulary limits."""

import argparse
import json
from pathlib import Path

from experiments.round48.contrast import pairs
from experiments.round48.head import SECOND, familiar


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, default=SECOND.light)
    args = p.parse_args()
    path = args.model.with_name("coverage.json")
    if path.exists():
        raise FileExistsError(path)
    train, dev = pairs()
    alphabet = "".join(sorted(set("".join(r["text"] for r in train if r["label"]))))
    model = SECOND.load_light(args.model)
    grid = []
    for n in range(3):
        score = familiar(model, alphabet, n)
        counts = [0, 0]
        for r in dev:
            if score(r["text"]) >= score.threshold:
                counts[r["label"]] += 1
        grid.append(dict(allowance=n, hits=counts[1], wrong=counts[0]))
    choice = max((r for r in grid if not r["wrong"]), key=lambda r: r["hits"])
    result = dict(grid=grid, choice=choice, alphabet=alphabet)
    print(result)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
