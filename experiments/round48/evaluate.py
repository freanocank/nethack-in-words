"""Blind scoring via the live interpreter and the three room simulations from round 47."""

import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import torch

import approach_words
import route_walk
from experiments.encoder.model import BASE, load_model
from experiments.round5.data import LEGACY
from experiments.round42.opening import client
from experiments.round47 import evaluate as previous
from experiments.round48.contrast import pairs
from experiments.round48.head import HEAD, OUT, SECOND, guarded

HERE = Path(__file__).resolve().parent
HASHES = {
    "arrival": "725bba26c574ef418410b101ade3bd6d160870262d7548dfcc9a1980191cc1d4",
    "fresh": "db7721ab1d6f3e8244d55bf4e3344ac551f27a5b02ac27a3b1c9a0664e081e3c",
    "field": "170ddc91def32f8ed3f7744a75822370e4a25671d4cd6d0cd7c7bde65d84853f",
    "speech": "eb246d35b63d94c94ec7b7912b6b948842b0b2d6f1b2df1ff00c3d182791e52a",
}
ROOM = previous.room


def submit(text):
    return 1.0


submit.threshold = 1.0


def rules(text):
    flags = SECOND.cues(text)
    return float(not any(flags[3:-1]))


rules.threshold = 1.0


def prompts(name):
    if name == "history":
        return [row for key in previous.HASHES for row in previous.cases(key)]
    path = HERE / (name + ".tsv")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[name]:
        raise ValueError(path)
    cases = [s.split("\t") for s in path.read_text().splitlines()]
    other = {r[-1] for r in prompts("history")}
    for key in HASHES.keys() - {name}:
        other.update(
            s.split("\t")[-1] for s in (HERE / (key + ".tsv")).read_text().splitlines()
        )
    for layout, target, text in cases:
        if text in other or (target != "-" and target.split(":")[0] not in layout):
            raise ValueError(text)
        other.add(text)
    return cases


def compare(cases, adviser, score, seen):
    calls = []

    def probe(s):
        value = score(s)
        calls.append((s, round(value, 6)))
        return value

    if score:
        probe.threshold = score.threshold

    def factory(*args):
        t = ROOM(*args)
        t.game.approach_filter = probe if score else None
        return t

    with patch.object(previous, "room", factory):
        result = previous.evaluate(cases, adviser, True)
    for row in result["rows"]:
        pair = approach_words.candidate(row["text"], route_walk._STOP)
        if pair and score:
            row["score"] = dict(calls).get(pair[0])
            if row["score"] is not None:
                row["masked"] = pair[0]
                row["seen"] = pair[0] in seen
    stats = result["stats"]
    stats["scored"] = sum(r.get("score") is not None for r in result["rows"])
    stats["overlap"] = sum(bool(r.get("seen")) for r in result["rows"])
    stats["wrong_goal"] = sum(
        r["expected"] != "-"
        and r["scenes"]["clear"]["actual"] not in ("-", r["expected"])
        for r in result["rows"]
    )
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--contrast", type=Path, default=SECOND.light)
    p.add_argument("--model", type=Path, default=OUT)
    p.add_argument("--group", choices=[*HASHES, "history"], required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True)
    torch.set_num_threads(1)
    cases = prompts(args.group)
    seen = {
        json.loads(s)["text"]
        for name in ("train", "dev")
        for s in (args.model / (name + ".jsonl")).read_text().splitlines()
    }
    more = {r["text"] for rows in pairs() for r in rows}
    with client(True) as adviser:
        for name, model in {
            "off": None,
            "previous": None,
            "slots": submit,
            "rules": rules,
            "vocab": guarded(args.contrast, submit),
            "guarded": guarded(args.contrast),
            "second": SECOND.load_light(args.contrast),
            "char": HEAD.load_light(args.model / "char.json"),
            "char_cues": HEAD.load_light(args.model / "char_cues.json"),
            "minilm": HEAD.load(
                load_model(LEGACY, BASE).eval(), args.model / HEAD.weights.name
            ),
        }.items():
            result = compare(
                cases,
                adviser if name != "off" else None,
                model,
                more if name in ("second", "guarded", "vocab") else seen,
            )
            print(name, result["stats"], flush=True)
            (args.output / (name + ".json")).write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            )


if __name__ == "__main__":
    main()
