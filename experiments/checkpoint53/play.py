"""Paired language conditions. Each script starts in a disposable native game."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from preview import HERE, options

from experiments.round42.opening import client, play, say, supplies
from test_real import isolated_game

DIGEST = "7d4d564bfea315b99479e33bdb30f5b2a3daab689c9fa9d62a342b10b0d52dab"


def run(version, output, follow):
    source = HERE / "triples.tsv"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == DIGEST
    groups = defaultdict(list)
    for line in source.read_text().splitlines():
        name, task, *phrases = line.split("\t")
        groups[name].append((task, phrases))
    output.mkdir()
    for enabled in (False, True):
        if follow and not enabled:
            continue
        with client(enabled, **options(version, enabled)) as adviser:
            for column, style in enumerate(("direct", "casual")):
                for name, tasks in groups.items():
                    if follow and (name != "sack" or style != "casual"):
                        continue
                    rows = []
                    with isolated_game("archeologist") as g:
                        g.adviser = adviser
                        initial = supplies(g)
                        assert g.frame.mode == "play" and initial >= 3
                        for task, phrases in tasks:
                            text = phrases[column]
                            events = []
                            start = perf_counter()
                            passed = play(g, task, text, events, initial)
                            if (
                                follow
                                and not passed
                                and task == "contents1"
                                and g.pending
                            ):
                                assert g.pending["type"] == "clause"
                                assert g.pending["intent"]["op"] == "sack_contents"
                                before = g.frame.stats["turn"]
                                event = say(g, events, "确定")
                                passed = bool(
                                    not g.pending
                                    and "口粮 × 1" in event["reply"]
                                    and g.frame.stats["turn"] == before
                                )
                            ms = round(1000 * (perf_counter() - start), 3)
                            if task == "stone" and not passed:
                                passed = bool(
                                    g.stock_info
                                    and g.stock_info["target"] == "试金石"
                                    and g.stock_info["counts"] == {"P": 1}
                                    and events[0]["op"] == "inspect"
                                )
                            if task == "abort":
                                passed = passed and not g.pending
                            rows.append(
                                dict(
                                    task=task,
                                    text=text,
                                    ok=passed,
                                    events=events,
                                    ms=ms,
                                    initial=initial,
                                    rations=supplies(g),
                                )
                            )
                            if not passed:
                                break
                    path = output / f"{int(enabled)}-{style}-{name}.json"
                    path.write_text(
                        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
                    )
                    print(path.stem, sum(r["ok"] for r in rows), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("version", type=int, choices=[48, 53])
    p.add_argument("output", type=Path)
    p.add_argument("--follow", action="store_true")
    args = p.parse_args()
    run(args.version, args.output, args.follow)
